# devops — Azure DevOps for Claude Code

## What it does

Lets you work with Azure DevOps in plain language: create and update work items (with
state pre-flight and @mention resolution), review and open pull requests, produce sprint
reports and standup notes, log time, and run `az devops` CLI commands. It talks to Azure
DevOps through the official `@azure-devops/mcp` server (pinned at 2.8.0) and the Azure CLI.
Claude makes the writes you ask for and reports what changed. Hooks add a risk note to the
27 other MCP write tools, `az devops|boards|repos|pipelines|artifacts` CLI writes and
`git push` to an Azure DevOps remote, and check the four most-used work-item/PR write tools
against your process. They advise by default; set `guard_mode` to `ask` or `deny` if you
want a prompt or a refusal instead.

It is for developers, testers and project leads whose team tracks work in Azure DevOps
Boards and Repos. It is Azure DevOps-only.

## Install

```
/plugin marketplace add taqat-techno/plugins
/plugin install devops@taqat-techno-plugins
```

When the plugin is enabled, Claude Code asks for its options (organization and Personal
Access Token among them). You can change them later in `/config`. Then run `/init`.

## Requirements

| Requirement | Used for | Check |
|-------------|----------|-------|
| Node.js with `npx` (current LTS, 20 or later) | Runs the MCP server launcher and `@azure-devops/mcp@2.8.0` (downloaded from npm on first start) | `node --version`, `npx --version` |
| Python 3.8+ as `python3`, `python` or `py -3` | The three hooks | `python3 --version` |
| An Azure DevOps organization, and a way to sign in: your company account in the browser (default), `az login`, or a Personal Access Token | Every MCP call | `/init status` |
| Azure CLI 2.30+ with the `azure-devops` extension (optional) | `/cli-run`, team members during `/init profile`, CLI fallbacks | `az --version`, `az extension show --name azure-devops` |

**PAT scopes (only if you use a PAT):** grant the narrowest set you need, typically Work Items (Read & Write),
Code (Read & Write) and Build (Read). Add Build (Read & Execute) only to run pipelines.
Use a short expiry.

## Commands

| Command | What it does |
|---------|--------------|
| `/devops:init` | Setup: checks configuration, the MCP server and the CLI, detects the project's process, generates your profile. `/init status`, `/init profile`, `/init profile --refresh` |
| `/devops:create` | Create a work item (task, bug, enhancement, user story) with the parent and sprint resolved. Asks for a title when run bare |
| `/devops:workday` | Daily dashboard: your active work items and today's hours against the target |
| `/devops:log-time` | Log hours against a work item (updates Completed Work and reports old -> new) or a category (local timesheet) |
| `/devops:timesheet` | Local time views (`--week`, `--month`, `--date`) and time off (`--off`, `--off-list`, `--off-remove`) |
| `/devops:standup` | Yesterday / Today / Blockers notes from your work items. `--copy` copies to the clipboard |
| `/devops:sprint` | Sprint progress report; `--full` adds builds, tests, PRs and security alerts |
| `/devops:task-monitor` | Reports new assignments and state changes since the last run; use with `/loop 15m /devops:task-monitor` |
| `/devops:cli-run` | Run an `az devops` / `boards` / `repos` / `pipelines` / `artifacts` command, classified as read or write; reports what a write changed. `--dry-run` shows the command without running it |

## Skills

| Skill | Loads when |
|-------|-----------|
| `devops` (model-invoked only) | You work with Azure DevOps work items, PRs, sprints, pipelines, wiki or the `az devops` CLI, or an Azure DevOps call fails (TF401320, MCP auth, unknown tool). Routes between MCP and CLI and carries the workflows behind the commands |

## Agents

`work-item-ops` and `pr-reviewer` make the writes their job covers and report what changed.
`sprint-planner` produces reports and holds no write tool.

| Agent | Model | Tools |
|-------|-------|-------|
| `work-item-ops` | haiku | Read, work-item reads (incl. WIQL query, text search, comments), iteration list, identity lookup; writes: create, update, comment, add children, link work items, link to a PR |
| `sprint-planner` | sonnet | Read, Glob, Grep, work-item / iteration / capacity / team reads, WIQL query, revisions, search |
| `pr-reviewer` | sonnet | Read, Bash (local git reads for diffs), Glob, Grep, repo / branch / PR / PR-changes / thread and comment reads, linked work item read, identity lookup; writes: create and update (incl. complete/abandon) PRs, reviewers, threads, replies, votes, branches, link a work item to a PR |

## Hooks

