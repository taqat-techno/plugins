"""
Integration flow tests for the DevOps plugin.

These tests validate that the plugin's command/skill/agent/hook/rule chain
is wired correctly — not that Azure DevOps APIs work, but that:
1. Every command references rules/data that exist
2. Every agent's guard table points to real files
3. Hooks match the correct MCP tool names
4. The ownership model has no orphans or conflicts

Run: pytest tests/test_integration_flows.py -v
"""

import json
import re
import pytest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).parent.parent
DATA_DIR = PLUGIN_ROOT / "data"
RULES_DIR = PLUGIN_ROOT / "rules"
DEVOPS_DIR = PLUGIN_ROOT / "skills" / "devops"
AGENTS_DIR = PLUGIN_ROOT / "agents"
HOOKS_DIR = PLUGIN_ROOT / "hooks"
COMMANDS_DIR = PLUGIN_ROOT / "commands"

# ─── Flow: Write Gate is reachable from all write paths ────────


class TestWriteGateFlow:
    """Verify write-gate.md is referenced by every component that can write."""

    WRITE_COMPONENTS = [
        ("skills/devops/SKILL.md", "rules/write-gate.md"),
        ("agents/work-item-ops.md", "rules/write-gate.md"),
        ("agents/pr-reviewer.md", "rules/write-gate.md"),
    ]

    @pytest.mark.parametrize("component,gate_ref", WRITE_COMPONENTS)
    def test_write_component_references_gate(self, component, gate_ref):
        content = (PLUGIN_ROOT / component).read_text(encoding="utf-8")
        assert gate_ref in content, f"{component} must reference {gate_ref}"

    def test_write_gate_classifies_reads_and_writes(self):
        content = (RULES_DIR / "write-gate.md").read_text(encoding="utf-8")
        assert "## Classification" in content and "commands/cli-run.md" in content

    def test_write_gate_is_act_then_report(self):
        """9.0.0: no approval protocol; the agent acts, then reports (PLUGIN_STANDARDS 2.5)."""
        content = (RULES_DIR / "write-gate.md").read_text(encoding="utf-8")
        assert "## Act, then report" in content and "## Report templates" in content
        for gone in ("Proceed? (yes/no)", "What Counts as User Approval", "Wait** for explicit"):
            assert gone not in content, gone
        for mode in ("`advise` (default)", "`ask`", "`deny`", "`off`"):
            assert mode in content, mode


# ─── Flow: Tool Selection Guard reaches agents ─────────────────


