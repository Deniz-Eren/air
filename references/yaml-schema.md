# AIR YAML Specification (Schema v1.0.0)

The canonical AIR Review YAML file is the single source of truth for each AIR
review. Each target project keeps its AIR review and approval YAML files in
`docs/70-validation/air/`. That folder also contains
`docs/70-validation/air/index.md` to explain the YAML files and name the `air`
skill. AIR generates the disposable HTML pages for reviews in `build/air/` of
the target project and directs HTML YAML exports back into
`docs/70-validation/air/`.

The machine-readable JSON Schema (Draft 2020-12) is in
[air-review.schema.json](../assets/schemas/air-review.schema.json). A full
sample review is in [sample-review.yaml](../assets/examples/sample-review.yaml).

## Independent Versioning

AIR versions four products separately:

- **`schema_version`** (for example `1.0.0`): Data contract version in
  `air-review.schema.json`.
- **`skill_version`** (for example `0.1.0`): Version of the AIR skill.
- **`review.version`** (for example `1.0`, `1.1`): Version of one project review
  across regeneration cycles.
- **Generated HTML application:** Disposable presentation output in
  `build/air/`.

## Top-Level Sections

| Key | Content |
| --- | --- |
| `schema_version` | Semantic version of the AIR YAML schema. |
| `skill_version` | Semantic version of the AIR skill. |
| `review` | Review ID, version, status, timestamps, integrity hash. |
| `project` | Project metadata, commit ref, languages, diagrams. |
| `domains` | Review domains, sections, and knowledge checks. |
| `decisions` | Independently reviewable design and code decisions. |
| `code_walkthroughs` | Optional on-demand code and structural walkthroughs. |
| `uncertainty_register` | Unknowns and unverified assumptions for the human. |
| `review_evolution` | Freeze state and AIR Expansion Requests (`AIR-EXP-*`). |
| `version_history` | Ordered review versions and change reports. |
| `refactoring_handover` | Handover readiness, priorities, risks, deviations. |
| `implementation_verification` | Records that map decisions to code evidence. |
| `extensions` | Optional project-specific custom data. |

## Decisions, Confidence, and Dispositions

Each entry in `decisions` keeps four concepts separate:

1. **`current_implementation`:** What exists in the repository today
   (`option_id` drives HTML preselection and stays `null` when unknown or
   multi-approach).
2. **`documented_intention`:** What project documentation states must exist.
3. **`inferred_rationale`:** What the agent infers without verified proof.
4. **`recommendation` and `human_decision`:** Independent agent advice and the
   explicit choice of the human reviewer.

### Evidence Confidence Values

- `verified`: Confirmed directly in source, configuration, build, or test files.
- `documented`: Stated in documentation without direct code confirmation.
- `inferred`: Deduced from structure or naming without explicit documentation.
- `unknown`: Repository artifacts do not confirm the choice.

Items marked `verified` or `documented` must include at least one `evidence`
record. Items with a preselected `current_implementation.option_id` must not use
`confidence: unknown`.

### Human Decision Dispositions

- `pending`: No human choice yet. Do not treat `pending` as approved.
- `accept_existing`: Keep the current implementation.
- `change_to_option`: Adopt another listed option (`selected_option_id`
  necessary).
- `custom_solution`: Use a human-written approach (`custom_solution` necessary).
- `defer`: Leave unresolved deliberately for a later decision.
- `not_applicable`: Mark the question outside the scope of this project.
- `requires_investigation`: Hold until the agent investigates more.

Only `accept_existing`, `change_to_option`, `custom_solution`, and
`not_applicable` permit `lifecycle.approval_status: approved`.

## Review Evolution and Freeze Rules

`review_evolution` tracks expansion requests (`AIR-EXP-001`, ...). Supported
request types are `add_domain`, `add_section`, `add_questions`,
`expand_question`, `drill_down_code`, `investigate`, `add_visualisation`,
`revise_question`, `correct_finding`, `resolve_conflict`, and `other`.

For `drill_down_code` requests, `target.code_targets` must list at least one
file, module, class, function, method, or line range. `request.drill_down_mode`
must be `architectural_structure`, `function_overview`, or `line_by_line`.
Initial reviews do not include `code_walkthroughs` by default. After a
`drill_down_code` request, the agent adds `code_walkthroughs` entries
(`AIR-CW-001`, ...) linked to `expansion_request_id` with Mermaid diagrams, code
`annotations` (mandatory for `line_by_line`), and `options`.

When `review.status` is `frozen`:

- `review_evolution.status` must also be `frozen`.
- At least one expansion request must have `processing.status` equal to
  `pending` or `in_progress`.
- The HTML application disables decision edits and exports a handover package.

When `review.status` is `approved` or `refactoring_handover.ready_for_handover`
is `true`, no `pending` or `in_progress` expansion requests can stay open.

## Cross-Project Standardization

Every object in `air-review.schema.json` uses `additionalProperties: false` so
every target project emits the same field names and types. Project-specific
custom data belongs only inside the optional `extensions` object on the root,
`project`, `domains[]`, or `decisions[]`.

## Approval Traceability

AIR enforces auditable approval records directly in the JSON Schema and
validator:

- **Per-decision approval:** An `approved` decision must have an approvable
  disposition (`accept_existing`, `change_to_option`, `custom_solution`, or
  `not_applicable`), non-empty `decided_by`, ISO-8601 `decided_at`, and
  `lifecycle.approved_in_version` present in `version_history`.
- **Review-level approval:** A review with `review.status: approved` must have
  `project.commit_ref`, `review.approval` (`approved_by`, `approved_at`, and
  `approved_version` equal to `review.version`), zero open expansion requests,
  and a verified `review.integrity.content_sha256` digest.
- **Frozen review integrity:** A `frozen` review must have `project.commit_ref`,
  `frozen_at`, at least one open expansion request, and a verified
  `content_sha256` digest.

## Validation Procedure

Validate a review YAML file with `scripts/validate_review.py`:

```bash
python3 scripts/validate_review.py path/to/air-review.yaml
```

Compute the canonical `content_sha256` digest before you seal a frozen or
approved review:

```bash
python3 scripts/validate_review.py path/to/air-review.yaml --print-sha256
```

Validate regeneration preservation against an earlier review version:

```bash
python3 scripts/validate_review.py v1.1.yaml --previous v1.0.yaml
```

Additional validator options:

- `--strict-completion`: Fails when an active decision has `pending` or
  `requires_investigation` disposition, `unreviewed`, `needs_investigation`, or
  `needs_reapproval` review status, or `pending` approval status.
- `--json`: Emit machine-readable JSON findings on standard output.
- `--schema <path>`: Validate against a custom JSON Schema file path instead of
  `assets/schemas/air-review.schema.json`.

The validator verifies JSON Schema compliance, unique IDs, and referential
integrity. It also validates dispositions, approvals, evidence, freeze state,
handover readiness, version increments, stable IDs, and preserved human answers.
Exit codes are `0` (valid), `1` (findings), and `2` (CLI or YAML error).

## Schema Versioning and Migration

- **Patch (`1.0.x`):** Clarify descriptions or tighten messages and keep valid
  YAML files valid.
- **Minor (`1.x.0`):** Add optional fields or enum values. Earlier files stay
  valid with no migration.
- **Major (`x.0.0`):** Change mandatory fields or semantics. Keep the earlier
  schema file and supply a migration script. The script reads the previous
  `schema_version`, writes the new `schema_version`, and keeps all decisions and
  IDs.
