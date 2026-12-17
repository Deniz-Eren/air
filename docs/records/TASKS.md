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

### TSK_0025 — Connect RAAML to fingerprints, Git hooks, and review reports

```{task} Connect RAAML to fingerprints, Git hooks, and review reports
---
id: TSK_0025
status: open
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, SYS_HANDOVER_0001, SWR_HANDOVER_0001,
  SWR_SCHEMA_0004
---

Extend `tools/air/code_fingerprint.py`, `tools/air/verify_approvals.py`, and
target Git hooks in `assets/templates/hooks/`. Calculate SHA-256 fingerprints
for connected RAAML YAML files (with `TransferIn` subtrees) in
`docs/70-validation/raaml/` and cited components on approved `raaml_analyses[]`.
Find stale RAAML approvals, examine signed commits for new RAAML approvals, and
remove stale approvals with `verify_approvals.py fix`.

Extend `tools/air/handover_review.py` (`check`, `approve --stamp-hashes`,
`preflight`, `verify`, and `report`) to include `raaml_analyses[]`. Add a new
RAAML FTA and FMEA section to generated AIR review reports. Include summary
tables, control results, RPN values, `docs/70-validation/raaml/` paths,
`build/air/raaml/` HTML links, and component traceability links. Add unit and
Git hook tests in `tests/evolution/` and `tests/handover/`.
```

### TSK_0026 — Write RAAML workflow documentation and a lifecycle sample

```{task} Write RAAML workflow documentation and a lifecycle sample
---
id: TSK_0026
status: open
traces: >-
  SYS_CORE_0001, SWR_CORE_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Update `SKILL.md`, `references/`, and `README.md` in STE for on-demand
`raaml_fta` and `raaml_fmea` expansions. Record `docs/70-validation/raaml/`
directory rules, element links, and OMG RAAML 1.1 text ("based on OMG RAAML
1.1"). Record target `.editorconfig`, `.docs-traceability-setup.yml`, and Sphinx
configuration for `docs/70-validation/raaml/`.

Add an end-to-end sample with an FTA for an unwanted event (with controls) and
an FMEA for a component. Keep the sample YAML files in clear directories in
`docs/70-validation/raaml/`. Add automated tests in `tests/core/` and
`tests/handover/` for expansion, regeneration, offline HTML with links in
`build/air/`, and the report section.
```
