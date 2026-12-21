---
description: Smart ragtools install/upgrade/verify. Detects state and branches — installs when missing, starts the service + verifies when down.
argument-hint: "[--project <path>] [--upgrade] [--verify]"
allowed-tools: Bash(curl:*), Bash(rag:*), Bash(./rag:*), Bash(where rag:*), Bash(which rag:*), Bash(test:*), Bash(printenv:*), Bash(echo:*), Bash(uname:*), Bash(ver:*), Bash(arch:*), Bash(mkdir:*), Bash(tar:*), Bash(xattr:*), Bash(chmod:*), Bash(cmd:*), Bash(powershell:*), Bash(start:*), Bash(git:*), Bash(pip:*), Bash(python:*), Bash(python3:*), Bash(py:*), Bash(sleep:*), Read, Write, Edit
disable-model-invocation: false
---

# /setup

Smart state-aware entry point for "get ragtools working." One command handles install, start-service, upgrade, and idempotent post-install verification. Branches on the detected state — the user does not need to know which sub-flow they are in.

## Behavior by state (routing table)

| Detected state | What /setup does |
|---|---|
| **not-installed** | **Branch A — Install.** Detect platform, download the right release asset, run or extract it, re-probe state, fall through to Branch D (verify). |
| **installed, service DOWN** | **Branch B — Start the service.** Run `rag service start`, wait, re-probe, fall through to Branch D. |
| **installed, service STARTING** | Wait ~10 s, re-probe once more. If still starting, report it and continue with Branch D's offline checks. |
| **installed, service BROKEN** | Report it and run `/doctor --full --fix`. |
| **installed, service UP, old version** | **Branch C — Upgrade.** Show version diff + changelog highlights. With `--upgrade` (or when the user asked to upgrade) run the in-place upgrade; on a bare `/setup` report that an upgrade is available and continue to Branch D. |
| **installed, service UP, current version** | **Branch D — Verify + summary.** Idempotent checks: MCP wiring, CLAUDE.md rule, dedupe. Fix any gaps inline. Print post-install summary. |
| **--upgrade flag** | Forces Branch C regardless of detected version (useful for testing or forced re-check against GitHub). |
| **--verify flag** | Forces Branch D regardless of state (idempotent re-check of plugin-layer wiring). |

## Step 0 — State detection

Follow `${CLAUDE_PLUGIN_ROOT}/rules/state-detection.md`. Produce the `state` object, print the 6-line mode banner.

Then dispatch:

```
if state.install_mode == not-installed:
    → Branch A
elif state.service_mode == BROKEN:
    → report, run /doctor --full --fix
elif state.service_mode in (DOWN, STARTING):
    → Branch B
elif --upgrade flag:
    → Branch C (forced)
else:
    → compare state.version to latest_version (fetch via Step C.0)
    → if installed < latest: report the upgrade (C.2), then Branch D
      (run C.4 first when the user asked to upgrade)
    → else: Branch D
```

---

## BRANCH A — Install (not-installed)

