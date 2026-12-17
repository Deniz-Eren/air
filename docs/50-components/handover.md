# Components — HANDOVER

Domain `HANDOVER`: White-box component specification for review completion
checks, approval sealing, final reporting, refactoring handover preflight, and
conformance verification.

```{comp} AIR refactoring handover and conformance engine
:id: COMP_HANDOVER_0001
:status: active
:refines: ARC_HANDOVER_0001, ICD_HANDOVER_0001
:satisfies: SWR_HANDOVER_0001
:traces: ADR_0004, ADR_0009, ADR_0010, ADR_0011, ADR_0012

The `tools/air/handover_review.py` module and the handover contract in
`references/refactoring-handover.md` build {need}`ARC_HANDOVER_0001` and
{need}`ICD_HANDOVER_0001`. They validate completion, `raaml_analyses[]` status,
and dependency consistency, seal approved specifications, and keep unresolved
items unapproved. They calculate parsed component fingerprints for Python, C,
and C++ targets, RAAML YAML fingerprints (with `TransferIn` subtrees), and
full-file fingerprints for non-code files.

They generate 80-column Markdown reports with an optional `--orphan` MyST header
and a RAAML FTA and FMEA section. That section shows summary tables, control
results, RPN values, `docs/70-validation/raaml/` paths, `build/air/raaml/` HTML
links, and component traceability links. They run the Phase 7 preflight gate and
exclude read-only skills from local edits. They examine Phase 8 conformance
(with RAAML YAML files and parsed components) and confirm that approved
decisions and RAAML records do not change.
```
