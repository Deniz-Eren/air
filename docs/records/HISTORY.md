# History

## Purpose

Archive completed and cancelled planning entries (`task`, `roadmap`) moved from
[TASKS.md](TASKS.md) and [ROADMAP.md](ROADMAP.md).

## Structure

Keep entries newest first without changes to their initial IDs or links.

## Formatting Rules

- Set the status of each archived item to `done` or `cancelled`.
- Do not use IDs from archived entries again.

```{needtable} Completed tasks and roadmap items
:types: task, roadmap
:filter: docname == 'records/HISTORY' and status in ['done', 'cancelled']
:columns: id; title; status; traces as "Traces to"; traces_back as "Traced by"
```

### TSK_0003 — Write AIR skill instructions and taxonomy

```{task} Write AIR skill instructions and taxonomy
:id: TSK_0003
:status: done
:traces: SYS_CORE_0001, SWR_CORE_0001, SWR_SCHEMA_0003, ADR_0007

Completed 2026-12-13. Wrote root `SKILL.md`, modular references
(`methodology.md`, `workflows.md`, `domain-taxonomy.md`,
`questionnaire-design.md`), `questionnaire-starter.yaml`, and unit tests of the
skill structure for {need}`SYS_CORE_0001` and {need}`SWR_CORE_0001`.
```

### TSK_0002 — Write AIR YAML specification and JSON Schema

```{task} Write AIR YAML specification and JSON Schema
:id: TSK_0002
:status: done
:traces: SYS_SCHEMA_0001, SWR_SCHEMA_0001, ADR_0004, ADR_0006

Completed 2026-12-13. Wrote JSON Schema v1.0.0 for AIR Review YAML, schema
reference docs, and a sample of review YAML. Added `validate_review.py` and unit
tests for {need}`SYS_SCHEMA_0001` and {need}`SWR_SCHEMA_0001`.
```

### TSK_0001 — Bootstrap repository scaffolding and traceability model

```{task} Bootstrap repository scaffolding and traceability model
:id: TSK_0001
:status: done
:traces: ADR_0001, ADR_0002, ADR_0003, WDR_0001

Completed 2026-12-13. Bootstrapped `air` with `agent-scaffolding`,
`docs-traceability-setup`, STE glossary files, native Python `.venv`, git hooks,
and initial traceability items across all five domains.
```
