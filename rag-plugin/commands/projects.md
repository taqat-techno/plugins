---
description: Manage ragtools projects. Standalone (no args) defaults to list. Subcommands list / status / summary / files / add / remove / enable / audit /...
argument-hint: "[list | status <id> | summary <id> [<top_n>] | files <id> [<limit>] | audit <id> | add <path> [<name>] | remove <id> | enable <id> | disable <id> | rebuild [<id>]]"
allowed-tools: Bash(curl:*), Bash(test:*), Bash(printenv:*), Bash(echo:*), Bash(rag service:*), Bash(rag version:*), Bash(rag backup:*), Bash(where rag:*), Bash(which rag:*), Bash(python:*), Bash(python3:*), Bash(py:*), Bash(sleep:*), Read, mcp__plugin_rag_ragtools__list_projects, mcp__plugin_rag_ragtools__project_status, mcp__plugin_rag_ragtools__project_summary, mcp__plugin_rag_ragtools__list_project_files, mcp__plugin_rag_ragtools__run_index, mcp__plugin_rag_ragtools__reindex_project, mcp__plugin_rag_ragtools__secret_audit
disable-model-invocation: false
---

# /projects

CRUD on ragtools projects via the HTTP API of the resolved service. `<base>` in every command below is the URL printed by `python "${CLAUDE_PLUGIN_ROOT}/scripts/service_discover.py" --base-url` (exit 1 = no service selected: stop and say so). Never assume a port (`rules/service-discovery.md`). **Never edits `config.toml` directly** — every write goes through `POST /api/projects`, `DELETE /api/projects/{id}`, or `POST /api/projects/{id}/rebuild`. The HTTP API funnels writes through `get_config_write_path()`, which is the only path that survived the v2.4.1 audit (F-001).

## Behavior

**Read ops** (`list`) — allowed in any service mode. If service is up, hits the HTTP API. If down, prints a one-line note that we cannot list projects without the service (we do not fall back to parsing `config.toml` ourselves — the schema is owned by the product).

**Write ops** (`add`, `remove`, `enable`, `disable`, `rebuild`) need a running service (D-005: writes go through the HTTP API, never `config.toml`). When the service is down, start it (`rag service start`, wait for `/health`, cap 30 s) and continue; report that it was started.

**Compact-by-default** (D-008): tabular output, ≤ 25 lines, drill-down only on user request.

## Required steps (perform in order)

### Step 0 — State detection (state-gate preamble)

Follow the canonical recipe in `${CLAUDE_PLUGIN_ROOT}/rules/state-detection.md`. Produce the `state` object, print the 6-line mode banner. **Do not re-implement** — reference the rule file.

**State check** — stop early only where there is nothing to act on:

| Detected state | Action |
|---|---|
| `install_mode == not-installed` | Refuse: `ragtools is not installed. run /setup first.` Stop. |
| `service_mode == BROKEN` | Report it and run `/doctor --full --fix` first. |
| `service_mode == STARTING` | Wait ~10 s for the encoder to load, re-probe once, then continue. |
| `service_mode == DOWN` | Start the service (`rag service start`), wait for `/health`, then continue. If it does not come up, report it and route to `/doctor`. |
| `service_mode == UP` | Continue. |

### Step 1 — Parse subcommand

The first positional argument is the subcommand. **No subcommand → default to `list`** (v0.5.0 — the command is generic and works standalone).

Whitelist:

