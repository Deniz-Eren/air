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

### TSK_0004 — Make offline HTML templates for the review application

```{task} Make offline HTML templates for the review application
---
id: TSK_0004
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004,
  ADR_0005, ADR_0007, ADR_0008, ADR_0009
---

Make reusable HTML5, CSS, and vanilla JavaScript templates in
`assets/templates/` with Mermaid diagrams. Generate disposable pages into
`build/air/` and target `docs/70-validation/air/` for YAML outputs. Pre-fill
reviewer `{ name, email }` from Git user config and support per-item
`approvals[]` and `comments[]`. Support autosave, preselection, dashboard views,
evidence drill-down triggers, a drill-down request form, and offline
`code_walkthroughs` views for {need}`SYS_APP_0001`.
```

### TSK_0005 — Make review evolution and regeneration workflow

```{task} Make review evolution and regeneration workflow
---
id: TSK_0005
status: open
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003, ADR_0008, ADR_0009
---

Make expansion requests, on-demand `drill_down_code` workflows, formal review
freeze, and handover package output. Support safe regeneration with change
reports, merged multi-reviewer YAML, and `code_walkthroughs` for
{need}`SYS_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0001`,
{need}`SWR_EVOLUTION_0002`, and {need}`SWR_EVOLUTION_0003`.
```

### TSK_0006 — Write refactoring handover contract and lifecycle tests

```{task} Write refactoring handover contract and lifecycle tests
:id: TSK_0006
:status: open
:traces: SYS_HANDOVER_0001, SWR_HANDOVER_0001

Write the refactoring handover contract, conformance verification procedures,
and automated end-to-end lifecycle tests for {need}`SYS_HANDOVER_0001` and
{need}`SWR_HANDOVER_0001`.
```

### TSK_0007 — Deliver sample lifecycle review, limitations, and criteria matrix

```{task} Deliver sample lifecycle review, limitations, and criteria matrix
---
id: TSK_0007
status: open
traces: >-
  SYS_CORE_0001, SYS_SCHEMA_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Make a full-lifecycle sample review with freeze, regeneration, approval, and
handover. Record known limitations and write a matrix that connects all 28
acceptance criteria to artifacts and tests.
```
