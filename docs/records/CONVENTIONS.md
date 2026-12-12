# Conventions

## Purpose

Record the active engineering conventions (`con`) of `air`.

## Structure

Each convention has a `### CNV_<NNNN> — Title` heading followed by one `{con}`
directive. That directive traces the decision that established the convention.

## Formatting Rules

- Update each convention in position so it always shows current practice.
- Mark retired conventions with `:status: obsolete`.
- Do not use an assigned ID again or rename it.

```{needtable} All conventions
:types: con
:columns: id; title; status; traces as "Traces to"; traces_back as "Traced by"
```

### CNV_0001 — In-Code Traceability Tags

```{con} In-code traceability tags
:id: CNV_0001
:status: active
:traces: ADR_0002

Use comment lines that start with `need:: <ID>` near related code or inside the
module docstring. Implementation code links only `ARC_`, `ICD_`, or `COMP_` IDs.
Test files link `VER_` IDs.
```

### CNV_0002 — Source Text Conventions

```{con} Source text conventions
:id: CNV_0002
:status: active
:traces: ADR_0002

Wrap source and documentation files to the 80-column limit in `.editorconfig`
and pack prose paragraphs greedily as validated by `docs-traceability-setup`.
```

### CNV_0003 — File Header and Copyright Blocks

```{con} File header and copyright blocks
:id: CNV_0003
:status: active
:traces: ADR_0001, ADR_0002

Start each Python, CMake, shell, and C/C++ file with a Doxygen header that has
`@file`, `@brief`, and `@copyright` lines from `[file-header]` in
`.editorconfig`. Put `# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>`
and `# SPDX-License-Identifier: MIT` at the top of YAML, TOML, and INI files.
```

### CNV_0004 — File Naming and Layered Documentation Layout

```{con} File naming and layered documentation layout
:id: CNV_0004
:status: active
:traces: ADR_0001, ADR_0002

Use UPPERCASE filenames for record files in `docs/records/` and
`docs/THIRD-PARTY-NOTICES.md`. Use lowercase `<domain>.md` filenames in
`docs/20-system/` through `docs/60-verification/`, `<ID>.md` filenames for
decisions, `docs/skills/<name>/SKILL.md` for skills, and `docs/agents/<name>.md`
for agent definitions.
```

### CNV_0005 — Technical Writing with STE

```{con} Technical writing with STE
:id: CNV_0005
:status: active
:traces: WDR_0001

Write all project documentation in STE with `ste-writing-skill`. Do automated
scans and manually verify word meaning, part of speech, active voice, and
three-word noun clusters. Keep technical terms in `technical_terms.txt` and
multi-word phrases in `allowed_phrases.txt`.
```
