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
:satisfies: SWR_CORE_0001, SWR_CORE_0004, SWR_SCHEMA_0003
:traces: ADR_0004, ADR_0006, ADR_0007, ADR_0010, ADR_0012, ADR_0013

Root `SKILL.md`, `README.md`, `scripts/air-python`, `references/*.md`, starter
templates under `assets/templates/`, and lifecycle samples under
`assets/examples/` supply the AIR workflow for {need}`ARC_CORE_0001`. They
supply the 13-domain segregated taxonomy, integration and `skills` subsections,
`docs/70-validation/air/` setup, and visual review of generated diagrams with
`tools/air/lint_diagrams.py` and Node.js fallback. They record the offline
Mermaid subset, no subgraphs, `Note over`, `-->>`, Sphinx list separation, the
`exclude_paths` direct-checker limitation, and `--check-symbols`. They also
record on-demand `raaml_fta` and `raaml_fmea` expansions,
`docs/70-validation/raaml/` layout, and `element_links[]`. They record target
tool settings and the RAAML lifecycle sample (based on OMG RAAML 1.1).
```
