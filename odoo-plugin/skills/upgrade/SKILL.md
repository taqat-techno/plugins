---
name: odoo-upgrade
description: >-
  Use when migrating Odoo modules or themes between versions 14 and 19, or fixing errors
  that appear after an upgrade: tree to list, attrs, useService('rpc') no longer available, theme SCSS
  variables, manifest and security changes, portal XPath fixes and migration scripts. Also
  when a model or table rename, noupdate seed data, or moving a model to another module
  could silently lose data, when a migration script did not run or a shipped one is about
  to be edited, or when choosing the version folder for a new migration.
license: "MIT"
metadata:
  filePattern: "**/__manifest__.py,**/views/*.xml,**/static/src/js/*.js,**/static/src/scss/*.scss"
  bashPattern: "odoo.*upgrade|odoo.*precheck|odoo.*migrate"
  model: sonnet
  last_reviewed: 2026-11-23
---
<!-- Last updated: 2026-07-23 -->

# Odoo Upgrade Assistant v5.0

## Scope and example requests

Comprehensive Odoo ERP upgrade assistant for migrating modules between Odoo versions
(14-19). Handles XML views, Python API changes, JavaScript/OWL components, theme SCSS
variables, manifest updates, security implementations, and database migrations. Use when
user asks to upgrade Odoo modules, fix version compatibility issues, migrate themes between
versions, or resolve Odoo 17/18/19 migration errors. Specializes in frontend RPC service
migrations, view XML transformations, theme variable restructuring, and portal template
XPath fixes. Activates on migration internals that silently lose data — a model/table rename
that must also rename its constraints (ir_model_constraint vs pg_constraint mismatch),
noupdate="0" config/cron seeds wiped on every -u, and moving a model to a new module
(skipped migrations/ and orphan column drops).

Example requests:

- "Upgrade my Odoo 16 module to Odoo 17" (Core trigger - version migration request with module in scope)
- "My module breaks with tree views in Odoo 19 - how do I fix it?" (Error-driven trigger - fix specific migration breakage)
- "Generate migration scripts for upgrading my module from Odoo 17 to 19" (Data migration trigger - generates migration script templates)

## When to Use

Activate when:
- Upgrading Odoo modules between versions (14-19)
- Fixing version compatibility errors
- Migrating themes or custom modules
- Resolving RPC service errors in frontend
- Converting XML views (tree->list, search groups)
- Updating SCSS variables for Odoo 18/19 themes
- Fixing portal view XPath inheritance errors
- Migrating JavaScript from OWL v1 to v2

## Upgrade Workflow

1. **Analyze** - Read `__manifest__.py`, identify source version, scan all files
2. **Backup** - Create timestamped backup before changes
3. **Pre-check** - Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/upgrade/cli.py" precheck <path> --target <version>` to identify all issues
4. **Transform** - Apply transforms in order: manifest, XML, Python, JS, SCSS
5. **Validate** - Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/upgrade/cli.py" validate <path>` to check syntax
6. **Test** - Install module: `python -m odoo -d DB -i MODULE --stop-after-init`

## XML/View Transformations

### Tree to List (Odoo 19)
```xml
<!-- Tags -->        <tree> -> <list>,  </tree> -> </list>
<!-- view_mode -->   tree,form -> list,form
<!-- XPath -->       //tree -> //list
<!-- Remove -->      edit="1" attribute
```

### Search Views (Odoo 19)
Remove `<group>` tags - place filters at root level. Add `<separator/>` before group_by filters.

### Kanban Templates (Odoo 19)
`t-name="kanban-box"` -> `t-name="card"`. Remove `js_class="crm_kanban"`.

### Cron Jobs (Odoo 19)
Remove `<field name="numbercall">` - field no longer exists.

### Form View Context (Odoo 19)
`active_id` -> `id` in context expressions.

### Snippet Options (Odoo 19)
Remove templates inheriting `website.snippet_options` - system redesigned.

