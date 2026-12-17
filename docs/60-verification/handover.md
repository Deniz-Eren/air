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
skills, decision immutability, parsed component fingerprints, and conformance
mapping. It also verifies 80-column Markdown reports and `--orphan` MyST
frontmatter with Sphinx `-W`.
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

```{ver} Verify sample lifecycle artifacts, limitations, and criteria matrix
---
id: VER_HANDOVER_0003
status: active
tags: integration
verifies: >-
  SYS_CORE_0001, SYS_SCHEMA_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

`SampleLifecycleTests` in `tests/handover/test_sample_lifecycle.py` validates
all sample AIR YAML files in `assets/examples/lifecycle/` and repeats freeze,
regeneration, HTML generation, final reports, `preflight`, and conformance. It
also verifies `references/known-limitations.md` and examines all 28 acceptance
criteria and file paths in `docs/60-verification/acceptance-matrix.md`.
```

```{ver} Verify RAAML handover checks, hash sealing, and review reports
---
id: VER_HANDOVER_0004
status: active
tags: integration
verifies: SYS_HANDOVER_0001, SWR_HANDOVER_0001, SWR_SCHEMA_0004
---

`RaamlHandoverTests` in `tests/handover/test_raaml_handover.py` examines
`tools/air/handover_review.py` (`check`, `approve --stamp-hashes`, `preflight`,
`verify`, and `report`) with `raaml_analyses[]` for {need}`SYS_HANDOVER_0001`,
{need}`SWR_HANDOVER_0001`, and {need}`SWR_SCHEMA_0004`. It tests unresolved,
missing, and stale RAAML blockers, RAAML YAML and component SHA-256 seals,
immutability checks, and conformance mapping. It tests the 80-column RAAML FTA
and FMEA report section with `--orphan` and Sphinx `-W`. That section shows
summary tables, control results, RPN values, `docs/70-validation/raaml/` paths,
`build/air/raaml/` HTML links, and component traceability links.
```

```{ver} Verify end-to-end RAAML lifecycle sample and offline HTML output
---
id: VER_HANDOVER_0005
status: active
tags: e2e
verifies: >-
  SYS_CORE_0001, SWR_CORE_0001, SYS_APP_0001, SYS_EVOLUTION_0001,
  SYS_HANDOVER_0001
---

`RaamlSampleLifecycleTests` in `tests/handover/test_raaml_sample_lifecycle.py`
examines the sample in `assets/examples/raaml-lifecycle/` for
{need}`SYS_CORE_0001`, {need}`SWR_CORE_0001`, {need}`SYS_APP_0001`,
{need}`SYS_EVOLUTION_0001`, and {need}`SYS_HANDOVER_0001`. It validates closed
FTA (with `TransferOut` subtree) and FMEA YAML files in
`docs/70-validation/raaml/` and runs `raaml_fta` and `raaml_fmea` regeneration
again. It tests offline HTML with element links in `build/air/` and
`build/air/raaml/`, hash sealing, preflight, and Section 15 of the review
report.
```
