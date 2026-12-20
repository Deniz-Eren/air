# Tasks

## Purpose

Record active, temporary engineering tasks (`task`) for `air`.

## Structure

Tasks are in importance sequence (most important first) and link into the
normative model through `:traces:`.

## Formatting Rules

- Normative specifications and records must not link to `TSK_` items.
- Move completed or cancelled tasks with no edits into [HISTORY.md](HISTORY.md)
  with status `done` or `cancelled`.

```{needtable} All tasks
:types: task
:filter: docname == 'records/TASKS'
:columns: id; title; status; traces as "Traces to"; traces_back as "Traced by"
```

### TSK_0030 — Link and colour-code decision references in HTML pages

```{task} Link and colour-code decision references in HTML pages
---
id: TSK_0030
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001
---

Use the implementation plan in `docs/records/tasks/TSK_0030.md`.

Improve the target project HTML application templates in `assets/templates/app/`
for decision references.

In the impact warnings at the top of the HTML page, make each referenced
decision ID a hyperlink to that decision item. For example, "PROJ-001 changed
(change_to_option) and impacts SEC-002 (status: approved)" must show "SEC-002"
as a clickable hyperlink. Colour-code approved decision IDs green. Keep
unapproved decision IDs in the default colour.

In the "Relationships & Traceability" section at the bottom of each decision
page, colour-code each referenced decision item. Show approved decision items in
green. Keep currently unapproved decision items in the current colour.
```

### TSK_0029 — Repair offline Mermaid diagrams, checks, and skill rules

```{task} Repair offline Mermaid diagrams, checks, and skill rules
---
id: TSK_0029
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001, SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_CORE_0001,
  SWR_CORE_0001
---

Use the application review notes in `docs/records/tasks/TSK_0029.md` to repair
offline Mermaid diagrams, checks, and skill rules. Repair `mermaid-offline.js`
parser and diagram errors, and update `--strict-app` to validate Mermaid
diagrams with a linter.

Update HTML application templates for Mermaid diagrams, large diagram display,
and old template checks. Update skill documents for Sphinx and STE path rules,
Mermaid syntax limits, evidence checks in `validate_review.py`, and diagram
checks.
```
