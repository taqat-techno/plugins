---
description: Smart ragtools diagnose. Detects install and service state, runs the right probe.
argument-hint: "[<free-text symptom>] [--full] [--symptom F-NNN] [--logs] [--fix] [--verbose]"
allowed-tools: Bash(curl:*), Bash(rag:*), Bash(where rag:*), Bash(which rag:*), Bash(test:*), Bash(tail:*), Bash(grep:*), Bash(netstat:*), Bash(lsof:*), Bash(tasklist:*), Bash(ps:*), Bash(printenv:*), Bash(echo:*), Bash(findstr:*), Bash(taskkill:*), Bash(kill:*), Bash(rm:*), Bash(mv:*), Bash(cp:*), Bash(cmd:*), Bash(powershell:*), Bash(python:*), Bash(python3:*), Bash(py:*), Bash(sleep:*), Read, Write, Edit, mcp__plugin_rag_ragtools__index_status, mcp__plugin_rag_ragtools__system_health, mcp__plugin_rag_ragtools__crash_history, mcp__plugin_rag_ragtools__service_status, mcp__plugin_rag_ragtools__tail_logs, mcp__plugin_rag_ragtools__recent_activity, mcp__plugin_rag_ragtools__list_projects
disable-model-invocation: false
---

# /doctor

Smart, state-aware diagnose-and-repair entry point for ragtools. **One command** covers status, diagnosis and repair. Branches on the detected state so it behaves correctly whether ragtools is missing, broken, half-configured, or perfectly healthy.

## Behavior by state (routing table)

| Detected state | What /doctor does |
|---|---|
| **not-installed** | Print the mode banner with `not-installed` label and a single line: `ragtools is not installed. run /setup to install.` Stop. No probes, no findings, no playbook walks. |
| **installed, service DOWN** | Mode banner + CLI-direct-mode read-only probes (`rag version`, `rag service status`). Classify any errors. Recommend `rag service start`. If `--full` was passed, also run `rag doctor` in CLI direct mode (it takes the Qdrant lock, which is safe because no other process holds it). |
| **installed, service STARTING** | Mode banner + "service is starting — encoder load ~5–10s" note. Re-probe once after 2s. If still STARTING, print the state and stop — do not run destructive probes against a loading service. |
| **installed, service BROKEN** (500/hang) | Mode banner + `[ERROR] service is broken` finding tagged against **F-005**. Offer to walk the P-svc playbook inline if `--fix` was passed. |
| **installed, service UP, all green** | Mode banner + compact state table (version / projects / files / chunks / watcher) + plugin-level assertions (CLAUDE.md rule, MCP registrations). One-line summary: `✓ all checks passed` if nothing is wrong. |
| **installed, service UP, unhealthy** | Mode banner + state table + findings block with each finding tagged against F-001..F-012 or P-RULE/P-DEDUPE. Each finding has a remediation line. If `--fix` was passed and exactly one HIGH-confidence finding exists, walk its playbook inline. |
| **installed, service UP, old version** | Everything above + an `[INFO] upgrade available v<X> → v<Y>` row in the findings block (only if the command fetched `latest_version`). Recommend `/setup` to walk the upgrade. Does NOT auto-walk upgrades from `/doctor`. |
| **free-text symptom passed** | `/doctor "projects disappeared after restart"` → classify the symptom against the F-001..F-012 + P-RULE/P-DEDUPE rubric, emit the top match, offer the playbook walk. |
| **--symptom F-NNN passed** | Skip classification. Go straight to the named playbook. |
| **--logs passed** | Resolve the log path, invoke the `rag-log-scanner` Haiku agent on the last 200 lines, fold its findings into the findings block. If `--fix` is also set, walk the top-confidence finding's playbook inline. |

## Modes (command-line flags)

- `/doctor` — **default mode.** Fast state probe (~400ms). Best entry point for "what's going on with ragtools?"
- `/doctor --full` — **deep diagnose.** Wraps `rag doctor` and classifies every row against F-001..F-012. Takes several seconds because `rag doctor` walks the dependency tree.
- `/doctor <free-text>` — **symptom classification.** Matches the user's text against the F-001..F-012 + P-RULE/P-DEDUPE rubric (20 rows with disambiguation rules).
- `/doctor --symptom F-NNN` — **jump to a playbook.** Skip classification.
- `/doctor --logs` — **log scan.** Invokes the `rag-log-scanner` Haiku agent.
- `/doctor --fix` — **walk the playbook inline.** Combine with any of the above. After classification, if exactly one HIGH-confidence finding exists, run its playbook one step at a time and report each step's result.
- `/doctor --verbose` — **expand output.** Adds full raw `rag doctor` output, the environment dump, and un-truncated log tails. Composes with the other flags.
- `/doctor --classify` — **(v0.11.0)** read-only diagnostic for the retrieval-reminder hook. Runs `python ${CLAUDE_PLUGIN_ROOT}/scripts/hook_classifier_smoke.py --verbose` so the user sees how each fixture is classified by the v0.4.0 operational-intent gate (D-027). Surfaces regression in the gate before users see it in the wild. Also use to investigate "why did the hook fire on my operational prompt" — the smoke fixtures are the canonical truth-set.

