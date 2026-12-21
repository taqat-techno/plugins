---
title: 'Stop Odoo Server'
read_only: false
type: 'command'
description: 'Stop the Odoo server on port 8069/8072 (graceful first; --all lists every Odoo server, --all --yes stops them)'
argument-hint: '[--port PORT] [--docker] [--all] [--force]'
---

# /stop — Stop Odoo Server

```
/stop [--port PORT] [--docker] [--all] [--force]
```

With no arguments: if a `docker-compose.yml` / `compose.yaml` with an Odoo service is in
the project, run `docker compose stop`; otherwise stop the local server on port 8069
(and its longpolling port 8072).

## Script

All local stops go through the plugin script, never through raw `kill -9` /
`taskkill /F` by port:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/service/server_manager.py" stop [--port PORT] [--force]
```

- It sends SIGTERM (`taskkill` without `/F` on Windows) and forces a kill only if the
  port is still busy 5 seconds later.
- It refuses to stop a port owner that is visibly not an Odoo server (nginx, another
  app). `--force` overrides that: pass it when the user asked to stop whatever holds the
  port, and report the process it stopped (PID and command line).

**Docker**: `docker compose stop` (legacy: `docker-compose stop`).

## `--all`

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/service/server_manager.py" stop --all
```

lists every Odoo **server** process on the machine (`odoo-bin`, the `odoo` console
script, `python -m odoo`) and stops nothing. It never matches this plugin's MCP server,
editors or language servers. The list can include other projects' or other users'
servers. When the user asked to stop all of them:

1. Run `--all` to get the list.
2. Re-run with `--all --yes` yourself.
3. Report every server that was stopped, including any from other projects or users.

The plugin's Bash guard adds a risk note to `stop --all --yes`; it does not stop the
command unless the user set `guard_mode` (or `ODOO_GUARD_MODE`) to `ask` or `deny`.

## Post-Stop Verification

Run `server_manager.py status --port PORT`. If the port is still in use, report the
PID and command line. If the user asked for the port to be freed, re-run with `--force`
and report what it stopped.
