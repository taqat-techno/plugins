---
name: init
description: Use when the user asks to set up the worktree plugin - install its worktree status line, set worktree defaults (baseRef, symlinkDirectories), add a prefer-worktrees instruction to CLAUDE.md, set up Plan-Driven Lane Execution in a repository - or to undo that setup. One-time, user-level; --remove undoes it.
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-install-statusline.sh"*), Bash(bash ${CLAUDE_PLUGIN_ROOT}/scripts/wt-install-statusline.sh *)
---

# Set up the worktree plugin

Everything here is **user-level and optional**. The plugin's commands work
without any of it; this only adds the always-visible status line and the
defaults. Make the changes the user asked for (the flags set the scope), show
each one as a diff as you make it, and report what was written where. Write
nothing beyond what was asked.

Flags: `--statusline` only the status line · `--project` also write the
project-level files · `--remove` undo everything.

## 1. Detect

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-install-statusline.sh" detect
```

Report `PLATFORM`, `GIT_BASH`, and `FLAVOUR`. On Windows, `FLAVOUR=bash` means
Git Bash was found and will be used — that is the fast path (~80ms per render
versus ~600ms for PowerShell).

## 2. Install the status line

A plugin **cannot** ship a `statusLine`: a plugin's own `settings.json`
supports only the `agent` and `subagentStatusLine` keys. So the script is
copied to a stable path in the user's home and referenced from their settings.
The copy is deliberate — the plugin itself lives in a *versioned* cache
directory, and pointing settings there would break on every plugin update.

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-install-statusline.sh" install
```

Read the `COMMAND=` line from the output — that is the exact value to use.

Then edit `~/.claude/settings.json` yourself with Read and Edit so the user
sees the diff:

- If the file does not exist, create it with just this key.
- Back the file up first: copy to `settings.json.bak-worktree-plugin`.
- If a `statusLine` already exists, it is replaced (there is one slot). Report
  the old value and the backup path, so the user can put it back.

```json
{
  "statusLine": {
    "type": "command",
    "command": "<the COMMAND= value, verbatim>",
    "padding": 1
  }
}
```

On Windows the path must use forward slashes. The installer already emits it
that way — do not "fix" it to backslashes. Claude Code runs status-line
commands through Git Bash, which consumes unquoted backslashes and the command
then fails with no visible error.

Mention the optional environment overrides once: `WT_GLYPH_TREE`,
`WT_GLYPH_MAIN`, `WT_SEP`, and `WT_SHOW_DIRTY=1` for a dirty-file count
(off by default because it costs a `git status` on every render).

## 3. Worktree defaults (offer, do not assume)

In the same `~/.claude/settings.json`:

```json
{
  "worktree": {
    "baseRef": "fresh"
  }
}
```

- `baseRef`: `"fresh"` (default) branches new worktrees from
  `origin/<default-branch>`; `"head"` branches from the current local HEAD,
  carrying unpushed work. It cannot be set to a branch name.
- `symlinkDirectories`: e.g. `["node_modules", ".venv"]` — avoids re-installing
  dependencies per worktree. Worth offering on large JS/Python repos.
- `sparsePaths`: only for large monorepos.

Only write keys the user picked; leave the rest absent. Which keys suit a repo
is the user's preference: describe them and ask when they have not said.

## 4. Prefer worktrees globally (optional)

`EnterWorktree` is documented to act on instructions in CLAUDE.md, so this
needs no hook and no setting. If the user wants worktrees preferred for
parallel work, append to `~/.claude/CLAUDE.md`:

```markdown
## Parallel development

When starting work that is independent of what I am currently doing, create an
isolated worktree for it rather than editing the main checkout. Use
/worktree:new. Continuing existing work in the current checkout is fine.
```

Show it as a diff. Skip this by default — without it the plugin stays
"available but only when asked", which is the right setting for most people.

## 5. Project-level files (only with `--project`)

