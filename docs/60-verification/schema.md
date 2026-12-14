# Verification — SCHEMA

Domain `SCHEMA`: Verification items for the AIR YAML specification and JSON
Schema validator.

```{ver} Verify AIR YAML schema design
:id: VER_SCHEMA_0001
:status: active
:tags: analysis
:verifies: SYS_SCHEMA_0001, SWR_SCHEMA_0001

Schema design review verifies that the planned YAML contract for AIR and JSON
Schema rules satisfy {need}`SYS_SCHEMA_0001` and {need}`SWR_SCHEMA_0001`.
```

```{ver} Verify AIR YAML schema and integrity validator
:id: VER_SCHEMA_0002
:status: active
:tags: unit
:verifies: SWR_CORE_0004, SWR_SCHEMA_0001, SWR_SCHEMA_0002, SWR_SCHEMA_0004

`ValidateReviewTests` in `tests/schema/test_validate_review.py` verifies JSON
Schema strictness, unique IDs, and referential integrity for
{need}`SWR_SCHEMA_0001`. It verifies review category segregation and
`artifact_scope` checks for {need}`SWR_CORE_0004`. It also verifies
multi-reviewer approval traceability, freeze seals, and answer preservation for
{need}`SWR_SCHEMA_0002` and {need}`SWR_SCHEMA_0004`.
```

```{ver} Verify docs/70-validation/air/ YAML storage layout
:id: VER_SCHEMA_0003
:status: active
:tags: analysis
:verifies: SWR_SCHEMA_0003

Design analysis confirms that `docs/70-validation/air/index.md` exists in `air`,
`assets/templates/validation-air-index.md` exists for target projects, and the
schema reference mandates `docs/70-validation/air/` for {need}`SWR_SCHEMA_0003`.
```
