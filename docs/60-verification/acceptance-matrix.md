# Traceability Matrix for Acceptance Criteria

This matrix links all 28 acceptance criteria from the inception specification to
normative traceability needs, implementation artifacts, automated tests, and
sample lifecycle records. For technical boundaries and mitigations, see
`references/known-limitations.md`.

## Summary Index

| ID | Criterion Summary | Primary Need |
| --- | --- | --- |
| AC-01 | Invoke skill on a repository | {need}`SYS_CORE_0001` |
| AC-02 | Run repository reconnaissance | {need}`SYS_CORE_0001` |
| AC-03 | Separate code and intent | {need}`SYS_CORE_0001` |
| AC-04 | Record evidence-backed findings | {need}`SYS_SCHEMA_0001` |
| AC-05 | Examine alternatives independently | {need}`SYS_CORE_0001` |
| AC-06 | Generate project-specific questions | {need}`SYS_CORE_0001` |
| AC-07 | Preselect current code separately | {need}`SWR_APP_0001` |
| AC-08 | Show alternatives and advice | {need}`SYS_APP_0001` |
| AC-09 | Generate Mermaid diagrams | {need}`SYS_APP_0001` |
| AC-10 | Generate offline HTML app | {need}`SYS_APP_0001` |
| AC-11 | Support free-text comments | {need}`SWR_APP_0001` |
| AC-12 | Save decisions to YAML | {need}`SYS_SCHEMA_0001` |
| AC-13 | Show coverage and review status | {need}`SYS_APP_0001` |
| AC-14 | Maintain uncertainty register | {need}`SYS_SCHEMA_0001` |
| AC-15 | Support dependencies and impact | {need}`SYS_SCHEMA_0001` |
| AC-16 | Support knowledge checks | {need}`SYS_APP_0001` |
| AC-17 | Submit expansion requests in app | {need}`SWR_APP_0004` |
| AC-18 | Support formal review freeze | {need}`SYS_EVOLUTION_0001` |
| AC-19 | Export expansion handover package | {need}`SYS_EVOLUTION_0001` |
| AC-20 | Support agent expansion discovery | {need}`SYS_EVOLUTION_0001` |
| AC-21 | Regenerate without answer loss | {need}`SWR_EVOLUTION_0001` |
| AC-22 | Keep stable IDs and history | {need}`SWR_EVOLUTION_0001` |
| AC-23 | Generate 10-field change reports | {need}`SWR_EVOLUTION_0001` |
| AC-24 | Validate regenerated app and YAML | {need}`SWR_SCHEMA_0001` |
| AC-25 | Seal approved decision specs | {need}`SYS_HANDOVER_0001` |
| AC-26 | Define handover contract | {need}`SYS_HANDOVER_0001` |
| AC-27 | Verify implementation conformance | {need}`SWR_HANDOVER_0001` |
| AC-28 | Run automated lifecycle tests | {need}`VER_HANDOVER_0002` |

## Detailed Traceability (`AC-01` through `AC-28`)

### AC-01 — Invoke Skill on a Software Repository

- **Criterion:** A reviewer can invoke the skill on a current software
  repository.
- **Needs:** {need}`SYS_CORE_0001`, {need}`SWR_CORE_0001`,
  {need}`SWR_SCHEMA_0003`, {need}`VER_CORE_0005`.
- **Artifacts:** `SKILL.md`, `references/workflows.md`,
  `assets/templates/validation-air-index.md`.
