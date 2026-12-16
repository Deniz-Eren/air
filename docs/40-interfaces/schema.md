# Interfaces — SCHEMA

Domain `SCHEMA`: Canonical AIR YAML specification and JSON Schema contract.

```{icd} AIR YAML specification contract
---
id: ICD_SCHEMA_0001
status: active
refines: ARC_SCHEMA_0001
satisfies: >-
  SWR_CORE_0004, SWR_SCHEMA_0001, SWR_SCHEMA_0002, SWR_SCHEMA_0003,
  SWR_SCHEMA_0004, SWR_SCHEMA_0005
---

This interface specifies the versioned YAML document kept in
`docs/70-validation/air/` for {need}`ARC_SCHEMA_0001`. It includes decision
states, approval metadata, evidence confidence values, and uncertainty register
fields. It also includes `raaml_analyses[]` links to canonical RAAML YAML
directories in `docs/70-validation/raaml/`.
```
