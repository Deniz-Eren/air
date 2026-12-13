# Interfaces — APP

Domain `APP`: Data exchange contract between canonical YAML and the generated
HTML review application.

```{icd} HTML application YAML import and export contract
:id: ICD_APP_0001
:status: active
:refines: ARC_APP_0001
:satisfies: SWR_APP_0001, SWR_APP_0002

This interface specifies how the generated browser application in `build/air/`
loads the canonical YAML review model. It also specifies working-state autosave
and validated YAML export for {need}`ARC_APP_0001` and {need}`SWR_APP_0001`.
```
