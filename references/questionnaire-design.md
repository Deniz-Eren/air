# AIR Questionnaire Design and Visualization Rules

Obey these rules in Phase 3 and Phase 5 when you write `decisions` entries in
the canonical AIR Review YAML.

## 1. Atomic Decisions

Present each substantial design choice as one independent decision item. Do not
bundle two unrelated choices into one question. Every decision must populate all
mandatory fields from
[air-review.schema.json](../assets/schemas/air-review.schema.json):

- `id`, `domain`, `section`, `title`, `question`
- `context`, `why_it_matters`
- `current_implementation` (`summary`, `option_id`, optional `spans_multiple`)
- `evidence`, `documented_intention`, `inferred_rationale`, `confidence`
- `options` (`id`, `label`, `summary`, `advantages`, `disadvantages`,
  `consequences`, optional `is_other`)
- `recommendation` (`option_id`, `rationale`, optional `subjective_tradeoff`)
- `consequences` (`accept_existing`, `change`)
- `human_decision` (`disposition`, `selected_option_id`, `custom_solution`,
  `additional_requirements`, `approvals`, `comments`)
- `relationships` (`depends_on`, `impacts`, `related_decisions`,
  `related_requirements`, `related_components`)
- `lifecycle` (`review_status`, `approval_status`, `approved_in_version`,
  `introduced_in_version`, `last_modified_in_version`, optional `superseded_by`
  necessary when `superseded`)

## 2. Preselection Rules

- Set `current_implementation.option_id` to the option that accurately matches
  the repository today so the HTML application preselects it.
- Never assume the preselected current option is the recommended option.
- Set `current_implementation.option_id: null` when `confidence` is `unknown` or
  when the codebase mixes multiple approaches (`spans_multiple: true`). Explain
  the mixed state in `current_implementation.summary`.
- On initial generation, set `human_decision.disposition: pending` and
  `lifecycle.approval_status: pending` so nothing is pre-approved.

## 3. Alternatives and Recommendations

- Include realistic industry-standard and project-specific alternatives. Do not
  pad lists with artificial filler options.
- Add an `Other` option (`is_other: true`) when open-ended alternatives make
  sense. Every decision also supports `custom_solution` and multi-reviewer
  `comments` with `{ name, email }` author records.
- Base `recommendation.rationale` on actual project requirements, constraints,
  and evidence. Do not give generic textbook advice.
- Set `subjective_tradeoff: true` when reasonable engineers can disagree and
  explain the trade-off clearly.

## 4. Educational Explanations and Evidence

- Write `context` and `why_it_matters` for a project owner who wants a solid
  mental model of the system. Explain technical terms in project context.
- Support every `verified` and `documented` item with one or more `evidence`
  entries (`path`, `kind`, `summary`). For Python, C, and C++ source files,
  record full qualified `symbol` names (such as `Outer.Inner.method` or
  `ns::Class::method`) and optional `component_kind` (`function`, `method`,
  `class`, `struct`, `union`, `enum`, `namespace`, `template`, `typedef`,
  `using`, `define`, `constant`, `file`, `module`, `block`, or `other`).
- Keep `lines` as one 1-based range (`N` or `N-M`) with `1 <= start <= end`. Do
  not combine multiple ranges with commas in one `lines` string. Add a separate
  `evidence` or `code_targets` entry for each separate range.
- Never fabricate file paths, symbols, or line numbers.

## 5. Project-Specific Mermaid Visualizations

Add Mermaid diagrams in `project.diagrams`, `decisions[].diagrams`, and
`architecture_comparison.*.diagram_mermaid` whenever a diagram clarifies the
system. Supported diagram types are `system_architecture`, `component`,
`dependency`, `sequence`, `data_flow`, `state_machine`, `lifecycle`,
`deployment`, `comparison`, and `error_recovery`.

- Build diagrams from actual discovered components and flows, never generic
  placeholder boxes.
- Select flowchart direction to keep horizontal boxes to a minimum in the HTML
  column. Use `flowchart TD` for narrow or deep diagrams (at most 3 parallel
  nodes in one rank, or width <= depth). Use `flowchart LR` for shallow, wide
  diagrams (4 or more parallel nodes in one rank and depth <= 3).
