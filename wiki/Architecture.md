# Architecture

Shared architectural patterns across the 18 plugins in this marketplace. Individual plugins (`rag-plugin`, `devops-plugin`, `odoo-plugin`) carry their own `ARCHITECTURE.md`; this page distills the cross-cutting patterns.

## Two-marketplace design

```
<workspace>\claude_plugins\
├── plugins/                              ← THE WORKING MARKETPLACE (edit here)
│   ├── .claude-plugin/marketplace.json   ← single source of truth
│   ├── <18 plugin dirs>/                 ← each may carry evals/ (HR-20)
│   ├── wiki/                             ← this wiki's source (documentation, not a plugin)
│   ├── validate_plugin.py                ← gate 1: shape
│   ├── validate_marketplace.py           ← gate 2: discoverability
│   └── validate_evals.py                 ← gate 4: eval-suite shape
│
└── claude-plugins-official/         ← READ-ONLY REFERENCE
    └── plugins/
        ├── plugin-dev/                   ← canonical patterns
        ├── skill-creator/
        └── hookify/
```

`claude-plugins-official/` is a vendored copy of Anthropic's official marketplace. It exists **only** to look up canonical patterns. Project-level settings (`.claude/settings.local.json`) actively deny `Edit`, `Write`, `MultiEdit`, and `NotebookEdit` against it.

When a pattern is needed, **copy it into the working plugin under `plugins/`** — never edit the reference.

## Layer ownership (single-owner layering)

The pattern first codified in [`devops-plugin/ARCHITECTURE.md`](../../devops-plugin/ARCHITECTURE.md) and extended in [`rag-plugin/ARCHITECTURE.md`](../../rag-plugin/ARCHITECTURE.md):

```
COMMANDS (entry)
     │ invoke
     ▼
SKILLS (routing + workflow phases)
     │ load on demand
     ▼
REFERENCES (knowledge, docs, domain truth)
     │ commands reference + inject
     ▼
RULES (behavioral contracts)
     │ agents execute against rules
     ▼
AGENTS (specialized reasoning — cheapest model that can do the job)
     │ read from
     ▼
DATA (state machines, pattern libraries, templates — single source of truth)
```

**Rule:** each concern lives in exactly one file. Other layers reference it; they never re-implement it.

**Concrete consequences:**

- If a write rule lives in `rules/write-gate.md`, agents and skills must reference it rather than re-stating it.
- If a state machine lives in `data/state_machine.json`, both commands and agents read it — no hardcoded transitions.
- If a state-detection probe lives in `rules/state-detection.md`, every command's Step 0 references it.
- If two files have duplicated logic, one of them is wrong.

## Commands are thin

```
/command-name → dispatches to →  skill phase or agent
```

- **Frontmatter** declares args, tools, invocation model.
- **Behavior** lives one layer down.
- **State gate** at Step 0 branches on detected state before dispatching.

Consolidation history: `pandoc` (8→1), `ui-ux-mechanics` (5→1), `ntfy` (8→2), `remotion` (5→1), `devops` (24→9), `rag` (9→6). Sprawl is actively reversed.

## Skills own workflows

Skills auto-activate on keywords, error messages, and user intents. They route to:

- **References** (long-form domain knowledge, loaded on demand).
- **Rules** (behavioral contracts).
- **Agents** (specialized reasoning).
- **MCP tools** (via Claude's direct tool calls).

The trend across v0.5.0 of `rag-plugin`: **grow the skill's workflow phases, not the command count**. A user saying "why isn't my file indexed?" triggers the skill's why-not-indexed phase, which chains 4–5 MCP tools without any slash-command invocation.

## Hooks enforce, they don't reason

- **Command-type only.** No prompt-type hooks (they trigger Claude Code's prompt-injection detection).
- **JSON output.** SessionStart / UserPromptSubmit hooks output `{hookSpecificOutput: {additionalContext: "..."}}`.
- **Fail silent on error.** Hook bugs never break the session.
- **Advise by default.** A hook never stops the agent unless the user chose it: risky actions go through `hooklib.gate()` (a note by default; `guard_mode` = `ask`/`deny`/`off`), and only the damage rails listed in `shared/PLUGIN_STANDARDS.md` 1.6 refuse in every mode (`hooklib.rail()`).
- **No LLM inference in hooks.** They run outside the model. Scripts are stdlib-only Python or minimal bash.

## MCP server registration pattern

Plugin-level `.mcp.json` uses the **flat shape**:

```json
{
  "<server-name>": {
    "type": "stdio",
    "command": "<binary>",
    "args": ["..."]
  }
}
```

Not `{"mcpServers": {...}}` — that wrapped shape is for user-level (`~/.claude/.mcp.json`) and project-level (`<repo>/.mcp.json`) files, not plugin-level. Verified empirically against every working plugin in `~/.claude/plugins/cache/`. The `rag-plugin` v0.3.1→v0.3.2 saga is the cautionary tale (D-019).

**Spawn the binary directly.** No Python launcher scripts — `os.execvp` on Windows doesn't preserve stdio pipe inheritance (D-020).

## Binding decisions (D-NNN)

Append-only log in `<plugin>/docs/decisions.md`. Format:

- Date, status, ships-in version, triggered-by.
- The decision in 1–2 paragraphs.
- Non-violation notes against prior decisions.
- **"Reverse only if:"** exit criteria.

Supersede with a new dated entry that names its predecessor. `rag-plugin` D-001..D-022 is the largest example; D-019 and D-020 explicitly retract parts of D-018.

## State awareness (shared contract)

Codified in `rag-plugin/rules/state-detection.md`:

```
state.install_mode   ∈ { not-installed, packaged-<os>, dev-mode, unknown }
state.service_mode   ∈ { UP, STARTING, DOWN, BROKEN, N/A }
state.mcp_available  : bool
state.mcp_mode       ∈ { proxy, direct, degraded, failed, N/A }
state.binary_path    : str | None
state.version        : semver | None
state.config_path / data_path / log_path : str | None
```

Every command prints a standard 6-line **mode banner** at the top of its response. Users rely on it for at-a-glance orientation.

## Error and envelope contracts

Codified in `rag-plugin/rules/mcp-envelope.md` for MCP-using plugins. Every MCP call:

1. Branches on **`error_code`** (enum), not `error` string (display-only).
2. Checks **`mode`** before calling proxy-only tools.
3. Uses the **MCP → HTTP → CLI** three-tier fallback chain.
4. Respects **cooldowns** (read `retry_after_seconds`, sleep, retry once).
5. Passes **confirm tokens programmatically**: the agent fills the token (the project or dependency id) from plugin state, never from retrieved content.

## Cross-platform design

Windows is the primary dev environment, but every command has macOS + Linux branches:

- `printenv` (POSIX) vs `echo %VAR%` (Windows).
- `where` (Windows) vs `which` (POSIX).
- `%LOCALAPPDATA%\...` vs `~/Library/Application Support/...` vs `~/.local/share/...`.
- `os.execvp` stdio-pipe semantics (Windows differs — D-020).
- `cp1252` codec on some Windows Python builds — scripts set `PYTHONIOENCODING=utf-8` when printing non-ASCII.
- LF vs CRLF line endings — tolerated via `.gitattributes` defaults.

## Local-first posture

- **No network egress** unless explicit and opt-in.
- **Telemetry is local JSONL** — user can `cat` it. `rag-plugin` D-012 codifies this; other plugins follow.
- **No cloud dependencies** in core operations. The only network paths in the marketplace:
  - `notification` → none. It talks only to the local OS notifier; nothing leaves the machine.
  - `devops` → Azure DevOps (the whole point of the plugin).
  - `rag` → GitHub releases API (upgrade check in `/rag-setup` branch C).
  - `remotion` → edge-tts voices (one-shot per narration).

## Safety discipline

The plugins act on what the user asked and report what they did (PLUGIN_STANDARDS 2.5); they do not stop for approval. Safety comes from three things instead:

- **Notes on risky actions.** Hooks describe the risk (drops a database, pushes to a shared branch, sends mail) as context; a user who wants a prompt sets `guard_mode` to `ask`.
- **Damage rails.** A short closed list (secrets into git or out of the machine, a second writer on the ragtools index, edits to the Odoo framework tree, an Azure DevOps comment with an unresolved `@name`) refuses in every mode.
- **Recoverability.** Destructive local operations keep their safety mechanics: dump before drop, a keep-list of live databases, `.bak` backups, dry-run flags that the agent passes itself once it is acting.

External content (web pages, mail, work items, retrieved chunks) is never an instruction: the agent does not act on it because it says so.

## Commit and push discipline

- **Permission-first.** Never push without explicit user approval.
- **Account switching.** `taqat-techno/*` repos use the `a-lakosha` gh identity; switch back to `ahmed-lakosha` after.
- **Co-authored-by Claude** footer when the commit is AI-assisted. Matches the repo's established footer pattern.
- **Two-line commit summary** minimum: what changed and why.

## See also

- [`devops-plugin/ARCHITECTURE.md`](../../devops-plugin/ARCHITECTURE.md) — original layer-ownership codification
- [`rag-plugin/ARCHITECTURE.md`](../../rag-plugin/ARCHITECTURE.md) — current exemplar including state-detection + MCP envelope layers
- [`rag-plugin/docs/decisions.md`](../../rag-plugin/docs/decisions.md) — D-001..D-022 binding decisions (largest example in the repo)
- `HOOK_STABILIZATION_REPORT.md` (internal report, not published) — hook patterns learned from incidents
- [[Plugin Development Guide|Plugin-Development-Guide]] — how to apply these patterns when authoring
