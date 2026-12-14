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
