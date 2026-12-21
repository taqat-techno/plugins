"""hooks/pre_bash_write_gate.py: describe Azure DevOps CLI writes and ADO pushes.

The hook classifies az commands with the same verb rule as /cli-run and hands every write
(and every push to an Azure DevOps remote) to hooklib.gate(): advise by default (context,
no permissionDecision), ask / deny / off when the user set guard_mode or
DEVOPS_GUARD_MODE. DEVOPS_BASH_WRITE_GATE=off still switches the hook off. Reads and
unrelated commands get nothing. Run as a subprocess, the way Claude Code runs it. Offline;
nothing is pushed.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "pre_bash_write_gate.py"
sys.path.insert(0, str(PLUGIN / "hooks"))

import pre_bash_write_gate as gate  # noqa: E402

GIT = shutil.which("git")


MODE_VARS = ("DEVOPS_GUARD_MODE", "CLAUDE_PLUGIN_OPTION_GUARD_MODE", "DEVOPS_BASH_WRITE_GATE")


def run(command, cwd=None, tool="Bash", **env):
    payload = {"tool_name": tool, "tool_input": {"command": command}}
    if cwd:
        payload["cwd"] = str(cwd)
    e = {k: v for k, v in os.environ.items() if k not in MODE_VARS}
    e.update(env)
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, env=e, timeout=30, cwd=str(cwd or PLUGIN))
    assert p.returncode == 0, p.stderr
    out = p.stdout.decode("utf-8").strip()
    return json.loads(out)["hookSpecificOutput"] if out else None


def advice(out):
    """The default: a note for the agent, no permission decision."""
    assert out is not None and "permissionDecision" not in out, out
    return out["additionalContext"]


def asks(out):
    return out is not None and out.get("permissionDecision") == "ask"


@pytest.mark.parametrize("command", [
    "az boards work-item update --id 12 --state Done",
    "az repos pr update --id 7 --status completed",
    "az pipelines run --name build",
    "az pipelines variable-group delete --id 3 --yes",
    "az devops project delete --id 1234 --query id",      # --query never makes a read
    "az devops extension install --extension-id x --publisher-id y",
    "az repos pr set-vote --id 7 --vote approve",
    "az boards work-item create --title T --type Task -o table",
    "az devops invoke --area wit --resource workitems --http-method PATCH",
    "az devops invoke --area wit --resource workitems --in-file body.json",
    "az boards frobnicate --id 1",                        # unknown verb = write
    "cd repo && az repos pr update --id 7 --status abandoned",
    "bash -lc 'az boards work-item update --id 1 --state Closed'",
    'eval "az pipelines run --name x"',
    "sudo -E az boards work-item delete --id 4 --yes",
    'powershell -Command "az repos pr update --id 1 --status completed"',
])
def test_az_writes_are_described_by_default(command):
    text = advice(run(command))
    assert "Azure DevOps CLI write" in text, command
    assert "ALLOW" not in text  # no override token


@pytest.mark.parametrize("command", [
    "az boards work-item update --id 12 --state Done",
    'powershell -Command "az repos pr update --id 1 --status completed"',
])
def test_az_writes_ask_in_ask_mode(command):
    out = run(command, DEVOPS_GUARD_MODE="ask")
    assert asks(out), command
    assert "Azure DevOps CLI write" in out["permissionDecisionReason"]


@pytest.mark.parametrize("command", [
    "az boards work-item show --id 12",
    "az boards query --wiql 'SELECT [System.Id] FROM WorkItems'",
    "az repos pr list --status active -o table",
    "az pipelines runs list --top 5",
    "az devops team list-member --team T",
    "az devops invoke --area wit --resource workitems",
    "az devops invoke --area wit --resource workitems --http-method GET",
    "az boards work-item update --help",
    "az account show",                    # not an Azure DevOps group
    "az login",
    'echo "az boards work-item update --id 1"',
    'git commit -m "az repos pr update --status completed"',
    "ls -la",
    "lazy-cmd --frobnicate",
])
def test_reads_and_other_commands_pass_silently(command):
    assert run(command) is None, command


@pytest.mark.parametrize("value", ["off", "0", "false"])
def test_legacy_opt_out_still_works(value):
    assert run("az pipelines run --name x", DEVOPS_BASH_WRITE_GATE=value) is None
    # an explicit DEVOPS_GUARD_MODE is the user's newer choice and wins over the legacy switch
    out = run("az pipelines run --name x", DEVOPS_BASH_WRITE_GATE=value, DEVOPS_GUARD_MODE="ask")
    assert out is not None and out.get("permissionDecision") == "ask"


def test_guard_mode_off():
    assert run("az pipelines run --name x", DEVOPS_GUARD_MODE="off") is None


def test_deny_mode_refuses():
    out = run("az pipelines run --name x", DEVOPS_GUARD_MODE="deny")
    assert out["permissionDecision"] == "deny"


def test_plugin_option_sets_the_mode():
    assert asks(run("az pipelines run --name x", CLAUDE_PLUGIN_OPTION_GUARD_MODE="ask"))


def test_unknown_mode_falls_back_to_advise():
    assert advice(run("az pipelines run --name x", DEVOPS_GUARD_MODE="paranoid"))


def test_bad_payload_fails_open():
    p = subprocess.run([sys.executable, str(HOOK)], input=b"not json", capture_output=True,
                       timeout=30)
    assert p.returncode == 0 and p.stdout.strip() == b""


def test_token_in_command_is_redacted_in_the_reason():
    out = run("az devops login --organization x token=abcdef0123456789")
    assert "abcdef0123456789" not in advice(out)
    out = run("az devops login --organization x token=abcdef0123456789", DEVOPS_GUARD_MODE="ask")
    assert "abcdef0123456789" not in out["permissionDecisionReason"]


# ------------------------------------------------------------- git push

def test_git_push_parse():
    assert gate.git_push(["git", "push", "origin", "main"]) == (None, "origin")
    assert gate.git_push(["git", "-C", "repo", "push", "-u", "--force-with-lease"]) == ("repo", None)
    assert gate.git_push(["git", "-c", "x=y", "push", "-o", "ci.skip", "ado"]) == (None, "ado")
    assert gate.git_push(["git", "status"]) is None


def test_git_push_to_an_ado_url_is_described_without_a_repo(tmp_path):
    text = advice(run("git push https://dev.azure.com/contoso/proj/_git/repo main", cwd=tmp_path))
    assert "pushes to a URL" in text


@pytest.mark.skipif(not GIT, reason="git not installed")
class TestPushToRemotes:
    def _repo(self, tmp_path, url):
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "remote", "add", "origin", url], cwd=repo, check=True)
        return repo

    @pytest.mark.parametrize("url", [
        "https://contoso@dev.azure.com/contoso/proj/_git/repo",
        "git@ssh.dev.azure.com:v3/contoso/proj/repo",
        "https://contoso.visualstudio.com/proj/_git/repo",
    ])
    def test_push_to_ado_remote_is_described(self, tmp_path, url):
        repo = self._repo(tmp_path, url)
        for command in ("git push", "git push origin feature/x", "git push -u origin HEAD"):
            assert "Azure DevOps remote" in advice(run(command, cwd=repo)), command
        assert asks(run("git push origin feature/x", cwd=repo, DEVOPS_GUARD_MODE="ask"))

    def test_push_to_other_host_is_silent(self, tmp_path):
        repo = self._repo(tmp_path, "https://github.com/example/repo.git")
        assert run("git push origin main", cwd=repo) is None
        assert run("git fetch origin && git diff origin/main...HEAD", cwd=repo) is None

    def test_git_dash_c_points_at_the_repo(self, tmp_path):
        self._repo(tmp_path, "https://dev.azure.com/contoso/proj/_git/repo")
        assert "Azure DevOps remote" in advice(run("git -C repo push", cwd=tmp_path))

    def test_an_alias_that_git_rewrites_to_azure_devops_is_still_found(self, tmp_path):
        repo = self._repo(tmp_path, "https://ado-alias/acme/Proj/_git/repo")
        subprocess.run(["git", "config", "url.https://dev.azure.com/.insteadOf", "https://ado-alias/"],
                       cwd=repo, check=True)
        assert "Azure DevOps remote" in advice(run("git push origin main", cwd=repo))

    @pytest.mark.parametrize("command,risk", [
        ("git push origin feat:dev", "onto remote `dev`"),
        ("git push origin +feat", "force push"),
        ("git push --force origin feat", "force push"),
        ("git push -f origin feat", "force push"),
        ("git push --force-with-lease origin feat", "force push"),
        ("git push origin dev", "protected branch `dev`"),
        ("git push origin main", "protected branch `main`"),
        ("git push origin MAIN", "protected branch `MAIN`"),
        ("git push origin release/1.2", "protected branch `release/1.2`"),
        ("git push origin --delete feat", "deletes remote branches"),
        ("git push origin :feat", "deletes remote branch"),
        ("git push --all origin", "every local branch"),
        ("git push --mirror origin", "every ref"),
        ("git push --tags origin", "every tag"),
        ("git push --prune origin feat", "deletes remote branches that are gone"),
        ("git push --no-verify origin feat", "skips the pre-push hook"),
        ("git push", "no branch named"),
    ])
    def test_risky_pushes_name_the_risk(self, tmp_path, command, risk):
        repo = self._repo(tmp_path, "https://dev.azure.com/acme/Proj/_git/repo")
        text = advice(run(command, cwd=repo))
        assert risk in text, text

    @pytest.mark.parametrize("command", [
        'echo "a\\"; git push -f origin main; echo "b"',
        "git config x y\rgit push origin main",
        "Write-Host 'it''s'; git push --force origin main",
    ])
    def test_powershell_hidden_push_is_found(self, tmp_path, command):
        # PowerShell rules: a backslash is literal, so `"a\"` closes the string, and a
        # lone carriage return ends a command.
        repo = self._repo(tmp_path, "https://dev.azure.com/acme/Proj/_git/repo")
        assert "Azure DevOps remote" in advice(run(command, cwd=repo, tool="PowerShell"))

    def test_bash_keeps_backslash_escapes(self, tmp_path):
        # In bash `\"` stays inside the string, so this is one harmless echo.
        repo = self._repo(tmp_path, "https://dev.azure.com/acme/Proj/_git/repo")
        assert run('echo "a\\"; git push -f origin main; echo b"', cwd=repo) is None
