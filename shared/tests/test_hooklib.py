"""Tests for shared/hooklib.py (stdlib only, offline)."""
import io
import json
import os
import subprocess
import sys
import textwrap

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import hooklib  # noqa: E402


class _Stdin:
    def __init__(self, data: bytes):
        self.buffer = io.BytesIO(data)


def test_read_payload_decodes_utf8_bytes():
    payload = {"tool_input": {"command": "echo تجربة"}}
    got = hooklib.read_payload(_Stdin(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
    assert got == payload


def test_read_payload_returns_none_for_garbage():
    for raw in (b"", b"   ", b"not json", b"[1, 2]", b"\xff\xfe"):
        assert hooklib.read_payload(_Stdin(raw)) is None


def _payload_bytes(**extra):
    return json.dumps(dict({"tool_input": {"command": "x"}}, **extra)).encode("utf-8")


def test_read_payload_runs_once_per_tool_call(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    raw = _payload_bytes(tool_use_id="toolu_1", hook_event_name="PreToolUse")
    assert hooklib.read_payload(_Stdin(raw)) is not None
    assert hooklib.read_payload(_Stdin(raw)) is None          # second identical handler
    other = _payload_bytes(tool_use_id="toolu_2", hook_event_name="PreToolUse")
    assert hooklib.read_payload(_Stdin(other)) is not None    # next tool call runs again


def test_read_payload_claim_is_per_script_and_argv(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    raw = _payload_bytes(tool_use_id="toolu_9", hook_event_name="PreToolUse")
    monkeypatch.setattr(sys, "argv", ["guard.py", "check"])
    assert hooklib.read_payload(_Stdin(raw)) is not None
    monkeypatch.setattr(sys, "argv", ["guard.py", "track"])
    assert hooklib.read_payload(_Stdin(raw)) is not None
    monkeypatch.setattr(sys, "argv", ["other_guard.py", "check"])
    assert hooklib.read_payload(_Stdin(raw)) is not None


def test_read_payload_never_dedupes_without_tool_use_id(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    raw = _payload_bytes(hook_event_name="SessionStart")
    assert hooklib.read_payload(_Stdin(raw)) is not None
    assert hooklib.read_payload(_Stdin(raw)) is not None


def test_read_payload_runs_when_claim_store_is_unusable(tmp_path, monkeypatch):
    blocker = tmp_path / "file-not-dir"
    blocker.write_text("x")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(blocker))  # makedirs under a file fails
    raw = _payload_bytes(tool_use_id="toolu_3", hook_event_name="PreToolUse")
    assert hooklib.read_payload(_Stdin(raw)) is not None
    assert hooklib.read_payload(_Stdin(raw)) is not None      # fails open: runs, never skips


def test_parallel_duplicates_yield_exactly_one_runner(tmp_path):
    script = tmp_path / "g.py"
    script.write_text(textwrap.dedent(f"""
        import sys; sys.path.insert(0, {os.path.dirname(hooklib.__file__)!r})
        import hooklib
        sys.exit(0 if hooklib.read_payload() is not None else 3)
    """), encoding="utf-8")
    env = dict(os.environ, CLAUDE_PLUGIN_DATA=str(tmp_path / "data"))
    raw = _payload_bytes(tool_use_id="toolu_par", hook_event_name="PreToolUse")
    procs = [subprocess.Popen([sys.executable, str(script)], stdin=subprocess.PIPE, env=env) for _ in range(6)]
    for p in procs:
        assert p.stdin is not None
        p.stdin.write(raw)
        p.stdin.close()
    codes = sorted(p.wait(timeout=30) for p in procs)
    assert codes == [0, 3, 3, 3, 3, 3]


def test_tool_input_is_safe_on_bad_shapes():
    assert hooklib.tool_input({"tool_input": {"a": 1}}) == {"a": 1}
    for bad in (None, [], {"tool_input": 5}, {}):
        assert hooklib.tool_input(bad) == {}


def test_emitters_write_hook_specific_output(capsys):
    hooklib.ask("confirm the drop")
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out == {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                   "permissionDecisionReason": "confirm the drop"}
    hooklib.deny("no", event="PreToolUse")
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    hooklib.context("SessionStart", "note")
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"] == "note"


def test_guard_mode_defaults_to_advise():
    assert hooklib.guard_mode(environ={}) == "advise"
    assert hooklib.guard_mode(env="X_MODE", environ={}) == "advise"


def test_guard_mode_env_beats_option():
    environ = {"X_MODE": "ask", "CLAUDE_PLUGIN_OPTION_GUARD_MODE": "off"}
    assert hooklib.guard_mode(env="X_MODE", environ=environ) == "ask"
    assert hooklib.guard_mode(env="OTHER", environ=environ) == "off"


def test_guard_mode_reads_a_named_option():
    environ = {"CLAUDE_PLUGIN_OPTION_TEST_SCOPE_GUARD": "Enforce"}
    assert hooklib.guard_mode(option="test_scope_guard", environ=environ) == "deny"


def test_guard_mode_typo_never_tightens():
    # An unknown value falls through to the next source and finally the default; the old
    # agent-safety bug was a typo landing on the strictest mode.
    for bad in ("nonee", "strict", " ", "yes please"):
        assert hooklib.guard_mode(env="X_MODE", environ={"X_MODE": bad}) == "advise"
    environ = {"X_MODE": "garbage", "CLAUDE_PLUGIN_OPTION_GUARD_MODE": "ask"}
    assert hooklib.guard_mode(env="X_MODE", environ=environ) == "ask"


def test_norm_mode_aliases():
    expected = {"advise": "advise", "warn": "advise", "confirm": "ask", "ASK": "ask",
                "block": "deny", "enforce": "deny", "false": "off", "0": "off", "off": "off"}
    for raw, mode in expected.items():
        assert hooklib.norm_mode(raw) == mode, raw
    assert hooklib.norm_mode(None) is None
    assert hooklib.norm_mode(5) is None


def test_gate_default_only_adds_context(capsys, monkeypatch):
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_GUARD_MODE", raising=False)
    assert hooklib.gate("drops db shop") == "advise"
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out == {"hookEventName": "PreToolUse", "additionalContext": "drops db shop"}
    assert "permissionDecision" not in out


def test_gate_follows_each_mode(capsys, monkeypatch):
    monkeypatch.setenv("X_MODE", "ask")
    assert hooklib.gate("r", env="X_MODE") == "ask"
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert hooklib.gate("r", mode="deny") == "deny"
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert hooklib.gate("r", mode="off") == "off"
    assert capsys.readouterr().out == ""


def test_rail_refuses_whatever_the_mode(capsys, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_GUARD_MODE", "off")
    hooklib.rail("secret file into git")
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    hooklib.rail("index lock held", ask_user=True)
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_emit_survives_a_cp1252_stdout(tmp_path):
    script = tmp_path / "e.py"
    script.write_text(textwrap.dedent(f"""
        import sys; sys.path.insert(0, {os.path.dirname(hooklib.__file__)!r})
        import hooklib
        hooklib.ask("حذف قاعدة البيانات؟")
    """), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, env=env, timeout=20)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.decode("ascii"))
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "حذف قاعدة البيانات؟"


def test_redact_masks_common_secret_shapes():
    samples = [
        "token ghp_" + "a" * 36,
        "key sk-ant-" + "b" * 30,
        "AKIA" + "C" * 16,
        "Authorization: Bearer " + "d" * 24,
        "password=hunter2secret",
        "postgres://user:s3cretpass@db.example.com/app",
        "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12,
    ]
    for s in samples:
        out = hooklib.redact(s)
        assert "[REDACTED]" in out, s
    assert hooklib.redact("postgres://user:s3cretpass@db/app") == "postgres://user:[REDACTED]@db/app"
    assert hooklib.redact("password=hunter2secret") == "password=[REDACTED]"
    assert hooklib.redact("nothing secret here") == "nothing secret here"


def test_run_fails_open_on_exception(tmp_path):
    script = tmp_path / "h.py"
    script.write_text(textwrap.dedent(f"""
        import sys; sys.path.insert(0, {os.path.dirname(hooklib.__file__)!r})
        import hooklib
        def main():
            raise RuntimeError("boom")
        hooklib.run(main)
    """), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, timeout=20)
    assert proc.returncode == 0
    assert proc.stdout == b""


def test_watchdog_exits_zero(tmp_path):
    script = tmp_path / "w.py"
    script.write_text(textwrap.dedent(f"""
        import sys, time; sys.path.insert(0, {os.path.dirname(hooklib.__file__)!r})
        import hooklib
        hooklib.watchdog(0.2)
        time.sleep(5)
        sys.exit(3)
    """), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, timeout=20)
    assert proc.returncode == 0
