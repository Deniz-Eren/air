# AIR Validation Records

This directory (`docs/70-validation/air/`) stores the canonical Architectural
and Implementation Review (AIR) YAML files for this project.

## What These YAML Files Contain

Each YAML file in this folder obeys the standardized AIR Review YAML schema and
records:

- Discovered system architecture, current implementation choices, and repository
  evidence with confidence levels (`verified`, `documented`, `inferred`, or
  `unknown`).
- Independent agent alternatives, recommendations, trade-offs, and diagrams.
- Explicit approval records from the human (`decided_by`, `decided_at`,
  `approved_in_version`), review-level approval metadata, target `commit_ref`,
  and canonical integrity digests (`content_sha256`).
- Uncertainty registers, formal expansion requests (`review_evolution`), version
  history, refactoring handover readiness, and conformance records.

## Necessary Skill for These Files

Use the **`air`** agent skill (Architectural and Implementation Review) to
understand, validate, evolve, and execute refactoring from these YAML files:

- **Schema validation:** Validate files in this directory with the `air` skill
  validator (`scripts/validate_review.py`) and JSON Schema
  (`assets/schemas/air-review.schema.json`).
- **Interactive HTML review:** Generate the disposable HTML pages for reviews
  into `build/air/` with the `air` skill, and save exported YAML outputs back
  into `docs/70-validation/air/`.
- **Evolution and handover:** Give frozen YAML files from this folder to the
  `air` skill to regenerate the questionnaire without answer loss. Hand approved
  YAML files to a refactoring agent under the AIR handover contract.