Compact-by-default per D-008: ≤ 25 lines unless `--verbose` or a playbook walk is in progress.

## Step 0 — State detection

Follow the canonical recipe in `${CLAUDE_PLUGIN_ROOT}/rules/state-detection.md`. Do NOT re-implement the probe. Produce the `state` object and print the 6-line mode banner verbatim. This is the first thing in the response.

**Preferred path (v0.5.0+):** if the ragtools MCP is loaded (tools starting with `mcp__plugin_rag_ragtools__` visible in the session), call `mcp__plugin_rag_ragtools__index_status` first — it works in both proxy and direct mode. Parse its `Mode:` line for `service_mode`. Fall back to `curl /health` + `rag version` CLI only when the MCP is absent or returns `STARTUP_FAILED`.

All MCP-using branches below honor `${CLAUDE_PLUGIN_ROOT}/rules/mcp-envelope.md` — branch on `error_code`, respect `mode`, fall through to HTTP/CLI on failure with a one-line info note.

If `state.install_mode == not-installed`, stop now with a single line:

```
ragtools is not installed. run /setup to install.
```

No further steps. No probes. The user has nothing to diagnose.

## Step 1 — Dispatch on mode flags

Pick exactly one primary mode, in priority order:

1. `--symptom F-NNN` → go to **Mode A** (skip classification, walk named playbook).
2. `--logs` → go to **Mode B** (log scanner).
3. Positional free-text argument → go to **Mode C** (classify free-text symptom).
4. `--full` → go to **Mode D** (deep `rag doctor` wrap).
5. None of the above → **default fast probe** (Mode E).

`--fix` and `--verbose` are modifiers that compose with the primary mode.

---

## Mode E — Default fast probe

This is the most common entry point. A user types `/doctor` with no args when they want "what state is ragtools in?"

### E.1 — When service is UP (MCP-first)

**Preferred (v0.5.0+):** call the MCP core tool — works in both proxy and direct mode, returns stable 8-key output:

```
mcp__plugin_rag_ragtools__index_status()
→ parse the string for Collection, Total files, Total chunks, Points, Projects, Mode
mcp__plugin_rag_ragtools__list_projects()
→ parse project names + per-project file/chunk counts
```

If `mcp__plugin_rag_ragtools__service_status` is granted (debug tool, default OFF — see `rules/mcp-envelope.md` §9):
```
mcp__plugin_rag_ragtools__service_status()
→ chain /api/status + /api/watcher/status via the envelope contract
```
On `{"ok": false, "error_code": "SERVICE_DOWN"}` — not unusual if the user has the tool granted but the service just restarted — fall through to the HTTP fallback below.

**Fallback (when MCP is not loaded or returns STARTUP_FAILED):** fetch from HTTP directly:
```bash
curl --max-time 2 -s <base>/api/status
curl --max-time 2 -s <base>/api/projects
curl --max-time 2 -s <base>/api/watcher/status
```
`<base>` is the service selected in the inventory step (`scripts/service_discover.py --base-url` prints it). Never assume a port.

Extract `version`, `projects` count, total `files`, total `chunks`, `last_indexed`, watcher `running`, watched paths count, and per-project stats.

Print one info line if fallback was used:
```
[info] MCP not loaded / in failed mode — using HTTP fallback.
```

Render the state table (≤ 12 lines):

```
| Field         | Value                                  |
|---------------|----------------------------------------|
| Version       | ragtools v2.4.2                        |
| Projects      | 3 (3 enabled)                          |
| Files indexed | 1,247                                  |
| Chunks        | 8,912                                  |
| Last indexed  | 2 minutes ago                          |
| Watcher       | running, 3 paths                       |
```

If multiple projects, add a second small table capped at 5 rows with `+N more — use --verbose` if exceeded.

Run the **plugin-level assertions** — these are not from `rag doctor`, they are probed by this command directly (introduced in v0.2.0, v0.3.1, v0.3.3):

