# Plugin Catalog

All 20 plugins in the **taqat-techno-plugins** marketplace, with current version, category, component inventory, and a link to each plugin's own documentation.

Listed in marketplace order. Component counts are the real contents of each plugin directory; versions are the value in each plugin's `.claude-plugin/plugin.json`. The **Evals** column is `<must-fire> + <must-not-fire>` cases under `<plugin>/evals/` (HR-20); `n/a` means the plugin has no routing surface to measure and records that as a binding decision instead.

## Catalog

| # | Plugin | Version | Category | Commands | Agents | Skills | Hooks | MCP | Evals | Docs |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **odoo** | `4.8.3` | development | 21 | 5 | 25 | 8 | yes | 31 + 26 | [[Odoo Plugin\|Odoo-Plugin]] · [README](../../odoo-plugin/README.md) |
| 2 | **devops** | `8.5.1` | productivity | 9 | 3 | 1 | 4 | yes | 1 + 1 | [[DevOps Plugin\|DevOps-Plugin]] · [README](../../devops-plugin/README.md) |
| 3 | **m365** | `0.14.1` | productivity | 2 | 0 | 1 | 2 | yes | n/a | [README](../../m365-plugin/README.md) |
| 4 | **google** | `0.12.1` | productivity | 0 | 0 | 1 | 1 | yes | n/a | [README](../../google-plugin/README.md) |
| 5 | **notification** | `1.2.1` | productivity | 1 | 0 | 0 | 7 | — | n/a | [[Notification Plugin\|Notification-Plugin]] · [README](../../notification-plugin/README.md) |
| 6 | **pandoc** | `3.0.3` | productivity | 4 | 0 | 1 | 0 | — | 1 + 1 | [[Pandoc Plugin\|Pandoc-Plugin]] · [README](../../pandoc-plugin/README.md) |
| 7 | **remotion** | `3.0.3` | development | 4 | 0 | 1 | 0 | — | 1 + 1 | [[Remotion Plugin\|Remotion-Plugin]] · [README](../../remotion-plugin/README.md) |
| 8 | **ui-ux-mechanics** | `4.0.3` | design | 1 | 2 | 3 | 0 | — | 3 + 3 | [[Ui Ux Mechanics Plugin\|Ui-Ux-Mechanics-Plugin]] · [README](../../ui-ux-mechanics-plugin/README.md) |
| 9 | **rag** | `0.21.1` | productivity | 9 | 1 | 4 | 2 | yes | 4 + 5 | [[Rag Plugin\|Rag-Plugin]] · [README](../../rag-plugin/README.md) |
| 10 | **react-kit** | `0.8.2` | development | 3 | 1 | 16 | 0 | — | 16 + 16 | [README](../../react-kit-plugin/README.md) |
| 11 | **qa-browser** | `0.9.10` | productivity | 5 | 2 | 13 | 4 | — | 13 + 13 | [README](../../qa-browser-plugin/README.md) |
| 12 | **docs-wiki** | `0.11.3` | productivity | 7 | 3 | 10 | 0 | — | 10 + 7 | [README](../../docs-wiki-plugin/README.md) |
| 13 | **env-doctor** | `0.11.4` | productivity | 2 | 1 | 5 | 6 | — | 6 + 5 | [README](../../env-doctor-plugin/README.md) |
| 14 | **agent-safety-guards** | `0.10.1` | productivity | 0 | 0 | 8 | 3 | — | 8 + 4 | [README](../../agent-safety-guards-plugin/README.md) |
| 15 | **release-safety** | `0.6.2` | productivity | 1 | 0 | 3 | 2 | — | 4 + 3 | [README](../../release-safety-plugin/README.md) |
| 16 | **django** | `0.6.2` | development | 4 | 3 | 7 | 3 | — | 7 + 8 | [README](../../django-plugin/README.md) |
| 17 | **fastapi** | `0.6.2` | development | 4 | 3 | 8 | 3 | — | 8 + 9 | [README](../../fastapi-plugin/README.md) |
| 18 | **git-safety** | `0.7.1` | productivity | 0 | 0 | 2 | 1 | — | 3 + 2 | [README](../../git-safety-plugin/README.md) |
| 19 | **worktree** | `2.1.6` | development | 0 | 0 | 13 | 0 | — | 3 + 1 | [README](../../worktree-plugin/README.md) |
| 20 | **sprint-recap** | `0.5.2` | productivity | 2 | 0 | 5 | 2 | — | 5 + 2 | [README](../../sprint-recap-plugin/README.md) |

