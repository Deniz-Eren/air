# System and Software Requirements — EVOLUTION

Domain `EVOLUTION`: AIR expansion requests, formal review freeze, handover
packages, and answer-preserving regeneration.

```{sys} Support formal review evolution without answer loss
:id: SYS_EVOLUTION_0001
:status: active

AIR must let the human submit expansion requests in the review application,
freeze editing, export a handover package, and regenerate the review safely.
```

```{swr} Preserve identifiers and answers across regeneration
:id: SWR_EVOLUTION_0001
:status: active
:derives: SYS_EVOLUTION_0001

Review regeneration must preserve stable question IDs and existing human
decisions, increment the review version, and generate a change report for
{need}`SYS_EVOLUTION_0001`.
```