- `/config claude-md status` → maps to `OK — INSTALLED v<N>` / `WARN — NOT INSTALLED` / **`ERROR — OUTDATED v<OLD>→v<NEW>`** / `WARN — TARGET MISSING`

  **An outdated rule block is an ERROR, not a WARN.** The block is the always-loaded instruction set; a stale one means Claude is running guidance this plugin has already corrected, and the user cannot tell from the outside. This was not hypothetical: every measured install sat at `v=0.4.0` while the plugin shipped `v=0.5.0`, so a whole routing section existed only in the repository. Drift is reported in the findings block (§D.4), not only as a table row.
- `/config mcp-dedupe status` → maps to `OK — 1 (plugin-level, canonical, schema OK)` / `WARN — <N+1> (plugin-level + <N> duplicates)` / `ERROR — plugin .mcp.json missing top-level 'ragtools' key` / `ERROR — plugin .mcp.json command '<cmd>' not on PATH` / `ERROR — plugin .mcp.json uses the legacy Python launcher`

### Three checks added in v0.18.0

**1. Service inventory** — run `scripts/service_discover.py` and report **every** ragtools-shaped responder, not just the one selected:

```
services: 2 found, using :21420
  -> :21420  packaged  28 collections (per_project)  24 projects  data_dir=…\RAGTools\data
             selected: registered project 'rag' matches the workspace (+15); healthy (+5)
     :21455  source    2 collections (per_project)    2 projects  data_dir=…\rag\data
```

Both may report the **same version** — measured on 2026-08-01, `:21420` and `:21455` both said `3.5.1` while serving completely different knowledge bases. Print `data_dir` and `collection`; those differ. Never present the version as the reason one was chosen (D-036).

If `/identity.install_mode` disagrees with the inferred `install_kind`, add one line naming the self-report as unreliable (A-09) — a packaged PyInstaller install reports `source`.

**2. Scope-contract probe** — one unscoped `GET ${state.base_url}/api/search?query=probe&top_k=1`:

| Result | Meaning |
|---|---|
| `422 SCOPE_UNRESOLVED` | `OK — scope is mandatory (ragtools ≥3.0.0)`. Expected. |
| `200` | `INFO — legacy unscoped search allowed (ragtools <3.0.0)` |
| anything else | `WARN — could not determine the scope contract` |

The single most informative probe on the surface, and it costs one request. It is also what tells the user whether the plugin's scoped-search guidance applies to their install.

**3. Instruction-drift check** — three comparisons, each an `ERROR` when it fails:

- installed `CLAUDE.md` block version vs the shipped `rules/claude-md-retrieval-rule.md` marker;
- documented MCP inventory vs the live registry — `scripts/verify_tool_inventory.py` (exit 1 = drift);
- the compatibility band in `references/_meta.md` vs the running `state.version`.

All three have already drifted silently at least once. The band alone carried three different values across `_meta.md`, `README.md`, and reality.

An `ERROR` on the MCP registrations row is **always** more urgent than any WARN — it means ragtools MCP will not load at all.

Emit the findings block only if there are non-OK rows. If everything is green, print one line: `✓ all checks passed.` Stop.

### E.2 — When service is DOWN

Run CLI-direct-mode read-only probes:

```bash
rag version 2>&1
rag service status 2>&1
```

Do **NOT** run `rag index`, `rag rebuild`, `rag watch`, or anything that opens Qdrant for writing. The hook (`lock_conflict_check.py`) would block these anyway, but the command must not try them.

Print:
```
service down → started with: rag service start
```

If `rag version` itself fails, the binary is broken — classify as UNCLASSIFIED and recommend `--full --fix`.

### E.3 — When service is BROKEN

Print one line: `service returned 500 / hung. classified as F-005 (service will not start). run /doctor --symptom F-005 --fix to walk the playbook.`

### E.4 — When service is STARTING

Print: `service is starting — encoder is loading (~5–10s). re-probe once in a moment or run /doctor --full once it settles.`

---

## Mode D — Deep diagnose (`--full`)

### D.1 — Preferred path: MCP structured diagnostics (v0.5.0+)

When `mcp__plugin_rag_ragtools__system_health` and `mcp__plugin_rag_ragtools__crash_history` are granted (both default OFF in ragtools v2.5.0+ — user must toggle in admin UI), the plugin gets **structured** rag doctor output instead of parsing CLI text:

