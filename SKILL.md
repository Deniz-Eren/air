---
name: air
description: >
  Architectural and Implementation Review (AIR) agent skill for independently
  examining existing software repositories, explaining architecture through a
  disposable offline HTML review application in build/air/, recording explicit
  human decisions in standardized YAML under docs/70-validation/air/, evolving
  reviews safely, and handing over approved specifications for refactoring. Use
  when a human wants to understand, review, approve, or refactor an AI-assisted
  or complex software repository.
license: MIT
compatibility: >
  Requires Git and Python 3.11+ with PyYAML and jsonschema-rs (or jsonschema)
  for YAML schema validation. Works with single-agent or multi-agent coding
  platforms and modern desktop browsers for the offline HTML review app.
metadata:
  author: Deniz Eren
  version: "0.1.0"
  schema_version: "1.0.0"
---

# air — Architectural and Implementation Review

`air` reverses conventional AI-assisted development. AIR examines an existing
repository in read-only mode and assesses its architecture independently. It
teaches the human owner how the system operates through an interactive HTML
application for reviews. Human choices stay in a standardized, versioned YAML
specification that guides later refactoring and conformance checks.

> **Scope:** The distributable skill consists of this `SKILL.md`,
> [references/](references/), [assets/](assets/), [scripts/](scripts/), and
> [tools/air/](tools/air/). `AGENTS.md` and `docs/` in the `air` repository
> govern development of `air` itself and are **not** instructions for target
> repositories.

In commands below, `$SKILL` is the directory that holds this `SKILL.md`, and
`<target>` is the root of the repository under review. Start Python CLI tools
for AIR with `"$SKILL/scripts/air-python"`. That script selects
`${AIR_PYTHON:-}`, then `$SKILL/.venv/bin/python3`, and then `python3` on
`PATH`.

## Core Principles

1. **Read-only discovery:** Do not edit source code, build files, configs, or
   existing docs during reconnaissance or review generation.
2. **Independent assessment:** Separate current code, documented intent,
   inferred rationale, independent recommendation, and desired future design.
3. **Evidence first:** Cite real file paths, symbols, and line numbers, and tag
   confidence as `verified`, `documented`, `inferred`, or `unknown`.
4. **Human ownership:** Present options and trade-offs. Never approve or alter
   human decisions silently.
5. **YAML as source of truth:** Generate disposable HTML from canonical YAML.
6. **Portable operation:** Run cleanly with one coding agent. Use optional
   specialist subagents only when the platform supports them and they add value.

Read [references/methodology.md](references/methodology.md) for full rules on
evidence, uncertainties, impact links, comparisons, and knowledge checks.

## Mandatory Target-Project Paths

Every target project reviewed with `air` uses these separated locations:

- **Enduring review and approval YAML (`<target>/docs/70-validation/air/`):** If
  `<target>/docs/70-validation/air/index.md` does not exist, make
  `<target>/docs/70-validation/air/` and copy
  [validation-air-index.md](assets/templates/validation-air-index.md) there.
  Keep all canonical review, frozen handover, per-reviewer, and approved YAML
  files in this folder. Multiple reviewers can keep separate YAML files in this
  folder and merge them with `tools/air/merge_reviews.py`.
