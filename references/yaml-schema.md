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
| `domains` | Segregated domains (`category`), sections, knowledge checks. |
| `decisions` | Independently reviewable design and code decisions. |
| `code_walkthroughs` | Optional on-demand code and structural walkthroughs. |
| `raaml_analyses` | Optional on-demand RAAML FTA and FMEA records. |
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

### Artifact Scope and System Skill Provenance

Decisions can include an optional `artifact_scope` object to separate local
files from read-only upstream artifacts (such as `.agents/skills/`):

- `ownership`: `project_local` (`modifiable_locally: true`), `system_skill`
  (`modifiable_locally: false`, must have `skill_name`, `installed_path`, and
  `upstream_producer`), or `external_readonly` (`modifiable_locally: false`,
  must have `upstream_producer`).
- Optional metadata: `skill_version` and `upstream_communication_note`.
- When `artifact_scope` is omitted, the decision defaults to `project_local`
  (`modifiable_locally: true`). Approved choices and comments on `system_skill`
  decisions stay in the same canonical YAML file for communication to upstream
  skill producers rather than local modification.

## Review Evolution and Freeze Rules

`review_evolution` tracks expansion requests (`AIR-EXP-001`, ...). Supported
request types are `add_domain`, `add_section`, `add_questions`,
`expand_question`, `drill_down_code`, `raaml_fta`, `raaml_fmea`, `investigate`,
`add_visualisation`, `revise_question`, `correct_finding`, `resolve_conflict`,
and `other`.

For `drill_down_code` requests, `target.code_targets` must list at least one
file, module, class, function, method, or line range. `request.drill_down_mode`
must be `architectural_structure`, `function_overview`, or `line_by_line`.
Initial reviews do not include `code_walkthroughs` by default. After a
`drill_down_code` request, the agent adds `code_walkthroughs` entries
(`AIR-CW-001`, ...) linked to `expansion_request_id` with Mermaid diagrams, code
`annotations` (mandatory for `line_by_line`), and `options`.

For `raaml_fta` and `raaml_fmea` requests, `request.raaml_request` records
structured scope fields. A `raaml_fta` request must set `unwanted_event`, and a
`raaml_fmea` request must set `component_name`. Optional fields include `subdir`
(relative directory in `docs/70-validation/raaml/`), `controls_to_examine`,
`failure_modes` (the seven function failure classes of OMG RAAML 1.1), and
`rpn_scale_note`.