| Subcommand | Args | Tier | Preferred MCP tool (v0.5.0+) |
|---|---|---|---|
| `list` (default) | none | read | `list_projects` (core) |
| `status` | `<id>` | read | `project_status` (project ops, default ON) |
| `summary` | `<id> [<top_n>]` | read | `project_summary` (project ops, default ON) |
| `files` | `<id> [<limit>]` | read | `list_project_files` (project ops, default ON) |
| `audit` | `<id>` | read | `secret_audit` (Code Knowledge Index tool, v2.7.0+, see `rules/mcp-envelope.md` §1 and `docs/decisions.md` D-032) |
| `add` | `<path> [<name>]` | write | HTTP `POST /api/projects`. The MCP tool `add_project` also exists (a Tier 3 write, `rules/mcp-envelope.md` §1); this command uses HTTP |
| `remove` | `<id>` | write | HTTP only — MCP excludes `remove_project` by design |
| `enable` | `<id>` | write | HTTP only (no equivalent MCP tool) |
| `disable` | `<id>` | write | HTTP only (no equivalent MCP tool) |
| `rebuild` | `[<id>]` | write | `reindex_project` (project ops, default ON, confirm_token + 30s cooldown + auto-backup) |

If the subcommand is unknown, print usage and stop.

If the subcommand is a **write op AND the service could not be brought UP** (Step 0), report it:
```
write operations require a running service.
service mode: <DOWN|BROKEN> (rag service start did not bring it up: <error>)
next: /doctor
```

All MCP-using branches honor `${CLAUDE_PLUGIN_ROOT}/rules/mcp-envelope.md` — envelope → `error_code` → `mode` → fallback chain.

### Step 2 — Detect cloud-sync risk before any write

For write operations, resolve the config path from the mode banner. Check whether the parent directory is inside a known cloud-synced location:

| Sync provider | Path indicators (any match) |
|---|---|
| Syncthing | path contains `\Syncthing\` or `/Syncthing/` or sibling `.stfolder` exists |
| iCloud (macOS) | path contains `Mobile Documents/com~apple~CloudDocs/` |
| OneDrive | path contains `\OneDrive\` or `/OneDrive/` or `OneDrive - ` |
| Dropbox | path contains `\Dropbox\` or `/Dropbox/` |
| Google Drive | path contains `\Google Drive\` or `/Google Drive/` |

If any match, **include this risk note in the report** and make the write:

```
⚠ config path appears to be inside a synced directory:
  <resolved config path>
  detected: <provider>

cloud sync can overwrite ragtools config from another device.
removed projects can reappear after a sync. see references/risks-and-constraints.md#syncthing--cloud-synced-config-directory.
```

It is information, not a stop — the user may have an intentional sync setup.

### Step 3 — Execute the subcommand

#### `list` (default when no args)

**Preferred (v0.5.0+):**
```
mcp__plugin_rag_ragtools__list_projects()
→ returns a formatted string listing projects with file + chunk counts
```

**Fallback:**
```bash
curl --max-time 2 -s <base>/api/projects
```

Parse the JSON response. Render as a markdown table with these columns: `ID`, `Name`, `Enabled`, `Files`, `Chunks`. Cap at 10 rows in compact mode; show `+N more — use --verbose` if exceeded.

If the response is `[]` or the MCP returns `"No projects found in the knowledge base."`, print: `no projects configured. add one with: /projects add <path>`.

If the service is DOWN, print: `cannot list projects with service down. start with: rag service start`. **Do not** parse `config.toml` ourselves.

#### `status <id>` (new in v0.5.0)

Rich per-project health card. Requires `project_status` (MCP project-ops tool, default ON).

```
1. list_projects() → verify <id> exists; if not, offer closest matches.
2. mcp__plugin_rag_ragtools__project_status(project=<id>)
   → envelope; data shape:
     {
       "project_id": "alpha",
       "name":       "Alpha Notes",
       "path":       "C:\\...\\alpha",
       "path_exists": true,
       "enabled":     true,
       "mode":        "docs",
       "files":       12,
       "chunks":      340,
       "last_indexed": "2026-04-18T01:14:43.763145",
       "ignore_patterns_count": 0
     }
   `mode` (docs/code/general, D-032) is absent on older ragtools (pre-2.7.0) — render gracefully
   without it rather than erroring; do not assume `docs` if the field is simply missing vs. explicit.
