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

### TSK_0033 — Improve public documentation and README clarity

```{task} Improve public documentation and README clarity
---
id: TSK_0033
status: done
traces: >-
  SYS_CORE_0001
---

Completed 2026-12-25. Rewrote `README.md` for skill users with purpose,
requirements, quick start, target repository layout, skill package contents,
examples, and documentation links. Documented AIR as a natural extension to
`docs-traceability-setup` and explained that `docs/70-validation/` continues its
folder structure. Added external links to the `raaml` skill repository in
`README.md`, `SKILL.md`, `references/`, and RAAML templates and examples.
Updated `docs/00-overview/context.md` repository layout and integration points,
added the Node.js attribution to `docs/THIRD-PARTY-NOTICES.md`, and set the
public repository URL in `.docs-traceability-setup.yml` for documentation links.
```

### TSK_0032 — Add native external documentation links to the AIR HTML app

```{task} Add native external documentation links to the AIR HTML app
---
id: TSK_0032
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0007
---

Completed 2026-12-23. Added native external link generation to
`tools/air/generate_app.py` and the `external-links.js` resolver to
`assets/templates/app/`. Added `--needs-json`, `--sphinx-html-base`,
`--doxygen-tagfile`, `--doxygen-links-json`, `--doxygen-html-base`, and
`--external-links`, plus auto-detection of `needs.json` and `links.json` under
`<target>/build/`. Wrote `air-link-data.js`, linked need IDs, source paths, line
ranges, symbols, evidence entries, and related components with relative URLs,
skipped existing anchors, `<pre>`, `<svg>`, buttons, and form controls, and kept
ambiguous symbols plain. Added `tests/app/test_external_links.py`, `ADR_0014`,
`SWR_APP_0007`, `VER_APP_0011`, and updated `SKILL.md`, `references/`,
validation index templates, `COMP_APP_0001`, and `CHANGELOG.md`.
```

### TSK_0031 — Colour approved decision impact warning boxes green

```{task} Colour approved decision impact warning boxes green
---
id: TSK_0031
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001
---

Completed 2026-12-22. Added `.warning-box-approved` green styling for impact
warning boxes whose target decision is approved. Unapproved impact warning boxes
keep the default warning colours. Updated `assets/templates/app/app.js`,
`assets/templates/app/styles.css`, `tests/app/test_html_app.py`,
`COMP_APP_0001`, and `VER_APP_0006`.
```

### TSK_0029 — Repair offline Mermaid diagrams, checks, and skill rules

```{task} Repair offline Mermaid diagrams, checks, and skill rules
---
id: TSK_0029
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_CORE_0001,
  SWR_CORE_0001
---

Completed 2026-12-21. Repaired `assets/templates/app/mermaid-offline.js` with
wrapped labels, stripped edge-label quotes, collision-aware label placement,
obstacle detours, sequence notes, hyphenated actor arrows, and sorted
diagnostics. Added `tools/air/lint_diagrams.py`, strict `--strict-app` content
checks with Node.js, the stale validation index notice, vendored Mermaid
hydration, intrinsic SVG width and horizontal scrolling, and the validation
severity, related-component, and opt-in symbol checks. Aligned `SKILL.md`,
`references/`, `config/sphinx/conf.py`, `AGENTS.md`, and the traceability
records, and added `ADR_0013`, `tests/app/test_mermaid_lint.py`, and updated
tests.
```

### TSK_0030 — Link and colour-code decision references in HTML pages

```{task} Link and colour-code decision references in HTML pages
---
id: TSK_0030
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001
---

Completed 2026-12-19. Linked decision references in impact warnings and the
Relationships & Traceability section, and coloured approved decision references
with `var(--success)`. Updated `assets/templates/app/app.js`,
`assets/templates/app/styles.css`, `tests/app/test_html_app.py`,
`COMP_APP_0001`, and `VER_APP_0006`.
```

### TSK_0026 — Write RAAML workflow documentation and a lifecycle sample