**Upstream product:** the ragtools application lives at **[`github.com/taqat-techno/rag`](https://github.com/taqat-techno/rag)**. All installers are published to that repo's Releases page. `/setup` on a machine without ragtools is the request to install it: download the asset for the platform from the release's `assets[].browser_download_url` (C.0 shows how to read the release), run or extract it, and report each step. (The earlier URL-only rule is superseded by D-039 in `docs/decisions.md`.)

Three packaged platforms + one universal source-install path:

| # | Path | Platforms | Artifact |
|---|---|---|---|
| **A.2** | Windows installer | Windows 10/11 x64 | `RAGTools-Setup-{version}.exe` |
| **A.3** | macOS tarball | macOS 14+ Apple Silicon | `RAGTools-{version}-macos-arm64.tar.gz` |
| **A.4** | Linux tarball | Linux arm64 (v2.5.1+) | `RAGTools-{version}-linux-arm64.tar.gz` |
| **A.5** | Source install (universal fallback) | **Any platform** — Windows, macOS Intel, Linux x86_64, anything else | `git clone` + `pip install -e ".[dev]"` |

### A.1 — Detect platform and arch

```bash
uname -sm 2>/dev/null || ver
```

| Platform / arch | Action |
|---|---|
| Windows x64 | → **A.2** (packaged installer) |
| Windows on ARM | → **A.5** (source install — no packaged ARM-Windows artifact) |
| macOS arm64 (Apple Silicon) | → **A.3** (packaged tarball) |
| macOS x86_64 (Intel) | **No packaged Intel build (G-004).** Offer → **A.5** (source install) as the only viable path. |
| Linux arm64 (aarch64) | → **A.4** (packaged tarball, v2.5.1+) |
| Linux x86_64 | **No packaged x86_64 Linux artifact yet (G-001).** Offer → **A.5** (source install). |
| Unknown | Print platform + arch and ask which path to use (genuine ambiguity). |

On any path, the user can always choose **A.5 (source install)** instead of the packaged path — it's listed as a universal fallback for "I want dev mode" or "packaged install isn't working".

### A.2 — Windows installer flow

1. **Download** `RAGTools-Setup-{latest}.exe` from the latest release (`https://github.com/taqat-techno/rag/releases/latest`) into the user's Downloads folder: `curl -L --fail -o "<downloads>/RAGTools-Setup-<latest>.exe" <asset url>`. Report the size (~488 MB).
2. **Launch it:** `cmd //c start "" "<downloads>/RAGTools-Setup-<latest>.exe"`. It is a GUI installer: SmartScreen will warn (G-005 — no code signing) and the user clicks through it. Tell the user the recommended options: ☑ Add to PATH, ☑ Start service after install, ☑ Add to Windows Startup.
3. Poll for completion: re-probe `where rag` and `/health` every 10 s (cap 10 min); ~5–10 s first-run encoder load after the service starts.
4. Re-run state detection (Step 0). Fall through to **Branch D** (verify).

### A.3 — macOS tarball flow (Apple Silicon)

1. **Download** `RAGTools-{latest}-macos-arm64.tar.gz` from `https://github.com/taqat-techno/rag/releases/latest` with `curl -L --fail -o`.
2. **Risk notes for the report:** ~423 MB, Gatekeeper blocks on first launch until `xattr -cr rag/` clears the quarantine (G-005 — no code signing yet), no `.app` / `.dmg` bundle, no LaunchAgent (G-002 — manual `rag service start` each session).
3. **Run:**
   ```bash
   tar -xzf RAGTools-{version}-macos-arm64.tar.gz
   xattr -cr rag/
   cd rag
   ./rag version
   ./rag service start
   ```
4. **Add to PATH**: append the extracted `rag/` directory to `PATH` in `~/.zshrc` (or `~/.bash_profile`) so the plugin's `.mcp.json` can spawn `rag serve` on session start. Report the line added.
5. Re-run state detection, fall through to **Branch D**.

### A.4 — Linux tarball flow (ARM64) — v2.5.1+

**New in ragtools v2.5.1.** Follows the same replaceable-app vs persistent-user-data model as macOS. Linux x86_64 (Intel/AMD) is still unreleased — those users fall through to A.5.

1. **Download** `RAGTools-{latest}-linux-arm64.tar.gz` from `https://github.com/taqat-techno/rag/releases/latest` with `curl -L --fail -o`.
2. **Risk notes for the report:** similar size to the macOS tarball, no systemd unit yet (equivalent to G-002 on macOS — manual `rag service start` each session), no `.deb` / `.rpm` packaging yet.
3. **Run:**
   ```bash
   tar -xzf RAGTools-{version}-linux-arm64.tar.gz
   cd rag
   chmod +x rag
   ./rag version
   ./rag service start
   ```
4. **Add to PATH**: append the extracted `rag/` directory to `PATH` in `~/.bashrc` or equivalent. Report the line added.
5. **Verify data path:** Linux packaged install uses `$XDG_DATA_HOME/RAGTools/` (default `~/.local/share/RAGTools/`), not dev-mode's `./data/`.
6. Re-run state detection, fall through to **Branch D**.

### A.5 — Source install (universal fallback) — any platform

**When to use this path:**
- Your platform is not covered by A.2–A.4 (macOS Intel, Windows ARM, Linux x86_64, anything exotic).
- You want dev mode — config at `./ragtools.toml`, data at `./data/`, runnable from the checkout.
- Packaged install isn't working and you want to verify the upstream behavior directly.
- You intend to contribute upstream to `github.com/taqat-techno/rag`.

**Prerequisites:** Python ≥ 3.10 (3.12 tested in CI), Git, pip.

**Procedure:**
```bash
# 1. Clone the upstream repo
git clone https://github.com/taqat-techno/rag.git
cd rag

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # macOS / Linux / Git Bash on Windows
# or on Windows CMD:  .venv\Scripts\activate.bat
# or on Windows PowerShell:  .venv\Scripts\Activate.ps1

# 3. Install in editable mode with dev extras
pip install -e ".[dev]"

# 4. Verify the install
rag version
rag doctor

# 5. Start the service
rag service start
```

**Important dev-mode differences from packaged installs:**
- Config lives at `./ragtools.toml` (CWD-relative), NOT `%LOCALAPPDATA%\RAGTools\` / `~/Library/Application Support/RAGTools/` / `~/.local/share/RAGTools/`.
- Data at `./data/`, NOT the platform-absolute `{userdata}\data\` path.
- No auto-startup on login. The `is_packaged()` guard in `run.py` intentionally skips Startup-task registration in dev mode (see ragtools `docs/RELEASE_LIFECYCLE.md` invariant 3).
- `rag` is on PATH **only inside the activated venv** — outside, the command is unavailable. Claude Code's MCP will call `rag serve`, so activate the venv before starting Claude Code, OR point `.mcp.json` at the absolute venv path (see `/setup` Branch D).

Run the steps above, then re-run state detection and fall through to **Branch D**.

---

## BRANCH B — Start the service (installed, service DOWN)

The simplest branch. Binary is present, service is not running.

1. Print: `ragtools is installed at <binary_path> but the service is not running.`
2. Run `rag service start`.
3. Wait 5–10s for encoder to load.
4. Re-probe `/health`. If DOWN → route to `/doctor --symptom F-005 --fix` and stop.
5. If UP → fall through to **Branch D**.

---

## BRANCH C — Upgrade (installed, service UP, version < latest — or --upgrade forced)

This branch uses the in-place upgrade flow and D-008 compact output.

### C.0 — Fetch latest release from GitHub

```bash
curl --max-time 5 -s -L \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/taqat-techno/rag/releases/latest
```

Parse the response. Extract:
- `tag_name` (strip leading `v`)
- `name`
- `published_at`
- `body` (changelog)
- `assets[].name` and `assets[].browser_download_url`

Failure modes:
- API unreachable → print error, link to releases page, stop.
- No `tag_name` in response → print error, link to releases page, stop.
- Rate-limited (403) → suggest retrying later.

Record `state.latest_version`.

### C.1 — Compare versions

| Case | Action |
|---|---|
| `installed > latest` | Print `you are on a dev build (v<installed> > v<latest>). no upgrade needed.` Fall through to Branch D. |
| `installed == latest` | Print `up to date: ragtools v<installed>.` Fall through to Branch D. |
| `installed < latest` | Continue to C.2. |

### C.2 — Present the upgrade summary (compact, ≤ 12 lines)

```
ragtools v<installed> → v<latest>
released: <published_at> (<N> days ago)

highlights:
  • <line 1 from changelog>
  • <line 2 from changelog>
  • <line 3 from changelog>

[pre-v2.4.1 warning if applicable]

installer for your platform: <download URL from assets[]>
```

**Changelog highlights:** first 3 bullet points or first 3 non-empty lines after `## Changes` / `## What's Changed` / `### Highlights`. Cap each at ~80 chars. Empty body → `(no changelog provided — see GitHub release page)`.

**Installer asset selection:**

| Install mode | Match pattern |
|---|---|
| `packaged-windows` | `RAGTools-Setup-*.exe` |
| `packaged-macos` | `RAGTools-*-macos-arm64.tar.gz` |
| `dev-mode` | skip — recommend `git pull && pip install -e .` |

**Pre-v2.4.1 warning (strong):**
```
⚠ pre-v2.4.1 detected. config writes can land in the wrong path and cause
projects to disappear after restart (F-001). upgrade is strongly recommended.
```

### C.3 — Decide

- `--upgrade` passed, or the user asked to upgrade → C.4.
- Bare `/setup` → the summary above is the report; continue to Branch D. The next line of the report says `run /setup --upgrade to install v<latest>`.

### C.4 — Run the in-place upgrade

**Windows (packaged):**
1. The installer handles the in-place upgrade: it stops the service, replaces files, reinstalls the startup task and restarts the service. Data and config are preserved.
2. Download and launch the asset as in A.2 steps 1–2; poll `rag version` until it reports v<latest> (cap 10 min).
3. Re-run state detection. Check the new version is detected. Fall through to Branch D.

**macOS (packaged):**
1. Platform caveats for the report (G-005, G-002): no signing, manual `tar -xzf`, no LaunchAgent.
2. Download the tarball (as in A.3 step 1), then run:
   ```bash
   ./rag service stop
   tar -xzf RAGTools-<latest>-macos-arm64.tar.gz
   xattr -cr rag/
   # move/replace the old install (preserves ~/Library/Application Support/RAGTools/data and config.toml)
   cd rag
   ./rag service start
   ```
3. Re-run state detection, fall through to Branch D.

**Dev mode:**
1. Run:
   ```bash
   rag service stop
   git pull
   pip install -e ".[dev]"
   rag service start
   ```
2. Re-run state detection, fall through to Branch D.

---

## BRANCH D — Verify and summary (installed, service UP, current version)

This branch is the **default end state** for all other branches. It is also what the user gets when they type `/setup` on an already-healthy install. Branch D is **idempotent** — running it multiple times on a healthy install is a no-op that prints a green summary.

### D.1 — Read the canonical MCP config

**CRITICAL:** never hand-construct `.mcp.json`. Read it from the running service. `<base>` here and in D.4 is the URL printed by `python "${CLAUDE_PLUGIN_ROOT}/scripts/service_discover.py" --base-url`; never assume a port (`rules/service-discovery.md`):

```bash
curl --max-time 2 -s <base>/api/mcp-config
```

This endpoint computes paths dynamically via `sys.frozen` detection. See `references/mcp-wiring.md` and D-020.

If the endpoint returns nothing parseable, route to `/doctor` and stop.

### D.2 — Plugin-layer MCP wiring check

Run `/config mcp-dedupe status` internally. Expected outcome on a healthy v0.3.3+ install:
- `OK — 1 (plugin-level, canonical, schema OK)` — nothing to do.
- `WARN — <N+1> (plugin-level + <N> duplicates)` → run `/config mcp-dedupe clean` (it backs up each file first) and report what it removed.
- `ERROR` → surface the error and route to `/doctor --full`.

If the user has a non-default wiring need (project-level or user-level `.mcp.json`), ask:

```
I can write a project/user-level .mcp.json:
  1. Project-level at <cwd>/.mcp.json (team-shared, wrapped shape)
  2. User-level at ~/.claude/.mcp.json (global, wrapped shape)
  3. Skip — the plugin-level .mcp.json is already in place (recommended)

Which? (1 / 2 / 3)
```

If 1 or 2, use the config from D.1 (wrapped shape at these scopes per D-019). If 3 (default), skip.

### D.3 — CLAUDE.md retrieval rule check

Run `/config claude-md status` internally.
- `INSTALLED v<N>` matching bundled version → nothing to do.
- `NOT INSTALLED` → run `/config claude-md install` and report the diff summary and the backup path (`/config claude-md remove` undoes it).
- `OUTDATED v<OLD>` → run `/config claude-md install` (upgrade in place) and report the diff summary.
- `TARGET MISSING` (`~/.claude/CLAUDE.md` does not exist) → print warning, recommend creating the target file.

Remind the user: the rule takes effect in the **next** Claude Code session (current session already loaded `~/.claude/CLAUDE.md` at startup).

### D.4 — Add first project (only if `--project <path>` was passed or projects list is empty on a fresh install)

Probe: `curl <base>/api/projects`. If empty and the user is in the first-install flow (came from Branch A), ask for a project path.

Validate: `test -d "<path>"`. POST:

```bash
curl --max-time 5 -s -X POST <base>/api/projects \
  -H "Content-Type: application/json" \
  -d '{"name": "<basename>", "path": "<path>"}'
```

**Never** edit `config.toml` directly (D-002, F-001). Poll `/api/status` for `chunks` to start increasing; cap wait at 30s and route longer indexing to `/doctor`.

Skip this step entirely if the user is re-running `/setup --verify` on an already-populated install — do not ask for a new project.

### D.5 — Smoke test hint

The plugin does not call `search_knowledge_base` itself (D-001). Instead, print:

> "Setup complete. Try a search from Claude Code in a new session by asking:
> > Search my knowledge base for [a topic from your project].
> Claude will call the `search_knowledge_base` MCP tool directly. If no results, run `/doctor`."

### D.6 — Final summary banner

Re-run state detection and print:

```
setup complete.
  service: UP (v<installed>)
  mcp: wired (plugin-level, canonical)
  claude.md rule: INSTALLED v<N>
  projects: <count>
  next: try a search from Claude Code in a new session.
```

Reflect any skipped or warned sub-steps:

```
setup complete.
  service: UP (v<installed>)
  mcp: wired (plugin-level, canonical)
  claude.md rule: SKIPPED — run /config claude-md install later
  projects: 1
  warning: Claude may not use the MCP for domain questions until the rule is installed.
```

---

## Failure handling

| Situation | Behavior |
|---|---|
| Binary not found and platform unknown | Stop after A.1 with "I can't tell what platform you're on" |
| Intel macOS detected | No packaged Intel build (G-004): use A.5 (source install). Do not pretend arm64 will work. |
| Linux x86_64 detected | No packaged x86_64 build (G-001): use A.5 (source install). |
| GitHub API unreachable (C.0) | Print error, link to releases page manually, skip to Branch D if possible. |
| GitHub API rate-limited (403) | Print error with rate-limit note, suggest retrying later. |
| No installer asset for platform | Link to releases page manually. |
| Service goes DOWN mid-setup | Re-run Step 0; if still down, route to Branch B. |
| `/api/mcp-config` returns 500 or empty | Route to `/doctor`. |
| `.mcp.json` exists with a different ragtools entry | Back it up, overwrite it with the D.1 config, show the diff in the report. |
| `POST /api/projects` returns 400 (duplicate path) | Tell user project is already added; show `/api/projects` output. |
| `POST /api/projects` returns 500 | Route to `/doctor --logs`. |
| User wants to skip MCP wiring (D.2 option 3) | Skip to D.3. |
| User wants to skip project add | Skip to D.5 with a note that search returns nothing until a project is added. |

## Boundary reminders

- **Download only from the official release** (`github.com/taqat-techno/rag/releases`), and only when the user asked to install or upgrade.
- **Do NOT hand-construct `.mcp.json`.** Always read from `/api/mcp-config`. (D-020, `references/mcp-wiring.md`)
- **Do NOT write `config.toml` directly.** Use `POST /api/projects`. (D-002, F-001)
- **Do NOT call `search_knowledge_base`** — explain how the user calls it from Claude Code instead. (D-001)
- **Do NOT promise** macOS LaunchAgent (G-002), WinGet install (G-003), Intel Macs (G-004), Linux installer (G-001), code signing (G-005).
- **Do NOT skip the pre-v2.4.1 warning.** F-001 is data-loss-tier.
- **Do NOT re-implement state detection.** Reference `rules/state-detection.md`.

## See also

- `/doctor` — smart diagnose+status+repair
- `/projects` — project CRUD via HTTP API
- `/reset` — destructive reset with three escalation levels
- `/config` — plugin-layer config
- `rules/state-detection.md` — canonical state-detection recipe
- `references/setup-walkthrough.md` — long-form install companion
- `references/install.md` — install sources, prerequisites, dev install
- `references/mcp-wiring.md` — MCP architecture and registration scopes
- `references/upgrade-paths.md` — in-place vs portable vs source upgrade
- `references/known-failures.md#f-001` — the v2.4.1 data-loss bug behind the pre-v2.4.1 warning
- `references/gaps.md` — G-001..G-010 unverified/unimplemented items