- Divide long node text with `<br/>`. Put parallel nodes that are not connected
  into a vertical sequence with `~~~` and no subgraph. Do not put temporary test
  or item counts in diagrams.
- Quote node labels that contain parentheses, colons, or brackets (for example
  `A["EventLoop::step (UDP)"]`) so Mermaid renders cleanly offline. Edge labels
  `-->|label|` and `-->|"label"|` are equivalent. The renderer strips one outer
  pair of quotes.
- Use only the offline subset. Flowcharts and graphs use `TD`, `TB`, `LR`, `RL`,
  or `AUTO`. Sequence diagrams use arrows `->`, `->>`, `-->`, and `-->>`. Use
  `Note over A[,B]: text`, `stateDiagram`, and `stateDiagram-v2`. Do not use
  subgraphs or inner direction.
- Unsupported sequence blocks and state notes are rejected in strict mode and
  use the source-preview fallback in non-strict mode. Labels wrap automatically.
  Validate diagrams with `tools/air/lint_diagrams.py` and
  `tools/air/generate_app.py --strict-app` (Node.js is required for strict
  content checks).
- Add comparative diagrams for major architectural recommendations that show the
  current topology next to the recommended topology.

### 5.1 Mandatory Visual Inspection of Generated Diagrams

Do not use only Mermaid source text or YAML validation. After you generate
`<target>/build/air/` in Phase 3 or Phase 5, examine each new or changed diagram
before human handover:

1. **Start strict header and content checks:** Start `tools/air/generate_app.py
   --strict-app` on the review YAML. It stops on unsupported Mermaid headers or
   content errors before a fallback preview box shows. Run
   `tools/air/lint_diagrams.py` on the review YAML. Node.js is required for
   strict content checks. `lint_diagrams.py` runs `mermaid-offline.js` in
   Node.js.
2. **Make actual browser screenshots:** Open `<target>/build/air/index.html` and
   standalone HTML files in `<target>/build/air/raaml/` (when available) in a
   browser at a desktop width (`1280x900` or `1440x900`). Open each view that
   has diagrams (Dashboard, Decisions, Code Walkthroughs, and RAAML Analyses).
   Write temporary screenshots only in disposable `<target>/build/air/` (for
   example, `<target>/build/air/.visual-check/`). Do not commit screenshots to
   the repository.
3. **Examine each screenshot image directly:** Open each image with the image
   viewer of your platform and examine all five items:
   - **Correct SVG output:** Make sure that Mermaid shows a full SVG diagram
     with no fallback box or raw syntax. Make sure that RAAML diagrams show
     clear symbols, gates, and legends.
   - **Page fit:** Make sure that each diagram stays in the primary HTML column
     with no overflow out of its card.
   - **All text shown:** Make sure that you can see all text in each node, edge,
     subgraph title, RAAML box, badge, and legend. Borders, arrows, and adjacent
     boxes must not cause an overlap on text.
   - **Clear text:** Make sure that line breaks (`<br/>`), text length, text
     dimensions, and contrast keep all words easy to read.
   - **Correct layout and links:** Make sure that arrow directions, node groups,
     and RAAML element links agree with the system architecture.
4. **Repair and examine again:** If a diagram has a defect, repair the source
   YAML. Change between `TD` and `LR`, decrease text length, or add `<br/>`.
   Divide large diagrams, or put nodes in a vertical sequence with `~~~`.
   Validate the YAML and regenerate `<target>/build/air/`. Make new screenshots
   and examine them again until all diagrams have no defects. Remove temporary
   screenshots in `<target>/build/air/.visual-check/` after the review.
5. **Platforms without a browser:** If the platform has no browser or image
   viewer, do not record visual inspection as completed. Examine standalone HTML
   files for RAAML (with inline SVG) in `<target>/build/air/raaml/` on disk
   (when available). Mermaid diagrams stay as source text in
   `<target>/build/air/review-data.js`. Run `tools/air/lint_diagrams.py` and
   `tools/air/generate_app.py --strict-app`, and examine the lint report instead
   of relying only on `viewBox` dimensions. Node.js is required, and the linter
   runs `assets/templates/app/mermaid-offline.js` in Node.js.

   Tell the human clearly that visual screenshot review did not occur. Tell them
   to examine the diagrams in `<target>/build/air/index.html`.

