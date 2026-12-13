# Verification — EVOLUTION

Domain `EVOLUTION`: Verification items for expansion requests, review freeze,
and answer-preserving regeneration.

```{ver} Verify review evolution lifecycle design
:id: VER_EVOLUTION_0001
:status: active
:tags: analysis
:verifies: SYS_EVOLUTION_0001, SWR_EVOLUTION_0001

Lifecycle analysis verifies that the expansion request schema, freeze rules, and
regeneration contract satisfy {need}`SYS_EVOLUTION_0001` and
{need}`SWR_EVOLUTION_0001`.
```

```{ver} Verify code drill-down schema and validator rules
:id: VER_EVOLUTION_0002
:status: active
:tags: unit
:verifies: SWR_EVOLUTION_0002

`ValidateReviewTests` in `tests/schema/test_validate_review.py` verifies
`drill_down_code` expansion requests (`code_targets` and `drill_down_mode`),
`code_walkthroughs` source links and references, and preservation across
`--previous` regeneration for {need}`SWR_EVOLUTION_0002`.
```
