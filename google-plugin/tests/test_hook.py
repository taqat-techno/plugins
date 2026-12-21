"""hooks/confirm_note.py: advise by default, ask / deny / off only when the user chose them, fail open."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPT = PLUGIN / "hooks" / "confirm_note.py"
CLASSES = json.loads((PLUGIN / "data" / "tools.json").read_text(encoding="utf-8"))
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GOOGLE_", "CLAUDE_PLUGIN_OPTION_"))}


def _run(stdin, **env):
    r = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, timeout=20, env=dict(ENV, **env))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.decode("utf-8"))["hookSpecificOutput"] if r.stdout.strip() else None


def _payload(tool):
    return json.dumps({"tool_name": f"mcp__plugin_google_google__{tool}", "tool_input": {}}).encode("utf-8")


@pytest.mark.parametrize("tool", CLASSES["confirm"])
def test_every_confirm_tool_gets_a_note_and_goes_ahead_by_default(tool):
    out = _run(_payload(tool))
    assert "permissionDecision" not in out, "advise never stops the call"
    assert out["hookEventName"] == "PreToolUse" and out["additionalContext"].startswith(f"Google ({tool}): this ")


def test_specific_risks_are_named():
    assert "SENDS a Gmail draft" in _run(_payload("gmail_rest_send_draft"))["additionalContext"]
    assert "PERMANENTLY" in _run(_payload("gmail_rest_empty_trash"))["additionalContext"]
    assert "removes" in _run(_payload("drive_rest_unshare_file"))["additionalContext"]
    assert "attendees may be emailed" in _run(_payload("calendar_delete_event"))["additionalContext"]


@pytest.mark.parametrize("env,decision", [
    ({"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "ask"}, "ask"),
    ({"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "deny"}, "deny"),
    ({"GOOGLE_GUARD_MODE": "ask"}, "ask"),
    ({"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "deny", "GOOGLE_GUARD_MODE": "advise"}, None),
    ({"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "typo"}, None),
])
def test_ask_and_deny_are_the_users_opt_in(env, decision):
    out = _run(_payload("gmail_rest_send_draft"), **env)
    assert out.get("permissionDecision") == decision, env


def test_off_says_nothing_and_garbage_fails_open():
    assert _run(_payload("gmail_rest_send_draft"), GOOGLE_GUARD_MODE="off") is None
    assert _run(b"not json") is None
    assert _run(b"") is None


def test_plugin_json_declares_guard_mode_advise():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["userConfig"]["guard_mode"]["default"] == "advise"


def test_vendored_hooklib_is_present():
    assert (PLUGIN / "hooks" / "_vendor" / "hooklib.py").is_file()