## 6. On-Demand Code Drill-Downs

Initial reviews stay at an architectural level so they do not give the human too
much line-by-line code by default. Generate `code_walkthroughs` (`AIR-CW-*`)
only when the human submits a `drill_down_code` expansion request:

- **`architectural_structure`:** Show how specified source files, classes, or
  functions connect, with structural Mermaid diagrams and `options`.
- **`function_overview`:** Summarize control flow, state changes, error paths,
  and refactoring `options` for specified functions or methods.
- **`line_by_line`:** Supply ordered `annotations` (`path`, single-range `lines`
  `N` or `N-M` with `start <= end`, `code`, `explanation`, `observations`,
  `alternatives`, optional `symbol`, `component_kind`, `content_sha256`,
  `approvals`, and `comments`) and `options` linked to related decisions.
  Multiple reviewers can then inspect, comment on, and approve code changes.

## 7. On-Demand RAAML FTA and FMEA Diagrams

Generate `raaml_analyses[]` (`AIR-RAAML-*`) only after the human submits a
`raaml_fta` or `raaml_fmea` expansion request. The
[`raaml`](https://github.com/Deniz-Eren/raaml) skill is based on OMG RAAML 1.1
and does not state conformance or compliance.

- Store closed `fta-1.0` YAML in `docs/70-validation/raaml/fta/<name>/` (with
  `TransferOut` subtrees in `subtrees/`) and `fmea-1.0` YAML in
  `docs/70-validation/raaml/fmea/<name>/`.
- Never add custom link keys inside closed RAAML YAML files. Record
  `element_links[]` (`element_id`, `link_text`, `target_kind`, `target_id` or
  `code_target`) on the `raaml_analyses[]` entry in `docs/70-validation/air/`.
- During HTML generation, AIR puts HTML-safe links into the generated SVG and
  HTML diagram text in `<target>/build/air/` and `<target>/build/air/raaml/`.
- Examine every generated RAAML diagram visually with the Section 5.1 checklist
  before human handover.

## 8. External Documentation Links in the HTML Application

`tools/air/generate_app.py` writes external link data into
`<target>/build/air/air-link-data.js` and copies the `external-links.js`
resolver from `assets/templates/app/`. The application then links review text
offline with relative URLs. It links need IDs, repository source paths and line
ranges, symbols, evidence entries, and related components. It does not link
inside existing anchors, `<pre>`, `<svg>`, buttons, or form controls.

- **Automatic detection:** The generator finds `needs.json` nested under
  `<target>/build/` and finds `links.json` nested under `<target>/build/`. It
  prefers `build/docs/needs/needs.json` and `build/docs/doxygen/links.json` when
  both exist.
- **Sphinx-Needs links:** Use `--needs-json <path>` and `--sphinx-html-base
  <relative-url>` to set the map and URL base. The default base is
  `../docs/html`. The generator links a need ID to
  `<base>/<docname>.html#<need-id>` and keeps `external_url` values.
- **Doxygen links:** Use `--doxygen-tagfile <path>` or `--doxygen-links-json
  <path>` and `--doxygen-html-base <relative-url>` to set the source map and URL
  base. The default base is `../docs/doxygen`. A source path with a line range
  links to the Doxygen source page with a `#lNNNNN` anchor. An evidence symbol
  uses `file_symbols` (or `fileSymbols`) for its file when present. Ambiguous
  global symbols stay plain text.
- **Generic manifest:** Use `--external-links <json>` to add or override links.
  The JSON object accepts `needs`, `files`, `symbols`, and `file_symbols` (or
  `fileSymbols`) maps. It also accepts a `links` list with entries that have
  `kind` (`need`, `file`, `symbol`, or `file_symbol`), a target key, and `url`.
- **Offline operation:** Keep bases relative to `<target>/build/air/` so links
  work through `file://`. Do not use absolute paths or HTTP URLs for local
  documentation pages. Missing maps produce empty link data and leave review
  text unchanged. Regeneration overwrites `air-link-data.js` and `index.html`
  without duplicate script tags.
