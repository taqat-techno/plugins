---
description: Edit an existing wiki page with targeted edits (e.g., update the Procedure section) without rewriting the whole page, and report the diff. Follows the wiki-safe-updates write policy; pushes only when asked to publish.
argument-hint: "<page-name> [--section <heading>] [--reason \"why\"] [--allow-structural]"
allowed-tools: Read, Glob, Grep, Edit, Bash
---

# /docs-wiki:update

You are editing an existing wiki page. Apply `wiki-safe-updates`, `wiki-structure`, `wiki-link-validation`, and `wiki-authoring` (if restructuring).

## Step 0 — Resolve page

Argument `<page-name>` resolves to a basename. Locate the corresponding `.md` file in the wiki repo:

- Exact basename match → use it.
- One case-insensitive match → use it and say so in the report. Several → ask which page.
- No match → REFUSE with: "No page named `<X>` in the wiki. Run `/docs-wiki:new` to create."

Read the current page content. Capture last-modified date.

## Step 1 — Identify the change

Two paths:

### Path A — `--section <heading>` targeted edit

The user wants to change one section (e.g., "Procedure step 3 needs updating").

1. Parse the page's headings; locate the section.
2. Surface the current section content.
3. Take the new content from the request. Ask only when the request does not say what the section should become.
4. Build the proposed edit: replace just that section, keep the rest unchanged.

### Path B — Page-level edit

The user wants to make a broader change. Work out the scope from the request (ask only when it does not say):

- Update specific paragraphs?
- Add a new section?
- Restructure into a different template (per `wiki-authoring`)?
- Update the audience / last-reviewed header?

Then build the edit accordingly.

## Step 2 — Diff (information, not a stop)

Compute the diff and show it inline, then apply it:

```
PROPOSED CHANGE — <wiki-path>/<page>.md
  Section affected: <heading | full page>
  Reason: <as provided via --reason or the request>

  --- current
  +++ proposed
  @@ ...
  (diff)
```

If the user reviews the diff afterwards and wants it different, edit again or revert.

## Step 3 — Apply

Use the Edit tool with the targeted change:

- For Path A: Edit with `old_string` = current section content (or sufficient context), `new_string` = proposed.
- For Path B: multiple Edit calls if needed, each with a targeted change.

DO NOT use Write (full overwrite). Write loses the surrounding context's editorial history; Edit preserves intent.

## Step 4 — Post-edit validation

After the edit:

1. Run a lightweight `wiki-link-validation` on the edited page:
   - Any new internal links resolve?
   - Any link convention violations introduced?
   - Any visible numeric-prefix added?
2. "Last reviewed" header: it names a human reviewer, so update it when the user asked for it or gave the reviewer's name; otherwise leave it and say so in the report (a small typo fix typically does NOT update it).

If validation finds an issue this edit introduced (a broken link, a convention break), fix it and report the fix. Report issues that were already on the page; fix them only if the user asked.

## Step 5 — Report

```
WIKI UPDATED — <page>
  File: <wiki-path>/<page>.md
  Section: <heading | full page>
  Diff applied: <bytes added / removed>
  Reason: <as provided>
  Last-reviewed updated: <yes (to <date> by <name>) | no — typo fix>
  Post-edit validation: <pass | <findings>>

  Next:
    - Review remaining changes in <wiki-path> with `git status`.
    - To publish: cd <wiki-path>; git add <page>.md; git commit -m "[<area>] <subject>"; git push
      (Claude does this when the request asked for the change to be published).
```

## Safety

- Diff shown and included in the report (information, not a confirmation step).
- Uses Edit rather than full overwrite where possible (preserves git diff fidelity).
- Refuses to edit a file outside the wiki repo path.
- `Home.md`, `_Sidebar.md`, `_Footer.md` change navigation for every reader: edit them when the user asked for that page or for a navigation change (that request counts as `--allow-structural`); otherwise leave them and suggest the change.
- Pushes only when the user asked for the change to be published.
- Scans the proposed content for secrets / PII before write; refuses if detected.

## Modes

- `--section <heading>` — targeted section edit.
- `--reason "<why>"` — captured in the diff preview; helps reviewers and future readers.
- `--allow-structural` — edit `Home.md` / `_Sidebar.md` / `_Footer.md`. A request that names one of these pages, or asks for a navigation change, counts as this flag.

## What NOT to do

- Do NOT use Write to overwrite the page (loses history fidelity).
- Do NOT put a reviewer name or date in "Last reviewed" that the user did not give; the timestamp is a human attestation.
- Do NOT migrate content from a stray docs/ file silently — that flow is `/docs-wiki:new` after the user decides per `wiki-vs-stray-docs`.
- Do NOT push unless the user asked for the publish.