```{task} Write RAAML workflow documentation and a lifecycle sample
---
id: TSK_0026
status: done
traces: >-
  SYS_CORE_0001, SWR_CORE_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Completed 2026-12-17. Updated `SKILL.md`, `README.md`,
`references/workflows.md`, `references/evolution-and-regeneration.md`,
`references/questionnaire-design.md`, and `references/known-limitations.md` in
STE for on-demand `raaml_fta` and `raaml_fmea` expansions. Recorded
`docs/70-validation/raaml/` directory rules, `element_links[]`, OMG RAAML 1.1
text ("based on OMG RAAML 1.1"), and target `.editorconfig`,
`.docs-traceability-setup.yml`, and Sphinx setup. Updated `.editorconfig` and
`.docs-traceability-setup.yml` in this repository.

Added the `pulse-telemetry-raaml` lifecycle sample in
`assets/examples/raaml-lifecycle/`. It includes closed `fta-1.0` (with an
`INHIBIT` control and `TransferOut` subtree) and `fmea-1.0` YAML files in clear
directories in `docs/70-validation/raaml/`. Added automated tests in
`tests/core/test_skill_structure.py` (`VER_CORE_0005`) and
`tests/handover/test_raaml_sample_lifecycle.py` (`VER_HANDOVER_0005`), and
updated `COMP_CORE_0002`.
```

### TSK_0025 — Connect RAAML to fingerprints, Git hooks, and review reports

```{task} Connect RAAML to fingerprints, Git hooks, and review reports
---
id: TSK_0025
status: done
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, SYS_HANDOVER_0001, SWR_HANDOVER_0001,
  SWR_SCHEMA_0004
---

Completed 2026-12-17. Extended `tools/air/code_fingerprint.py` with
`inspect_raaml_yaml_tree` and `compute_raaml_yaml_fingerprint` to calculate
SHA-256 fingerprints for connected RAAML YAML files (with recursive `TransferIn`
subtrees) in `docs/70-validation/raaml/`. Stamped cited components and approvals
on `raaml_analyses[]`. Extended `tools/air/verify_approvals.py`,
`tools/air/install_target_hooks.py`, and target Git hooks in
`assets/templates/hooks/` to examine signed commits for new RAAML approvals.
Found stale RAAML approvals on YAML, subtree, component, and metadata edits, and
removed stale approvals with `verify_approvals.py fix`.

Extended `tools/air/handover_review.py` (`check`, `approve --stamp-hashes`,
`preflight`, `verify`, and `report`) to include `raaml_analyses[]` and keep
approved RAAML records unchanged with file checks. Added Section 15 (`RAAML
Analyses (FTA and FMEA)`) to 80-column AIR review reports (based on OMG RAAML
1.1). That section shows summary tables, control results, RPN values,
`docs/70-validation/raaml/` paths, `build/air/raaml/` HTML links, and component
traceability links. Updated `COMP_EVOLUTION_0001`, `COMP_HANDOVER_0001`, and
`references/refactoring-handover.md`, added `VER_EVOLUTION_0009` and
`VER_HANDOVER_0004`, and added tests in
`tests/evolution/test_raaml_approvals.py` and
`tests/handover/test_raaml_handover.py`.
```

### TSK_0028 — Add procedure for visual review of diagrams to AIR skill

```{task} Add procedure for visual review of diagrams to AIR skill
---
id: TSK_0028
status: done
traces: >-
  SYS_CORE_0001, SWR_CORE_0001, SYS_APP_0001
---

Completed 2026-12-17. Added a mandatory procedure for visual review of diagrams
to `SKILL.md` (Phase 3 and Phase 5) and `references/questionnaire-design.md`
(Section 5.1). Added the same steps to `references/workflows.md` (Phase 3 Step 7
and Phase 5 Step 7) and `references/evolution-and-regeneration.md` (Section 6
Step 6). Target agents must open `<target>/build/air/index.html` and
`<target>/build/air/raaml/` (when available) in a browser, make temporary
screenshots, and examine each image directly.

Added a five-item visual checklist for SVG output, page fit, all text shown (no
overlap on text), clear text, and layout and links. Added a repair-and-examine
loop and a rule to tell the human clearly when a platform has no browser or
image viewer. Updated `COMP_CORE_0002` and `VER_CORE_0005`, and added automated
checks in `tests/core/test_skill_structure.py`.
```

