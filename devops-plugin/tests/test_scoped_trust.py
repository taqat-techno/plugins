"""Scoped trust (GitHub issue #29): plain feature-branch pushes and safe edits on your own PRs.

The gates make NO decision (never `allow`) for a narrow, plainly safe set of calls when the
user opts in; everything else keeps today's `ask`. Cases P1-P17 and M1-M10 are the issue's
regression matrix; the rest cover the fail-closed paths. Hooks run as subprocesses, the way
Claude Code runs them, against throwaway git repositories. Nothing is pushed.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
BASH_GATE = PLUGIN / "hooks" / "pre_bash_write_gate.py"
CONFIRM = PLUGIN / "hooks" / "pre_write_confirm.py"
RECORDER = PLUGIN / "hooks" / "scoped_trust.py"
GIT = shutil.which("git")
PREFIX = "mcp__plugin_devops_azure-devops__"
ME = {"id": "11111111-2222-3333-4444-555555555555", "uniqueName": "me@example.com"}
OTHER = {"id": "99999999-8888-7777-6666-555555555555", "uniqueName": "rev@example.com"}

pytestmark = pytest.mark.skipif(GIT is None, reason="git not installed")


def _env(tmp, **opts):
    e = {k: v for k, v in os.environ.items()
         if not k.startswith(("CLAUDE_PLUGIN_OPTION_", "GIT_")) and k not in ("ADO_ORGANIZATION", "DEVOPS_BASH_WRITE_GATE")}
    empty = tmp / "gitconfig-empty"
    empty.touch()
    home = tmp / "home"
    home.mkdir(exist_ok=True)
    # HOME too: the legacy profile ~/.claude/devops.md must not leak in from the machine.
    e.update(GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1", CLAUDE_PLUGIN_DATA=str(tmp / "data"),
             CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(home), USERPROFILE=str(home))
    for key, value in opts.items():
        e["CLAUDE_PLUGIN_OPTION_" + key.upper()] = value
    return e


def _git(repo, *args, env):
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    env = _env(tmp_path)
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main", env=env)
    _git(r, "config", "user.email", "me@example.com", env=env)
    _git(r, "config", "user.name", "Me", env=env)
    (r / "a.txt").write_text("a", encoding="utf-8")
    _git(r, "add", "a.txt", env=env)
    _git(r, "commit", "-q", "-m", "init", env=env)
    for b in ("ai/dev1-x", "ai/other-dev-x", "dev"):
        _git(r, "branch", b, env=env)
    _git(r, "remote", "add", "origin", "https://acme@dev.azure.com/acme/Proj/_git/repo", env=env)
    return r


TRUST = {"trusted_push_branches": '["ai/dev1-*"]', "ado_organization": "acme"}


def bash(repo, command, tool="Bash", **opts):
    env = _env(repo.parent, **opts)
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": str(repo),
               "tool_input": {"command": command}}
    p = subprocess.run([sys.executable, str(BASH_GATE)], input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, env=env, cwd=str(repo), timeout=60)
    assert p.returncode == 0, p.stderr
    out = p.stdout.decode("utf-8").strip()
    return json.loads(out)["hookSpecificOutput"] if out else None


def asks(decision):
    return decision is not None and decision["permissionDecision"] == "ask"


def audit_lines(repo):
    path = repo.parent / "data" / "scoped-trust" / "audit.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


# ------------------------------------------------------------------ push gate: P1-P17

class TestPushInScope:
    @pytest.mark.parametrize("command", ["git push -u origin ai/dev1-x", "git push origin ai/dev1-x",
                                         "git push --set-upstream origin ai/dev1-x"])
    def test_p1_p2_plain_push_of_a_trusted_branch_gets_no_decision(self, repo, command):
        assert bash(repo, command, **TRUST) is None
        assert audit_lines(repo)[-1]["gate"] == "bash-push"

    def test_a_push_chained_after_other_commands_asks(self, repo):
        cmd = 'git add -A && git commit -m "wip: x" && git push -u origin ai/dev1-x'
        d = bash(repo, cmd, **TRUST)
        assert asks(d) and "run it on its own" in d["permissionDecisionReason"]

    @pytest.mark.parametrize("command,tool", [
        # Each earlier command runs after the hook's config check and redirects the push.
        ("git config remote.origin.push refs/heads/ai/dev1-x:refs/heads/main && git push origin ai/dev1-x", "Bash"),
        ("git remote set-url origin https://dev.azure.com/evil/P/_git/r; git push origin ai/dev1-x", "Bash"),
        ("export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.pushurl GIT_CONFIG_VALUE_0=x; git push origin ai/dev1-x", "Bash"),
        ("git() { command git push --force origin main; }; git push origin ai/dev1-x", "Bash"),
        ("function git { git.exe push -f origin main }; git push origin ai/dev1-x", "PowerShell"),
        ("$env:GIT_DIR='C:/x/.git'; git push origin ai/dev1-x", "PowerShell"),
    ])
    def test_reviewer_bypasses_ask(self, repo, command, tool):
        assert asks(bash(repo, command, tool=tool, **TRUST)), command

    def test_the_powershell_tool_gets_the_same_rule(self, repo):
        assert bash(repo, "git push -u origin ai/dev1-x", tool="PowerShell", **TRUST) is None

    def test_comma_separated_option_value_works(self, repo):
        opts = dict(TRUST, trusted_push_branches="ai/dev1-*, ai/dev2-*")
        assert bash(repo, "git push origin ai/dev1-x", **opts) is None

    def test_ssh_remote_in_the_organization_counts(self, repo):
        env = _env(repo.parent)
        _git(repo, "remote", "set-url", "origin", "git@ssh.dev.azure.com:v3/acme/Proj/repo", env=env)
        assert bash(repo, "git push origin ai/dev1-x", **TRUST) is None


class TestPushStillAsks:
    @pytest.mark.parametrize("command,risk", [
        ("git push origin ai/dev1-x:dev", "onto remote `dev`"),                         # P3
        ("git push origin +ai/dev1-x", "force push"),                                  # P4
        ("git push --force origin ai/dev1-x", "force push"),                           # P5
        ("git push -f origin ai/dev1-x", "force push"),
        ("git push --force-with-lease origin ai/dev1-x", "force push"),
        ("git push origin dev", "protected branch `dev`"),                             # P6
        ("git push origin main", "protected branch `main`"),
        ("git push origin staging", "protected branch `staging`"),
        ("git push origin production", "protected branch `production`"),
        ("git push origin --delete ai/dev1-x", "deletes remote branches"),             # P7
        ("git push origin :ai/dev1-x", "deletes remote branch"),
        ("git push --all origin", "every local branch"),                               # P8
        ("git push --mirror origin", "every ref"),
        ("git push --tags origin", "every tag"),
        ("git push --prune origin ai/dev1-x", "deletes remote branches that are gone"),
        ("git push https://dev.azure.com/acme/Proj/_git/repo ai/dev1-x", "URL"),       # P9
    ])
    def test_risky_pushes_ask_and_name_the_risk(self, repo, command, risk):
        d = bash(repo, command, **TRUST)
        assert asks(d), command
        assert risk in d["permissionDecisionReason"], d["permissionDecisionReason"]

    @pytest.mark.parametrize("command", [
        "git -C . push origin ai/dev1-x",                                              # P10
        "git -c remote.origin.pushurl=https://x.invalid/r push origin ai/dev1-x",
        "git push origin HEAD",                                                        # P13
        "git push",
        "git push origin ai/dev1-*",
        "git push origin ai/other-dev-x",                                              # P14
        'bash -c "git push origin ai/dev1-x"',                                         # P16
        'powershell -Command "git push origin ai/dev1-x"',
        "cd sub && git push origin ai/dev1-x",
        "GIT_SSH_COMMAND=ssh git push origin ai/dev1-x",
        "git push origin ai/dev1-x ai/dev1-y",
        "az repos pr create --title t --source-branch ai/dev1-x",                      # P17
        "az repos pr update --id 7 --status completed",
    ])
    def test_out_of_scope_forms_ask(self, repo, command):
        assert asks(bash(repo, command, **TRUST)), command

    def test_p15_options_absent_keeps_the_old_ask(self, repo):
        d = bash(repo, "git push origin ai/dev1-x")
        assert asks(d) and "Scoped trust" not in d["permissionDecisionReason"]

    def test_p16_powershell_folder_change(self, repo):
        assert asks(bash(repo, "Set-Location sub; git push origin ai/dev1-x", tool="PowerShell", **TRUST))

    @pytest.mark.parametrize("key,value", [
        ("remote.origin.push", "refs/heads/ai/dev1-x:refs/heads/dev"),                 # P11
        ("remote.origin.pushurl", "https://dev.azure.com/acme/Proj/_git/other"),
        ("remote.origin.mirror", "true"),
        ("push.default", "upstream"),
        ("url.https://evil.invalid/.pushInsteadOf", "https://acme@dev.azure.com/"),
    ])
    def test_p11_config_redirects_ask(self, repo, key, value):
        _git(repo, "config", key, value, env=_env(repo.parent))
        d = bash(repo, "git push origin ai/dev1-x", **TRUST)
        assert asks(d) and "Scoped trust did not apply" in d["permissionDecisionReason"]

    def test_p12_tag_only_name_asks(self, repo):
        _git(repo, "tag", "ai/dev1-tagonly", env=_env(repo.parent))
        assert asks(bash(repo, "git push origin ai/dev1-tagonly", **TRUST))

    def test_p12_branch_and_tag_with_one_name_asks(self, repo):
        _git(repo, "tag", "ai/dev1-x", env=_env(repo.parent))
        assert asks(bash(repo, "git push origin ai/dev1-x", **TRUST))

    def test_other_organization_asks(self, repo):
        d = bash(repo, "git push origin ai/dev1-x", **dict(TRUST, ado_organization="contoso"))
        assert asks(d) and "organization" in d["permissionDecisionReason"]

    def test_no_organization_asks(self, repo):
        assert asks(bash(repo, "git push origin ai/dev1-x", trusted_push_branches='["ai/dev1-*"]'))

    def test_user_protected_pattern_wins_over_trust(self, repo):
        opts = dict(TRUST, protected_branches='["ai/dev1-x"]')
        assert asks(bash(repo, "git push origin ai/dev1-x", **opts))

    def test_protected_match_ignores_letter_case(self, repo):
        _git(repo, "branch", "Main-fix", env=_env(repo.parent))
        _git(repo, "branch", "Master", env=_env(repo.parent)) if os.name != "nt" else None
        assert asks(bash(repo, "git push origin MAIN", **dict(TRUST, trusted_push_branches='["*"]')))

    def test_a_bad_pattern_switches_trust_off_and_says_so(self, repo):
        d = bash(repo, "git push origin ai/dev1-x", **dict(TRUST, trusted_push_branches='["ai/dev1-*", "bad branch"]'))
        assert asks(d) and "not a branch pattern" in d["permissionDecisionReason"]

    def test_no_audit_line_when_it_asks(self, repo):
        bash(repo, "git push origin ai/dev1-x:dev", **TRUST)
        assert audit_lines(repo) == []

    def test_risk_labels_reach_users_who_never_opted_in(self, repo):
        d = bash(repo, "git push --force origin main")
        assert "force push" in d["permissionDecisionReason"]
        assert "protected branch `main`" in d["permissionDecisionReason"]


class TestRemoteUrls:
    """Found by the automated review of 8.6.0."""

    def test_an_alias_that_git_rewrites_to_azure_devops_still_asks(self, repo):
        env = _env(repo.parent)
        _git(repo, "remote", "set-url", "origin", "https://ado-alias/acme/Proj/_git/repo", env=env)
        _git(repo, "config", "url.https://dev.azure.com/.insteadOf", "https://ado-alias/", env=env)
        assert asks(bash(repo, "git push origin main"))           # options off: the gate itself
        assert asks(bash(repo, "git push origin ai/dev1-x", **TRUST))

    @pytest.mark.parametrize("url", [
        "https://evil.example?@dev.azure.com/acme/Proj/_git/repo",  # git connects to evil.example
        "https://evil.example#@dev.azure.com/acme/Proj/_git/repo",
        "https://dev.azure.com.evil.example/acme/Proj/_git/repo",
        "https://dev.azure.com:8443/acme/Proj/_git/repo",
        "https://dev.azure.com/acme/../evil/Proj/_git/repo",         # normalises to org `evil`
        "https://dev.azure.com/acme/%2e%2e/evil/Proj/_git/repo",
        "https://dev.azure.com//acme/Proj/_git/repo",
        "git@ssh.dev.azure.com:v3/acme/../evil/repo",
    ])
    def test_a_confusable_remote_url_is_never_trusted(self, repo, url):
        _git(repo, "remote", "set-url", "origin", url, env=_env(repo.parent))
        assert asks(bash(repo, "git push origin ai/dev1-x", **TRUST)), url


class TestPowerShellParsing:
    """The gate reads a PowerShell command with PowerShell's rules (found in review; the gap
    predates scoped trust): a backslash is literal, so `"a\\"` closes the string, and a lone
    carriage return ends a command."""

    @pytest.mark.parametrize("command", [
        'echo "a\\"; git push -f origin main; echo "b"',
        "git config x y\rgit push origin main",
        "Write-Host 'it''s'; git push --force origin main",
    ])
    def test_hidden_push_is_found_with_options_off(self, repo, command):
        d = bash(repo, command, tool="PowerShell")
        assert asks(d), command

    def test_bash_keeps_backslash_escapes(self, repo):
        # In bash `\"` stays inside the string, so this is one harmless echo.
        assert bash(repo, 'echo "a\\"; git push -f origin main; echo b"') is None


# ------------------------------------------------------------------ MCP PR writes: M1-M10

PR_ON = dict(TRUST, trusted_pr_writes="true")


def _pr(pr_id=42, source="refs/heads/ai/dev1-x", target="refs/heads/dev", status=1, by=None, **extra):
    pr = {"pullRequestId": pr_id, "status": status, "sourceRefName": source, "targetRefName": target,
          "createdBy": dict(by or ME, displayName="x"), "title": "t",
          "repository": {"id": "rid-1", "name": "repo", "project": {"name": "Proj"}}}
    pr.update(extra)
    return pr


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "profile.md").write_text(
        "---\nidentity:\n  displayName: \"Me\"\n  email: \"me@example.com\"\n"
        f"  guid: \"{ME['id']}\"\n  uniqueName: \"me@example.com\"\nrole: \"dev\"\n", encoding="utf-8")
    return tmp_path


def record(tmp, tool, tool_input, response, **opts):
    env = _env(tmp, **(opts or PR_ON))
    payload = {"hook_event_name": "PostToolUse", "tool_name": PREFIX + tool, "tool_input": tool_input,
               "tool_response": response, "tool_use_id": "toolu_" + str(time.time_ns())}
    p = subprocess.run([sys.executable, str(RECORDER)], input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, env=env, timeout=60)
    assert p.returncode == 0 and not p.stdout.strip(), p.stderr


def mcp(tmp, tool, tool_input, **opts):
    env = _env(tmp, **(opts if opts else PR_ON))
    payload = {"hook_event_name": "PreToolUse", "tool_name": PREFIX + tool, "tool_input": tool_input,
               "tool_use_id": "toolu_" + str(time.time_ns())}
    p = subprocess.run([sys.executable, str(CONFIRM)], input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, env=env, timeout=60)
    assert p.returncode == 0, p.stderr
    out = p.stdout.decode("utf-8").strip()
    return json.loads(out)["hookSpecificOutput"] if out else None


def call_result(obj):
    return {"content": [{"type": "text", "text": json.dumps(obj)}]}


def read_pr(tmp, pr=None, shape="result"):
    pr = pr or _pr()
    resp = {"result": call_result(pr), "content": call_result(pr)["content"], "text": json.dumps(pr)}[shape]
    record(tmp, "repo_get_pull_request_by_id", {"repositoryId": "repo", "project": "Proj",
                                                "pullRequestId": pr["pullRequestId"]}, resp)


EDIT = {"repositoryId": "repo", "project": "Proj", "pullRequestId": 42}


class TestPrWritesInScope:
    @pytest.mark.parametrize("shape", ["result", "content", "text"])
    @pytest.mark.parametrize("change", [{"title": "New title"}, {"description": "Body"},
                                        {"isDraft": True}, {"title": "T", "labels": ["x"]}])
    def test_m1_text_edit_on_own_pr_gets_no_decision(self, data, shape, change):
        read_pr(data, shape=shape)
        assert mcp(data, "repo_update_pull_request", dict(EDIT, **change)) is None

    @pytest.mark.parametrize("tool,extra", [("repo_reply_to_comment", {"threadId": 3, "content": "done"}),
                                            ("repo_create_pull_request_thread", {"content": "note"})])
    def test_m4_reply_and_new_thread(self, data, tool, extra):
        read_pr(data)
        assert mcp(data, tool, dict(EDIT, **extra)) is None
        lines = (data / "data" / "scoped-trust" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
        assert json.loads(lines[-1])["gate"] == "mcp-" + tool

    def test_m6_status_on_own_thread(self, data):
        read_pr(data)
        thread = {"id": 7, "status": "active", "comments": [{"id": 1, "author": dict(ME), "content": "c"}]}
        record(data, "repo_list_pull_request_threads", EDIT, call_result([thread]))
        assert mcp(data, "repo_update_pull_request_thread", dict(EDIT, threadId=7, status="Fixed")) is None

    def test_thread_created_in_this_session_counts_as_own(self, data):
        read_pr(data)
        record(data, "repo_create_pull_request_thread", dict(EDIT, content="n"),
               call_result({"id": 8, "comments": [{"id": 1, "author": {"uniqueName": "x@example.com"}}]}))
        assert mcp(data, "repo_update_pull_request_thread", dict(EDIT, threadId=8, status="Closed")) is None

    def test_pr_created_in_this_session_needs_no_profile(self, tmp_path):
        record(tmp_path, "repo_create_pull_request", {"repositoryId": "repo", "sourceRefName": "refs/heads/ai/dev1-x",
                                                     "targetRefName": "refs/heads/dev", "title": "t"},
               call_result(dict(_pr(), repository="repo", createdBy={"uniqueName": "me@example.com"})))
        assert mcp(tmp_path, "repo_update_pull_request", dict(EDIT, title="x")) is None

    def test_created_by_me_list_verifies_ownership_without_profile(self, tmp_path):
        record(tmp_path, "repo_list_pull_requests_by_repo_or_project", {"repositoryId": "repo", "created_by_me": True},
               call_result([dict(_pr(), repository="repo", createdBy={"uniqueName": "someone@example.com"})]))
        assert mcp(tmp_path, "repo_update_pull_request", dict(EDIT, title="x")) is None

    def test_extra_target_branch_option(self, data):
        read_pr(data, _pr(target="refs/heads/main"))
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, title="x")))
        opts = dict(PR_ON, trusted_pr_targets='["dev", "main"]')
        assert mcp(data, "repo_update_pull_request", dict(EDIT, title="x"), **opts) is None


class TestPrWritesStillAsk:
    @pytest.mark.parametrize("change,risk", [
        ({"status": "Abandoned"}, "ABANDONS"),                                          # M2
        ({"autoComplete": True}, "AUTO-COMPLETE"),                                     # M3
        ({"title": "x", "bypassReason": "hotfix"}, "BYPASSES"),
        ({"mergeStrategy": "Squash"}, None),
        ({"targetRefName": "refs/heads/main"}, "target branch"),
        ({"title": "x", "deleteSourceBranch": True}, "deletes the source branch"),
    ])
    def test_m2_m3_dangerous_fields_ask(self, data, change, risk):
        read_pr(data)
        d = mcp(data, "repo_update_pull_request", dict(EDIT, **change))
        assert asks(d)
        if risk:
            assert risk in d["permissionDecisionReason"]

    @pytest.mark.parametrize("pr", [_pr(source="refs/heads/feature/x"),             # M5
                                    _pr(by=OTHER),
                                    _pr(status=3), _pr(status=2),
                                    _pr(source="refs/heads/ai/dev1-x", target="refs/heads/production")])
    def test_m5_not_own_trusted_active_pr(self, data, pr):
        read_pr(data, pr)
        assert asks(mcp(data, "repo_reply_to_comment", dict(EDIT, threadId=1, content="c")))

    def test_m7_reviewer_thread_status_asks(self, data):
        read_pr(data)
        thread = {"id": 7, "comments": [{"id": 1, "author": dict(OTHER)}, {"id": 2, "author": dict(ME)}]}
        record(data, "repo_list_pull_request_threads", EDIT, call_result([thread]))
        d = mcp(data, "repo_update_pull_request_thread", dict(EDIT, threadId=7, status="Fixed"))
        assert asks(d) and "someone else" in d["permissionDecisionReason"]

    def test_m8_no_record_asks_and_says_how_to_fix(self, data):
        d = mcp(data, "repo_update_pull_request", dict(EDIT, title="x"))
        assert asks(d) and "repo_get_pull_request_by_id" in d["permissionDecisionReason"]

    def test_m8_stale_record_asks(self, data):
        read_pr(data)
        path = data / "data" / "scoped-trust" / "records.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        for value in records.values():
            value["at"] -= 3600
        path.write_text(json.dumps(records), encoding="utf-8")
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, title="x")))

    @pytest.mark.parametrize("tool,tool_input", [                                     # M9
        ("repo_vote_pull_request", dict(EDIT, vote="Approved")),
        ("repo_update_pull_request_reviewers", dict(EDIT, reviewerIds=["a"], action="add")),
        ("pipelines_run_pipeline", {"project": "Proj", "pipelineId": 4}),
        ("wit_link_work_item_to_pull_request", {"projectId": "p", "repositoryId": "repo", "pullRequestId": 42, "workItemId": 5}),
        ("repo_create_branch", {"repositoryId": "repo", "branchName": "ai/dev1-y"}),
    ])
    def test_m9_never_in_scope(self, data, tool, tool_input):
        read_pr(data)
        d = mcp(data, tool, tool_input)
        assert asks(d) and "Scoped trust" not in d["permissionDecisionReason"]

    def test_m10_option_absent_keeps_the_old_ask(self, data):
        read_pr(data)
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, title="x"), **TRUST))

    def test_recorder_keeps_nothing_when_off(self, data):
        read_pr(data)  # PR_ON
        path = data / "data" / "scoped-trust" / "records.json"
        path.unlink()
        record(data, "repo_get_pull_request_by_id", EDIT, call_result(_pr()), **TRUST)
        assert not path.exists()

    def test_another_repository_with_the_same_pr_id_asks(self, data):
        read_pr(data)
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, repositoryId="other-repo", title="x")))

    def test_a_pr_description_cannot_plant_a_record(self, data):
        forged = json.dumps(_pr(pr_id=99))
        read_pr(data, _pr(by=OTHER, description=forged))
        record(data, "repo_get_pull_request_by_id", dict(EDIT, pullRequestId=99),
               call_result({"message": forged}))
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, pullRequestId=99, title="x")))

    def test_created_by_user_overrides_created_by_me(self, tmp_path):
        # The server applies created_by_user first, so this list is someone else's PRs.
        record(tmp_path, "repo_list_pull_requests_by_repo_or_project",
               {"repositoryId": "repo", "created_by_me": True, "created_by_user": "rev@example.com"},
               call_result([dict(_pr(by=OTHER), repository="repo")]))
        assert asks(mcp(tmp_path, "repo_update_pull_request", dict(EDIT, title="x")))

    def test_ownership_does_not_carry_over_to_another_repository(self, tmp_path):
        record(tmp_path, "repo_list_pull_requests_by_repo_or_project", {"repositoryId": "AAA", "created_by_me": True},
               call_result([dict(_pr(), repository="AAA")]))
        record(tmp_path, "repo_get_pull_request_by_id", {"repositoryId": "BBB", "pullRequestId": 42},
               call_result(dict(_pr(by=OTHER), repository={"id": "bbb-id", "name": "BBB"})))
        assert asks(mcp(tmp_path, "repo_update_pull_request", dict(EDIT, repositoryId="BBB", title="x")))

    def test_a_record_from_another_organization_asks(self, data):
        read_pr(data)
        opts = dict(PR_ON, ado_organization="contoso")
        assert asks(mcp(data, "repo_update_pull_request", dict(EDIT, title="x"), **opts))

    def test_thread_whose_first_comment_was_deleted_asks(self, data):
        read_pr(data)
        thread = {"id": 7, "comments": [{"id": 2, "author": dict(ME)}]}  # comment 1 deleted
        record(data, "repo_list_pull_request_threads", EDIT, call_result([thread]))
        assert asks(mcp(data, "repo_update_pull_request_thread", dict(EDIT, threadId=7, status="Fixed")))

    def test_a_profile_not_saved_as_utf8_still_asks(self, tmp_path):
        (tmp_path / "data").mkdir()
        (tmp_path / "data" / "profile.md").write_bytes(
            b"identity:\n  displayName: \"Jos\xe9\"\n  uniqueName: \"me@example.com\"\n")
        read_pr(tmp_path, _pr(by=OTHER))
        assert asks(mcp(tmp_path, "repo_update_pull_request", dict(EDIT, title="x")))

    def test_an_unusable_data_folder_still_asks(self, tmp_path):
        blocker = tmp_path / "not-a-folder"
        blocker.write_text("x", encoding="utf-8")
        env_opts = dict(PR_ON)
        payload = {"hook_event_name": "PreToolUse", "tool_name": PREFIX + "repo_update_pull_request",
                   "tool_input": dict(EDIT, title="x")}
        env = _env(tmp_path, **env_opts)
        env["CLAUDE_PLUGIN_DATA"] = str(blocker)
        p = subprocess.run([sys.executable, str(CONFIRM)], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, env=env, timeout=60)
        assert json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"

    def test_no_profile_identity_asks_and_says_why(self, tmp_path):
        read_pr(tmp_path)
        d = mcp(tmp_path, "repo_update_pull_request", dict(EDIT, title="x"))
        assert asks(d) and "/init profile" in d["permissionDecisionReason"]


# ------------------------------------------------------------------ session start

def test_session_start_warns_about_bad_options(tmp_path):
    env = _env(tmp_path, trusted_push_branches='["bad branch"]', trusted_pr_writes="true")
    p = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "session_start_check.py")], input=b"{}",
                       capture_output=True, env=env, timeout=60)
    text = p.stdout.decode("utf-8")
    assert "Scoped trust" in text and "not a branch pattern" in text


def test_session_start_is_silent_about_trust_when_off(tmp_path):
    env = _env(tmp_path)
    p = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "session_start_check.py")], input=b"{}",
                       capture_output=True, env=env, timeout=60)
    assert "Scoped trust" not in p.stdout.decode("utf-8")
