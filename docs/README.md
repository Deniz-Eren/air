# Documentation Contributor Guide

This guide tells how the docs-as-code traceability model of `air` operates.
Sphinx does not include this file when it builds docs.

## Layout and Model

This layout organizes documents by abstraction level from `00-overview/` through
`70-validation/`, plus project records in `records/`. Write each item one time
as a Sphinx-Needs directive with a permanent ID, one status, and forward links
only. Sphinx-Needs calculates all back-links, indexes, and coverage views.

## Syntax, IDs, Links, Statuses, and Tags

- **Markup:** `.docs-traceability-setup.yml` sets the primary markup (`myst`).
  Nested child items use four backticks on the parent directive.
- **IDs:** Permanent IDs use four-digit zero-padded numbers (`id.style: number`,
  `id.digits: 4`). Do not use an ID again or rename it. Update its status.
- **Links:** Write forward links only (`derives`, `satisfies`, `refines`,
  `verifies`, `drives`, `governs`, `traces`, `supersedes`).
- **Statuses:** Normative items and conventions use `draft`, `active`, or
  `obsolete`. Decisions use `proposed`, `accepted`, `superseded`, or
  `deprecated`. Planning records use `open`, `in_progress`, `done`, or
  `cancelled`.
- **Tags:** Mark non-verified requirements with `informational`. Give each `ver`
  item one method tag from `model.ver_method_tags` (`unit`, `integration`,
  `e2e`, or `analysis`).

## In-Code Traceability Tags

- Put comment tags `need:: <ID> [<ID> ...]` near the related implementation or
  in the module docstring (not in the file header).
- Implementation code references only `ARC_`, `ICD_`, or `COMP_` IDs.
- Test files reference `VER_` IDs, and each test file must carry at least one
  `VER_` ID.
- Do not put `SYS_`, `SWR_`, `ADR_`, `BDR_`, `WDR_`, `CNV_`, `TSK_`, or `RDM_`
  IDs in source code.

## Build and Test Procedures

For the virtual environment setup, see the [dev-environment
skill](skills/dev-environment/SKILL.md). For the CMake targets and CTest
verification steps, see the [cmake skill](skills/cmake/SKILL.md).

## Source Text and STE Rules

Source and documentation files use an 80-column maximum line length, greedy
prose packing, and Doxygen file headers. The `docs-traceability-setup` skill
validates these rules directly from `.docs-traceability-setup.yml` and
`.editorconfig`. All project documentation also obeys STE with
`ste-writing-skill` and the local `technical_terms.txt` and
`allowed_phrases.txt` glossary files.
