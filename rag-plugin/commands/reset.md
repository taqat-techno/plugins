---
description: Reset ragtools state with three escalation levels — soft (MCP-backed rebuild with auto-backup), data (delete data dir).
argument-hint: "[--soft | --data | --nuclear]"
allowed-tools: Bash(curl:*), Bash(rag:*), Bash(where rag:*), Bash(which rag:*), Bash(test:*), Bash(python:*), Bash(python3:*), Bash(py:*), Bash(rm:*), Bash(rmdir:*), Bash(cmd:*), Bash(powershell:*), Bash(sleep:*), Read, mcp__plugin_rag_ragtools__index_status, mcp__plugin_rag_ragtools__list_projects, mcp__plugin_rag_ragtools__reindex_project
disable-model-invocation: false
---

# /reset

Three levels of reset for ragtools state. The user ran this command to reset; the agent carries out the chosen level and reports what it did (PLUGIN_STANDARDS 2.5). It asks only which level (and, for `--soft`, which project) when that is not already clear.

## Behavior

Three escalation levels, ordered by destructive scope:

| Flag | What it does | What it preserves |
|---|---|---|
| `--soft` | Rebuild: MCP `reindex_project` for one project, or `POST /api/rebuild` for all — drops Qdrant data and the state DB, then re-indexes from configured projects | Config file, project list, all settings |
| `--data` | Deletes the data directory (`%LOCALAPPDATA%\RAGTools\data\` or platform equivalent) | Config file (`config.toml`) |
| `--nuclear` | Deletes the entire `RAGTools` state directory (data + config + logs) | Nothing user-side. The bundled binary is not affected. |

Compact-by-default per D-008: ≤ 15 lines per branch.

## Required steps (perform in order)

### Step 0 — State detection

Follow the canonical recipe in `${CLAUDE_PLUGIN_ROOT}/rules/state-detection.md`. Produce the `state` object, print the 6-line mode banner. **Do not re-implement** — reference the rule file.

| Detected state | Action |
|---|---|
| `install_mode == not-installed` | Report `ragtools is not installed. nothing to reset.` Stop (there is nothing to act on). |
| `service_mode == BROKEN` | Report it and run `/doctor --full --fix` first; a reset on a broken service cannot be verified afterwards. |
| `state.version` unparseable | Report the parse error; recommend a reinstall via `/setup`. Do not assume a version. |
| Otherwise | Continue to Step 1. |

### Step 1 — Parse the flag (or ask which level)

| Input | Action |
|---|---|
| `--soft` / `--data` / `--nuclear` | Run that branch |
| Multiple flags | Ask which one was meant (genuine ambiguity) |
| **No flag** | Show the three levels (below) and ask which one. Never pick a level for the user: the levels differ in what is lost |
| Unknown flag | Print the usage line |

```
/reset — choose an escalation level.

  1. --soft     Rebuild (drops Qdrant index + state DB, re-indexes from configured projects)
                Preserves:  config.toml, project list, all settings
                Auto-backup: YES for a single project (MCP reindex_project)
  2. --data     Delete the data directory
                Preserves:  config.toml (project list survives)
                Auto-backup: NO
  3. --nuclear  Delete the entire RAGTools state directory
                Preserves:  nothing (config, data, logs all gone — binary stays)
                Auto-backup: NO

Which level? 1, 2 or 3:
```

### Step 2 — Pre-v2.4.1 risk note

Run `rag version 2>&1` and parse the semver. If `installed_version < 2.4.1`, state the risk before acting:

```
⚠ pre-v2.4.1 detected (v<installed>). On these versions the config write could land in
an unwritable directory and startup-sync deleted "orphaned" data (F-001 in
references/known-failures.md). A reset here can lose more than the chosen level.
Upgrading first (/setup) removes the risk.
```

If the user asked to upgrade first, run `/setup`. Otherwise carry out the reset they asked for and repeat the risk in the report.

### Step 3 — Service state for the chosen level

| Flag | Needs the service | If it is in the wrong state |
|---|---|---|
| `--soft` | UP (it uses the MCP / HTTP API) | Run `rag service start`, wait for `/health` (cap 30 s), then continue |
| `--data` / `--nuclear` | DOWN | Run `rag service stop`, confirm `/health` no longer answers, then continue |

Deleting files the service holds open corrupts the Qdrant lock (F-003), so `--data` / `--nuclear` always stop the service first.

Resolve the base URL with `python "${CLAUDE_PLUGIN_ROOT}/scripts/service_discover.py" --base-url`. Never assume a port (`rules/service-discovery.md`).

### Step 4 — Run the chosen branch

#### --soft branch

Single-project reset goes through MCP `reindex_project` (server-side confirm token + 30 s cooldown + auto-backup of the state DB). A global rebuild stays on HTTP because the MCP does not expose one.

Scope: if the user named a project, reset that project. If they said "everything" / "all", do the global rebuild. Otherwise ask: `--soft scope: one project (name it) or all projects?`

**Single project (preferred):**

1. `mcp__plugin_rag_ragtools__list_projects()` — check the named project exists.
2. Call `mcp__plugin_rag_ragtools__reindex_project(project=<X>, confirm_token=<X>)`. The token is a ragtools server requirement; pass the resolved project id yourself (`rules/mcp-envelope.md` §7.2).
3. **Envelope handling per `rules/mcp-envelope.md`:**
   - `COOLDOWN` → show `retry_after_seconds`, sleep, retry once.
   - `CONFIRM_TOKEN_MISMATCH` → plugin bug; surface verbatim, do not retry.
   - `CAPABILITY_DENIED` → a ragtools refusal; report it as-is, do not work around it.
   - `SERVICE_DOWN | DEGRADED_MODE` → `rag service start`, then retry once.
   - Success → report the stats (`deleted_files`, `files_indexed`, `chunks_indexed`) and the auto-backup.

**All projects (HTTP):**

1. No auto-backup exists on this path. Take one first: `rag backup create --note "before global rebuild"`, and report its result (if the command is unavailable on this version, say so in the report).
2. Run `curl --max-time 5 -s -X POST <base>/api/rebuild`.
3. Poll `<base>/api/status` until `chunks` starts increasing (cap 30 s), then report and point to `/doctor` for ongoing monitoring.

**Fallback (MCP unavailable for a single project):** `curl --max-time 5 -s -X POST <base>/api/projects/<id>/rebuild`. Report that no auto-backup was taken on this path.

**Report:** `rebuild started for <scope>. monitor via /doctor.`

#### --data branch

1. Resolve the data path from the mode banner. If it sits in a Syncthing / cloud-synced folder, say so: the sync may restore deleted files.
2. Stop the service (Step 3).
3. Delete the data directory:
   - Windows: `cmd //c rmdir /S /Q "%LOCALAPPDATA%\RAGTools\data"` (or `powershell -NoProfile -Command "Remove-Item -Recurse -Force \"$env:LOCALAPPDATA\RAGTools\data\""`)
   - macOS: `rm -rf "$HOME/Library/Application Support/RAGTools/data"`
   - Dev mode: `rm -rf ./data`
4. `rag service start`; wait 5–10 s; `curl <base>/health`.
5. **Report:** `data reset complete. deleted: <path>. service: UP. projects: <count from /api/projects>. indexing resumes from the watcher. monitor via /doctor.`

#### --nuclear branch

1. Resolve the RAGTools state directory. State what goes: `config.toml` (the project list), `data/` (the index), `logs/`, all settings. State what stays: the `rag` binary (`%LOCALAPPDATA%\Programs\RAGTools`) and the source folders the projects point at.
2. Stop the service (Step 3).
3. Delete the state directory:
   - Windows: `cmd //c rmdir /S /Q "%LOCALAPPDATA%\RAGTools"`
   - macOS: `rm -rf "$HOME/Library/Application Support/RAGTools"`
   - Dev mode: `rm -rf ./data ./ragtools.toml`
4. `rag service start`; verify with `rag version`, `curl <base>/health`, `curl <base>/api/projects` (should return `[]`).
5. **Report:** `nuclear reset complete. deleted: <path>. ragtools is in fresh-install state. run /setup to add your first project.`

### Step 5 — Final mode banner

After any branch, re-run mode detection and print the updated banner. If anything is wrong, route to `/doctor`.

## Failure handling

| Situation | Behavior |
|---|---|
| Pre-v2.4.1 detected | State the F-001 risk (Step 2); upgrade first if the user asked, otherwise proceed and repeat the risk in the report |
| Service will not stop / start | Show the error, route to `/doctor`; do not delete files while the service is up |
| `rag version` unparseable | Report it; do not assume a version |
| The delete command fails | Show the error, route to `/doctor` |
| Post-reset `curl /health` fails | Route to `/doctor` |

## Boundary reminders

- **Never delete the data or state directory while the service is up.** Stop it first (F-003).
- **Do NOT use `rag rebuild` (CLI)** for `--soft`. Use MCP `reindex_project` or `POST /api/rebuild`. The CLI form fights the Qdrant lock and trips the lock-conflict rail.
- **Do NOT delete the binary itself.** Even `--nuclear` preserves `%LOCALAPPDATA%\Programs\RAGTools\rag.exe` — only user state goes.
- Compact-by-default per D-008.

## See also

- `/setup` — the upgrade flow (recommended before a reset on pre-v2.4.1) and re-adding the first project after `--nuclear`.
- `/doctor` — verify post-reset state and diagnose any post-reset issues.
- `/projects` — re-add additional projects after `--nuclear`
- `rules/state-detection.md` — canonical state-detection recipe used by the preamble
- `references/recovery-and-reset.md` — full reset/recovery source-of-truth
- `references/known-failures.md#f-001` — the v2.4.1 data-loss bug behind the pre-v2.4.1 risk note
- `references/risks-and-constraints.md#syncthing--cloud-synced-config-directory` — sync risk on the data dir
