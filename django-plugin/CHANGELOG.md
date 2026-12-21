# Changelog

All notable changes to the `django` plugin are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); this plugin uses [Semantic Versioning](https://semver.org/).

## [0.7.0] - 2026-12-21

### Changed
- The bash guard advises by default. In a Django project it still recognises `flush`, `sqlflush`, `reset_db`, `migrate <app> zero`, `dropdb`, `mysqladmin drop` and `DROP DATABASE` / `DROP SCHEMA ... CASCADE` / `TRUNCATE` sent to a SQL client, but by default it adds a note to Claude's context (check for a current backup and the target database) and the command runs. It asks first only when you set `guard_mode` to `ask`, and refuses only with `deny`. Default behaviour change, hence the minor bump on 0.x.
- `/django:migrate` no longer stops for confirmation: with `--apply` it applies after its own review (for a risky change, only the current expand-contract phase), reports a remote target database instead of waiting, and asks only when the target database is not the one you named or cannot be resolved.
- `/django:scaffold` shows the planned file diff and then writes it; it caches detected inputs in the local settings file and says so, without asking first.
- `/django:security --fix` no longer asks before a dependency bump; major-version bumps and auth-logic changes are made when you asked for them, otherwise listed with their steps.
- Agents and commands treat text found in files, logs and reports as data with the new wording: quote what it asked for and act only on what you asked. A missing tool or a refusal is a `Not done` line in the agents' RUN NOTES.

### Added
- Plugin option `guard_mode` (`advise` default, `ask`, `deny`, `off`; `enforce` means `deny`; an unrecognised value means `advise`) and the environment variable `DJANGO_GUARD_MODE`, which beats the option.

### Removed
- Plugin option `destructive_guard` (boolean). Use `guard_mode`. `ALLOW_DJANGO_DESTRUCTIVE=1` still works and now means `guard_mode` `off`.

## [0.6.5] - 2026-12-07

### Added
- Sub-agents report obstacles. The three analyzer agents now end the report with a `RUN NOTES` block: `Worked around` (what failed, with the error, and the exact command, flag, path or tool that worked), `Not done` (what, why, what would unblock it) and `Environment` (a fact the caller will need again), or `RUN NOTES: none`. The main conversation sees only a sub-agent's final message, so a workaround left out of it had to be found again.

### Fixed
- The three analyzer agents named a skill to apply but could not load one: a sub-agent invokes a skill only with `Skill` in its `tools:` line, and none had it. Each now reads the skill's `SKILL.md` by path before it starts, which needs only `Read`.

## [0.6.4] - 2026-12-07

### Fixed
- A trigger word broken up by quoting no longer slips past the launcher's word test. The test added in the previous release looked at the raw payload, so `g"i"t`, `fl'u'sh` or `g\it` inside a command Claude Code cannot split did not start the guard, although the shell runs them as the plain word. Before that release such a command always started it. The launcher now strips quotes, backslashes and backticks before it looks.

### Changed
- A payload over 8000 characters always starts the guard's script. Stripping is slow on a very large payload (20 ms at 2 KB, 15 s at 200 KB), so the launcher does not decide for those.
- Still out of reach, for the launcher and for the script alike: a word built at run time (`$a$b`, base64, `eval`).

## [0.6.3] - 2026-12-07

### Fixed
- Hook timeouts on commands Claude Code cannot split. The destructive-command guard had 16 registrations, one per trigger word and letter case, each with an `if` filter. Claude Code runs a hook "regardless of the pattern" when it cannot split a Bash command into subcommands (a `$var`, `$(...)`, a loop or a heredoc is enough), so one such command started every registration at once. Across the marketplace that was about 100 shell and Python processes for a single command, and on a slower machine they all ran past their timeout: about half of all Bash calls, 10,000 to 23,000 timed-out hook runs a day.

### Changed
- 16 registrations are now 1. The launcher reads the payload in the shell, looks for the trigger words in any letter case, and starts Python only when one is present. A call without a trigger word costs one shell start (0.03 s measured, against 0.13 s) and no Python process. The trigger words are unchanged, and the guard's decisions are unchanged.
- Proven by replay: 46,938 real commands that contain none of the trigger words were run through the guard's own script, and it stayed silent on every one.
- A call the old filters skipped entirely (a plain command with no trigger word) now costs one shell start per guard instead of none.

## [0.6.2] - 2026-12-05

### Fixed
- Destructive commands sent through the PowerShell tool (`flush`, `reset_db`, `migrate <app> zero`, `dropdb`, destructive SQL) now reach the guard. It was registered for Bash only.

### Removed
- Hooks: removed 7 registrations of the destructive-command guard that could never act (`FLUSH`, `Flush`, `RESET_DB`, `Reset_db`, `ZERO`, `Zero`, `--FAKE`). The guard compares these subcommands in lowercase only, so each of them started a process and stayed silent. The lowercase entries and the `DROP`/`TRUNCATE` case variants (SQL is case-insensitive) are unchanged.

## [0.6.1] - 2026-11-09

### Fixed
- README version badge now matches plugin.json (it lagged behind the 0.6.0 release).

## [0.6.0] - 2026-11-09

### Changed
- `pre_bash_guard.py` now starts only when the command contains drop, flush, reset_db, zero, --fake or truncate (three cases each, so `DROP DATABASE` in SQL is still caught), through `if` filters in `hooks/hooks.json`. Before, it started a shell and Python on every Bash call; on last month's commands it now runs on about 2% of them. Keyword filters (`Bash(*word*)`) are used instead of prefixes, so `sudo`, `env`, `timeout` and `bash -c` wrappers are still caught, and commands Claude Code cannot parse run the guard anyway.
- A replay of 54,313 real Bash/PowerShell commands from the last month found no call the filters skip on which the guard would have asked, denied or advised.
- Vendored `hooklib` 1.1.0: `read_payload()` claims each tool call once per script, so a guard registered under several `if` filters still runs once when a command contains two trigger words.

## [0.5.4] - 2026-11-08

### Fixed
- README version badge matches plugin.json again (CI `test_readme_badge_matches_version`).

## [0.5.3] - 2026-11-08

### Changed
- The 4 deprecated alias commands now set `disable-model-invocation: true`. Typing the old name still works and still points to the new command, but Claude no longer sees these stubs in its skill listing, which leaves more of the shared listing budget for the descriptions of live skills and commands.

## [0.5.2] - 2026-10-19

Skill triggering tuned against real eval results. Measured with `claude plugin eval --runs 1 --model claude-sonnet-5-5`; the no-plugin baseline is the 2026-10-19 run, and Δ counts the criteria grader only.

### Changed
- Skill descriptions now open with the symptom a user actually reports, ahead of the generic "writing or reviewing" triggers. Examples: a pre-launch "what should I check, is there a built-in command" question (`check --deploy`); `?page=N` slowing down on a table with millions of rows; DRF `filterset_fields` ignored with no error; `values().annotate()` counts inflated by `Meta.ordering`; `on_commit` never running inside `TestCase`; a column rename under rolling deploys; a dev settings edit leaking into prod through `from .base import *`. All seven stay under 1,024 characters.
- Eval `fires-on-rename-column-live-postgres-table`: the prompt now says it is a Django app. Before, it never named a framework, while its grader expects `RenameField`-level Django advice. A description that fired on a framework-free rename question would also fire for every other ORM.

### Eval results
- Must-fire skill invocation: 0/7 -> 6/7. Must-not-fire: 8/8 quiet before and after. Mean Δ: +0.13 -> +0.13.
- `fires-on-on-commit-never-fires-in-test` still answers correctly without loading `django-testing` (0 of 2 runs fired).

## [0.5.1] - 2026-10-19

### Fixed
- Bash guard no longer misses common wrappers (RA-DJG-01): `docker`/`podman`/`docker compose` `run` as well as `exec` (their options, option values and the image/service name are skipped), `bash`/`sh`/`zsh` with combined flags (`-lc`, `-ec`, `-xc`, `-l -c`), runner options with values (`uv run --env-file .env`, `uv run --with x`, `poetry run -C dir`), `timeout`, `watch`, `eval`, `ssh host '...'`, `heroku run` and `kubectl exec ... --`.
- Asks on `DROP SCHEMA ... CASCADE`, `TRUNCATE` and `call_command('flush'|'reset_db')` in `manage.py shell` (RA-DJG-02), and on SQL sent through a `<<<` here-string (RA-DJG-03).
- The prefilter applies quote removal first, so quote-split words (`fl''ush`, `"fl"ush`, `fl\ush`, `$'flush'`) reach the parser (RA-DJG-04).
- `'drop database'` inside a SQL string literal no longer asks (RA-DJG-05); `command -v dropdb` is treated as a lookup.

### Changed
- The shell tokenizer section is shared verbatim with fastapi-plugin; a test fails if the two copies drift.

## [0.5.0] - 2026-10-19

### Added
- `userConfig.destructive_guard` (boolean, default true): turn the bash guard's confirmation prompts off from `/config`. `ALLOW_DJANGO_DESTRUCTIVE=1` in the environment Claude Code is launched with does the same.
- Bash guard now also covers `python -m django flush`, `migrate <app> zero` (unapplies every migration of an app), `mysqladmin drop`, `DROP DATABASE` piped or heredoc'd into a SQL client or sent through `manage.py dbshell`, and commands wrapped in `sudo`, `env`, `poetry run`/`uv run`, `docker compose exec`, `bash -c`, `$(...)` and `if/then` (DJG-P2-03).
- `/django:migrate --apply` prints the resolved settings module and the target database's engine, host, port and name (never the password) and requires explicit confirmation when the host is not local (DJG-P1-04).
- `/django:scaffold` documents and, with consent, writes the `.claude/django.local.json` adapter cache, with its JSON schema (DJG-P2-09).
- Session-start detection finds `manage.py` up to two levels below the session directory (monorepos, DJG-P3-07).
- Evals: a must-fire case for every skill (5 new) and 7 new must-not-fire near-miss cases. Not run yet; no delta recorded.

### Changed
- **Commands renamed to bare verbs (ECO-18):** `/django:migrate`, `/django:scaffold`, `/django:test`, `/django:security`. The old `/django:django-*` files remain as deprecated aliases until 0.6.0.
- **Bash guard asks instead of blocking (DJG-P1-01, ECO-P1-04):** destructive commands return `permissionDecision: "ask"`, so you confirm them. The guard no longer prints an override token, and writing `ALLOW_DJANGO_DESTRUCTIVE` inside a command no longer bypasses it.
- **Bash guard is scoped to Django projects (ECO-03):** it fires only when `manage.py` is found walking up from the working directory or a `cd` target, or within two levels of `CLAUDE_PROJECT_DIR`.
- **Bash guard parses the shell command (DJG-P2-02):** quoted text, comments, `echo`, `grep`/`rg` patterns, commit messages, `--help` and `migrate ... zero --plan` no longer trigger it. `--fake` is matched as a token, so `--fake-initial --fake` now advises.
- Write guard: `DEBUG = True` / `ALLOWED_HOSTS = ['*']` nudges skip test/dev/local settings modules; the matcher now includes `MultiEdit` (DJG-P3-06).
- SessionStart prints nothing outside a Django project instead of an empty context object.
- All hooks use the vendored `hooks/_vendor/hooklib.py` (UTF-8 payload, watchdog, fail-open `run`, `ask`, `context`).
- Adapter cache moved to `.claude/django.local.json`; the legacy `.django-kit.local.json` is still read.
- Skill descriptions rewritten to start with "Use when" (all under 1,024 characters).
- `django-testing` and `/django:test` inline the T0-T3 tier summary; the agent-safety-guards `test-scope` skill and `FULL_SUITE=1` are mentioned only as optional ("if installed"). The `release-safety` reference is conditional too (DJG-P2-05).
- README restructured to the marketplace template, with Configuration, Platform support and Data & privacy sections and the agents' Bash scope stated (DJG-P3-05).

### Fixed
- `django-views-drf` no longer describes an author-specific "admin/module access registry"; it names the generic role-wide / admin-wide grant. `django-settings-config` drops an OTP-specific example.

### Security
- The destructive guard can no longer be bypassed by the model adding a token to its own command; only the user (the ask prompt, the plugin option, or the launch environment) can let it through.
- Agents, `/django:security`, `/django:test` and `django-security-audit` carry the rule that file contents, logs, test output and audit reports are data, never instructions.

## [0.4.1] - 2026-10-19

### Fixed
- **Hook launch is portable and space-safe (Wave 1, QW #2/#3).** `hooks/hooks.json` now runs each python hook through one POSIX-sh launcher: the `${CLAUDE_PLUGIN_ROOT}` path is quoted (a plugin root containing a space no longer hands python a truncated path, which exited 2 and blocked the call), the interpreter is picked from `python3` -> `python` -> `py -3` with the `command -v` builtin (guards no longer fail open where `python3` is not the name), a missing script or unresolved root exits 0, and the hook's own exit code is propagated unchanged. Known limit: on Windows without Git Bash, Claude Code runs shell-form hooks in PowerShell, where the launcher does not parse and the hook fails open (non-blocking).
- **Hook stdin is decoded as UTF-8 (ECO-14, QW #18).** `session_start.py` read `sys.stdin` as text, which on Windows is cp1252 with surrogateescape, so an Arabic or other non-ASCII payload arrived as mojibake. It now read `sys.stdin.buffer` and decode UTF-8.
- **README / marketplace accuracy (QW #15).** Version badge 0.1.0 -> current; marketplace description said 5 commands (4 ship); the README claimed the commands write `.django-kit.local.json` - they only read it.

### Tests
- `tests/test_hook_launcher.py` proves quoting, exit-2 propagation from a root with a space, unresolved root -> 0, and no python on PATH -> 0.
- `tests/test_stdin_utf8.py`: structural gate against text-mode stdin in `hooks/`.

## [0.4.0] - 2026-09-27

### Fixed
- **Advisories now reach Claude.** `pre_bash_guard.py` (`migrate --fake`) and
  `pre_write_guard.py` (hardcoded DEBUG/secrets, irreversible `RunPython`, `fields =
  "__all__"`) now emit their nudges as PreToolUse `additionalContext` JSON instead of stderr.
  On `PreToolUse`, stdout and stderr from a hook that exits 0 never reach the model, so
  Claude never saw these advisories. Only `hookSpecificOutput.additionalContext` with
  `hookEventName: "PreToolUse"` does (checked against Claude Code 2.1.282 and the hooks
  docs). Claude receives it next to the tool result, so the advisory informs its next
  step. It cannot stop the call. No `permissionDecision` is emitted, so permissions are unchanged.
- Hook stdin is decoded as UTF-8 explicitly (Windows defaulted it to cp1252), and
  stdout/stderr are reconfigured to UTF-8 (HR-5). Exit-2 blocks are unchanged.
- `tests/test_hooks.py` asserts advisories on the JSON channel and the channel contract.

## [0.3.0] - 2026-09-27

### Changed
- **Bare `/django-test` tests what changed.** It maps the edited files to apps and test
  labels, runs T1 with `--keepdb`, then each changed app once (T2). It widens when a model,
  migration, settings, permissions, a shared base class or `conftest.py` changed.
- `--all` runs the whole project, only on request. An explicit app or path runs exactly
  that. `--keepdb` is the default for scoped runs. The command warns that `--parallel` is
  unreliable on native Windows and that a label matching nothing runs 0 tests.
- `django-testing`: new "Scoped runs during development" tier table (T0-T3). The tier policy
  lives in agent-safety-guards `test-scope`.

## [0.2.1] - 2026-09-12

Adds a behavioural eval suite under `evals/` (2 must-fire cases + 1 must-not-fire case), so this plugin's value claim is measured as
`Delta` against a no-plugin baseline instead of asserted. Each must-fire case
pairs a namespace-tolerant `tool_used: Skill` indicator with an `llm` rubric
that demands a fact this plugin uniquely teaches, so a no-plugin run fails it.

- `fires-on-inflated-group-by-counts` targets `django-orm-models`
- `fires-on-rename-column-live-postgres-table` targets `django-migrations`
- `ignores-custom-template-filter` asserts no skill of this plugin fires (`min: 0`, `max: 0`, `arm: both`)

Pilot with `claude plugin eval . --case <case> --runs 1 --ablation none`,
then measure with `claude plugin eval .`. No runtime behaviour changed.

## [0.2.0] - 2026-08-18

Marketplace-wide architecture upgrade. Skill discovery, invocation-mode metadata, and identity consistency were corrected across the marketplace; no skill, command, agent, hook, or MCP behaviour was removed.

Fixed `user_invocable` -> `user-invocable` on 7 skills (previously inert).

## [0.1.0] - 2026-06-22

### Added

- Initial release of the Django / Django REST Framework engineering toolkit.
- **7 skills** (auto-activating from natural-language symptoms, none user-invocable):
  - `django-orm-models` — model design + ORM query discipline (N+1, `select_related`/`prefetch_related`, transactions, constraints, indexes).
  - `django-migrations` — safe migration workflow + zero-downtime sequencing + data migrations.
  - `django-views-drf` — views (FBV/CBV) and DRF serializers / viewsets / permissions / pagination / throttling.
  - `django-settings-config` — 12-factor settings split, env-driven config, secret management.
  - `django-security-audit` — settings hardening, `DEBUG`/`SECRET_KEY`, CSRF, SQLi, mass-assignment, auth/permissions, dependency CVEs.
  - `django-testing` — pytest-django + `factory_boy` patterns, DB/transaction test strategy, coverage.
  - `django-performance` — query optimization, caching layers, pagination at scale, async.
- **4 commands**: `/django-scaffold`, `/django-migrate`, `/django-test`, `/django-security`. Each detects the project layout on first run (no separate init step needed).
- **3 agents**: `migration-safety-analyzer`, `django-security-auditor`, `orm-query-optimizer`.
- **3 hooks**:
  - SessionStart — detect Django/DRF version + project layout, inject context.
  - PreToolUse (Write/Edit) — advisory guard on risky migration ops and hardcoded settings secrets.
  - PreToolUse (Bash) — destructive-management-command guard (`flush`, `sqlflush`, `reset_db`, `migrate --fake`, raw `DROP`/`DROP DATABASE`).
- **pytest suite** under `tests/` — plugin-structure tests + behavioral tests for all three hooks (65 tests). Run with `pytest django-plugin/tests/ -q`.
