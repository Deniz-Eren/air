# AIR Review Evolution and Regeneration Procedures

Initial AIR questionnaires often have gaps. Review evolution lets the human
request new domains, deeper questions, diagrams, corrections, or on-demand
source walkthroughs and keep all previous answers.

## 1. Expansion Request Categories and Kinds

The human submits AIR Expansion Requests (`AIR-EXP-*`) in the HTML review
application (`build/air/`) or in canonical YAML under
`<target>/docs/70-validation/air/`. Every request records a `type` and an
optional `kind`.

Supported `type` values:

- `add_domain`: Add an absent review domain and its questions.
- `add_section`: Add a new section inside an existing domain.
- `add_questions`: Add atomic questions to an existing domain and section.
- `expand_question`: Deepen explanation, evidence, options, or trade-offs.
- `drill_down_code`: Inspect specified files, classes, functions, or lines.
- `raaml_fta`: Start an on-demand RAAML Fault Tree Analysis (FTA) (`fta-1.0`)
  for an unwanted top event and its controls.
- `raaml_fmea`: Start an on-demand RAAML Failure Mode and Effects Analysis
  (FMEA) (`fmea-1.0`) for a component and failure mode classes.
- `investigate`: Examine unknown runtime or build behavior in the codebase.
- `add_visualisation`: Add or improve Mermaid diagrams.
- `revise_question`: Rewrite a question whose scope or wording is wrong.
- `correct_finding`: Fix an inaccurate observation or citation.
- `resolve_conflict`: Reconcile contradictory findings or decisions.
- `other`: Capture a natural-language request that does not fit above.

Supported `kind` values distinguish targeted updates:

- `expansion`: Missing or shallow coverage.
- `correction`: Incorrect findings or descriptions.
- `investigation`: Unknown implementation details.
- `decision_revision`: Human reconsideration of a previous choice.

Do not force the human to select technical labels. When the human writes a plain
request, classify its `type` and `kind` during regeneration.

## 2. Agent-Driven Expansion Discovery

Do not expect the human to list every technical question that is missing. For
example, the human can write: "The resource management examination is
insufficient."

Examine the repository independently to identify related gaps:

1. Inspect code paths for allocation, ownership, lifecycle, cleanup, failure
   recovery, memory, file handles, and hardware resources.
2. Separate unrelated choices into atomic decisions with stable IDs.
3. Explain every added question, diagram, or evidence item in the request
   `agent_response` field.

## 3. On-Demand Code Drill-Down (`drill_down_code`)

Initial reviews stay architectural and do not include `code_walkthroughs` by
default. Make a walkthrough only when the human submits a `drill_down_code`
request.

Each `drill_down_code` request supplies:

- `target.code_targets[]`: One or more `{ path, symbol, lines, kind }` entries.
- `request.drill_down_mode`:
  - `architectural_structure`: Class, module, and dependency relationships with
    Mermaid diagrams.
  - `function_overview`: Call flow, responsibility boundaries, and key branches.
  - `line_by_line`: Ordered `annotations[]` (`path`, `lines`, `code`,
    `explanation`, `observations`, `alternatives`) with implementation `options`
    for human approval.

Link each generated walkthrough (`AIR-CW-*`) to its source request through
`expansion_request_id`.

### 3.1 On-Demand RAAML FTA and FMEA (`raaml_fta`, `raaml_fmea`)

