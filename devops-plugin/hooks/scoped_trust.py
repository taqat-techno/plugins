#!/usr/bin/env python3
"""Scoped trust: the narrow cases in which the devops write gates make no decision.

Opt-in, default off. With every option below unset, nothing here changes a decision: the
gates ask exactly as before. The design, and why each condition exists, is in
rules/write-gate.md ("Scoped trust").

* No decision, never `allow`. For an in-scope call a gate prints nothing and exits 0, so
  the user's own permission rules, other hooks and the normal permission flow decide.
* Fail closed. Any doubt (a parse it cannot fully read, a bad pattern, a missing record,
  an error) keeps the gate's normal `ask`.
* Option values come only from the user's or managed settings (Claude Code stores plugin
  options under `pluginConfigs`, which a repository's .claude/settings.json cannot set),
  so a cloned repository cannot widen trust.

Plugin options (exported to hooks as CLAUDE_PLUGIN_OPTION_<KEY>):
  trusted_push_branches  branch globs a plain `git push` may go to with no plugin prompt
  protected_branches     extra globs that are never trusted (BUILTIN_PROTECTED always apply)
  trusted_pr_writes      true: safe edits, replies and threads on your own PRs (see below)
  trusted_pr_targets     target branches such a PR may point at (default dev, develop)

PR writes need a record of the PR: who opened it, its branches, its status. The hooks have
no network access and, with browser sign-in, no token, so the record comes from what the
MCP server itself returned. This file is also the PostToolUse hook that keeps those
records: run on the PR read tools, it stores the PR and thread fields the checks need in
${CLAUDE_PLUGIN_DATA}/scoped-trust/records.json for RECORD_TTL seconds. A write with no
fresh record asks, and its prompt says to read the PR first.

Every "in scope, no decision" result is appended to
${CLAUDE_PLUGIN_DATA}/scoped-trust/audit.jsonl.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
import hooklib  # noqa: E402

BUILTIN_PROTECTED = ("dev", "develop", "stage", "staging", "production", "prod", "main",
                     "master", "release/*", "hotfix/*")
DEFAULT_PR_TARGETS = ("dev", "develop")
RECORD_TTL = 30 * 60
MAX_RECORDS = 300
AUDIT_MAX_BYTES = 512 * 1024

_PATTERN_RE = re.compile(r"^[A-Za-z0-9._/*?-]+$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$")
_REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
_TRUE = ("1", "true", "yes", "on")

# repo_update_pull_request keys that only edit text, draft state or labels.
PR_EDIT_KEYS = {"repositoryId", "project", "pullRequestId", "title", "description", "isDraft",
                "labels"}
PR_THREAD_TOOLS = {"repo_reply_to_comment", "repo_create_pull_request_thread"}
# Every MCP tool that scoped trust can ever leave to the user's own rules.
PR_EDIT_TOOLS = PR_THREAD_TOOLS | {"repo_update_pull_request", "repo_update_pull_request_thread"}
RECORD_TOOLS = {"repo_get_pull_request_by_id", "repo_list_pull_requests_by_repo_or_project",
                "repo_create_pull_request", "repo_update_pull_request",
                "repo_list_pull_request_threads", "repo_create_pull_request_thread",
                "repo_update_pull_request_thread"}


# ------------------------------------------------------------------ configuration

def _opt(key):
    return os.environ.get("CLAUDE_PLUGIN_OPTION_" + key.upper(), "")


def parse_list(raw):
    """A multi-value option: a JSON array, or values separated by commas or new lines."""
    raw = (raw or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            value = json.loads(raw)
            if isinstance(value, list):
                return [str(v).strip() for v in value if str(v).strip()]
        except ValueError:
            pass
    return [part.strip().strip('"\'') for part in re.split(r"[,\n;]", raw) if part.strip().strip('"\'')]


class Config:
    def __init__(self, env=None):
        get = (lambda k: (env or {}).get("CLAUDE_PLUGIN_OPTION_" + k.upper(), "")) if env is not None else _opt
        self.errors = []
        self.trusted = self._patterns(parse_list(get("trusted_push_branches")), "trusted_push_branches")
        self.protected = list(BUILTIN_PROTECTED) + self._patterns(
            parse_list(get("protected_branches")), "protected_branches")
        raw_targets = get("trusted_pr_targets")
        targets = parse_list(raw_targets) if raw_targets.strip() else list(DEFAULT_PR_TARGETS)
        self.pr_targets = self._patterns(targets, "trusted_pr_targets")
        self.pr_writes = get("trusted_pr_writes").strip().lower() in _TRUE
        org = get("ado_organization").strip() or os.environ.get("ADO_ORGANIZATION", "").strip()
        self.organization = org

    def _patterns(self, values, option):
        good = []
        for value in values:
            if _PATTERN_RE.match(value) and not value.startswith("-") and ".." not in value:
                good.append(value)
            else:
                self.errors.append(f"{option}: {value!r} is not a branch pattern "
                                   "(letters, digits, . _ / - and the wildcards * ?)")
        return good

    @property
    def push_enabled(self):
        return bool(self.trusted)

    @property
    def pr_enabled(self):
        return self.pr_writes and bool(self.trusted)

    @property
    def configured(self):
        return self.push_enabled or self.pr_writes

    def is_protected(self, branch):
        low = branch.casefold()
        return any(fnmatch.fnmatchcase(low, p.casefold()) for p in self.protected)

    def is_trusted(self, branch):
        return any(fnmatch.fnmatchcase(branch, p) for p in self.trusted) and not self.is_protected(branch)

    def is_pr_target(self, branch):
        low = branch.casefold()
        return (any(fnmatch.fnmatchcase(low, p.casefold()) for p in self.pr_targets)
                or self.is_trusted(branch))


def config_warnings(cfg=None):
    """Problems in the scoped-trust options, for the SessionStart check. [] when fine or off."""
    cfg = cfg or Config()
    out = list(cfg.errors)
    if cfg.errors:
        out.append("scoped trust is off until these are fixed: every push and PR write asks")
    if cfg.pr_writes and not cfg.trusted:
        out.append("trusted_pr_writes is on but trusted_push_branches is empty, so it has no effect")
    if cfg.push_enabled and not cfg.organization:
        out.append("trusted_push_branches is set but no organization is configured "
                   "(ado_organization or ADO_ORGANIZATION), so trusted pushes still ask")
    for pattern in cfg.trusted:
        if pattern.strip("*?/") == "":
            out.append(f"trusted_push_branches {pattern!r} trusts every unprotected branch; "
                       "prefer a prefix such as 'ai/<you>-*'")
    return out


# ------------------------------------------------------------------ audit

def _data_dir():
    """The scoped-trust folder, or None when there is none or it cannot be created (then no
    record exists, so every PR write asks)."""
    base = os.environ.get("CLAUDE_PLUGIN_DATA", "").strip()
    if not base:
        return None
    path = os.path.join(base, "scoped-trust")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return None
    return path


def audit(gate, target, rule):
    """Append one "in scope, no decision" line. Never raises."""
    try:
        folder = _data_dir()
        if not folder:
            return
        path = os.path.join(folder, "audit.jsonl")
        if os.path.exists(path) and os.path.getsize(path) > AUDIT_MAX_BYTES:
            os.replace(path, path + ".1")
        line = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "gate": gate,
                "target": hooklib.redact(str(target))[:300], "rule": rule, "decision": "none"}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ------------------------------------------------------------------ git push

_ORG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# One URL path segment as Azure DevOps writes it: no `.` or `..`, and no percent-encoded
# dot, slash or backslash, so no client can normalise the path into another organization.
_SEG_RE = re.compile(r"^(?!\.{1,2}$)(?:[A-Za-z0-9._~()!'*+,;=@-]|%(?![2][eEfF]|[5][cC])[0-9A-Fa-f]{2})+$")
_VS_HOST_RE = re.compile(r"^([a-z0-9][a-z0-9-]*)\.visualstudio\.com$")
_USER_RE = re.compile(r"^[A-Za-z0-9._%+-]+(:[^@/\s]*)?$")


def _org_of(url):
    """The Azure DevOps organization of a remote URL, or None for anything else.

    Parsed strictly: the host must be exactly dev.azure.com, <org>.visualstudio.com,
    ssh.dev.azure.com or vs-ssh.visualstudio.com, and anything git or curl might read
    differently from a simple parse (`?`, `#`, `\\`, whitespace, an odd user part, a port
    other than the default) makes it None, so the push asks. For example
    `https://evil.example?@dev.azure.com/acme/...` connects to evil.example."""
    from urllib.parse import urlsplit
    u = url.strip()
    if not u or any(c in u for c in "?#\\") or any(c.isspace() or ord(c) < 32 for c in u):
        return None
    m = re.match(r"^([A-Za-z0-9._-]+)@(ssh\.dev\.azure\.com|vs-ssh\.visualstudio\.com):v3/([^/]+)/([^/]+)/([^/]+)$", u)
    if m:  # scp-style ssh: <user>@<host>:v3/<org>/<project>/<repo>
        ok = _ORG_RE.match(m.group(3)) and all(_SEG_RE.match(s) for s in m.group(3, 4, 5))
        return m.group(3) if ok else None
    try:
        parts = urlsplit(u)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return None
    if "@" in parts.netloc:
        user = parts.netloc.rsplit("@", 1)[0]
        if parts.netloc.count("@") != 1 or not _USER_RE.match(user):
            return None
    # Only the canonical shapes, every segment strict (no empty, `.`, `..` or encoded separator):
    #   https://dev.azure.com/<org>[/<project>]/_git/<repo>
    #   https://<org>.visualstudio.com[/DefaultCollection][/<project>]/_git/<repo>
    #   ssh://<user>@ssh.dev.azure.com/v3/<org>/<project>/<repo>
    path = parts.path[:-1] if parts.path.endswith("/") else parts.path
    if not path.startswith("/"):
        return None
    segs = path[1:].split("/")
    if not all(_SEG_RE.match(s) for s in segs):
        return None
    scheme = parts.scheme.lower()
    if scheme in ("https", "http") and port in (None, 443, 80):
        vs = _VS_HOST_RE.match(host)
        if host == "dev.azure.com" and len(segs) in (3, 4) and segs[-2] == "_git" and "_git" not in segs[:-2]:
            org = segs[0]
        elif vs:
            rest = segs[1:] if segs and segs[0].lower() == "defaultcollection" else segs
            if len(rest) not in (2, 3) or rest[-2] != "_git" or "_git" in rest[:-2]:
                return None
            org = vs.group(1)
        else:
            return None
    elif scheme == "ssh" and port in (None, 22) and host in ("ssh.dev.azure.com", "vs-ssh.visualstudio.com"):
        if len(segs) != 4 or segs[0] != "v3":
            return None
        org = segs[1]
    else:
        return None
    return org if _ORG_RE.match(org) else None


def _git(cwd, *args):
    try:
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def _git_config(cwd):
    out = _git(cwd, "config", "-z", "--list")
    if out is None:
        return None
    entries = []
    for item in out.split("\0"):
        if not item:
            continue
        key, _, value = item.partition("\n")
        entries.append((key, value))
    return entries


def plain_push(argv):
    """(remote, branch) when argv is exactly `git push [-u|--set-upstream] <remote> <branch>`."""
    if len(argv) < 4 or argv[0] != "git" or argv[1] != "push":
        return None
    positional = []
    for tok in argv[2:]:
        if tok in ("-u", "--set-upstream"):
            continue
        if tok.startswith("-"):
            return None
        positional.append(tok)
    if len(positional) != 2:
        return None
    return positional[0], positional[1]


def push_check(argv, cwd, cfg):
    """(True, rule) when this push is in scope for no decision, else (False, why)."""
    if cfg.errors:
        return False, "the scoped-trust options have errors (" + cfg.errors[0] + ")"
    target = plain_push(argv)
    if target is None:
        return False, ("only `git push [-u] <remote> <branch>` with a named remote and one "
                       "branch can skip the prompt")
    remote, branch = target
    if not _REMOTE_NAME_RE.match(remote):
        return False, f"`{remote}` is not a configured remote name"
    if (not _BRANCH_RE.match(branch) or ".." in branch or "//" in branch or branch.endswith(("/", ".", ".lock"))
            or "/." in branch or branch == "HEAD" or branch.startswith("refs/")):
        return False, f"`{branch}` is not a plain branch name"
    if cfg.is_protected(branch):
        return False, f"`{branch}` is a protected branch"
    if not cfg.is_trusted(branch):
        return False, f"`{branch}` is not in trusted_push_branches"
    if not cfg.organization:
        return False, "no organization is configured (ado_organization or ADO_ORGANIZATION)"
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
        if os.environ.get(var):
            return False, f"{var} is set in the environment"
    if not cwd or not os.path.isdir(cwd):
        return False, "the working folder is unknown"
    config = _git_config(cwd)
    if config is None:
        return False, "git config could not be read"
    values = {}
    for key, value in config:
        values.setdefault(key.lower(), []).append(value)
    prefix = f"remote.{remote.lower()}."
    urls = values.get(prefix + "url", [])
    if len(urls) != 1:
        return False, f"remote `{remote}` does not have exactly one URL"
    url = urls[0]
    org = _org_of(url)
    if org is None:
        return False, f"remote `{remote}` is not an Azure DevOps URL"
    if org.casefold() != cfg.organization.casefold():
        return False, f"remote `{remote}` is in organization `{org}`, not `{cfg.organization}`"
    # pushurl/push redirect the target; vcs hands the push to a remote helper; receivepack
    # runs another program on the server side.
    for key in ("pushurl", "push", "vcs", "receivepack"):
        if values.get(prefix + key):
            return False, f"remote.{remote}.{key} is set"
    if any(v.strip().lower() in _TRUE for v in values.get(prefix + "mirror", [])):
        return False, f"remote.{remote}.mirror is set"
    default = (values.get("push.default") or [""])[-1].strip().lower()
    if default not in ("", "simple", "current"):
        return False, f"push.default is `{default}`"
    for key, vals in values.items():
        if key.startswith("url.") and key.endswith((".insteadof", ".pushinsteadof")):
            if any(v and url.startswith(v) for v in vals):
                return False, f"a `{key}` rule rewrites the remote URL"
    refs = _git(cwd, "for-each-ref", "--format=%(refname)", f"refs/heads/{branch}", f"refs/tags/{branch}")
    if refs is None:
        return False, "local refs could not be read"
    found = {line.strip() for line in refs.splitlines()}
    if f"refs/heads/{branch}" not in found:
        return False, f"there is no local branch `{branch}`"
    if f"refs/tags/{branch}" in found:
        return False, f"a tag is also named `{branch}`"
    return True, f"trusted_push_branches matched `{branch}` on remote `{remote}`"


# ------------------------------------------------------------------ records

def _records_path():
    folder = _data_dir()
    return os.path.join(folder, "records.json") if folder else None


def _load_records():
    path = _records_path()
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_records(records):
    path = _records_path()
    if not path:
        return
    now = time.time()
    fresh = {k: v for k, v in records.items() if now - v.get("at", 0) <= RECORD_TTL}
    if len(fresh) > MAX_RECORDS:
        fresh = dict(sorted(fresh.items(), key=lambda kv: kv[1].get("at", 0))[-MAX_RECORDS:])
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(fresh, fh)
    os.replace(tmp, path)


def _parse(text):
    text = text.strip() if isinstance(text, str) else ""
    if text[:1] not in ("{", "["):
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _objects(response):
    """The top-level objects of an MCP tool response: the result object, or each element of
    a result list. The response may arrive as the CallToolResult, its content array, a JSON
    string or the parsed value (the PostToolUse shape for MCP tools is not documented).

    JSON is parsed only from the response's own text, never from a string field inside a
    result: a PR description or comment written by someone else must not be able to plant
    a record."""
    if isinstance(response, str):
        response = _parse(response)
    if isinstance(response, dict) and isinstance(response.get("content"), list):
        response = response["content"]
    if isinstance(response, list) and response and all(
            isinstance(i, dict) and i.get("type") == "text" for i in response):
        roots = [_parse(i.get("text")) for i in response]
    else:
        roots = [response]
    for root in roots:
        for obj in (root if isinstance(root, list) else [root]):
            if isinstance(obj, dict):
                yield obj


def _status_active(pr):
    status = pr.get("status")
    name = str(pr.get("statusName") or "")
    return status == 1 or str(status).lower() == "active" or name.lower() == "active"


def _person(value):
    if not isinstance(value, dict):
        return {}
    return {k: str(value[k]) for k in ("id", "uniqueName") if value.get(k)}


def record_response(tool, tool_input, response, now=None):
    """Store the PR and thread fields from one read/write response. Returns the count stored."""
    now = now or time.time()
    repo_in = str(tool_input.get("repositoryId") or "")
    pr_in = tool_input.get("pullRequestId")
    # The server filters by the signed-in user only for created_by_me WITHOUT created_by_user:
    # with both, created_by_user wins and the list holds someone else's PRs.
    by_me = (tool == "repo_list_pull_requests_by_repo_or_project" and tool_input.get("created_by_me") is True
             and not tool_input.get("created_by_user"))
    org = Config().organization.casefold()
    records = _load_records()
    stored = 0
    for obj in _objects(response):
        if obj.get("pullRequestId") is not None and obj.get("sourceRefName"):
            repo = obj.get("repository")
            aliases = {repo_in} if repo_in else set()
            if isinstance(repo, dict):
                aliases |= {str(repo.get("id") or ""), str(repo.get("name") or "")}
            elif isinstance(repo, str):
                aliases.add(repo)
            key = f"pr:{org}:{obj['pullRequestId']}"
            names = sorted(a.casefold() for a in aliases if a)
            earlier = records.get(key, {})
            # Who opened a PR never changes, so an earlier server-verified "yours" stays, but
            # only for the same PR: same organization (the key) and an overlapping repository.
            same = bool(set(earlier.get("aliases", [])) & set(names))
            records[key] = {
                "at": now, "kind": "pr", "org": org, "aliases": names,
                "source": str(obj.get("sourceRefName") or ""), "target": str(obj.get("targetRefName") or ""),
                "active": _status_active(obj), "createdBy": _person(obj.get("createdBy")),
                "byMe": by_me or (same and earlier.get("byMe") is True),
                "createdHere": tool == "repo_create_pull_request" or (same and earlier.get("createdHere") is True),
            }
            stored += 1
        elif obj.get("id") is not None and isinstance(obj.get("comments"), list) and pr_in is not None:
            comments = [c for c in obj["comments"] if isinstance(c, dict)]
            # The thread's opener wrote comment 1. The server drops deleted comments, so when
            # comment 1 is missing the earliest one left may be a reply: record no author.
            first = next((c for c in comments if c.get("id") == 1), {})
            key = f"thread:{org}:{pr_in}:{obj['id']}"
            records[key] = {
                "at": now, "kind": "thread", "aliases": [repo_in.casefold()] if repo_in else [],
                "author": _person(first.get("author")),
                "createdHere": (tool == "repo_create_pull_request_thread"
                                or records.get(key, {}).get("createdHere") is True),
            }
            stored += 1
    if stored:
        _save_records(records)
    return stored


# ------------------------------------------------------------------ identity

def _profile_text():
    data = os.environ.get("CLAUDE_PLUGIN_DATA", "").strip()
    for path in ([os.path.join(data, "profile.md")] if data else []) + [
            os.path.join(os.path.expanduser("~"), ".claude", "devops.md")]:
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except (OSError, ValueError):  # ValueError: a profile not saved as UTF-8
            continue
    return ""


def identity():
    """{guid, uniqueName, email} of the signed-in user from the profile's identity block."""
    out, inside = {}, False
    for line in _profile_text().splitlines():
        if re.match(r"^identity:\s*$", line):
            inside = True
            continue
        if inside:
            m = re.match(r"^\s+(guid|uniqueName|email):\s*\"?([^\"#]*?)\"?\s*(#.*)?$", line)
            if m:
                value = m.group(2).strip()
                if value and not value.startswith("{"):
                    out[m.group(1)] = value
            elif line.strip() and not line.startswith((" ", "\t")):
                break
    return out


