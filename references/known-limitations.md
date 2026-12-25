# AIR Known Limitations and Mitigations

This document records the verified technical and operational boundaries of the
`air` skill (v0.1.0, schema v1.0.0) and gives a practical alternative for each
item.

## 1. Browser Filesystem Access and Local Storage

- **Limitation:** A standalone offline HTML application (`file://`) in a browser
  cannot overwrite local disk files without user action. Browser `localStorage`
  and `IndexedDB` belong to one origin and browser profile, and private modes or
  opaque `file://` origins can restrict or erase them.
- **Mitigation:** Export canonical YAML files into
  `<target>/docs/70-validation/air/` with the download control, or use the
  optional File System Access API (`showSaveFilePicker`, `showOpenFilePicker`).
  The application keeps the selected `FileSystemFileHandle` (and stores it in
  `IndexedDB` when the browser lets it do so) so `Save` and `Ctrl+S` write
  directly. To write directly to disk without file selection, start
  `tools/air/generate_app.py --serve` on `127.0.0.1`. Use `localStorage` only as
  a temporary crash-recovery aid.

## 2. Offline Mermaid SVG Output Subset

- **Limitation:** The zero-dependency offline engine
  (`assets/templates/app/mermaid-offline.js`) outputs native SVG for `flowchart`
  and `graph` diagrams with `TD`, `TB`, `LR`, `RL`, or `AUTO`. It outputs native
  SVG for `sequenceDiagram`, `stateDiagram`, and `stateDiagram-v2`. Sequence
  arrows are `->`, `->>`, `-->`, and `-->>`, and `Note over A[,B]: text` is
  supported. Labels wrap, edge-label quotes strip, and wide diagrams scroll
  horizontally at intrinsic SVG size. The renderer does not support subgraphs or
  inner direction, and it rejects unsupported sequence blocks and state notes in
  strict mode. Non-strict mode uses the source-preview fallback, and other
  Mermaid types (such as `classDiagram` or `erDiagram`) also output that
  fallback.
- **Mitigation:** Author review diagrams within this offline subset. Validate
  diagrams with `tools/air/lint_diagrams.py` and `tools/air/generate_app.py
  --strict-app`. Node.js is required for strict content checks and for the
  deterministic diagram linter. When no browser or image viewer exists, run the
  linter and examine its report instead of relying only on `viewBox` dimensions.
  If another Mermaid diagram type is necessary, load a vendored `mermaid` script
  onto `globalThis.mermaid`. `mermaid-offline.js` then delegates SVG output to
  it automatically through the vendored hydration path.

## 3. Browser YAML Codec Subset and Canonical YAML Layout

- **Limitation:** The zero-dependency browser YAML codec
  (`assets/templates/app/yaml-codec.js`) supports the YAML subset used by the
  AIR schema (mappings, sequences, folded and literal block scalars, quoted and
  unquoted scalars, and flow collections). It does not support YAML anchors,
  aliases, merge keys (`<<`), custom tags, or multi-document streams.
- **Mitigation:** Keep AIR review files within the canonical JSON-compatible
  YAML subset. `tools/air/generate_app.py` scans YAML tokens with `yaml.scan()`
  and rejects `&`, `*`, `<<`, `!`, and multi-document YAML files. Python CLI
  tools (`tools/air/yaml_format.py`) and `assets/templates/app/yaml-codec.js`
  write one standard YAML layout and do not wrap lines at 80 columns so `diff`
  shows only human changes. Validate every exported file with
  `scripts/validate_review.py` (with `--repo <target>` to verify cited paths and
  line limits).

## 4. Source-Code Component Fingerprints Across Languages

- **Limitation:** `tools/air/code_fingerprint.py`,
  `tools/air/verify_approvals.py`, and `tools/air/handover_review.py` calculate
  parsed component fingerprints for Python (`ast`), C, and C++ (`tree-sitter`,
  `tree-sitter-c`, and `tree-sitter-cpp`). They also calculate recursive SHA-256
  fingerprints for connected RAAML YAML files (with `TransferIn` subtrees) in
  `docs/70-validation/raaml/`. When a Python, C, or C++ component is missing,
  has a different name, or identifies two or more items, the tools show an error
  message. They do not select a line range automatically. For non-code files
  (such as YAML, Markdown, shell, and CMake) and other languages, the tools keep
  full-file SHA-256 fingerprints (`lines` is for display only).