### TSK_0027 — Add controls to remove active-reviewer approvals and comments

```{task} Add controls to remove active-reviewer approvals and comments
---
id: TSK_0027
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0004, SWR_APP_0006
---

Completed 2026-12-17. Extended `assets/templates/app/state.js`,
`assets/templates/app/app.js`, `assets/templates/app/index.html`, and
`assets/templates/app/styles.css` with active-reviewer controls. The active
reviewer can remove their approval, remove their comments, and set an item back
to initial empty values. Added these controls on decisions, code walkthroughs,
annotations, and RAAML analyses.

Added a report-wide `Clear My Review` button (`#btn-clear-my-review`) and
window. The window removes all approvals and comments for the active reviewer,
and can set items with no active approval to initial empty values. Kept entries
from other reviewers unchanged, obeyed freeze and superseded locks, updated
`COMP_APP_0001`, added `VER_APP_0010`, and added tests in
`tests/app/test_reviewer_clear_app.py`.
```

### TSK_0024 — Add the RAAML Analyses section to the HTML application

```{task} Add the RAAML Analyses section to the HTML application
---
id: TSK_0024
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0002, SWR_APP_0004, SWR_APP_0005
---

Completed 2026-12-17. Extended `tools/air/generate_app.py` to validate and
generate HTML for all `raaml_analyses[]` entries through
`tools/air/raaml_integration.py` (with `--raaml-bin` support). Wrote offline
diagram data into `build/air/review-data.js` and standalone HTML files into
`build/air/raaml/`, and kept initial reviews without RAAML free of
`docs/70-validation/raaml/` output.

Added the navigation view for RAAML Analyses (`data-view="raaml"` and count
display) in `assets/templates/app/` with FTA and FMEA filter tabs and summary
cards. Showed top event, controls, failure mode type, RPN history, YAML path,
standalone HTML link, offline HTML and SVG diagrams, and symbol legends. Added
freeze-locked reviewer approvals and comments. Connected element links to
decisions, walkthroughs, connected RAAML analyses, and code drill-down steps,
and showed opposite links on decisions and walkthroughs. Added `VER_APP_0009`,
updated `COMP_APP_0001`, and added tests in
`tests/app/test_raaml_analyses_app.py`.
```

### TSK_0023 — Add RAAML expansion controls and inputs to the HTML application

```{task} Add RAAML expansion controls and inputs to the HTML application
---
id: TSK_0023
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003, SWR_APP_0004
---

Completed 2026-12-17. Extended `assets/templates/app/state.js`,
`assets/templates/app/app.js`, and `assets/templates/app/styles.css` with
on-demand `raaml_fta` and `raaml_fmea` controls. Initial reviews stay
architectural with no default FTA or FMEA work. Added direct controls on
decision cards (`Request RAAML FTA`) and component evidence items (`Request
FMEA`). Added Expansion and Freeze buttons and panels in the view.

Added input panels for `raaml_fta` (unwanted top event, directory name,
controls, and target components). Added input panels for `raaml_fmea` (target
component, all seven failure mode classes of RAAML, directory name, and RPN
scale). Filled the selected domain, decision ID, and code target automatically,
kept freeze edit locks, and matched the Python handover manifest. Added
`VER_APP_0008`, updated `COMP_APP_0001`, and added tests in
`tests/app/test_raaml_expansions_app.py`.
```

### TSK_0022 — Add RAAML handover and regeneration, and merge reviewer YAML

```{task} Add RAAML handover and regeneration, and merge reviewer YAML
---
id: TSK_0022
status: done
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003
---

