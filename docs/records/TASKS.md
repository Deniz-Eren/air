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

### TSK_0002 — Write AIR YAML specification and JSON Schema

```{task} Write AIR YAML specification and JSON Schema
:id: TSK_0002
:status: open
:traces: SYS_SCHEMA_0001, SWR_SCHEMA_0001, ADR_0004

Make the versioned AIR YAML specification, JSON Schema, and validation script.
Include a sample review for {need}`SYS_SCHEMA_0001` and {need}`SWR_SCHEMA_0001`.
```

### TSK_0003 — Write AIR skill instructions and taxonomy

```{task} Write AIR skill instructions and taxonomy
:id: TSK_0003
:status: open
:traces: SYS_CORE_0001, SWR_CORE_0001

Make the primary AIR skill entry point and modular workflow references. Add the
extensible domain taxonomy for {need}`SYS_CORE_0001` and {need}`SWR_CORE_0001`.
```

### TSK_0004 — Make interactive offline HTML review application templates

```{task} Make interactive offline HTML review application templates
:id: TSK_0004
:status: open
:traces: SYS_APP_0001, SWR_APP_0001, SWR_APP_0002, ADR_0005

Make the HTML5, CSS, and vanilla JavaScript templates with Mermaid diagrams,
output to `build/air/`. Support autosave, preselection, dashboard views, and
YAML export for {need}`SYS_APP_0001`, {need}`SWR_APP_0001`, and
{need}`SWR_APP_0002`.
```

### TSK_0005 — Make review evolution and regeneration workflow

```{task} Make review evolution and regeneration workflow
:id: TSK_0005
:status: open
:traces: SYS_EVOLUTION_0001, SWR_EVOLUTION_0001

Make expansion requests, formal review freeze, and handover package export.
Support safe regeneration with change reports for {need}`SYS_EVOLUTION_0001` and
{need}`SWR_EVOLUTION_0001`.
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
