"""
Behavioral tests for hooks/pre_write_validate.py.

The hook is invoked as a subprocess with a PreToolUse JSON payload on stdin,
exactly as Claude Code calls it. HOME/USERPROFILE point at a temp dir so the
role comes from a test profile, never the real ~/.claude/devops.md.

Contract under test:
  * role / naming rules apply only when the active process preset (profile
    `process:`) or a profile override defines them; stock presets define none
  * a violation, or a target state the active preset does not define, is a
    "Process check" finding handed to hooklib.gate(): advise by default (context,
    no permissionDecision); DEVOPS_GUARD_MODE / guard_mode ask|deny|off change that;
    the profile's old `enforcement:` key decides nothing
  * unresolved @mentions are refused in every mode (a damage rail: deny JSON, exit 0)
  * soft reminders exit 0 with hookSpecificOutput JSON carrying BOTH
    hookEventName "PreToolUse" and additionalContext, and no permissionDecision

Run: pytest tests/test_hooks.py -v
"""

import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre_write_validate.py"
PREFIX = "mcp__plugin_devops_azure-devops__"


MODE_VARS = ("DEVOPS_GUARD_MODE", "CLAUDE_PLUGIN_OPTION_GUARD_MODE", "DEVOPS_BASH_WRITE_GATE")


