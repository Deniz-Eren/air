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
`need::` markers and validate exported `needs.json` models for
{need}`ARC_CORE_0001`.
```
