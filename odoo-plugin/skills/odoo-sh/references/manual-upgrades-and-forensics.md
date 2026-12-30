# Manual upgrades, reading what ran, and SSH limits on Odoo.sh

## Why a manual upgrade on a live build deadlocks

`odoo-update <modules>` is `odoo-bin -u <modules> --stop-after-init --no-http`. It stops no
service and takes no lock that other processes respect. While it runs, modules sit in state
`to upgrade` in `ir_module_module`, and module loading picks those up in **every** process that
loads the registry, not only in the updater. A serving worker, an open tab, an integration or a
platform request therefore starts upgrading the same modules.

- Symptoms: `SerializationFailure` or `DeadlockDetected`, then `Failed to load registry`.
- Switching scheduled actions off first is no protection: the upgrade re-imports cron records
  that are not `noupdate` and can switch them back on. Production also keeps a permanent
  serving process.
- The same applies to Apps > Upgrade on a running server, and to a shell upgrade started while
  the build is restarting.

Instead: compare each module's database version with its manifest version first (often nothing
needs upgrading), then bump the version and let the platform build run the update. To learn
whether the code itself upgrades cleanly, restore a backup locally and run the update there
with a single process, no HTTP traffic and `max_cron_threads=0`.

If a manual run is unavoidable, agree **before it starts** how its output will be captured. A
shell run prints to its own terminal; the Logs page does not list it.

## Finding out what ran

| Source | What it shows | What it does not |
|---|---|---|
| `update.log` | updates the platform ran | anything started from a shell |
| `odoo.log` | the serving processes, including one that joined an upgrade | the output of a shell run |
| `~/.bash_history` | commands with times | commands of a shell that did not exit cleanly |
| `ir_module_module.write_date` | many rows in one second mark the start of an update | who started it |

- Module states and versions read over RPC prove that an upgrade **finished**. They do not
  prove that it logged no error; report that part as unverified.
- Several `odoo-bin` processes are normal. Identify an updater by its arguments (`-u`, `-i`,
  `--stop-after-init`), searching a saved process list so the search cannot match itself.
- Run long remote jobs detached, with output and exit code saved to files: the platform can
  close a long SSH session.

## SSH to a build

- **First timeout: compare the machine's current public IP with the project's firewall list.**
  The connection test can show DNS working and port 22 open while the login never answers. A
  home or office connection can change its address, so an entry that worked last week can be
  out of date.
- **Several connections in a row can be refused for a while.** Copy, checksum and run in one
  connection, and leave a few minutes between steps. After a refusal wait without connecting,
  then check in the database that nothing ran before you repeat a step. Staging and production
  of one project can share a host.