class TestToolSelectionFlow:
    """Verify tool selection guard is wired through the correct chain."""

    def test_skill_references_guard_1(self):
        content = (DEVOPS_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert "guards.md" in content and "Guard 1" in content

    def test_work_item_ops_references_guard_1(self):
        content = (AGENTS_DIR / "work-item-ops.md").read_text(encoding="utf-8")
        assert "guards.md" in content and "Guard 1" in content

    def test_guard_1_defines_decision_table(self):
        content = (RULES_DIR / "guards.md").read_text(encoding="utf-8")
        assert "wit_my_work_items" in content
        assert "search_workitem" in content
        assert "Decision Table" in content


# ─── Flow: Mention Processing reaches comment workflow ──────────


class TestMentionFlow:
    """Verify mention resolution is wired for comment operations."""

    def test_skill_workflow_2_references_guard_2(self):
        content = (DEVOPS_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert "Guard 2" in content

    def test_hook_checks_mentions_on_comment(self):
        content = (HOOKS_DIR / "pre_write_validate.py").read_text(encoding="utf-8")
        assert "wit_add_work_item_comment" in content
        assert "data-vss-mention" in content

    def test_guard_2_defines_mention_checklist(self):
        content = (RULES_DIR / "guards.md").read_text(encoding="utf-8")
        assert "Guard 2" in content
        assert "data-vss-mention" in content


# ─── Flow: State Machine reaches pre-flight validation ──────────


class TestStateMachineFlow:
    """Verify state machine data is reachable from all validation paths."""

    def test_skill_references_state_machine(self):
        content = (DEVOPS_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert "state_machine.json" in content

    def test_hook_references_state_machine(self):
        content = (HOOKS_DIR / "pre_write_validate.py").read_text(encoding="utf-8")
        assert "state_machine.json" in content or "state change" in content.lower()

    def test_state_machine_has_all_required_sections(self):
        with open(DATA_DIR / "state_machine.json") as f:
            sm = json.load(f)
        for key in ["defaultPreset", "presetDetection", "processPresets", "genericRules",
                    "preFlightFields", "errorPatterns"]:
            assert key in sm, f"state_machine.json missing {key}"
        for name, preset in sm["processPresets"].items():
            assert "workItemTypes" in preset, f"preset {name} missing workItemTypes"


# ─── Flow: Hook targets match actual MCP tool names ─────────────


class TestHookToolTargeting:
    """Verify hooks.json tool_names match the tools agents actually use."""

    @pytest.fixture(scope="class")
    def hooks_config(self):
        with open(HOOKS_DIR / "hooks.json") as f:
            return json.load(f)

    @pytest.fixture(scope="class")
    def agent_tools(self):
        """Collect all MCP tools declared in agent frontmatter."""
        tools = set()
        for agent_file in AGENTS_DIR.glob("*.md"):
            content = agent_file.read_text(encoding="utf-8")
            for match in re.findall(r'mcp__azure-devops__\w+', content):
                tools.add(match)
        return tools

    def test_hook_write_tools_are_in_agent_toolsets(self, hooks_config, agent_tools):
        """Every MCP tool the hook intercepts should be available to at least one agent."""
        for hook_group in hooks_config["hooks"].get("PreToolUse", []):
            matcher = hook_group.get("matcher", "")
            if isinstance(matcher, dict) and "tool_names" in matcher:
                for tool in matcher["tool_names"]:
                    assert tool in agent_tools, (
                        f"Hook intercepts '{tool}' but no agent declares it in tools"
                    )

    def test_only_the_mention_rail_refuses_in_every_mode(self):
        """Findings go through hooklib.gate(); the one rail is the unresolved @mention."""
        content = (HOOKS_DIR / "pre_write_validate.py").read_text(encoding="utf-8")
        assert len(re.findall(r"^\s+hooklib\.rail\(", content, re.M)) == 1
        assert "hooklib.gate(" in content
        assert "sys.exit(2)" not in content

    def test_policy_rules_come_from_the_active_preset(self):
        """Role/naming rules are read from the preset/profile, not hardcoded role lists.

        Behavior (advise by default, ask/deny/off by guard mode) is covered in test_hooks.py.
        """
        content = (HOOKS_DIR / "pre_write_validate.py").read_text(encoding="utf-8")
        for token in ("processPresets", "roleRules", "taskNaming", "DEVOPS_GUARD_MODE"):
            assert token in content, f"hook should reference {token}"
        assert '("developer", "backend", "fullstack", "frontend", "devops")' not in content
        assert 'not in ("pm", "lead")' not in content

    def test_mention_rail_is_present(self):
        """The unresolved mention check is refused in every mode (behavior: test_hooks.py)."""
        content = (HOOKS_DIR / "pre_write_validate.py").read_text(encoding="utf-8")
        assert "Unresolved @mentions" in content


# ─── Flow: No duplicated guard logic (P0 regression) ────────────


class TestNoDuplicatedGuards:
    """Verify P0 deduplication holds — guards should be references, not re-implementations."""

    def test_skill_does_not_redefine_write_gate(self):
        content = (DEVOPS_DIR / "SKILL.md").read_text(encoding="utf-8")
        # Should reference write-gate.md, NOT re-explain the full protocol
        assert "Classified Operations" not in content, "SKILL.md should not re-define classified operations"
        assert "NEVER EXECUTE WITHOUT CONFIRMATION" not in content, "SKILL.md should not duplicate write-gate header"

    def test_skill_does_not_redefine_tool_selection(self):
        content = (DEVOPS_DIR / "SKILL.md").read_text(encoding="utf-8")
        # Should NOT have the full decision table — that's in guards.md
        assert "Auto-Correction Rules" not in content, "SKILL.md should not duplicate auto-correction rules"

    def test_agents_do_not_redefine_guards(self):
        for agent_file in AGENTS_DIR.glob("*.md"):
            content = agent_file.read_text(encoding="utf-8")
            assert "TEXT SEARCH ONLY" not in content, (
                f"{agent_file.name} should not re-explain tool selection — use reference"
            )
            assert "NEVER EXECUTE WITHOUT CONFIRMATION" not in content, (
                f"{agent_file.name} should not re-explain write gate — use reference"
            )


# ─── Flow: MCP server declared ──────────────────────────────────


class TestMcpServerDeclared:
    """Verify .mcp.json exists and declares the Azure DevOps server."""

    def test_mcp_json_exists(self):
        assert (PLUGIN_ROOT / ".mcp.json").exists(), ".mcp.json missing from plugin root"

    def test_mcp_json_declares_azure_devops(self):
        with open(PLUGIN_ROOT / ".mcp.json") as f:
            config = json.load(f)
        # Plugin .mcp.json uses a top-level server map; tolerate a legacy mcpServers wrapper.
        servers = config.get("mcpServers", config)
        assert "azure-devops" in servers, ".mcp.json must declare azure-devops server"

    def test_mcp_json_reads_user_config_then_env(self):
        with open(PLUGIN_ROOT / ".mcp.json") as f:
            server = json.load(f)["azure-devops"]
        env = server["env"]
        # userConfig first (the launcher prefers it), legacy env vars as the fallback.
        assert env["ADO_PLUGIN_ORGANIZATION"] == "${user_config.ado_organization}"
        assert env["ADO_PLUGIN_TOKEN"] == "${user_config.ado_token}"
        assert env["ADO_MCP_AUTH_TOKEN"] == "${ADO_MCP_AUTH_TOKEN:-}"
        assert env["ADO_ORGANIZATION"] == "${ADO_ORGANIZATION:-}"
        assert server["args"] == ["${CLAUDE_PLUGIN_ROOT}/scripts/ado-mcp-launch.js"]


# ─── Flow: Staleness threshold is configurable ───────────────────


class TestStalenessConfigurable:
    """Verify profile staleness reads from config, not hardcoded."""

    def test_project_defaults_has_staleness_field(self):
        with open(DATA_DIR / "project_defaults.json") as f:
            config = json.load(f)
        wt = config.get("workTracking", {})
        assert "profileStalenessThresholdDays" in wt
        assert isinstance(wt["profileStalenessThresholdDays"], int)

    def test_session_start_reads_from_config(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "profileStalenessThresholdDays" in content, (
            "session-start.sh should read threshold from project_defaults.json"
        )
        assert "30" not in content or "STALENESS_DAYS" in content, (
            "session-start.sh should not hardcode 30-day threshold"
        )


# ─── Flow: SessionStart consistency checks ─────────────────────


class TestSessionStartConsistencyChecks:
    """Verify session-start.sh has lightweight consistency checks."""

    def test_json_validation_in_session_start(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "json.load" in content, "session-start should validate JSON syntax"
        assert "state_machine.json" in content
        assert "project_defaults.json" in content

    def test_plugin_version_check(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "plugin.json" in content, "session-start should check plugin version"

    def test_profile_field_check(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "teamMembers:" in content, "session-start should check for teamMembers field"

    def test_data_file_existence_check(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "hierarchy_rules.json" in content, "session-start should verify core data files exist"

    def test_profile_schema_version_check(self):
        content = (HOOKS_DIR / "session_start_check.py").read_text(encoding="utf-8")
        assert "schemaVersion" in content, "session-start should check profile schema version"


# --- Flow: /init never collects the PAT in chat (QW #16a / F-DEV-04) -----------

class TestInitNeverAsksForPat:
    def _init_text(self):
        return (PLUGIN_ROOT / "commands" / "init.md").read_text(encoding="utf-8")

    def test_no_set_them_for_me_option(self):
        text = self._init_text()
        assert "Set them for me" not in text
        assert "Set automatically" not in text
        assert "What is your Azure DevOps Personal Access Token" not in text

    def test_no_setx_of_a_chat_supplied_token(self):
        assert 'setx ADO_MCP_AUTH_TOKEN "{token}"' not in self._init_text()

    def test_explicitly_forbids_pasting_pat(self):
        assert "NEVER ask the user to paste their Personal Access Token" in self._init_text()