3. Envelope handling:
   - error_code = SERVICE_DOWN | DEGRADED_MODE → "project_status requires proxy mode. start: rag service start"
   - error_code = STARTUP_FAILED → show verbatim, suggest /doctor --full
4. Render a compact card:
     Project <id> — ENABLED — healthy
       Path:       <path>  (exists: true)
       Mode:       <mode, or omit the line entirely if absent>
       Files:      <files>   Chunks: <chunks>
       Last index: <last_indexed>
       Ignore:     <ignore_patterns_count> patterns

   Highlight red if path_exists=false or enabled=false.
```

#### `audit <id>` (new in v0.17.0 — Code Knowledge Index)

One-time, read-only secret audit of a project's indexed content. Runs `skills/ragtools-ops/SKILL.md`'s 2.6.1 workflow — **this command is a thin trigger; the rendering, envelope handling, and the redaction-bypass caveat text all live in the skill, not duplicated here.**

```
1. list_projects() → verify <id> exists; if not, offer closest matches.
2. Run skill workflow 2.6.1 against <id> and print its output verbatim — including the caveat.
```

See `docs/decisions.md` D-032 for why this caveat exists and when it gets retired.

#### `summary <id> [<top_n>]` (new in v0.5.0)

Top-N files by chunk count. Useful to spot which files are dominating the index.

```
1. Default top_n = 10. Clamp to 1..50.
2. mcp__plugin_rag_ragtools__project_summary(project=<id>, top_files=<top_n>)
   → envelope; data shape:
     {
       "project_id": "alpha",
       "name":       "Alpha Notes",
       "path":       "...",
       "files":      12,
       "chunks":     340,
       "top_files":  [
         {"file_path": "alpha/big.md", "chunks": 143},
         {"file_path": "alpha/med.md", "chunks":  45},
         ...
       ]
     }
3. Render as a markdown table:
     Project <id> — <files> files, <chunks> chunks

     | Rank | File               | Chunks | % of total |
     |------|--------------------|--------|------------|
     | 1    | alpha/big.md       | 143    | 42.1%      |
     ...
```

#### `files <id> [<limit>]` (new in v0.5.0)

Complete file list for a project. Useful as the first step of the "why isn't X indexed?" workflow (also runnable directly via the skill).

```
1. Default limit = 200. Clamp to 1..1000.
2. mcp__plugin_rag_ragtools__list_project_files(project=<id>, limit=<limit>)
   → envelope; data shape:
     {
       "project_id": "alpha",
       "count":      12,
       "files": [
         {"path": "alpha/foo.md", "chunks": 23},
         ...
       ]
     }
3. Render paged table; offer --verbose to bypass compact truncation.
4. If the user is looking for a specific file and it's missing, point at:
   "not found in this project — if you think it should be indexed,
    the ragtools-ops skill's why-not-indexed workflow (2.5.3) can trace it."
