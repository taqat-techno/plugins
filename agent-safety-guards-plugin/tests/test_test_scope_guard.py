"""End-to-end tests for hooks/test_scope_guard.py.

Runs the hook exactly as Claude Code does: a subprocess fed a JSON payload on stdin.
Run with:  python -m pytest agent-safety-guards-plugin/tests  (or python -m unittest)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "test_scope_guard.py")


def run_hook(mode, payload, data_dir, extra_env=None, raw=None):
    env = dict(os.environ, CLAUDE_PLUGIN_DATA=data_dir)
    for key in ("TEST_SCOPE_GUARD", "CLAUDE_PLUGIN_OPTION_GUARD_MODE", "CLAUDE_PLUGIN_OPTION_TEST_SCOPE_GUARD"):
        env.pop(key, None)
    env.update(extra_env or {})
    stdin = raw if raw is not None else json.dumps(payload)
    proc = subprocess.run([sys.executable, HOOK, mode], input=stdin.encode("utf-8"),
                          capture_output=True, env=env, timeout=20)
    return proc


def bash(command, session="s1"):
    return {"session_id": session, "tool_name": "Bash", "tool_input": {"command": command}}


class TestScopeGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def decision(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout.decode("utf-8").strip()
        return json.loads(out)["hookSpecificOutput"] if out else None

    def test_self_test_table_passes(self):
        proc = subprocess.run([sys.executable, HOOK, "--self-test"], capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout.decode())

    def test_deny_mode_denies_with_changed_files_and_no_override_token(self):
        for path in ("app/orders/models.py", "app/orders/tests/test_orders.py"):
            track = run_hook("track", {"session_id": "s1", "tool_name": "Edit",
                                       "tool_input": {"file_path": path}}, self.data)
            self.assertEqual(track.returncode, 0)
        out = self.decision(run_hook("check", bash("pytest -q"), self.data, {"TEST_SCOPE_GUARD": "deny"}))
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        reason = out["permissionDecisionReason"]
        self.assertIn("app/orders/models.py", reason)
        self.assertIn("pytest app/orders/tests/test_orders.py", reason)
        # PLUGIN_STANDARDS 1.6: never print an override the model could add itself.
        self.assertNotIn("FULL_SUITE", reason)

    def test_enforce_is_an_alias_of_deny(self):
        for key in ("TEST_SCOPE_GUARD", "CLAUDE_PLUGIN_OPTION_GUARD_MODE"):
            out = self.decision(run_hook("check", bash("pytest"), self.data, {key: "enforce"}))
            self.assertEqual(out["permissionDecision"], "deny", key)

    def test_scoped_run_passes_silently(self):
        self.assertIsNone(self.decision(run_hook("check", bash("pytest tests/test_a.py::test_x"), self.data)))

    def test_override_passes(self):
        self.assertIsNone(self.decision(run_hook("check", bash("FULL_SUITE=1 python manage.py test"), self.data)))
        self.assertIsNone(self.decision(run_hook("check", bash("$env:FULL_SUITE=1; npm test"), self.data)))

    def test_non_test_commands_pass(self):
        for command in ("git status", "grep -r pytest .", "python manage.py migrate", "ls"):
            self.assertIsNone(self.decision(run_hook("check", bash(command), self.data)), command)

    def test_disabled_by_env(self):
        proc = run_hook("check", bash("pytest"), self.data, {"TEST_SCOPE_GUARD": "off"})
        self.assertIsNone(self.decision(proc))

    def test_advise_mode_lets_the_run_happen_and_steers_the_next(self):
        run_hook("track", {"session_id": "s1", "tool_input": {"file_path": "shop/cart.py"}}, self.data)
        out = self.decision(run_hook("check", bash("pytest"), self.data, {"TEST_SCOPE_GUARD": "advise"}))
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", out, "advise mode must never deny")
        self.assertIn("shop/cart.py", out["additionalContext"])
        self.assertIn("WHOLE pytest test suite", out["additionalContext"])
        with open(os.path.join(self.data, "test-scope", "decisions.jsonl"), encoding="utf-8") as fh:
            self.assertIn("\"advise\"", fh.read())

    def test_default_mode_is_advise(self):
        """D-003/D-006: with no mode set, a whole-suite run is never stopped."""
        out = self.decision(run_hook("check", bash("pytest"), self.data))
        self.assertNotIn("permissionDecision", out)
        self.assertIn("Scoped alternative", out["additionalContext"])

    def test_advise_mode_is_silent_for_scoped_runs(self):
        proc = run_hook("check", bash("pytest tests/test_a.py"), self.data, {"TEST_SCOPE_GUARD": "advise"})
        self.assertIsNone(self.decision(proc))

    def test_unknown_mode_value_means_advise(self):
        """D-006: a typo never makes the guard stricter than its default."""
        for key in ("TEST_SCOPE_GUARD", "CLAUDE_PLUGIN_OPTION_GUARD_MODE"):
            out = self.decision(run_hook("check", bash("pytest"), self.data, {key: "banana"}))
            self.assertNotIn("permissionDecision", out, key)
            self.assertIn("additionalContext", out, key)

    def test_unknown_env_value_falls_through_to_the_option(self):
        out = self.decision(run_hook("check", bash("pytest"), self.data,
                                     {"TEST_SCOPE_GUARD": "banana", "CLAUDE_PLUGIN_OPTION_GUARD_MODE": "ask"}))
        self.assertEqual(out["permissionDecision"], "ask")

    def test_removed_option_name_is_ignored(self):
        """1.0.0 renamed the option test_scope_guard to guard_mode."""
        out = self.decision(run_hook("check", bash("pytest"), self.data,
                                     {"CLAUDE_PLUGIN_OPTION_TEST_SCOPE_GUARD": "enforce"}))
        self.assertNotIn("permissionDecision", out)

    def test_ask_mode_asks_instead_of_denying(self):
        """D-005: `ask` is its own mode (as in git-safety / release-safety), not enforce."""
        for key in ("TEST_SCOPE_GUARD", "CLAUDE_PLUGIN_OPTION_GUARD_MODE"):
            out = self.decision(run_hook("check", bash("pytest"), self.data,
                                         {"TEST_SCOPE_GUARD": "", "CLAUDE_PLUGIN_OPTION_GUARD_MODE": "",
                                          key: "ask"}))
            self.assertEqual(out["hookEventName"], "PreToolUse")
            self.assertEqual(out["permissionDecision"], "ask", key)
            self.assertIn("WHOLE pytest test suite", out["permissionDecisionReason"])
            self.assertIn("Scoped alternative", out["permissionDecisionReason"])

    def test_ask_mode_is_silent_for_scoped_info_and_override_runs(self):
        for command in ("pytest tests/test_a.py", "pytest --help", "FULL_SUITE=1 pytest", "git status"):
            proc = run_hook("check", bash(command), self.data, {"TEST_SCOPE_GUARD": "ask"})
            self.assertIsNone(self.decision(proc), command)

    def test_ask_mode_logs_ask_without_command_text(self):
        run_hook("check", bash("pytest --token=abc123"), self.data, {"TEST_SCOPE_GUARD": "ask"})
        with open(os.path.join(self.data, "test-scope", "decisions.jsonl"), encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("\"ask\"", content)
        self.assertNotIn("abc123", content)

    def test_fails_open_on_garbage(self):
        for raw in ("", "not json", "[1,2]", "{\"tool_input\": 5}"):
            proc = run_hook("check", None, self.data, raw=raw)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout.strip(), b"")

    def test_sessions_are_isolated(self):
        run_hook("track", {"session_id": "other", "tool_input": {"file_path": "x/secret_change.py"}}, self.data)
        out = self.decision(run_hook("check", bash("pytest", session="mine"), self.data, {"TEST_SCOPE_GUARD": "deny"}))
        self.assertNotIn("secret_change.py", out["permissionDecisionReason"])

    def test_decision_log_has_no_command_text(self):
        run_hook("check", bash("pytest --token=abc123"), self.data, {"TEST_SCOPE_GUARD": "deny"})
        with open(os.path.join(self.data, "test-scope", "decisions.jsonl"), encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("\"deny\"", content)
        self.assertNotIn("abc123", content)

    def test_non_ascii_payload_on_windows(self):
        proc = run_hook("check", bash("pytest  # تجربة"), self.data, {"TEST_SCOPE_GUARD": "deny"})
        self.assertEqual(self.decision(proc)["permissionDecision"], "deny")


class TestScopeGuardV06(unittest.TestCase):
    """ASG-P1-02 allowlist, env-prefix-only override, plugin options (run in deny mode,
    where a missed classification is easiest to see)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.enforce = {"TEST_SCOPE_GUARD": "deny"}

    def tearDown(self):
        self.tmp.cleanup()

    def out(self, command, extra=None):
        env = {"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "", "TEST_SCOPE_FULL_SCRIPTS": "",
               "CLAUDE_PLUGIN_OPTION_FULL_SUITE_SCRIPTS": ""}
        env.update(extra if extra is not None else self.enforce)
        proc = run_hook("check", bash(command), self.data, env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = proc.stdout.decode("utf-8").strip()
        return json.loads(text)["hookSpecificOutput"] if text else None

    def test_info_commands_are_never_denied(self):
        for command in ("pytest --help", "pytest --collect-only -q", "pytest --co", "npx jest --version",
                        "npx playwright test --list", "npm run test:unit", "npm run testing-docs"):
            self.assertIsNone(self.out(command), command)

    def test_override_only_counts_as_env_prefix(self):
        for command in ("FULL_SUITE=1 pytest", "env FULL_SUITE=1 npm test", "export FULL_SUITE=1; pytest"):
            self.assertIsNone(self.out(command), command)
        for command in ("pytest # FULL_SUITE=1", "echo FULL_SUITE=1; pytest", "echo 'FULL_SUITE=1' && npm test"):
            self.assertEqual(self.out(command)["permissionDecision"], "deny", command)

    def test_plugin_option_sets_mode_and_env_wins(self):
        self.assertEqual(self.out("pytest", {"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "deny"})
                         ["permissionDecision"], "deny")
        self.assertIsNone(self.out("pytest", {"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "deny",
                                              "TEST_SCOPE_GUARD": "off"}))
        self.assertIsNone(self.out("pytest", {"CLAUDE_PLUGIN_OPTION_GUARD_MODE": "off"}))

    def test_extra_full_suite_scripts(self):
        self.assertIsNone(self.out("npm run test:unit"))
        out = self.out("npm run test:unit", {"TEST_SCOPE_GUARD": "deny", "TEST_SCOPE_FULL_SCRIPTS": "test:unit"})
        self.assertEqual(out["permissionDecision"], "deny")

    def test_windows_backslash_interpreter_is_classified(self):
        out = self.out("C:\\venv\\Scripts\\python.exe -m pytest")
        self.assertEqual(out["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