**Totals:** 79 commands · 24 agents · 127 skills · 48 hook handlers · 5 bundled MCP servers · 231 eval cases (124 must-fire + 107 must-not-fire).

> `sprint-recap`'s 4 fire cases cover `sprint-evidence-correlation`, `sprint-step-script`, `sprint-capture-clips` and `sprint-repro-guide`. `sprint-video-overlays` has no case: it documents rendering conventions for a generated project rather than a question a user arrives with, so there is no natural prompt that should route to it.

Plugins without a dedicated wiki page are documented in their own `README.md`; the link column points there.

## One-line purpose

- **odoo** — "Do anything an Odoo developer needs, across Odoo 14–19, from upgrade to theme scaffolding to OWL app to security audit."
- **devops** — "Azure DevOps from inside Claude Code, with persistent identity, role-based permissions, and business-rule enforcement."
- **notification** — "Tell my desktop when Claude needs me. No AI, no service, no tokens."
- **pandoc** — "Convert between 50+ document formats with one command that understands what you mean."
- **remotion** — "Create narrated videos with a continuous audio pipeline that doesn't cut between slides."
- **ui-ux-mechanics** — "Turn Claude into a professional UI/UX designer with safe Figma MCP write mechanics and WCAG accessibility rigor."
- **rag** — "Make the local `ragtools` RAG product install, run, repair, and stay healthy — and teach Claude to search it correctly. Never re-implement search."
- **react-kit** — "Reusable React/Next.js patterns, from app architecture to admin panels to React-19 migration."
- **qa-browser** — "Prove the app actually works for each role, with evidence, without touching production."
- **docs-wiki** — "Create, organise, validate, and audit a project wiki — and catch it drifting from the code."
- **env-doctor** — "Diagnose the local Claude Code environment. Never blindly mutate it."
- **agent-safety-guards** — "Keep agent sessions honest and multi-agent fan-out reliable."
- **release-safety** — "Prove the fix is deployed, not just merged."
- **django** — "Django and DRF done the safe way — ORM, migrations, config, security, tests, performance."
- **fastapi** — "FastAPI done the safe way — Pydantic v2, async correctness, Alembic, security, tests."
- **git-safety** — "Stop the git commands that quietly destroy someone else's work."
- **worktree** — "Make a worktree a place you can live in, not a command you have to remember."
- **sprint-recap** — "Show the sprint working in the real app, and hand over a guide that says exactly the same thing."

## Category breakdown

| Category | Plugins |
|---|---|
| **development** | `odoo`, `remotion`, `react-kit`, `django`, `fastapi`, `worktree` |
| **productivity** | `devops`, `notification`, `pandoc`, `rag`, `qa-browser`, `docs-wiki`, `env-doctor`, `agent-safety-guards`, `release-safety`, `git-safety`, `sprint-recap` |
| **design** | `ui-ux-mechanics` |

## Components at a glance

### Bundled MCP servers

- **devops** — Azure DevOps MCP (`@azure-devops/mcp`, pinned to **2.8.0** deliberately; 2.9.0 collapses 90 tools into 37 renamed ones and breaks every agent, hook, and rule)
- **rag** — ragtools MCP (spawns `rag serve` directly)
- **odoo** — three servers: live-instance data (`odoo`, Odoo 14–19), local services (`odoo-local`), and Odoo.sh builds over SSH (`odoo-sh`)

Plugin-provided MCP tools are namespaced `mcp__plugin_<plugin>_<server>__<tool>`. A hook matcher or agent tool list written against the bare `mcp__<server>__` form silently never fires.

The `ui-ux-mechanics` plugin's Figma integration uses an external Figma MCP that the user configures separately — it is not shipped inside the plugin. The `figma-mcp-mechanics` skill adds the safe-write layer on top of whatever that external server exposes.

### Hooks

12 of 18 plugins register hooks; 6 register none at all. The house posture is **advisory over blocking**:

