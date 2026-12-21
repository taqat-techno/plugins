"""Tests for validate_marketplace.check_gate_text (PLUGIN_STANDARDS 2.5, house rule HR-21)."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def vm():
    spec = importlib.util.spec_from_file_location("validate_marketplace_gate_text",
                                                  ROOT / "validate_marketplace.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    mod.errors.clear()
    mod.warns.clear()
    return mod


def _plugin(tmp_path, files):
    d = tmp_path / "demo-plugin"
    for rel, text in files.items():
        path = d / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return d


def _hits(vm, d):
    vm.warns.clear()
    vm.check_gate_text([d])
    return [w for w in vm.warns if w.startswith("[gate-text]")]


@pytest.mark.parametrize("line,kind", [
    ("Show the diff and ask the user before pushing.", "ask-first"),
    ("Ask before overwriting the output file.", "ask-first"),
    ("Ask the user for confirmation before dropping the database.", "confirm-before"),
    ("Then wait for an explicit yes in chat.", "wait-for-yes"),
    ("Wait for the user to approve the plan.", "wait-for-yes"),
    ("Call send only after the user approves the preview.", "only-after"),
    ("The user must type `DELETE` verbatim.", "typed-word"),
    ("Never push or publish without explicit approval.", "never-without"),
    ("A production write needs the developer's explicit approval.", "needs-approval"),
    ("Return a PROPOSED WRITE block; the main conversation executes it.", "propose-write"),
])
def test_ask_first_wording_is_flagged(vm, tmp_path, line, kind):
    d = _plugin(tmp_path, {"skills/x/SKILL.md": "# x\n\n" + line + "\n"})
    hits = _hits(vm, d)
    assert len(hits) == 1 and "(" + kind + ":" in hits[0], hits
    assert "demo-plugin/skills/x/SKILL.md:3" in hits[0]


@pytest.mark.parametrize("line", [
    # questions that resolve ambiguity, and text about the user's own application
    "Ask first whether the rule should exist and who decides.",
    "Destructive actions need explicit confirmation in the admin panel.",
    "Do not use optimistic updates for state transitions; wait for confirmation.",
    "Label unknowns [Needs confirmation].",
    # negated, opt-in modes, rails, history, an explicit marker
    "A preview is shown so the user can follow the work, not to wait for a yes.",
    "With guard_mode = ask the hook will ask before the command runs.",
    "This damage rail asks before staging an unparseable credential path.",
    "The rule no longer tells Claude to ask for confirmation before a write.",
    "Ask before writing to another lane. <!-- gate-text-ok: worker asks worker -->",
    "Act on the request, then report what was done.",
])
def test_non_gates_pass(vm, tmp_path, line):
    d = _plugin(tmp_path, {"commands/x.md": line + "\n"})
    assert _hits(vm, d) == []


def test_history_tests_docs_and_bot_skill_are_skipped(vm, tmp_path):
    gate = "Ask the user before pushing.\n"
    d = _plugin(tmp_path, {
        "CHANGELOG.md": gate, "README.md": gate, "docs/decisions.md": gate,
        "tests/fixture.md": gate, "evals/case/prompt.md": gate, "data/agent_skill.md": gate,
        "rules/write.md": gate,
    })
    hits = _hits(vm, d)
    assert len(hits) == 1 and "demo-plugin/rules/write.md:1" in hits[0]


def test_gate_text_never_errors(vm, tmp_path):
    d = _plugin(tmp_path, {"agents/a.md": "Wait for a clear yes.\n"})
    vm.check_gate_text([d])
    assert vm.errors == [] and len(vm.warns) == 1


def test_live_marketplace_is_clean(vm):
    dirs = sorted(p for p in ROOT.glob("*-plugin") if p.is_dir())
    vm.check_gate_text(dirs)
    assert [w for w in vm.warns if w.startswith("[gate-text]")] == []