Completed 2026-12-17. Extended `tools/air/evolve_review.py` to export
`raaml_fta` and `raaml_fmea` requests in `build_handover_manifest` with
regeneration instructions for closed `fta-1.0` and `fmea-1.0` YAML files in
`docs/70-validation/raaml/`. Added `add_raaml_analyses` and
`modify_raaml_analyses` patch fields, and rejected edits to `approvals`,
`comments`, `lifecycle`, and `expansion_request_id`. Validated connected RAAML
YAML files during `regenerate` when `--repo` is set (through
`validate_review_raaml_analyses` in `tools/air/raaml_integration.py`), and
recorded RAAML changes in `change_report`.

Extended `tools/air/code_fingerprint.py` (`compute_raaml_analysis_sha256` and
`compute_review_body_sha256`) and `tools/air/merge_reviews.py` to merge
`approvals[]` and `comments[]` for each reviewer on `raaml_analyses[]` and
report values that are not compatible. Updated `ARC_EVOLUTION_0001`,
`ICD_EVOLUTION_0001`, `COMP_EVOLUTION_0001`, and
`references/evolution-and-regeneration.md`, and added `VER_EVOLUTION_0008` and
tests in `tests/evolution/test_raaml_evolution.py`.
```

### TSK_0021 — Build the RAAML validation, HTML generation, and link module

```{task} Build the RAAML validation, HTML generation, and link module
---
id: TSK_0021
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0002, SYS_SCHEMA_0001, SWR_SCHEMA_0001
---

Completed 2026-12-17. Added `tools/air/raaml_integration.py` (`COMP_APP_0002`)
to connect `air` to the `raaml` skill through Python import or the `raaml` CLI
without absolute paths below `$HOME`. Validated closed `fta-1.0` and `fmea-1.0`
YAML files (with `TransferIn` and `TransferOut` subtrees) in
`<target>/docs/70-validation/raaml/` and added `--ensure-validation-dir` to make
`docs/70-validation/raaml/index.md`.

Generated scoped, offline HTML and SVG diagram parts and standalone HTML files
in `<target>/build/air/raaml/` with HTML-safe element links from
`element_links[]`. Added `SWR_APP_0006`, `COMP_APP_0002`, and `VER_APP_0007`,
updated `ARC_APP_0001` and `ICD_APP_0001`, and added unit tests in
`tests/app/test_raaml_integration.py`.
```

### TSK_0020 — Write RAAML schema contract, ADR, and YAML layout

```{task} Write RAAML schema contract, ADR, and YAML layout
---
id: TSK_0020
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SWR_SCHEMA_0003, SYS_EVOLUTION_0001,
  ADR_0008
---

Completed 2026-12-17. Recorded `ADR_0012` for on-demand Fault Tree Analysis
(FTA) and Failure Mode and Effects Analysis (FMEA) with the `raaml` skill (based
on OMG RAAML 1.1, with no conformance claim). Added `SWR_SCHEMA_0005` and
`VER_SCHEMA_0005`, and updated `ARC_SCHEMA_0001`, `ICD_SCHEMA_0001`, and
`COMP_SCHEMA_0001`.

Extended `assets/schemas/air-review.schema.json` with `raaml_fta` and
`raaml_fmea` expansion types, structured `request.raaml_request` fields, and
optional top-level `raaml_analyses[]` (`AIR-RAAML-*`) records with
`element_links[]`, `lifecycle`, `approvals[]`, and `comments[]`. Added
`assets/templates/validation-raaml-index.md`, updated
`references/yaml-schema.md`, extended `scripts/validate_review.py` with
`docs/70-validation/raaml/` containment, link, `--repo`, and `--previous`
checks, and added unit tests in `tests/schema/test_validate_review.py`.
```

### TSK_0016 — Write skill rules and show relative CLI paths

```{task} Write skill rules and show relative CLI paths
---
id: TSK_0016
status: done
traces: >-
  SYS_CORE_0001, SWR_CORE_0004, SYS_APP_0001, ADR_0010
