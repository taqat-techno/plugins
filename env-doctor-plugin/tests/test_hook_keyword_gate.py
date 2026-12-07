"""The shell keyword gate in hooks/hooks.json: one registration per guard, Python only on a match.

Why it exists: a per-handler `if` such as `Bash(*pytest*)` does not filter a command Claude Code
cannot split into subcommands (a `$var`, `$(...)`, a loop, a heredoc): the hook runs "regardless of
the pattern". With one registration per trigger word and case variant, a single such command
started every variant at once, about a hundred shell and Python processes, and on a slow machine
they all ran past their timeout.

So each guard is registered once, with no `if`. The launcher reads the payload in the shell, looks
for the guard's trigger words in any letter case, with quotes, backslashes and backticks stripped
first (the shell would run `g"i"t` as `git`), and starts Python only when one is present. A payload
over 8000 characters always starts Python.
These tests keep that true:
  * no shell-tool hook carries an `if`, and no script is registered twice in a group;
  * a payload without a trigger word exits 0 and never starts the script;
  * a payload with a trigger word, in any case, starts the script with the payload unchanged.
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
BASH = shutil.which("bash")
SCRIPT_RE = re.compile(r'"\$\{CLAUDE_PLUGIN_ROOT\}/hooks/([^"]+\.py)"')
WORDS_RE = re.compile(r"for w in ((?:'[^']+' ?)+); do ")
SHELL_TOOLS = ("Bash", "PowerShell")
STUB = ("import os, sys\n"
        "data = sys.stdin.buffer.read()\n"
        "open(os.environ['GATE_MARKER'], 'wb').write(data)\n"
        "sys.exit(3)\n")


def _groups():
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    for event, groups in data.get("hooks", {}).items():
        for group in groups:
            yield event, group


def _gated():
    """(event, command, words) for every hook that has the keyword gate."""
    for event, group in _groups():
        for hook in group.get("hooks", []):
            m = WORDS_RE.search(hook.get("command") or "")
            if m:
                yield event, hook["command"], re.findall(r"'([^']+)'", m.group(1))


def _run(command, payload):
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "plugin root"
        stub = root / "hooks" / SCRIPT_RE.search(command).group(1)
        stub.parent.mkdir(parents=True)
        stub.write_text(STUB, encoding="utf-8")
        marker = pathlib.Path(tmp) / "marker"
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(root), GATE_MARKER=str(marker))
        proc = subprocess.run([BASH, "-c", command], input=payload, env=env,
                              capture_output=True, timeout=60)
        return proc.returncode, (marker.read_bytes() if marker.exists() else None)


class KeywordGateTests(unittest.TestCase):
    def test_this_plugin_has_gated_hooks(self):
        self.assertTrue(list(_gated()), "no hook with a keyword gate found")

    def test_no_shell_tool_hook_uses_an_if_filter(self):
        for event, group in _groups():
            for hook in group.get("hooks", []):
                cond = hook.get("if") or ""
                self.assertFalse(cond.startswith(tuple(t + "(" for t in SHELL_TOOLS)),
                                 f"{event}: `if` {cond!r} does not filter unsplittable commands and "
                                 "multiplies processes; put the word in the launcher's keyword list")

    def test_a_script_is_registered_once_per_group(self):
        for event, group in _groups():
            scripts = [m.group(1) + "|" + (h.get("command") or "").split('"$s"')[-1]
                       for h in group.get("hooks", [])
                       for m in [SCRIPT_RE.search(h.get("command") or "")] if m]
            self.assertEqual(len(scripts), len(set(scripts)), f"{event}/{group.get('matcher')}: {scripts}")

    def test_words_are_lowercase_and_plain(self):
        # `*` inside a word stands for any text (`run*dev` covers `run  dev` and a tab).
        for event, _, words in _gated():
            for w in words:
                self.assertRegex(w, r"^[a-z0-9 ._:*-]+$", f"{event}: {w!r}")

    @unittest.skipUnless(BASH, "bash not available")
    def test_payload_without_a_trigger_word_never_starts_python(self):
        payload = json.dumps({"tool_name": "Bash", "cwd": "/x", "tool_input": {
            "command": 'W="/tmp/a"; for d in a b; do cat "$W/$d"; done'}}).encode("utf-8")
        for event, cmd, _ in _gated():
            with self.subTest(event=event):
                code, seen = _run(cmd, payload)
                self.assertEqual(code, 0)
                self.assertIsNone(seen, "the script started although no trigger word was present")

    @unittest.skipUnless(BASH, "bash not available")
    def test_a_trigger_word_broken_up_by_quoting_still_starts_python(self):
        # The shell would run these as the plain word, so the gate strips quotes, backslashes
        # and backticks before it looks. (In the JSON payload a quote is written as \".)
        for event, cmd, words in _gated():
            word = words[0].replace("*", " ")
            if len(word) < 2:
                continue
            a, b = word[0], word[1:]
            for shown in (f'{a}"{b[0]}"{b[1:]}', f"{a}'{b[0]}'{b[1:]}", f"{a}\\{b}", f"{a}``{b}",
                          f'"{a}"\'{b}\''):
                payload = json.dumps({"tool_name": "Bash", "tool_input": {
                    "command": f"x=1; {shown} --flag"}}).encode("utf-8")
                with self.subTest(event=event, word=shown):
                    code, seen = _run(cmd, payload)
                    self.assertEqual(code, 3)
                    self.assertEqual(seen, payload)

    @unittest.skipUnless(BASH, "bash not available")
    def test_a_large_payload_always_starts_python(self):
        # Stripping is slow on a very large payload, so above 8000 characters the gate does not
        # decide: the script starts and decides for itself.
        payload = json.dumps({"tool_name": "Bash", "tool_input": {
            "command": "cat > f <<'EOF'\n" + "zzzz zzzz\n" * 900 + "EOF"}}).encode("utf-8")
        self.assertGreater(len(payload), 8000)
        for event, cmd, _ in _gated():
            with self.subTest(event=event):
                code, seen = _run(cmd, payload)
                self.assertEqual(code, 3)
                self.assertEqual(seen, payload)

    @unittest.skipUnless(BASH, "bash not available")
    def test_empty_payload_exits_zero(self):
        for event, cmd, _ in _gated():
            with self.subTest(event=event):
                self.assertEqual(_run(cmd, b""), (0, None))

    @unittest.skipUnless(BASH, "bash not available")
    def test_every_trigger_word_in_any_case_starts_python_with_the_payload_unchanged(self):
        for event, cmd, words in _gated():
            for word in words:
                plain = word.replace("*", " ")
                for shown in (plain, plain.upper(), plain.capitalize(), word.replace("*", "\t  ")):
                    payload = json.dumps({"tool_name": "Bash", "tool_input": {
                        "command": f"echo ع 'q' \"d\" \\ $x; {shown} --flag\nsecond line"}},
                        ensure_ascii=False).encode("utf-8")
                    with self.subTest(event=event, word=shown):
                        code, seen = _run(cmd, payload)
                        self.assertEqual(code, 3, "the script's own exit code must be passed on")
                        self.assertEqual(seen, payload)


if __name__ == "__main__":
    unittest.main()