```
mcp__plugin_rag_ragtools__system_health()
→ envelope; on success, data is:
    {
      "platform": "win32",
      "checks": [
        {"component": "python", "status": "ok", "detail": "3.12.10"},
        {"component": "collection", "status": "ok", "detail": "340 points",
         "scale_level": "none", "scale_message": "..."},
        {"component": "login_startup", "status": "ok", "detail": "Registered"},
        {"component": "watchdog", "status": "missing", "detail": "rag service watchdog install"}
      ]
    }

mcp__plugin_rag_ragtools__crash_history()
→ envelope; on success, data is:
    {
      "count": 1,
      "items": [
        {"kind": "service_crash", "timestamp": "...", "dismiss_key": "...",
         "exception_type": "RuntimeError", "message": "...",
         "traceback": "...", "memory_rss_mb": 512.0}
      ]
    }
```

Envelope handling per `rules/mcp-envelope.md`:
- On `error_code: STARTUP_FAILED` → fall through to D.2 (CLI wrap) with info note
- On missing tool (not granted) → print the specific admin-UI toggle path and fall through to D.2
- On success → render the **structured card** in D.3

### D.2 — Fallback: wrap `rag doctor` CLI (v0.4.0 path, preserved)

When the MCP tools are not granted or the MCP is in failed mode:

```bash
rag doctor 2>&1
```

`rag doctor` prints a structured table: Python version, `qdrant-client`, `sentence-transformers`, `mcp`, `fastapi`, service status, data directory, state DB, collection, ignore rules.

Print the info line:
```
[info] MCP system_health / crash_history not granted — using `rag doctor` CLI.
Enable richer diagnosis: admin panel → MCP Tool Access → toggle system_health and crash_history → Save → restart Claude Code.
```

### D.2 — Parse and classify

Walk the doctor output row by row. For each row, extract component / status / note. Classify non-OK rows against `references/known-failures.md`.

**Critical F-010 rule:** if `state.service_mode == UP` and `rag doctor` reports `Collection NOT FOUND`, tag this row as `[INFO] Collection NOT FOUND while service is up — expected (F-010)`. **Do not** route this to a playbook. F-010 is not a bug — it is lock contention between the doctor's own Qdrant client and the service that holds the lock.

Other non-OK rows:

| Doctor symptom | Failure ID | Playbook anchor |
|---|---|---|
| Python version too old | (no F-ID) | upgrade Python to ≥ 3.10 |
| `qdrant-client` not installed | (no F-ID) | reinstall ragtools |
| `sentence-transformers` not installed | (no F-ID) | reinstall ragtools |
| `mcp` not installed | (no F-ID) | reinstall ragtools |
| Data directory missing | (no F-ID) | reinstall, or check `RAG_DATA_DIR` |
| State DB corrupt | (no F-ID) | `references/recovery-and-reset.md#recovery-from-corrupted-qdrant-storage` |
| Service status `not running` (binary present) | F-005 | `repair-playbooks.md#service-will-not-start` |
| Service status `crashed` | F-005 | same |
| Collection error not matching F-010 | F-003 | `repair-playbooks.md#qdrant-already-accessed` |
| Ignore rules error | (no F-ID) | check `.ragignore` via `configuration.md` |

Unrecognized errors → `[UNCLASSIFIED]`, recommend `--logs`.

### D.3 — Render the doctor summary table

≤ 14 rows covering dependencies + service + data + plugin-level rows. See the classifier rubric above for what each status cell should say.

### D.4 — Emit findings block

One line per non-OK finding:
```
findings:
  [ERROR] Service status "not running" → /doctor --symptom F-005 --fix
  [ERROR] CLAUDE.md rule OUTDATED v0.4.0 → v0.7.1. Claude is running superseded
          retrieval guidance; the installed block predates the mandatory-scope
          fix. → /config claude-md install (D-016)
  [WARN]  CLAUDE.md rule missing → /config claude-md install (D-016)
  [WARN]  MCP duplicate at ~/.claude.json → /config mcp-dedupe clean (D-015)
  [INFO]  Code Knowledge Index: secret redaction not yet confirmed fixed on this ragtools
          version → audit existing projects: /projects audit <id> (D-032)
```

Plugin-behavior findings (CLAUDE.md rule / MCP dedupe) are tagged with the D-NNN decision they trace to, not an F-NNN.

**The `[INFO]` Code Knowledge Index row (`--full` only, new in v0.17.0):** computed from `state.redaction_fix_status` (`rules/state-detection.md`, derived from the already-resolved `state.version` — no extra probe). Emit this row whenever `redaction_fix_status != fixed` (i.e. `not-yet-fixed` or `unknown`), regardless of whether any project on the machine is in `code`/`general` mode — the affected indexing write path is general-purpose (D-032 point 4), so this is relevant to every project, including ones that have always been docs-only. **This row appears only in `--full`, not the default fast probe (Mode E)** — it is a one-time-per-deep-check awareness item, not a per-glance nag; the user runs `/doctor --full` deliberately, which is the right cadence for it. Do not promote it to Mode E.