---

Completed 2026-12-16. Updated `references/domain-taxonomy.md` to give each
read-only `system_skill` one decision with 1:1 `skill_name` and
`upstream_producer`. Recorded that equivalent `project_local` skills can use one
decision unless one skill must have an isolated review. Updated
`tools/air/generate_app.py` and `tools/air/install_target_hooks.py` with
`format_display_path` to write CLI paths relative to `<target>` (or `~`) without
absolute paths below `$HOME`. Updated `COMP_APP_0001`, `COMP_EVOLUTION_0001`,
`VER_CORE_0005`, `VER_APP_0005`, and `VER_EVOLUTION_0004`, and added automatic
tests in `tests/core/test_skill_structure.py`, `tests/app/test_html_app.py`, and
`tests/evolution/test_install_target_hooks.py`.
```

### TSK_0015 — Add checks for repository evidence and browser-compatible files

```{task} Add checks for repository evidence and browser-compatible files
---
id: TSK_0015
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_APP_0001, SWR_APP_0001
---

Completed 2026-12-16. Added `--repo <target>` to `scripts/validate_review.py` to
make sure given paths in `evidence[]`, `code_targets[]`, `annotations[]`, and
conformance records are in `<target>`. Made sure each `lines` range stays in the
line limit of the target file. Connected automatic `--repo` checks in
`tools/air/generate_app.py` when `--repo` is set and `--skip-validate` is not
set.

Added `yaml.scan()` browser-compatibility checks in `tools/air/generate_app.py`
to reject `&`, `*`, `<<`, `!`, and multi-document YAML files. Added notices for
Mermaid diagram headers not in `mermaid-offline.js` and `--strict-app` to stop
with an error. Updated `SKILL.md`, `references/yaml-schema.md`,
`references/workflows.md`, `references/known-limitations.md`,
`COMP_SCHEMA_0001`, `COMP_APP_0001`, `VER_SCHEMA_0002`, and `VER_APP_0005`.
Added automatic tests for each error and notice path in
`tests/schema/test_validate_review.py` and `tests/app/test_html_app.py`.
```

### TSK_0014 — Connect parsed component fingerprints to approval verification

```{task} Connect parsed component fingerprints to approval verification
---
id: TSK_0014
status: done
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, COMP_EVOLUTION_0001, ADR_0009
---

Completed 2026-12-16. Updated `tools/air/code_fingerprint.py`,
`tools/air/verify_approvals.py`, and `tools/air/handover_review.py` to calculate
SHA-256 fingerprints for parsed components in Python, C, and C++ targets.
Removed `_extract_line_slice` so tools do not select a line range automatically.
Reported error messages when a Python, C, or C++ component is missing, has a
different name, or identifies two or more items.

Kept full-file SHA-256 fingerprints for non-code files (YAML, Markdown, shell,
and CMake) and explicit `file` or `module` targets. Updated `SKILL.md`,
`references/known-limitations.md`, `references/yaml-schema.md`,
`COMP_EVOLUTION_0001`, `COMP_HANDOVER_0001`, `VER_EVOLUTION_0004`, and
`VER_HANDOVER_0001`. Added `VER_EVOLUTION_0007` and end-to-end tests of Git
hooks for Python, C, and C++ in
`tests/evolution/test_component_approval_integration.py`.
```

### TSK_0013 — Add a C and C++ parser for component fingerprints

```{task} Add a C and C++ parser for component fingerprints
---
id: TSK_0013
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  COMP_EVOLUTION_0001
---

Completed 2026-12-16. Added the C and C++ `tree-sitter` parser in
`tools/air/c_cpp_treesitter_parser.py` (`CTreeSitterParser` and
`CppTreeSitterParser`). Replaced `_extract_brace_symbol` in
`tools/air/code_fingerprint.py` with the new C and C++ parsers. Found functions,
methods, `class`, `struct`, `union`, `enum`, `namespace`, `template`, `typedef`,
`using`, and `#define` items with full symbol names.