| Plugin | Hooks | Posture |
|---|---|---|
| `odoo` | 8 | SessionStart detection + `guard_core_odoo.py` **blocks** edits to core Odoo files (the one true data-loss guard) + `pre_odoo_sh_guard.py` **asks the user** before Odoo.sh production writes and opt-ins (one script, registered for the odoo-sh tools, Bash and PowerShell) |
| `notification` | 5 | All `async: true` — structurally cannot block Claude |
| `django`, `fastapi` | 3 each | SessionStart detection + advisory write/bash guards |
| `devops`, `rag`, `qa-browser`, `git-safety` | 2 each | Advisory; `qa-browser`'s production-URL gate is the only blocker among these four |
| `agent-safety-guards` | 3 | Credential advisory (never blocks) + test-scope: an async edit tracker and a PreToolUse guard that **denies** whole-suite test runs by default (`TEST_SCOPE_GUARD=advise` lets them run with guidance attached; `off` disables; `FULL_SUITE=1` overrides) |
| `env-doctor`, `release-safety` | 1 each | Advisory only, exit 0 always |
| `sprint-recap` | 2 | SessionStart credential-hygiene advisory + a `PreToolUse` Bash gate that **blocks** (exit 2) any `git add` of the plaintext credential artifacts it generates |
| `pandoc`, `remotion`, `ui-ux-mechanics`, `react-kit`, `docs-wiki`, `worktree` | 0 | No hooks registered |

`worktree` advertises zero hooks as a feature: installing it cannot disturb a session. `notification` reaches the same guarantee a different way — every hook is async, so it cannot block or control Claude even if the script is broken.

## Related and complementary plugins

| If you use... | You might want... | Why |
|---|---|---|
| `odoo` | `devops` | Track Odoo work items and sprints in Azure DevOps |
| `odoo`, `remotion` | `notification` | Long upgrades and renders tell your desktop when they finish |
| Any plugin | `notification` | Questions and permission prompts stop being something you have to watch for |
| `django`, `fastapi` | `release-safety` | Verify the migration actually landed in the target environment |
| `django`, `fastapi` | `qa-browser` | Prove the API's RBAC holds at runtime, not just in the code |
| `react-kit` | `qa-browser` | Smoke-test the admin panel you just scaffolded, per role |
| `worktree` | `git-safety` | Parallel checkouts are exactly where `reset --hard` and `stash` bite |
| `devops` | `rag` | Search internal runbooks and SOPs while triaging PRs |
| `docs-wiki` | `rag` | Index the wiki you just wrote so Claude can retrieve it |
| `devops` | `sprint-recap` | The iteration items you tracked become the evidence the sprint video is built from |
| `sprint-recap` | `qa-browser` | Both drive a real app per role; `qa-browser` proves it works, `sprint-recap` shows it working |
| Any plugin | `agent-safety-guards` | Guardrails for fan-out and credential handling |

## Version compatibility

Running the behavioral gate (`claude plugin eval`) needs **Claude Code ≥ 2.1.269** regardless of plugin. On native Windows there is no OS sandbox backend, so a suite that grants `Bash`/PowerShell is refused — run those under WSL2. The routing cases in this marketplace grant only `Skill`, so they run natively.

| Plugin | Claude Code | Product compatibility |
|---|---|---|
| odoo | current | Odoo 14, 15, 16, 17, 18, 19 |
| devops | current | Azure DevOps Services (any organization); `@azure-devops/mcp` **2.8.0** only |
| notification | **v2.1.202+** (v2.1.233+ recommended) | Windows 10/11, macOS, Linux desktop. Python 3.8+ on `PATH` |
| pandoc | current | Pandoc 3.0+ (auto-installed by `/pandoc setup`) |
| remotion | current | Remotion 4.0+ (installed by `/remotion <name>`) |
| ui-ux-mechanics | current | Figma via external Figma MCP (install separately) |
| rag | current | ragtools 3.0.x (scoped-search contract) |
| react-kit | current | React 18/19, Next.js 14+ |
| qa-browser | current | chrome-devtools-mcp or playwright MCP |
| docs-wiki | current | GitHub Wiki, GitLab Wiki, Azure DevOps Wiki, MkDocs, in-repo `wiki/` |
| env-doctor | current | Windows, WSL, macOS, Linux |
| agent-safety-guards | current | Any |
| release-safety | current | Provider-neutral (GitHub Actions patterns included) |
| django | current | Django 4.2 / 5.x + DRF |
| fastapi | current | FastAPI 0.11x+, Pydantic v2, SQLAlchemy 2.x, Alembic |
| git-safety | current | Any git ≥ 2.20 |
| worktree | current | Any git with `worktree` support. Windows / macOS / Linux, no WSL required |
| sprint-recap | current | Python 3.9+ for `collect`/`render`/`publish`; Playwright + Chromium for `capture`; Node 18+ for the Remotion render. Azure DevOps evidence needs `az`; ffmpeg optional (frame-accurate clip durations) |

## See also

- [[Marketplace Overview|Marketplace-Overview]] — conventions, registration, layout
- [[Installation and Usage|Installation-and-Usage]] — how to install the marketplace
- [[Architecture]] — cross-cutting layering patterns
- Individual plugin pages (left sidebar); plugins without a page are documented in their own README