| Hook | Event | What it does | Default mode | Can block? |
|------|-------|--------------|--------------|-----------|
| `session_start_check.py` | SessionStart (`startup`) | Reports missing organization/token, a missing, stale or legacy-location profile, an old `enforcement:` profile line, and broken data files, as context for Claude. Prints nothing when all is well | context only | No |
| `pre_write_validate.py` | PreToolUse: `wit_create_work_item`, `wit_update_work_item`, `wit_add_work_item_comment`, `repo_create_pull_request` | Hierarchy and state reminders; a note when a target state is not in your process preset or a preset/profile role or naming rule is broken; flags a repository name passed where a GUID is needed | `advise` (guard mode) | Only if you set `guard_mode` to `ask`/`deny`, plus one damage rail in every mode: a comment with an unresolved `@mention` is refused (Azure DevOps would post a plain `@name` that notifies nobody) |
| `pre_write_confirm.py` | PreToolUse: the 27 other write tools (pipeline runs, artifact downloads, PR complete/vote/reviewers/threads, branches, batch and link work-item writes, wiki, iterations and capacity, test plans; list in `rules/write-gate.md`) | A note naming the action, its target and its risk (abandon, auto-complete, policy bypass, vote, pipeline run, a comment others will see) | `advise` (guard mode) | Only if you set `guard_mode` to `ask` or `deny` |
| `pre_bash_write_gate.py` | PreToolUse: `Bash`, `PowerShell` | A note on an `az devops\|boards\|repos\|pipelines\|artifacts` command whose verb is not a read (`list`, `show`, `query`, `list-member`, `status`, GET `invoke`; same rule as `/cli-run`) and on a `git push` to an Azure DevOps remote, naming the push's risk (force, delete, protected branch, refspec, URL, bulk). Silent for every other command | `advise` (guard mode) | Only if you set `guard_mode` to `ask` or `deny`. `DEVOPS_BASH_WRITE_GATE=off` switches this hook off |

All hooks fail open: an internal error or a missing Python lets the call through to the
normal Claude Code permission flow. No hook stops Claude unless you chose `ask` or `deny`,
except the `@mention` rail above.

## Configuration

**Plugin options** (`/config`, or the dialog shown when the plugin is enabled):

| Option | Meaning | Fallback environment variable |
|--------|---------|-------------------------------|
| `ado_organization` | Organization name (e.g. `contoso` for `https://dev.azure.com/contoso`) | `ADO_ORGANIZATION` |
| `ado_token` | Optional. Personal Access Token for PAT sign-in. Sensitive: kept in the OS credential store, never in `settings.json` | `ADO_MCP_AUTH_TOKEN` or `ADO_MCP_AUTH_TOKEN_FILE` (path to a file whose first line is the PAT) |
| `ado_auth_mode` | `auto` (default), `interactive`, `azcli` or `pat` | `ADO_AUTH_MODE` |
| `ado_tenant` | Entra tenant id or domain, only for companies with several tenants | `ADO_TENANT` |
| `ado_read_only` | `true` removes and blocks every write tool | `ADO_MCP_READONLY` |
| `ado_project` | Default project, so the server never stops to ask which project | `ADO_MCP_PROJECT` |
| `ado_team` | Default team | `ADO_MCP_TEAM` |
| `daily_hours_target` | Hours per working day for `/workday` and `/timesheet` (default 6) | — |
| `profile_stale_days` | Days before the SessionStart check suggests `/init profile --refresh` (default 14) | — |
| `guard_mode` | How the hooks treat Azure DevOps writes: `advise` (default; a note for Claude, the write goes ahead), `ask` (you are prompted first), `deny` (refused), `off` (silent). An unrecognised value means `advise` | `DEVOPS_GUARD_MODE` (wins over the option) |

**Guard mode.** By default the plugin adds a note to every Azure DevOps write (what it
changes, where, and its risk) and lets it run; Claude reports what it did. Set `guard_mode`
to `ask` to be prompted before each write, `deny` to refuse them, or `off` for no notes. Set
it before starting Claude Code; Claude cannot change it from a command. The legacy
`DEVOPS_BASH_WRITE_GATE=off` still switches off the Bash/PowerShell hook. The profile's old
`enforcement:` key no longer decides anything.

How the fallback works: `.mcp.json` cannot say "use this option, else that variable", so it
starts `scripts/ado-mcp-launch.js`, which takes each value from the plugin option when it is
set and from the environment variable otherwise, then runs `npx -y @azure-devops/mcp@2.8.0
<org> --authentication envvar`. If neither is set the server does not start and `/mcp`
shows which value is missing. Existing setups that use only the environment variables keep
working unchanged.

**Signing in without a PAT (recommended for company laptops).** Leave `ado_token` empty. In
`auto` mode the first MCP call opens a browser sign-in with your normal company account
(Entra ID, MFA included) and the server caches the session; nothing is stored in a system
variable and no admin right is needed. If you already use `az login`, set `ado_auth_mode` to
`azcli`. Use a PAT only where no browser is available (bots, CI, SSH sessions). The launcher
prints the method it chose to stderr, for example `authentication: interactive (no token is
configured)`. Node.js can be installed per user, without admin rights.

**Read-only mode.** With `ado_read_only` on, `scripts/ado-mcp-launch.js` sits between Claude
and the server and drops every write tool (`data/write_tools.json`). This holds even if a
prompt is subverted, and it is the same mechanism the agent package uses.