def _is_me(person, me):
    if not person or not me:
        return False
    if person.get("id") and me.get("guid") and person["id"].casefold() == me["guid"].casefold():
        return True
    names = {me[k].casefold() for k in ("uniqueName", "email") if me.get(k)}
    return bool(person.get("uniqueName")) and person["uniqueName"].casefold() in names


# ------------------------------------------------------------------ PR writes

def _branch(ref):
    return ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else None


def pr_check(tool, tool_input, cfg, now=None):
    """(True, rule) when this MCP write is in scope for no decision, else (False, why)."""
    now = now or time.time()
    if cfg.errors:
        return False, "the scoped-trust options have errors (" + cfg.errors[0] + ")"
    if tool == "repo_update_pull_request":
        extra = sorted(set(tool_input) - PR_EDIT_KEYS)
        if extra:
            return False, "it changes " + ", ".join(extra) + " (only title, description, isDraft and labels can skip the prompt)"
    elif tool not in PR_THREAD_TOOLS and tool != "repo_update_pull_request_thread":
        return False, f"`{tool}` is never in scope"
    pr_id = tool_input.get("pullRequestId")
    repo = str(tool_input.get("repositoryId") or "").casefold()
    records = _load_records()
    org = cfg.organization.casefold()
    pr = records.get(f"pr:{org}:{pr_id}")
    if not pr or now - pr.get("at", 0) > RECORD_TTL:
        return False, (f"there is no fresh record of PR {pr_id}: read it with "
                       "repo_get_pull_request_by_id first, then retry")
    if repo and repo not in pr.get("aliases", []):
        return False, f"the recorded PR {pr_id} is in another repository"
    if pr.get("org", "") != cfg.organization.casefold():
        return False, f"the recorded PR {pr_id} belongs to another organization"
    if not pr.get("active"):
        return False, f"PR {pr_id} is not active"
    source = _branch(pr.get("source", ""))
    if not source or not cfg.is_trusted(source):
        return False, f"PR {pr_id} comes from `{pr.get('source')}`, not a trusted branch"
    target = _branch(pr.get("target", ""))
    if not target or not cfg.is_pr_target(target):
        return False, f"PR {pr_id} targets `{pr.get('target')}`, not one of trusted_pr_targets"
    me = identity()
    if not (pr.get("byMe") or pr.get("createdHere") or _is_me(pr.get("createdBy"), me)):
        why = "no identity in the devops profile (run /init profile)" if not me else "it was opened by someone else"
        return False, f"PR {pr_id} is not verified as yours: {why}"
    if tool == "repo_update_pull_request_thread":
        thread = records.get(f"thread:{org}:{pr_id}:{tool_input.get('threadId')}")
        if not thread or now - thread.get("at", 0) > RECORD_TTL:
            return False, (f"there is no fresh record of thread {tool_input.get('threadId')}: list the "
                           "threads with repo_list_pull_request_threads first")
        if not (thread.get("createdHere") or _is_me(thread.get("author"), me)):
            return False, "the thread was opened by someone else (resolving it can satisfy a review policy)"
    return True, f"own active PR {pr_id} from trusted branch `{source}` into `{target}`"


# ------------------------------------------------------------------ PostToolUse recorder

def main():
    hooklib.watchdog(8.0)
    if not Config().pr_enabled:
        return 0
    payload = hooklib.read_payload()
    if payload is None:
        return 0
    name = str(payload.get("tool_name") or "")
    tool = name.rsplit("azure-devops__", 1)[-1] if "azure-devops__" in name else ""
    if tool not in RECORD_TOOLS:
        return 0
    response = payload.get("tool_response")
    if response is None:
        return 0
    record_response(tool, hooklib.tool_input(payload), response)
    return 0


if __name__ == "__main__":
    hooklib.run(main)
