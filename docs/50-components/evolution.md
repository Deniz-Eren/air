# Components — EVOLUTION

Domain `EVOLUTION`: White-box component specifications that merge AIR YAML
files, verify signed approvals, and invalidate stale approvals.

```{comp} AIR review merger, approval gate, and fingerprint engine
:id: COMP_EVOLUTION_0001
:status: active
:refines: ARC_EVOLUTION_0001, ICD_EVOLUTION_0001
:satisfies: SWR_EVOLUTION_0001, SWR_EVOLUTION_0002, SWR_EVOLUTION_0003
:traces: ADR_0008, ADR_0009

The `tools/air/code_fingerprint.py`, `tools/air/merge_reviews.py`,
`tools/air/verify_approvals.py`, and `tools/air/install_target_hooks.py` modules
implement {need}`ARC_EVOLUTION_0001`. They merge multi-reviewer YAML files and
verify cryptographic signatures on newly approved items. They also compute
symbol, line-range, and file SHA-256 fingerprints, and invalidate stale
approvals with `fix`.
```
