"""The destructive-command guard must cover the PowerShell tool as well as Bash.

It was registered for Bash only, so the same command sent through the PowerShell tool ran
with no check. PowerShell `if` filters ignore case, so one lowercase entry per word is enough.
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


def test_every_bash_trigger_word_is_also_registered_for_powershell():
    entry = _entry()
    assert set(entry["matcher"].split("|")) == {"Bash", "PowerShell"}
    conds = [h["if"] for h in entry["hooks"]]
    bash_words = {c[len("Bash(*"):-2].lower() for c in conds if c.startswith("Bash(")}
    ps_words = {c[len("PowerShell(*"):-2] for c in conds if c.startswith("PowerShell(")}
    assert bash_words == ps_words


def _project(tmp_path):
    (tmp_path / "alembic.ini").write_text("[alembic]", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("fastapi\nalembic\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("command", CASES)
def test_guard_asks_on_a_powershell_call(tmp_path, command):
    cwd = _project(tmp_path)
    payload = {"hook_event_name": "PreToolUse", "tool_name": "PowerShell", "cwd": str(cwd),
               "tool_input": {"command": command}, "session_id": "ps-test",
               "tool_use_id": "t-" + uuid.uuid4().hex}
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN))
    for var in ("FASTAPI_DESTRUCTIVE_GUARD", "CLAUDE_PROJECT_DIR"):
        env.pop(var, None)
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload).encode("utf-8"),
                          capture_output=True, cwd=str(cwd), env=env, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
