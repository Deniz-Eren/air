# Full-Lifecycle AIR Sample Review (`pulse-telemetry`)

This directory holds a complete eight-phase AIR review example for a sample
C++20, Python, and CMake daemon named `pulse-telemetry`. Every artifact is valid
against [air-review.schema.json](../../schemas/air-review.schema.json) and holds
real SHA-256 seals that the AIR CLI tools generate.

## Lifecycle Artifacts

- **Phases 1 to 3 — [v1.0-initial.yaml](v1.0-initial.yaml):** Initial
  reconnaissance, Mermaid diagrams, comparisons, uncertainties, and pending
  questions.
- **Phases 4 to 5 — [v1.0-frozen.yaml](v1.0-frozen.yaml):** Multi-reviewer
  answers, two expansion requests, and a frozen SHA-256 seal.
- **Phase 5 — [v1.0-handover-manifest.yaml](v1.0-handover-manifest.yaml):**
  Standalone handover manifest for expansion regeneration.
- **Phase 5 — [v1.0-to-v1.1-patch.yaml](v1.0-to-v1.1-patch.yaml):** Evolution
  patch that adds `CONC-002`, `DIAG-CONC-001`, `AIR-CW-001`, and `AIR-UNC-002`.
- **Phase 5 — [v1.1-regenerated.yaml](v1.1-regenerated.yaml):** Regenerated v1.1
  review with preserved v1.0 answers and a 10-field change report.
- **Phase 6 — [v1.1-approved.yaml](v1.1-approved.yaml):** Sealed approved
  baseline with deferred `DATA-001` kept open.
- **Phase 8 — [v1.1-conformance-records.yaml](v1.1-conformance-records.yaml):**
  Conformance evidence for all six locally modifiable approved decisions.
- **Phase 8 — [v1.1-verified.yaml](v1.1-verified.yaml):** Verified specification
  with immutable approved decisions.

## What This Sample Shows

- **Category segregation:** Domains separate `project_content`,
  `project_integration` (`INTG-001`), and `project_scaffolding` (`SCAF-001`).
- **Read-only system skills:** `SCAF-001` marks `shared-lint` with
  `modifiable_locally: false` so Phase 7 excludes it from local edits and sends
  feedback to `shared-tooling-team`.
- **Preselection and recommendations:** `ARCH-001` preselects
  `opt_monolithic_loop` as current code and recommends `opt_bounded_queue`.
  `ERR-001` sets `spans_multiple: true` with `option_id: null`.
- **All key dispositions:** The sample records `accept_existing` (`TECH-001`),
  `change_to_option` (`ARCH-001`, `CONC-001`, `CONC-002`, `INTG-001`,
  `SCAF-001`), `custom_solution` (`ERR-001`), `defer` (`DATA-001`), and
  `requires_investigation` (`CONC-001` in v1.0).
- **Evolution and code drill-down:** `v1.0-frozen.yaml` records `AIR-EXP-001`
  (`expand_question`) and `AIR-EXP-002` (`drill_down_code` in `line_by_line`
  mode). Regeneration adds `CONC-002`, `DIAG-CONC-001`, `AIR-CW-001`, and
  `AIR-UNC-002`, and keeps all v1.0 answers and IDs.
- **Explicit unresolved items and conformance:** `DATA-001` stays `defer` in
  `v1.1-approved.yaml`. Phase 8 verifies all six local approved decisions and
  keeps `v1.1-approved.yaml` immutable.

## Reproduction Commands

Run these commands from the root of the `air` repository:

```bash
LIFE=assets/examples/lifecycle

# Validate every lifecycle YAML and v1.0 -> v1.1 answer preservation
scripts/air-python scripts/validate_review.py "$LIFE/v1.0-initial.yaml"
scripts/air-python scripts/validate_review.py "$LIFE/v1.0-frozen.yaml"
scripts/air-python scripts/validate_review.py "$LIFE/v1.1-regenerated.yaml" \
  --previous "$LIFE/v1.0-frozen.yaml"
scripts/air-python scripts/validate_review.py "$LIFE/v1.1-approved.yaml" \
  --strict-completion
scripts/air-python scripts/validate_review.py "$LIFE/v1.1-verified.yaml" \
  --strict-completion

# Generate the offline HTML review app into build/air-sample/
scripts/air-python tools/air/generate_app.py "$LIFE/v1.1-regenerated.yaml" \
  --output build/air-sample

# Run Phase 6 final report, Phase 7 preflight plan, and Phase 8 conformance
scripts/air-python tools/air/handover_review.py check \
  "$LIFE/v1.1-approved.yaml" --strict-completion
scripts/air-python tools/air/handover_review.py report \
  "$LIFE/v1.1-approved.yaml"
scripts/air-python tools/air/handover_review.py preflight \
  "$LIFE/v1.1-approved.yaml"
scripts/air-python tools/air/handover_review.py verify \
  "$LIFE/v1.1-approved.yaml" \
  --baseline "$LIFE/v1.1-approved.yaml" \
  --records "$LIFE/v1.1-conformance-records.yaml"
```
