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

### TSK_0020 — Write RAAML schema contract, ADR, and YAML layout

```{task} Write RAAML schema contract, ADR, and YAML layout
---
id: TSK_0020
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SWR_SCHEMA_0003, SYS_EVOLUTION_0001,
  ADR_0008
---

Record `ADR_0012` for on-demand Fault Tree Analysis (FTA) and Failure Mode and
Effects Analysis (FMEA) with the `raaml` skill. Keep canonical `fta-1.0` and
`fmea-1.0` YAML files in clear directories in `docs/70-validation/raaml/`. Use
layouts such as `fta/<event-or-subsystem>/` and
`fmea/<component-or-subsystem>/`. Tell readers that `raaml` is based on OMG
RAAML 1.1, and do not write that it has conformance. Update the layered
specifications in `docs/`.

Extend `assets/schemas/air-review.schema.json` with `raaml_fta` and `raaml_fmea`
selections in `expansion_request.type`. Include structured fields for unwanted
events, target components, directory names, failure modes, and controls. Add an
optional top-level `raaml_analyses[]` (`AIR-RAAML-*`) array for connected YAML
paths in `docs/70-validation/raaml/`. Record `expansion_request_id`,
`related_decisions[]`, `targets[]`, `element_links[]` for diagram links,
`lifecycle`, `approvals[]`, and `comments[]`. Add
`assets/templates/validation-raaml-index.md`, update
`scripts/validate_review.py` for path and link checks, and add unit tests in
`tests/schema/`.
```

### TSK_0021 — Build the RAAML validation, HTML generation, and link module

```{task} Build the RAAML validation, HTML generation, and link module
---
id: TSK_0021
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0002, SYS_SCHEMA_0001, SWR_SCHEMA_0001
---

Add `tools/air/raaml_integration.py` to connect `air` to the `raaml` skill. Use
Python import or the `raaml` CLI with no absolute paths below `$HOME`. Validate
closed `fta-1.0` and `fmea-1.0` YAML files in
`<target>/docs/70-validation/raaml/`, with `TransferIn` and `TransferOut`
subtrees. Keep RAAML YAML files closed with no added fields. When
`--ensure-validation-dir` is set, make `<target>/docs/70-validation/raaml/` and
its `index.md` file.

Generate offline layered HTML and SVG diagram parts (with symbols, legends, and
metadata) from validated FTA and FMEA YAML files. Also write standalone HTML
files into `<target>/build/air/raaml/`. Put HTML-safe links in diagram element
text (titles, descriptions, and transfer names) from `element_links[]`. Connect
those links to components, source symbols, AIR decisions, code walkthroughs, and
connected RAAML analyses. Add unit tests for validation, HTML output, link
safety, broken targets, and errors when `raaml` is not installed.
```

### TSK_0022 — Add RAAML handover and regeneration, and merge reviewer YAML

```{task} Add RAAML handover and regeneration, and merge reviewer YAML
---
id: TSK_0022
status: open
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003
---

Extend `tools/air/evolve_review.py` to export `raaml_fta` and `raaml_fmea` data
in `build_handover_manifest`. Add regeneration instructions for the agent to
write and validate `fta-1.0` and `fmea-1.0` YAML files with the `raaml` skill.
Keep those files in clear directories in `docs/70-validation/raaml/`. Add
`add_raaml_analyses` and `modify_raaml_analyses` patch fields, and reject edits
to `approvals`, `comments`, `lifecycle`, or `expansion_request_id`.

When `--repo` is set, validate connected RAAML YAML files during `regenerate`.
Record RAAML changes in `change_report`, and make sure answers stay unchanged
with `validate_review.py --previous`. Extend `tools/air/merge_reviews.py` to
merge `approvals[]` and `comments[]` for each reviewer on `raaml_analyses[]` and
report values that are not compatible. Add unit and integration tests in
`tests/evolution/`.
```

### TSK_0023 — Add RAAML expansion controls and inputs to the HTML application

```{task} Add RAAML expansion controls and inputs to the HTML application
---
id: TSK_0023
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003, SWR_APP_0004
---

Keep initial reviews architectural with no default FTA or FMEA work. Extend
`assets/templates/app/` to give on-demand `raaml_fta` and `raaml_fmea`
selections in the Expansion and Freeze view. Add direct controls on decision
cards for unwanted events and on component evidence items for failure analysis.

Add input panels for `raaml_fta` (unwanted top event, directory name, controls
to examine, and target components). Add input panels for `raaml_fmea` (target
component, failure mode types from the seven RAAML classes, directory name, and
RPN scale). Fill the clicked domain, decision ID, and code target automatically.
Obey freeze edit locks, export correct `AIR-EXP-*` entries to
`docs/70-validation/air/`, and add automated tests in `tests/app/`.
```

### TSK_0024 — Add the RAAML Analyses section to the HTML application

```{task} Add the RAAML Analyses section to the HTML application
---
id: TSK_0024
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0002, SWR_APP_0004, SWR_APP_0005
---

Extend `tools/air/generate_app.py` to validate and generate HTML for all
`raaml_analyses[]` entries through `tools/air/raaml_integration.py`. Write
offline data into `build/air/` and standalone HTML files into
`build/air/raaml/`. Add a new RAAML Analyses view (`data-view="raaml"` and count
display) to primary navigation in `assets/templates/app/`.

Show FTA and FMEA filter tabs and summary cards. Show top event, controls,
failure mode type, RPN history, YAML path, and HTML link on each card. Show
included offline HTML and SVG diagrams with symbol legends, and keep reviewer
approvals and comments locked during freeze. Connect element links to go in the
application to AIR decisions, code walkthroughs, connected RAAML analyses, or
code drill-down steps. Show opposite links to RAAML analyses on decisions and
walkthroughs, and add automated tests in `tests/app/`.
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
