#!/usr/bin/env python3
"""Odoo MCP server - stdio transport, standard library only.

Bundled with odoo-plugin. No pip install, no npm, no uv: if `python` runs, this
runs. That is deliberate - a plugin distributed to a team cannot assume any
particular package manager is present.

Protocol: newline-delimited JSON-RPC 2.0 on stdin/stdout, per the MCP stdio
transport. We implement the `initialize` handshake used by current clients. The
newer `server/discover` probe is answered with "method not found", which the
specification's own backward-compatibility rule tells a modern client to treat
as a legacy server and fall back to `initialize` - so both client generations
work.

Tool calls run in parallel, one worker thread each, so a slow or dead instance
never holds up a call to another one. Every call also has a hard deadline: when
it passes, the server answers with an error and the late result is dropped.

Three rules this file must never break:
  1. stdout carries protocol messages only. Every diagnostic goes to stderr.
  2. one message per line, no embedded newlines.
  3. every request gets exactly one answer.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import tools  # noqa: E402
from session import Session  # noqa: E402

SERVER_NAME = "odoo"
SERVER_VERSION = "1.1.0"

# Tool calls running at once. More than this wait their turn.
MAX_PARALLEL_CALLS = 8
_slots = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
_out_lock = threading.Lock()
_workers: set = set()
_workers_lock = threading.Lock()

# Revisions this server is happy to speak. We echo the client's choice when we
# know it, otherwise we answer with PREFERRED and let the client decide.
SUPPORTED_PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
PREFERRED_PROTOCOL = "2025-06-18"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


def log(msg: str) -> None:
    print("[odoo-mcp] %s" % msg, file=sys.stderr, flush=True)


def _setup_streams():
    """UTF-8 both ways, and stop Windows translating \\n into \\r\\n on stdout,
    which would corrupt the newline framing."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:  # pragma: no cover - Python < 3.7
        pass


def send(msg: dict) -> None:
    try:
        line = json.dumps(msg, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        line = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "error": {"code": INTERNAL_ERROR, "message": "result was not serialisable"},
            }
        )
    # Defensive: a stray newline would split one message into two frames.
    line = line.replace("\r", "").replace("\n", " ")
    try:
        with _out_lock:  # one whole frame at a time, whichever thread writes it
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
    except BrokenPipeError:
        raise SystemExit(0)


def reply(req_id, result) -> None:
    send({"jsonrpc": "2.0", "id": req_id, "result": result})


def fail(req_id, code: int, message: str) -> None:
    send({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})