With `--project`, write these in the current repository (the `.gitignore`
entry always; `.worktreeinclude` when the user named files to copy):

- **`.gitignore`** — add `.claude/worktrees/`. Without it every worktree's
  files appear as untracked in the main checkout. Recommend this one.
- **`.worktreeinclude`** — `.gitignore` syntax; lists gitignored files to copy
  into each new worktree, typically `.env`. **Say plainly that this copies
  secrets into every worktree**, and check `.gitignore`
  covers the worktrees directory first.

## 5b. Plan-Driven Lane Execution (offer only if asked, or with `--pdle`)

**Skip this by default.** PDLE is for running several Claude sessions as one
orchestrated team; a single-session user should never be offered it. Create the
items below when the user asked for PDLE (or passed `--pdle`).

**a. The lane directory** — only with `--project`:

```
.claude/lanes/          lane records (the only state this plugin persists)
.claude/lanes/briefs/   generated lane briefs
.claude/lanes/reports/  append-only worker reports
```

Add `.claude/lanes/` to `.gitignore` **only if** the user wants lane state kept
out of the repository. Committing it is a legitimate choice — it makes
orchestration state reviewable and survives a fresh clone. If the user has not
said which they want, ask: both are valid and only they know.

**b. The role notice hook.** Say plainly what it does and what it costs:

> Adds a `SessionStart` hook that prints a short notice when a session starts in
> a repository that has `.claude/lanes/` — telling that session PDLE is running
> here, which lane its directory is, and how to register. Without it, every new
> worker has to be told its role by hand.
>
> It requires `python` on PATH. It exits 0 unconditionally, writes no files, and
> no-ops instantly when `.claude/lanes/` is absent. `--remove` takes it out.

**The plugin ships no `hooks.json`, deliberately.** A plugin's `hooks.json` is
registered for everyone who installs the plugin, which would break the promise
that installing it cannot interfere with a session. So this hook is installed
into *user settings*, only on request, exactly like the status line:

1. Copy `${CLAUDE_PLUGIN_ROOT}/hooks/pdle_session_start.py` to
   `~/.claude/worktree-plugin/pdle_session_start.py` — a stable path, so plugin
   updates do not break it, and `${CLAUDE_PLUGIN_ROOT}` does not expand in user
   settings anyway.
2. Add to `~/.claude/settings.json`, shown as a diff:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python",
            "args": ["<home>/.claude/worktree-plugin/pdle_session_start.py"],
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

Use a forward-slash absolute path. Merge into any existing `SessionStart` array
rather than replacing it.

**c. The CLAUDE.md stanza.** `EnterWorktree` is documented to act on CLAUDE.md
instructions, so this is what makes a session reach for a worktree on its own:

```markdown
## Parallel execution

This project can run Plan-Driven Lane Execution: one main agent session
orchestrating several worker sessions, each in its own git worktree lane.
Use /worktree:lead to orchestrate, /worktree:join to register as a worker,
/worktree:board for status. Workers never commit; the main agent integrates.
```

## 6. Verify

Ask the user to confirm the status line appears. It updates on the next event;
if nothing shows, check that the workspace is trusted — Claude Code skips
status-line execution in an untrusted directory — and that
`disableAllHooks` is not set, which disables the status line too.

## `--remove`

1. `bash "${CLAUDE_PLUGIN_ROOT}/scripts/wt-install-statusline.sh" remove`
2. Delete the `statusLine` key from `~/.claude/settings.json` (diff first).
3. Remove the PDLE `SessionStart` hook entry if it was installed (diff first).
4. The `worktree` settings and the CLAUDE.md stanza: remove them when the user
   asked to undo everything; otherwise leave them and say they remain.
5. `--remove` does not delete `.claude/lanes/`: those are lane records for real
   work. Say where they are; delete them only when the user asks for that.

Removing the plugin leaves no other trace: worktrees are plain git objects and
keep working through `--worktree`, `EnterWorktree`, and `git worktree`.
