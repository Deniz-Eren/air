# System and Software Requirements — EVOLUTION

Domain `EVOLUTION`: AIR expansion requests, formal review freeze, handover
packages, and answer-preserving regeneration.

```{sys} Support formal review evolution without answer loss
:id: SYS_EVOLUTION_0001
:status: active

AIR must let the human submit expansion requests in the review application, stop
edits, export a handover package, and regenerate the review safely.
```

```{swr} Preserve identifiers and answers across regeneration
:id: SWR_EVOLUTION_0001
:status: active
:derives: SYS_EVOLUTION_0001

Review regeneration must preserve stable question IDs and existing human
decisions, increment the review version, and generate a change report for
{need}`SYS_EVOLUTION_0001`.
```

```{swr} Support on-demand code and structural drill-down requests
:id: SWR_EVOLUTION_0002
:status: active
:derives: SYS_EVOLUTION_0001
:traces: ADR_0008

AIR must keep initial reviews architectural by default and expand specified
source files, classes, or functions only on human request for
{need}`SYS_EVOLUTION_0001`. The schema must support `drill_down_code` expansion
requests (`code_targets` and `drill_down_mode`) and validated
`code_walkthroughs` linked to each source `AIR-EXP-*` request.
```

```{swr} Merge reviewer YAML, verify signed approvals, and invalidate items
:id: SWR_EVOLUTION_0003
:status: active
:derives: SYS_EVOLUTION_0001
:traces: ADR_0009, ADR_0011

AIR must supply CLI tools in `tools/air/` to merge multiple reviewer YAML files
and keep all per-user approvals and comments for {need}`SYS_EVOLUTION_0001`.
Target hooks and CI checks must verify matching cryptographic signatures for
newly approved items only. Pre-commit hooks must block commits with stale
approvals and supply a `fix` subcommand to remove stale approvals and comments.
```
