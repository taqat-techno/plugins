# Remote git writes (identity check + act, then report)

A provider-neutral contract for every **remote** git write. It does not own commit message
style, PR templates, or review ergonomics — the official code-review, commit-commands, and
github/GitLab/Azure plugins own those. This rule covers what to check and what to report
when work leaves the machine.

## Scope

Any operation that mutates a remote: `push`, force-push, branch/tag delete on remote,
opening or updating a pull/merge request, merging, and tagging or publishing a release. It
is provider-neutral and covers GitHub, GitLab, Azure Repos, and any other remote-backed
host. Domain skills reference this file rather than re-implementing the checks.

Local-only actions — staging, local commits, local branch creation, diffing, status — are
out of scope.

## Step 1: act on the user's request, then report

When the user asked for the remote write, make it. Ask only when the request is genuinely
ambiguous (which remote, which branch, which repository). After the write, report what left
the machine:

- the target remote and ref (which remote, which branch/tag);
- the commit message(s) pushed;
- the changed-file list (paths only — never file contents that may carry secrets);
- the action verb: push vs. open-PR vs. merge vs. release, and the PR/release link.

Name an effect that reaches other people in the report: a force push rewrites history
others may have pulled; a push to a protected or shared branch (`main`, `dev`, `release/*`)
can start pipelines and reach reviewers; deleting a remote branch removes it for everyone.
For an Azure DevOps remote the plugin's hook adds the same risk note to the push
(`${CLAUDE_PLUGIN_ROOT}/rules/write-gate.md`, "CLI and push writes").

## Step 2: identity-correctness

Before a remote write, check that the active CLI identity is the one that should write to
the target repository. This is disambiguation, not a permission step.

1. **Detect the target owner** from the remote URL (the org/user/namespace segment of the
   configured remote).
2. **Detect the active identity** from the provider CLI's current auth/account state.
3. **Compare.** If owner and active identity are consistent, make the write.
4. **On mismatch without a mapping: report it and ask which identity to use.** State the
   detected target owner and the active identity. Do **not** switch identities on a guess.

### When switching is allowed

Switching is permitted **only** when the project has explicitly configured an
`owner -> identity` mapping (for example in a project rule or settings file the user
maintains). When such a mapping exists and it resolves the detected owner unambiguously:

- switch to the mapped identity,
- perform the remote write,
- then **switch back to the default identity** afterward, leaving the environment as it was
  found.

Never guess an identity, never invent a mapping, and never persist a credential change the
user did not ask for.

### Adapter inputs (provider-neutral)

The check consumes abstract values, not provider-specific commands, so it works across
hosts:

- `target_owner` — owner/org/namespace parsed from the remote URL.
- `active_identity` — the currently authenticated account reported by the host CLI.
- `owner_identity_map` — optional, project-configured `{owner: identity}` mapping; absent by
  default.
- `default_identity` — the identity to restore to after a mapped switch.

Example (illustrative — not required):

```
remote URL        -> owner segment            -> target_owner = "<owner-a>"
host CLI auth     -> active account           -> active_identity = "<identity-1>"
project mapping   -> { "<owner-a>": "<identity-2>" }   # only if user configured it
=> mismatch + mapping present => switch to <identity-2>, write, restore <identity-1>
=> mismatch + no mapping      => REPORT "<owner-a> vs <identity-1>" and ask which to use
```

The bracketed placeholders above are stand-ins. Plugin behavior must never depend on any
literal owner, identity, repo, or org name.

## Checklist

- [ ] **Scope check** — the action is a remote write (this rule applies).
- [ ] **Owner detected** — parsed `target_owner` from the remote URL.
- [ ] **Identity detected** — read `active_identity` from the host CLI.
- [ ] **Match or resolve** — identities consistent, or mismatch handled (switch only with an
      explicit `owner_identity_map`, otherwise report and ask which identity).
- [ ] **No secrets emitted** — never printed tokens, credentials, env values, or file
      contents.
- [ ] **Restore** — if an identity was switched via mapping, restored `default_identity`
      after the write.
- [ ] **Report** — target, ref, commits, changed paths, action, link, effects on others.

## When a remote write is denied

A permission denial from the host ends the operation; it does not start a search for
another route. The host evaluates the same server-side ACL no matter which client asked, so
a provider API/MCP write tool (create-branch, open-PR, wiki-write) and the equivalent
`git push` resolve to the **same** permission for the **same** identity and come back with
the **same** refusal. Retrying through the other transport is wasted effort.

- **Local work is not affected.** Creating the branch, committing, diffing — every
  permission-independent step still succeeds; only the remote half is refused. Finish all
  of it, then report the remote step as one clean, named blocker rather than failing the
  whole task.
- **Name the exact surface and permission.** State which repository/wiki/board and which
  permission the identity lacks, so whoever grants it can act in a single pass.
- **Grants are per-surface.** Hosts grant code, wiki, and work-item write independently to
  the same identity, so one refusal does not prove that identity is read-only across the
  whole project. Once the user says a permission was granted, **re-try that specific
  write**; it may now succeed while a different surface stays blocked.

The identity switch does not apply here: a mapping resolves an *account* mismatch, not an
ACL that denies the account you are already correctly using. Never invent an alternate
identity to get past a denial, and never assume a host's account-switch convention
transfers to a different host family.

## Non-goals

- This rule does not format commit messages, build PR/MR descriptions, or run reviews —
  defer to the owning command/skill/plugin for those.
- This rule does not authenticate, store, or rotate credentials — it only reads the host
  CLI's reported state and, when explicitly mapped, asks the host CLI to switch and restore.
- This rule never prints secrets, tokens, or environment values under any circumstance.
