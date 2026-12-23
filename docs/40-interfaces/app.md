# Interfaces — APP

Domain `APP`: Data exchange contract between canonical YAML and the generated
HTML application for reviews.

```{icd} YAML input and output contract for the HTML application
---
id: ICD_APP_0001
status: active
refines: ARC_APP_0001
satisfies: >-
  SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004, SWR_APP_0005,
  SWR_APP_0006, SWR_APP_0007
---

This interface specifies how the generated browser application in `build/air/`
loads canonical YAML from `docs/70-validation/air/` and validated RAAML YAML
from `docs/70-validation/raaml/`. It shows decisions, `code_walkthroughs`,
offline RAAML HTML and SVG diagram parts, and segregated `project_content`,
`project_integration`, and `project_scaffolding` views. It also specifies
working-state autosave, recorded drill-down requests, standalone HTML output in
`build/air/raaml/`, external link maps in `build/air/air-link-data.js`, and
validated YAML output that targets `docs/70-validation/air/` for
{need}`ARC_APP_0001`.
```
