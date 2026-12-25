# OCA `auditlog` rules on models other modules extend

An `auditlog.rule` patches the audited model's `create`, `write` and `unlink` on the class as
it stands when the rule is loaded. A rule shipped as module data is loaded in the middle of
the module load, so the patch captures the class before later modules have extended it. The
`write` checks those later modules add are skipped for as long as that process lives.

## How it shows

| Situation | Result |
|---|---|
| Fresh server start | Correct: every module is loaded before the rules are applied |
| Install-and-test in one process | Access tests of later modules fail |
| `-u <leaf module>` | Passes |
| `-u <the rule's module>`, in one process | Fails |
| Upgrade from the Apps screen, or `button_immediate_upgrade` over RPC, on a running server (seen on 19) | The model is re-patched in that worker. A later module's `write` refusal no longer applies there until the worker restarts |
| The `auditlog` module's own untagged tests at install (19 runs them before other modules load) | Their clean-up leaves an early patch on the audited models for the rest of the test process, which causes unrelated failures |

## What to do

- **Do not ship rules on core models other modules extend** (`res.users`, `res.groups`,
  `res.partner`). Log those changes natively: a chatter note in a `write` override.
- **Upgrade from the command line and restart**: `odoo-bin -u <modules> --stop-after-init`,
  then start the server. Do not upgrade a module that carries such rules from the Apps
  screen on a server that keeps running.
- **When the rules must stay**, fix it in a custom module, not in the vendored one: extend
  `auditlog.rule` so that a rule written while the registry is still loading is held back
  and applied in one pass at the end of loading. That pass first removes leftover patches
  from the model classes, and unsubscribing a rule removes its patch completely.
- **Prove it** with the later module's refusal test in a full single-process run and again
  after an in-process upgrade of the rule's module.
