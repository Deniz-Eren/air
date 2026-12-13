# Verification — APP

Domain `APP`: Verification items for the generated offline HTML review
application.

```{ver} Verify interactive HTML review application design
:id: VER_APP_0001
:status: active
:tags: analysis
:verifies: SYS_APP_0001, SWR_APP_0001

Design analysis verifies that the HTML5 application architecture, preselection
rules, and YAML export flow satisfy {need}`SYS_APP_0001` and
{need}`SWR_APP_0001`.
```

```{ver} Verify build/air/ HTML review output directory
:id: VER_APP_0002
:status: active
:tags: analysis
:verifies: SWR_APP_0002

Design analysis verifies that HTML review generation writes all disposable
review pages and browser assets into `build/air/` of the target project for
{need}`SWR_APP_0002`.
```

```{ver} Verify HTML YAML output targeting docs/70-validation/air/
:id: VER_APP_0003
:status: active
:tags: analysis
:verifies: SWR_APP_0003

Design analysis verifies that the HTML review application contract directs YAML
outputs into `docs/70-validation/air/` of the target project for
{need}`SWR_APP_0003`.
```
