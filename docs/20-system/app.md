# System and Software Requirements — APP

Domain `APP`: Generated, offline HTML application for reviews, Mermaid diagrams,
decision controls, and YAML persistence.

```{sys} Generate an offline HTML application for reviews
:id: SYS_APP_0001
:status: active

AIR must generate a disposable, offline-capable HTML5, CSS, and vanilla
JavaScript application for reviews directly from the canonical YAML
specification.
```

```{swr} Preselect current implementation and export valid YAML
:id: SWR_APP_0001
:status: active
:derives: SYS_APP_0001

The review application must preselect the current implementation separately from
recommendations, support free-text responses, and export valid YAML for
{need}`SYS_APP_0001`.
```

```{swr} Write generated HTML review pages into build/air/
:id: SWR_APP_0002
:status: active
:derives: SYS_APP_0001
:traces: ADR_0005

AIR must write all generated HTML pages for reviews and disposable browser
assets into the `build/air/` directory of the target project for
{need}`SYS_APP_0001`.
```

```{swr} Target docs/70-validation/air/ for YAML outputs of the HTML application
:id: SWR_APP_0003
:status: active
:derives: SYS_APP_0001
:traces: ADR_0007

The generated HTML application for reviews must target `docs/70-validation/air/`
of the target project for its YAML outputs for {need}`SYS_APP_0001`. It must
guide the human and let the human save review and handover YAML files into that
folder.
```

```{swr} Support in-app drill-down requests and walkthrough views
:id: SWR_APP_0004
:status: active
:derives: SYS_APP_0001
:traces: ADR_0008

The generated HTML application for reviews must supply drill-down triggers on
evidence items and a drill-down request form for {need}`SYS_APP_0001`. That form
must accept files, symbols, line ranges, and mode, and write `AIR-EXP-*` entries
to YAML. After regeneration, the HTML application must show `code_walkthroughs`
with structural diagrams, line-by-line annotations, and implementation
alternatives offline.
```

```{swr} Segregate review category views in the HTML application
:id: SWR_APP_0005
:status: active
:derives: SYS_APP_0001
:traces: ADR_0010

The generated HTML application must group navigation, filter controls, and
dashboard status separately for `project_content`, `project_integration`, and
`project_scaffolding` domains for {need}`SYS_APP_0001`. It must also mark
decisions for read-only system skills (`artifact_scope.modifiable_locally:
false`) as upstream feedback only. Reviewers then record choices and comments
without local edits.
```

```{swr} Validate RAAML YAML and generate HTML diagrams with element links
:id: SWR_APP_0006
:status: active
:derives: SYS_APP_0001
:traces: ADR_0012

AIR must validate closed `fta-1.0` and `fmea-1.0` YAML files (with `TransferIn`
and `TransferOut` subtrees) in `<target>/docs/70-validation/raaml/` through the
`raaml` skill for {need}`SYS_APP_0001`. It must make
`<target>/docs/70-validation/raaml/` and its `index.md` file when
`--ensure-validation-dir` is set. It must generate offline HTML and SVG diagram
parts and standalone HTML files in `<target>/build/air/raaml/`. It must put
HTML-safe links from `element_links[]` in diagram element text and reject broken
link targets.
```

```{swr} Link external documentation from the HTML review application
:id: SWR_APP_0007
:status: active
:derives: SYS_APP_0001
:traces: ADR_0014

The generated HTML application for reviews must link need IDs, source paths and
line ranges, symbols, evidence entries, and related components to generated
Sphinx-Needs and Doxygen HTML pages for {need}`SYS_APP_0001`. It must accept
`--needs-json`, `--sphinx-html-base`, `--doxygen-tagfile` or
`--doxygen-links-json`, `--doxygen-html-base`, and `--external-links`. It must
auto-detect `needs.json` and `links.json` under `<target>/build/`. It must keep
relative URLs for offline `file://` operation and must not link inside existing
anchors, `<pre>`, `<svg>`, buttons, or form controls.
```
