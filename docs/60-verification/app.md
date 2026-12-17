# Verification — APP

Domain `APP`: Verification items for the generated, offline HTML application for
reviews.

```{ver} Verify design of the interactive HTML application
:id: VER_APP_0001
:status: active
:tags: analysis
:verifies: SYS_APP_0001, SWR_APP_0001

Design analysis verifies that the HTML5 application architecture, preselection
rules, and YAML output flow satisfy {need}`SYS_APP_0001` and
{need}`SWR_APP_0001`.
```

```{ver} Verify output directory build/air/ for HTML reviews
:id: VER_APP_0002
:status: active
:tags: analysis
:verifies: SWR_APP_0002

Design analysis verifies that HTML review generation writes all disposable
review pages and browser assets into `build/air/` of the target project for
{need}`SWR_APP_0002`.
```

```{ver} Verify YAML outputs of the HTML application in docs/70-validation/air/
:id: VER_APP_0003
:status: active
:tags: analysis
:verifies: SWR_APP_0003

Design analysis verifies that the contract of the HTML review application
directs YAML outputs into `docs/70-validation/air/` of the target project for
{need}`SWR_APP_0003`.
```

```{ver} Verify in-app drill-down controls and walkthrough views
:id: VER_APP_0004
:status: active
:tags: analysis
:verifies: SWR_APP_0004

Design analysis verifies that the HTML application contract supplies evidence
drill-down triggers and a drill-down form that writes `AIR-EXP-*` YAML entries.
It also confirms offline views for `code_walkthroughs` for {need}`SWR_APP_0004`.
```

```{ver} Verify generator and output layout for the offline HTML application
:id: VER_APP_0005
:status: active
:tags: unit
:verifies: SYS_APP_0001, SWR_APP_0001, SWR_APP_0002, SWR_APP_0003

`HtmlAppGeneratorTests` in `tests/app/test_html_app.py` tests
`tools/air/generate_app.py` and `assets/templates/app/`. It examines YAML
checks, automatic `--repo` evidence checks, Git reviewer pre-fill, offline
output in `build/air/`, and `docs/70-validation/air/` output paths. It verifies
`yaml.scan()` rejection of `&`, `*`, `<<`, `!`, and multi-document YAML files,
plus Mermaid header notices and `--strict-app` errors.

It examines `--serve` HTTP output on `127.0.0.1`, token and path guards, and
offline `file://` isolation. It verifies relative CLI paths (with no absolute
paths below `$HOME`), `[hidden]` CSS rules, and small `#freeze-banner` CSS rules
for {need}`SYS_APP_0001`, {need}`SWR_APP_0001`, {need}`SWR_APP_0002`, and
{need}`SWR_APP_0003`.
```

```{ver} Verify client YAML codec, drill-down, freeze, and Mermaid
:id: VER_APP_0006
:status: active
:tags: integration
:verifies: SWR_APP_0001, SWR_APP_0003, SWR_APP_0004, SWR_APP_0005

`ClientJsRuntimeTests` in `tests/app/test_html_app.py` runs `yaml-codec.js`,
`mermaid-offline.js`, `state.js`, and `app.js` in Node.js. It examines YAML
round-trip validity, SHA-256 parity, preselection rules, category segregation,
and multi-reviewer records. It tests `drill_down_code` requests,
`code_walkthroughs` approvals, freeze edit locks, and offline SVG output. It
tests kept `FileSystemFileHandle` output (`Save`, `Ctrl+S`,
`showSaveFilePicker`, `showOpenFilePicker`, `IndexedDB`, and HTTP output) and
banner display for {need}`SWR_APP_0001`, {need}`SWR_APP_0003`,
{need}`SWR_APP_0004`, and {need}`SWR_APP_0005`.
```

```{ver} Verify RAAML validation, offline HTML generation, and element links
:id: VER_APP_0007
:status: active
:tags: unit
:verifies: SWR_APP_0006

`RaamlIntegrationTests` in `tests/app/test_raaml_integration.py` verifies
`tools/air/raaml_integration.py` for {need}`SWR_APP_0006`. It verifies backend
discovery (Python import, `RAAML_SKILL`, `RAAML_BIN`, and errors when `raaml` is
not installed) with no absolute paths below `$HOME`. It verifies
`docs/70-validation/raaml/` directory creation, symbolic link guards, closed
`fta-1.0` and `fmea-1.0` validation with `TransferIn` subtrees, and cyclic
transfer errors. It also verifies offline HTML and SVG parts, standalone output
in `build/air/raaml/`, HTML-safe element links, XSS safety, non-nested anchors,
and broken target rejection.
```

```{ver} Verify RAAML expansion controls and inputs in the HTML application
---
id: VER_APP_0008
status: active
tags: integration
verifies: SYS_APP_0001, SWR_APP_0001, SWR_APP_0003, SWR_APP_0004
---

`RaamlExpansionStateTests` and `RaamlExpansionAppUiTests` in
`tests/app/test_raaml_expansions_app.py` run `assets/templates/app/state.js` and
`assets/templates/app/app.js` in Node.js for {need}`SYS_APP_0001`,
{need}`SWR_APP_0001`, {need}`SWR_APP_0003`, and {need}`SWR_APP_0004`. They test
that initial reviews keep no default FTA or FMEA work. They test `raaml_fta` and
`raaml_fmea` controls on decision cards, evidence items, and the Expansion and
Freeze view. They also test that controls fill selected targets automatically,
show all seven failure mode classes of RAAML, lock edits during freeze, and
export valid `AIR-EXP-*` YAML for `docs/70-validation/air/`.
```