Calculated standard SHA-256 fingerprints and parsed comments, string literals,
and `#ifdef` sections without syntax errors. Examined `tree-sitter`,
`tree-sitter-c`, and `tree-sitter-cpp` in `requirements.txt` and
`docs/THIRD-PARTY-NOTICES.md`. Updated `COMP_EVOLUTION_0001`, added
`VER_EVOLUTION_0006`, and added unit and Git hook tests in
`tests/evolution/test_c_cpp_treesitter_parser.py`.
```

### TSK_0012 — Add a Python AST parser for component fingerprints

```{task} Add a Python AST parser for component fingerprints
---
id: TSK_0012
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  COMP_EVOLUTION_0001
---

Completed 2026-12-16. Added the component parser interface and register in
`tools/air/component_parser.py` (`ComponentParser`, `ParsedComponent`,
`ParserRegistry`, `compute_component_sha256`, and error types). Added the full
Python AST parser in `tools/air/python_ast_parser.py` (`PythonAstParser`) to
find top-level and inner `def`, `async def`, `class`, method, `@decorator`, and
module constant items with full symbol names. Connected `PythonAstParser` to
`tools/air/code_fingerprint.py` and supplied `component_kind` in
`tools/air/verify_approvals.py`. Updated `COMP_EVOLUTION_0001`, added
`VER_EVOLUTION_0005`, and added unit and Git hook tests for kept approvals in
`tests/evolution/test_python_ast_parser.py`.
```

### TSK_0011 — Write parsed fingerprint model and schema rules for components

```{task} Write parsed fingerprint model and schema rules for components
---
id: TSK_0011
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  ADR_0009
---

Completed 2026-12-16. Wrote `ADR_0011` for parsed component fingerprints in
Python (`ast`) and C and C++ (`tree-sitter`, `tree-sitter-c`, and
`tree-sitter-cpp`). Updated `assets/schemas/air-review.schema.json` with
`$defs.symbol_name`, `$defs.component_kind`, `evidence.component_kind`,
`code_annotation.component_kind`, extended `code_target.kind`, and 1-based
single-range `lines` rules. Updated `scripts/validate_review.py` and
`assets/templates/app/state.js` to validate `1 <= start <= end` across all
evidence, code target, and annotation entries. Recorded `tree-sitter`,
`tree-sitter-c`, and `tree-sitter-cpp` in `requirements.txt` and
`docs/THIRD-PARTY-NOTICES.md`. Updated `references/yaml-schema.md`,
`references/questionnaire-design.md`, and `docs/60-verification/schema.md`, and
added tests in `tests/schema/test_validate_review.py` and
`tests/app/test_html_app.py`.
```

### TSK_0019 — Keep selected YAML file to export in the HTML application

```{task} Keep selected YAML file to export in the HTML application
---
id: TSK_0019
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003, ICD_APP_0001
---

Completed 2026-12-16. Updated `assets/templates/app/index.html` and
`assets/templates/app/app.js` to add a top-bar `Save` button (`#btn-save`) and a
`Ctrl+S` command. Kept `FileSystemFileHandle` after the application writes a
file or opens a file with `showOpenFilePicker`. Stored handles in `IndexedDB`
when the browser lets the application do it, and passed a stable `id` and
`startIn: ui.fileHandle` to `showSaveFilePicker`. Added optional `--serve` and
`--port` flags on `127.0.0.1` in `tools/air/generate_app.py` to write validated
YAML directly into `docs/70-validation/air/` while offline `file://` operation
stays available. Updated `SKILL.md`, `references/workflows.md`,
`docs/60-verification/app.md`, and `references/known-limitations.md`, and added
HTTP and Node.js DOM tests in `tests/app/test_html_app.py` (`VER_APP_0005`,
`VER_APP_0006`).
```

### TSK_0018 — Repair `[hidden]` banner CSS and make `#freeze-banner` small

```{task} Repair `[hidden]` banner CSS and make `#freeze-banner` small
---
id: TSK_0018
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003
---

