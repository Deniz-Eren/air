# Verification — CORE

Domain `CORE`: Verification items for the core layout of the AIR skill and
repository traceability checks.

```{ver} Verify repository traceability compilation and audit
:id: VER_CORE_0001
:status: active
:tags: integration
:verifies: SYS_CORE_0002

CTest target `docs.audit` runs `tools/traceability/check_needs_audit.py` on the
exported `needs.json` model. `ReadmeIncludeTests` in
`tests/traceability/test_readme_include.py` verifies that Sphinx includes
`README.md` on the primary page for {need}`SYS_CORE_0002`.
```

```{ver} Verify traceability model audit rules
:id: VER_CORE_0002
:status: active
:tags: unit
:verifies: SWR_CORE_0002

`CheckNeedsAuditTests` in `tests/traceability/test_check_needs_audit.py`
validates link symmetry, link matrix rules, and filename checks for
{need}`SWR_CORE_0002`.
```

```{ver} Verify in-code need tag scanner
:id: VER_CORE_0003
:status: active
:tags: unit
:verifies: SWR_CORE_0003

`TagScanTests` in `tests/traceability/test_tag_scan.py` validates
comment-anchored `need::` extraction and test file detection for
{need}`SWR_CORE_0003`.
```

```{ver} Verify AIR modular skill architecture
:id: VER_CORE_0004
:status: active
:tags: analysis
:verifies: SYS_CORE_0001, SWR_CORE_0001

Architecture review confirms that the entry point of the AIR skill and modular
reference layout satisfy {need}`SYS_CORE_0001` and {need}`SWR_CORE_0001`.
```

```{ver} Verify root SKILL.md, references, and starter templates
:id: VER_CORE_0005
:status: active
:tags: unit
:verifies: SYS_CORE_0001, SWR_CORE_0001, SWR_CORE_0004, SWR_SCHEMA_0003

`SkillStructureTests` in `tests/core/test_skill_structure.py` validates
`SKILL.md` frontmatter, reference links, `docs/70-validation/air/` rules, and
`questionnaire-starter.yaml` category segregation. It validates the 1:1
`system_skill` rule, the `project_local` skill rule, and the visual review of
diagrams across `SKILL.md` and `references/`, including `lint_diagrams.py` and
Node.js fallback. It checks the offline Mermaid subset tokens (`subgraph`,
`-->>`, `Note over`), Sphinx list separation, the `exclude_paths` direct-checker
limitation, and `--check-symbols`. It also validates on-demand `raaml_fta` and
`raaml_fmea` documentation, `docs/70-validation/raaml/` rules, and target tool
settings in `SKILL.md`, `references/`, and `README.md`. It examines OMG RAAML
1.1 wording for {need}`SYS_CORE_0001`, {need}`SWR_CORE_0001`,
{need}`SWR_CORE_0004`, and {need}`SWR_SCHEMA_0003`.
```

```{ver} Verify the standalone Python script for AIR
:id: VER_CORE_0006
:status: active
:tags: unit
:verifies: SYS_CORE_0001, SWR_CORE_0001, SWR_SCHEMA_0001

`AirPythonTests` in `tests/core/test_air_python.py` examines
`scripts/air-python` selection (`AIR_PYTHON`, `$SKILL/.venv/bin/python3`, and
`python3` on `PATH`), file mode `0755`, and error paths. It also makes sure that
documentation and hook templates start `scripts/air-python` for
{need}`SYS_CORE_0001`, {need}`SWR_CORE_0001`, and {need}`SWR_SCHEMA_0001`.
```
