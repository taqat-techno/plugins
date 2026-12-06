"""Offline checks for the portable hook launcher in hooks/hooks.json.

Every python hook is launched through one POSIX-sh snippet:

    s="${CLAUDE_PLUGIN_ROOT}/hooks/<script>.py"; [ -f "$s" ] || exit 0;
    for c in python3 python py; do command -v $c ... ; $c "$s" ...;
    r=$?; [ $r -eq 49 ] || exit $r; done; exit 0

These tests prove the properties the launcher exists for:
  * the plugin root is quoted, so a path containing a space still runs the hook
    (unquoted, python got a truncated path and exited 2 -> every call blocked);
  * an unresolved root / missing script exits 0, never 2 (2 is the blocking code);
  * the hook's own exit code (e.g. a deliberate 2) is propagated unchanged;
  * no python on PATH exits 0 instead of erroring.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOKS_JSON = PLUGIN_ROOT / "hooks" / "hooks.json"
SH = shutil.which("sh")
SCRIPT_RE = re.compile(r'"\$\{CLAUDE_PLUGIN_ROOT\}/hooks/([^"]+\.py)"')


def _command_hooks():
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    for event, groups in data.get("hooks", {}).items():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("type") == "command":
                    yield event, hook["command"]


def _run(command, root, path=None, cwd=None):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(root))
    env.pop("CLAUDE_PROJECT_DIR", None)
    if path is not None:
        env["PATH"] = path
    return subprocess.run([SH, "-c", command], input=b'{"prompt": "\xd8\xb9"}',
                          env=env, capture_output=True, timeout=60, cwd=cwd)


class HookLauncherTests(unittest.TestCase):
    def test_hooks_exist(self):
        self.assertTrue(list(_command_hooks()), "no command hooks found")

    def test_root_always_quoted_and_launcher_used(self):
        for event, cmd in _command_hooks():
            with self.subTest(event=event):
                for m in re.finditer(r"\$\{CLAUDE_PLUGIN_ROOT\}", cmd):
                    self.assertEqual(cmd[m.start() - 1], '"', f"unquoted root: {cmd}")
                self.assertIn("for c in python3 python py", cmd)

    def test_referenced_scripts_exist(self):
        for event, cmd in _command_hooks():
            with self.subTest(event=event):
                m = SCRIPT_RE.search(cmd)
                self.assertIsNotNone(m, cmd)
                self.assertTrue((PLUGIN_ROOT / "hooks" / m.group(1)).is_file(), m.group(1))

    @unittest.skipUnless(SH, "sh not available")
    def test_unresolved_root_exits_zero(self):
        for event, cmd in _command_hooks():
            with self.subTest(event=event):
                self.assertEqual(_run(cmd, "/nonexistent/plugin root").returncode, 0)

    @unittest.skipUnless(SH, "sh not available")
    def test_space_in_root_runs_hook_and_propagates_exit_code(self):
        for event, cmd in _command_hooks():
            rel = SCRIPT_RE.search(cmd).group(1)
            with self.subTest(event=event), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp) / "plugin root with space"
                stub = root / "hooks" / rel
                stub.parent.mkdir(parents=True)
                stub.write_text("import sys\nsys.stdin.buffer.read()\nsys.exit(2)\n", encoding="utf-8")
                # The shell gate only starts Python in a project that has a qa-browser config.
                project = pathlib.Path(tmp) / "project"
                project.mkdir()
                (project / ".qa-browser.local.json").write_text("{}", encoding="utf-8")
                self.assertEqual(_run(cmd, root, cwd=str(project)).returncode, 2)

    @unittest.skipUnless(SH, "sh not available")
    def test_no_python_on_path_exits_zero(self):
        with tempfile.TemporaryDirectory() as empty:
            for event, cmd in _command_hooks():
                with self.subTest(event=event):
                    self.assertEqual(_run(cmd, PLUGIN_ROOT, path=empty).returncode, 0)


@unittest.skipUnless(SH, "sh not available")
class ShellGateStartsPythonOnlyWithAConfig(unittest.TestCase):
    """The Bash/PowerShell gate runs on every shell command, so it must not start Python
    where the project has no qa-browser config. The stub leaves a marker when it runs."""

    def _command(self):
        data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        groups = [g for g in data["hooks"]["PreToolUse"] if g["matcher"] == "^(Bash|PowerShell)$"]
        self.assertEqual(len(groups), 1)
        return groups[0]["hooks"][0]["command"]

    def _run(self, tmp, cwd, project_dir=None, logical=False):
        root = pathlib.Path(tmp) / "plugin"
        stub = root / "hooks" / "pre_navigate_prod_gate.py"
        stub.parent.mkdir(parents=True, exist_ok=True)
        marker = pathlib.Path(tmp) / "ran"
        stub.write_text("import sys, pathlib\nsys.stdin.buffer.read()\n"
                        f"pathlib.Path(r'{marker}').write_text('x')\nsys.exit(2)\n", encoding="utf-8")
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(root))
        env.pop("CLAUDE_PROJECT_DIR", None)
        if project_dir:
            env["CLAUDE_PROJECT_DIR"] = str(project_dir)
        command = self._command()
        if logical:
            # Enter the folder by its link name inside the shell, so $PWD keeps the logical path.
            env["QA_TEST_CWD"] = str(cwd).replace("\\", "/")
            command = 'cd "$QA_TEST_CWD" && { ' + command + '; }'
        r = subprocess.run([SH, "-c", command], input=b"{}", env=env, cwd=str(cwd),
                           capture_output=True, timeout=60)
        return r.returncode, marker.exists()

    def test_no_config_anywhere_does_not_start_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp) / "work"
            work.mkdir()
            self.assertEqual(self._run(tmp, work), (0, False))

    def test_config_in_the_working_folder_starts_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp) / "work"
            work.mkdir()
            (work / ".qa-browser.local.json").write_text("{}", encoding="utf-8")
            self.assertEqual(self._run(tmp, work), (2, True))

    def test_config_in_a_parent_folder_starts_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            deep = pathlib.Path(tmp) / "work" / "a" / "b"
            deep.mkdir(parents=True)
            (pathlib.Path(tmp) / "work" / ".qa-browser.local.json").write_text("{}", encoding="utf-8")
            self.assertEqual(self._run(tmp, deep), (2, True))

    def test_config_above_the_real_path_of_a_symlinked_folder_starts_the_gate(self):
        """The Python gate resolves the real path. A working folder reached through a link must
        not hide a config that sits above the folder's real location."""
        with tempfile.TemporaryDirectory() as tmp:
            real = pathlib.Path(tmp) / "real" / "app"
            real.mkdir(parents=True)
            (pathlib.Path(tmp) / "real" / ".qa-browser.local.json").write_text("{}", encoding="utf-8")
            links = pathlib.Path(tmp) / "links"
            links.mkdir()
            link = links / "app"
            try:
                os.symlink(real, link, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("cannot create a directory symlink here")
            code, ran = self._run(tmp, link, logical=True)
            self.assertEqual((code, ran), (2, True))

    def test_config_in_the_project_folder_starts_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp) / "elsewhere"
            work.mkdir()
            project = pathlib.Path(tmp) / "project"
            project.mkdir()
            (project / ".qa-browser.local.json").write_text("{}", encoding="utf-8")
            self.assertEqual(self._run(tmp, work, project_dir=project), (2, True))


if __name__ == "__main__":
    unittest.main()
