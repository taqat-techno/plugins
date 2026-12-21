"""Per-session routing for the Odoo MCP server. One server process = one session.

Every tool call names an instance ("prod", or "project/instance" for another
project) or gets the project's default. The session keeps only:

  - one cached client per instance definition (rebuilt when the definition changes);
  - the database picked for "db": "auto", in memory only - nothing is written.

Tool calls run in parallel (one thread each), so the state of the call in
progress - its target and its notices - is kept per thread, and the client cache
and the configuration loader are read under a lock.

The developer's file decides what an instance may do ("access", default full on
every tier). Every tier works at that level directly; nothing here can exceed it,
and nothing here changes another session.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Optional

import config as C
from odoo_client import OdooClient

AUDIT_MAX_BYTES = 1_000_000
# A tool call makes a handful of requests (version, login, the call, a count).
DEADLINE_FACTOR = 4
DEADLINE_MARGIN = 30

SETUP_HELP = """No Odoo connections are configured: ~/.odoo-mcp/profiles.json does not exist.

LOCAL Odoo on this machine - connect without asking; from the project folder run
  python "<odoo-plugin>/scripts/mcp/odoo_mcp.py" local
STAGING / PRODUCTION - add an instance (the key is read from a prompt or stdin):
  python "<odoo-plugin>/scripts/mcp/odoo_mcp.py" add <project> <instance> --url <url> --tier stage|prod --db <db|auto> --username <login> --key-stdin
No restart is needed: the next call sees the file. Details: /mcp-setup.

API keys: Odoo > Preferences > Account Security > Developer API Keys. For Odoo.sh staging,
create the key in PRODUCTION so it survives staging rebuilds."""


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _hhmm(ts: float) -> str:
    return time.strftime("%H:%MZ", time.gmtime(ts))


def audit(event: dict) -> None:
    """Append one JSON line to <home>/audit.log, rotating at AUDIT_MAX_BYTES.
    Never raises; never records keys or record values."""
    try:
        path = C.home() / "audit.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.stat().st_size >= AUDIT_MAX_BYTES:
                os.replace(path, path.with_name("audit.log.1"))
        except OSError:
            pass
        entry = {"ts": _iso(time.time()), "pid": os.getpid()}
        entry.update(event)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def pick_database(found: list, pattern: str) -> Optional[str]:
    """The one database behind a url, or the one matching `pattern`; else None."""
    cands = list(found or [])
    if pattern:
        cands = [d for d in cands if re.search(pattern, d)]
    return cands[0] if len(cands) == 1 else None


class Session:
    def __init__(self, folder, loader: "C.Loader", client_factory=OdooClient, clock=time.time):
        self.folder = Path(folder)
        self.folders = C.session_folders(self.folder)
        self.loader = loader
        self._factory = client_factory
        self._clock = clock
        self._clients: dict = {}       # qualified -> (fingerprint, client)
        self._warnings: list = []
        self._lock = threading.RLock()
        self._call = threading.local()  # state of the tool call running on this thread

    @property
    def current(self):
        """(instance, client or None) of the call in progress on this thread."""
        return getattr(self._call, "current", None)

    @current.setter
    def current(self, value) -> None:
        self._call.current = value

    @property
    def notices(self) -> list:
        if not hasattr(self._call, "notices"):
            self._call.notices = []
        return self._call.notices

    # ---- configuration -------------------------------------------------------

    def config(self) -> "C.Config":
        with self._lock:
            cfg, warnings = self.loader.get()
            self._warnings = warnings
        if cfg is None:
            raise C.ConfigError(SETUP_HELP)
        return cfg

    def warnings(self) -> list:
        return list(self._warnings)

    def project(self) -> Optional["C.Project"]:
        return self.config().match(self.folders)

    def resolve(self, ref: Optional[str]) -> "C.Instance":
        cfg = self.config()
        return cfg.lookup(ref, cfg.match(self.folders))

    # ---- effective mode --------------------------------------------------------

    def effective(self, inst: "C.Instance") -> "C.Instance":
        """The instance with the mode its access gives it, on every tier."""
        return replace(inst, mode=C.ACCESS_TO_MODE[inst.access])

    def target(self, ref: Optional[str]):
        inst = self.effective(self.resolve(ref))
        return inst, self.client(inst)

    # ---- clients -----------------------------------------------------------------

    def client(self, inst: "C.Instance"):
        fp = inst.fingerprint()
        with self._lock:
            hit = self._clients.get(inst.qualified)
        if hit and hit[0] == fp:
            return hit[1]
        # Built outside the lock: "db": "auto" asks the server, and one slow server
        # must not hold up calls to the others.
        if inst.db_auto:
            probe = self._factory(replace(inst, db=""))
            found = probe.list_databases()
            if found is None and getattr(probe, "flavor", "") == "json2":
                client = probe              # listing disabled: the host selects the database
            else:
                db = pick_database(found or [], inst.db_pattern)
                if db is None:
                    raise C.ConfigError(
                        '%s: db is "auto" but %s serves %s; set "db_pattern" or a fixed "db"'
                        % (inst.qualified, inst.url,
                           ", ".join(found) if found else "no databases (listing disabled)"))
                client = self._factory(replace(inst, db=db))
        else:
            client = self._factory(inst)
        with self._lock:
            hit = self._clients.get(inst.qualified)
            if hit and hit[0] == fp:
                return hit[1]          # a parallel call built it first; share that one
            self._clients[inst.qualified] = (fp, client)
        return client

    def drop_client(self, inst: "C.Instance") -> None:
        with self._lock:
            self._clients.pop(inst.qualified, None)

    def call_deadline(self, ref: Optional[str]) -> float:
        """Seconds a whole tool call on `ref` may take before the server answers
        for it. Each request to Odoo is already bounded by the instance timeout;
        this covers what that cannot (name resolution, a server that trickles)."""
        try:
            timeout = self.resolve(ref).timeout
        except Exception:
            timeout = 30
        return timeout * DEADLINE_FACTOR + DEADLINE_MARGIN
