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
`artifact_scope` checks for {need}`SWR_CORE_0004`. It verifies standard
component identity (`symbol`, `component_kind`, and `code_target.kind`) and
single-range `lines` checks (`1 <= start <= end`) across all evidence, code
target, and annotation records. It verifies finding `severity`, plain and JSON
output, warning-only exit `0`, error exit `1`, and input error exit `2`. It also
verifies `--repo <target>` repository containment, file presence, line-limit
checks, and `relationships.related_components[]` path checks across
`evidence[]`, `code_targets[]`, `annotations[]`, related components, and
conformance records. It verifies opt-in `--check-symbols` warnings, including
enclosing definition ranges and the missing `--repo` error. It also verifies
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

```{ver} Verify equal YAML output in Python CLI tools and HTML application
:id: VER_SCHEMA_0004
:status: active
:tags: integration
:verifies: SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_APP_0001, SWR_APP_0001

`YamlFormatParityTests` in `tests/schema/test_yaml_format.py` examines
`tools/air/yaml_format.py`, all Python CLI tools for AIR, and
`assets/templates/app/yaml-codec.js`. It confirms byte-for-byte equal YAML
output that does not wrap lines at 80 columns and keeps `diff` output to human
changes only. It also verifies `.editorconfig`, `.docs-traceability-setup.yml`,
and skill documents for {need}`SYS_SCHEMA_0001`, {need}`SWR_SCHEMA_0001`,
{need}`SYS_APP_0001`, and {need}`SWR_APP_0001`.
```

```{ver} Verify RAAML expansion, analysis, and storage layout rules
:id: VER_SCHEMA_0005
:status: active
:tags: unit
:verifies: SWR_SCHEMA_0005

`ValidateReviewTests` in `tests/schema/test_validate_review.py` verifies
`raaml_fta` and `raaml_fmea` expansion requests, `raaml_analyses[]`
(`AIR-RAAML-*`) schema and link rules, and `docs/70-validation/raaml/` directory
containment for {need}`SWR_SCHEMA_0005`. It verifies `element_links[]` targets,
per-reviewer approvals, `--repo <target>` file and line-limit checks,
`--previous` transition rules, and `assets/templates/validation-raaml-index.md`.
```
