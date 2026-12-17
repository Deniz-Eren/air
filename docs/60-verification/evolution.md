# Verification — EVOLUTION

Domain `EVOLUTION`: Verification items for expansion requests, review freeze,
and answer-preserving regeneration.

```{ver} Verify review freeze, handover package, and regeneration workflow
:id: VER_EVOLUTION_0001
:status: active
:tags: integration
:verifies: SYS_EVOLUTION_0001, SWR_EVOLUTION_0001

`EvolutionWorkflowTests` in `tests/evolution/test_evolve_review.py` verifies
review freeze, SHA-256 fingerprints, handover manifests, and answer-preserving
regeneration for {need}`SYS_EVOLUTION_0001` and {need}`SWR_EVOLUTION_0001`. It
also verifies superseded decisions, 10-field change reports, and HTML
application regeneration.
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

```{ver} Verify tools that merge multi-reviewer YAML files
:id: VER_EVOLUTION_0003
:status: active
:tags: unit
:verifies: SWR_EVOLUTION_0003

`MergeReviewsTests` in `tests/evolution/test_merge_and_approvals.py` verifies
that `tools/air/merge_reviews.py` combines multiple reviewer YAML files and
keeps every `{ name, email }` approval and comment. It also verifies disposition
conflict detection and output validation for {need}`SWR_EVOLUTION_0003`.
```

```{ver} Verify signed approval gates and stale invalidation hooks
:id: VER_EVOLUTION_0004
:status: active
:tags: integration
:verifies: SWR_EVOLUTION_0003

`ApprovalHooksTests` in `tests/evolution/test_merge_and_approvals.py` runs real
Git repositories with SSH signatures and `tools/air/verify_approvals.py`. It
verifies conditional signatures, signer email matches, parsed component and
full-file hash invalidation, and `fix` removal for {need}`SWR_EVOLUTION_0003`.
`InstallTargetHooksTests` in `tests/evolution/test_install_target_hooks.py`
verifies `core.hooksPath` checks, symbolic link safety, local hook protection,
hooks that start `scripts/air-python`, `--detect`, and `--print-snippet`. It
also verifies relative CLI paths (with no absolute paths below `$HOME`).
```

```{ver} Verify the Python AST parser and kept approvals
:id: VER_EVOLUTION_0005
:status: active
:tags: integration
:verifies: SWR_SCHEMA_0004, SWR_EVOLUTION_0003

`ComponentParserInterfaceTests`, `PythonAstParserTests`, and
`PythonApprovalRetentionTests` in `tests/evolution/test_python_ast_parser.py`
verify `tools/air/component_parser.py`, `tools/air/python_ast_parser.py`, and
`tools/air/code_fingerprint.py` for {need}`SWR_SCHEMA_0004` and
{need}`SWR_EVOLUTION_0003`. They test SHA-256 fingerprints for top-level and
inner `def`, `async def`, `class`, method, `@decorator`, and module constant
items. They also verify that code changes above and below approved Python
components keep active approvals unchanged.
```

```{ver} Verify the C and C++ component parser and kept approvals
:id: VER_EVOLUTION_0006
:status: active
:tags: integration
:verifies: SWR_SCHEMA_0004, SWR_EVOLUTION_0003

`CCppParserRegistryTests`, `CTreeSitterParserTests`, `CppTreeSitterParserTests`,
and `CCppApprovalRetentionTests` in
`tests/evolution/test_c_cpp_treesitter_parser.py` examine
`tools/air/c_cpp_treesitter_parser.py` and `tools/air/code_fingerprint.py` for
{need}`SWR_SCHEMA_0004` and {need}`SWR_EVOLUTION_0003`. They examine SHA-256
fingerprints for C and C++ functions, methods, `class`, `struct`, `union`,
`enum`, `namespace`, `template`, `typedef`, `using`, and `#define` items. They
also examine comments, string literals, `#ifdef` sections, error paths, and kept
approvals after line changes in C and C++ files.
```

```{ver} Verify component fingerprint integration in approval and handover tools
:id: VER_EVOLUTION_0007
:status: active
:tags: e2e
:verifies: SYS_EVOLUTION_0001, SWR_EVOLUTION_0003

`ComponentFingerprintPolicyTests`, `HandoverComponentFingerprintTests`, and
`MultiLanguageHookIntegrationTests` in
`tests/evolution/test_component_approval_integration.py` verify
`tools/air/code_fingerprint.py`, `tools/air/verify_approvals.py`, and
`tools/air/handover_review.py` for {need}`SYS_EVOLUTION_0001` and
{need}`SWR_EVOLUTION_0003`. They test error messages when Python, C, or C++
components are missing, have a different name, or identify two or more items.
They confirm that tools do not select a line range automatically and keep
full-file fingerprints for YAML, Markdown, shell, and CMake files. They also run
end-to-end tests of Git hooks that keep approvals active across Python, C, and
C++ line changes.
```

```{ver} Verify RAAML handover, regeneration, and multi-reviewer YAML merge
---
id: VER_EVOLUTION_0008
status: active
tags: integration
verifies: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0001, SWR_EVOLUTION_0002,
  SWR_EVOLUTION_0003
---

`RaamlHandoverManifestTests`, `RaamlRegenerationTests`, and
`RaamlMergeReviewsTests` in `tests/evolution/test_raaml_evolution.py` verify
`tools/air/evolve_review.py`, `tools/air/merge_reviews.py`,
`tools/air/code_fingerprint.py`, and `tools/air/raaml_integration.py` for
{need}`SYS_EVOLUTION_0001`, {need}`SWR_EVOLUTION_0001`,
{need}`SWR_EVOLUTION_0002`, and {need}`SWR_EVOLUTION_0003`. They test that
`evolve_review.py` exports `raaml_fta` and `raaml_fmea` handover data, applies
`add_raaml_analyses` and `modify_raaml_analyses` entries, and rejects edits to
protected fields. They also test `--repo` RAAML YAML validation, `change_report`
fields, `--previous` answer checks, and multi-reviewer `raaml_analyses[]` data
that `merge_reviews.py` merges with conflict checks.
```

```{ver} Verify RAAML fingerprints, signed approval hooks, and stale fixes
---
id: VER_EVOLUTION_0009
status: active
tags: integration
verifies: SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, SWR_SCHEMA_0004
---

`RaamlFingerprintTests` and `RaamlApprovalHooksTests` in
`tests/evolution/test_raaml_approvals.py` examine
`tools/air/code_fingerprint.py`, `tools/air/verify_approvals.py`, and target Git
hooks in `assets/templates/hooks/` for {need}`SYS_EVOLUTION_0001`,
{need}`SWR_EVOLUTION_0003`, and {need}`SWR_SCHEMA_0004`. They test SHA-256
fingerprints for connected RAAML YAML files (with nested `TransferIn` subtrees)
in `docs/70-validation/raaml/` and cited Python and C components on
`raaml_analyses[]`. They also examine signed commits for new RAAML approvals and
stale approvals on YAML, subtree, and component edits. They confirm that
approvals stay active on unrelated edits and that `verify_approvals.py fix`
removes stale approvals.
```