Completed 2026-12-16. Updated `assets/templates/app/styles.css` to apply
`display: none !important` to all `[hidden]` elements so it overrides `display:
flex` on `.banner`. Removed the `.modal-backdrop[hidden]` rule. Made
`#freeze-banner` small in `assets/templates/app/styles.css` and put its text in
one `<span>` in `assets/templates/app/index.html`. Added automatic CSS and DOM
tests in `tests/app/test_html_app.py` (`VER_APP_0005`, `VER_APP_0006`) to
examine banner display in active and frozen conditions.
```

### TSK_0017 — Make YAML output the same in CLI tools and the HTML application

```{task} Make YAML output the same in CLI tools and the HTML application
---
id: TSK_0017
status: done
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_APP_0001, SWR_APP_0001, ICD_APP_0001
---

Completed 2026-12-15. Added `tools/air/yaml_format.py` (`dump_yaml`,
`write_yaml`) and aligned `assets/templates/app/yaml-codec.js`. All Python CLI
tools (`evolve_review.py`, `handover_review.py`, `merge_reviews.py`, and
`verify_approvals.py`) and the HTML application now export equal YAML that does
not wrap lines at 80 columns. Kept YAML files for AIR reviews out of 80-column
line-length and prose-packing checks in `.editorconfig` and
`.docs-traceability-setup.yml`. Recorded the rule in `SKILL.md`,
`references/workflows.md`, `references/known-limitations.md`, and
`references/yaml-schema.md`. Added `VER_SCHEMA_0004` and automated YAML equality
and `diff` tests in `tests/schema/test_yaml_format.py`.
```

### TSK_0010 — Prevent Sphinx, source-text, and STE errors in targets

```{task} Prevent Sphinx, source-text, and STE errors in targets
---
id: TSK_0010
status: done
traces: >-
  SYS_CORE_0001, SWR_SCHEMA_0003, SYS_HANDOVER_0001, SWR_HANDOVER_0001, ADR_0007
---

Completed 2026-12-15. Recorded Sphinx (`docs-traceability-setup`), source-text,
and STE integration steps in `SKILL.md`, `references/workflows.md`,
`references/known-limitations.md`, and `references/refactoring-handover.md`.
Showed how to add `docs/70-validation/air/index.md` to `toctree` or keep
`70-validation/air` out of Sphinx (`exclude_patterns`), source-text, and STE
checks. Updated `tools/air/handover_review.py` (`report`, `preflight`, and
`verify`) to format Markdown lines to 80 columns with greedy prose packing.
Added `--orphan` for MyST `orphan: true` frontmatter. Added automated 80-column,
`--orphan`, and Sphinx `-W` tests in `tests/handover/test_handover_review.py`
and doc assertions in `tests/handover/test_sample_lifecycle.py`.
```

### TSK_0009 — Add a standalone Python script for the AIR virtual environment

```{task} Add a standalone Python script for the AIR virtual environment
---
id: TSK_0009
status: done
traces: >-
  SYS_CORE_0001, SWR_CORE_0001, SWR_SCHEMA_0001, ADR_0009
---

Completed 2026-12-15. Added `scripts/air-python` (mode `0755`) to select
`${AIR_PYTHON:-}`, then `$SKILL/.venv/bin/python3`, and then `python3` on
`PATH`. Updated `SKILL.md`, `references/workflows.md`,
`references/yaml-schema.md`, `references/known-limitations.md`,
`references/evolution-and-regeneration.md`,
`references/refactoring-handover.md`, `assets/examples/lifecycle/README.md`,
hook templates in `assets/templates/hooks/`, and
`tools/air/install_target_hooks.py` to start `scripts/air-python`. Added
`VER_CORE_0006` and `tests/core/test_air_python.py`.
```

### TSK_0008 — Prevent loss of target hook files with checks and snippets

```{task} Prevent loss of target hook files with checks and snippets
---
id: TSK_0008
status: done
traces: >-
  SYS_CORE_0001, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, ADR_0009
