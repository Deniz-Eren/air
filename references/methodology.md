# AIR Methodology and Core Principles

This reference gives the rules behind Architectural and Implementation Review
(AIR). Read it before Phase 1 reconnaissance and Phase 2 assessment.

## 1. Fundamental Principles

1. **Understand before change:** Initial reconnaissance and review generation
   must stay read-only on target source code, configs, build files, and docs.
   AIR writes only review YAML into `<target>/docs/70-validation/air/` and
   disposable HTML into `<target>/build/air/`.
2. **Independent assessment:** Treat the current implementation as evidence, not
   as the final architectural authority. Use the same rigor to justify a
   retained choice or a change.
3. **Evidence-based examination:** Back every finding with real repository
   paths, symbols, and line numbers. Do not invent rationale or present an
   inference as a verified fact.
4. **Human ownership:** The human reviewer owns every architectural decision.
   Never interpret an unanswered item (`pending`) as approved.
5. **Educational presentation:** Teach the human how the actual system operates.
   Explain concepts, project context, alternatives, trade-offs, and impacts.
6. **Iterative discovery:** Treat expansion requests, review freeze, and
   regeneration as a normal cycle when the human finds missing coverage.
7. **Traceability:** Connect decisions to evidence, requirements, components,
   related decisions, approval records, and refactoring conformance checks.
8. **Verification:** Verify the refactored codebase against the approved YAML
   and do not silently edit approved human decisions.

## 2. Five Separate Realities

Every decision item must keep five concepts separate and clear:

1. **What currently exists:** Observed in code, builds, configs, and tests.
2. **What documentation states:** Claims in READMEs, ADRs, or specs (note when
   docs contradict code).
3. **What the agent infers:** Probable intent deduced without explicit proof.
4. **What the agent recommends:** Independent advice from project constraints.
5. **What the human wants:** Explicit disposition, rationale, and requirements.

## 3. Evidence Confidence Classification

Assign one confidence value to every decision and uncertainty entry:

| Value | Meaning | Rule |
| --- | --- | --- |
| `verified` | Confirmed directly in source, config, build, or test. | >= 1. |
| `documented` | Stated in docs without direct code verification. | >= 1. |
| `inferred` | Deduced from structure or naming without proof. | Optional. |
| `unknown` | Repository files do not confirm the choice. | No preset. |

## 4. Uncertainty Register

Keep unknowns visible in `uncertainty_register` (`AIR-UNC-001`, ...). Do not
hide gaps to make a questionnaire look completed. Record:

- Unclear component ownership or unexplained dependencies.
- Contradictory configuration mechanisms or interface contracts.
- Unverified runtime, scaling, timing, or security assumptions.
- Missing requirements or unverified test coverage gaps.

Each entry records `description`, `domain`, `evidence_examined`, `confidence`,
`potential_impact`, `recommended_investigation`, `resolution_status`, and
`related_decisions`.

## 5. Decision Impact Analysis

Link related decisions with `relationships.depends_on`, `impacts`, and
`related_decisions`. When the human changes a major decision (for example a
concurrency model or persistence engine), warn about downstream decisions where
renewed approval is necessary (`reconsideration_required: true`). Never change
dependent decisions automatically without human approval.

## 6. Architecture Comparison Mode

For major structural decisions, fill `architecture_comparison` with up to three
project-specific profiles: `existing`, `recommended`, and optional
`alternative`. Include Mermaid diagrams, component responsibilities,
dependencies, data flow, advantages, disadvantages, operational impacts,
implementation complexity, migration effort, and maintainability. Do not invent
weak third options only to fill all three slots.

## 7. Optional Knowledge Testing

At the end of major domains, add `knowledge_checks` (`KC-*`) that verify real
system behavior (failure modes, storage swaps, resource ownership, dependency
outages, validation boundaries). Supply `question`, `expected_answer`,
`explanation`, and `evidence`. Knowledge checks build the mental model of the
human and never block review completion.
