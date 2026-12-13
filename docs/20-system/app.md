# System and Software Requirements — APP

Domain `APP`: Generated interactive offline HTML review application, Mermaid
diagrams, decision controls, and YAML persistence.

```{sys} Generate an offline interactive HTML review application
:id: SYS_APP_0001
:status: active

AIR must generate a disposable, offline-capable HTML5, CSS, and vanilla
JavaScript review application directly from the canonical YAML specification.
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

AIR must write all generated HTML review pages and disposable browser assets
into the `build/air/` directory of the target project for {need}`SYS_APP_0001`.
```

```{swr} Target docs/70-validation/air/ for HTML application YAML outputs
:id: SWR_APP_0003
:status: active
:derives: SYS_APP_0001
:traces: ADR_0007

The generated HTML review application must target `docs/70-validation/air/` of
the target project for its YAML outputs for {need}`SYS_APP_0001`. It must guide
and support saving updated review and handover YAML files into that folder.
```
