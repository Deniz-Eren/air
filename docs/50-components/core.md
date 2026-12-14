# Components — CORE

Domain `CORE`: White-box component specifications for repository traceability
scanning and auditing.

```{comp} Traceability tag scanner and model auditor
:id: COMP_CORE_0001
:status: active
:refines: ARC_CORE_0001
:satisfies: SWR_CORE_0002, SWR_CORE_0003

The `config/sphinx/tag_scan.py`, `config/sphinx/need_tag_check.py`, and
`tools/traceability/check_needs_audit.py` modules scan tracked files for
`need::` markers and validate exported `needs.json` models.
`config/sphinx/readme_include.py` includes `README.md` at the top of the primary
Sphinx page for {need}`ARC_CORE_0001`.
```

```{comp} Root entry point of the AIR skill and modular references
:id: COMP_CORE_0002
:status: active
:refines: ARC_CORE_0001, ICD_CORE_0001
:satisfies: SWR_CORE_0001, SWR_SCHEMA_0003
:traces: ADR_0004, ADR_0006, ADR_0007

Root `SKILL.md`, `references/*.md`, and starter templates under
`assets/templates/` give the modular AIR methodology, 8-phase workflow,
11-domain taxonomy, and `docs/70-validation/air/` setup for
{need}`ARC_CORE_0001`.
```
