## Purpose

Record the important changes of `air`. The format uses [Keep a
Changelog](https://keepachangelog.com).

## Structure

- The `## [Unreleased]` section is at the top. Below it, the releases are newest
  first.
- Category headings of level 3 in each section are `### Added`, `### Changed`,
  `### Deprecated`, `### Removed`, `### Fixed`, and `### Security`. Put a
  heading into the file only when the section has content for it.

## Formatting Rules

- Release heading: `## [x.y.z] - YYYY-MM-DD`.
- The entries in each category are newest first.
- Write each entry as a full sentence with a period at the end.

## [Unreleased]

### Added

- Added native external documentation links to the offline HTML review
  application (`COMP_APP_0001`, `VER_APP_0011`). `tools/air/generate_app.py`
  accepts `--needs-json`, `--sphinx-html-base`, `--doxygen-tagfile` or
  `--doxygen-links-json`, `--doxygen-html-base`, and `--external-links`,
  auto-detects `needs.json` and `links.json` under `<target>/build/`, writes
  `air-link-data.js`, and copies `assets/templates/app/external-links.js`. The
  resolver links need IDs, source paths, line ranges, symbols, evidence entries,
  and related components with relative URLs. It skips existing anchors, `<pre>`,
  `<svg>`, buttons, and form controls, and keeps ambiguous symbols plain.
  Updated `SKILL.md`, `references/questionnaire-design.md`,
  `references/known-limitations.md`, `references/workflows.md`,
  `assets/templates/validation-air-index.md`, `docs/70-validation/air/index.md`,
  `ADR_0014`, `SWR_APP_0007`, `VER_APP_0011`, and
  `tests/app/test_external_links.py`.
- Added the deterministic offline Mermaid linter and diagnostics (`lintDiagram`,
  `tools/air/lint_diagrams.py`, and Node.js CLI mode) for `TSK_0029`. Connected
  strict content checks to `--strict-app` and added the stale validation index
  notice. Vendored Mermaid hydration for all diagram cards, intrinsic SVG
  `width` and `height` attributes with horizontal scrolling, and validation
  severity, related-component, and opt-in `--check-symbols` checks. Updated
  `SKILL.md`, `references/`, `config/sphinx/conf.py`, `AGENTS.md`, traceability
  records, and `ADR_0013`.
- Added on-demand RAAML workflow documentation and the end-to-end RAAML
  lifecycle sample (`COMP_CORE_0002`, `VER_CORE_0005`, `VER_HANDOVER_0005`).
  Updated `SKILL.md`, `README.md`, `references/workflows.md`,
  `references/evolution-and-regeneration.md`,
  `references/questionnaire-design.md`, and `references/known-limitations.md` in
  STE for `raaml_fta` and `raaml_fmea` expansions. Recorded
  `docs/70-validation/raaml/` directory rules, `element_links[]`, OMG RAAML 1.1
  text ("based on OMG RAAML 1.1"), and target `.editorconfig`,
  `.docs-traceability-setup.yml`, and Sphinx setup. Added the sample repository
  in `assets/examples/raaml-lifecycle/` with closed FTA (and `TransferOut`
  subtree) and FMEA YAML files in `docs/70-validation/raaml/`. Added automated
  tests in `tests/core/test_skill_structure.py` and
  `tests/handover/test_raaml_sample_lifecycle.py`.
- Added a mandatory procedure for visual review of diagrams to `SKILL.md`,
  `references/questionnaire-design.md`, `references/workflows.md`, and
  `references/evolution-and-regeneration.md` (`COMP_CORE_0002`,
  `VER_CORE_0005`). Target agents must open `<target>/build/air/index.html` and
  `<target>/build/air/raaml/` (when available) in a browser, make temporary
  screenshots, and examine each image directly. Added a five-item checklist for
  SVG output, page fit, all text shown, clear text, and layout and links, plus a
  repair-and-examine loop. Added a rule to tell the human clearly when a
  platform has no browser or image viewer, and added tests in
  `tests/core/test_skill_structure.py`.
- Added active-reviewer controls to remove approvals and comments in the offline
  HTML application for reviews (`COMP_APP_0001`, `VER_APP_0010`). Extended
  `assets/templates/app/state.js`, `assets/templates/app/app.js`,
  `assets/templates/app/index.html`, and `assets/templates/app/styles.css`. The
  active reviewer can remove their approvals, remove their comments, and set
  items back to initial empty values on decisions, walkthroughs, annotations,
  and RAAML analyses. Added a report-wide `Clear My Review` window
  (`#btn-clear-my-review`) that can also set items that are not approved back to
  initial empty values. Applied these actions only to entries of the active
  reviewer and kept entries from other reviewers unchanged. Obeyed freeze and
  superseded locks, and added tests in `tests/app/test_reviewer_clear_app.py`.
- Added the RAAML Analyses section to the offline HTML application for reviews
  and its generator (`COMP_APP_0001`, `VER_APP_0009`). Extended
  `tools/air/generate_app.py` to validate and generate HTML for all
  `raaml_analyses[]` entries through `tools/air/raaml_integration.py`, write
  offline data into `build/air/review-data.js`, and write standalone HTML files
  into `build/air/raaml/`. Added the `data-view="raaml"` navigation view with
  FTA and FMEA filter tabs and summary cards. Showed top event, controls,
  failure mode type, RPN history, YAML path, HTML link, and offline diagrams
  with symbol legends. Added freeze-locked reviewer approvals and comments,
  element link movement in the application, opposite links on decisions and
  walkthroughs, and tests in `tests/app/test_raaml_analyses_app.py`.
- Added on-demand `raaml_fta` and `raaml_fmea` expansion controls and input
  panels in `assets/templates/app/state.js`, `assets/templates/app/app.js`, and
  `assets/templates/app/styles.css` (`COMP_APP_0001`, `VER_APP_0008`). Initial
  reviews stay architectural with no default FTA or FMEA work. Added direct
  controls on decision cards (`Request RAAML FTA`) and evidence items (`Request
  FMEA`). Added Expansion and Freeze selections and view panels with all seven
  failure mode classes of RAAML. Filled the selected domain, decision ID, and
  code target automatically, locked edits during freeze, exported valid
  `AIR-EXP-*` YAML for `docs/70-validation/air/`, and added tests in
  `tests/app/test_raaml_expansions_app.py`.
- Added `tools/air/raaml_integration.py` (`SWR_APP_0006`, `COMP_APP_0002`,
  `VER_APP_0007`) to connect `air` to the `raaml` skill through Python import or
  CLI with no absolute paths below `$HOME`. Validated closed `fta-1.0` and
  `fmea-1.0` YAML files (with `TransferIn` and `TransferOut` subtrees) in
  `<target>/docs/70-validation/raaml/` and added `--ensure-validation-dir`.
  Generated scoped offline HTML and SVG diagram parts and standalone HTML files
  in `<target>/build/air/raaml/` with HTML-safe element links from
  `element_links[]`. Added unit tests in `tests/app/test_raaml_integration.py`.
- Added `ADR_0012`, `SWR_SCHEMA_0005`, and `VER_SCHEMA_0005` for on-demand RAAML
  Fault Tree Analysis (FTA) and Failure Mode and Effects Analysis (FMEA)
  records. Extended `assets/schemas/air-review.schema.json` with `raaml_fta` and
  `raaml_fmea` expansion types, `request.raaml_request`, and `raaml_analyses[]`
  (`AIR-RAAML-*`) with `element_links[]` and per-reviewer approvals. Added
  `assets/templates/validation-raaml-index.md`, updated
  `references/yaml-schema.md`, extended `scripts/validate_review.py` with
  `docs/70-validation/raaml/` containment, link, `--repo`, and `--previous`
  checks, and added unit tests in `tests/schema/test_validate_review.py`.
- Added open tasks (`TSK_0020` to `TSK_0026`) in `docs/records/TASKS.md` for
  on-demand Fault Tree Analysis (FTA) and Failure Mode and Effects Analysis
  (FMEA) with the `raaml` skill. These tasks include canonical YAML layouts in
  `docs/70-validation/raaml/`, expansion workflows, regeneration, and tools that
  merge reviewer YAML. They also add HTML diagram generation with element links,
  a new HTML section, approval fingerprints, review report sections, and a
  lifecycle sample.
- Added `--repo <target>` to `scripts/validate_review.py` to make sure given
  paths in `evidence[]`, `code_targets[]`, `annotations[]`, and conformance
  records are in `<target>`. Made sure each `lines` range stays in the line
  limit of the target file. Connected automatic `--repo` checks in
  `tools/air/generate_app.py` when `--repo` is set and `--skip-validate` is not
  set. Added `yaml.scan()` token checks in `tools/air/generate_app.py` to reject
  `&`, `*`, `<<`, `!`, and multi-document YAML files. Added notices for Mermaid
  diagram headers not in `mermaid-offline.js` and `--strict-app` error stops,
  with updated docs and automatic tests in
  `tests/schema/test_validate_review.py` and `tests/app/test_html_app.py`.
- Added the C and C++ `tree-sitter` parser
  (`tools/air/c_cpp_treesitter_parser.py`) and replaced the brace-count method
  in `tools/air/code_fingerprint.py`. The parser finds functions, methods,
  `class`, `struct`, `union`, `enum`, `namespace`, `template`, `typedef`,
  `using`, and `#define` items. It calculates standard SHA-256 fingerprints with
  full symbol names and parses comments, string literals, and `#ifdef` sections
  without syntax errors. Added `VER_EVOLUTION_0006` and unit and Git hook tests
  in `tests/evolution/test_c_cpp_treesitter_parser.py`.
- Added the component parser interface (`tools/air/component_parser.py`) and the
  full Python AST parser (`tools/air/python_ast_parser.py`) for
  `tools/air/code_fingerprint.py`. The parser finds top-level and inner `def`,
  `async def`, `class`, method, `@decorator`, and module constant items with
  full symbol names and calculates standard SHA-256 fingerprints. Supplied
  `component_kind` in `tools/air/code_fingerprint.py` and
  `tools/air/verify_approvals.py`, added `VER_EVOLUTION_0005`, and added unit
  and Git hook tests for kept approvals in
  `tests/evolution/test_python_ast_parser.py`.
- Added `ADR_0011` for a parsed component fingerprint design in Python (`ast`)
  and C and C++ (`tree-sitter`, `tree-sitter-c`, and `tree-sitter-cpp`). That
  design keeps approvals for unchanged components in the same file active when
  one component changes. Added compatible `$defs.symbol_name` and
  `$defs.component_kind` (`file`, `module`, `namespace`, `class`, `struct`,
  `union`, `enum`, `function`, `method`, `template`, `typedef`, `using`,
  `define`, `constant`, `block`, `other`, and `null`) to
  `assets/schemas/air-review.schema.json`. Validated single 1-based `lines`
  ranges (`1 <= start <= end`) across all evidence, code target, and annotation
  entries in `scripts/validate_review.py` and `assets/templates/app/state.js`.
  Recorded `tree-sitter` dependencies in `requirements.txt` and
  `docs/THIRD-PARTY-NOTICES.md`, updated `references/yaml-schema.md` and
  `references/questionnaire-design.md`, and added tests in
  `tests/schema/test_validate_review.py` and `tests/app/test_html_app.py`
  (`VER_SCHEMA_0002`, `VER_APP_0006`).
- Added kept `FileSystemFileHandle` output in `assets/templates/app/app.js` and
  a top-bar `Save` button (`Ctrl+S`) in `assets/templates/app/index.html`. Kept
  selected handles after the application writes a file or opens one with
  `showOpenFilePicker`. Passed a stable `id` and `startIn` to
  `showSaveFilePicker`, and stored handles in `IndexedDB` when the browser lets
  the application do it. Added optional `--serve` and `--port` flags on
  `127.0.0.1` in `tools/air/generate_app.py` to write validated YAML directly
  into `docs/70-validation/air/`. Offline `file://` mode stays available, with
  automated tests in `tests/app/test_html_app.py` (`VER_APP_0005`,
  `VER_APP_0006`).
- Added `tools/air/yaml_format.py` and aligned
  `assets/templates/app/yaml-codec.js` so all Python CLI tools and the HTML
  application write one standard YAML layout. The layout does not wrap lines at
  80 columns. Kept YAML files for AIR reviews out of line-length and
  prose-packing checks in `.editorconfig` and `.docs-traceability-setup.yml`.
  Recorded the rule in `SKILL.md` and reference documents, and added YAML
  equality and `diff` tests in `tests/schema/test_yaml_format.py`
  (`VER_SCHEMA_0004`).
- Added `scripts/air-python` (mode `0755`) to select `${AIR_PYTHON:-}`, then
  `$SKILL/.venv/bin/python3`, and then `python3` on `PATH`. Updated `SKILL.md`,
  reference documents, `assets/templates/hooks/`, and
  `tools/air/install_target_hooks.py` to start `scripts/air-python`, and added
  automated tests in `tests/core/test_air_python.py` (`VER_CORE_0006`).
- Added open tasks (`TSK_0008` to `TSK_0019`) in `docs/records/TASKS.md` for
  safe hook checks, standalone `.venv` operation, and standard YAML output.
  These tasks also include HTML banner repairs, target file output, and Sphinx
  and STE integration. They also add parsed Python, C, and C++ fingerprints,
  evidence checks, and relative CLI paths.
- Added the full-lifecycle `pulse-telemetry` sample review
  (`assets/examples/lifecycle/`) and known limitations
  (`references/known-limitations.md`). Added the 28-criteria acceptance matrix
  (`docs/60-verification/acceptance-matrix.md`), `VER_HANDOVER_0003`, and
  automated tests (`tests/handover/test_sample_lifecycle.py`).
- Added `tools/air/handover_review.py` (`check`, `approve`, `report`,
  `preflight`, and `verify`), `references/refactoring-handover.md`, conformance
  validation checks in `scripts/validate_review.py`, `COMP_HANDOVER_0001`,
  `VER_HANDOVER_0002`, and automated handover unit and end-to-end lifecycle
  tests (`tests/handover/`).
- Added `tools/air/evolve_review.py` (`freeze`, `handover`, `diff`, and
  `regenerate`), `references/evolution-and-regeneration.md`, handover manifest
  export in HTML, structured change reports, and
  `tests/evolution/test_evolve_review.py`.
- Added three segregated review categories (`project_content`,
  `project_integration`, and `project_scaffolding`) with `INTG-*` and `SCAF-*`
  baseline domains, segregated HTML views, `ADR_0010`, `SWR_CORE_0004`, and
  `SWR_APP_0005`.
- Added a `skills` subsection and `decisions[].artifact_scope` to separate
  modifiable local skills from read-only system skills in `.agents/skills/` for
  upstream producer feedback.
- Added `config/sphinx/readme_include.py` to include `README.md` at the top of
  the primary Sphinx page (`docs/index.md`) and update relative links.
- Added offline HTML5, CSS, and vanilla JavaScript templates for the review
  application (`assets/templates/app/`), `tools/air/generate_app.py` for
  `build/air/`, and unit and Node.js tests.
- Added offline Mermaid SVG output, Git reviewer pre-fill, multi-reviewer
  approvals and comments, drill-down forms, freeze locks, and offline
  `code_walkthroughs` views that write YAML into `docs/70-validation/air/`.
- Added multi-reviewer `{ name, email }` identity on approvals and comments, and
  a CLI tool to merge multiple YAML files (`tools/air/merge_reviews.py`).
- Added source SHA-256 fingerprints (`tools/air/code_fingerprint.py`),
  target-repo conditional signature and stale-approval hooks
  (`tools/air/verify_approvals.py`, `tools/air/install_target_hooks.py`,
  `assets/templates/hooks/`), `ADR_0009`, `SWR_SCHEMA_0004`, and
  `SWR_EVOLUTION_0003`.
- Added on-demand code and structural drill-down support (`ADR_0008`,
  `SWR_EVOLUTION_0002`, `SWR_APP_0004`, `drill_down_code` expansion requests
  with `code_targets` and `drill_down_mode`, and validated `code_walkthroughs`
  entries).
- Added an adversarial reviewer agent with a fresh, read-only context
  (`docs/agents/review.md`), `WDR_0002`, and a mandatory pre-commit audit step
  in `AGENTS.md`.
- Added the foundational entry point of the AIR agent skill (`SKILL.md`),
  modular references (`methodology.md`, `workflows.md`, `domain-taxonomy.md`,
  `questionnaire-design.md`), starter YAML template
  (`assets/templates/questionnaire-starter.yaml`), and structure unit tests.
- Added the validation layer (`docs/70-validation/air/index.md`), target
  template (`assets/templates/validation-air-index.md`), `ADR_0007`,
  `SWR_SCHEMA_0003`, and `SWR_APP_0003` to store review YAML and YAML outputs of
  the HTML application in `docs/70-validation/air/`.
- Added strict cross-project schema checks (`additionalProperties: false` with
  explicit `extensions`), approval traceability (`approvals[]`, `decided_at`,
  `approved_in_version`, `review.approvals[]`, `commit_ref`, and verified
  `content_sha256` seals), `--print-sha256`, and `SWR_SCHEMA_0002`.
- Added the AIR YAML specification v1.0.0
  (`assets/schemas/air-review.schema.json`), schema reference
  (`references/yaml-schema.md`), realistic sample review
  (`assets/examples/sample-review.yaml`), validator
  (`scripts/validate_review.py`), unit tests, and `ADR_0006`.
- Added `ADR_0005` and `SWR_APP_0002` so generated HTML pages for reviews go
  into `build/air/` of the target project.
- Added the layered Sphinx-Needs traceability model for the `CORE`, `SCHEMA`,
  `APP`, `EVOLUTION`, and `HANDOVER` domains.
- Added project scaffolding with `agent-scaffolding` 0.4.0 and
  `docs-traceability-setup` 0.1.0, configured in `.agent-scaffolding.yml` and
  `.docs-traceability-setup.yml`.
- Imported the immutable pre-existing bootstrap specification at
  `docs/records/bootstrap/inception-prompt.md`.

### Changed

- Rewrote `README.md` for skill users with purpose, requirements, quick start,
  target repository layout, skill package contents, examples, and documentation
  links. Documented AIR as a natural extension to `docs-traceability-setup` and
  explained that `docs/70-validation/` continues its folder structure. Added
  external links to the `raaml` skill repository in `README.md`, `SKILL.md`,
  `references/`, and RAAML templates and examples. Updated
  `docs/00-overview/context.md` repository layout and integration points, added
  the Node.js attribution to `docs/THIRD-PARTY-NOTICES.md`, and set the public
  repository URL in `.docs-traceability-setup.yml` for documentation links.

- Linked decision references in the HTML application and coloured approved
  decision references with `var(--success)` (`COMP_APP_0001`, `VER_APP_0006`).
- Added the YAML frontmatter convention (`id`, `status`, `created`, and
  `updated`) for task files in `docs/records/tasks/TSK_<NNNN>.md` to
  `docs/skills/state-management/SKILL.md`. Configured `config/sphinx/conf.py` to
  keep `docs/records/tasks` out of HTML and `needs.json` output. Removed the
  `max_line_length = off` rule for `docs/THIRD-PARTY-NOTICES.md` from
  `.editorconfig` and formatted that file to 80 columns.
- Connected RAAML analyses to SHA-256 fingerprints, target Git hooks, and
  handover review reports (`COMP_EVOLUTION_0001`, `COMP_HANDOVER_0001`,
  `VER_EVOLUTION_0009`, `VER_HANDOVER_0004`). Extended
  `tools/air/code_fingerprint.py` with `inspect_raaml_yaml_tree`,
  `compute_raaml_yaml_fingerprint`, and `raaml_analyses[]` SHA-256 fingerprints
  (for recursive `TransferIn` subtrees in `docs/70-validation/raaml/` and cited
  components). Extended `tools/air/verify_approvals.py`,
  `tools/air/install_target_hooks.py`, and `assets/templates/hooks/` to examine
  signed commits for new RAAML approvals, stop stale RAAML approvals, and remove
  them with `fix`. Extended `tools/air/handover_review.py` (`check`, `approve
  --stamp-hashes`, `preflight`, `verify`, and `report`) and added Section 15
  (`RAAML Analyses (FTA and FMEA)`). That section shows summary tables, control
  results, RPN values, `docs/70-validation/raaml/` paths, `build/air/raaml/`
  HTML links, and component traceability links. Added unit and Git hook tests in
  `tests/evolution/test_raaml_approvals.py` and
  `tests/handover/test_raaml_handover.py`.
- Extended `tools/air/evolve_review.py` to export `raaml_fta` and `raaml_fmea`
  requests and regeneration instructions in `build_handover_manifest`. Added
  `add_raaml_analyses` and `modify_raaml_analyses` patch fields, and rejected
  edits to protected fields. Validated connected RAAML YAML files and
  `element_links[]` when `--repo` is set through
  `validate_review_raaml_analyses` in `tools/air/raaml_integration.py`, and
  recorded RAAML changes in `change_report`. Extended
  `tools/air/code_fingerprint.py` and `tools/air/merge_reviews.py` to merge
  `approvals[]` and `comments[]` for each reviewer on `raaml_analyses[]` and
  report values that are not compatible. Added `VER_EVOLUTION_0008`, updated
  evolution specifications and `references/evolution-and-regeneration.md`, and
  added tests in `tests/evolution/test_raaml_evolution.py`.
- Updated `references/domain-taxonomy.md` to give each read-only `system_skill`
  one decision with 1:1 `skill_name` and `upstream_producer`. Recorded that
  equivalent `project_local` skills can use one decision unless one skill must
  have an isolated review. Updated `tools/air/generate_app.py` and
  `tools/air/install_target_hooks.py` (`format_display_path`) to write CLI paths
  relative to `<target>` (or `~`) with no absolute paths below `$HOME`. Updated
  `COMP_APP_0001`, `COMP_EVOLUTION_0001`, `VER_CORE_0005`, `VER_APP_0005`, and
  `VER_EVOLUTION_0004`, and added automatic tests in
  `tests/core/test_skill_structure.py`, `tests/app/test_html_app.py`, and
  `tests/evolution/test_install_target_hooks.py`.
- Updated `tools/air/code_fingerprint.py`, `tools/air/verify_approvals.py`, and
  `tools/air/handover_review.py` to calculate SHA-256 fingerprints for parsed
  components in Python, C, and C++ targets. Removed automatic line-range
  selection (`_extract_line_slice`). Reported explicit error messages when a
  Python, C, or C++ component is missing, has a different name, or identifies
  two or more items. Kept full-file SHA-256 fingerprints for non-code files
  (YAML, Markdown, shell, and CMake) and explicit `file` or `module` targets.
  Updated `SKILL.md`, `references/known-limitations.md`,
  `references/yaml-schema.md`, `COMP_EVOLUTION_0001`, `COMP_HANDOVER_0001`,
  `VER_EVOLUTION_0004`, and `VER_HANDOVER_0001`. Added `VER_EVOLUTION_0007` and
  end-to-end tests of Git hooks in
  `tests/evolution/test_component_approval_integration.py`.
- Updated `tools/air/handover_review.py` (`report`, `preflight`, and `verify`)
  to format Markdown lines to 80 columns with greedy prose packing. Added an
  optional `--orphan` flag for MyST `orphan: true` frontmatter. Recorded Sphinx
  (`docs-traceability-setup`), source-text, and STE integration steps in
  `SKILL.md`, `references/workflows.md`, `references/known-limitations.md`, and
  `references/refactoring-handover.md`, and added automated tests in
  `tests/handover/test_handover_review.py` and
  `tests/handover/test_sample_lifecycle.py`.
- Updated `tools/air/install_target_hooks.py`, `assets/templates/hooks/`,
  `SKILL.md`, `references/workflows.md`, and `references/yaml-schema.md` to
  examine `core.hooksPath`, symbolic links, and installed hooks before file
  changes (`--detect`). The script prevents automatic replacement and does not
  write through symbolic links. It prints portable shell snippets with
  `--print-snippet` (with no absolute paths below `$HOME`).
- Replaced single-reviewer `decided_by`, `free_text`, and `review.approval`
  fields with multi-reviewer `{ name, email }` `approvals[]`, `comments[]`, and
  `review.approvals[]` lists (`ADR_0009`, `SWR_SCHEMA_0004`).

### Fixed

- Added green `warning-box-approved` styling for impact warning boxes whose
  target decision is approved. Unapproved impact warning boxes keep the default
  warning colours (`COMP_APP_0001`, `VER_APP_0006`).
- Updated `assets/templates/app/styles.css` to apply `display: none !important`
  to all `[hidden]` elements. The browser does not show `#freeze-banner` or
  `#recovery-banner` when `hidden` is set. Made `#freeze-banner` small in frozen
  reviews and put its text in one `<span>` in `assets/templates/app/index.html`.
  Added automatic CSS and DOM banner tests in `tests/app/test_html_app.py`
  (`VER_APP_0005`, `VER_APP_0006`).
