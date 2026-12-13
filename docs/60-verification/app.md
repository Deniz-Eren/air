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
