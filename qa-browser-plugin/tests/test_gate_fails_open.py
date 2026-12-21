"""The production gate fails open (PLUGIN_STANDARDS 1.5).

Up to 0.9.11 a crash, the 4.5 s watchdog or a missing interpreter asked the user in a project
that had a qa-browser config. Since 0.10.0 none of them stops the agent: each ends in exit 0
with no output, as if the hook were not installed.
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
GATE = HOOKS / "pre_navigate_prod_gate.py"
CONFIG = ".qa-browser.local.json"
SH = shutil.which("sh")


class CrashAndTimeout(unittest.TestCase):
    def test_crash_is_silent_even_in_a_qa_browser_project(self):
        code = ("import sys\n"
                f"sys.path.insert(0, r'{HOOKS}')\n"
                "import pre_navigate_prod_gate as g\n"
                "def boom():\n    raise RuntimeError('x')\n"
                "g.hooklib.run(boom)\n")
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, CONFIG).write_text('{"productionHosts": ["app.example.com"]}',
                                               encoding="utf-8")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, cwd=d,
                               timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, b""), r.stderr)

    def test_main_runs_under_the_fail_open_runner(self):
        text = GATE.read_text(encoding="utf-8")
        self.assertIn("hooklib.run(main)", text)
        self.assertIn("hooklib.watchdog(", text)
        self.assertNotIn("_ARMED", text)

    def test_timeout_is_silent_even_in_a_qa_browser_project(self):
        # stdin is never closed, so the read blocks until the watchdog fires.
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, CONFIG).write_text('{"productionHosts": ["app.example.com"]}',
                                               encoding="utf-8")
            p = subprocess.Popen([sys.executable, str(GATE)], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=d, env=env)
            try:
                p.wait(timeout=30)
                out = p.stdout.read()
            finally:
                p.stdin.close()
                p.stdout.close()
                p.stderr.close()
        self.assertEqual((p.returncode, out), (0, b""))


@unittest.skipUnless(SH, "sh not available")
class Launcher(unittest.TestCase):
    """The shell wrapper of the browser-tool matcher, when the script cannot start."""

    def _command(self):
        data = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
        nav = [g for g in data["hooks"]["PreToolUse"] if "navigate" in g["matcher"]]
        self.assertEqual(len(nav), 1)
        return nav[0]["hooks"][0]["command"]

    def test_launcher_writes_no_decision_itself(self):
        self.assertNotIn("permissionDecision", self._command())

    def _run(self, cwd):
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT="/nonexistent/plugin root")
        env.pop("CLAUDE_PROJECT_DIR", None)
        return subprocess.run([SH, "-c", self._command()], input=b"{}", env=env, cwd=cwd,
                              capture_output=True, timeout=60)

    def test_missing_script_is_silent_in_a_qa_browser_project(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, CONFIG).write_text("{}", encoding="utf-8")
            r = self._run(d)
        self.assertEqual((r.returncode, r.stdout), (0, b""))

    def test_missing_script_is_silent_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._run(d)
        self.assertEqual((r.returncode, r.stdout), (0, b""))


if __name__ == "__main__":
    unittest.main()
