# Components — SCHEMA

Domain `SCHEMA`: White-box component specifications for YAML schema validation
for AIR and integrity checks.

```{comp} AIR YAML schema and integrity validator
---
id: COMP_SCHEMA_0001
status: active
refines: ARC_SCHEMA_0001, ICD_SCHEMA_0001
satisfies: >-
  SWR_CORE_0004, SWR_SCHEMA_0001, SWR_SCHEMA_0002, SWR_SCHEMA_0004,
  SWR_SCHEMA_0005, SWR_EVOLUTION_0002
traces: >-
  ADR_0004, ADR_0006, ADR_0008, ADR_0009, ADR_0010, ADR_0011, ADR_0012,
  ADR_0013
---

`scripts/validate_review.py` validates AIR Review YAML files against
`assets/schemas/air-review.schema.json`. It checks unique IDs, referential
integrity, decision states, review freeze rules, handover readiness, and
answer-preserving version transitions for {need}`ARC_SCHEMA_0001`. Findings
include `severity`, print with severity in plain text, and exit `1` only for
error findings. It validates `raaml_fta` and `raaml_fmea` expansion requests,
`raaml_analyses[]` paths in directories in `docs/70-validation/raaml/`, and
`element_links[]` targets. With `--repo <target>`, it makes sure paths in
`evidence[]`, `code_targets[]`, `annotations[]`, `raaml_analyses[]`,
`relationships.related_components[]`, and conformance records are in `<target>`.
It also makes sure each `lines` range stays in the line limit of the target
file. Opt-in `--check-symbols` with `--repo` warns when an evidence symbol is
absent from its cited range and enclosing definition. `tools/air/yaml_format.py`
gives one standard YAML output layout that matches
`assets/templates/app/yaml-codec.js` across all Python CLI tools.
```
