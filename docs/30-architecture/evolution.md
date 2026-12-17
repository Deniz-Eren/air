# Architecture — EVOLUTION

Domain `EVOLUTION`: Structural architecture for expansion requests, review
freeze, handover packages, and regeneration.

```{arc} Review evolution and regeneration workflow
---
id: ARC_EVOLUTION_0001
status: active
satisfies: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003
traces: ADR_0004, ADR_0008, ADR_0009, ADR_0011, ADR_0012
---

This subsystem coordinates expansion requests, on-demand code drill-downs,
on-demand RAAML Fault Tree Analysis (FTA) and Failure Mode and Effects Analysis
(FMEA) expansions, signed approval gates, and stale-approval invalidation. It
merges multi-reviewer YAML files and controls review freeze, handover output,
and answer-preserving regeneration for {need}`SYS_EVOLUTION_0001`.
```
