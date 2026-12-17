# Components — EVOLUTION

Domain `EVOLUTION`: White-box component specifications that freeze reviews,
export handover packages, regenerate reviews, merge YAML files, verify signed
approvals, and invalidate stale approvals.

```{comp} AIR review evolution, merge, approval gate, and fingerprint engine
:id: COMP_EVOLUTION_0001
:status: active
:refines: ARC_EVOLUTION_0001, ICD_EVOLUTION_0001
:satisfies: SWR_EVOLUTION_0001, SWR_EVOLUTION_0002, SWR_EVOLUTION_0003
:traces: ADR_0008, ADR_0009, ADR_0011, ADR_0012

The `tools/air/evolve_review.py`, `tools/air/code_fingerprint.py`,
`tools/air/component_parser.py`, `tools/air/python_ast_parser.py`,
`tools/air/c_cpp_treesitter_parser.py`, `tools/air/merge_reviews.py`,
`tools/air/verify_approvals.py`, and `tools/air/install_target_hooks.py` modules
build {need}`ARC_EVOLUTION_0001`. They freeze reviews and export handover
packages with `raaml_fta` and `raaml_fmea` data and instructions. They run
answer-preserving regeneration with `add_raaml_analyses`,
`modify_raaml_analyses`, `--repo` RAAML validation, and change reports. They
also merge multi-reviewer YAML files (with `raaml_analyses[]`), verify
cryptographic signatures on new approvals, and remove stale approvals with
`fix`.

They calculate SHA-256 fingerprints for parsed components in Python, C, and C++
targets, and for connected RAAML YAML files (with `TransferIn` subtrees) in
`docs/70-validation/raaml/`. When a component is missing, has a different name,
or identifies two or more items, they show an error message. They do not select
a line range automatically, and they keep full-file fingerprints for non-code
files. The approval tool and target hooks in `assets/templates/hooks/` find
stale RAAML approvals, examine signed commits for new RAAML approvals, and
remove stale approvals with `fix`. The target hook CLI
(`tools/air/install_target_hooks.py`) writes paths relative to `<target>` (or
`~`) and does not write absolute paths below `$HOME`.
```
