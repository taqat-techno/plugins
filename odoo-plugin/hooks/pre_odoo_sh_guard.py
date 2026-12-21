#!/usr/bin/env python3
"""PreToolUse hook: note Odoo.sh write and shell actions on a production build.

For `sh_update`, `sh_restart`, `sh_shell` and `sh_odoo_shell` on a profile whose role is
prod (a profile without a role counts as prod), it describes what the call will do to
which build, through `hooklib.gate()` (PLUGIN_STANDARDS 1.6):

  advise (default)  the description is added as context and the call goes ahead;
  ask / deny        the user is asked first / the call is refused;
  off               nothing.

The mode is ODOO_GUARD_MODE, else the plugin option `guard_mode`, else advise. The older
ODOO_SH_APPROVAL_PROMPT=off still means off when ODOO_GUARD_MODE is not set.

It stays silent when the server would refuse the call anyway (unknown profile, an action
the developer put in the profile's own `deny` list) and on dev/stage profiles.

Fails open: bad input, an exception or the 3 s watchdog all end in exit 0.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "_vendor"))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mcp_sh"))

import hooklib  # noqa: E402

try:  # hooklib writes JSON with non-ASCII text; a cp1252 console stdout would choke on it
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

WRITE_ACTIONS = ("update", "restart", "shell", "odoo_shell")
_TOOL_RE = re.compile(r"^mcp__(?:plugin_[A-Za-z0-9_-]+?_)?odoo-sh__sh_(update|restart|shell|odoo_shell)$")
_WHAT = {
    "update": "upgrade modules on",
    "restart": "restart the Odoo service of",
    "shell": "run a shell command on",
    "odoo_shell": "run Python in the Odoo shell (direct database access) of",
}


def _pick(name, project_dir):
    try:
        import shconfig
        return shconfig.pick(name or None, project_dir or None)
    except Exception:
        return None, None


def _short(text, limit=300):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit] + " ... (%d characters)" % len(text)


def _where(name, prof):
    return "%s (role %s, %s)" % (name, prof.get("role") or "prod", prof.get("url") or "no url")


def tool_reason(payload):
    m = _TOOL_RE.match(str(payload.get("tool_name") or ""))
    if not m:
        return None
    action = m.group(1)
    args = hooklib.tool_input(payload)
    explicit = args.get("profile")
    if explicit:
        candidates = [_pick(explicit, None)]
    else:
        # No profile named: the server resolves it from its own environment, which this
        # hook cannot see for certain. Consider every profile the call could land on and
        # prompt if any of them is a production profile that allows the action.
        dirs = [os.environ.get("ODOO_SH_PROJECT_DIR"), os.environ.get("CLAUDE_PROJECT_DIR"),
                payload.get("cwd"), None]
        candidates = [_pick(None, d) for d in dict.fromkeys(d or None for d in dirs)]
        os.environ.pop("ODOO_SH_PROJECT_DIR", None)
        candidates.append(_pick(None, None))
    hit = [(n, p) for n, p in candidates
           if p and action not in (p.get("deny") or []) and (p.get("role") or "prod") == "prod"]
    if not hit:
        return None  # the server refuses this call itself, or it is not production
    name, prof = hit[0]
    detail = ""
    if action == "update":
        detail = " Modules: %s." % _short(args.get("modules") or "(none given)")
    elif action == "shell":
        detail = " Command: %s" % _short(args.get("command"))
    elif action == "odoo_shell":
        detail = " Snippet: %s" % _short(args.get("snippet"))
    return ("Odoo.sh PRODUCTION: this will %s %s.%s It runs on the production build now; report "
            "what it changed." % (_WHAT[action], _where(name, prof), detail))


ENV = "ODOO_GUARD_MODE"
LEGACY_OFF_ENV = "ODOO_SH_APPROVAL_PROMPT"


def mode() -> str:
    if not hooklib.norm_mode(os.environ.get(ENV)) and \
            (os.environ.get(LEGACY_OFF_ENV) or "").strip().lower() in ("off", "0", "false", "no"):
        return "off"
    return hooklib.guard_mode(env=ENV)


def main() -> int:
    current = mode()
    if current == "off":
        return 0
    payload = hooklib.read_payload()
    if payload is None:
        return 0
    if not str(payload.get("tool_name") or "").startswith("mcp__"):
        return 0
    reason = tool_reason(payload)
    if reason:
        hooklib.gate(reason, mode=current)
    return 0


if __name__ == "__main__":
    hooklib.watchdog(3)
    hooklib.run(main)
