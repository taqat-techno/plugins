"""Tests for validate_marketplace.check_gate_default (PLUGIN_STANDARDS 1.6), offline."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def vm():
    spec = importlib.util.spec_from_file_location("validate_marketplace_under_test",
                                                  ROOT / "validate_marketplace.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    mod.errors.clear()
    mod.warns.clear()
    return mod


def _plugin(tmp_path, name="demo-plugin", script="", hooks_json=None, user_config=None):
    d = tmp_path / name
    (d / "hooks" / "_vendor").mkdir(parents=True)
    (d / ".claude-plugin").mkdir()
    manifest = {"name": name.replace("-plugin", ""), "version": "1.0.0"}
    if user_config is not None:
        manifest["userConfig"] = user_config
    (d / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (d / "hooks" / "guard.py").write_text(script, encoding="utf-8")
    # A vendored copy may call ask/deny freely; the check must ignore it.
    (d / "hooks" / "_vendor" / "hooklib.py").write_text("def ask(r):\n    deny(r)\nhooklib.ask('x')\n",
                                                        encoding="utf-8")
    if hooks_json is not None:
        (d / "hooks" / "hooks.json").write_text(json.dumps(hooks_json), encoding="utf-8")
    return d


def _findings(vm):
    return [m for m in vm.warns + vm.errors if m.startswith("[gate-default]")]


GATE_OPTION = {"guard_mode": {"type": "string", "title": "Guard mode", "description": "d",
                              "default": "advise"}}


def test_direct_ask_deny_and_exit_2_are_flagged(vm, tmp_path):
    d = _plugin(tmp_path, script="hooklib.ask('drop?')\nhooklib.deny('no')\n"
                                 "sys.exit(2)\n    return 2\n# Emits a permissionDecision only in ask mode.\n"
                                 "out = {'permissionDecision': 'ask'}\n")
    vm.check_gate_default([d])
    lines = sorted(int(m.split(":")[1].split()[0]) for m in _findings(vm))
    assert lines == [1, 2, 3, 4, 6]   # line 5 only names the key in prose


def test_gate_and_rail_and_exempt_lines_pass(vm, tmp_path):
    d = _plugin(tmp_path, user_config=GATE_OPTION,
                script="hooklib.gate('drops shop', env='DEMO_GUARD_MODE')\n"
                       "hooklib.rail('secret into git')\n"
                       "return 2  # gate-exempt: asyncRewake wakes the agent after the tool ran\n"
                       "# hooklib.ask('old code in a comment')\n")
    vm.check_gate_default([d])
    assert _findings(vm) == []


def test_gate_without_an_advise_default_option_is_flagged(vm, tmp_path):
    for config in (None, {"guard_mode": {"type": "string", "default": "ask"}},
                   {"other": {"type": "string", "default": "advise"}}):
        vm.warns.clear()
        vm.errors.clear()
        d = _plugin(tmp_path / str(len(str(config))), script="hooklib.gate('x')\n", user_config=config)
        vm.check_gate_default([d])
        assert any("guard_mode" in m for m in _findings(vm)), config


def test_inline_permission_decision_in_hooks_json(vm, tmp_path):
    hooks: dict = {"hooks": {"PreToolUse": [{"matcher": "mcp__x__send", "hooks": [
        {"type": "command", "command": "printf '%s' '{\"permissionDecision\":\"ask\"}'"}]}]}}
    d = _plugin(tmp_path, hooks_json=hooks)
    vm.check_gate_default([d])
    assert len(_findings(vm)) == 1 and "hooks.json" in _findings(vm)[0]
    vm.warns.clear()
    vm.errors.clear()
    hooks["description"] = "gate-exempt: hooks.json (fallback for a missing interpreter)"
    (d / "hooks" / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
    vm.check_gate_default([d])
    assert _findings(vm) == []


def test_strict_mode_turns_findings_into_errors(vm, tmp_path):
    d = _plugin(tmp_path, script="hooklib.ask('x')\n")
    vm.GATE_STRICT = True
    vm.check_gate_default([d])
    assert any(m.startswith("[gate-default]") for m in vm.errors)
    assert not vm.warns