### Attrs to Inline (Odoo 18/19)
`attrs="{'invisible': [('state','=','draft')]}"` -> `invisible="state == 'draft'"`

## Python API Migrations

### Slug/Unslug (Odoo 18+)
```python
# Old: from odoo.addons.http_routing.models.ir_http import slug
# New: use request.env['ir.http']._slug(value)
```

### URL For (Odoo 19)
```python
# Old: from odoo.addons.http_routing.models.ir_http import url_for
# New: self.env['ir.http']._url_for('/path')
```

### Controller Type (Odoo 19)
`type='json'` -> `type='jsonrpc'` in `@http.route` decorators.

### View Mode (Odoo 19)
`'view_mode': 'tree'` -> `'view_mode': 'list'` in Python dicts.

## JavaScript/OWL Migrations

### RPC Service (Odoo 18-19)
`rpc` is no longer a registered service, so `useService("rpc")` throws "Service rpc is not
available" - also in public/website components for anonymous visitors. Replace it with
either `import { rpc } from "@web/core/network/rpc"` (what Odoo 19's own website code uses)
or the fetch-based `_jsonRpc` helper with CSRF token handling that `/upgrade` inserts. Point
it at your own `type='jsonrpc', auth='public'` controller route; the `orm` service needs a
logged-in session. Details: the frontend-js skill.

### OWL Lifecycle Hooks (Odoo 18+)

| OWL 1.x (Odoo 14-17) | OWL 2.0 (Odoo 18+) |
|----------------------|---------------------|
| `constructor(parent, props)` | `setup()` |
| `willStart()` | `onWillStart(callback)` |
| `mounted()` | `onMounted(callback)` |
| `patched()` | `onPatched(callback)` |
| `willUnmount()` | `onWillUnmount(callback)` |
| `willUpdateProps()` | `onWillUpdateProps(callback)` |

## Theme SCSS Variables (Odoo 19)

Use `$o-theme-*` prefixed variables instead of bare Bootstrap names:
- `$headings-font-weight` -> `$o-theme-headings-font-weight`
- `$font-size-base` -> `$o-theme-font-size-base`

Color palettes must include `'menu'`, `'footer'`, `'copyright'` assignments:
```scss
$o-color-palettes: map-merge($o-color-palettes, (
    'my_theme': (
        'o-color-1': #124F81,
        'menu': 1,
        'footer': 4,
        'copyright': 5,
    ),
));
```

## Portal View XPath Migration (Odoo 19)

Sale portal templates restructured with named selectors:

**Headers**: `th[@id='product_qty_header']`, `th[@id='product_unit_price_header']`, `th[@id='product_discount_header']`, `th[@id='taxes_header']`, `th[@id='subtotal_header']`

**Body**: `tr[@name='tr_product']`, `td[@name='td_product_name']`, `td[@name='td_product_quantity']`, `td[@name='td_product_priceunit']`, `td[@name='td_product_discount']`, `td[@name='td_product_taxes']`, `td[@name='td_product_subtotal']`

## Mail Template Migration (Odoo 19)

Remove `env` parameter from format helpers:
```xml
<!-- Old --> format_datetime(env, object.date_start)
<!-- New --> format_datetime(object.date_start)
```

XML entity encoding - use numeric references:
`&copy;` -> `&#169;`, `&nbsp;` -> `&#160;`, `&mdash;` -> `&#8212;`

## Bootstrap 4 to 5 Class Migration

| Bootstrap 4 | Bootstrap 5 |
|-------------|-------------|
| `ml-*`/`mr-*` | `ms-*`/`me-*` |
| `pl-*`/`pr-*` | `ps-*`/`pe-*` |
| `text-left`/`text-right` | `text-start`/`text-end` |
| `float-left`/`float-right` | `float-start`/`float-end` |
| `sr-only` | `visually-hidden` |
| `badge-primary` | `bg-primary` |
| `font-weight-bold` | `fw-bold` |
| `no-gutters` | `g-0` |

## Data Migration Scripts

**Policy first.** A migration is for schema evolution and deterministic technical backfills that
a module-version transition requires, and only when normal ORM initialization provably cannot
handle it. Never use one for business-data fixes, master-data corrections, configuration, one-off
cleanup, or to mask a code defect. Make it idempotent and test it on a fresh production-scale
clone with before/after evidence.

Place migration scripts under `module/migrations/VERSION/`. Odoo selects files by the stage
prefix, so any `pre-*.py` / `post-*.py` / `end-*.py` name loads; follow the repository's existing
convention (OCA uses `pre-migration.py` / `post-migration.py`):
- `pre-*.py` - Before ORM update (use raw SQL only)
- `post-*.py` - After ORM update (can use env/ORM)
- `end-*.py` - After all modules updated (cleanup)

Each must define `def migrate(cr, version):` and guard with `if not version: return`.

Write the manifest version in full (`19.0.1.0.0`): `adapt_version()` prefixes the series only onto
versions of three parts or fewer, so `1.0.0` is stored as `19.0.1.0.0` while a four-part `1.0.0.1`
is rejected. Compare folders against the stored value, not the typed one.

### A migration folder is a version gate

A script runs when, for that database,

```
installed version  <  folder version  <=  manifest version
```

(`odoo/modules/migration.py`; the same test in 17.0, 18.0 and 19.0). Everything outside the
window is skipped without an error or a log line you would notice:

- **A database already at or above the folder never runs it.** Before choosing a folder,
  read the installed version on every environment the change will reach
  (`SELECT name, latest_version FROM ir_module_module WHERE name = '<module>'`). The folder
  must be above the highest of them.
- **Never edit a migration that has shipped.** The databases that already ran it will not
  run it again, so the edit reaches only the ones still behind. Put the fix in a new folder,
  and bump the manifest to it.
- **A folder above the manifest version does not run** until the manifest reaches it.
- **A fresh install runs no migration.** What a migration sets up for existing databases
  must also be true after a plain install, from data files or code. Prove both paths.
- **A file whose name does not start with `pre-`, `post-` or `end-` is ignored.**
  `post_migrate.py` loads nothing.
- **Do not write a literal next version in an issue, a plan or a hand-over.** Another change
  can take that number before yours merges. Write "the next version above the release
  branch at merge" and let whoever merges pick it.
- **"Not promoted yet" is a fact about a branch at a moment.** Read it from the fetched
  release branch when you write it, and quote the commit.

The write guard adds a note when a migration file has a name that cannot load, sits above
the manifest version, or is already committed (`ODOO_MIGRATION_GUARD=off` disables it).

Common patterns:

| Pattern | Pre-Migrate | Post-Migrate |
|---------|------------|-------------|
| Field rename | `ALTER TABLE RENAME COLUMN` | Update views |
| Selection to M2O | Backup values | Map to records |
| Add required field | Nothing | Populate defaults |
| Model rename | Rename table + ir_model_data | Update foreign keys |

With `openupgradelib`: `rename_fields()`, `rename_models()`, `rename_xmlids()`, `rename_columns()`, `logged_query()`.

## Migration Internals — Silent Data-Loss Traps

These four cases pass a normal `-u` "successfully" and lose data or leave a
corrupt schema with no error. Check for them on any rename/move/removal.

### A model/table rename must ALSO rename its constraints

Odoo tracks module-owned constraints in **`ir_model_constraint`** (keyed by
name), while Postgres holds the real constraint in **`pg_constraint`** on the
table. If you `ALTER TABLE ... RENAME` (or rename the model) but leave the
constraint names untouched, the two registries **drift**:

- Odoo re-creates the constraints under the new expected name on the next
  `-u`, leaving the old ones behind → **duplicate indexes / constraints**.
- FKs that referenced the old constraint name become **orphaned**.

Rename the constraints together with the table: `ALTER TABLE ...
RENAME CONSTRAINT ...`, and update the matching `ir_model_constraint` (and
`ir_model_data`) rows. Prefer `openupgradelib.rename_models()` /
`rename_tables()` — they reconcile `ir_model_constraint`, `ir_model_data`,
`ir_model_fields`, FKs, and the underlying `pg_constraint` names in one call.

### `noupdate="0"` config/cron seeds are wiped on every `-u`

Data loaded with `noupdate="0"` (the **default**) is re-imported on every
module update, overwriting whatever the user changed at runtime. For seeds a
user is expected to tune — a cron interval, an `ir.config_parameter`, a
default record — shipping them `noupdate="0"` means every `-u <module>`
**silently resets them** to the XML values.

Ship such seeds with **`noupdate="1"`** (load once, never overwrite on
update). To fix a seed already shipped as `noupdate="0"`: flip the XML to
`noupdate="1"` **and** set `ir_model_data.noupdate = TRUE` for that xmlid in
a `pre-migrate.py` (the flag change alone doesn't restore a value that was
already clobbered — re-enter the intended value once).

Two fields do most damage in reloading data: `(6, 0, [...])` on the groups of a menu
you do not own (each update removes access granted elsewhere: write only `(4, ref(...))`),
and `nextcall` on a cron (each update moves the schedule, so a nightly job skips a night).

### Production hand-edits to module-owned data are reconciled on the next `-u`

Every `-u <module>` re-imports that module's `noupdate="0"` records and then
deletes any xmlid the module still owns but did not load this run
(`_process_end` against `loaded_xmlids`). Three failures follow, and all three
present as a broken release rather than as a data problem:

- **A shipped record deleted in the UI is re-created** — and the re-create fails
  on its leftovers (e.g. a role's implied group still exists → "duplicate group
  name") or on NOT NULL columns that later-loading modules added. Fix without a
  code change: an idempotent pre-upgrade script that re-links each missing xmlid
  (`ir.model.data`) to the surviving record, with a rollback dry-run, a DB-name
  guard, and a before/after diff of `res_groups_users_rel` proving nobody's
  access moved. Prove the code is innocent by upgrading a pre-deletion dump.
- **A hotfix record created by hand under a module's xmlid is silently deleted**
  on that module's next upgrade. Create it with *no* xmlid, name it as a hotfix
  to be replaced, and track the follow-up that ships it as code.
- **A UI edit to a code-defined record is reverted** — including a role's user
  type. Portal ↔ Internal cannot even be edited in place: core
  `_check_one_user_type` allows one user-type group per user, and the role adds
  the new type without removing the old. Ship it as code plus a pre-migration
  that unlinks the old type from the group's `implied_ids`, then resync holders.
- **Moving records built by hand on production into the module** (groups, roles,
  access rights, rules): adopt before the data loads. Attach the new xmlids to
  the existing records (`ir.model.data`, `noupdate=True`) so the update takes them
  over instead of creating copies. Ship them as `noupdate="1"` XML when UI edits
  must survive; `ir.model.access.csv` rows are re-imported on every update. Xmlids
  generated from record names can collide, so add a test that fails on a duplicate
  xmlid. Prove it on a restored production copy: every record adopted, none
  created, and the security tables identical before and after.

Before debugging code when an upgrade crashes inserting rows the module ships,
diff the module's xmlids against the target database. On hosted platforms that
rebuild staging from a production copy, a repair made on one staging build is
lost on the next — it belongs in the pre-upgrade script.

### Moving a model to a NEW module skips its `migrations/` and can drop columns

`migrations/` scripts are **per-module** and keyed to the module whose
version bumps. If you move a model from module **A** to a new module **B**:

- B starts with no history, so **A's `migrations/` never run for B** — any
  transform you assumed would carry over is skipped.
- If A is then uninstalled, Odoo's **orphan cleanup drops A's tables /
  columns** it still considers owned by A — the data goes with it.

Moving a model across modules needs an explicit migration that **transfers
ownership first**: reassign the `ir_model_data` / `ir_model` /
`ir_model_fields` rows (and the table) to B *before* A is removed, so the
column is never orphaned. `openupgradelib.update_module_moved_models()` /
`update_module_names()` handle the reassignment.

**Where that transfer can run: not in B's `migrations/`.** Module loading gates
the pre-migrate call on the operation being an **upgrade**; a fresh module's
operation is `install`, so `migrate_module(package, 'pre')` is never called for
it and B's `migrations/` folder is dead code. A plan that puts "repoint
ownership before cleanup" in B's `pre-migrate.py` silently no-ops. The correct
hook is **`pre_init_hook`** in B's manifest — it fires on install, before the
registry loads and before the module's data. (A's own `pre-migrate.py` also
runs, because A *is* being upgraded, but it is fragile: if B's install fails
after A committed its version bump, the guard is burned permanently and the
retry does nothing. `pre_init_hook` is re-runnable.)

**And the repoint is specifically `ir_model_data.module`.** `ir.model.data`'s
end-of-load pass selects every row whose `module` is in the updated set and
whose xmlid is **absent from the loaded xmlids**, then `unlink()`s the target —
for an `ir.model.fields` row that is `ALTER TABLE … DROP COLUMN`. So running
`-u A` after moving code out of A destroys the moved fields' data.

The repointed xmlids must match B's declarations **byte-for-byte**: repoint to
a name B does not declare and you have merely renamed the thing that gets
deleted. Enumerate the adoption set by `(model, res_id)`, never by hand-typed
`LIKE` patterns — field xmlids are `module.field_<model>__<field>` and
selection xmlids have a different shape again, so patterns miss rows.

### A `migrations/` folder numbered ABOVE the manifest version never runs

The upgrade selects migration folders by comparing them against the version the
module **declares**. A folder numbered higher than that declaration is silently
skipped: no error, exit 0, the upgrade reports success, and the data is still
broken. Measured with the module at `.22` and the script in a `.23` folder — the
script never executed.

The test suite cannot see this, and that is the second half of the trap. A
migration test that drives `migrate()` directly (`load_script`, or importing the
module and calling it) **bypasses the version gate entirely**, so the script runs
in the test and never in production. A green suite is compatible with a
migration that can never be selected.

- Name the folder at or below the `version` in `__manifest__.py` for the release
  you are shipping. If you bump the manifest to `1.0.23`, the folder is `1.0.23`
  or lower — never ahead of it.
- Any suite that calls `migrate()` directly needs at least one arm that performs
  a **real module upgrade end to end** (`-u <module>` against a database at the
  prior version), or the gate is untested. Assert on the data afterwards, not on
  the script's return.
- When an upgrade "succeeds" and the data is unchanged, check folder selection
  before reading the script. A skipped script and a script that ran and did
  nothing are indistinguishable from the log.

**A migration folder is a watermark.** The gate is `installed < folder <= manifest`
(`installed` = `ir_module_module.latest_version`), strict at the lower end, and
fresh installs run no migrations at all. Editing a script inside a folder that a
database has already passed delivers nothing to that database. Ship a fix in a
**new** folder above every deployed stamp (check with one `SELECT latest_version`)
and at or below the manifest version, or in `migrations/0.0.0/`, which runs on
every version change. Anything a fresh install also needs belongs in data or a
hook, not only in a migration.

### A `<record>` on a noupdate core record does nothing; use `<function>`

Records such as `base.main_company` carry `noupdate=True` in `ir_model_data`, so
a `<record>` that writes to them from your module is skipped without error. Call a
model method with `<function>` instead. If another module's `post_init_hook` (or
data) writes the same field, add that module to your `depends`: the dependency
graph is the only deterministic load-order lever. Assert the final value in a test,
or a reverted change ships unnoticed.