### D.5 — Footer

```
next: <recommended-action>
```

One of:
- `service is healthy — nothing to do`
- `start the service: rag service start`
- `walk the playbook: /doctor --symptom F-NNN --fix`
- `scan the logs: /doctor --logs`
- `install the CLAUDE.md rule: /config claude-md install`
- `clean duplicate MCP registrations: /config mcp-dedupe clean`
- `fix multiple issues: /doctor --full --fix` (walks the top-confidence finding first)

---

## Mode C — Free-text symptom classification

Match the user's positional argument against the rubric below. Each row has a confidence level.

| F-ID | Match patterns (any) | Confidence |
|---|---|---|
| **F-001** | `permission denied.*ragtools.toml` / `projects disappear` / `Errno 13` + `ragtools.toml` | HIGH |
| **F-001** | `projects gone after restart` / `lost projects` (no other context) | MEDIUM |
| **F-002** | `MPS backend out of memory` / `MPS.*out of memory` | HIGH (note: pre-v2.4.2 only) |
| **F-002** | `apple metal` + `crash` / `oom` (no other context) | LOW |
| **F-003** | exact `is already accessed by another instance of Qdrant client` | **HIGH — strict matcher** |
| **F-003** | `qdrant.*locked` / `lock file` / `RuntimeError.*Qdrant` | HIGH |
| **F-004** | `watcher.*not running` / `watcher.*dead` / `watcher.*stopped` | HIGH |
| **F-005** | `service.*won't start` / `service.*not starting` / `Application startup failed` | HIGH |
| **F-005** | `rag service start.*nothing happens` / `rag.exe.*exits` | MEDIUM |
| **F-006** | exact `Startup sync skipped: no projects configured` | HIGH |
| **F-006** | `projects empty after restart` (and service is UP) | HIGH |
| **F-006** | `add a project but it's gone after restart` | MEDIUM |
| **F-007** | `indexing.*slow` / `indexing.*stuck` / `index.*hangs` / `not finishing` | HIGH |
| **F-008** | `port.*21420` + `(in use|already bound|EADDRINUSE)` | HIGH |
| **F-008** | `admin panel.*won't load` + service is reachable on a different port | MEDIUM |
| **F-009** | `MCP.*not connecting` / `claude code.*MCP.*fail` / `rag.*broken` | HIGH |
| **F-010** | `Collection NOT FOUND` + `service is up` (BOTH MUST HOLD) | **HIGH — and this is NOT a bug** |
| **P-RULE** | `claude doesn't use the MCP` / `claude says no info but data is there` / `why didn't claude search` | HIGH — plugin behavior |
| **P-RULE** | `CLAUDE.md rule missing` / `retrieval rule not installed` | HIGH — plugin behavior |
| **P-DEDUPE** | `duplicate MCP` / `two ragtools entries` / `mcp registered twice` | HIGH — plugin behavior |
| **P-DEDUPE** | `.claude.json has ragtools` + plugin installed | HIGH — plugin behavior |

### Disambiguation rules (binding)