Initial reviews stay architectural and do not include FTA or FMEA work by
default. Do not make `<target>/docs/70-validation/raaml/` until the human
submits a `raaml_fta` or `raaml_fmea` expansion request. The
[`raaml`](https://github.com/Deniz-Eren/raaml) skill is based on OMG RAAML 1.1
and does not state conformance or compliance.

Structured `request.raaml_request` fields:

- **`raaml_fta`:** `unwanted_event` (required), optional `component_name`,
  `subdir` (for example `fta/telemetry-data-loss`), and `controls_to_examine[]`.
- **`raaml_fmea`:** `component_name` (required), optional `failure_modes[]`
  (`LossOfFunction`, `PartialFunction`, `IntermittentFunction`,
  `DelayedFunction`, `ExceedingFunction`, `DegradationOfFunction`,
  `UnintendedFunction`), `subdir` (for example `fmea/storage-writer`), and
  `rpn_scale_note`.

Directory and link rules:

- Make `<target>/docs/70-validation/raaml/index.md` from
  [validation-raaml-index.md](../assets/templates/validation-raaml-index.md).
- Keep closed `fta-1.0` files in `docs/70-validation/raaml/fta/<name>/` (with
  `TransferOut` subtrees in `subtrees/`) and `fmea-1.0` files in
  `docs/70-validation/raaml/fmea/<name>/`.
- Do not add custom keys to closed `fta-1.0` or `fmea-1.0` YAML files. Keep
  review metadata, `approvals[]`, `comments[]`, and diagram `element_links[]`
  (`decision`, `walkthrough`, `raaml_analysis`, or `component`) in
  `docs/70-validation/air/` (`raaml_analyses[]`, `AIR-RAAML-*`).
- Generate in-page diagrams and standalone HTML files in
  `<target>/build/air/raaml/`. See the [RAAML lifecycle
  sample](../assets/examples/raaml-lifecycle/README.md).

## 4. Formal Review Freeze and Handover Package

You can collect more than 1 expansion request before 1 regeneration cycle. After
the human completes all requests, freeze the review before regeneration.

During a freeze:

- Decision edits, comment entries, and walkthrough approvals stay locked.
- Existing human answers and comments stay unchanged.
- Recorded expansion requests stay visible for inspection.
- `review.integrity.content_sha256` seals the frozen YAML document.

Freeze and export a handover package from the HTML app or through the CLI:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" freeze \
  "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
  -o "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml" \
  --manifest \
  "<target>/docs/70-validation/air/air-review-v1.0-handover-manifest.yaml"
```

To build or re-export a handover package from an already frozen YAML file:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" handover \
  "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml" \
  -o "<target>/docs/70-validation/air"
```

The handover package holds the sealed frozen YAML and a standalone manifest
(`review_id`, `review_version`, `schema_version`, `skill_version`, `commit_ref`,
`content_sha256`, `pending_expansions`, and `regeneration_instructions`). A
regeneration agent can resume from this package without chat history.

## 5. Multi-Reviewer Merge and Approval Gates

When multiple reviewers submit separate YAML files in
`<target>/docs/70-validation/air/`, merge them before you freeze or regenerate:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/merge_reviews.py" \
  "<target>/docs/70-validation/air/alice.yaml" \
  "<target>/docs/70-validation/air/bob.yaml" \
  -o "<target>/docs/70-validation/air/air-review-v1.0.yaml"
```

`merge_reviews.py` keeps every `{ name, email }` entry in `approvals[]` and
`comments[]` across `decisions[]`, `code_walkthroughs[]`, and
`raaml_analyses[]`. When 2 reviewers select dispositions, statuses, or content
that are not compatible, the command exits with code `1`. Pass
`--allow-conflicts` only when you want to downgrade conflicted items to
`needs_reapproval`.

Commits that introduce newly approved items must carry a cryptographic Git
signature (`git commit -S`) whose signer email matches `reviewer.email`. When
source code or an approved YAML item changes later, `verify_approvals.py`
detects the stale hash and blocks the commit until you run:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/verify_approvals.py" \
  fix --repo "<target>"
```

## 6. Safe Answer-Preserving Regeneration

The regeneration agent makes a continuation of the previous review, not a
replacement. Obey these rules on every cycle:

1. Validate the frozen handover YAML with `scripts/validate_review.py`.
2. Re-examine `<target>` in read-only mode for every pending expansion request.
3. Write a YAML evolution patch with one or more of these keys:
   - `add_domains`, `add_sections`, and `add_project_diagrams`
   - `add_decisions` and targeted `modify_decisions` (`append_evidence`,
     `append_diagrams`, `append_options`, updated specification fields, or
     `require_reapproval: true`)
   - `supersede_decisions` (`old_id` and `new_decision`) when question meaning
     changes materially
   - `add_walkthroughs` and `modify_walkthroughs` for `drill_down_code` requests
   - `add_raaml_analyses` and `modify_raaml_analyses` for `raaml_fta` and
     `raaml_fmea` requests (the tool rejects edits to `approvals`, `comments`,
     `lifecycle`, or `expansion_request_id`)
   - `add_uncertainties`, `update_uncertainties`, and `new_issues_discovered`
   - `resolve_expansions` (`id`, `status`, `agent_response`, and optional `type`
     and `kind` classification)
4. Run `tools/air/evolve_review.py regenerate` to apply the patch and increase
   `review.version`. When `--repo` is set, the command validates repository
   evidence and connected RAAML YAML files through the
   [`raaml`](https://github.com/Deniz-Eren/raaml) skill (based on OMG RAAML
   1.1). This check validates `TransferIn` and `TransferOut` subtrees and
   `element_links[]`. Pass `--raaml-bin` when a custom `raaml` executable is
   necessary. The command calculates the 10-field `change_report` (with RAAML
   changes), validates `--previous`, and updates `<target>/build/air/` when
   `--generate-app` is set:

   ```bash
   "$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" regenerate \
     "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml" \
     "<patch.yaml>" \
     -o "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
     --generate-app --repo "<target>"
   ```

5. Do not change `human_decision` or remove an existing decision ID during
   regeneration. `evolve_review.py` rejects patches that change
   `human_decision`, `lifecycle`, or `introduced_in_version`.
6. **Examine added or changed diagrams visually (mandatory):** When a patch adds
   or changes diagrams, open `<target>/build/air/index.html` and
   `<target>/build/air/raaml/` (when available) in a browser. Make screenshots
   in a temporary directory in `<target>/build/air/` and examine each image
   directly. Make sure that each diagram shows a full SVG and stays in the page
   column. Make sure that there is no overlap on text from borders, arrows, or
   boxes. Make sure that all text is easy to read (see
   [questionnaire-design.md](questionnaire-design.md) Section 5.1).

   If a diagram has a defect, repair the source and regenerate
   `<target>/build/air/`. Make new screenshots and examine them again before
   handover. Remove temporary screenshots in `<target>/build/air/` after the
   review. If the platform has no browser or image viewer, start
   `tools/air/generate_app.py --strict-app` and examine
   `<target>/build/air/raaml/` (when available). Run
   `tools/air/lint_diagrams.py` (Node.js is required and the linter uses
   `assets/templates/app/mermaid-offline.js`) and examine the lint report
   instead of relying only on `viewBox` dimensions. Tell the human clearly that
   visual screenshot review did not occur.

   Use only the offline Mermaid subset: flowcharts and graphs with `TD`, `TB`,
   `LR`, `RL`, or `AUTO`. Sequence diagrams support arrows `->`, `->>`, `-->`,
   and `-->>`. Use `Note over A[,B]: text`, `stateDiagram`, and
   `stateDiagram-v2`. Do not use subgraphs or inner direction. Unsupported
   sequence blocks and state notes are rejected in strict mode and use the
   source-preview fallback in non-strict mode. Validate diagrams with
   `tools/air/lint_diagrams.py` and `--strict-app`.

## 7. Versioning, Superseded Decisions, and Change Reports

Increase `review.version` on every regeneration (`1.0` to `1.1`, `1.1` to
`1.2`). When a modification clarifies a question and keeps its meaning, keep the
same ID and human answer. When the meaning changes materially, add a new ID and
mark the previous decision `superseded` with `superseded_by`.

Every new `version_history[]` entry holds a `change_report` with 10 fields:

- `questions_added`
- `questions_modified`
- `questions_superseded`
- `questions_removed`
- `diagrams_changed`
- `evidence_added`
- `answers_preserved`
- `decisions_requiring_reapproval`
- `outstanding_expansion_requests`
- `new_issues_discovered`

You can calculate a standalone change report between 2 review files:

```bash
"$SKILL/scripts/air-python" "$SKILL/tools/air/evolve_review.py" diff \
  "<target>/docs/70-validation/air/air-review-v1.0.yaml" \
  "<target>/docs/70-validation/air/air-review-v1.1.yaml"
```

Always verify answer preservation independently with:

```bash
"$SKILL/scripts/air-python" "$SKILL/scripts/validate_review.py" \
  "<target>/docs/70-validation/air/air-review-v1.1.yaml" \
  --previous "<target>/docs/70-validation/air/air-review-v1.0-frozen.yaml"
```