### Removing a field without a cleanup migration wedges the next upgrade

Bumping a module's version (your own, or a vendored OCA/third-party copy) after **removing** a field, with no migration that
drops what the field left behind, leaves the database holding an
`ir_model_fields` row plus everything that references it — views that name the
field, `res_groups` rows, ACL rows. Re-validating the affected settings/views
then fails, and Odoo's own auto-cleanup aborts with a
**`ForeignKeyViolation` on `ir_model_access`** while trying to remove the
orphan.

Deactivating the offending view is a **throwaway unblock**, not the fix — it
gets the upgrade moving and leaves the stale rows in place for the next one.
The fix is the missing cleanup migration for that version: drop the field row
and its dependants explicitly (`openupgradelib.delete_records_safely_by_xml_id`
or a targeted `unlink()` in the right order) in the version's `pre-migrate.py`.

## Common Errors Quick Reference

| Error | Cause | Fix |
|-------|-------|-----|
| Service rpc not available | useService("rpc"); rpc is no longer a service | `import { rpc } from "@web/core/network/rpc"` or the _jsonRpc helper |
| Invalid field numbercall | Field removed | Remove from cron XML |
| Invalid view definition (search) | `<group>` in search | Remove group tags |
| Missing card template | kanban-box renamed | Use t-name="card" |
| Cannot import slug | Import moved | Use compatibility wrapper |
| website.snippet_options not found | System redesigned | Remove the template |
| active_id not found | Context change | Replace with id |