- **Tests:** `tests/core/test_skill_structure.py` (`SkillStructureTests`),
  `tests/handover/test_e2e_lifecycle.py` (`EndToEndLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`.

### AC-02 — Run Meaningful Repository Reconnaissance

- **Criterion:** The skill runs read-only repository reconnaissance across code,
  build, tests, docs, integration, and scaffolding.
- **Needs:** {need}`SYS_CORE_0001`, {need}`SWR_CORE_0004`,
  {need}`VER_CORE_0005`.
- **Artifacts:** `SKILL.md`, `references/workflows.md`,
  `references/domain-taxonomy.md`,
  `assets/templates/questionnaire-starter.yaml`.
- **Tests:** `tests/core/test_skill_structure.py` (`SkillStructureTests`),
  `tests/schema/test_validate_review.py` (`ValidateReviewTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`.

### AC-03 — Separate Implementation from Documented and Inferred Intent

- **Criterion:** The skill separates current code, documented intent, inferred
  rationale, and target future design.
- **Needs:** {need}`SYS_CORE_0001`, {need}`SYS_SCHEMA_0001`,
  {need}`VER_SCHEMA_0002`.
- **Artifacts:** `references/methodology.md`,
  `references/questionnaire-design.md`, `assets/schemas/air-review.schema.json`.
- **Tests:** `tests/schema/test_validate_review.py` (`ValidateReviewTests`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml` (`ARCH-001`,
  `CONC-001`, `DATA-001`).

### AC-04 — Make Evidence-Backed Findings

- **Criterion:** Significant findings cite repository paths, symbols, line
  ranges, and confidence labels (`verified`, `documented`, `inferred`,
  `unknown`).
- **Needs:** {need}`SYS_SCHEMA_0001`, {need}`SWR_SCHEMA_0001`,
  {need}`SWR_SCHEMA_0004`, {need}`VER_SCHEMA_0002`.
- **Artifacts:** `references/methodology.md`,
  `assets/schemas/air-review.schema.json`, `scripts/validate_review.py`,
  `tools/air/code_fingerprint.py`.
- **Tests:** `tests/schema/test_validate_review.py`
  (`test_verified_decision_without_evidence_fails_schema`),
  `tests/evolution/test_merge_and_approvals.py` (`ApprovalHooksTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`.

### AC-05 — Independently Examine Architectural Alternatives

- **Criterion:** The skill examines current architecture independently and
  supports structured side-by-side comparisons.
- **Needs:** {need}`SYS_CORE_0001`, {need}`SYS_SCHEMA_0001`,
  {need}`VER_CORE_0005`.
- **Artifacts:** `references/methodology.md`, `references/workflows.md`,
  `assets/schemas/air-review.schema.json`, `assets/templates/app/app.js`.
- **Tests:** `tests/schema/test_validate_review.py` (`ValidateReviewTests`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`
  (`ARCH-001.architecture_comparison`).

### AC-06 — Generate Project-Specific Review Questions

- **Criterion:** The skill structures each substantial decision as an atomic,
  independently reviewable question tied to project domains.
- **Needs:** {need}`SYS_CORE_0001`, {need}`SWR_CORE_0004`,
  {need}`SYS_SCHEMA_0001`, {need}`VER_SCHEMA_0002`.
- **Artifacts:** `references/questionnaire-design.md`,
  `references/domain-taxonomy.md`, `assets/schemas/air-review.schema.json`,
  `assets/templates/questionnaire-starter.yaml`.
- **Tests:** `tests/core/test_skill_structure.py` (`SkillStructureTests`),
  `tests/schema/test_validate_review.py` (`ValidateReviewTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`.

### AC-07 — Preselect Current Implementation Where Applicable

- **Criterion:** The review app preselects the current implementation separately
  from agent recommendations and supports unknown or multi-approach code.
- **Needs:** {need}`SYS_APP_0001`, {need}`SWR_APP_0001`, {need}`VER_APP_0006`.
- **Artifacts:** `references/questionnaire-design.md`,
  `assets/templates/app/state.js`, `assets/templates/app/app.js`,
  `scripts/validate_review.py`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_preselection_rules_separate_from_recommendation`),
  `tests/schema/test_validate_review.py`
  (`test_option_preselection_and_spans_multiple_rules`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml` (`ARCH-001`,
  `ERR-001`).

### AC-08 — Show Meaningful Alternatives and Recommendations

- **Criterion:** Each decision shows realistic options with advantages,
  disadvantages, consequences, an independent recommendation, and rationale.
- **Needs:** {need}`SYS_APP_0001`, {need}`SWR_APP_0001`, {need}`VER_APP_0005`.
- **Artifacts:** `references/questionnaire-design.md`,
  `assets/schemas/air-review.schema.json`, `assets/templates/app/app.js`.
- **Tests:** `tests/schema/test_validate_review.py` (`ValidateReviewTests`),
  `tests/app/test_html_app.py` (`HtmlAppGeneratorTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-initial.yaml`.

### AC-09 — Generate Project-Specific Mermaid Diagrams

- **Criterion:** The skill embeds project-specific Mermaid diagrams and outputs
  them offline as SVG in the HTML application.
- **Needs:** {need}`SYS_APP_0001`, {need}`SWR_APP_0004`, {need}`VER_APP_0006`.
- **Artifacts:** `assets/templates/app/mermaid-offline.js`,
  `assets/templates/app/app.js`, `assets/schemas/air-review.schema.json`,
  `tools/air/lint_diagrams.py`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_offline_mermaid_renderer_outputs_svg`),
  `tests/app/test_mermaid_lint.py`, `tests/handover/test_sample_lifecycle.py`
  (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml` (`DIAG-SYS-001`,
  `DIAG-ARCH-001`, `DIAG-CONC-001`, `DIAG-CW-001`).

### AC-10 — Generate a Functional Interactive HTML Application

- **Criterion:** AIR generates a disposable, offline HTML5, CSS, and vanilla
  JavaScript review application into `build/air/` directly from canonical YAML.
- **Needs:** {need}`SYS_APP_0001`, {need}`SWR_APP_0002`, {need}`SWR_APP_0003`,
  {need}`SWR_APP_0005`, {need}`VER_APP_0005`, {need}`VER_APP_0006`.
- **Artifacts:** `tools/air/generate_app.py`, `assets/templates/app/index.html`,
  `assets/templates/app/styles.css`, `assets/templates/app/app.js`,
  `assets/templates/app/state.js`.
- **Tests:** `tests/app/test_html_app.py` (`HtmlAppGeneratorTests`,
  `ClientJsRuntimeTests`).
- **Sample:** `assets/examples/lifecycle/README.md` (`generate_app.py` flow).

### AC-11 — Support Free-Text Answers and Additional Requirements

- **Criterion:** Reviewers can enter per-reviewer comments, custom solutions,
  and additional requirements on every decision.
- **Needs:** {need}`SWR_APP_0001`, {need}`SWR_SCHEMA_0004`,
  {need}`VER_APP_0006`.
- **Artifacts:** `assets/schemas/air-review.schema.json`,
  `assets/templates/app/state.js`, `assets/templates/app/app.js`,
  `tools/air/merge_reviews.py`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_multi_reviewer_approvals_comments_and_validation`),
  `tests/schema/test_validate_review.py`
  (`test_change_to_option_and_custom_solution_requirements`).
- **Sample:** `assets/examples/lifecycle/v1.0-frozen.yaml` (`ERR-001`,
  `ARCH-001`).

### AC-12 — Save Decisions to Valid YAML

- **Criterion:** Human decisions, comments, and approvals save to valid
  canonical YAML in `docs/70-validation/air/` with strict schema checks.
- **Needs:** {need}`SYS_SCHEMA_0001`, {need}`SWR_SCHEMA_0001`,
  {need}`SWR_SCHEMA_0002`, {need}`SWR_SCHEMA_0003`, {need}`SWR_APP_0003`,
  {need}`VER_SCHEMA_0002`, {need}`VER_APP_0006`.
- **Artifacts:** `assets/schemas/air-review.schema.json`,
  `scripts/validate_review.py`, `assets/templates/app/yaml-codec.js`,
  `tools/air/merge_reviews.py`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_yaml_codec_roundtrip_and_sha256_parity`),
  `tests/schema/test_validate_review.py` (`ValidateReviewTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-frozen.yaml`.

### AC-13 — Supply Review Coverage and Status Reports

- **Criterion:** The application and CLI show review status, domain and category
  completion, pending items, conflicts, and expansion counts.
- **Needs:** {need}`SYS_APP_0001`, {need}`SWR_APP_0005`,
  {need}`SYS_HANDOVER_0001`, {need}`VER_APP_0006`, {need}`VER_HANDOVER_0001`.
- **Artifacts:** `assets/templates/app/state.js`, `assets/templates/app/app.js`,
  `tools/air/handover_review.py`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_project_scaffolding_category_segregation_metrics`),
  `tests/handover/test_handover_review.py`
  (`test_final_report_covers_all_14_sections_and_separates_states`).
- **Sample:** `assets/examples/lifecycle/v1.1-approved.yaml`.

### AC-14 — Maintain an Uncertainty Register

- **Criterion:** AIR records open and resolved architectural unknowns with
  evidence examined, impact, and recommended investigation.
- **Needs:** {need}`SYS_SCHEMA_0001`, {need}`SWR_SCHEMA_0001`,
  {need}`VER_SCHEMA_0002`.
- **Artifacts:** `references/methodology.md`,
  `assets/schemas/air-review.schema.json`, `scripts/validate_review.py`,
  `assets/templates/app/app.js`.
- **Tests:** `tests/schema/test_validate_review.py`
  (`test_uncertainty_expansion_and_conformance_references`),
  `tests/evolution/test_evolve_review.py`
  (`test_patch_append_helpers_uncertainty_updates_and_error_paths`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml` (`AIR-UNC-001`,
  `AIR-UNC-002`).

### AC-15 — Support Decision Dependencies and Impact Analysis

- **Criterion:** Decisions list `depends_on`, `impacts`, and
  `related_decisions`, warn on conflicts, and mark reconsideration without
  automatic edits.
- **Needs:** {need}`SYS_SCHEMA_0001`, {need}`SYS_HANDOVER_0001`,
  {need}`VER_SCHEMA_0002`, {need}`VER_HANDOVER_0001`.
- **Artifacts:** `references/methodology.md`,
  `assets/schemas/air-review.schema.json`, `scripts/validate_review.py`,
  `assets/templates/app/state.js`, `tools/air/handover_review.py`.
- **Tests:** `tests/schema/test_validate_review.py`
  (`test_decision_relationships_and_superseded_rules`),
  `tests/handover/test_handover_review.py`
  (`test_check_readiness_blockers_dependencies_and_categories`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml` (`ARCH-001`,
  `CONC-001`, `CONC-002`).

### AC-16 — Support Knowledge Checks

- **Criterion:** Domains include optional knowledge checks with expected
  answers, source evidence, and reviewer responses that do not stop approval.
- **Needs:** {need}`SYS_APP_0001`, {need}`SYS_SCHEMA_0001`,
  {need}`VER_APP_0006`.
- **Artifacts:** `references/methodology.md`,
  `assets/schemas/air-review.schema.json`, `assets/templates/app/state.js`,
  `assets/templates/app/app.js`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_unfreeze_knowledge_check_general_expansion_and_paths`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.0-frozen.yaml` (`KC-ARCH-001`).

### AC-17 — Allow Expansion Requests from Within the HTML Application

- **Criterion:** Reviewers submit general expansion requests and
  `drill_down_code` requests directly from the HTML application into YAML.
- **Needs:** {need}`SYS_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0002`,
  {need}`SWR_APP_0004`, {need}`VER_APP_0006`, {need}`VER_EVOLUTION_0002`.
- **Artifacts:** `references/evolution-and-regeneration.md`,
  `assets/templates/app/state.js`, `assets/templates/app/app.js`,
  `assets/schemas/air-review.schema.json`.
- **Tests:** `tests/app/test_html_app.py`
  (`test_drill_down_walkthrough_and_freeze_edit_locking`,
  `test_unfreeze_knowledge_check_general_expansion_and_paths`).
- **Sample:** `assets/examples/lifecycle/v1.0-frozen.yaml` (`AIR-EXP-001`,
  `AIR-EXP-002`).

### AC-18 — Support Formal Review Freeze

- **Criterion:** A review freeze locks decision and walkthrough edits, keeps
  previous answers, leaves expansion requests visible, and seals
  `content_sha256`.
- **Needs:** {need}`SYS_EVOLUTION_0001`, {need}`SWR_SCHEMA_0002`,
  {need}`VER_EVOLUTION_0001`, {need}`VER_APP_0006`.
- **Artifacts:** `tools/air/evolve_review.py`, `assets/templates/app/state.js`,
  `scripts/validate_review.py`, `references/evolution-and-regeneration.md`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_freeze_seals_sha256_and_writes_handover_manifest`),
  `tests/app/test_html_app.py`
  (`test_drill_down_walkthrough_and_freeze_edit_locking`).
- **Sample:** `assets/examples/lifecycle/v1.0-frozen.yaml`.

### AC-19 — Generate a Usable Expansion Handover Package

- **Criterion:** AIR exports a self-contained frozen YAML and standalone
  handover manifest with integrity digest and regeneration instructions.
- **Needs:** {need}`SYS_EVOLUTION_0001`, {need}`VER_EVOLUTION_0001`.
- **Artifacts:** `tools/air/evolve_review.py`, `assets/templates/app/state.js`,
  `tools/air/verify_approvals.py`, `references/evolution-and-regeneration.md`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_handover_package_export_and_tamper_rejection`,
  `test_verify_approvals_allows_handover_manifest_and_blocks_bypass`).
- **Sample:** `assets/examples/lifecycle/v1.0-handover-manifest.yaml`.

### AC-20 — Support Agent-Driven Expansion Discovery

- **Criterion:** Regeneration identifies natural-language request types,
  examines related architectural gaps, and records agent responses and new
  findings.
- **Needs:** {need}`SYS_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0002`,
  {need}`VER_EVOLUTION_0001`.
- **Artifacts:** `references/evolution-and-regeneration.md`,
  `tools/air/evolve_review.py`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_resolve_classification_preapproved_rejection_and_cli_flags`,
  `test_full_evolution_regeneration_lifecycle_end_to_end`).
- **Sample:** `assets/examples/lifecycle/v1.0-to-v1.1-patch.yaml`.

### AC-21 — Regenerate the Questionnaire Without Loss of Previous Answers

- **Criterion:** Regeneration rejects patches that change `human_decision`,
  keeps every previous answer and walkthrough approval, and verifies
  `--previous`.
- **Needs:** {need}`SYS_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0001`,
  {need}`VER_EVOLUTION_0001`, {need}`VER_SCHEMA_0002`.
- **Artifacts:** `tools/air/evolve_review.py`, `scripts/validate_review.py`,
  `references/evolution-and-regeneration.md`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_regenerate_rejects_protected_fields_and_bad_patches`,
  `test_walkthrough_answers_preserved_and_removed_questions`),
  `tests/schema/test_validate_review.py`
  (`test_transition_checks_provenance_pending_notes_and_invalid_prev`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml`.

### AC-22 — Keep Stable Identifiers and Maintain Version History

- **Criterion:** Regeneration increases semantic review versions (`1.0` to
  `1.1`), keeps decision IDs stable, supports superseded links, and adds
  `version_history` entries.
- **Needs:** {need}`SWR_EVOLUTION_0001`, {need}`VER_EVOLUTION_0001`,
  {need}`VER_SCHEMA_0002`.
- **Artifacts:** `tools/air/evolve_review.py`, `scripts/validate_review.py`,
  `assets/schemas/air-review.schema.json`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_increment_review_version`,
  `test_full_evolution_regeneration_lifecycle_end_to_end`),
  `tests/schema/test_validate_review.py`
  (`test_version_history_order_current_and_references`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml`.

### AC-23 — Generate Regeneration Change Reports

- **Criterion:** Every regeneration records a 10-field `change_report` and
  supports standalone `evolve_review.py diff` reports.
- **Needs:** {need}`SWR_EVOLUTION_0001`, {need}`VER_EVOLUTION_0001`.
- **Artifacts:** `tools/air/evolve_review.py`, `assets/templates/app/app.js`,
  `assets/schemas/air-review.schema.json`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_diff_cli_outputs_yaml_and_json_change_report`,
  `test_full_evolution_regeneration_lifecycle_end_to_end`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml`
  (`version_history[1].change_report`).

### AC-24 — Validate Regenerated Applications and YAML

- **Criterion:** Regeneration validates schema, `--previous` answer
  preservation, and regenerated HTML assets in `build/air/`.
- **Needs:** {need}`SWR_SCHEMA_0001`, {need}`SWR_APP_0002`,
  {need}`SWR_EVOLUTION_0001`, {need}`VER_EVOLUTION_0001`, {need}`VER_APP_0005`.
- **Artifacts:** `scripts/validate_review.py`, `tools/air/evolve_review.py`,
  `tools/air/generate_app.py`.
- **Tests:** `tests/evolution/test_evolve_review.py`
  (`test_full_evolution_regeneration_lifecycle_end_to_end`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.1-regenerated.yaml`.

### AC-25 — Make a Final Approved Decision Specification

- **Criterion:** AIR validates completion, keeps deferred and unresolved items
  explicit, seals `review.status: approved` with `content_sha256`, supports
  signed approval commits, and writes the 14-section report.
- **Needs:** {need}`SYS_HANDOVER_0001`, {need}`SWR_SCHEMA_0002`,
  {need}`SWR_EVOLUTION_0003`, {need}`VER_HANDOVER_0001`,
  {need}`VER_EVOLUTION_0004`.
- **Artifacts:** `tools/air/handover_review.py`,
  `tools/air/verify_approvals.py`, `tools/air/install_target_hooks.py`,
  `references/refactoring-handover.md`.
- **Tests:** `tests/handover/test_handover_review.py`
  (`test_approve_seals_and_never_manufactures_approval`,
  `test_final_report_covers_all_14_sections_and_separates_states`),
  `tests/evolution/test_merge_and_approvals.py` (`ApprovalHooksTests`).
- **Sample:** `assets/examples/lifecycle/v1.1-approved.yaml`.

### AC-26 — Define a Clear Refactoring Handover Contract

- **Criterion:** AIR defines the 10-step pre-implementation gate, a phased plan
  outline in dependency order, necessary human approval of the plan, and
  exclusion of read-only system skills.
- **Needs:** {need}`SYS_HANDOVER_0001`, {need}`SWR_CORE_0004`,
  {need}`VER_HANDOVER_0001`.
- **Artifacts:** `references/refactoring-handover.md`,
  `tools/air/handover_review.py`, `SKILL.md`.
- **Tests:** `tests/handover/test_handover_review.py`
  (`test_preflight_handover_gate_phased_plan_and_readonly_segregation`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/v1.1-approved.yaml`.

### AC-27 — Support Subsequent Implementation Conformance Verification

- **Criterion:** AIR links every locally modifiable approved decision to
  post-refactoring evidence, blocks silent changes to approved decisions, and
  generates a conformance report.
- **Needs:** {need}`SWR_HANDOVER_0001`, {need}`VER_HANDOVER_0001`.
- **Artifacts:** `tools/air/handover_review.py`, `scripts/validate_review.py`,
  `references/refactoring-handover.md`.
- **Tests:** `tests/handover/test_handover_review.py`
  (`test_verify_conformance_immutability_evidence_and_statuses`,
  `test_validate_review_conformance_rules`).
- **Sample:** `assets/examples/lifecycle/v1.1-conformance-records.yaml`,
  `assets/examples/lifecycle/v1.1-verified.yaml`.

### AC-28 — Automated Tests for the Complete Lifecycle

- **Criterion:** Automated tests run Phases 1 through 8 on a real Git repository
  and verify all committed full-lifecycle sample artifacts and matrix links.
- **Needs:** {need}`VER_HANDOVER_0002`, {need}`VER_HANDOVER_0003`.
- **Artifacts:** `tests/handover/test_e2e_lifecycle.py`,
  `tests/handover/test_sample_lifecycle.py`, `assets/examples/lifecycle/`.
- **Tests:** `tests/handover/test_e2e_lifecycle.py`
  (`test_complete_eight_phase_air_lifecycle`),
  `tests/handover/test_sample_lifecycle.py` (`SampleLifecycleTests`).
- **Sample:** `assets/examples/lifecycle/README.md`.
