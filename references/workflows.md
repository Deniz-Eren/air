# AIR Operating Workflows (Phases 1 to 8)

Execute AIR in eight ordered phases. All phases operate with one capable coding
agent. Optional specialist subagents can help during Phase 1 and Phase 5 when
the host platform supports them. Start all Python CLI tools for AIR with
`"$SKILL/scripts/air-python"`. That script selects `${AIR_PYTHON:-}`, then
`$SKILL/.venv/bin/python3`, and then `python3` on `PATH`.

## Phase 1: Project Reconnaissance (Read-Only)

Do not modify target source, config, build, test, or existing doc files.

1. Record the target `project.name`, `repository_path`, and `project.commit_ref`
   (`git rev-parse HEAD` when Git is present).
2. Inspect all applicable repository areas:
   - Repository layout, build systems, package manifests, and dependencies.
   - Requirements, specs, ADRs, and architecture docs.
   - Source code, interfaces, APIs, data models, and configuration.
   - Runtime flows, concurrency, logging, diagnostics, and error handling.
   - Security boundaries, secrets handling, auth, and input validation.
   - Unit and integration tests, CI/CD, static analysis, formatting, and
     deployment.
   - Build and project integration glue (`category: project_integration`):
     modular build files per folder instead of monoliths, and one test runner so
     no tests stay outside CTest. Also examine repository-wide file structure
     and style consistency.
   - Repository scaffolding and agent governance (`AGENTS.md`, embedded local
     skills, read-only system skills under `.agents/skills/`, helper scripts,
     Git hooks, and scaffolding manifests), kept segregated under `category:
     project_scaffolding`. Mark each system skill decision with
     `artifact_scope.ownership: "system_skill"`, `modifiable_locally: false`,
     `skill_name`, `installed_path`, and `upstream_producer`.
3. Cross-reference docs against actual source code. Flag contradictions,
   undocumented behavior, implicit choices, duplicated logic, weak abstractions,
   missing tests, and unknowns.
4. Build an internal inventory: architecture model, evidence catalog,
   uncertainty register, and preliminary decision register.
5. **Optional specialist subagents:** When available and useful, delegate read
   checks to focused roles (Architecture, Source Code, Requirements and
   Traceability, Security and Reliability, Testing). One coordinating agent
   merges all evidence and stays responsible for consistency.

## Phase 2: Independent Architectural Assessment

For each significant design area discovered in Phase 1:

1. Summarize the current approach, documented intent, and inferred rationale.
2. Identify project requirements, operating constraints, and technical debt.
3. Evaluate strengths and defects of the current implementation independently.
4. Identify realistic alternatives and compare trade-offs.
5. Formulate an independent recommendation and note when trade-offs are
   subjective (`subjective_tradeoff: true`).
6. Identify consequences of keeping or changing the choice, plus linked
   decisions (`depends_on`, `impacts`).

## Phase 3: Review YAML and HTML Generation

1. Make sure that `<target>/docs/70-validation/air/` is present.
2. If `<target>/docs/70-validation/air/index.md` is missing, copy
   [validation-air-index.md](../assets/templates/validation-air-index.md) there.
   When `<target>` uses Sphinx (`docs-traceability-setup`) or STE checks
   (`ste-writing-skill`), apply one integration setup from the subsection below.
3. Author the initial canonical YAML in
   `<target>/docs/70-validation/air/air-review-v1.0.yaml` that obeys
   [yaml-schema.md](yaml-schema.md), [domain-taxonomy.md](domain-taxonomy.md),
   and [questionnaire-design.md](questionnaire-design.md). Keep initial reviews
   at an architectural level. Do not include `code_walkthroughs` without a
   `drill_down_code` request, and do not make `docs/70-validation/raaml/`
   without a `raaml_fta` or `raaml_fmea` request.
4. Validate the YAML strictly and verify cited paths and line limits in
   `<target>`:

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
5. When `<target>` is a Git repository, examine installed Git hooks first in
   read-only mode (`--detect`):

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" "<target>" --detect
   ```

   If `--detect` reports no `core.hooksPath`, no symbolic links, and no
   installed non-AIR hooks, install the target approval hooks:

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" "<target>"
   ```

   If `<target>` has `core.hooksPath`, symbolic links, or non-AIR Git hooks, do
   not replace installed hook files. Print portable shell snippets (with no
   absolute paths below `$HOME`) and recommend manual snippet integration:

   ```bash
   "$SKILL/scripts/air-python" \
     "$SKILL/tools/air/install_target_hooks.py" --print-snippet
   ```

