# Verifying access state

Two things that look testable from SQL or a shell and are not.

## Field-level `groups=` cannot be asserted from SQL

`ir_model_fields_group_rel` is populated for **manual / UI-defined** fields
only. For a field declared in Python with `groups='module.group_x'` the
relation stays empty — frequently `SELECT count(*)` on the whole table is 0
database-wide even where field gating demonstrably works. A readiness-gate
invariant written as a join against it returns 0 rows and reads as "the gate is
missing" when the gate is fine. (`ir_model_fields.compute` has the same trap:
NULL for Python computes.)

Split the assertion by what each layer can answer:

- **The registry knows `groups=`** — assert `self.env['my.model']._fields['x'].groups`
  in a test.
- **SQL knows group reachability** — assert against `res_groups_implied_rel`
  (columns `gid` / `hid`) that no role implies the gating group and that the
  gating group implies nothing. That reachability property is what actually
  decides whether a field gate holds, and it is the half SQL can prove.

## `ir.model.access` caches on **uid**, so a shell-made grant does not take effect

`ir.model.access` memoises its answer on `self.env.uid`, and cross-process cache
invalidation rides on `signal_changes()` — which `odoo shell` never calls,
because there is no request cycle to end. A group or ACL granted in a shell,
committed, and confirmed visible over RPC therefore keeps being denied by the
running HTTP worker, indefinitely.

Diagnostic signature: **the database says the grant exists, the running server
disagrees, and re-logging-in does not help** (the cache is keyed on uid, not on
session). Do not "fix" the ACL that is already correct.

- Restart the server after any group / ACL change made in `odoo shell`, or make
  the change **over RPC** so it happens in the serving process.
- Creating a **brand-new user** sidesteps it entirely — a fresh uid is a
  guaranteed cache miss, which is why "it works for the new test user" is not
  evidence the old user's grant failed.
