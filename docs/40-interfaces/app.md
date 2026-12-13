# Interfaces — APP

Domain `APP`: Data exchange contract between canonical YAML and the generated
HTML application for reviews.

```{icd} YAML input and output contract for the HTML application
:id: ICD_APP_0001
:status: active
:refines: ARC_APP_0001
:satisfies: SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004

This interface specifies how the generated browser application in `build/air/`
loads canonical YAML from `docs/70-validation/air/` and shows decisions and
`code_walkthroughs`. It also specifies working-state autosave, recorded
drill-down requests, and validated YAML output that targets
`docs/70-validation/air/` for {need}`ARC_APP_0001`.
```