- **Mitigation:** Record full `symbol` names and optional `component_kind`
  values for Python, C, and C++ targets (or set `component_kind: file` or
  `module` for whole-file targets). Use accurate 1-based `lines` values for
  display across all file types.

## 5. Cryptographic Approval Signatures and Hook Environment

- **Limitation:** Target Git hooks from `tools/air/install_target_hooks.py`
  start `scripts/air-python`. That script must find Python 3.11+ with AIR
  packages (`${AIR_PYTHON:-}`, then `$SKILL/.venv/bin/python3`, and then
  `python3` on `PATH`). Signature verification on approval commits (`git commit
  -S`) requires Git with SSH (`gpg.ssh.allowedSignersFile`) or GPG keys
  configured.
- **Mitigation:** Install `requirements.txt` into `$SKILL/.venv` (or set
  `AIR_PYTHON`) so `scripts/air-python` selects an environment with AIR
  packages. Run `tools/air/verify_approvals.py` in CI with the same signer trust
  store.

## 6. Target Approval Hooks During Active Refactoring

- **Limitation:** Refactoring edits to source files that approved
  `change_to_option` or `custom_solution` decisions cite change their
  pre-refactoring hashes. The target `pre-commit` hook blocks commits when any
  tracked YAML file in `docs/70-validation/air/` holds stale hashes.
- **Mitigation:** Keep the signed Phase 6 commit or tag as the immutable
  `--baseline` record (read it with `git show <ref>:docs/70-validation/air/...`
  in Phase 8). For intermediate Phase 7 commits, defer commits until Phase 8
  ends. Alternatively, run `verify_approvals.py fix` only on the active branch
  copy and keep the archived Phase 6 commit unchanged.

## 7. Optional Multi-Agent Orchestration

- **Limitation:** AIR does not bundle a vendor-specific multi-agent framework.
  Specialist reconnaissance subagents depend on the host AI platform.
- **Mitigation:** Every AIR workflow (Phases 1 to 8) runs deterministically with
  one coding agent. Use specialist read-only subagents only when the host
  platform supports them and they improve examination quality.

## 8. Python Schema Validation Dependencies

- **Limitation:** `scripts/validate_review.py` requires Python 3.11+, `PyYAML`,
  and either `jsonschema-rs` or `jsonschema`. If neither JSON Schema package is
  present, validation stops with an error and does not skip checks.
- **Mitigation:** Install `requirements.txt` in `$SKILL/.venv` (or set
  `AIR_PYTHON`) and start AIR validation, evolution, and handover commands with
  `scripts/air-python`. Validation findings print with severity and exit `1`
  only for error findings. Warnings do not fail validation. With `--repo`,
  `relationships.related_components[]` paths must exist. Add `--check-symbols`
  with `--repo` to warn when a cited evidence `symbol` is absent from its
  `lines` range or enclosing definition.
## 9. Human Accountability for Architectural Judgment

- **Limitation:** Automated validators verify schema structure, identifier
  integrity, answer preservation, and cryptographic digests, not architectural
  soundness. Evidence accuracy and recommendation quality depend on the review
  agent when it examines actual repository files.
- **Mitigation:** Do not use automated validation as architectural approval. The
  human owner examines evidence, challenges recommendations, records explicit
  decisions, and approves the refactoring plan before code changes.

## 10. Sphinx, Source-Text, and STE Checks in Target Repositories

- **Limitation:** Target repositories that run Sphinx with `-W`
  (`docs-traceability-setup`) or source-text checks (`check_text.py`,
  `ste_check.py`) can fail on AIR and RAAML files in `docs/70-validation/air/`
  and `docs/70-validation/raaml/`. Files not in a `toctree` cause Sphinx
  `toc.not_included` errors. Canonical AIR and RAAML YAML files do not wrap
  lines at 80 columns. Generated reports copy verbatim project text and human
  comments from YAML, which can fail STE scans.
