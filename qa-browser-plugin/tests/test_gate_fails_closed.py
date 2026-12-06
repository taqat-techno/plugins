"""The production gate must not let an action through when the gate itself cannot run.

Before this, a crash, the 4.5 s watchdog and a missing interpreter all ended in exit 0 with no
output, so the navigation ran unchecked. In a project that has a qa-browser config the user is
now asked. With no config there is nothing to protect, and the gate stays silent.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOKS = PLUGIN_ROOT / "hooks"
CONFIG = ".qa-browser.local.json"
SH = shutil.which("sh")


def _snippet(body: str) -> subprocess.CompletedProcess:
    code = ("import sys, time\n"
            f"sys.path.insert(0, r'{HOOKS}')\n"
            "import pre_navigate_prod_gate as g\n" + body)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=30)


def _decision(stdout: bytes):
    text = stdout.decode("utf-8").strip()
    return json.loads(text)["hookSpecificOutput"]["permissionDecision"] if text else None


class CrashAndTimeout(unittest.TestCase):
    def test_crash_asks_when_the_project_uses_qa_browser(self):
        r = _snippet("g._ARMED['on'] = True\n"
                     "def boom():\n    raise RuntimeError('x')\n"
                     "g.main = boom\ng._run()\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(_decision(r.stdout), "ask")

    def test_crash_is_silent_without_a_config(self):
        r = _snippet("def boom():\n    raise RuntimeError('x')\n"
                     "g.main = boom\ng._run()\n")
        self.assertEqual((r.returncode, r.stdout), (0, b""))

    def test_timeout_asks_when_the_project_uses_qa_browser(self):
        r = _snippet("g._ARMED['on'] = True\ng._watchdog(0.2)\ntime.sleep(10)\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(_decision(r.stdout), "ask")

    def test_timeout_is_silent_without_a_config(self):
        r = _snippet("g._watchdog(0.2)\ntime.sleep(10)\n")
        self.assertEqual((r.returncode, r.stdout), (0, b""))

    def test_block_exit_code_is_kept(self):
        r = _snippet("g.main = lambda: 2\ng._run()\n")
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(SH, "sh not available")
class Launcher(unittest.TestCase):
    """The shell wrapper of the browser-tool matcher, when the script cannot start."""

    def _command(self):
        data = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
        nav = [g for g in data["hooks"]["PreToolUse"] if "navigate" in g["matcher"]]
        self.assertEqual(len(nav), 1)
        return nav[0]["hooks"][0]["command"]

    def _run(self, cwd):
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT="/nonexistent/plugin root")
        env.pop("CLAUDE_PROJECT_DIR", None)
        return subprocess.run([SH, "-c", self._command()], input=b"{}", env=env, cwd=cwd,
                              capture_output=True, timeout=60)

    def test_missing_script_asks_in_a_qa_browser_project(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, CONFIG).write_text("{}", encoding="utf-8")
            r = self._run(d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(_decision(r.stdout), "ask")

    def test_missing_script_is_silent_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._run(d)
        self.assertEqual((r.returncode, r.stdout), (0, b""))


if __name__ == "__main__":
    unittest.main()
