#!/usr/bin/env python3
"""PreToolUse hook (Write|Edit|MultiEdit): refuse writes to core Odoo framework files.

1. Core framework files (odoo/addons/, odoo/*.py, a pip-installed site-packages/odoo,
   ...) must be changed by inheritance in a custom module, never in place. Patterns
   come from odoo-upgrade.config.json: the project's copy at $CLAUDE_PROJECT_DIR, then
   the plugin default (see config_loader.py). This is a damage rail (PLUGIN_STANDARDS
   1.6, `hooklib.rail`): it applies whatever the guard mode. A project switches it off in
   its own odoo-upgrade.config.json (`"core_path_patterns": []` and
   `"detect_source_tree": false`).

2. The MCP connection files (~/.odoo-mcp/profiles.json, odoo-sh.json) are no longer
   protected here: the helper scripts are the convenient way to change them, not a gate.

3. Advice, never a refusal: a write to `<module>/migrations/<version>/` gets a note when the
   file name cannot load, the folder is above the manifest version, or the script is already
   committed (see migration_advice.py). ODOO_MIGRATION_GUARD=off disables the note.

Refusals go out as `permissionDecision: "deny"` with the reason. Fails open: bad
input, an exception or the 5 s watchdog all end in exit 0.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "_vendor"))
sys.path.insert(0, HERE)

import hooklib  # noqa: E402

try:  # hooklib writes JSON with non-ASCII text; a cp1252 console stdout would choke on it
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass



def _config():
    try:
        from config_loader import load_config
        return load_config()
    except Exception:
        return {}


def _in_source_tree(normalized: str, cwd: str) -> bool:
    """True when the file is under `addons/` or `odoo/` of a folder that holds `odoo-bin`.

    The name patterns only know folders called `odoo19` or `odoo-19.0`. A checkout under any
    other name (`odoo-ce`, `community`, `src/odoo`) is still the framework, and `odoo-bin` at
    its top is what says so. Only existing ancestors are probed: one `isfile` per candidate.
    """
    path = normalized
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path).replace("\\", "/")
    parts = path.split("/")
    for i in range(len(parts) - 1, 0, -1):
        if parts[i] in ("addons", "odoo"):
            root = "/".join(parts[:i])
            if root and os.path.isfile(root + "/odoo-bin"):
                return True
    return False


def main() -> int:
    hooklib.watchdog(5.0)
    payload = hooklib.read_payload()
    if payload is None:
        return 0
    ti = hooklib.tool_input(payload)
    file_path = ti.get("file_path", "") or ti.get("path", "")
    if not isinstance(file_path, str) or not file_path:
        return 0
    normalized = file_path.replace("\\", "/")

    config = _config()
    core = False
    for pattern in config.get("core_path_patterns", []):
        try:
            if re.search(pattern, normalized):
                core = True
                break
        except re.error:
            continue  # Skip malformed user-provided patterns
    if not core and config.get("detect_source_tree", True):
        try:
            core = _in_source_tree(normalized, str(payload.get("cwd") or ""))
        except Exception:
            core = False
    if core:  # damage rail (PLUGIN_STANDARDS 1.6): applies in every guard mode
        hooklib.rail(
            "BLOCKED: Cannot modify core Odoo file: %s\n"
            "Core framework files (addons/ and odoo/ of an Odoo source checkout) must not "
            "be edited.\n"
            "Use model/view inheritance in a custom module instead. A project can change "
            "the patterns, or set \"detect_source_tree\": false, in its own "
            "odoo-upgrade.config.json." % file_path)
        return 0

    try:   # advisory only: a migration script that cannot run, or an edit to a shipped one
        from migration_advice import advise
        notes = advise(file_path, str(payload.get("tool_name") or ""))
        if notes:
            hooklib.context("PreToolUse", "\n".join(notes))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    hooklib.run(main)
