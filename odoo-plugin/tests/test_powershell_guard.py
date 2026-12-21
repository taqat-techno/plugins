"""The destructive-command guard must cover the PowerShell tool as well as Bash.

It was registered for Bash only, so the same command sent through the PowerShell tool ran
with no check. One registration now serves both tools: the launcher looks for the trigger words in any case.
"""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPT = PLUGIN / "hooks" / "pre_odoo_volume_guard.py"
CASES = ['docker compose down -v', 'dropdb odoo19']


def _entry():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    hits = [e for e in data["hooks"]["PreToolUse"]
            if all("pre_odoo_volume_guard.py" in (h.get("command") or "") for h in e["hooks"])]
    assert len(hits) == 1
    return hits[0]


def test_one_gated_registration_covers_both_shells():
    entry = _entry()
    assert set(entry["matcher"].split("|")) == {"Bash", "PowerShell"}
    assert len(entry["hooks"]) == 1, "one registration; the launcher's keyword list does the filtering"
    hook = entry["hooks"][0]
    assert "if" not in hook
    assert "nocasematch" in hook["command"]


def _project(tmp_path):
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  web:\n    image: odoo:19\n  db:\n    image: postgres:16\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("command", CASES)
def test_guard_asks_on_a_powershell_call(tmp_path, command):
    cwd = _project(tmp_path)
    payload = {"hook_event_name": "PreToolUse", "tool_name": "PowerShell", "cwd": str(cwd),
               "tool_input": {"command": command}, "session_id": "ps-test",
               "tool_use_id": "t-" + uuid.uuid4().hex}
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN))
    for var in ("ODOO_DESTRUCTIVE_GUARD", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_OPTION_GUARD_MODE"):
        env.pop(var, None)
    env["ODOO_GUARD_MODE"] = "ask"  # opt-in mode, so the finding shows as a decision
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload).encode("utf-8"),
                          capture_output=True, cwd=str(cwd), env=env, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