1. **F-010 vs F-003.** If the user mentions "Collection NOT FOUND" AND `state.service_mode == UP`, classify as **F-010 (NOT a bug)**, not F-003. Explain the lock contention and recommend `/doctor` (which hits the HTTP API and doesn't see the lock).
2. **F-003 strict matcher.** Only classify as F-003 (HIGH) if the user pastes the exact substring, OR if `service_mode == DOWN` and the user is trying to start it. Vague "qdrant lock" is MEDIUM at most.
3. **F-002 is fixed in v2.4.2.** If `state.version >= 2.4.2` and the user pastes an MPS error, recommend filing an upstream issue rather than walking the (obsolete) playbook.
4. **F-006 vs F-001.** Both involve "projects gone". Pre-v2.4.1 → F-001. ≥ v2.4.1 → F-006.
5. **No match.** Do not guess. Print `could not classify symptom against F-001..F-012 or P-RULE/P-DEDUPE`, list the closest 2 candidates with confidence LOW, and recommend `/doctor --logs`.
6. **P-RULE and P-DEDUPE are plugin-behavior IDs, not ragtools F-IDs.** They do NOT walk a playbook — they route to a single `/config` subcommand.

Render the classification result in compact form:
```
classification: F-NNN (<HIGH|MEDIUM|LOW> confidence)
  evidence: <user phrase>
  see: references/known-failures.md#f-NNN
  fix: /doctor --symptom F-NNN --fix
```

If `--fix` was also passed, fall through to **Mode A** with the classified F-ID. Otherwise stop here — the user chooses whether to walk the playbook.

---

## Mode A — Walk a named playbook

Validate that `F-NNN` is in F-001..F-012. If not, print `unknown failure ID — see references/known-failures.md` and stop.

Run the matching playbook from `references/repair-playbooks.md` **one step at a time**: run the step, read its result, and branch on it (succeeded / failed / not applicable). `--fix` (or a playbook the user asked for) is the request to repair; do not stop for approval between steps. Report each step as it is done (command, result).

The 8 playbooks and their critical safety checks:

### P-svc — service will not start (F-005)

1. `tail -n 50 <log-path>` — look for `ERROR` / `Traceback`.
2. If `is already accessed by another instance` → re-classify as F-003 and switch to P-qdrant.
3. If model load error → reinstall recommended.
4. `rag service run` (foreground).
5. `rag doctor` to check the layer below.

No destructive steps.

### P-qdrant — qdrant already accessed (F-003)

1. **Stop the service:** `rag service stop`.
2. **Zombies:** `tasklist | findstr rag.exe` (Windows) / `ps aux | grep rag` (POSIX). Kill only `rag` processes left after the stop (`taskkill /PID <pid> /F` / `kill <pid>`); report each PID and its command line. If a match is not clearly a ragtools process, ask which to kill (genuine ambiguity).
3. **Stale PID file:** delete `%LOCALAPPDATA%\RAGTools\service.pid` if it names a process that no longer runs.
4. **Qdrant lock file:** **Safety check first:** re-run the tasklist probe; if any `rag` process still runs, do not delete the lock (deleting a live lock corrupts the index) and report why. Otherwise delete `%LOCALAPPDATA%\RAGTools\data\qdrant\.lock`.
5. `rag service start`, then `curl <base>/health`.

**Critical safety rule:** never suggest deleting the Qdrant **data directory** in this playbook. That is `/reset --data` territory.

### P-perm — add-project permission denied (F-001)

1. `rag version`. If pre-v2.4.1 → strongly recommend `/setup` (which walks the upgrade flow).
2. If ≥ v2.4.1 → unclassified; recommend `--logs`.
3. Workaround if the user cannot upgrade: stop the service, back up any existing `config.toml` to `.bak`, and write `%LOCALAPPDATA%\RAGTools\config.toml` with the project entries. Report the file written and the backup.
4. Verify: `curl /api/projects`.

### P-empty — projects empty after restart (F-006)

1. Confirm via API: `curl /api/projects` — should return `[]`.
2. Check log for `Startup sync skipped: no projects configured`.
3. Verify config exists at resolved path.
4. Compare contents — does it have `[[projects]]` sections?
5. **F-006a stale-CWD check:** look for stray `ragtools.toml` in `C:\Windows\System32\`, user home, install dir. If found: back up the canonical file to `.bak` (when it exists), move the stray file to the canonical path, and report both paths.
6. Restart and verify.

**Syncthing/cloud-sync warning:** if the resolved config path is inside a synced dir, warn loudly per `references/risks-and-constraints.md`.

### P-slow — indexing slow or stuck (F-007)

1. Check activity log via admin panel or `curl /api/activity`.
2. CPU usage of `rag.exe`. Sustained high CPU = working, not stuck (encoder is CPU-bound by design).
3. Large projects expect minutes. Patience.
4. Watcher too eager during edits: `rag watch . --debounce 5000`.
5. Truly hung (no CPU, no log progress) → escalate to `/reset --soft`.

Read-only.

### P-port — admin panel port collision (F-008)

1. Identify: `netstat -ano | findstr 21420` (Windows) / `lsof -i :21420` (POSIX).
2. Decide: kill conflicting process OR change rag port.
3. **Kill path:** kill the conflicting process when it is a stale ragtools process; if it is another application, ask whether to kill it or change the rag port (genuine choice).
4. **Port change path:** set `RAG_SERVICE_PORT=21421` or edit `config.toml` → `service_port`. Restart required.

### P-watcher — watcher not running (F-004)

1. `curl /api/watcher/status`.
2. If `running: false`, `curl -X POST /api/watcher/start`.
3. Check log for watcher errors. Auto-restart with exponential backoff is built into v2.4+.
4. Verify project paths exist.

No destructive steps.

### P-mcp — MCP not connecting (F-009)

1. Service running? `rag service status`. If it is down, the remedy depends on the ragtools build:
   - **With lazy MCP start (3.5.3+, taqat-techno/rag#46):** the MCP server connects whether or not the service is up, and a tool call answers `SERVICE_DOWN` — "The RAG service is not running at <host>:<port> … Start it with `rag service start` (or open RAG Tools), then retry — this session picks it up without a restart." Tell the user to start the service. **Do not** tell them to restart Claude Code, and **do not** suggest `rag index`.
   - **Through 3.5.2:** `rag serve` loads the model before it answers the handshake when the service is down, which can outlast Claude Code's connect timeout; the tools are then missing for the whole session. Start the service, then restart the session. A message "Knowledge base not initialized. Run `rag index`" on a managed or external engine means the same thing (the service is down), not a missing index.
2. Check `.mcp.json` — is `command` correct? Compare against `curl /api/mcp-config` (canonical source).
3. Claude Code logs: `~/.claude/logs/`.
4. Try direct launch: `rag serve` in a terminal — should block on stdio.
5. Verify stdio purity (no stray `print()` to stdout).

If `.mcp.json` needs rewriting: back it up to `.bak`, write the corrected file, and show the diff in the report.

**Note (v0.4.0):** this playbook no longer applies to plugin-level MCP wiring on rag-plugin v0.3.3+ — the plugin spawns `rag serve` directly from a flat-shape `.mcp.json` (see D-020). The playbook remains relevant for project-level or user-level `.mcp.json` wired manually by the user.

**Generic MCP-not-loading problems → defer to env-doctor.** P-mcp covers only the *ragtools-specific* slice: is `rag serve` reachable, does the canonical `.mcp.json` match `curl /api/mcp-config`, is stdio pure. For *generic* "an MCP server won't load" symptoms that are not ragtools-specific — the user's own dotfile (e.g. `~/.claude.json`) being the real config location rather than a plugin file, concurrent-session config clobber where two Claude Code windows overwrite each other's MCP block, or the general spawn/version diagnosis ladder (binary on PATH → spawns standalone → speaks the protocol → version compatible) — point the user at the **env-doctor** plugin's `env-doctor` skill / `/env-doctor` command, which is the canonical home for generic environment and MCP-wiring diagnosis. Do not re-run that generic ladder here; keep the ragtools-specific checks above and hand off the generic part.

## Final state check

After the playbook completes (or a step fails and cannot be repaired), re-run **Step 0 — state detection** and print the new mode banner. Compare with the starting banner — did anything change? If the symptom is gone, congratulate briefly. If it persists, recommend `--logs`.

---

## Mode B — Log scanner

### B.1 — Preferred path: MCP `tail_logs` (v0.5.0+)

When `mcp__plugin_rag_ragtools__tail_logs` is granted (debug tool, filesystem fallback — **works in degraded mode** too):

```
mcp__plugin_rag_ragtools__tail_logs(source="service", limit=200)
→ envelope; data is:
    {
      "source": "service",
      "path":   "C:\\...\\data\\logs\\service.log",
      "lines":  ["2026-04-18 14:59:15,361 INFO ...", ...],
      "truncated": true,
      "total_lines_in_file": 1234
    }
```

The whitelist is enforced server-side: `service`, `watcher`, `launcher`, `watchdog`, `supervisor`, `tray`. Any other value returns `error_code: INVALID_ARG` with the allowed list in `hint`.

Feed `lines` into the `rag-log-scanner` Haiku agent exactly as before — the agent's job is classification, not I/O. No change to the agent's prompt or contract.

### B.2 — Fallback: filesystem read (when tool not granted or MCP failed)

Resolve the log path from the state object (`${CLAUDE_PLUGIN_ROOT}/rules/state-detection.md` Step 5). Invoke the `rag-log-scanner` Haiku agent (defined in `agents/rag-log-scanner.md`) with the log path and a 200-line budget, same as pre-v0.5.0 behavior.

Print info line:
```
[info] MCP tail_logs not granted — reading log file directly.
Enable: admin panel → MCP Tool Access → toggle tail_logs → Save → restart Claude Code.
```

### B.3 — Activity supplement (if granted)

When `mcp__plugin_rag_ragtools__recent_activity` is granted, also fetch:

```
mcp__plugin_rag_ragtools__recent_activity(limit=50, level="error")
→ events with level=error from the admin activity log
```

Merge into the findings block below. Source strings starting with `mcp:<sid>` indicate agent-initiated actions from a specific Claude Code session — useful for multi-window correlation.

### B.4 — Scanner invocation

The agent returns JSON:
```json
{"findings": [{"failure_id": "F-003", "line": 1421, "evidence": "Storage folder data/qdrant is already accessed by another instance of Qdrant client", "confidence": "high"}]}
```

Sort findings by confidence DESC then line number DESC (most recent first). Fold them into the findings block:

```
findings (from service.log, last 200 lines):
  [F-003 HIGH] line 1421: Storage folder data/qdrant is already accessed by another instance of Qdrant client
```

Cap at 10 findings in compact mode.

If `--fix` was also passed and there is exactly one HIGH-confidence finding, fall through to **Mode A** with that F-ID. If there are multiple HIGH findings, list them and ask which to walk first. If there are zero HIGH findings, print the list and recommend free-text symptom mode.

---

## Repair discipline (binding)

`--fix` is the user's request to repair. Run each step, then report it (command, result). Back up before overwriting.

| Action class | How |
|---|---|
| Kill a process | Only a stale `rag` process; report the PID and command line. Ask only when it is unclear which process is meant |
| Delete a file (PID, lock, stray config) | Run the safety check the playbook names (no live `rag` process for `.lock`); report the path |
| Move a file (stale config rescue) | Back up the target to `.bak` first; report both paths |
| Stop / start the service | Run it; report the new `/health` state |
| Modify `config.toml` directly | Only in the F-001 workaround; prefer the HTTP API otherwise. Back up first |
| Delete Qdrant data directory / entire RAGTools dir | Out of scope for `/doctor`: that is `/reset --data` / `--nuclear`. Run `/reset` when the user asks for it |
| Modify `.mcp.json` | Back up, write, show the diff in the report |

**No silent destructive actions.** Every kill/delete/move appears in the report.

## Failure handling

| Situation | Behavior |
|---|---|
| `state.install_mode == not-installed` | One-line refusal + pointer at `/setup`. Stop. |
| `rag doctor` not found when `--full` was asked | Print `not-installed` banner, recommend `/setup`. |
| `rag doctor` returns non-zero with no parseable output (`--full`) | Print raw output truncated to 30 lines, tag `[UNCLASSIFIED]`, recommend `--logs`. |
| Free-text symptom matches no rules (Mode C) | Print "could not classify", list closest LOW candidates, recommend `--logs`. |
| `--symptom F-NNN` invalid | Print "unknown failure ID", stop. |
| `--logs` finds zero matches | "no known failure patterns in last 200 lines"; ask for free-text. |
| `--fix` with zero HIGH-confidence findings | Nothing safe to repair yet — recommend `--logs` or free-text. |
| `--fix` with multiple HIGH findings | List them, ask which to walk first. |
| Service goes DOWN mid-walk | Re-run Step 0; if still down, offer `rag service start`. |

## Boundary reminders

- **Do NOT call `search_knowledge_base`, `search_project_context`, or `find_definition`** — content/discovery tools stay Claude-direct, never plugin-called (D-001, D-032 §1a). The ops/debug tools used throughout this command (`index_status`, `system_health`, `crash_history`, `tail_logs`, etc.) are fine — D-022 covers those.
- **Do NOT call `set_project_mode` from this command.** `/doctor` diagnoses; a mode change belongs to `/projects` and follows `rules/mcp-envelope.md` §7.5. (D-033)
- **Do NOT edit `config.toml`** except in the F-001 workaround flow (back up first).
- **Do NOT delete the Qdrant data directory from `/doctor`.** Only `.lock`, and only with no live `rag` process.
- **Do NOT confuse F-010 with F-003.** Always check service mode.
- **Report every destructive step.** Every kill/delete/move appears in the report with its path or PID.
- **Do NOT re-implement state detection.** Reference `rules/state-detection.md`.
- **Compact by default** per D-008.

## See also

- `/setup` — install / upgrade / verify
- `/projects` — project CRUD via HTTP API
- `/reset` — destructive reset with three escalation levels
- `/config` — plugin-layer config: telemetry, claude-md rule, mcp-dedupe, hook-observability
- `rules/state-detection.md` — canonical state-detection recipe; owns `redaction_fix_status` (D-032)
- `docs/decisions.md` D-032 — why the Code Knowledge Index `[INFO]` finding exists and how it's retired
- `references/known-failures.md` — F-001..F-012 catalog
- `references/repair-playbooks.md` — full playbook source
- `references/logs-and-diagnostics.md` — log substring catalog
- `references/risks-and-constraints.md` — Qdrant lock invariant, Syncthing risk
- `agents/rag-log-scanner.md` — Haiku log-scanner agent invoked by `--logs`
