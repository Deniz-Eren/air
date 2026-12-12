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

### TSK_0001 — Bootstrap repository scaffolding and traceability model

```{task} Bootstrap repository scaffolding and traceability model
:id: TSK_0001
:status: done
:traces: ADR_0001, ADR_0002, ADR_0003, WDR_0001

Completed 2026-12-13. Bootstrapped `air` with `agent-scaffolding`,
`docs-traceability-setup`, STE glossary files, native Python `.venv`, git hooks,
and initial traceability items across all five domains.
```
