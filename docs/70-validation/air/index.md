# AIR Validation Records

This directory (`docs/70-validation/air/`) stores the canonical Architectural
and Implementation Review (AIR) YAML files for this project.

## What These YAML Files Contain

Each YAML file in this folder is a standardized, versioned AIR specification
that records:

- Discovered architecture, current implementation choices, and repository
  evidence with confidence ratings.
- Independent agent recommendations, alternatives, trade-offs, and Mermaid
  diagrams.
- Explicit per-reviewer approvals and comments (`approvals[]` and `comments[]`
  with `{ name, email }`, `decided_at`, `approved_in_version`), review-level
  `review.approvals[]`, source fingerprints, and canonical `content_sha256`
  seals.
- Uncertainty registers, formal expansion requests for reviews
  (`review_evolution`), version history, refactoring handover status, and
  conformance records.

## Necessary Skill for These Files

Use the **`air`** agent skill (Architectural and Implementation Review) to read,
validate, evolve, and act on these YAML files:

- **Validate schema and approval integrity:** Run `scripts/validate_review.py`
  from the `air` skill against `assets/schemas/air-review.schema.json`.
- **Interactive review:** Use the `air` skill to generate the disposable,
  offline HTML application for reviews into `build/air/`. Save or export updated
  YAML outputs from that HTML application back into `docs/70-validation/air/`.
- **Multi-reviewer YAML and hooks:** Combine per-reviewer YAML files with
  `tools/air/merge_reviews.py`, and install `tools/air/install_target_hooks.py`
  in target repositories for signed approval commits and stale checks.
- **Evolution and refactoring handover:** Give frozen YAML files from this
  folder to the `air` skill for safe regeneration. Hand approved YAML files to a
  refactoring agent under the AIR handover contract.