6. Generate the offline HTML application for reviews into `<target>/build/air/`
   from the validated YAML:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/generate_app.py" \
     "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
     --repo "<target>" --ensure-validation-dir
   ```

   The generator pre-fills reviewer `{ name, email }` from Git user
   configuration and directs YAML outputs back to
   `<target>/docs/70-validation/air/`. When `--repo` is set and
   `--skip-validate` is not set, it runs `--repo` evidence and line-limit checks
   automatically. It scans YAML tokens with `yaml.scan()` to reject `&`, `*`,
   `<<`, `!`, and multi-document YAML files. In non-strict mode it shows notices
   for Mermaid diagram headers not in `mermaid-offline.js` and skips the content
   linter.

   With `--strict-app`, it stops on header errors, runs
   `tools/air/lint_diagrams.py` content checks through Node.js, fails on error
   diagnostics, and prints warnings as notices. Node.js is required for strict
   content checks. It also warns when an existing
   `docs/70-validation/air/index.md` differs from the template.

   The offline Mermaid subset includes flowcharts and graphs with `TD`, `TB`,
   `LR`, `RL`, or `AUTO`. It includes sequence diagrams with arrows `->`, `->>`,
   `-->`, and `-->>`. It also includes `Note over A[,B]: text`, wrapped labels,
   stripped edge-label quotes, `stateDiagram`, and `stateDiagram-v2`. There are
   no subgraphs or inner direction. Unsupported sequence blocks and state notes
   are rejected in strict mode and use the source-preview fallback in non-strict
   mode. Validate diagrams with `tools/air/lint_diagrams.py` and `--strict-app`.

   When `raaml_analyses[]` is present, it validates each closed RAAML YAML file
   and `TransferIn` subtree through the
   [`raaml`](https://github.com/Deniz-Eren/raaml) skill (based on OMG RAAML
   1.1). It writes standalone HTML with `element_links[]` into
   `<target>/build/air/raaml/`. Pass `--raaml-bin` when a custom `raaml`
   executable is necessary. Add `--serve` (with optional `--port`) to operate
   `build/air/` on `127.0.0.1` and write validated YAML directly into
   `<target>/docs/70-validation/air/` without file selection. Offline `file://`
   operation stays available in `<target>/build/air/index.html`.

   For external documentation links, the generator writes `air-link-data.js` and
   copies `external-links.js`. It finds `needs.json` and `links.json` under
   `<target>/build/` when the map options are omitted. Use `--needs-json` and
   `--sphinx-html-base`, `--doxygen-tagfile` or `--doxygen-links-json` and
   `--doxygen-html-base`, or `--external-links` to set maps and relative URL
   bases explicitly. Keep relative bases for offline `file://` links. See
   [questionnaire-design.md](questionnaire-design.md) Section 8.
7. **Examine each generated diagram visually (mandatory):** Open
   `<target>/build/air/index.html` and `<target>/build/air/raaml/` HTML files
   (when available) in a browser at a desktop width (`1280x900` or `1440x900`).
   Make screenshots of each view with Mermaid or RAAML diagrams in a temporary
   directory in `<target>/build/air/`. Open each image directly and examine all
   five items in [questionnaire-design.md](questionnaire-design.md) Section 5.1.
   Make sure that each diagram shows a full SVG with no fallback box and stays
   in the page column. Make sure that there is no overlap on text from borders,
   arrows, or boxes. Make sure that links and text are clear.

   If a diagram has a defect, repair the source YAML and regenerate
   `<target>/build/air/`. Make new screenshots and examine them again until all
   diagrams have no defects. Remove temporary screenshots after the review. If
   the platform has no browser or image viewer, do not record visual inspection
   as completed. Examine RAAML HTML files in `<target>/build/air/raaml/` (when
   available). Run `tools/air/lint_diagrams.py` (Node.js is required, and it
   uses `mermaid-offline.js`) and `generate_app.py --strict-app`, and examine
   the lint report instead of relying only on `viewBox` dimensions. Tell the
   human clearly to examine the diagrams in a browser.

### Sphinx (`docs-traceability-setup`) and STE Integration

All Python CLI tools for AIR (`tools/air/yaml_format.py`) and the offline HTML
application (`assets/templates/app/yaml-codec.js`) export one standard YAML
layout. That layout uses 2-space indentation, double-quoted single-line strings,
literal `|` block scalars for multi-line text, and lines that do not wrap at 80
columns. Standard `diff` tools then show only human decision, comment, and
approval changes. Do not include AIR review YAML or RAAML YAML files in
80-column line-length or greedy prose-packing checks (`check_text.py`). Keep
those YAML files out of checks in `.editorconfig` and
`.docs-traceability-setup.yml`:

```ini
# In <target>/.editorconfig
[docs/70-validation/air/**.{yaml,yml}]
indent_size = 2
max_line_length = off

[docs/70-validation/raaml/**.{yaml,yml}]
indent_size = 2
max_line_length = off
```

```yaml
# In <target>/.docs-traceability-setup.yml
model:
  code_tag_exclude:
    - "docs/70-validation/air"
    - "docs/70-validation/raaml"
```

`model.code_tag_exclude` is for tag scans, line-length, and prose-packing
checks. It does not control Sphinx. A `conf.py` that spreads `CODE_TAG_EXCLUDE`
into `exclude_patterns` also excludes those paths from Sphinx when the patterns
are source-relative. To use the include-in-toctree option, remove that spread
and keep Sphinx exclusions separate.

Target projects that build docs with Sphinx (`-W`, default in
`docs-traceability-setup`) fail with `toc.not_included` if
`docs/70-validation/air/index.md`, `docs/70-validation/raaml/index.md` (when
present), or generated reports are not in `toctree` and not excluded. Generated
Markdown reports from `tools/air/handover_review.py` (`report`, `preflight`, and
`verify`) wrap lines to 80 columns with greedy prose packing. Those reports copy
verbatim project text and human comments from YAML, which can trigger STE
checks. Select one of these two setups:

1. **Add validation `index.md` files to Sphinx `toctree`:**

   If `<target>/docs/70-validation/index.md` exists, link `70-validation/index`
   from `<target>/docs/index.md`. Link `air/index` (and `raaml/index` when
   `docs/70-validation/raaml/` exists) from
   `<target>/docs/70-validation/index.md`. If `docs/70-validation/index.md` does
   not exist, add `70-validation/air/index` (and `70-validation/raaml/index`)
   directly to `<target>/docs/index.md`:

   ````markdown
   <!-- In <target>/docs/index.md -->
   ```{toctree}
   :maxdepth: 2

   70-validation/index
   ```

   <!-- In <target>/docs/70-validation/index.md -->
   ```{toctree}
   :maxdepth: 2

   air/index
   raaml/index
   ```
   ````

   Remove `CODE_TAG_EXCLUDE` from the `needs_model` import. Remove
   `*CODE_TAG_EXCLUDE` from `exclude_patterns` in
   `<target>/config/sphinx/conf.py` (or `<target>/docs/conf.py`). Sphinx then
   includes the validation files.

   When you write generated reports (`report`, `preflight`, or `verify`) into
   `docs/70-validation/air/` and do not add each report to `toctree`, pass
   `--orphan` to `tools/air/handover_review.py`. That flag prepends MyST YAML
   frontmatter (`---\norphan: true\n---`, the MyST form of Sphinx `:orphan:`
   metadata) so `sphinx-build -W` passes with default `myst_enable_extensions =
   ["colon_fence"]`.

2. **Exclude `70-validation/air` and `70-validation/raaml` from Sphinx,
   source-text, and STE checks:**

   - **Sphinx (`conf.py`):** Add `"70-validation/air"` and
     `"70-validation/raaml"` to `exclude_patterns` in
     `<target>/config/sphinx/conf.py` (or `<target>/docs/conf.py`):

     ```python
     exclude_patterns = [
         # ... existing entries ...
         "70-validation/air",
         "70-validation/raaml",
     ]
     ```

   - **Target pre-commit STE and source-text checks:** Add
     `docs/70-validation/air` and `docs/70-validation/raaml` to `exclude_paths`
     in `.agent-scaffolding.yml`:

     ```yaml
     exclude_paths: [docs/70-validation/air, docs/70-validation/raaml]
     ```

     The agent-scaffolding pre-commit hook reads `exclude_paths` and filters
     staged files before it invokes `ste_check.py` and `check_text.py`.
     `exclude_paths` does not affect direct `ste_check.py` or `check_text.py`
     invocations. To exclude AIR and RAAML documents from direct checks, omit
     them from the input list or edit the checker path list. This repository has
     no `tools/check_ste.py`.

   - **Optional `.editorconfig` exclusion:** If the target skips line-length
     checks on generated AIR and RAAML files, add:

     ```ini
     [docs/70-validation/air/**]
     max_line_length = off

     [docs/70-validation/raaml/**]
     max_line_length = off
     ```

   - **Direct `ste_check.py` scans:** Omit `docs/70-validation/air/` and
     `docs/70-validation/raaml/` from the input file list when you run
     `ste_check.py scan` on target docs.

