# Architecture — APP

Domain `APP`: Structural architecture for the disposable, offline HTML5
application for reviews.

```{arc} Disposable, offline HTML application for reviews
---
id: ARC_APP_0001
status: active
satisfies: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004,
  SWR_APP_0005, SWR_APP_0006
traces: >-
  ADR_0004, ADR_0005, ADR_0007, ADR_0008, ADR_0009, ADR_0010, ADR_0012,
  ADR_0013
---

This subsystem generates a client-side HTML5, CSS, and vanilla JavaScript
application for reviews in `build/air/` of the target project. It includes
deterministic offline Mermaid diagrams with diagnostics, horizontal scrolling
for wide diagrams, vendored Mermaid hydration for every diagram card, on-demand
drill-down controls and walkthrough views, native external documentation links
with relative URLs, and exports YAML into `docs/70-validation/air/` for
{need}`SYS_APP_0001`.
```