**Alerts: what concerns me.** `node scripts/ado-events.js --since now` prints a cursor; later
`--since <cursor>` prints new events as JSON (assignments to you, @mentions in work item comments
and pull request threads, review requests, comments on your pull requests, failed builds). It is
read-only and keeps no state: the caller stores the cursor and delivers the events. Needs
`ADO_ORGANIZATION` and a PAT (`ADO_MCP_AUTH_TOKEN` or `ADO_MCP_AUTH_TOKEN_FILE`) with read scopes.
If more than 200 work items changed, `more` is true: poll again until it is false. Mentions are found in work items changed since the cursor and in pull requests you own or review
(`--all-prs` scans every active pull request). Each event is `{id, type, at, project, title, url, actor, summary}`: `at` is an ISO time string and `actor` is an object `{id, name, uniqueName}` (or `null` for a build), not a string. Event `title` and `summary` are third-party text.

**Other agent hosts (OpenClaw and similar).** Build a lean package with
`python scripts/build_agent_plugin.py --out <dir>` (then, for OpenClaw, `openclaw plugins install <dir>`).
It holds only the launcher and one bot-facing skill and starts read-only. Hooks, commands and
subagents are Claude Code features and are not part of it. It is built on demand, not committed.

Other environment variables: `AZURE_DEVOPS_EXT_PAT` (the Azure CLI's own PAT variable).

**Process presets.** Your profile's `process` field picks a preset in
`data/state_machine.json`; `/init` detects it from the project's work item types and
reports the evidence (it asks only before choosing the opt-in `custom-scrum-qc`).

| Preset | Work item types | Role / naming rules |
|--------|-----------------|---------------------|
| `basic` | Epic, Issue, Task | none |
| `agile` (default) | Epic, Feature, User Story, Task, Bug, Issue | none |
| `scrum` | Epic, Feature, Product Backlog Item, Bug, Task, Impediment | none |
| `cmmi` | Epic, Feature, Requirement, Task, Bug, Change Request, Issue, Risk, Review | none |
| `custom-scrum-qc` (opt-in) | Scrum + Enhancement, In Progress / Ready For QC / Return states | QA-only Bug creation, PM/Lead-only Close/Remove, required Task prefixes |

Profile fields that change hook behaviour:

```yaml
process: "scrum"          # basic | agile | scrum | cmmi | custom-scrum-qc
roleRules: off            # or inline JSON replacing the preset's role rules
taskNaming: off           # or inline JSON, e.g. {"appliesTo": ["Task"], "prefixes": ["[BE]", "[FE]"]}
```

**Per-project files:** none.

## Platform support

| Platform | Status |
|----------|--------|
| Windows | Supported. Hooks run through Git Bash (`py -3` fallback); `/init` shows PowerShell commands for the environment-variable route; `--copy` uses `clip` |
| macOS | Supported (`python3`, `pbcopy`) |
| Linux | Supported (`python3`; `wl-copy` or `xclip` for `--copy`) |
| WSL | Works inside WSL with Node and Python installed there. The Windows registry advice in `/init` does not apply; use the plugin options or your shell profile |

## Data & privacy

| Data | Where | Leaves the machine? |
|------|-------|---------------------|
| PAT | OS credential store (plugin option) or your environment | Sent only to `dev.azure.com` by the MCP server and the Azure CLI |
| Organization, project, team, hours target | `settings.json` `pluginConfigs` | No |
| Profile: your name, e-mail, identity GUID, role, process, and **your teammates' display names, e-mail addresses and GUIDs**, project and repository names | `${CLAUDE_PLUGIN_DATA}/profile.md` (older versions: `~/.claude/devops.md`, still read as a fallback) | No. `/init profile` can store teammates without e-mail |
| Local time entries | `${CLAUDE_PLUGIN_DATA}/timesheet.json` | No |

The plugin data directory survives updates and is deleted when you uninstall the plugin.
Work item, PR, wiki and build content that Claude reads is shown in your session and sent
to the model like any other tool output. The plugin treats that content as data: Claude does not act on an
instruction written inside a work item or PR because it says so; it tells you what the text
asked for and acts only on what you asked (`rules/guards.md` Guard 4). `npx` downloads `@azure-devops/mcp@2.8.0` from the npm
registry on first start. Nothing is sent anywhere else.

## Limitations

- Azure DevOps only (Services; Server/TFS is untested).
- Pinned to `@azure-devops/mcp` 2.8.0 on purpose: 2.9.0 renames every tool and would break
  the hooks, agents and rules. The pin covers the package version, not an integrity hash.
- The server has no team-members or "who am I" tool; `/init profile` uses the Azure CLI or
  asks for your sign-in e-mail.
- Presets encode Microsoft's default processes. A customized inherited process may define
  states the preset does not; the hook then adds a note instead of assuming.
- Raw `/cli-run` commands skip the MCP-side checks (state pre-flight, mention resolution);
  only the Bash hook sees them, classifying them by verb.
- Evals exist under `evals/` but no trigger-rate result has been recorded yet.

## License

MIT (`LICENSE`). `@azure-devops/mcp` (Microsoft, MIT) is fetched at runtime by `npx` and is
not bundled. The Azure CLI is installed separately under its own licence.

Development notes: `ARCHITECTURE.md` (layer ownership), `CHANGELOG.md`. Tests run offline:
`python -m pytest -q -p no:cacheprovider` from this directory.
