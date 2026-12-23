# Components — APP

Domain `APP`: White-box component specifications for the disposable, offline
HTML5 templates and generator CLI.

```{comp} Offline HTML5 templates and generator for the review application
---
id: COMP_APP_0001
status: active
refines: ARC_APP_0001, ICD_APP_0001
satisfies: >-
  SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004, SWR_APP_0005,
  SWR_APP_0006, SWR_APP_0007
traces: >-
  ADR_0005, ADR_0007, ADR_0008, ADR_0009, ADR_0010, ADR_0012, ADR_0013,
  ADR_0014
---

`tools/air/generate_app.py` and `assets/templates/app/` satisfy
{need}`ARC_APP_0001`. The generator writes `air-link-data.js` and copies
`external-links.js` for native external documentation links. It accepts
`--needs-json`, `--sphinx-html-base`, `--doxygen-tagfile` or
`--doxygen-links-json`, `--doxygen-html-base`, and `--external-links`. It finds
`needs.json` and `links.json` under `<target>/build/` when map options are
omitted. It links need IDs, source paths, line ranges, symbols, evidence
entries, and related components with relative URLs and leaves missing maps
unchanged. The resolver does not link inside existing anchors, `<pre>`, `<svg>`,
buttons, or form controls. The generator checks canonical YAML (with `--repo`
evidence checks when `--repo` is set and `--skip-validate` is not set) and scans
tokens with `yaml.scan()` to reject `&`, `*`, `<<`, `!`, and multi-document
files. In non-strict mode it shows notices for Mermaid headers not in
`mermaid-offline.js` and skips the content linter. With `--strict-app`, it stops
on header errors, runs `tools/air/lint_diagrams.py` through Node.js, fails on
error diagnostics, and prints warnings as notices. It warns when an existing
`docs/70-validation/air/index.md` differs from the template, reads Git reviewer
`{ name, email }`, and writes disposable browser assets into `build/air/`. Its
CLI writes output paths relative to `<target>` (or `~`) and does not write
absolute paths below `$HOME`.

The client application draws Mermaid diagrams offline with `width` and `height`
SVG attributes, horizontal scrolling in `.diagram-box`, and vendored Mermaid
hydration through `renderMermaidBox` and `AirMermaid.renderDiagram` for every
diagram card. It preselects the current implementation separately from
recommendations, and segregates `project_content`, `project_integration`, and
`project_scaffolding`. It shows feedback notices for read-only system skills and
supports multi-reviewer approvals, comments, and freeze edit locks. Each
reviewer can remove their approval, remove their comments, or set an item back
to initial empty values. A report action removes all approvals and comments for
the active reviewer, and can set items with no active approval to initial empty
values. It keeps entries from other reviewers unchanged.

Impact warnings and the Relationships & Traceability section link decision IDs
to their decision views and show approved decision references in
`var(--success)`. Impact warning boxes for approved decisions use the green
success colours, and other impact warning boxes keep the default warning
colours.

The client application supports `AIR-EXP-*` drill-down requests and offline
`code_walkthroughs`. It also gives on-demand `raaml_fta` and `raaml_fmea`
controls with input panels on decision cards, evidence items, and the Expansion
and Freeze view. It fills the selected domain, decision ID, and code target
automatically and exports valid YAML into `docs/70-validation/air/`.

When `raaml_analyses[]` entries exist, `tools/air/generate_app.py` validates
them and generates HTML through `tools/air/raaml_integration.py` (with optional
`--raaml-bin`). It writes offline diagram data into `build/air/review-data.js`
and standalone HTML files into `build/air/raaml/`. The client application shows
a navigation view for RAAML Analyses (`data-view="raaml"` and count display)
with FTA and FMEA filter tabs and summary cards. Each card shows top event,
controls, failure mode type, RPN history, YAML path, standalone HTML link,
offline HTML and SVG diagrams, and symbol legends. Reviewer approvals and
comments stay locked during freeze. Element links move to decisions,
walkthroughs, connected RAAML analyses, or code drill-down steps, and decisions
and walkthroughs show opposite links to RAAML analyses.
```

```{comp} RAAML validation, HTML generation, and element link module
---
id: COMP_APP_0002
status: active
refines: ARC_APP_0001, ICD_APP_0001
satisfies: SWR_APP_0002, SWR_APP_0006
traces: ADR_0005, ADR_0012
---

`tools/air/raaml_integration.py` connects `air` to the `raaml` skill through
Python import or the `raaml` CLI with no absolute paths below `$HOME` for
{need}`ARC_APP_0001`. It validates closed `fta-1.0` and `fmea-1.0` YAML files
(with `TransferIn` and `TransferOut` subtrees) in
`<target>/docs/70-validation/raaml/` without edits to RAAML YAML. When
`--ensure-validation-dir` is set, it makes `<target>/docs/70-validation/raaml/`
and copies `assets/templates/validation-raaml-index.md`.

It generates scoped, offline HTML and SVG diagram parts (with symbols, legends,
and repository-relative source metadata) and writes standalone HTML files into
`<target>/build/air/raaml/`. It puts HTML-safe links from `element_links[]` in
diagram titles, descriptions, and transfer names, and rejects broken element,
decision, walkthrough, RAAML, or component targets.
```
