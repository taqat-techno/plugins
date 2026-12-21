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
SCRIPT = PLUGIN / "hooks" / "pre_bash_guard.py"
CASES = ['alembic downgrade base', 'dropdb shop_dev']


def _entry():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    hits = [e for e in data["hooks"]["PreToolUse"]
            if all("pre_bash_guard.py" in (h.get("command") or "") for h in e["hooks"])]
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
    (tmp_path / "alembic.ini").write_text("[alembic]", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("fastapi\nalembic\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("command", CASES)
def test_guard_flags_a_powershell_call(tmp_path, command):
    cwd = _project(tmp_path)
    payload = {"hook_event_name": "PreToolUse", "tool_name": "PowerShell", "cwd": str(cwd),
               "tool_input": {"command": command}, "session_id": "ps-test",
               "tool_use_id": "t-" + uuid.uuid4().hex}
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN))
    for var in ("FASTAPI_GUARD_MODE", "CLAUDE_PLUGIN_OPTION_GUARD_MODE", "ALLOW_FASTAPI_DESTRUCTIVE",
                "CLAUDE_PROJECT_DIR"):
        env.pop(var, None)
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload).encode("utf-8"),
                          capture_output=True, cwd=str(cwd), env=env, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert "permissionDecision" not in out
    assert "irreversible" in out["additionalContext"]
