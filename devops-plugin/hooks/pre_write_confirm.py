#!/usr/bin/env python3
"""PreToolUse hook: describe Azure DevOps MCP writes according to the guard mode.

hooks.json routes ONLY the listed write tools here (list: rules/write-gate.md; the
hooks.json matcher is the enforcement copy; tests/test_write_confirm.py keeps the two in
sync), so every call that reaches this script is a write. It builds one line naming the
action, its target and its risk (abandon, auto-complete, policy bypass, target change,
vote, pipeline run, comment others will see) and hands it to `hooklib.gate()`:

  advise (default)  the line goes to the agent as context; the write goes ahead.
  ask               Claude Code asks the user before the write.
  deny              the write is refused.
  off               nothing.

The mode is the `guard_mode` plugin option, overridden by the DEVOPS_GUARD_MODE
environment variable. The four tools validated by pre_write_validate.py are NOT routed here.

Stdlib-only (plus the vendored hooklib). Fail-OPEN (no output, exit 0) on any
internal error or after 8s.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
import hooklib  # noqa: E402

ENV = "DEVOPS_GUARD_MODE"

# hooklib writes JSON with ensure_ascii=False; on Windows a piped stdout defaults to
# cp1252, so a non-ASCII wiki path or title would raise and the note would be lost.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

# tool_input keys that identify WHERE a write lands, in display order.
_TARGET_KEYS = (
    "project", "repositoryId", "pullRequestId", "threadId", "commentId",
    "workItemId", "id", "ids", "parentId", "pipelineId", "definitionId", "buildId",
    "stageName", "branchName", "sourceRefName", "targetRefName", "wikiIdentifier",
    "path", "team", "planId", "suiteId", "testCaseId", "artifactName", "destinationPath",
)
# tool_input keys that describe WHAT changes (status/vote = merge/abandon/approve).
_CHANGE_KEYS = ("status", "vote", "state", "autoComplete", "deleteSourceBranch",
                "mergeStrategy", "action")


def _short(value, limit=80):
    if isinstance(value, (dict, list)):
        if isinstance(value, list) and len(value) > 5:
            text = f"[{len(value)} items]"
        else:
            text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _risks(tool, tool_input):
    """What is at stake, in plain words, so a title edit and an abandon never read alike."""
    out = []
    status = str(tool_input.get("status") or "")
    if tool == "repo_update_pull_request":
        if status.lower() == "abandoned":
            out.append("ABANDONS the pull request")
        if tool_input.get("autoComplete") is True:
            out.append("turns on AUTO-COMPLETE: the PR merges by itself once policies pass")
        elif tool_input.get("autoComplete") is False:
            out.append("cancels auto-complete")
        if tool_input.get("bypassReason"):
            out.append("BYPASSES branch policies")
        if tool_input.get("targetRefName"):
            out.append("changes the target branch")
        if tool_input.get("deleteSourceBranch") is True:
            out.append("deletes the source branch on completion")
        if "labels" in tool_input:
            out.append("replaces every label on the PR")
        if tool_input.get("isDraft") is False:
            out.append("publishes a draft, which notifies reviewers")
    elif tool == "repo_vote_pull_request":
        out.append(f"casts vote `{tool_input.get('vote')}`")
    elif tool == "repo_update_pull_request_reviewers":
        out.append("changes the reviewers")
    elif tool == "repo_update_pull_request_thread" and status:
        out.append(f"sets the thread to `{status}` (resolving a reviewer's thread can satisfy a policy)")
    elif tool.startswith("pipelines_run"):
        out.append("starts a pipeline run")
    elif tool in ("repo_reply_to_comment", "repo_create_pull_request_thread", "wit_update_work_item_comment"):
        out.append("posts a comment others will see")
    for key in ("updates", "items", "workItems", "testCases"):
        value = tool_input.get(key)
        if isinstance(value, list) and len(value) > 1:
            out.append(f"changes {len(value)} items in one call")
            break
    return out


def _reason(tool, tool_input):
    action = tool.replace("_", " ")
    parts = []
    for key in _TARGET_KEYS + _CHANGE_KEYS:
        value = tool_input.get(key)
        if value not in (None, "", [], {}):
            parts.append(f"{key}={_short(value)}")
    for key in ("updates", "items", "workItems", "testCases"):
        value = tool_input.get(key)
        if isinstance(value, list) and value:
            parts.append(f"{len(value)} {key}")
            break
    where = "; ".join(parts) if parts else "no target identifiers in the request"
    text = f"[DevOps] Azure DevOps write: {action} ({where})."
    risks = _risks(tool, tool_input)
    if risks:
        text += " Risk: " + "; ".join(risks) + "."
    return text + " Report what changed (rules/write-gate.md)."


def main():
    hooklib.watchdog(8.0)
    payload = hooklib.read_payload()
    if payload is None:
        return 0
    name = str(payload.get("tool_name") or "")
    if "azure-devops__" not in name:
        return 0
    tool = name.rsplit("azure-devops__", 1)[-1]
    tool_input = hooklib.tool_input(payload)
    try:
        reason = _reason(tool, tool_input)
    except Exception:
        reason = f"[DevOps] Azure DevOps write: {tool}. Report what changed (rules/write-gate.md)."
    hooklib.gate(reason, env=ENV)
    return 0


if __name__ == "__main__":
    hooklib.run(main)
