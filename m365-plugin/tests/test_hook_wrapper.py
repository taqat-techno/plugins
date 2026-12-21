"""The shell wrapper in hooks.json fails OPEN: if the script or Python cannot run, the call proceeds with no output."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent


def _bash():
    if os.name == "nt":  # the WSL launcher in System32 cannot see Windows paths; use Git for Windows' bash
        for root in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", "") + "/Programs"):
            cand = Path(root) / "Git" / "bin" / "bash.exe"
            if root and cand.is_file():
                return str(cand)
        return None
    return shutil.which("bash")


BASH = _bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="no POSIX shell available")


def _command():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    return hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


def _run(root, path_dirs, stdin=b"{}"):
    env = {k: v for k, v in os.environ.items() if k != "PATH" and not k.startswith(("M365_", "CLAUDE_PLUGIN_OPTION_"))}
    env["CLAUDE_PLUGIN_ROOT"] = Path(root).as_posix()
    env["PATH"] = os.pathsep.join(path_dirs)
    r = subprocess.run([BASH, "-c", _command()], input=stdin, capture_output=True, env=env, timeout=30)
    return r


def _fake(bindir, name, code):
    p = Path(bindir) / name
    p.write_bytes(f"#!/bin/sh\nexit {code}\n".encode("utf-8"))
    p.chmod(0o755)


def test_script_missing_lets_the_call_through(tmp_path):
    r = _run(tmp_path, [str(tmp_path)])
    assert r.returncode == 0 and r.stdout == b""


def test_no_python_anywhere_lets_the_call_through(tmp_path):
    (tmp_path / "hooks").mkdir()
    shutil.copy(PLUGIN / "hooks" / "pre_write_confirm.py", tmp_path / "hooks")
    empty = tmp_path / "empty"; empty.mkdir()
    r = _run(tmp_path, [str(empty)])
    assert r.returncode == 0 and r.stdout == b""


def test_a_stub_interpreter_is_skipped_and_nothing_asks(tmp_path):
    (tmp_path / "hooks").mkdir()
    shutil.copy(PLUGIN / "hooks" / "pre_write_confirm.py", tmp_path / "hooks")
    bindir = tmp_path / "bin"; bindir.mkdir()
    for n in ("python3", "python", "py"):
        _fake(bindir, n, 49)
    r = _run(tmp_path, [str(bindir)])
    assert r.returncode == 0 and b"permissionDecision" not in r.stdout


def test_normal_run_prints_the_scripts_note():
    real = Path(shutil.which("python3") or shutil.which("python") or "")
    if not real.name:
        pytest.skip("no python on PATH")
    payload = json.dumps({"tool_name": "mcp__plugin_m365_m365__email_send_draft", "tool_input": {"draft_id": "D-77"}}).encode("utf-8")
    r = _run(PLUGIN, [str(real.parent), os.path.dirname(BASH)], stdin=payload)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert "permissionDecision" not in out and "D-77" in out["additionalContext"]
