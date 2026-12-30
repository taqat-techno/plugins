---
name: clean
description: Use when the user wants finished git worktrees removed - cleaning up old worktrees, clearing merged or abandoned workspaces, freeing disk taken by worktrees, or clearing stale worktree metadata. Previews every worktree with a verdict, removes what the user asked for, and covers the worktrees Claude Code's own sweep never touches.
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-inventory.sh"*), Bash(bash ${CLAUDE_PLUGIN_ROOT}/scripts/wt-inventory.sh *), Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-lanes.sh"*), Bash(bash ${CLAUDE_PLUGIN_ROOT}/scripts/wt-lanes.sh *)
---

# Clean up worktrees

Retire worktrees that are finished with. The preview is computed first so the
report can say what was removed and what was kept, and why.

`$0` may name a single worktree. Flags: `--prune` also clears stale git
metadata.

## Always preview first

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-inventory.sh"
```

Do **not** pass `--no-sessions` here: knowing which worktrees have Claude
sessions attached is a safety input, not an optimisation.

Group by `verdict` and print, with the `reason` for every entry:

| Verdict | Heading | Default action |
|---|---|---|
| `safe` | SAFE (clean, merged) | removed |
| `review` | REVIEW (unmerged commits, or external path) | removed when the user named it or asked for all; otherwise listed |
| `unsafe` | KEPT (work would be lost) | kept unless the user names it and asks for its changes to be discarded |
| `current` | KEPT (this session is inside it) | retire with `ExitWorktree` (below) |
| `stale` | STALE METADATA | `git worktree prune` with `--prune` or when asked |
| `skip` | — | omit from the report |

Removing a `review` worktree keeps its branch and commits; only the working
directory goes. An external path may be something another tool depends on:
say so in the report.

## Lanes are never cleaned on tree state alone

If `.claude/lanes/` exists, run the lane board too:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-lanes.sh"
```

A worktree that is a **lane** gets an extra verdict which overrides `safe` and
`review`:

| Verdict | Condition | Action |
|---|---|---|
| `lane-active` | the lane has an `owner`, or its state is not `merged` | kept; removed only when the user names the lane and says its worker is done with it |

A lane can look perfectly clean and still be live — freshly provisioned, or
acked and not yet begun. Removing it would delete a staffed workspace and strand
its worker. Only a lane whose work has actually landed (`state: merged`) is a
candidate, and even then it follows the normal `safe`/`review` rules.

**Never `git worktree prune` when the board reports
`worktree-registered-twice`.** That flag means one directory is registered under
two path spellings — one from WSL, one from Git Bash — and each shell reports the
other's as prunable. A prune from the wrong shell deregisters the pair, including
any staged work. Say this out loud rather than silently skipping the prune.

Then state the two limits plainly, every time:

- Session detection covers what `claude agents --json` reports. If
  `sessionsAvailable` is `false`, say attachment could not be checked at all.
- `/worktree:clean` covers the worktrees Claude Code's own retention sweep
  never removes — those made by `--worktree`, by `EnterWorktree`, and by any
  `claude -p` run.

## Remove, then report

Print the preview, then remove the targets the user asked for (with no
argument: every `safe` worktree). For each target in turn:

1. **Release the lock.** `lockKind: plugin` or `claude-stale` →
   `git worktree unlock "<path>"`. A `claude-live` lock belongs to a running
   Claude Code session: removing that worktree deletes the directory another
   session is working in, so skip it and name the session in the report. A
   `foreign` lock was set by the user or another tool: skip it and say who
   appears to hold it. When the user asks for a specific locked worktree to be
   unlocked and removed anyway, unlock it and remove it.
2. **Remove:** `git worktree remove "<path>"`
3. If git refuses because of untracked or modified files, report the file list
   git printed. Those changes are lost by `--force`; pass `--force` when the
   user asked for this worktree's changes to be discarded. Never pass `-f -f`;
   to remove a locked worktree, unlock it first (step 1). When the user wants
   the changes kept as a patch instead, include untracked files (`git add -N .`
   before `git diff --binary HEAD`), apply the patch to a clean copy of its base
   commit and compare it with the worktree before removing: a patch of tracked
   files alone looks complete and lacks every new file.
4. Delete the branch when the user asked for it: `git branch -d "<branch>"`.
   `-d` keeps git's merged check; use `-D` only when the user asked for an
   unmerged branch to be deleted, and say which commits it held.

Never remove the worktree this session is inside with `git worktree remove`.
To retire the current one, call `ExitWorktree({ action: "remove" })` instead,
which restores the original directory first; it refuses when there are
uncommitted or unmerged changes unless `discard_changes: true`. Pass that when
the user asked for those changes to be discarded, and list what was discarded.

## Pruning stale metadata

Only with `--prune` or when the user asks. Preview first:

```bash
git worktree prune --dry-run --verbose
```

Show the output, then run `git worktree prune`. Pruning only
clears administrative entries for worktrees whose directories are already
gone; it never deletes a live directory. Never chain it onto a removal.

## Report

List what was removed (and any changes or branches discarded with it), and what
was kept with the reason for each and what would remove it. If nothing
qualified, say so in one line.

Full classification table:
`${CLAUDE_PLUGIN_ROOT}/references/cleanup-policy.md`.