---

Completed 2026-12-15. Updated `tools/air/install_target_hooks.py` and
`assets/templates/hooks/` to find `core.hooksPath`, symbolic links, and
installed hook files before it writes files. The script prevents automatic
replacement and adds `--detect` and `--print-snippet` (with no absolute paths
below `$HOME`). Updated `SKILL.md`, `references/workflows.md`,
`references/yaml-schema.md`, and `VER_EVOLUTION_0004`, and added
`tests/evolution/test_install_target_hooks.py`.
```

### RDM_0001 — Supply AIR v0.1.0 validated on a sample project

```{roadmap} Supply AIR v0.1.0 validated on a sample project
---
id: RDM_0001
status: done
traces: >-
  SYS_CORE_0001, SYS_SCHEMA_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Completed 2026-12-14. Supplied the AIR v0.1.0 agent skill, YAML schema v1.0.0,
offline HTML application, evolution workflow, and refactoring handover contract.
Added the full-lifecycle sample review, known limitations, 28-criteria
acceptance matrix, and automated lifecycle tests across all five domains.
```

### TSK_0007 — Deliver sample lifecycle review, limitations, and criteria matrix

```{task} Deliver sample lifecycle review, limitations, and criteria matrix
---
id: TSK_0007
status: done
traces: >-
  SYS_CORE_0001, SYS_SCHEMA_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

Completed 2026-12-14. Added the eight-phase `pulse-telemetry` sample review
(`assets/examples/lifecycle/`) and known limitations
(`references/known-limitations.md`). Added the 28-criteria acceptance matrix
(`docs/60-verification/acceptance-matrix.md`), `VER_HANDOVER_0003`, and
automated validation tests (`tests/handover/test_sample_lifecycle.py`).
```

### TSK_0006 — Write refactoring handover contract and lifecycle tests

```{task} Write refactoring handover contract and lifecycle tests
:id: TSK_0006
:status: done
:traces: SYS_HANDOVER_0001, SWR_HANDOVER_0001

Completed 2026-12-14. Added `tools/air/handover_review.py` (`check`, `approve`,
`report`, `preflight`, and `verify`), `references/refactoring-handover.md`, and
conformance checks in `scripts/validate_review.py`. Added `COMP_HANDOVER_0001`,
`VER_HANDOVER_0001`, `VER_HANDOVER_0002`, unit tests
(`tests/handover/test_handover_review.py`), and end-to-end lifecycle tests
(`tests/handover/test_e2e_lifecycle.py`) for {need}`SYS_HANDOVER_0001` and
{need}`SWR_HANDOVER_0001`.
```

### TSK_0005 — Make review evolution and regeneration workflow

```{task} Make review evolution and regeneration workflow
---
id: TSK_0005
status: done
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003, ADR_0008, ADR_0009
---

Completed 2026-12-14. Added `tools/air/evolve_review.py` (`freeze`, `handover`,
`diff`, and `regenerate`) and `references/evolution-and-regeneration.md`.
Updated the HTML handover manifest and change-report views, and added lifecycle
tests (`tests/evolution/test_evolve_review.py`) for {need}`SYS_EVOLUTION_0001`,
{need}`SWR_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0002`, and
{need}`SWR_EVOLUTION_0003`.
```

### TSK_0004 — Make offline HTML templates for the review application

```{task} Make offline HTML templates for the review application
---
id: TSK_0004
status: done
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004,
  ADR_0005, ADR_0007, ADR_0008, ADR_0009
---

Completed 2026-12-14. Made reusable offline HTML5, CSS, and vanilla JavaScript
templates in `assets/templates/app/` (`index.html`, `styles.css`,
`yaml-codec.js`, `mermaid-offline.js`, `state.js`, and `app.js`), the generator
CLI (`tools/air/generate_app.py`), and Python plus Node.js tests
(`tests/app/test_html_app.py`) for {need}`SYS_APP_0001`.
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
