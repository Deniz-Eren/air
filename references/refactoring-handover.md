# AIR Refactoring Handover Contract and Conformance Verification

This document defines the Phase 6 approval gate, the Phase 7 refactoring
handover contract, and the Phase 8 conformance verification procedures. Keep
this contract separate from initial read-only reconnaissance.

## 1. Phase 6: Review Completion and Approval Gate

Before you hand an AIR specification to a separate refactoring workflow, run the
completion checks in `tools/air/handover_review.py`:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" check \
  "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
  --strict-completion --repo "<target>"
```

The `check` command verifies:

- Strict JSON Schema and semantic validity from `scripts/validate_review.py`.
- Zero active (`pending` or `in_progress`) expansion requests.
- Non-empty `project.commit_ref` and at least one approved active decision.
- Zero dependency cycles and zero approved decisions that depend on an
  unresolved, deferred, rejected, or superseded decision.
- Fresh approval hashes against `<target>` when you supply `--repo` (for
  decisions, walkthroughs, annotations, and `raaml_analyses[]` with `TransferIn`
  subtrees in `docs/70-validation/raaml/`).
- Coverage across domains, categories (`project_content`, `project_integration`,
  and `project_scaffolding`), and `raaml_analyses[]`, plus evidence gaps and
  open uncertainties.

### Preserve Unresolved and Deferred Items

Never manufacture human approval to finish a review.

- Mark deliberately postponed choices as `disposition: defer` with
  `review_status: reviewed` and `approval_status: deferred`.
- Keep unreviewed or investigating choices explicitly `pending` or
  `requires_investigation`. Pass `--allow-unresolved` to `approve` only when you
  want to preserve unresolved items as unapproved.

### Seal the Approved Specification

Run `approve` to record `review.status: approved`, `review.approvals[]`,
`refactoring_handover.ready_for_handover: true`, `approved_at`, source and item
fingerprints, and `review.integrity.content_sha256`:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" approve \
  "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
  -o "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
  --repo "<target>" --stamp-hashes
```

Commit newly approved items with a cryptographic Git signature (`git commit -S`)
whose signer email matches `reviewer.email`.

### Final AIR Review Report

Generate the 15-section Final AIR Review Report with `report` (80-column
Markdown by default, or `--json`). Supply `--repo <target>` to read FTA control
gates and FMEA RPN values from `<target>/docs/70-validation/raaml/`. The CLI
finds `<target>` automatically when the YAML file stays in
`<target>/docs/70-validation/air/`. Pass `--orphan` to prepend MyST YAML
frontmatter (`orphan: true`, the MyST form of Sphinx `:orphan:` metadata) when
the report stays in a Sphinx docs tree outside `toctree`:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" report \
  "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
  --repo "<target>" \
  -o "<target>/docs/70-validation/air/air-review-v1.1-report.md"
```

The report includes 15 mandatory sections:

- Project overview, discovered architecture, and key design decisions.
- Approved decisions, deferred decisions, and rejected existing decisions.
- Major recommended changes, uncertainty register, and technical debt.
- Architectural risks, requirements and verification gaps, and review coverage.
- Outstanding issues, refactoring priorities, and RAAML analyses (based on OMG
  RAAML 1.1). The RAAML section shows FTA and FMEA summary tables, control
  results, RPN values, `docs/70-validation/raaml/` paths, `build/air/raaml/`
  HTML links, and component traceability links.

It separates findings and agent advice from human-approved choices and never
shows unresolved items as approved.

## 2. Phase 7: Refactoring Handover Contract

The approved, sealed YAML in `<target>/docs/70-validation/air/` is the sole
authoritative input to a separate refactoring agent. Do not rely on chat history
to reconstruct decisions.

### Pre-Implementation Gate (Before Code Changes)

The refactoring agent must not edit repository code until it completes these 10
steps:

1. Read the complete approved YAML specification.
2. Validate its schema, `content_sha256` digest, `project.commit_ref`, and
   approval freshness.
3. Identify contradictions or incompatible decision choices.
4. Map decision dependencies (`depends_on`, `impacts`, `related_decisions`) and
   unresolved dependencies.
5. Map affected requirements (`related_requirements`) and components
   (`related_components`).
6. Identify interface and contract changes.
7. Identify affected tests and verification checks.
8. Assess migration risks, compatibility risks, technical debt, and missing
   implementation details.
9. Segregate local actionable decisions from read-only upstream artifacts
   (`artifact_scope.modifiable_locally: false`).
10. Write a phased refactoring plan and get explicit human approval of that
    plan.

Run `preflight` to run the automated gate and generate the dependency-ordered
plan outline:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" preflight \
  "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
  --repo "<target>" \
  -o "<target>/docs/70-validation/air/air-refactoring-plan.md"
```

