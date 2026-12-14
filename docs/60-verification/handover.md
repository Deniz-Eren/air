# Verification — HANDOVER

Domain `HANDOVER`: Verification items for review approval, refactoring handover,
conformance reporting, and end-to-end lifecycle execution.

```{ver} Verify refactoring handover contract and conformance engine
:id: VER_HANDOVER_0001
:status: active
:tags: unit
:verifies: SYS_HANDOVER_0001, SWR_HANDOVER_0001

`HandoverReviewTests` in `tests/handover/test_handover_review.py` verifies
`tools/air/handover_review.py` (`check`, `approve`, `report`, `preflight`, and
`verify`) and the conformance rules in `scripts/validate_review.py` for
{need}`SYS_HANDOVER_0001` and {need}`SWR_HANDOVER_0001`. It checks preservation
of unresolved items, dependency conflict detection, exclusion of read-only
skills, decision immutability, and conformance mapping.
```

```{ver} Verify automated end-to-end AIR lifecycle through conformance
:id: VER_HANDOVER_0002
:status: active
:tags: e2e
:verifies: SYS_HANDOVER_0001, SWR_HANDOVER_0001

`EndToEndLifecycleTests` in `tests/handover/test_e2e_lifecycle.py` runs a full
lifecycle test on a Git repository for {need}`SYS_HANDOVER_0001` and
{need}`SWR_HANDOVER_0001`. It verifies initial YAML and HTML generation,
multi-reviewer merge, freeze, expansion, regeneration, signed approval, handover
preflight, refactoring edits, and Phase 8 conformance verification.
```
