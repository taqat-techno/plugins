# Removing a module, changing stored values, repairing data

## Removing an installed module

Uninstalling a module also uninstalls every installed module that depends on it, and drops the
columns they own. Deleting the folder first leaves the module "installed" and every later
update logs "Some modules are not loaded".

1. **Decouple.** Remove the dependency and the field reads from the modules you keep. Search the
   code as well as the manifests: a module can read a field without declaring the dependency.
   Keep API response keys that clients expect, with an empty value.
2. **Uninstall, in the release that decouples.** Do it from an `end-` migration script of a
   module you keep. End scripts run after all modules are updated and before Odoo uninstalls
   whatever is marked for removal. Let the script do nothing but log an error naming the
   blocker when an unexpected module still depends on the target. A manual instruction in a
   ticket gets run on a server that still has the old release.
3. **Delete the folder** one release later, once every database reads the module as uninstalled.

Rehearse on a copy of production in one update from the current release, compare the kept
module's data before and after, and request the main pages. Done too early, the repair is:
deploy the decoupled code, reinstall the lost module, copy the column back from a backup.

## A release is only proven on a production copy, with every changed module

A data file that points at a seeded record (`ref="module.record"`) fails with "External ID not
found" when users deleted that record. It can sit unnoticed for releases and stop the whole
update the first time a version bump makes production update that module. A fresh database still
has the record, so tests there pass.

- Update a copy of production with **every** module whose version changed in the release, not
  only your own, and repeat after late merges.
- `eval="ref('module.record', raise_if_not_found=False)"` lets the update pass, but then creates
  the record without the link. Ask the module's owner whether it is wanted at all.
- Before numbering a migration, check the module's version and `migrations/` folders on every
  branch it will pass through. A branch already past your number never runs the script, and two
  branches can own the same folder with different scripts.

## Changing a stored compute

Odoo reacts to a changed field definition, not to a changed compute body. Existing rows keep
the old value.

- Existing module: bump the version and recompute in a migration script.
- New module: migrations do not run on first install, so recompute in `post_init_hook`.
- Uninstall: restore the core value with SQL in `uninstall_hook`. The override is still loaded
  there, so an ORM recompute writes your value again.
- **Dropping an external lookup from a stored compute** leaves a compute that returns nothing,
  and the next recompute clears the good values already saved. Turn the fields into plain
  stored fields instead. Prove it: checksum the values before and after the update, then edit
  one record and check that its values stay.
- **A stored field related to a setting relabels history.** An amount whose currency is related
  to the company's currency reads old amounts in the new currency after a change, unconverted.
  Before changing a company currency or a rate source, turn such fields into plain stored ones
  filled at creation, and compare stored values before and after on a seeded copy.

## Changing a column's type

The `pre-` script of the module that owns the change can run too late. Each module's `pre-`
script runs just before that module, and a module updated earlier that extends `base` updates
the columns of every model. The later script then reads values already cast to the new type.

Rehearse on a copy that still holds the real values and compare **old** rows before and after; a
new record that works proves nothing about them. When in doubt, export the values just before
the update and load them back after it.

## Repairing production rows by script

- **Before saying a value is lost, test other sources** (`create_date`, stored names, message
  history) against rows whose true value is still known. Use a source only when it matches
  those, fill only rows that fit the rule, and never fill in estimates.
- Run it in a separate `odoo-bin shell --no-http` process. By default the script counts and
  rolls back. When applying it first writes the old values to a backup file, refuses to run if
  that file already exists, and updates in one transaction.
- Add a guard that stops the run when the data does not fit the assumption ("at least 99% of
  known rows agree with the source").
- Rehearse on staging, then dry-run on production as its own step. The counts must add up to
  the table total, with every skipped row explained.
- Select the rows by rule at write time, not from a list made hours earlier. Afterwards read
  every row back, not a sample.