`preflight` formats Markdown output to 80 columns and accepts `--orphan` for
MyST `orphan: true` frontmatter in Sphinx targets. It exits with code `1` when
any handover blocker or dependency conflict exists. Its output sets
`human_plan_approval_required: true` and `ready_for_implementation: false` so
the agent waits for explicit human sign-off before code edits.

### Rules During Implementation

During refactoring, the implementation agent must:

- Treat approved local decisions as the authoritative target, and stop if a
  decision is contradictory or impossible to build as specified.
- Preserve existing requirements and behavior unless an approved decision
  explicitly changes them.
- Keep requirements traceability, unit tests, integration tests, and
  documentation current.
- Never implement deferred or unresolved decisions without human approval.
- Record each necessary refactoring deviation explicitly in Phase 8
  `conformance_records` (`deviated` or `partially_implemented` with explanatory
  `notes`). Keep the sealed `refactoring_handover` baseline immutable (record
  pre-handover `open_deviations` before sealing with `approve
  --open-deviation`).

### Read-Only System Skills and Upstream Feedback

Never edit read-only system skills locally. When a decision sets
`artifact_scope.modifiable_locally: false` (such as skills installed under
`.agents/skills/`), exclude it from local code changes. Keep its human choices,
comments, and `artifact_scope` provenance in the canonical YAML file. Send those
`preflight` entries to `artifact_scope.upstream_producer`.

### Interaction with Target-Repo Approval Hooks

During refactoring, edits to source files cited by `change_to_option` or
`custom_solution` decisions change their pre-refactoring source hashes. Keep the
approved YAML file as the immutable baseline for the refactoring branch. Do not
run `verify_approvals.py fix` on that baseline before Phase 8 conformance
verification ends.

## 3. Phase 8: Implementation Conformance Verification

After refactoring ends, verify the resulting repository independently against
the approved YAML specification across all eight verification dimensions:

1. Requirements traceability.
2. Architecture conformance.
3. Interface and contract conformance.
4. Build and dependency validation.
5. Automated unit and integration tests.
6. Security and reliability checks.
7. Documentation updates.
8. Outstanding deviations.

### Conformance Records and Status Rules

Record one entry in `implementation_verification.conformance_records[]` for each
locally modifiable approved decision whose disposition is not `not_applicable`:

```yaml
conformance_records:
  - decision_id: "ARCH-001"
    status: "implemented"
    evidence:
      - path: "src/runtime/event_loop.cpp"
        lines: "1-48"
        symbol: "BoundedQueue"
        kind: "source"
        summary: "Decoupled UDP reader and SQLite writer via bounded queue."
    notes: "Implemented with configurable 4096-frame capacity and tests."
```

Supported record statuses are `implemented`, `partially_implemented`,
`not_implemented`, and `deviated`. Every `implemented`, `partially_implemented`,
or `deviated` record must supply real repository evidence. Every `deviated`,
`partially_implemented`, or `not_implemented` record must supply non-empty
explanatory notes.

### Immutability Guard and Conformance Report

Run `verify` against the approved baseline YAML and the refactored repository.
`verify` formats `--report` Markdown to 80 columns and accepts `--orphan` for
MyST `orphan: true` frontmatter in Sphinx targets. Keep the temporary
`--records` file outside `docs/70-validation/air/` (for example in `build/air/`)
because the target `pre-commit` hook validates every review YAML file in
`docs/70-validation/air/`:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/handover_review.py" verify \
  "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
  --baseline "<target>/docs/70-validation/air/air-review-v1.1-approved.yaml" \
  --records "<target>/build/air/conformance-records.yaml" \
  --repo "<target>" \
  -o "<target>/docs/70-validation/air/air-review-v1.1-verified.yaml" \
  --report "<target>/docs/70-validation/air/air-conformance-report.md"
```

`verify` enforces these rules:

- **Strict decision immutability:** It verifies `compute_review_body_sha256` and
  all approved `human_decision`, `lifecycle`, `review.approvals`, walkthrough,
  and `raaml_analyses[]` records against `--baseline`. Never alter approved
  human choices to make an incomplete implementation look compliant.
- **Evidence existence:** With `--repo`, it confirms that every cited evidence
  path and every connected RAAML YAML file (with `TransferIn` subtrees) exists
  in the refactored repository.
- **Complete local coverage:** If a local approved decision in scope has no
  conformance record, `verify` marks it `unverified` and fails.
- **Read-only and deferred segregation:** Read-only upstream skills
  (`modifiable_locally: false`) and deferred or unresolved decisions stay in
  separate report sections. They never count as local conformance failures or as
  approved work.
- **Verification status:** `verified` requires every local approved decision in
  scope to be `implemented`. `verified_with_deviations` requires zero
  `not_implemented` or `unverified` items and at least one `deviated` or
  `partially_implemented` item. Any missing record, `not_implemented` item,
  missing evidence, or immutability violation sets status to `failed` and
  returns exit code `1`. Pass `--strict` to also fail on
  `verified_with_deviations`.