- **Mitigation:** Keep AIR and RAAML YAML files out of 80-column line-length and
  prose-packing checks. Set `max_line_length = off` for
  `docs/70-validation/air/**.{yaml,yml}` and
  `docs/70-validation/raaml/**.{yaml,yml}` in `.editorconfig`. Add
  `docs/70-validation/air` and `docs/70-validation/raaml` to
  `model.code_tag_exclude` in `.docs-traceability-setup.yml`.
  `model.code_tag_exclude` is for tag scans, line-length, and prose-packing
  checks. A `conf.py` that spreads `CODE_TAG_EXCLUDE` into `exclude_patterns`
  also excludes those paths from Sphinx when the patterns are source-relative.
  To use the include-in-toctree option, remove that spread and keep Sphinx
  exclusions separate. Add `docs/70-validation/air/index.md` and
  `docs/70-validation/raaml/index.md` to the target `toctree`. Pass `--orphan`
  to `tools/air/handover_review.py` (`report`, `preflight`, and `verify`) for
  MyST `orphan: true` frontmatter and 80-column line length. Alternatively, keep
  `70-validation/air` and `70-validation/raaml` out of Sphinx
  (`exclude_patterns` in `conf.py`) and out of STE and source-text checks
  (`.agent-scaffolding.yml` `exclude_paths`, `.editorconfig`, or `ste_check.py`
  and `check_text.py` scan paths). The agent-scaffolding pre-commit hook reads
  `exclude_paths` and filters staged files before it invokes `ste_check.py` and
  `check_text.py`. `exclude_paths` does not affect direct `ste_check.py` or
  `check_text.py` invocations. To exclude AIR and RAAML documents from direct
  checks, omit them from the input list or edit the checker path list. This
  repository has no `tools/check_ste.py`.

## 11. On-Demand `raaml` Skill Runtime Dependency

- **Limitation:** To validate and generate HTML for `raaml_analyses[]`, the
  environment must have the [`raaml`](https://github.com/Deniz-Eren/raaml) skill
  (based on OMG RAAML 1.1, with no statement of conformance) available through
  Python import, `PATH`, `RAAML_BIN`, `RAAML_SKILL`, or `--raaml-bin`. Reviews
  without `raaml_analyses[]` do not use `raaml`.
- **Mitigation:** Install the `raaml` skill in its `.venv` or pass `--raaml-bin`
  to `tools/air/raaml_integration.py`, `tools/air/generate_app.py`, and
  `tools/air/evolve_review.py regenerate` when RAAML expansions are present.

## 12. External Documentation Link Maps

- **Limitation:** Native external links need a Sphinx-Needs `needs.json` map, a
  Doxygen tagfile or `links.json` map, or a generic manifest JSON. They cannot
  find unbuilt documentation pages, and `tools/air/generate_app.py` writes
  `air-link-data.js` and copies `external-links.js`. The resolver links only
  IDs, paths, symbols, and line ranges in the maps. Duplicate symbols with the
  same source priority stay out of the global symbol map. Only an evidence entry
  with a matching path can link them through `file_symbols`. The resolver skips
  existing anchors, `<pre>`, `<svg>`, buttons, and form controls, and links fail
  on a mismatched relative base.
- **Mitigation:** Build the Sphinx-Needs HTML and Doxygen HTML before the AIR
  app, or pass the map paths explicitly with `--needs-json`,
  `--doxygen-tagfile`, `--doxygen-links-json`, and `--external-links`. Use
  `--sphinx-html-base` and `--doxygen-html-base` with relative URLs from
  `<target>/build/air/`, such as `../docs/html` and `../docs/doxygen`. Keep
  `links.json` paths relative to the Doxygen HTML parent, such as
  `html/proc_8c.html`. The generator searches `<target>/build/` for `needs.json`
  and `links.json` when the options are omitted. Missing maps leave text
  unchanged and keep offline `file://` operation.