---
title: Upgrade Paths — In-Place, Portable, Source
topic: upgrade
relates-to: [install, recovery-and-reset, versioning, known-failures, gaps]
source-sections: [§16, §17]
---

# Upgrade Paths

ragtools supports three upgrade modes, one per install mode. The right mode is determined by **how the user installed in the first place** — not a free choice at upgrade time.

## Decision table

| Install mode | Upgrade mode | Reference command |
|---|---|---|
| Packaged Windows (installer) | **In-place** | Re-run the new `RAGTools-Setup-<latest>.exe` |
| Packaged Windows (portable zip) | **Portable replace** | Manual unpack + carry config |
| Packaged macOS (tarball) | **Tarball replace** | Manual unpack + Gatekeeper |
| Dev mode (source install) | **Source pull** | `git pull && pip install -e ".[dev]"` |
| Linux dev install | **Source pull** | Same as above |

## In-place upgrade (Windows installer)

This is the **recommended path** for end users. The installer is designed for in-place upgrade and handles everything safely:

1. **Stops** the running service
2. **Removes** the Windows Startup folder task
3. **Overwrites** files in the install directory (`%LOCALAPPDATA%\Programs\RAGTools\`)
4. **Reinstalls** the Startup folder task
5. **Starts** the service

**Before re-running the installer, reap orphaned children — not just the named service.** `rag service stop` force-kills the service but does **not** reap the managed `qdrant.exe` it spawned. That orphan keeps running from the install directory holding `bin\qdrant.exe` open, Inno Setup cannot replace a locked file, and the run reports *"some files were skipped — restart Windows and re-run"*. A follow-up run can then abort with `_internal` half-deleted, leaving `python312.dll` missing and the product unable to start at all.

- **Enumerate every process whose image path is inside `%LOCALAPPDATA%\Programs\RAGTools\`** and stop it — the app's named service is only one of them. A supervisor that force-kills its parent while leaving grandchildren alive turns a clean reinstall into a corrupted one.
- **A reboot does not fix this.** Rebooting only helps if the holder is restarted at logon; an orphan spawned *after* logon survives every reboot cycle identically. When the installer blames "a process from the previous version", believe the mechanism, not the suggested remedy.
- **If files were already skipped**, re-run the installer with `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS` — `/CLOSEAPPLICATIONS` closes the locking process and the install completes.

**What's preserved automatically:**
- `%LOCALAPPDATA%\RAGTools\config.toml` (project list and settings)
- `%LOCALAPPDATA%\RAGTools\data\` (Qdrant index, state DB)
- `%LOCALAPPDATA%\RAGTools\logs\` (service logs)

**What changes:**
- `%LOCALAPPDATA%\Programs\RAGTools\rag.exe` and bundled runtime
- `%LOCALAPPDATA%\Programs\RAGTools\model_cache\` (rare — only on model version bumps)
- `%LOCALAPPDATA%\Programs\RAGTools\launch.vbs`

**The user does:** download `RAGTools-Setup-<latest>.exe` from the GitHub releases page and double-click. That's it. The installer handles the rest.

**SmartScreen friction (G-005):** no code signing yet. Click "More info" → "Run anyway" on first launch.

**Verification after upgrade:**
```bash
rag version       # should show new version
curl http://127.0.0.1:21420/health
curl http://127.0.0.1:21420/api/projects
```

If anything is wrong, route to `/doctor`.

## Portable replace (Windows zip)

The portable zip does not have an installer, so in-place upgrade is manual:

1. **Stop the service:**
   ```cmd
   rag.exe service stop
   ```

2. **Note the location** of the existing portable install (e.g., `C:\Tools\RAGTools\`).

3. **Note where config and data live** for the portable install. By default, portable mode still uses `%LOCALAPPDATA%\RAGTools\` for user state, **not** the install directory. If the user explicitly set `RAG_DATA_DIR` or `RAG_CONFIG_PATH` to point inside the portable install dir, those need to be backed up first.

4. **Download the new portable zip** from the GitHub releases page.

5. **Replace the install directory:**
   - Back up the old install dir if you want a rollback option
   - Extract the new zip to the same path

6. **Start the service:**
   ```cmd
   rag.exe service start
   ```

7. **Verify** with the post-install checklist.

**Note:** the portable zip does not register the Windows Startup folder auto-start. If you previously added it manually, you may need to update the path in your VBScript launcher.

## Tarball replace (macOS arm64)

Same shape as the portable zip, with two extra steps for Gatekeeper:

1. **Stop the existing service:**
   ```bash
   ./rag service stop
   ```

2. **Download the new tarball** from the GitHub releases page (`curl -L --fail -o`; `/setup --upgrade` does this).

3. **Extract:**
   ```bash
   tar -xzf RAGTools-<latest>-macos-arm64.tar.gz
   ```

4. **Clear Gatekeeper quarantine** (required every time, no signing per G-005):
   ```bash
   xattr -cr rag/
   ```

5. **Replace the old install directory.** User state lives at `~/Library/Application Support/RAGTools/`, **not** inside the install directory, so it survives the replace.

6. **Start the service:**
   ```bash
   cd rag
   ./rag service start
   ```

7. **Verify.**

**macOS-specific limitations during upgrade:**
- No `.app` bundle, so no double-click upgrade UX
- No `.dmg`, so no drag-and-drop replace
- No LaunchAgent (G-002), so the user must restart the service manually after upgrade — there's no auto-start to handle it

## Source pull (dev mode)

For users who installed via `pip install -e ".[dev]"`:

1. **Stop the service:**
   ```bash
   rag service stop
   ```

2. **Pull the latest source:**
   ```bash
   cd /path/to/rag
   git pull
   ```

3. **Reinstall (in case dependencies changed):**
   ```bash
   # Activate the venv first if not already active
   pip install -e ".[dev]"
   ```

4. **Start the service:**
   ```bash
   rag service start
   ```

5. **Verify.**

**Important:** dev mode uses CWD-relative paths (`./ragtools.toml` and `./data/`), so the upgrade must be run from the same directory as the original install. Running `git pull` from a different directory will break references.

## What can go wrong during upgrade

| Symptom | Likely cause | Fix |
|---|---|---|
| Installer reports "some files were skipped — restart Windows and re-run" | An orphaned managed `qdrant.exe` is still running from the install dir and holding a file open; a reboot cannot clear an orphan spawned after logon | Kill every process whose image path is inside the install dir, then re-run with `/CLOSEAPPLICATIONS` — see the pre-upgrade note under "In-place upgrade" |
| Service won't start after upgrade, `python312.dll` missing | A skipped-files install was re-run and aborted with `_internal` half-deleted | Re-run the installer with `/CLOSEAPPLICATIONS` after clearing the locking process; if `_internal` is still incomplete, uninstall + reinstall via `recovery-and-reset.md#reinstall-from-scratch` (back the data root up first) |
| Service won't start after upgrade | Bundle corruption from incomplete download | Re-download installer; verify SHA if available |
| `rag version` shows old version | Old binary still on PATH | Restart shell or check PATH order |
| Crash-loop after upgrade with `ImportError: <pkg>>=X is required ... but found <pkg>==<older>` | Install-over-install left a stale `<pkg>-<old>.dist-info` beside the new one; `importlib.metadata` reads the first name match (F-013) | `known-failures.md` F-013 — compare `.dist-info` against the module on disk, count duplicate dist-info siblings, clean reinstall if several packages are layered |
| Projects empty after upgrade | Config landed in wrong place (pre-v2.4.1 bug, F-001) | This should not happen post-upgrade. If it does, route to `/doctor` and `repair-playbooks.md#projects-empty-after-restart` |
| `rag doctor` reports `Collection NOT FOUND` | Expected if service is up (F-010) — not a bug | Ignore |
| Watcher not running after upgrade | Auto-restart budget exhausted from the upgrade interruption | `curl -X POST http://127.0.0.1:21420/api/watcher/start` |
| MCP server fails to connect from Claude Code | `.mcp.json` may need refresh if binary path changed | Re-run `/setup` step C.1 to read fresh `/api/mcp-config` |

## Pre-v2.4.1 mandatory upgrade

If the user is on **any version below 2.4.1**, upgrading is **not optional**. The v2.4.1 fix addresses a data-loss-tier bug (F-001) in the config write path. Running on pre-v2.4.1:
- Adding a project from the admin panel can fail with `[Errno 13] Permission denied: 'ragtools.toml'`
- Even if the add appears to succeed, the next service restart can delete "orphaned" data
- `/reset` is **blocked** by `/reset` Step 2 on pre-v2.4.1 because a reset on a buggy version can lose more data than intended

The plugin's `/setup --upgrade` command surfaces a strong warning when pre-v2.4.1 is detected. The plugin's `/reset` command refuses entirely. Both behaviors trace back to F-001 and the v2.4.1 incident history.

## What `/setup --upgrade` does for you

The `/setup --upgrade` slash command:
- Detects the installed version via `rag version`
- Fetches the latest release from `https://api.github.com/repos/taqat-techno/rag/releases/latest`
- Compares versions
- Picks the right upgrade mode based on the detected install mode
- Walks the user through the chosen mode
- Verifies post-upgrade state

The command downloads the installer artifact from the official release only when the user asked to upgrade (`/setup --upgrade`, or "upgrade ragtools"); a bare `/setup` reports that an upgrade is available. (URL-only until rag-plugin 0.23.0; superseded by D-039.)

## See also

- `install.md` — initial install procedures (the same artifacts are used for upgrade)
- `recovery-and-reset.md#upgrade-without-losing-data` — upstream description of the in-place upgrade flow
- `versioning.md` — semver scheme, breaking-change history
- `known-failures.md#f-001` — the v2.4.1 data-loss bug
- `gaps.md` — G-005 (no signing), G-002 (no macOS LaunchAgent), G-001 (no Linux installer)