An upgrade that fails or logs warnings needs triage before any fix: data versus code,
the owner-classified definition of a clean log, renamed modules, orphan tables,
fields that survive through addons, per-website view copies and `t-value` versus
`t-valuef` are in [upgrade-failure-triage.md](./references/upgrade-failure-triage.md).
Read it before you call a failure "bad data" or a log "clean".

## Version-Specific Notes

### Odoo 14 to 15
Bootstrap 4.x -> 5.x, `t-use-call` removed, payment provider API changes, left/right -> start/end

### Odoo 15 to 16
Bootstrap 5.1.3 standardized, web framework reorg, OWL v1 adoption begins

### Odoo 16 to 17
OWL v1 fully adopted, widget system changes, publicWidget API stabilization

### Odoo 17 to 18
OWL v1 -> v2 starts, minor XML changes, snippet group system introduced

### Model existence is version-specific — confirm before building a finding on it

`stock.valuation.layer` **does not exist as a model in Odoo 19**; the stock move
carries its own `value` field instead. A reasonable reading of older source
produced the opposite conclusion ("you cannot read a move's value from the
move"), and it had already been written into a findings register before anyone
checked the target version.

Confirm the model in the version you are actually targeting — query `ir.model`
on a database at that version, or read that version's source tree — before
asserting either its absence or its presence. When correcting a recorded
finding, say which part of it survives: the observations here were right and only
the conclusion was wrong, which is a different repair from discarding the finding.

Odoo 19 removed or renamed models and fields that older code, docs and OCA ports
still assume. Grep the 19.0 source tree before designing on them or shortlisting
an OCA module; a zero-hit grep is the evidence:

| Pre-19 | Odoo 19 |
|---|---|
| `product.packaging` | gone: hierarchical `uom.uom` (`relative_uom_id` + `relative_factor`, "Contains") |
| `uom.category` | gone |
| `hr.expense.sheet` | gone (OCA modules built on it cannot be ported, only rebuilt) |
| `stock.quant.package` | `stock.package` |
| `res.users.groups_id` | `group_ids` (and `res.groups.users` → `user_ids`) |
| `stock.valuation.layer` | gone: the move carries `value` |
| `_sql_constraints` | `models.Constraint` / `models.UniqueIndex` |

### Odoo 18 to 19
**Major frontend overhaul**: RPC service removed, snippet system overhauled, kanban-box->card, search <group> banned, tree->list, portal templates restructured, mail template helpers changed, cron numbercall removed

## References

- [Odoo 18 to 19 Patterns](./reference/odoo18_to_19.md)
- [Error Catalog](./reference/error_catalog.md)
- [Removing a module, stored values and data repair](./references/module-removal-and-stored-data.md): read before uninstalling a module, changing a stored compute or a column type, or repairing production rows
