"""The trigger words in the launcher's keyword list (hooks.json, matched in any letter case) decide whether release_push_guard.py starts at all.

They were narrowed from broad words (`git`, `gh`) to the words the script acts on, and that was
proven by replaying 12,410 real commands through the script with zero lost catches. These
lists keep it that way: every command shape the script acts on must still start it, and common
unrelated commands must not.
"""
import json
import re
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPT = "release_push_guard.py"
MARK = ''

MUST_START = ['git push origin v1.2.0', 'git push --tags', 'git push --mirror', 'git -C repo push origin main', 'git Push origin v1', 'git PUSH origin v1', 'gh release create v1.0.0', 'gh release delete v1.0.0']
MUST_NOT_START = ['git status', 'git log --oneline', 'gh pr list', 'ls high/right/light', 'git commit -m x']


def _bash_words():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    words = []
    for entry in data["hooks"]["PreToolUse"]:
        for hook in entry["hooks"]:
            command = hook.get("command") or ""
            if SCRIPT in command and MARK in command:
                assert "if" not in hook, "one gated registration, no `if` variants"
                m = re.search(r"for w in ((?:'[^']+' ?)+); do case", command)
                if m:
                    words += re.findall(r"'([^']+)'", m.group(1))
    assert words, "no trigger words found for " + SCRIPT
    return words


WORDS = _bash_words()


@pytest.mark.parametrize("command", MUST_START)
def test_a_command_the_guard_acts_on_starts_it(command):
    assert any(w in command.lower() for w in WORDS), command


@pytest.mark.parametrize("command", MUST_NOT_START)
def test_an_unrelated_command_does_not_start_it(command):
    assert not any(w in command.lower() for w in WORDS), [w for w in WORDS if w in command.lower()]