## Phase 4: Human Review

1. Tell the human to open `<target>/build/air/index.html` in a browser, or start
   `tools/air/generate_app.py --serve` on `127.0.0.1` to write YAML directly.
2. The human reviews diagrams, evidence, and trade-offs, selects dispositions,
   and writes per-reviewer `comments` and `approvals` with `{ name, email }`.
   They then write updated YAML into `<target>/docs/70-validation/air/` with the
   top-bar `Save` button (`Ctrl+S`) or `Export YAML`. Supported browsers keep
   the selected `FileSystemFileHandle` after you write a file or open it with
   `showOpenFilePicker` (and in `IndexedDB` when the browser lets them do it).
3. Browser local storage is only a crash-recovery aid, not permanent storage.
4. **Multiple reviewers:** Different reviewers can keep separate YAML files in
   `<target>/docs/70-validation/air/`. Combine them into one file while you keep
   every reviewer approval and comment:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/merge_reviews.py" \
     "<target>/docs/70-validation/air/alice.yaml" \
     "<target>/docs/70-validation/air/bob.yaml" \
     -o "<target>/docs/70-validation/air/air-review-v1.0.yaml"
   ```

   If two reviewers chose conflicting dispositions for one decision, resolve the
   conflict or pass `--allow-conflicts` to downgrade that item to
   `needs_reapproval`.
5. **Continuation review (no expansion cycle):** To resume an `in_progress`
   review, load the latest YAML from `<target>/docs/70-validation/air/` into
   `<target>/build/air/index.html`. If `build/air/` is absent, regenerate it
   from that YAML and keep `review.version` and saved answers unchanged.

## Phase 5: Review Evolution Cycle

See [evolution-and-regeneration.md](evolution-and-regeneration.md) for the full
expansion, freeze, handover, and regeneration specification.

1. When the human finds missing domains, shallow questions, missing diagrams, or
   wrong findings, they submit AIR Expansion Requests (`AIR-EXP-*`). For deeper
   source inspection, the human starts `drill_down_code` (`code_targets` and
   `drill_down_mode`: `architectural_structure`, `function_overview`, or
   `line_by_line`). For on-demand safety or failure analysis, the human starts
   `raaml_fta` (unwanted top event and controls) or `raaml_fmea` (component and
   failure mode classes, based on OMG RAAML 1.1). They then freeze the review
   (`review.status: frozen`).
2. The human exports the frozen handover YAML (sealed with `content_sha256`) and
   handover manifest into `<target>/docs/70-validation/air/`, or runs:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" freeze \
     "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
     -o "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml" \
     --manifest \
     "<target>/docs/70-validation/air/air-review-v1.0-handover-manifest.yaml"
   ```

3. Validate the frozen handover YAML with `scripts/validate_review.py`.
4. Re-examine `<target>` independently for each pending request and find related
   gaps. For `raaml_fta` and `raaml_fmea` requests, make
   `<target>/docs/70-validation/raaml/` (with `index.md` from
   [validation-raaml-index.md](../assets/templates/validation-raaml-index.md)).
   Put closed `fta-1.0` files in `fta/<event-or-subsystem>/` (with `TransferOut`
   subtrees in `subtrees/`) and `fmea-1.0` files in
   `fmea/<component-or-subsystem>/`. Validate each RAAML YAML file with
   `tools/air/raaml_integration.py validate`. Write an evolution patch with new
   domains, sections, questions, evidence, diagrams, uncertainties,
   `code_walkthroughs`, and `add_raaml_analyses` (with `element_links[]`). Set
   each request status to resolved, deferred, rejected, or open.
5. Keep all previous question IDs and human answers unchanged. If the meaning of
   a question changes materially, supersede it (`supersede_decisions`) so the
   previous ID stays marked `superseded` with `superseded_by`.
