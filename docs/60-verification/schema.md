# Verification — SCHEMA

Domain `SCHEMA`: Verification items for the AIR YAML specification and JSON
Schema validator.

```{ver} Verify AIR YAML schema design
:id: VER_SCHEMA_0001
:status: active
:tags: analysis
:verifies: SYS_SCHEMA_0001, SWR_SCHEMA_0001

Schema design review verifies that the planned AIR YAML contract and JSON Schema
rules satisfy {need}`SYS_SCHEMA_0001` and {need}`SWR_SCHEMA_0001`.
```

```{ver} Verify AIR YAML schema and integrity validator
:id: VER_SCHEMA_0002
:status: active
:tags: unit
:verifies: SWR_SCHEMA_0001, SWR_SCHEMA_0002

`ValidateReviewTests` in `tests/schema/test_validate_review.py` verifies JSON
Schema strictness, unique IDs, referential integrity, approval traceability,
freeze seals, and answer preservation for {need}`SWR_SCHEMA_0001` and
{need}`SWR_SCHEMA_0002`.
```
