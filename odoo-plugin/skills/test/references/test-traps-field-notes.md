# Field-tested test traps (reference)

Read this when an Odoo test passes or fails for a reason the code under test does not
explain. Each entry: rule, why, how to check or fix. The high-impact traps (cron code, raw SQL
on stored computes, `--dev=xml` and record rules, `url_open` and tour time limits) are in
`SKILL.md` and `running-and-coverage.md`, not repeated here.

---

## Writing the test

**Don't assert on the top override only (MRO-blind tests).** A test that inspects the
top-most override of a method passes while an override lower or higher in the chain skips
`super()` and breaks the feature in a real install. Assert the behaviour, or walk
`type(record).__mro__` and check that every class defining the method above the owner calls
`super()`. Run the test with the module set the release will actually install.

**`Form` used as a context manager saves on exit.** `with Form(model) as f:` calls `save()`
when the block ends, so a case meant to end in an invalid state raises at the wrong line.
For that case use `f = Form(model)` without `with` and assert on the form, or call
`f.save()` inside `assertRaises`.

**Monetary widgets split the amount across elements.** QWeb `monetary` / label-price
widgets render the integer and decimal parts in separate nodes, so `assertIn("99.00", html)`
cannot match. Parse the HTML and assert on the element's `text_content()`, normalising
whitespace and the currency symbol.

**Pillow inside Odoo has fewer formats.** Odoo calls `Image.preinit()`, which registers only
the common plugins, so WebP and TIFF saves fail inside Odoo while working in a plain Python
shell. Import the plugin explicitly (`from PIL import WebPImagePlugin`), verify inside
`odoo-bin shell`, and assert the stored bytes and `mimetype`, not just that no exception was
raised.

**Odoo 17 POS session lifecycle.** Close a session in the same order the UI does:
`set_cashbox_pos` → order + payment → `post_closing_cash_details` →
`close_session_from_ui`. `action_pos_session_closing_control` skips the cash steps and closes
straight through, and a cash-control session waits in `opening_control` until the cashbox is
set. Base the class on the POS test helpers (`TestPoSCommon`) rather than building config
by hand.

## Isolation

**A `cr.commit()` inside a business method breaks TransactionCase.** The commit releases the
test savepoint, so later tests fail with `InvalidSavepointSpecification` and fixtures leak
into the database permanently. Grep the code under test (and its dependencies) for
`cr.commit()` before trusting a run; patch the method or the commit in the test, and fix the
module if it is yours (business methods must not commit).

**An administrator pass cannot see a visitor's 500.** An administrator reads every record,
so a website page that fails for the public user loads cleanly for admin. QWeb templates
read with the visitor's rights while the controller often uses `sudo()`; a template that
reads a model with no public ACL, or builds a URL through an unpublished parent record,
fails only for visitors. Sign-off for a website, theme or portal change needs a logged-out
pass over every page in each enabled language, and a portal-user pass where portal users
exist. The fixture needs published records, including a published child under an
unpublished parent: a copy with nothing published passes falsely.

**Prove a form-access fix on a record that carries the related data.** A form on an empty
draft record opens for a role that is still refused on a real one, because the refusal
comes from another model reached through a relational field. Build the proof record through
the real flow, and sweep each role across each way of reaching the form (direct, smart
button, from another document) before and after the fix. When the refused field belongs to
a confidential model, hide the field from users who cannot read it; granting read on that
model widens who sees the data, which is the owner's decision.

**One browser profile holds one login.** Every tab shares the session cookie, so when someone
signs in as another user in the same browser, the open test tab sends its next request as that
user. Give each role its own browser or profile, confirm the current user before each write,
and read an unexpected Access Error as a possible user mix-up before calling it a defect.

**Parallel lanes need one database and one HTTP port each.** Two test processes on one database
deadlock on each other's locks, and the failures look like product faults. `--test-enable` binds
an HTTP port even when no test needs it, so lanes sharing a port exit at start-up. After a
parallel failure with deadlocks in the log, rerun that module alone before judging the code.

## Gates

**Branches that each pass still need one combined run.** Two branches that bump a module to the
same version merge with no conflict, and a database already on that version loads nothing from
the second. After merging, compare each touched module's version with the target and bump again
if equal. Assert only your own module's effect (`assertNotIn` your activity type), never "this
record has no activity": another module's valid record breaks the broad form.

**Boot gate before targeted tests.** Order the checks so each one is cheap relative to the
next: parse every changed `.py`/`.xml` (T0) → **boot gate**: `-u <all changed modules>
--stop-after-init` on a disposable clone, judged by the log-level count and `Modules loaded`
(see the stack-doctor skill) → targeted tests (T1) → the module suites (T2) → a full
regression with the real module set only as a release gate (T3). Never edit the tree while a
full run is in progress: the run loads files at different times and reports a mix.

**Run the gate on a Community and Enterprise pair from the same date.** Current Community
with an older Enterprise can fail to install outright (an Enterprise view inherits a
Community view that has since changed), and release-day sources carry bugs fixed upstream
later, which show up as failures that are not yours. Take the Community commit that
immediately precedes the Enterprise commit, and re-run the full suite when the pair moves.
List skipped tests by reason on that run: a virtualenv without `websocket-client` skips
every browser tour with "websocket-client module is not installed" and still reports 0
failed.

**Test counts differ between `-i` and `-u` for the same `--test-tags /module`.** `web`'s
`WebSuite` and `MobileWebSuite` are `CrossModule` tests, whose module is `None` for tag
matching, so a `/my_module` filter does not exclude them. They run only when `web` itself is
being installed. A module with no JavaScript then reports two more tests on install than on
update. Compare your own module's per-module line, not the total.