6. Run `tools/air/evolve_review.py regenerate` to apply the patch and increase
   `review.version`. It writes the 10-field `change_report`, validates
   `--previous`, and updates `<target>/build/air/`:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" regenerate \
     "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml" \
     "<patch.yaml>" \
     -o "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
     --generate-app --repo "<target>"
   ```

7. **Examine added or changed diagrams visually (mandatory):** When regeneration
   adds or changes diagrams, open `<target>/build/air/index.html` and
   `<target>/build/air/raaml/` (when available) in a browser. Make temporary
   screenshots in `<target>/build/air/` and examine each image directly. Examine
   all five items in [questionnaire-design.md](questionnaire-design.md) Section
   5.1. If a diagram has a defect, repair the source and regenerate
   `<target>/build/air/`. Examine new screenshots again before handover, and
   remove temporary screenshots after the review. If the platform has no browser
   or image viewer, run `tools/air/lint_diagrams.py` (Node.js is required, and
   it uses `mermaid-offline.js`) and `generate_app.py --strict-app`, and examine
   the lint report. Tell the human clearly that visual screenshot review did not
   occur.
8. Return `<target>/build/air/index.html` for continued human review.

## Phase 6: Review Completion and Approval

See [refactoring-handover.md](refactoring-handover.md) for the full Phase 6 to
Phase 8 contract and CLI procedures.

1. Run `tools/air/handover_review.py check` on the review YAML in
   `<target>/docs/70-validation/air/`. Add `--strict-completion` to reject
   active `pending` or `requires_investigation` items while explicitly deferred
   items stay valid:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" check \
     "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
     --strict-completion --repo "<target>"
   ```

2. Examine unresolved decisions, incompatible dependencies, open expansion
   requests, domain coverage, evidence completeness, and open uncertainties.
3. Mark deferred items explicitly (`disposition`: `defer`, `review_status`:
   `reviewed`, `approval_status`: `deferred`). Pass `--allow-unresolved` to
   `approve` only when you deliberately keep unresolved items `pending`. Never
   fabricate human approval.
4. Record `review.approvals[]`, `project.commit_ref`, handover readiness, source
   and item fingerprints, and `content_sha256` with `approve`:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" approve \
     "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
     -o "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
     --repo "<target>" --stamp-hashes
   ```

5. Commit newly approved items with a cryptographic Git signature (`git commit
   -S`) whose signer email matches `reviewer.email`. Routine commits without new
   approvals stay unsigned. If a later edit changes an approved item, a
   connected RAAML YAML file (or `TransferIn` subtree), or cited source code,
   `pre-commit` blocks the commit. Run `tools/air/verify_approvals.py fix --repo
   "<target>"` and stage the invalidated YAML.
6. Write the 15-section final AIR report (wrapped to 80 columns, with Section 15
   for RAAML FTA and FMEA) with `handover_review.py report`. Pass `--repo
   "<target>"` to read FTA control gates and FMEA RPN values from
   `docs/70-validation/raaml/`. Add `--orphan` in Sphinx targets when the report
   is not in a `toctree`:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" report \
     "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
     --repo "<target>" \
     -o "<target>/docs/70-validation/air/air-review-v1.1-report.md"
   ```

## Phase 7: Refactoring Handover

1. Give the approved, sealed YAML in `<target>/docs/70-validation/air/` to the
   refactoring workflow.
2. Before code changes, run `tools/air/handover_review.py preflight` to validate
   the YAML and examine contradictions and dependencies. Map affected
   requirements, interfaces, and tests, and assess migration risks. Write an
   80-column refactoring plan (with optional `--orphan` for Sphinx targets), and
   get human approval before work starts:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" \
     preflight \
     "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
     --repo "<target>" \
     -o "<target>/docs/70-validation/air/air-refactoring-plan.md"
   ```

3. During refactoring, preserve current behavior unless an approved decision
   explicitly changes it. Record each deviation explicitly.
4. **Never modify read-only system skills locally.** When a decision sets
   `artifact_scope.modifiable_locally: false` (such as system skills installed
   under `.agents/skills/`), exclude it from local edits. Keep its approved
   choices, comments, and `artifact_scope` provenance in the same YAML file.
   Send that structured feedback to `artifact_scope.upstream_producer` later.

## Phase 8: Implementation Conformance Verification

1. Verify the refactored codebase against each approved decision in the YAML.
   Examine requirements traceability, architecture, interfaces, build systems,
   dependencies, automated tests, security, reliability, and documentation.
2. Run `tools/air/handover_review.py verify` with `--baseline`, `--records`, and
   `--repo` to record `implementation_verification.conformance_records`. Add
   `--orphan` when you write `--report` into a Sphinx docs tree outside
   `toctree`. Keep the `--records` file outside `docs/70-validation/air/` so
   target `pre-commit` checks validate only canonical review YAML files in that
   folder:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" verify \
     "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
     --baseline \
     "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
     --records "<target>/build/air/conformance-records.yaml" \
     --repo "<target>" \
     -o "<target>/docs/70-validation/air/air-review-v1.1-verified.yaml" \
     --report "<target>/docs/70-validation/air/air-conformance-report.md"
   ```

3. Produce the conformance report. Never alter approved decisions in the YAML to
   make an incomplete implementation look compliant.
