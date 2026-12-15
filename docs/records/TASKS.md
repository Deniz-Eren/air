# Tasks

## Purpose

Record active, temporary engineering tasks (`task`) for `air`.

## Structure

Tasks are in importance sequence (most important first) and link into the
normative model through `:traces:`.

## Formatting Rules

- Normative specifications and records must not link to `TSK_` items.
- Move completed or cancelled tasks with no edits into [HISTORY.md](HISTORY.md)
  with status `done` or `cancelled`.

```{needtable} All tasks
:types: task
:filter: docname == 'records/TASKS'
:columns: id; title; status; traces as "Traces to"; traces_back as "Traced by"
```

### TSK_0008 — Prevent loss of target hook files with checks and snippets

```{task} Prevent loss of target hook files with checks and snippets
---
id: TSK_0008
status: open
traces: >-
  SYS_CORE_0001, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, ADR_0009
---

Update `tools/air/install_target_hooks.py` to find `core.hooksPath`, symbolic
links, and installed non-AIR hooks before it writes a file. Do not replace an
installed hook file automatically. Show clear error output and manual
integration instructions. Do not write through a symbolic link. Add `--detect`
for read-only inspection and `--print-snippet` for shell snippets with no
absolute paths below `$HOME`.

Update `SKILL.md` and `references/workflows.md` to examine hooks first. When the
target has non-AIR Git hooks, recommend manual snippet integration. Add tests
for symbolic links, `core.hooksPath`, local hooks, `--detect`, and
`--print-snippet`.
```

### TSK_0009 — Add a standalone Python script for the AIR virtual environment

```{task} Add a standalone Python script for the AIR virtual environment
---
id: TSK_0009
status: open
traces: >-
  SYS_CORE_0001, SWR_CORE_0001, SWR_SCHEMA_0001, ADR_0009
---

Add a `scripts/air-python` script (mode `0755`) that selects `${AIR_PYTHON:-}`,
then `$SKILL/.venv/bin/python3`, and then `python3` on `PATH`. Update
`SKILL.md`, `references/workflows.md`, `references/yaml-schema.md`,
`references/known-limitations.md`, and hook templates in
`assets/templates/hooks/` to start `scripts/air-python`. Add automatic tests to
make sure the script selects `AIR_PYTHON`, `.venv`, and system `python3`
correctly.
```

### TSK_0010 — Prevent Sphinx, source-text, and STE errors in targets

```{task} Prevent Sphinx, source-text, and STE errors in targets
---
id: TSK_0010
status: open
traces: >-
  SYS_CORE_0001, SWR_SCHEMA_0003, SYS_HANDOVER_0001, SWR_HANDOVER_0001, ADR_0007
---

Record Sphinx (`docs-traceability-setup`) and STE integration steps in
`SKILL.md`, `references/workflows.md`, and `references/known-limitations.md`.
Show how to add `docs/70-validation/air/index.md` to `toctree`, or show how to
keep `70-validation/air` out of Sphinx and STE checks. Format Markdown lines to
80 columns in `tools/air/handover_review.py` (`report`, `preflight`, and
`verify`). Add an optional `--orphan` flag for the MyST `:orphan:` header. Add
automatic tests for 80-column report output and `--orphan`.
```

### TSK_0017 — Make YAML output the same in CLI tools and the HTML application

```{task} Make YAML output the same in CLI tools and the HTML application
---
id: TSK_0017
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_APP_0001, SWR_APP_0001, ICD_APP_0001
---

Add one standard layout for YAML output in Python CLI tools and
`assets/templates/app/yaml-codec.js`. All CLI tools and the HTML application
must export the same YAML layout. Standard `diff` tools then show only human
decision, comment, and approval changes.

Do not include YAML files for AIR reviews in checks for 80-column line length or
prose packing. Record this rule in `.editorconfig`,
`.docs-traceability-setup.yml`, `SKILL.md`, `references/workflows.md`, and
`references/known-limitations.md`. Add automatic tests to make sure Python CLI
output and `yaml-codec.js` output are the same.
```

### TSK_0018 — Repair `[hidden]` banner CSS and make `#freeze-banner` small

```{task} Repair `[hidden]` banner CSS and make `#freeze-banner` small
---
id: TSK_0018
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003
---

Update `assets/templates/app/styles.css` to apply `display: none` to all
`[hidden]` elements. That rule must override `display: flex` on `.banner`. Make
sure the browser does not show `#freeze-banner` or `#recovery-banner` when
`hidden` is set. When the review is frozen, make `#freeze-banner` small to use
less screen area. Add automatic CSS and DOM tests to examine banner display in
active and frozen conditions.
```

### TSK_0019 — Keep selected YAML file to export in the HTML application

```{task} Keep selected YAML file to export in the HTML application
---
id: TSK_0019
status: open
traces: >-
  SYS_APP_0001, SWR_APP_0001, SWR_APP_0003, ICD_APP_0001
---

Update `assets/templates/app/app.js` and `assets/templates/app/index.html` to
keep the selected `FileSystemFileHandle` after the application writes a file.
Also keep that value after `showOpenFilePicker` opens a file. Add a top-bar
`Save` button and a `Ctrl+S` command that write directly to that selected file.
Give `showSaveFilePicker` a stable `id` and `startIn: ui.fileHandle` to keep the
last directory selected. When the browser lets the application do it, keep
`FileSystemFileHandle` values in `IndexedDB`.