Initial reviews do not include `raaml_analyses` by default. After a RAAML
expansion request, the agent writes closed `fta-1.0` or `fmea-1.0` YAML files in
a clear directory in `docs/70-validation/raaml/` (such as
`fta/<event-or-subsystem>/` or `fmea/<component-or-subsystem>/`, with
`docs/70-validation/raaml/index.md` from
[validation-raaml-index.md](../assets/templates/validation-raaml-index.md)). The
agent then adds `raaml_analyses[]` entries (`AIR-RAAML-001`, ...) connected to
`expansion_request_id`, with `analysis_type` (`fta` or `fmea`) and `yaml_path`.
Optional fields include `yaml_sha256`, `transfer_yaml_paths`, `unwanted_event`,
`component_name`, `controls_assessed`, `targets[]`, `related_decisions[]`,
`element_links[]`, `lifecycle`, `approvals[]`, and `comments[]`. Each entry in
`element_links[]` uses `target_kind` (`decision`, `walkthrough`,
`raaml_analysis`, or `component`) with `target_id` or `code_target`. Note that
[`raaml`](https://github.com/Deniz-Eren/raaml) is based on OMG RAAML 1.1 and
does not report conformance.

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
`project`, `domains[]`, or `decisions[]`. All Python CLI tools
(`tools/air/yaml_format.py`) and the HTML application
(`assets/templates/app/yaml-codec.js`) export one standard YAML layout. That
layout uses 2-space indentation, double-quoted single-line strings, and literal
`|` block scalars. It does not wrap lines at 80 columns so `diff` shows only
human changes. Do not include YAML files for AIR reviews in 80-column
line-length or prose-packing checks.

## Approval Traceability and Multi-Reviewer Identity

AIR enforces auditable, per-reviewer approval records directly in the JSON
Schema and validator:

- **Reviewer identity (`$defs.actor`):** Every approval and comment carries a
  `reviewer` or `author` object with non-empty `name` and valid `email`. The
  HTML application and generators pre-fill this identity from `git config
  user.name` and `git config user.email`.
- **Multiple reviewers per item:** Reviews (`review.approvals[]`), decisions
  (`human_decision.approvals[]`, `human_decision.comments[]`), code walkthroughs
  (`code_walkthroughs[].approvals[]`, `comments[]`), code annotations
  (`annotations[].approvals[]`, `comments[]`), and RAAML analyses
  (`raaml_analyses[].approvals[]`, `comments[]`) each hold lists so different
  reviewers can approve or comment independently.
- **Per-decision approval:** An `approved` decision must have an approvable
  disposition (`accept_existing`, `change_to_option`, `custom_solution`, or
  `not_applicable`) and `lifecycle.approved_in_version` in `version_history`. It
  must also include at least one `approved` entry in `human_decision.approvals`
  with `{ name, email }` and ISO-8601 `decided_at`.
- **Walkthrough, annotation, and RAAML approval:** An `approved` walkthrough,
  annotation, or RAAML analysis must include at least one `approved` entry in
  its `approvals[]` list with `{ name, email }` and ISO-8601 `decided_at`.
- **Review-level approval:** A review with `review.status: approved` must have
  `project.commit_ref`, zero open expansion requests, and a verified
  `review.integrity.content_sha256` digest. It must also include at least one
  `review.approvals[]` entry with `reviewer` (`{ name, email }`), `approved_at`,
  and `approved_version` equal to `review.version`.
- **Frozen review integrity:** A `frozen` review must have `project.commit_ref`,
  `frozen_at`, at least one open expansion request, and a verified
  `content_sha256` digest.
- **Change fingerprints:** Evidence entries, `code_targets`, and `annotations`
  support optional `content_sha256` digests, and decision and walkthrough
  approvals support optional `item_sha256` digests so
  `tools/air/verify_approvals.py` detects edits. The schema also reserves
  optional `yaml_sha256` on `raaml_analyses[]` and optional `item_sha256` on
  RAAML approvals for later RAAML fingerprint verification.

## Component Identity and Line Ranges

Evidence entries (`evidence[]`, `evidence_examined[]`, and conformance
`evidence[]`), `code_targets[]`, `code_walkthroughs[].targets[]`,
`annotations[]`, `raaml_analyses[].targets[]`, and
`raaml_analyses[].element_links[].code_target` identify source items with
`path`, `symbol`, an optional component type, and `lines`:

- **Full `symbol` names:** Write full component names without outer spaces (for
  example `Outer.Inner.method` in Python, `ns::Class::method` in C or C++, or a
  `#define` or constant name).
- **Optional component type (`$defs.component_kind`):** Use `component_kind` on
  `evidence` and `annotations`, and `kind` on `code_targets`,
  `code_walkthroughs[].targets[]`, `raaml_analyses[].targets[]`, and
  `raaml_analyses[].element_links[].code_target`. Accepted values are `file`,
  `module`, `namespace`, `class`, `struct`, `union`, `enum`, `function`,
  `method`, `template`, `typedef`, `using`, `define`, `constant`, `block`,
  `other`, and `null`. Earlier YAML files without `component_kind` stay valid.
- **Single `lines` range (display only):** Keep `lines` as one 1-based range
  (`N` or `N-M`) where `1 <= start <= end`. Do not write comma-separated ranges
  in one `lines` value. Add one separate evidence or target entry for each
  separate range. `scripts/validate_review.py` checks that `1 <= start <= end`
  on every `lines` field. Approval verification does not select a line range
  automatically for source fingerprints.
- **Source fingerprint coverage:** `tools/air/code_fingerprint.py`,
  `tools/air/verify_approvals.py`, and `tools/air/handover_review.py` calculate
  SHA-256 fingerprints for parsed components in Python, C, and C++ targets. When
  a Python, C, or C++ component is missing, has a different name, or identifies
  two or more items, the tools show an error message. They do not select a line
  range automatically. Non-code files (such as YAML, Markdown, shell, and CMake)
  and explicit `file` or `module` targets keep full-file SHA-256 fingerprints.
  See [known-limitations.md](known-limitations.md).

## Combine Multi-Reviewer YAML and Approval Hooks (`tools/air/`)

Target repositories can keep multiple AIR YAML files in
`docs/70-validation/air/` from different reviewers and combine them with
`tools/air/merge_reviews.py`:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/merge_reviews.py" \
  alice.yaml bob.yaml -o merged.yaml
```

`tools/air/merge_reviews.py` keeps every per-user entry in `approvals[]` and
`comments[]`. It returns exit code `1` on disposition conflicts unless you pass
`--allow-conflicts`, which sets conflicting items to `needs_reapproval`.

Examine target-repository Git hooks first with
`tools/air/install_target_hooks.py <target> --detect`. When `<target>` has no
`core.hooksPath`, symbolic links, or non-AIR hooks, install the hooks
(`pre-commit`, `post-commit`, `pre-push`) with
`tools/air/install_target_hooks.py <target>`. If not, print portable shell
snippets with `--print-snippet` and add them manually:

- **`pre-commit` (`verify_approvals.py pre-commit`):** Validates staged AIR YAML
  and blocks commits when an approved YAML item, a cited Python, C, or C++
  component, or a non-code file changed. It also blocks commits when a Python,
  C, or C++ component is missing, has a different name, or identifies two or
  more items.
- **`fix` (`verify_approvals.py fix`):** Sets stale items to `needs_reapproval`
  (`approval_status: pending`, `approved_in_version: null`) and removes stale
  `approvals[]` and `comments[]`. Pass `--stamp-hashes` to write current
  `content_sha256` and `item_sha256` digests before approval commits. When a
  Python, C, or C++ component is missing, has a different name, or identifies
  two or more items, `--stamp-hashes` shows an error. It stops with status `1`.
- **`post-commit` (`verify_approvals.py post-commit`):** Verifies a valid GPG or
  SSH signature whose signer email matches `reviewer.email` only when a commit
  adds newly approved items. Unsigned or mismatched approval commits roll back
  with `git reset --soft HEAD~1` and keep staged files intact.
- **`pre-push` and CI (`verify_approvals.py verify-range <rev-range>`):**
  Verifies that every commit in the pushed range that adds new approvals has a
  valid matching signature.

## Validation Procedure

Validate a review YAML file with `scripts/validate_review.py` through
`scripts/air-python`. That script selects `${AIR_PYTHON:-}`, then
`$SKILL/.venv/bin/python3`, and then `python3` on `PATH`:

```bash
"$SKILL/scripts/air-python" "$SKILL/scripts/validate_review.py" \
  path/to/air-review.yaml --repo "<target>"
```

Compute the canonical `content_sha256` digest before you seal a frozen or
approved review:

```bash
"$SKILL/scripts/air-python" "$SKILL/scripts/validate_review.py" \
  path/to/air-review.yaml --print-sha256
```

Validate regeneration preservation against an earlier review version:

```bash
"$SKILL/scripts/air-python" "$SKILL/scripts/validate_review.py" \
  v1.1.yaml --previous v1.0.yaml
```

Additional validator options:

- `--repo <target>`: Make sure paths in `evidence[]`, `code_targets[]`,
  `annotations[]`, `raaml_analyses[]` (`yaml_path`, `transfer_yaml_paths`,
  `targets[]`, and `element_links[].code_target`), and conformance records are
  in `<target>`. Make sure RAAML YAML files are regular files inside a directory
  in `docs/70-validation/raaml/`. Make sure each `lines` range stays in the line
  limit of the target file.
- `--strict-completion`: Fails when an active decision has `pending` or
  `requires_investigation` disposition, `unreviewed`, `needs_investigation`, or
  `needs_reapproval` review status, or `pending` approval status.
- `--json`: Emit machine-readable JSON findings on standard output.
- `--schema <path>`: Validate against a custom JSON Schema file path instead of
  `assets/schemas/air-review.schema.json`.

The validator verifies JSON Schema compliance, unique IDs, and referential
integrity. It also validates dispositions, approvals, evidence, `lines` ranges
(`1 <= start <= end`), freeze state, handover readiness, version increments,
stable IDs, and preserved human answers. Exit codes are `0` (valid), `1`
(findings), and `2` (CLI or YAML error).

## Schema Versioning and Migration

- **Patch (`1.0.x`):** Clarify descriptions or tighten messages and keep valid
  YAML files valid.
- **Minor (`1.x.0`):** Add optional fields or enum values. Earlier files stay
  valid with no migration.
- **Major (`x.0.0`):** Change mandatory fields or semantics. Keep the earlier
  schema file and supply a migration script. The script reads the previous
  `schema_version`, writes the new `schema_version`, and keeps all decisions and
  IDs.
