# System and Software Requirements — SCHEMA

Domain `SCHEMA`: Canonical AIR YAML review specification, machine-readable JSON
Schema, and automated integrity validation.

```{sys} Define a formal versioned AIR YAML specification
:id: SYS_SCHEMA_0001
:status: active

AIR must store project findings, evidence, alternatives, recommendations, human
decisions, uncertainties, and evolution history in a canonical YAML model.
```

```{swr} Validate AIR YAML reviews with a machine-readable schema
:id: SWR_SCHEMA_0001
:status: active
:derives: SYS_SCHEMA_0001

AIR must validate review YAML files against a versioned JSON Schema and check
identifier uniqueness, referential integrity, and state rules for
{need}`SYS_SCHEMA_0001`.
```