Add an optional `--serve` flag on `127.0.0.1` in `tools/air/generate_app.py`.
That mode writes YAML directly to `docs/70-validation/air/` and does not open a
file window. Keep offline `file://` operation available. Add automatic tests for
target file output, `showSaveFilePicker` parameters, and HTTP output paths on
`127.0.0.1`.
```

### TSK_0011 — Write parsed fingerprint model and schema rules for components

```{task} Write parsed fingerprint model and schema rules for components
---
id: TSK_0011
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  ADR_0009
---

Write an ADR that replaces line-number fingerprints with parsed component
fingerprints for Python, C, and C++. Changes to one component must keep
approvals for other components in the same file active. Record standard
component identity in `assets/schemas/air-review.schema.json` that stays
compatible with previous files. Include full symbol names and optional component
types for functions, methods, classes, `struct`, `union`, `enum`, `namespace`,
`typedef`, and `#define` items.

Keep `lines` as one range (`N` or `N-M`). Record that rule in
`references/yaml-schema.md` and `references/questionnaire-design.md`. Validate
that `start <= end` in `scripts/validate_review.py`. Select the C and C++ parser
dependency for `requirements.txt` and `docs/THIRD-PARTY-NOTICES.md`.
```

### TSK_0012 — Add a Python AST parser for component fingerprints

```{task} Add a Python AST parser for component fingerprints
---
id: TSK_0012
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  COMP_EVOLUTION_0001
---

Add a parser interface in `tools/air/` for `code_fingerprint.py`. Add a full AST
parser for Python components. Find top-level and inner `def`, `async def`,
`class`, method, `@decorator`, and module constant items with full symbol names.
Calculate standard SHA-256 fingerprints from each parsed component.

Line changes or changes to other components must keep the fingerprint the same.
Add automatic tests that change code above and below an approved Python function
or class. Make sure that components with no changes keep active approvals.
```

### TSK_0013 — Add a C and C++ parser for component fingerprints

```{task} Add a C and C++ parser for component fingerprints
---
id: TSK_0013
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0004, SYS_EVOLUTION_0001, SWR_EVOLUTION_0003,
  COMP_EVOLUTION_0001
---

Replace the brace-count method in `tools/air/code_fingerprint.py` with the
selected C and C++ parser. Find C and C++ functions, methods, `class`, `struct`,
`union`, `enum`, `namespace`, `template`, `typedef`, `using`, and `#define`
items. Calculate standard SHA-256 fingerprints for each parsed component. Parse
comments, string literals, and `#ifdef` sections without syntax errors.

Record each third-party parser in `requirements.txt` and
`docs/THIRD-PARTY-NOTICES.md`. Add automatic tests that change one C or C++
component. Make sure that components with no changes keep the same fingerprints
after line changes.
```

### TSK_0014 — Connect parsed component fingerprints to approval verification

```{task} Connect parsed component fingerprints to approval verification
---
id: TSK_0014
status: open
traces: >-
  SYS_EVOLUTION_0001, SWR_EVOLUTION_0003, COMP_EVOLUTION_0001, ADR_0009
---

Update `code_fingerprint.py`, `verify_approvals.py`, and `handover_review.py` in
`tools/air/` to calculate component fingerprints for Python, C, and C++ targets.
When a component is missing, has a different name, or identifies two or more
items, show an error message. Do not select a line range automatically. Keep
full-file fingerprints for non-code files (for example, YAML, Markdown, shell,
and CMake). Update `references/known-limitations.md`,
`references/yaml-schema.md`, and component verification documents. Add
end-to-end hook tests to make sure line changes in Python, C, or C++ files keep
other approvals active.
```

### TSK_0015 — Add checks for repository evidence and browser-compatible files

```{task} Add checks for repository evidence and browser-compatible files
---
id: TSK_0015
status: open
traces: >-
  SYS_SCHEMA_0001, SWR_SCHEMA_0001, SYS_APP_0001, SWR_APP_0001
---

Add `--repo <target>` to `scripts/validate_review.py` to make sure given paths
in `evidence[]`, `code_targets[]`, `annotations[]`, and conformance records are
in `<target>`. Make sure each given `lines` range stays in the line limit of the
target file. When `--repo` is set and `--skip-validate` is not set, do this
check automatically in `tools/air/generate_app.py`.

Scan YAML tokens with `yaml.scan()` in `tools/air/generate_app.py` and reject
YAML `&`, `*`, `<<`, `!`, and multi-document YAML files. Show a notice for
Mermaid diagram headers not in the included `mermaid-offline.js` set. When
`--strict-app` is set, stop with an error. Add automatic tests for each error
and notice path.
```

### TSK_0016 — Write skill rules and show relative CLI paths

```{task} Write skill rules and show relative CLI paths
---
id: TSK_0016
status: open
traces: >-
  SYS_CORE_0001, SWR_CORE_0004, SYS_APP_0001, ADR_0010
---

Update `references/domain-taxonomy.md` to give each read-only `system_skill` one
decision with 1:1 `skill_name` and `upstream_producer`. Record that equivalent
`project_local` skills can use one decision unless one skill must have an
isolated review. Update `tools/air/generate_app.py` and
`tools/air/install_target_hooks.py` to write paths relative to `<target>` (or
`~`) on standard output. Do not write absolute paths below `$HOME`. Add
automatic tests for relative path output.
```
