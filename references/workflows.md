# AIR Operating Workflows (Phases 1 to 8)

Execute AIR in eight ordered phases. All phases work with one capable coding
agent. Optional specialist subagents can help during Phase 1 and Phase 5 when
the host platform supports them.

## Phase 1: Project Reconnaissance (Read-Only)

Do not modify any target source, config, build, test, or existing doc file.

1. Record the target `project.name`, `repository_path`, and `project.commit_ref`
   (`git rev-parse HEAD` when Git is present).
2. Inspect all applicable repository areas:
   - Repository layout, build systems, package manifests, and dependencies.
   - Requirements, specs, ADRs, and architecture docs.
   - Source code, interfaces, APIs, data models, and configuration.
   - Runtime flows, concurrency, logging, diagnostics, and error handling.
   - Security boundaries, secrets handling, auth, and input validation.
   - Unit/integration tests, CI/CD, static analysis, formatting, and deployment.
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
6. Identify consequences of keeping versus changing the choice, plus linked
   decisions (`depends_on`, `impacts`).

## Phase 3: Review YAML and HTML Generation

1. Ensure `<target>/docs/70-validation/air/` exists.
2. If `<target>/docs/70-validation/air/index.md` is missing, copy
   [validation-air-index.md](../assets/templates/validation-air-index.md) there.
3. Author the initial canonical YAML in
   `<target>/docs/70-validation/air/air-review-v1.0.yaml` following
   [yaml-schema.md](yaml-schema.md), [domain-taxonomy.md](domain-taxonomy.md),
   and [questionnaire-design.md](questionnaire-design.md).
4. Validate the YAML strictly:

   ```bash
   python3 "$SKILL/scripts/validate_review.py" \
     "<target>/docs/70-validation/air/air-review-v1.0.yaml"
   ```

5. Generate the offline HTML review application into `<target>/build/air/` from
   the validated YAML. Confirm that the HTML export workflow targets
   `<target>/docs/70-validation/air/`.

## Phase 4: Human Review

1. Tell the human to open `<target>/build/air/index.html` in a browser.
2. The human reviews diagrams, evidence, and trade-offs, selects dispositions,
   writes free-text notes or extra requirements, and exports updated YAML into
   `<target>/docs/70-validation/air/`.
3. Browser local storage is only a crash-recovery aid, not permanent storage.

## Phase 5: Review Evolution Cycle

1. When the human finds missing domains, shallow questions, missing diagrams, or
   wrong findings, they submit AIR Expansion Requests (`AIR-EXP-*`) in the HTML
   app. They then freeze the review (`review.status: frozen`).
2. The human exports the frozen handover YAML (sealed with `content_sha256`)
   into `<target>/docs/70-validation/air/`.
3. Validate the frozen handover YAML with `scripts/validate_review.py`.
4. Re-examine `<target>` independently for every pending request, discover
   related gaps, add questions/evidence/diagrams, and mark requests resolved or
   explicitly open.
5. Keep all previous question IDs and human answers unchanged. If a question's
   meaning changes materially, add a new ID and mark the old item `superseded`
   with `superseded_by`.
6. Increment `review.version` (for example `1.0` to `1.1`), add a
   `version_history` entry with `change_report`, and validate transitions:

   ```bash
   python3 "$SKILL/scripts/validate_review.py" \
     "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
     --previous "<target>/docs/70-validation/air/air-review-v1.0.yaml"
   ```

7. Regenerate `<target>/build/air/` and return it for continued human review.

## Phase 6: Review Completion and Approval

1. Validate the completed review YAML in `<target>/docs/70-validation/air/`.
2. Check unresolved decisions, conflicting dependencies, open expansion
   requests, domain coverage, evidence completeness, and open uncertainties.
3. Keep unresolved or deferred items explicitly `deferred` or `pending`. Never
   fabricate human approval.
4. Record `decided_by`, `decided_at`, `approved_in_version`, `review.approval`,
   and `project.commit_ref`. Compute `content_sha256` with `--print-sha256`,
   write it to `review.integrity.content_sha256`, and re-validate.
5. Generate the final AIR review report covering overview, discovered
   architecture, approved/deferred/rejected decisions, uncertainties, technical
   debt, risks, coverage, and refactoring priorities.

## Phase 7: Refactoring Handover

1. Provide the approved, sealed YAML in `<target>/docs/70-validation/air/` to
   the refactoring workflow.
2. Before modifying code, the refactoring agent must validate the YAML and check
   contradictions and dependencies. It must map affected requirements,
   interfaces, and tests, assess migration risks, write a phased refactoring
   plan, and obtain human approval of that plan.
3. During refactoring, preserve current behavior unless an approved decision
   explicitly changes it. Record any deviation explicitly.

## Phase 8: Implementation Conformance Verification

1. Verify the refactored codebase against every approved decision in the YAML:
   requirements traceability, architecture, interfaces, builds, dependencies,
   unit and integration tests, security, reliability, and docs.
2. Populate `implementation_verification.conformance_records` with
   `implemented`, `partially_implemented`, `not_implemented`, or `deviated` and
   real code/test evidence.
3. Produce the conformance report. Never alter approved decisions in the YAML to
   make an incomplete implementation look compliant.
