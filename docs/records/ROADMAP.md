# Roadmap

## Purpose

Record planned milestones and roadmap entries (`roadmap`) for `air`.

## Structure

Put roadmap items in importance sequence (most important first) and link them to
affected specifications through `:traces:`.

## Formatting Rules

- Normative specifications and records must not link to `RDM_` items.
- Move completed or cancelled roadmap items with no edits into
  [HISTORY.md](HISTORY.md) with status `done` or `cancelled`.

```{needtable} All roadmap items
:types: roadmap
:filter: docname == 'records/ROADMAP'
:columns: id; title; status; traces as "Traces to"; traces_back as "Traced by"
```

### RDM_0001 — Supply AIR v0.1.0 validated on a sample project

```{roadmap} Supply AIR v0.1.0 validated on a sample project
---
id: RDM_0001
status: open
traces: >-
  SYS_CORE_0001, SYS_SCHEMA_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Complete the AIR skill, YAML schema, offline HTML application, expansion cycle,
handover contract, and automated lifecycle tests across all five domains.
```

### RDM_0002 — Do an AIR self-review on the air repository

```{roadmap} Do an AIR self-review on the air repository
:id: RDM_0002
:status: open
:traces: BDR_0001, SYS_CORE_0001

Use the completed AIR skill to examine the `air` repository. Refine the
methodology, taxonomy, and schema from the resulting review evidence.
```
