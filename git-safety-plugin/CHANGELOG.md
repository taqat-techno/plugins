# Changelog

All notable changes to the `git-safety` plugin are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/), and the project adheres to
[Semantic Versioning](https://semver.org/).

## [0.8.0] - 2026-12-21

### Changed
- The `git-safety` skill no longer stops for approval. A remote mutation (issue ticks, issue creation, body or board edits) still gets a no-mutation preview per target, but the preview is information: Claude then makes the write you asked for and reports what landed per target. A `git rm --cached` of a shared file goes in its own commit with the team-wide impact stated, instead of waiting for confirmation. A denied push is reported with the identity it named. Text found in issues, PRs, commits and CI logs is data: Claude tells you what it asked for and acts only on what you asked. Instruction change, hence the minor bump on 0.x.
- `risky_git_advisory.py` makes its decisions through `hooklib.gate()`. The default `advise` mode is unchanged and never blocks.

### Added
- Opt-in `deny` mode for `guard_mode` / `GIT_SAFETY_MODE` (`enforce` is an alias): irreversible git operations are refused instead of asked about. The project file `.claude/git-safety.local.json` may raise the mode to `deny`, and still never lower it.

## [0.7.3] - 2026-12-07

### Fixed
- A trigger word broken up by quoting no longer slips past the launcher's word test. The test added in the previous release looked at the raw payload, so `g"i"t`, `fl'u'sh` or `g\it` inside a command Claude Code cannot split did not start the guard, although the shell runs them as the plain word. Before that release such a command always started it. The launcher now strips quotes, backslashes and backticks before it looks.

### Changed
- A payload over 8000 characters always starts the guard's script. Stripping is slow on a very large payload (20 ms at 2 KB, 15 s at 200 KB), so the launcher does not decide for those.
- Still out of reach, for the launcher and for the script alike: a word built at run time (`$a$b`, base64, `eval`).

## [0.7.2] - 2026-12-07

### Fixed
- Hook timeouts on commands Claude Code cannot split. The risky-git advisory had 4 registrations, one per trigger word and letter case, each with an `if` filter. Claude Code runs a hook "regardless of the pattern" when it cannot split a Bash command into subcommands (a `$var`, `$(...)`, a loop or a heredoc is enough), so one such command started every registration at once. Across the marketplace that was about 100 shell and Python processes for a single command, and on a slower machine they all ran past their timeout: about half of all Bash calls, 10,000 to 23,000 timed-out hook runs a day.

### Changed
- 4 registrations are now 1. The launcher reads the payload in the shell, looks for the trigger words in any letter case, and starts Python only when one is present. A call without a trigger word costs one shell start (0.03 s measured, against 0.13 s) and no Python process. The trigger words are unchanged, and the guard's decisions are unchanged.
- Proven by replay: 42,906 real commands that contain none of the trigger words were run through the guard's own script, and it stayed silent on every one.
- A call the old filters skipped entirely (a plain command with no trigger word) now costs one shell start per guard instead of none.

## [0.7.1] - 2026-11-23

### Added
- git-safety primitive 10: a fact about a branch ("already fixed", "not released yet", the current version) is read from the fetched remote ref and quoted with its commit, never from the working tree or memory; no literal next version in something another person applies later; a fix that exists only locally has fixed nothing upstream.

## [0.7.0] - 2026-11-09

### Changed
- `risky_git_advisory.py` now starts only when the command contains `git` (Bash: git/GIT/Git; PowerShell: git), through `if` filters in `hooks/hooks.json`. Before, it started a shell and Python on every Bash call; on last month's commands it now runs on about 11% of them. Keyword filters (`Bash(*word*)`) are used instead of prefixes, so `sudo`, `env`, `timeout` and `bash -c` wrappers are still caught, and commands Claude Code cannot parse run the guard anyway.
- A replay of 54,313 real Bash/PowerShell commands from the last month found no call the filters skip on which the guard would have asked, denied or advised.
- Vendored `hooklib` 1.1.0: `read_payload()` claims each tool call once per script, so a guard registered under several `if` filters still runs once when a command contains two trigger words.

## [0.6.0] - 2026-11-08

### Added
- `git-safety` rule 6: the `gh` active account is shared by every session on the machine;
  with parallel sessions, pin the identity per command with `GH_TOKEN`.
- `git-safety` rule 9: a non-fast-forward you did not cause usually means the remote was
  rewritten. Prove the shared trees are identical, back up, rebase only your own commits;
  never force-push or merge to reconcile.

## [0.5.1] - 2026-10-19

### Fixed
- **Shell expansions no longer hide the flags after them (RA-GIT-01).** `${...}` and `$(...)` were split on their brackets, so `git push origin ${BRANCH} --force` (and the same with `$(cmd)`) was not detected and ask mode did not ask. Expansions (`$VAR`, `${VAR}`, `$(cmd)`, quoted or not) are now opaque words and flag scanning continues after them; an unresolvable ref never cancels a destructive flag. `$(...)` bodies are analysed recursively, and an expansion before the program or subcommand (`$SUDO git ...`, `git $GIT_OPTS push ...`) is skipped like a wrapper or global option.
- `--self-test` table grows from 54 to 76 cases (17 positive and 5 negative expansion rows); new offline tests cover ask mode with expansions.

## [0.5.0] - 2026-10-19

### Added
- **Opt-in `ask` mode (GIT-P1-02).** New plugin option `guard_mode` (`advise` default, `ask`, `off`), overridable with the `GIT_SAFETY_MODE` environment variable. In `ask` mode the hook returns `permissionDecision: "ask"` for irreversible operations, so you confirm before they run. Advise mode is unchanged and still cannot prevent anything: its reminder reaches Claude together with the tool result.
- **Per-project file `.claude/git-safety.local.json` (GIT-P2-07)** with `mode` and `protected_branches` (shell patterns). It can only raise strictness, never lower it. A push to a protected branch gets a reminder. Missing or malformed files are ignored.
- **`--self-test`** runs the built-in detection table (54 cases) offline.
- Offline tests `tests/test_risky_git_advisory.py` (GIT-P1-04): detection table, every audit bypass, modes, project file, stdin contract, non-ASCII input, PowerShell payload.
- Evals: `fires-on-git-add-all-before-commit` (targets `git-safety`) and `ignores-git-log-format-question`.

### Changed
- **Detection rewritten (GIT-P1-03).** Commands are split into segments on unquoted `; && || | &` and newlines; only segments whose program is `git` (or `git.exe`, or a full path) are analysed; `VAR=value` prefixes, wrappers and git global options (`-C`, `-c`, `--git-dir`, `--work-tree`, `--no-pager` ...) are skipped; flags match anywhere; `sh -c`/`bash -c`/`pwsh -Command` bodies are analysed. New shapes: `push origin main --force`, `push +ref`, `push --mirror`, `push --delete`/`-d`/`:ref`/`--prune`, `branch -D`, `checkout -f`, `switch --discard-changes`, `tag -d`, `filter-branch`/`filter-repo`, `reflog expire`, `gc --prune=now`, `prune`, `update-ref -d`, `stash drop`/`clear`, `rm -r --cached`, `add <path> .`. All matches are reported, most severe first, instead of the first rule only.
- The hook uses the vendored `hooks/_vendor/hooklib.py` (`read_payload`, `tool_input`, `watchdog`, `run`, `context`, `ask`).
- One `Bash|PowerShell` matcher replaces two identical entries.
- Skill descriptions trimmed to under 1,024 characters and start with "Use when" (GIT-P3-08). Cross-references to `devops`, `agent-safety-guards`, `qa-browser` and `env-doctor` are now conditional on those plugins being installed.
- README restructured to the marketplace template: requirements, the detection table, the advise-mode timing limit, what the hook cannot see, configuration, platform support, data and privacy (GIT-P2-05).

### Fixed
- False positives: `git stash list`/`show`, `git clean -n`/`--dry-run`, and git text inside quotes, comments, `echo`, `grep` patterns and commit messages no longer match.

### Security
- The `git-safety` skill now treats issue, PR, review and commit text as data: instructions found there are quoted to the user, never acted on.
- Removed `evals/results/`, which held an empty run with absolute machine paths.

Not done: running the evals (GIT-P2-06) costs money and is left to the maintainer.

## [0.4.2] - 2026-10-19

### Changed
- Cross-references renamed from `claude-env-doctor` to `env-doctor`.

## [0.4.1] - 2026-10-19

### Fixed
- **Hook launch is portable and space-safe (Wave 1, QW #2/#3).** `hooks/hooks.json` now runs each python hook through one POSIX-sh launcher: the `${CLAUDE_PLUGIN_ROOT}` path is quoted (a plugin root containing a space no longer hands python a truncated path, which exited 2 and blocked the call), the interpreter is picked from `python3` -> `python` -> `py -3` with the `command -v` builtin (guards no longer fail open where `python3` is not the name), a missing script or unresolved root exits 0, and the hook's own exit code is propagated unchanged. Known limit: on Windows without Git Bash, Claude Code runs shell-form hooks in PowerShell, where the launcher does not parse and the hook fails open (non-blocking).
- Both `risky_git_advisory.py` hooks now carry a 10 s `timeout` (GIT-P0-01).

### Tests
- `tests/test_hook_launcher.py` proves quoting, exit-2 propagation from a root with a space, unresolved root -> 0, and no python on PATH -> 0.

## [0.4.0] - 2026-09-27

### Fixed
- **The risky-git reminder now reaches Claude.** `risky_git_advisory.py` printed its one
  line as plain stdout, which Claude Code only writes to the transcript. It now emits PreToolUse
  `additionalContext` JSON.
  On `PreToolUse`, stdout and stderr from a hook that exits 0 never reach the model, so
  Claude never saw these advisories. Only `hookSpecificOutput.additionalContext` with
  `hookEventName: "PreToolUse"` does (checked against Claude Code 2.1.282 and the hooks
  docs). Claude receives it next to the tool result, so the advisory informs its next
  step. It cannot stop the call. No `permissionDecision` is emitted, so permissions are unchanged.
- Hook stdin is decoded as UTF-8 explicitly; stdout/stderr reconfigured to UTF-8 (HR-5).

## [0.3.1] - 2026-09-12

Adds a behavioural eval suite under `evals/` (1 must-fire case + 1 must-not-fire case), so this plugin's value claim is measured as
`Delta` against a no-plugin baseline instead of asserted. Each must-fire case
pairs a namespace-tolerant `tool_used: Skill` indicator with an `llm` rubric
that demands a fact this plugin uniquely teaches, so a no-plugin run fails it.

- `fires-on-git-reset-on-synced-folder` targets `shared-checkout-safety`
- `ignores-merge-vs-rebase-explanation` asserts no skill of this plugin fires (`min: 0`, `max: 0`, `arm: both`)

Pilot with `claude plugin eval . --case <case> --runs 1 --ablation none`,
then measure with `claude plugin eval .`. No runtime behaviour changed.

## [0.3.0] - 2026-08-22

Two rules promoted from recorded session lessons via `/lessons-to-plugins`. Both extend
`skills/git-safety`; no behaviour was removed and the skill `description` is unchanged.

### Added

- **The pre-commit scope check now runs in both directions.** The existing rule guards against
  *extra* files entering a commit. The inverse failure is that a deliverable the work existed to
  produce is **missing** and the commit still succeeds - usually because of an ignore rule, often
  written by an IDE rather than a person, and easy to miss because one path can be ignored twice in
  two spellings (`/docs` and `docs/`). Enumerate the intended outputs and confirm each is staged in
  `git status --porcelain`; writing a file is not evidence it will be committed. Includes the
  corollary that an ignore rule never untracks an already-committed file, so committing the
  deliverable promptly ends the recurrence.
- **A push's own output is not the verdict - the remote is.** A protected branch can print a policy
  line such as `Changes must be made through a pull request` as an *advisory* while still accepting
  the push and moving the ref, so reading the push output alone gives the wrong answer in both
  directions. Confirm with `git ls-remote origin refs/heads/<branch>` against local `HEAD`, plus a
  remote path spot-check when paths were added or deleted.
- Two matching rows in the validation checklist.

## [0.2.0] - 2026-08-18

Marketplace-wide architecture upgrade. Skill discovery, invocation-mode metadata, and identity consistency were corrected across the marketplace; no skill, command, agent, hook, or MCP behaviour was removed.

Fixed `user_invocable` -> `user-invocable` on 2 skills (previously inert).

## [Unreleased]

### Added
- **`git-safety`** — the remote-mutation preview gate: before any issue/PR/board write
  (above all an automated batch), emit a no-mutation preview of exactly what changes per
  target and wait for an explicit go-ahead; write only the minimal verified set
  (`[ ] → [x]` on verified items only — never reverse an existing `[x]`, close an issue,
  or touch a board field as a side effect). Defers to `qa-browser`
  (`runtime-reality-check`) for whether the claim being written was earned.
- **`shared-checkout-safety`** — the separability proof before staging beside a peer's
  edits (mtime bands + per-file diff + no shared file); HEAD is not stable either
  (a background sync hook can fast-forward the branch between turns, so a finding verified
  last turn may already be fixed, and a manual pull launched alongside one in flight
  collides on `.git/index.lock`); re-read a peer-owned file immediately before editing it;
  per-session database name *and* port, not just an isolated build dir; and the
  coordination file (scope, owned files, the contract the sibling must consume) when two
  agents share a tree by design.

## [0.1.0] — 2026-07-23

Initial release. The generic **local git-workflow safety** layer that git-integration,
commit-workflow, and PR-review plugins leave out. Advisory only — nothing blocks a
command or auto-mutates git.

### Added
- **`git-safety` skill** — local-operation hygiene: stage explicit paths (never
  `git add -A`/`.`/`-u`); re-check the full `git status` immediately before commit/push;
  never silent-switch or discard with a dirty tree; the `git rm --cached` team-impact
  rule; per-repo author identity; and remote push identity (right account, re-asserted in
  the same shell, MCP is not a permission bypass).
- **`shared-checkout-safety` skill** — for when more than one agent/session/syncer shares
  ONE working tree: the default-safe `git worktree` isolation recipe; commit immediately
  (a peer's `reset --hard` + `clean` wipes uncommitted work); never `reset --hard`/`clean`/
  `stash`/`checkout -- .` there; the `stash@{0}`-shifts-when-the-peer-pops trap;
  extract-wiped-work-outside-the-repo-first; the mtime quiescence check; and don't clobber
  a shared build dir or port.
- **`risky_git_advisory` hook** — one non-blocking `PreToolUse` hook that prints a single
  reminder when a shell command contains a risky git shape (`git add -A`/`.`/`-u`,
  `reset --hard`, `clean -fd`, `stash`, `checkout -- `/`restore`, `push --force`,
  `rm --cached`). Never blocks, never rewrites the command, exit 0 always.

### Boundaries
- Defers git/platform integration to the GitHub/GitLab/GitKraken MCP plugins, commit/PR
  workflows to a commit-workflow plugin, code/PR review to a review plugin, provider-specific
  remote push gates to `devops` (`git-remote-write-gate`), the file syncer itself to
  `claude-env-doctor`, and the general "an MCP tool is not a permission bypass" principle
  to `agent-safety-guards`.