def run_hook(payload, tmp_path, profile=None, data_profile=None, mode=None):
    """profile -> legacy ~/.claude/devops.md; data_profile -> ${CLAUDE_PLUGIN_DATA}/profile.md."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    if profile is not None:
        (home / ".claude" / "devops.md").write_text(profile, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_DATA" and k not in MODE_VARS}
    env.update(HOME=str(home), USERPROFILE=str(home))
    if mode is not None:
        env["DEVOPS_GUARD_MODE"] = mode
    if data_profile is not None:
        data = tmp_path / "plugin-data"
        data.mkdir(exist_ok=True)
        (data / "profile.md").write_text(data_profile, encoding="utf-8")
        env["CLAUDE_PLUGIN_DATA"] = str(data)
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=raw.encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=15,
    )
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


def context_of(out):
    """Parse the advisory JSON and enforce the channel contract."""
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert "permissionDecision" not in hso
    return hso["additionalContext"]


def update(state, tool=PREFIX + "wit_update_work_item", path="/fields/System.State"):
    # The real @azure-devops/mcp 2.8.0 JSON-Patch shape.
    return {"tool_name": tool, "tool_input": {"id": 7, "updates": [
        {"op": "add", "path": path, "value": state}]}}


def create(wi_type):
    return {"tool_name": PREFIX + "wit_create_work_item",
            "tool_input": {"project": "P", "workItemType": wi_type, "fields": []}}


def ask_of(out):
    """Parse a permissionDecision 'ask' output and return its reason."""
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse"
    assert hso["permissionDecision"] == "ask"
    return hso["permissionDecisionReason"]


def finding_of(out):
    """A process-check finding in the default advise mode: context, no decision."""
    text = context_of(out)
    assert "Process check" in text, text
    return text


def deny_of(out):
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny"
    return hso["permissionDecisionReason"]


def create_titled(wi_type, title):
    # @azure-devops/mcp 2.8.0 wit_create_work_item: fields = [{name, value}].
    return {"tool_name": PREFIX + "wit_create_work_item",
            "tool_input": {"project": "P", "workItemType": wi_type,
                           "fields": [{"name": "System.Title", "value": title}]}}


def profile(role, process=None, extra=""):
    lines = ["---", f"role: {role}"]
    if process:
        lines.append(f'process: "{process}"')
    if extra:
        lines.append(extra)
    return "\n".join(lines + ["---", ""])


YAML_DEV = "---\nrole: developer\n---\n"   # legacy profile: no process -> generic
YAML_PM = 'role: "pm"\n'
MD_DEV = "| Field | Value |\n|---|---|\n| **Primary Role** | developer |\n"
AGILE_DEV = profile("developer", "agile")
SCRUM_DEV = profile("developer", "scrum")
QC_DEV = profile("developer", "custom-scrum-qc")
QC_DEV_BLOCK = profile("developer", "custom-scrum-qc", "enforcement: block")
QC_DEV_ADVISE = profile("developer", "custom-scrum-qc", "enforcement: advise")
QC_PM = profile("pm", "custom-scrum-qc")


class TestStockPresets:
    """Stock Microsoft presets carry no role or naming rules."""

    def test_agile_developer_can_create_bug(self, tmp_path):
        code, out, _ = run_hook(create("Bug"), tmp_path, AGILE_DEV)
        assert code == 0
        assert "User Story/PBI" in context_of(out)

    @pytest.mark.parametrize("state", ["Closed", "Removed"])
    def test_agile_developer_can_close_and_remove(self, tmp_path, state):
        code, out, _ = run_hook(update(state), tmp_path, AGILE_DEV)
        assert code == 0
        assert f"State change to '{state}'" in context_of(out)

    def test_agile_no_prefix_requirement(self, tmp_path):
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, AGILE_DEV)
        assert code == 0
        assert "parent" in context_of(out)

    def test_scrum_developer_done_is_reminder(self, tmp_path):
        code, out, _ = run_hook(update("Done"), tmp_path, SCRUM_DEV)
        assert code == 0
        assert "process preset 'scrum'" in context_of(out)

    def test_state_outside_preset_is_a_finding(self, tmp_path):
        # 'Ready For QC' is a custom state; stock Agile does not define it.
        code, out, _ = run_hook(update("Ready For QC"), tmp_path, AGILE_DEV)
        assert code == 0
        reason = finding_of(out)
        assert "'Ready For QC' is not defined" in reason and "'agile'" in reason

    def test_state_outside_preset_asks_in_ask_mode(self, tmp_path):
        code, out, _ = run_hook(update("Active"), tmp_path, SCRUM_DEV, mode="ask")
        assert code == 0
        assert "'Active' is not defined" in ask_of(out)


class TestCustomScrumQcPreset:
    """The opt-in custom preset: role and naming rules are findings, advised by default."""

    def test_developer_bug_is_a_finding(self, tmp_path):
        code, out, err = run_hook(create("Bug"), tmp_path, QC_DEV)
        assert code == 0 and err.strip() == ""
        reason = finding_of(out)
        assert "creating a Bug" in reason and "[Dev-Internal-fix]" in reason

    def test_developer_close_is_a_finding(self, tmp_path):
        code, out, _ = run_hook(update("Closed"), tmp_path, QC_DEV)
        assert code == 0
        assert "'Closed'" in finding_of(out)

    @pytest.mark.parametrize("prof", ["QC_DEV_BLOCK", "QC_DEV_ADVISE"])
    def test_profile_enforcement_key_no_longer_decides(self, tmp_path, prof):
        code, out, err = run_hook(create("Bug"), tmp_path, globals()[prof])
        assert code == 0 and err.strip() == ""
        assert "creating a Bug" in finding_of(out)

    def test_developer_bug_asks_in_ask_mode(self, tmp_path):
        code, out, _ = run_hook(create("Bug"), tmp_path, QC_DEV, mode="ask")
        assert code == 0 and "creating a Bug" in ask_of(out)

    def test_developer_close_is_refused_in_deny_mode(self, tmp_path):
        code, out, _ = run_hook(update("Closed"), tmp_path, QC_DEV, mode="deny")
        reason = deny_of(out)
        assert code == 0 and "'developer'" in reason and "'Closed'" in reason

    def test_off_mode_says_nothing_about_findings(self, tmp_path):
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, QC_DEV, mode="off")
        assert (code, out.strip()) == (0, "")

    def test_task_without_prefix_is_a_finding(self, tmp_path):
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, QC_DEV)
        assert code == 0
        assert "required prefix" in finding_of(out)

    def test_finding_keeps_the_hierarchy_reminder(self, tmp_path):
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, QC_DEV)
        text = finding_of(out)
        assert code == 0 and "required prefix" in text and "parent" in text

    @pytest.mark.parametrize("title", ["[Dev] Write the API", "[Dev-Internal-fix] Login - 500 - API"])
    def test_task_with_prefix_is_reminder(self, tmp_path, title):
        code, out, _ = run_hook(create_titled("Task", title), tmp_path, QC_DEV)
        assert code == 0
        assert "parent" in context_of(out)

    def test_pm_close_allowed(self, tmp_path):
        code, out, _ = run_hook(update("Closed"), tmp_path, QC_PM)
        assert code == 0
        assert "State change to 'Closed'" in context_of(out)

    def test_pm_creates_bug(self, tmp_path):
        code, out, _ = run_hook(create("Bug"), tmp_path, QC_PM)
        assert code == 0
        assert "User Story/PBI" in context_of(out)

    def test_custom_states_are_known(self, tmp_path):
        code, out, _ = run_hook(update("Ready For QC"), tmp_path, QC_DEV)
        assert code == 0
        assert "'Ready For QC'" in context_of(out)

    @pytest.mark.parametrize("profile_text", [
        'role: "PM"\nprocess: custom-scrum-qc\n',
        "role: Lead\nprocess: custom-scrum-qc\n",
        "process: custom-scrum-qc\n| Field | Value |\n|---|---|\n| **Primary Role** | Project Manager |\n",
        "process: custom-scrum-qc\n| Field | Value |\n|---|---|\n| **Primary Role** | Tech Lead |\n",
    ])
    def test_close_role_check_is_case_insensitive(self, tmp_path, profile_text):
        # Regression (F-DEV-10): role "PM" was flagged because the check was case-sensitive.
        code, out, _ = run_hook(update("Closed"), tmp_path, profile_text)
        assert code == 0
        assert "State change to 'Closed'" in context_of(out)

    def test_capitalized_developer_role_still_matches(self, tmp_path):
        code, out, _ = run_hook(create("Bug"), tmp_path,
                                "role: Frontend\nprocess: custom-scrum-qc\n")
        assert code == 0 and "creating a Bug" in finding_of(out)


class TestProfileOverrides:
    def test_role_rules_off_disables_preset_rules(self, tmp_path):
        prof = profile("developer", "custom-scrum-qc", "roleRules: off")
        code, out, _ = run_hook(update("Closed"), tmp_path, prof)
        assert code == 0
        assert "State change to 'Closed'" in context_of(out)

    def test_task_naming_off_disables_prefixes(self, tmp_path):
        prof = profile("developer", "custom-scrum-qc", "taskNaming: off")
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, prof)
        assert code == 0 and "parent" in context_of(out)

    def test_inline_role_rules_on_stock_preset(self, tmp_path):
        prof = profile("developer", "agile",
                       'roleRules: {"restrictedStates": {"Closed": {"allowedRoles": ["lead"]}}}')
        code, out, _ = run_hook(update("Closed"), tmp_path, prof)
        assert code == 0 and "'Closed'" in finding_of(out)

    def test_inline_task_naming_on_stock_preset(self, tmp_path):
        prof = profile("developer", "agile", 'taskNaming: {"prefixes": ["[BE]", "[FE]"]}')
        code, out, _ = run_hook(create_titled("Task", "Write the API"), tmp_path, prof)
        assert code == 0 and "[BE], [FE]" in finding_of(out)


class TestGenericFallback:
    """No profile, a legacy profile without `process`, or an unknown preset: never exit 2."""

    @pytest.mark.parametrize("prof", [None, YAML_DEV, MD_DEV, profile("developer", "no-such-preset"),
                                      "role: developer\nenforcement: block\n"])
    @pytest.mark.parametrize("payload", [update("Closed"), update("Removed"), create("Bug"),
                                         create_titled("Task", "untitled thing")])
    def test_no_role_or_naming_enforcement(self, tmp_path, prof, payload):
        code, out, _ = run_hook(payload, tmp_path, prof)
        assert code == 0
        context_of(out)  # reminder only, no permissionDecision

    def test_close_without_profile_is_reminder_only(self, tmp_path):
        code, out, _ = run_hook(update("Removed"), tmp_path)
        assert code == 0
        assert "state_machine.json" in context_of(out)

    def test_unknown_state_without_preset_is_reminder(self, tmp_path):
        code, out, _ = run_hook(update("Whatever"), tmp_path, YAML_DEV)
        assert code == 0 and "generic rules" in context_of(out)


class TestStateChange:
    def test_ordinary_state_change_reminds(self, tmp_path):
        code, out, _ = run_hook(update("In Progress"), tmp_path, YAML_DEV)
        assert code == 0
        assert "'In Progress'" in context_of(out)

    def test_legacy_tool_name_is_recognized(self, tmp_path):
        code, out, _ = run_hook(update("Closed", "mcp__azure-devops__wit_update_work_item"),
                                tmp_path, QC_DEV)
        assert code == 0 and "'Closed'" in finding_of(out)

    def test_bare_state_path_is_detected(self, tmp_path):
        code, out, _ = run_hook(update("Closed", path="System.State"), tmp_path, QC_DEV)
        assert code == 0 and "'Closed'" in finding_of(out)

    def test_state_is_read_from_its_own_update_not_the_first(self, tmp_path):
        # The bash hook took the first "value" in the payload: here "Closed" would
        # have been missed because the title update comes first.
        payload = {"tool_name": PREFIX + "wit_update_work_item", "tool_input": {"id": 7,
                   "updates": [{"op": "add", "path": "/fields/System.Title", "value": "t"},
                               {"op": "add", "path": "/fields/System.State",
                                "value": "Closed"}]}}
        code, out, _ = run_hook(payload, tmp_path, QC_DEV)
        assert code == 0 and "'Closed'" in finding_of(out)

    def test_state_text_in_a_title_is_not_a_state_change(self, tmp_path):
        payload = {"tool_name": PREFIX + "wit_update_work_item", "tool_input": {"id": 7,
                   "updates": [{"op": "add", "path": "/fields/System.Title",
                                "value": "Document \"System.State\" handling"}]}}
        code, out, _ = run_hook(payload, tmp_path, QC_DEV)
        assert (code, out.strip()) == (0, "")

    def test_update_without_state_is_silent(self, tmp_path):
        payload = {"tool_name": PREFIX + "wit_update_work_item", "tool_input": {"updates": [
            {"op": "add", "path": "/fields/System.Title", "value": "x"}]}}
        code, out, err = run_hook(payload, tmp_path, QC_DEV)
        assert (code, out.strip(), err.strip()) == (0, "", "")


class TestCreate:
    @pytest.mark.parametrize("wi_type,parent", [
        ("Task", "User Story/PBI"),
        ("User Story", "Feature"),
        ("Requirement", "Feature"),
        ("Feature", "Epic"),
    ])
    def test_hierarchy_reminder(self, tmp_path, wi_type, parent):
        code, out, _ = run_hook(create(wi_type), tmp_path, YAML_DEV)
        assert code == 0
        assert f"parent {parent}" in context_of(out)

    def test_epic_is_silent(self, tmp_path):
        code, out, _ = run_hook(create("Epic"), tmp_path, YAML_DEV)
        assert (code, out.strip()) == (0, "")


class TestComment:
    @pytest.mark.parametrize("mode", [None, "advise", "ask", "deny", "off"])
    def test_unresolved_mention_refused_in_every_mode(self, tmp_path, mode):
        payload = {"tool_name": PREFIX + "wit_add_work_item_comment",
                   "tool_input": {"comment": "ping @alice please review"}}
        code, out, _ = run_hook(payload, tmp_path, mode=mode)
        assert code == 0
        assert "Unresolved @mentions" in deny_of(out)

    def test_email_address_is_not_a_mention(self, tmp_path):
        # Regression (F-DEV-09): the "@" of an e-mail address hard-blocked the comment.
        payload = {"tool_name": PREFIX + "wit_add_work_item_comment",
                   "tool_input": {"comment": "Contact jane.doe@example.com for the logs"}}
        code, out, err = run_hook(payload, tmp_path)
        assert (code, out.strip(), err.strip()) == (0, "", "")

    def test_mention_next_to_email_still_blocked(self, tmp_path):
        payload = {"tool_name": PREFIX + "wit_add_work_item_comment",
                   "tool_input": {"comment": "@bob mail ops@example.com"}}
        code, out, _ = run_hook(payload, tmp_path)
        assert code == 0 and "Unresolved @mentions" in deny_of(out)

    def test_at_sign_outside_comment_field_is_ignored(self, tmp_path):
        payload = {"tool_name": PREFIX + "wit_add_work_item_comment",
                   "tool_input": {"project": "@Team", "workItemId": 7,
                                  "comment": "plain note"}}
        code, out, _ = run_hook(payload, tmp_path)
        assert (code, out.strip()) == (0, "")

    def test_resolved_mention_allowed(self, tmp_path):
        payload = {"tool_name": PREFIX + "wit_add_work_item_comment", "tool_input": {
            "comment": '<a href="#" data-vss-mention="version:2.0,abc">@alice</a> hi'}}
        code, out, _ = run_hook(payload, tmp_path)
        assert (code, out.strip()) == (0, "")


class TestPullRequest:
    def test_repo_name_instead_of_guid_reminds(self, tmp_path):
        payload = {"tool_name": PREFIX + "repo_create_pull_request",
                   "tool_input": {"repositoryId": "my-repo"}}
        code, out, _ = run_hook(payload, tmp_path)
        assert code == 0
        assert "'my-repo' is not a GUID" in context_of(out)

    def test_repo_name_with_quotes_is_emitted_as_valid_json(self, tmp_path):
        # The bash hook spliced this value into a python -c string literal.
        payload = {"tool_name": PREFIX + "repo_create_pull_request",
                   "tool_input": {"repositoryId": "x''' + str(1/0) + '''"}}
        code, out, _ = run_hook(payload, tmp_path)
        assert code == 0
        assert "str(1/0)" in context_of(out)

    def test_guid_is_silent(self, tmp_path):
        payload = {"tool_name": PREFIX + "repo_create_pull_request",
                   "tool_input": {"repositoryId": "0a1b2c3d-0000-4000-8000-00000000abcd"}}
        code, out, _ = run_hook(payload, tmp_path)
        assert (code, out.strip()) == (0, "")


class TestFailOpen:
    def test_garbage_stdin(self, tmp_path):
        code, out, _ = run_hook("not json", tmp_path)
        assert (code, out.strip()) == (0, "")

    def test_unrelated_tool(self, tmp_path):
        code, out, _ = run_hook({"tool_name": PREFIX + "wit_work_items_link",
                                 "tool_input": {}}, tmp_path)
        assert (code, out.strip()) == (0, "")


class TestProfileLocation:
    """${CLAUDE_PLUGIN_DATA}/profile.md is the profile; ~/.claude/devops.md is the fallback."""

    def test_data_dir_profile_wins_over_legacy(self, tmp_path):
        code, out, _ = run_hook(update("Closed"), tmp_path, profile=QC_PM, data_profile=QC_DEV)
        assert code == 0 and "'Closed'" in finding_of(out)   # developer rules from the data dir

    def test_legacy_profile_used_when_data_dir_has_none(self, tmp_path):
        data = tmp_path / "empty-data"
        data.mkdir()
        home = tmp_path / "home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "devops.md").write_text(QC_DEV, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in MODE_VARS}
        env.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_PLUGIN_DATA=str(data))
        proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(update("Closed")).encode(),
                              capture_output=True, env=env, timeout=15)
        assert proc.returncode == 0 and "'Closed'" in finding_of(proc.stdout.decode("utf-8"))


class TestNonAscii:
    def test_arabic_title_survives(self, tmp_path):
        title = "\u0625\u0635\u0644\u0627\u062d \u062a\u0633\u062c\u064a\u0644"
        code, out, _ = run_hook(create_titled("Task", title), tmp_path,
                                profile("developer", "agile", 'taskNaming: {"prefixes": ["[BE]"]}'))
        assert code == 0 and title in finding_of(out)


SESSION_HOOK = HOOK.parent / "session_start_check.py"
MCP_JSON = HOOK.parent.parent / ".mcp.json"
_CONFIG_VARS = ("ADO_ORGANIZATION", "ADO_MCP_AUTH_TOKEN", "ADO_MCP_PROJECT", "ADO_MCP_TEAM",
                "CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_OPTION_ADO_ORGANIZATION",
                "CLAUDE_PLUGIN_OPTION_ADO_TOKEN", "CLAUDE_PLUGIN_OPTION_PROFILE_STALE_DAYS",
                "CLAUDE_PLUGIN_OPTION_ADO_AUTH_MODE", "ADO_AUTH_MODE", "ADO_MCP_AUTH_TOKEN_FILE")


def run_session_raw(tmp_path, legacy_profile=None, data_profile=None, **env_overrides):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    if legacy_profile is not None:
        (home / ".claude" / "devops.md").write_text(legacy_profile, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in _CONFIG_VARS}
    env.update(HOME=str(home), USERPROFILE=str(home), **env_overrides)
    if data_profile is not None:
        data = tmp_path / "plugin-data"
        data.mkdir(exist_ok=True)
        (data / "profile.md").write_text(data_profile, encoding="utf-8")
        env["CLAUDE_PLUGIN_DATA"] = str(data)
    proc = subprocess.run([sys.executable, str(SESSION_HOOK)], input=b"{}",
                          capture_output=True, env=env, timeout=15)
    assert proc.returncode == 0
    assert proc.stderr.decode("utf-8").strip() == ""
    return proc.stdout.decode("utf-8")


def run_session_hook(tmp_path, **kw):
    hso = json.loads(run_session_raw(tmp_path, **kw))["hookSpecificOutput"]
    assert hso["hookEventName"] == "SessionStart"
    return hso["additionalContext"]


FRESH_PROFILE = (f'---\nschemaVersion: "8.0.0"\nlastRefresh: "{date.today().isoformat()}"\n'
                 "role: developer\ndefaultProject: P\nteamMembers: []\n---\n")
CONFIGURED = dict(ADO_ORGANIZATION="contoso", ADO_MCP_AUTH_TOKEN="x")


class TestMcpConfig:
    def test_mcp_json_launches_the_pinned_server_through_the_launcher(self):
        server = json.loads(MCP_JSON.read_text(encoding="utf-8"))["azure-devops"]
        assert server["command"] == "node"
        assert server["args"] == ["${CLAUDE_PLUGIN_ROOT}/scripts/ado-mcp-launch.js"]
        launcher = (HOOK.parent.parent / "scripts" / "ado-mcp-launch.js").read_text(encoding="utf-8")
        assert '"@azure-devops/mcp@2.8.0"' in launcher  # pin is deliberate
        blob = json.dumps(server)
        # Optional env fallbacks use ${VAR:-}: a bare ${VAR} leaks the literal text.
        for var in ("ADO_ORGANIZATION", "ADO_MCP_AUTH_TOKEN", "ADO_MCP_PROJECT", "ADO_MCP_TEAM"):
            assert "${%s:-}" % var in blob and "${%s}" % var not in blob

    def test_user_config_keys_are_declared(self):
        manifest = json.loads((HOOK.parent.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        options = manifest["userConfig"]
        for key in re.findall(r"\$\{user_config\.(\w+)\}", MCP_JSON.read_text(encoding="utf-8")):
            assert key in options, key
        assert options["ado_token"]["sensitive"] is True
        allowed = {"type", "title", "description", "required", "default", "sensitive", "min", "max"}
        for key, opt in options.items():
            assert set(opt) <= allowed, (key, set(opt) - allowed)  # no `options` (newer CC only)

    def test_unset_config_gets_clear_session_warning(self, tmp_path):
        ctx = run_session_hook(tmp_path)
        assert "no organization is set" in ctx
        assert "/config" in ctx and "ADO_ORGANIZATION" in ctx
        assert "ADO_MCP_AUTH_TOKEN" not in ctx  # a token is optional now

    def test_empty_and_placeholder_values_count_as_unset(self, tmp_path):
        ctx = run_session_hook(tmp_path, ADO_ORGANIZATION="", ADO_MCP_AUTH_TOKEN="  ",
                               CLAUDE_PLUGIN_OPTION_ADO_TOKEN="${user_config.ado_token}")
        assert "no organization is set" in ctx

    def test_env_fallback_counts_as_configured(self, tmp_path):
        ctx = run_session_hook(tmp_path, **CONFIGURED)
        assert "MCP is not configured" not in ctx

    def test_user_config_counts_as_configured(self, tmp_path):
        ctx = run_session_hook(tmp_path, CLAUDE_PLUGIN_OPTION_ADO_ORGANIZATION="contoso",
                               CLAUDE_PLUGIN_OPTION_ADO_TOKEN="x")
        assert "MCP is not configured" not in ctx

    def test_missing_token_is_not_a_warning_unless_pat_mode(self, tmp_path):
        ctx = run_session_hook(tmp_path, CLAUDE_PLUGIN_OPTION_ADO_ORGANIZATION="contoso")
        assert "MCP is not configured" not in ctx  # auto = browser sign-in

    def test_pat_mode_without_token_names_the_token(self, tmp_path):
        ctx = run_session_hook(tmp_path, CLAUDE_PLUGIN_OPTION_ADO_ORGANIZATION="contoso",
                               CLAUDE_PLUGIN_OPTION_ADO_AUTH_MODE="pat")
        assert "no token is set" in ctx

    def test_pat_mode_with_token_file_is_configured(self, tmp_path):
        ctx = run_session_hook(tmp_path, CLAUDE_PLUGIN_OPTION_ADO_ORGANIZATION="contoso",
                               CLAUDE_PLUGIN_OPTION_ADO_AUTH_MODE="pat", ADO_MCP_AUTH_TOKEN_FILE="C:/x/pat.txt")
        assert "MCP is not configured" not in ctx

    def test_placeholder_text_is_never_echoed(self, tmp_path):
        out = run_session_raw(tmp_path, ADO_ORGANIZATION="contoso",
                              ADO_MCP_AUTH_TOKEN="${UNDEFINED_SECRET_NAME}")
        assert "UNDEFINED_SECRET_NAME" not in out


class TestSessionStartQuiet:
    def test_silent_when_configured_and_profile_fresh(self, tmp_path):
        assert run_session_raw(tmp_path, data_profile=FRESH_PROFILE, **CONFIGURED).strip() == ""

    def test_legacy_profile_gets_move_hint(self, tmp_path):
        data = tmp_path / "empty-data"
        data.mkdir()
        ctx = run_session_hook(tmp_path, legacy_profile=FRESH_PROFILE,
                               CLAUDE_PLUGIN_DATA=str(data), **CONFIGURED)
        assert "legacy profile" in ctx and "--refresh" in ctx

    def test_legacy_profile_without_plugin_data_is_quiet(self, tmp_path):
        assert run_session_raw(tmp_path, legacy_profile=FRESH_PROFILE, **CONFIGURED).strip() == ""

    def test_stale_threshold_comes_from_user_config(self, tmp_path):
        old = FRESH_PROFILE.replace(date.today().isoformat(), "2020-01-01")
        ctx = run_session_hook(tmp_path, data_profile=old,
                               CLAUDE_PLUGIN_OPTION_PROFILE_STALE_DAYS="5", **CONFIGURED)
        assert "threshold 5d" in ctx

    def test_missing_profile_is_reported(self, tmp_path):
        assert "Profile not configured" in run_session_hook(tmp_path, **CONFIGURED)

    def test_old_enforcement_key_is_reported(self, tmp_path):
        prof = FRESH_PROFILE.replace("role: developer\n", "role: developer\nenforcement: block\n")
        ctx = run_session_hook(tmp_path, data_profile=prof, **CONFIGURED)
        assert "enforcement: block" in ctx and "guard_mode" in ctx

    def test_commented_enforcement_line_is_quiet(self, tmp_path):
        prof = FRESH_PROFILE.replace("role: developer\n", "role: developer\n# enforcement: \"ask\"\n")
        assert run_session_raw(tmp_path, data_profile=prof, **CONFIGURED).strip() == ""
