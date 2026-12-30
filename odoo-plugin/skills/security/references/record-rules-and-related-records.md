# Record rules and the records behind them

## Narrowing access breaks forms of records the user still has

If a field on a form exposes attachments, lines or a state of a record the user can no longer
read, that one field raises an access error and the **whole form** fails to open.

- Before the change, list every field, attachment and compute on the role's screens that reads
  the records being hidden.
- `sudo()` on the compute may not be enough: the client then reads the related records (for
  example `ir.attachment`) as the user. Give the needed evidence its own readable path; do not
  hand the removed access back.
- **A `sudo()` compute can still return the user's shorter list.** When another field on the
  same form read the same relation as the user first, the compute gets that cached value. For a
  fact that must be the same for everyone, `search` the related model with elevated rights
  instead of reading the relation field. Counters and lists may stay user-scoped.
- Test by comparing the **same record** as a limited and an unlimited user at every stage: facts
  match, only counts of openable records differ. Read all the form's fields together, as a
  browser does; reading them one at a time hides the cache case.

## Counting the forms a role cannot open

Reading a computed field over a batch of records can report no failure: on an access error the
field read is retried for the single record, so the batch hides what a user meets on one form.
Loop over the records as that user, clear the cache before each, and log the refused model.

## Restricting a standard group

Do not overwrite the standard module's `ir.model.access` rows from your module: they reload when
that module updates. Add record rules your module owns: one that matches nothing for the
standard group, one that matches everything for the new group. Rules of one group are OR'd, so a
single allow-all rule on a group cancels every scoped rule on it.

Before swapping a group on real roles, list what the replacement also grants through implied
groups. A narrower-looking group can open data the old one did not.

## Rights exported from a live database into code

- Point `model_id` at the module that **defines** the model, not one that extends it, and add
  every defining module to `depends`. A production copy hides both faults, because everything is
  installed there: also install the module on an empty database with zero ERROR lines.
- Run the security tests of the other modules that own those models. Hand-made fixes on
  production can contradict rules the code already tests. When one does, ask which is intended.

## Portal: a child contact is the same customer as its parent

`commercial_partner_id` of a child contact is the parent, and the standard portal rules (sales
orders among them) use it. A delegate stored as a child contact therefore reads the parent's
documents for as long as `parent_id` is set. Clearing a flag that marks the role ends nothing,
and fixing only your own rule leaves the standard one open. Detach the contact, or link the
delegate by its own field from the start. Test the former delegate over HTTP on every route.

## "Read-only" users

Access rights only add up, and every internal user carries the base internal group with its own
write rights. A read-only role on top removes none of them. A strictly read-only user needs code
that blocks writes. A role that is read-only in practice can be built by configuration; state
which write rights remain. Hiding a menu is not a lock: a direct link still opens the action.