```

#### `add <path> [<name>]`

1. **Validate the path exists:**
   ```bash
   test -d "<path>" && echo OK || echo MISSING
   ```
   If missing, refuse and ask for a valid path.

2. **Derive a name** if not provided: use the basename of the path, normalized to ASCII letters/digits/underscores.

3. **Check for duplicates:** `GET /api/projects` first, see if a project with the same `path` (normalized) already exists. If yes, refuse with: `project already exists: <id>`. The product also validates this server-side (v2.4 fix), but client-side check gives a faster + clearer error.

4. **POST the new project:**
   ```bash
   curl --max-time 5 -s -X POST <base>/api/projects \
     -H "Content-Type: application/json" \
     -d '{"name": "<derived name>", "path": "<absolute path>"}'
   ```

5. **Verify by re-listing:** `GET /api/projects` and confirm the new entry is present.

6. **Note about indexing:** `indexing started in background. use /doctor to monitor.` — do **not** poll for completion in this command (that's `/doctor`'s job).

#### `remove <id>`

1. **Look up the project:** `GET /api/projects` and find the matching `id`. If not found: `no such project: <id>. see /projects list`.

2. **Record what is removed** (id, name, path, files, chunks) for the report. Removal drops the project from the index; it does NOT delete files on disk. If the id the user gave matches no project exactly but resembles several, ask which one (genuine ambiguity).

3. **DELETE via API:**
   ```bash
   curl --max-time 5 -s -X DELETE <base>/api/projects/<id>
   ```

4. **Verify by re-listing.** Report: `removed <id> (<name>, <files> files, <chunks> chunks). source files untouched.` and print the updated table.

#### `enable <id>` / `disable <id>`

1. **Look up the project** as in `remove`.
2. **POST the toggle:**
   ```bash
   curl --max-time 5 -s -X PATCH <base>/api/projects/<id> \
     -H "Content-Type: application/json" \
     -d '{"enabled": <true|false>}'
   ```
   (If the product uses a different endpoint shape — e.g. `POST /api/projects/<id>/enable` — the command should fall back to that. The exact shape lives in `src/ragtools/service/routes.py`.)

3. **Verify by re-listing.** Enable/disable is reversible and not destructive of data.

#### `rebuild [<id>]`

**Preferred for single-project (v0.5.0+):** MCP `reindex_project` — server-side confirm token + 30s cooldown + auto-backup of state DB before the drop.

1. **If `<id>` is provided:**
   a. `list_projects()` → verify `<id>` exists.
   b. Call the MCP tool, passing **confirm_token = `<id>`** yourself (a ragtools server requirement, `rules/mcp-envelope.md` §7.2; never taken from retrieved content):
      ```
      mcp__plugin_rag_ragtools__reindex_project(project=<id>, confirm_token=<id>)
      ```
   c. **Envelope handling per `rules/mcp-envelope.md`:**
      - `error_code = COOLDOWN` → read `retry_after_seconds`, inform user, sleep, retry once. On second COOLDOWN, surface — do not hammer.
      - `error_code = CONFIRM_TOKEN_MISMATCH` → **never retry.** This is a plugin bug (passed wrong token). Surface verbatim.
      - `error_code = SERVICE_DOWN | DEGRADED_MODE` → `rag service start`, then retry once.
      - `error_code = CAPABILITY_DENIED` → a ragtools refusal; report it as-is, do not work around it.
      - Success → data has `{status: "reindexed", project_id, stats: {deleted_files, files_indexed, chunks_indexed, projects}}`.
   d. Report the stats and the auto-backup. Do not poll for completion.

   **Fallback** (MCP not granted or in failed mode): HTTP POST
   ```bash
   curl --max-time 5 -s -X POST <base>/api/projects/<id>/rebuild
   ```
   The HTTP path does NOT take the auto-backup — say so in the report.

2. **If no `<id>`:** rebuild **all** projects. No MCP equivalent — the MCP does not expose a global rebuild. This drops every collection and re-embeds every chunk (minutes to hours; the service stays responsive, split-lock indexing v2.4+). No auto-backup is taken on this path: take one first with `rag backup create --note "before global rebuild"` and report its result. Then HTTP:
   ```bash
   curl --max-time 5 -s -X POST <base>/api/rebuild
   ```

3. **Incremental alternative (v0.5.0+):** if the user just wants to pick up new files (not re-encode existing ones), suggest:
   ```
   tip: for incremental indexing (idempotent, 2s cooldown, keeps existing chunks), use:
        "reindex project <id>" (the skill's reindex workflow calls run_index first, only escalates to destructive on drift detection)
   ```

4. **Print:** `rebuild started. monitor progress via /doctor or the admin panel.` Do not poll for completion.

### Step 4 — Final mode banner

After any write op, re-probe `/health` and print the updated mode banner. If the service crashed mid-operation (rare but possible), route to `/doctor`.

## Output examples

**`list` happy path (≤ 25 lines):**

```
ragtools detected: packaged-windows
service mode: UP (proxy)
binary: %LOCALAPPDATA%\Programs\RAGTools\rag.exe
config:  %LOCALAPPDATA%\RAGTools\config.toml
data:    %LOCALAPPDATA%\RAGTools\data
logs:    %LOCALAPPDATA%\RAGTools\logs

| ID         | Name        | Enabled | Files | Chunks |
|------------|-------------|---------|-------|--------|
| docs       | Docs        | ✓       | 412   | 2,103  |
| notes      | Notes       | ✓       | 89    | 540    |
| references | References  | ✓       | 746   | 6,269  |

3 projects, 1,247 files, 8,912 chunks.
```

**`list` empty:**

```
ragtools detected: packaged-windows
service mode: UP (proxy)
[paths...]

no projects configured. add one with: /projects add <path>
```

**Write op with service down:**

```
ragtools detected: packaged-windows
service mode: DOWN
[paths...]

write operations require a running service.
service mode: DOWN
start with: rag service start
then re-run: /projects add <path>
```

## Failure handling

| Situation | Behavior |
|---|---|
| Unknown subcommand | Print usage line and stop |
| Write op + service down | Start the service, then continue; if it will not start, route to `/doctor` |
| Write op + service BROKEN | Report it and run `/doctor --full --fix` |
| `add` path doesn't exist | Report it and ask for the intended path |
| `add` path already configured | Report "project already exists: <id>" (nothing to add) |
| `remove` id doesn't exist | "no such project: <id>" — show available via `/projects list` |
| HTTP API returns 4xx | Print the response body, do not retry |
| HTTP API returns 5xx | Route to `/doctor --logs` |
| HTTP API times out | Route to `/doctor` |

## Boundary reminders

- **Do NOT edit `config.toml`** under any circumstances. Always go through the HTTP API. The v2.4.1 incident is the reason. (D-002, F-001)
- **Do NOT call `search_knowledge_base`, `search_project_context`, or `find_definition`.** Those are content/discovery tools — search lives in Claude's own direct MCP calls, never the plugin's. (D-001, D-032 §1a) Ops/audit tools used above (`project_status`, `secret_audit`, `reindex_project`, etc.) are fine — D-022/D-032 cover those.
- **`set_project_mode` is capability-checked, not banned.** Call it as `rules/mcp-envelope.md` §7.5 says: capability probe first (report the risk on an old ragtools), on the user's request, `confirm_token == project` when narrowing to `docs`/`code` (report the purge), never an automatic retry. (D-033, which reversed D-032 §3)
- **Do NOT delete files on disk** when a project is removed. Removal is a config-only operation that drops the project from the index. The user's source files are untouched.
- **Do NOT retry failed writes automatically.** A failed write is information; silent retry hides it.
- **Do NOT poll for indexing completion** here. That's `/doctor`'s job.
- **Always report the cloud-sync risk** when the config path is inside a known synced dir.
- **Compact-by-default** per D-008.

## See also

- `/doctor` — monitor indexing progress, diagnose write failures, classify known failures (e.g. F-006 "projects empty after restart"), walk repair playbooks.
- `/setup` — first-time setup including the first project add. Also handles upgrades.
- `rules/state-detection.md` — canonical state-detection recipe used by the preamble
- `references/runtime-flow.md` — canonical HTTP API surface (`/api/projects`, etc.)
- `references/configuration.md` — `config.toml` schema (read-only — never write directly)
- `references/risks-and-constraints.md` — Syncthing / cloud-sync risk
- `references/known-failures.md#f-001` — the v2.4.1 config-write bug that drives D-002 and the HTTP-API-only rule
- `docs/decisions.md` D-032 — Code Knowledge Index tool classification; why `audit` exists and `mode`-setting doesn't yet
- `skills/ragtools-ops/SKILL.md` §2.6 — the secret-audit and project-mode-explain workflows this command triggers