- **On-demand RAAML YAML (`<target>/docs/70-validation/raaml/`):** Initial
  reviews stay architectural with no default FTA or FMEA work. When the human
  submits a `raaml_fta` or `raaml_fmea` expansion request, make this directory.
  Then copy
  [validation-raaml-index.md](assets/templates/validation-raaml-index.md) as
  `index.md`. Keep closed `fta-1.0` files in `fta/<event-or-subsystem>/` (with
  `TransferOut` subtrees in `subtrees/`) and `fmea-1.0` files in
  `fmea/<component-or-subsystem>/`. Do not add custom keys to closed RAAML YAML
  files. Keep approvals, comments, and `element_links[]` in
  `docs/70-validation/air/` (`raaml_analyses[]`). The
  [`raaml`](https://github.com/Deniz-Eren/raaml) skill is based on OMG RAAML 1.1
  and does not state conformance or compliance.
- **Disposable HTML application for reviews (`<target>/build/air/`):** Generate
  all HTML, CSS, JavaScript, bundled browser assets, and standalone RAAML HTML
  diagrams (`<target>/build/air/raaml/`) into `<target>/build/air/`. Direct all
  YAML output from the HTML app back into `<target>/docs/70-validation/air/`.
  All Python CLI tools (`tools/air/yaml_format.py`) and the HTML application
  (`assets/templates/app/yaml-codec.js`) export one standard YAML layout and do
  not wrap lines at 80 columns. Standard `diff` tools then show only human
  decision, comment, and approval changes.

### Sphinx (`docs-traceability-setup`) and STE Integration

Do not include AIR review YAML or RAAML YAML files in 80-column line-length or
prose-packing checks (`check_text.py`). Set `max_line_length = off` for
`docs/70-validation/air/**.{yaml,yml}` and
`docs/70-validation/raaml/**.{yaml,yml}` in `.editorconfig`. Add
`docs/70-validation/air` and `docs/70-validation/raaml` to
`model.code_tag_exclude` in `.docs-traceability-setup.yml` (when present).

`model.code_tag_exclude` is for tag scans, line-length, and prose-packing
checks. It does not control Sphinx. A `conf.py` that spreads `CODE_TAG_EXCLUDE`
into `exclude_patterns` also excludes those paths from Sphinx when the patterns
are source-relative. To use the include-in-toctree option, remove that spread
and keep Sphinx exclusions separate.

When `<target>` builds documentation with Sphinx (`docs-traceability-setup`) or
runs source-text and STE checks (`check_text.py`, `ste_check.py`), select one of
these two setups:

- **Include in Sphinx `toctree`:** Add `70-validation/index` to `{toctree}` in
  `<target>/docs/index.md`, with `air/index` and `raaml/index` in
  `docs/70-validation/index.md`. If `docs/70-validation/index.md` is absent, add
  `70-validation/air/index` and `70-validation/raaml/index` directly. Remove
  `CODE_TAG_EXCLUDE` from the `needs_model` import. Remove `*CODE_TAG_EXCLUDE`
  from `exclude_patterns` in `conf.py` so Sphinx does not exclude the validation
  files. Pass `--orphan` to `tools/air/handover_review.py` (`report`,
  `preflight`, and `verify`) for generated reports not in `toctree`. It adds
  MyST orphan frontmatter (`orphan: true`).
- **Exclude `70-validation/air` and `70-validation/raaml` from Sphinx and STE
  checks:** Add `"70-validation/air"` and `"70-validation/raaml"` to
  `exclude_patterns` in `<target>/config/sphinx/conf.py` (or
  `<target>/docs/conf.py`). Add `docs/70-validation/air` and
  `docs/70-validation/raaml` to `exclude_paths` in `.agent-scaffolding.yml`. The
  agent-scaffolding pre-commit hook reads `exclude_paths` and filters staged
  files before it invokes `ste_check.py` and `check_text.py`. `exclude_paths`
  does not affect direct `ste_check.py` or `check_text.py` invocations. To
  exclude AIR and RAAML documents from direct checks, omit them from the input
  list or edit the checker path list. This repository has no
  `tools/check_ste.py`.

See [references/workflows.md](references/workflows.md) for configuration
snippets and [references/known-limitations.md](references/known-limitations.md)
for boundaries.

## Operating Lifecycle

Read [references/workflows.md](references/workflows.md) for full phase steps.

### Phase 1: Project Reconnaissance (Read-Only)

Inspect `<target>` across code, configs, build definitions, tests, CI, security,
and documentation. Cross-reference documentation against actual code to uncover
contradictions, implicit decisions, technical debt, and unknowns. Select
applicable domains from
[references/domain-taxonomy.md](references/domain-taxonomy.md).

### Phase 2: Independent Architectural Assessment

For each substantial design area, evaluate the current approach independently,
compare realistic alternatives, and formulate a justified recommendation. Do not
assume the current stack or architecture must stay unchanged.

### Phase 3: Review YAML and HTML Generation

1. Make sure that `<target>/docs/70-validation/air/` and
   `<target>/docs/70-validation/air/index.md` exist.
2. Author the canonical review YAML in `<target>/docs/70-validation/air/` with
   [references/yaml-schema.md](references/yaml-schema.md) and
   [references/questionnaire-design.md](references/questionnaire-design.md)
   (starter:
   [questionnaire-starter.yaml](assets/templates/questionnaire-starter.yaml)).
3. Validate the YAML strictly against
   [air-review.schema.json](assets/schemas/air-review.schema.json) and verify
   repository paths and line ranges in `<target>`:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/scripts/validate_review.py" \
     "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
     --repo "<target>"
   ```

   Add `--check-symbols` with `--repo` to warn when a cited evidence `symbol` is
   absent from its `lines` range or enclosing definition. With `--repo`, each
   `relationships.related_components[]` path must exist in the repository.
   Findings print with severity and exit `1` only for error findings. Warnings
   do not fail validation.
4. When `<target>` uses Git, examine its Git hooks first in read-only mode:

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" "<target>" --detect
   ```

   If `<target>` has no `core.hooksPath`, no symbolic links, and no non-AIR
   hooks, install the target approval hooks:

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" "<target>"
   ```

   If `<target>` has `core.hooksPath`, symbolic links, or non-AIR Git hooks, do
   not replace them. Print portable shell snippets (with no absolute paths below
   `$HOME`) and recommend manual snippet integration:

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" --print-snippet
   ```

5. Generate the offline HTML application for reviews into `<target>/build/air/`
   from the templates in [assets/templates/app/](assets/templates/app/):

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/generate_app.py" \
     "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
     --repo "<target>" --ensure-validation-dir
   ```

   This command pre-fills reviewer `{ name, email }` from `git config user.name`
   and `git config user.email`. When `--repo` is set and `--skip-validate` is
   not set, the generator runs `--repo` evidence and line-limit checks
   automatically. It scans YAML tokens with `yaml.scan()` to reject `&`, `*`,
   `<<`, `!`, and multi-document YAML files. In non-strict mode it shows notices
   for Mermaid headers not in `mermaid-offline.js` and skips the content linter.
   With `--strict-app`, it stops on header errors, runs
   `tools/air/lint_diagrams.py` content checks through Node.js, fails on error
   diagnostics, and prints warnings as notices. Node.js is required for strict
   content checks.

   It also warns when an existing `docs/70-validation/air/index.md` differs from
   the template. The human opens `<target>/build/air/index.html` locally through
   `file://` and writes YAML back to `<target>/docs/70-validation/air/` with
   `Save` (`Ctrl+S`) or `Export YAML`. Add `--serve` (with optional `--port`) to
   operate `build/air/` on `127.0.0.1` and write validated YAML directly into
   `<target>/docs/70-validation/air/` without file selection.

   The generator also writes `air-link-data.js` and copies `external-links.js`
   for native external documentation links. Use `--needs-json <path>` and
   `--sphinx-html-base <relative-url>` to set the Sphinx-Needs map and URL base.
   The default base is `../docs/html`. The generator finds `needs.json` under
   `<target>/build/` when `--needs-json` is omitted.

   Use `--doxygen-tagfile <path>` or `--doxygen-links-json <path>` with
   `--doxygen-html-base <relative-url>` to set the Doxygen map and URL base. The
   default base is `../docs/doxygen`. The generator finds `links.json` under
   `<target>/build/` when both options are omitted.

   Use `--external-links <json>` to add a generic link manifest. The resolver
   keeps relative URLs for `file://` operation and links evidence entries and
   related components. It does not link text inside existing anchors, `<pre>`,
   `<svg>`, buttons, or form controls. It leaves text unchanged when a map is
   missing or a symbol is ambiguous. See
   [questionnaire-design.md](references/questionnaire-design.md) Section 8 and
   [known-limitations.md](references/known-limitations.md) Section 12.

   The offline Mermaid subset includes flowcharts and graphs with `TD`, `TB`,
   `LR`, `RL`, or `AUTO`. It includes sequence diagrams with arrows `->`, `->>`,
   `-->`, and `-->>`. It also includes `Note over A[,B]: text`, wrapped labels,
   stripped edge-label quotes, `stateDiagram`, and `stateDiagram-v2`. There are
   no subgraphs or inner direction. Unsupported sequence blocks and state notes
   are rejected in strict mode and use the source-preview fallback in non-strict
   mode. Validate diagrams with `tools/air/lint_diagrams.py` and `--strict-app`.
6. **Visual diagram review (mandatory before human handover):** Open
   `<target>/build/air/index.html` and standalone HTML files in
   `<target>/build/air/raaml/` (when available) in a browser at a desktop width.
   Make screenshots of each view with Mermaid or RAAML diagrams in a temporary
   directory in `<target>/build/air/`. Examine each image directly. Make sure
   that each diagram shows a full SVG with no fallback box and stays in the page
   column. Make sure that there is no overlap on text from borders, arrows, or
   boxes. Make sure that all text is easy to read.

   If a diagram has a defect, repair the source YAML and regenerate
   `<target>/build/air/`. Make new screenshots and examine them again until all
   diagrams have no defects. If the platform has no browser or image viewer,
   examine HTML files in `<target>/build/air/raaml/` (when available). Run
   `tools/air/lint_diagrams.py` (Node.js is required, and it uses
   `mermaid-offline.js`) and `tools/air/generate_app.py --strict-app`, and
   examine the lint report instead of relying only on `viewBox` dimensions. Tell
   the human clearly that visual screenshot review did not occur. See
   [questionnaire-design.md](references/questionnaire-design.md) and
   [workflows.md](references/workflows.md) for the full checklist.
### Phase 4: Human Review

The human opens `<target>/build/air/index.html`, inspects descriptions and
Mermaid diagrams, selects dispositions, adds per-reviewer `comments` and
`approvals` with `{ name, email }`, and writes updated YAML to
`<target>/docs/70-validation/air/`. Multiple reviewers can commit separate YAML
files and combine them with:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/merge_reviews.py" \
  "<target>/docs/70-validation/air/alice.yaml" \
  "<target>/docs/70-validation/air/bob.yaml" \
  -o "<target>/docs/70-validation/air/air-review-v1.0.yaml"
```

### Phase 5: Review Evolution Cycle

See [evolution-and-regeneration.md](references/evolution-and-regeneration.md)
for full expansion, freeze, handover, and regeneration rules.

Initial reviews stay at an architectural level and do not include line-by-line
code walkthroughs or RAAML analyses by default. When the human finds gaps or
areas for deeper analysis, they submit AIR Expansion Requests (`AIR-EXP-*`).
They use `drill_down_code` for source walkthroughs, `raaml_fta` for an unwanted
top event and its controls, and `raaml_fmea` for a component and failure mode
classes (based on OMG RAAML 1.1). They then freeze the review (`review.status:
frozen`) and export the handover YAML and manifest to
`<target>/docs/70-validation/air/` (or run `tools/air/evolve_review.py freeze` /
`handover`).

The agent examines `<target>` again and builds an evolution patch. For RAAML
expansions, it writes closed `fta-1.0` or `fmea-1.0` YAML in clear directories
under `<target>/docs/70-validation/raaml/` and links diagram elements through
`raaml_analyses[].element_links[]`. It runs `tools/air/evolve_review.py
regenerate --generate-app --repo "<target>"` to increase `review.version` and
write the 10-field `change_report`. This step preserves all previous IDs and
answers, validates `--previous` and connected RAAML YAML, and updates
`<target>/build/air/` and `<target>/build/air/raaml/`. When regeneration adds or
changes Mermaid or RAAML diagrams, do the mandatory visual review of diagrams in
`<target>/build/air/` again before human handover.

### Phase 6: Review Completion and Approval

See [refactoring-handover.md](references/refactoring-handover.md) for completion
gates, final reporting, handover preflight, and conformance rules.

Run `tools/air/handover_review.py check --strict-completion --repo "<target>"`
to verify zero open expansion requests, zero dependency conflicts, valid schema,
and complete coverage (with `raaml_analyses[]`). Leave deferred items explicitly
unresolved (`defer`). Seal the approved YAML with `tools/air/handover_review.py
approve --repo "<target>" --stamp-hashes` to record `review.status: approved`,
`review.approvals[]`, `refactoring_handover.ready_for_handover: true`, source,
RAAML YAML, and item fingerprints, and `review.integrity.content_sha256`. Sign
commits that add newly approved items (`git commit -S`) with a key whose email
matches `reviewer.email`. Generate the 15-section final AIR report (wrapped to
80 columns, with Section 15 for RAAML FTA and FMEA) with
`tools/air/handover_review.py report --repo "<target>"`. Add `--orphan` to write
MyST `orphan: true` frontmatter for Sphinx targets.

The target `pre-commit` hook blocks commits when an approved YAML item, a cited
component, or a non-code file changes. It also blocks commits when a connected
RAAML YAML file or `TransferIn` subtree changes. Commits also fail when a
Python, C, or C++ component is missing, renamed, or ambiguous. Run
`tools/air/verify_approvals.py fix --repo "<target>"` to set affected items to
`needs_reapproval` and remove stale `approvals` and `comments`. Then stage the
updated YAML.

### Phase 7: Refactoring Handover

Hand the approved YAML in `<target>/docs/70-validation/air/` to a separate
implementation workflow. Before code changes, run `tools/air/handover_review.py
preflight --repo "<target>"` (add `--orphan` for Sphinx targets) to validate the
YAML and inspect contradictions, dependencies, and migration risks. Exclude
read-only system skills (`modifiable_locally: false`), write a phased
refactoring plan, and get explicit human approval of that plan.

### Phase 8: Implementation Conformance Verification

Verify the refactored repository against the approved YAML specification across
requirements, architecture, interfaces, builds, tests, security, and docs. Run
`tools/air/handover_review.py verify --baseline <approved.yaml> --records
<records.yaml> --repo "<target>"` (add `--orphan` for Sphinx targets) to record
`implementation_verification.conformance_records`, produce the 80-column
conformance report, and verify that approved human decisions did not change.

## Example Natural-Language Invocations

- *"Run an AIR review on this repository and generate the HTML app."*
- *"Start an AIR review on `~/projects/my-service`."*
- *"Continue the in-progress AIR review in `docs/70-validation/air/` and refresh
  `build/air/`."*
- *"Validate `docs/70-validation/air/air-review-v1.0.yaml`."*
- *"Process the frozen AIR expansion requests in `docs/70-validation/air/` and
  regenerate `build/air/`."*
- *"Run an on-demand RAAML FTA for telemetry data loss and an FMEA for the
  storage writer."*
- *"Finalize and seal the approved AIR specification for refactoring handover."*
- *"Create a phased refactoring plan from the approved AIR YAML in
  `docs/70-validation/air/`."*

## Reference Map

- [methodology.md](references/methodology.md): Principles, confidence levels,
  uncertainties, impact links, comparisons, and knowledge checks.
- [workflows.md](references/workflows.md): Detailed steps for Phases 1 to 8.
- [domain-taxonomy.md](references/domain-taxonomy.md): Thirteen baseline domains
  segregated into `project_content`, `project_integration`, and
  `project_scaffolding` (with local and read-only system skills), extension
  packs, and stable decision IDs.
- [questionnaire-design.md](references/questionnaire-design.md): Atomic
  questions, preselection, alternatives, evidence, and Mermaid diagrams.
- [yaml-schema.md](references/yaml-schema.md): Schema v1.0.0, strict rules,
  approval traceability, validation CLI, and migrations.
- [evolution-and-regeneration.md](references/evolution-and-regeneration.md):
  Expansion requests, `drill_down_code` walkthroughs, on-demand `raaml_fta` and
  `raaml_fmea` expansions, freeze and handover packages, `evolve_review.py`
  regeneration, and change reports.
- [refactoring-handover.md](references/refactoring-handover.md): Phase 6
  completion checks and final reporting, Phase 7 refactoring handover contract
  and preflight gate, and Phase 8 conformance verification
  (`handover_review.py`).
- [known-limitations.md](references/known-limitations.md): Verified technical
  boundaries and practical mitigations for browser persistence, offline SVG
  output, source fingerprints, hooks, and runtime dependencies.
- [lifecycle sample](assets/examples/lifecycle/README.md): Complete eight-phase
  sample review (`v1.0` through freeze, regeneration, approval, and conformance)
  for `pulse-telemetry`.
- [RAAML lifecycle sample](assets/examples/raaml-lifecycle/README.md):
  End-to-end `raaml_fta` and `raaml_fmea` expansion, regeneration, offline HTML,
  and Section 15 report sample for `pulse-telemetry-raaml`.