def handle(session: Session, msg: dict) -> None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}
    is_notification = "id" not in msg

    if not isinstance(method, str):
        if not is_notification:
            fail(req_id, INVALID_REQUEST, "missing or invalid 'method'")
        return

    # ---- lifecycle ----
    if method == "initialize":
        wanted = params.get("protocolVersion")
        negotiated = wanted if wanted in SUPPORTED_PROTOCOLS else PREFERRED_PROTOCOL
        client = (params.get("clientInfo") or {}).get("name", "unknown")
        log("initialize from %s (requested %s, using %s)" % (client, wanted, negotiated))
        reply(
            req_id,
            {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
        return

    if method in ("notifications/initialized", "initialized", "notifications/cancelled"):
        return  # notifications carry no response

    if method == "ping":
        reply(req_id, {})
        return

    if method in ("shutdown", "exit"):
        if not is_notification:
            reply(req_id, {})
        raise SystemExit(0)

    # ---- tools ----
    if method == "tools/list":
        reply(req_id, {"tools": tools.TOOLS})
        return

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(name, str):
            fail(req_id, INVALID_PARAMS, "tools/call requires a string 'name'")
            return
        if not isinstance(args, dict):
            fail(req_id, INVALID_PARAMS, "'arguments' must be an object")
            return
        if is_notification:
            return  # nobody is waiting for an answer
        _start_call(session, req_id, name, args)
        return

    # Empty lists rather than errors: some clients probe these regardless of
    # advertised capabilities, and an error shows up as a scary red line.
    if method == "resources/list":
        reply(req_id, {"resources": []})
        return
    if method == "resources/templates/list":
        reply(req_id, {"resourceTemplates": []})
        return
    if method == "prompts/list":
        reply(req_id, {"prompts": []})
        return

    if not is_notification:
        # Includes server/discover: answering "method not found" is exactly what
        # tells a 2026-07-28 client to fall back to the initialize handshake.
        fail(req_id, METHOD_NOT_FOUND, "method not found: %s" % method)


def _tool_result(text: str, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": bool(is_error)}


class _Once:
    """Lets exactly one of the worker and its deadline answer a request."""

    def __init__(self):
        self._lock = threading.Lock()
        self._taken = False

    def take(self) -> bool:
        with self._lock:
            if self._taken:
                return False
            self._taken = True
            return True


def _call_deadline(session: Session, args: dict) -> float:
    override = os.environ.get("ODOO_MCP_CALL_DEADLINE", "").strip()
    if override:
        try:
            return max(1.0, float(override))
        except ValueError:
            pass
    return session.call_deadline(args.get("instance"))


def _start_call(session: Session, req_id, name: str, args: dict) -> None:
    """Run one tools/call on its own thread and return at once, so the stdin loop
    keeps reading. Whichever comes first - the result or the deadline - is the
    one answer the client gets."""
    once = _Once()
    deadline = _call_deadline(session, args)

    def on_deadline():
        if once.take():
            log("%s (id %s) passed its %ds deadline" % (name, req_id, deadline))
            reply(req_id, _tool_result(
                "Odoo error: %s did not finish in %ds, so it was abandoned. Other calls "
                "are not affected. If it changes data it may or may not have been applied: "
                "read the records back before you repeat it." % (name, deadline), True))

    timer = threading.Timer(deadline, on_deadline)
    timer.daemon = True

    def work():
        try:
            with _slots:
                try:
                    text, is_error = tools.dispatch(session, name, args)
                except Exception as exc:  # dispatch never raises; belt and braces
                    log("unhandled error in %s: %s" % (name, exc))
                    log(traceback.format_exc())
                    text, is_error = "Unexpected %s: %s" % (type(exc).__name__, exc), True
            timer.cancel()
            if once.take():
                reply(req_id, _tool_result(text, is_error))
            else:
                log("%s (id %s) finished after its deadline; result dropped" % (name, req_id))
        except SystemExit:
            pass  # stdout is gone: the client left
        finally:
            with _workers_lock:
                _workers.discard(threading.current_thread())

    worker = threading.Thread(target=work, name="odoo-call-%s" % req_id, daemon=True)
    with _workers_lock:
        _workers.add(worker)
    timer.start()
    worker.start()


def _drain() -> None:
    """stdin closed: let the calls already running answer before the process ends.
    Each one is bounded by its deadline, so this cannot wait forever."""
    while True:
        with _workers_lock:
            pending = list(_workers)
        if not pending:
            return
        for worker in pending:
            worker.join()


def main() -> int:
    _setup_streams()
    session = Session(config.project_folder(), config.Loader())
    log("started (pid %d, python %s)" % (os.getpid(), sys.version.split()[0]))

    try:
        project = session.project()
        if project is not None:
            log("project %s (default %s)" % (project.name, project.default_name() or "none"))
        else:
            log("no project for %s; calls must name project/instance" % session.folder)
    except Exception as exc:  # never prevent startup
        log("configuration: %s" % str(exc).splitlines()[0])

    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            fail(None, PARSE_ERROR, "invalid JSON")
            continue

        if isinstance(msg, list):
            # Batching was removed from MCP in 2025-06-18; be lenient anyway.
            for item in msg:
                if isinstance(item, dict):
                    _guarded(session, item)
            continue
        if not isinstance(msg, dict):
            fail(None, INVALID_REQUEST, "expected a JSON-RPC object")
            continue
        _guarded(session, msg)

    _drain()
    log("stdin closed, exiting")
    return 0


def _guarded(session: Session, msg: dict) -> None:
    """A failure in one message must never take down the server."""
    try:
        handle(session, msg)
    except SystemExit:
        raise
    except Exception as exc:
        log("unhandled error on %s: %s" % (msg.get("method"), exc))
        log(traceback.format_exc())
        if "id" in msg:
            fail(msg.get("id"), INTERNAL_ERROR, "%s: %s" % (type(exc).__name__, exc))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
