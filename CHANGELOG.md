## Purpose

Record the important changes of `air`. The format uses [Keep a
Changelog](https://keepachangelog.com).

## Structure

- The `## [Unreleased]` section is at the top. Below it, the releases are newest
  first.
- Category headings of level 3 in each section are `### Added`, `### Changed`,
  `### Deprecated`, `### Removed`, `### Fixed`, and `### Security`. Put a
  heading into the file only when the section has content for it.

## Formatting Rules

- Release heading: `## [x.y.z] - YYYY-MM-DD`.
- The entries in each category are newest first.
- Write each entry as a complete sentence with a period at the end.

## [Unreleased]

### Added

- Foundational AIR Agent Skill entry point (`SKILL.md`), modular references
  (`methodology.md`, `workflows.md`, `domain-taxonomy.md`,
  `questionnaire-design.md`), starter YAML template
  (`assets/templates/questionnaire-starter.yaml`), and structure unit tests.
- Validation layer (`docs/70-validation/air/index.md`), target-project template
  (`assets/templates/validation-air-index.md`), `ADR_0007`, `SWR_SCHEMA_0003`,
  and `SWR_APP_0003` mandating `docs/70-validation/air/` for canonical review
  and approval YAML files and HTML application YAML outputs.
- Strict cross-project schema enforcement (`additionalProperties: false` with
  explicit `extensions`), approval traceability (`decided_by`, `decided_at`,
  `approved_in_version`, `review.approval`, `commit_ref`, and sealed
  `content_sha256` digests), `--print-sha256`, and `SWR_SCHEMA_0002`.
- AIR YAML specification v1.0.0 (`assets/schemas/air-review.schema.json`),
  schema reference (`references/yaml-schema.md`), realistic sample review
  (`assets/examples/sample-review.yaml`), validator
  (`scripts/validate_review.py`), unit tests, and `ADR_0006`.
- Architecture decision (`ADR_0005`) and software requirement (`SWR_APP_0002`)
  specifying `build/air/` of the target project as the output directory for
  generated HTML review pages.
- Layered Sphinx-Needs traceability model for the `CORE`, `SCHEMA`, `APP`,
  `EVOLUTION`, and `HANDOVER` domains.
- Project scaffolding with `agent-scaffolding` 0.4.0 and
  `docs-traceability-setup` 0.1.0, configured in `.agent-scaffolding.yml` and
  `.docs-traceability-setup.yml`.
- Immutable pre-existing bootstrap specification at
  `docs/records/bootstrap/inception-prompt.md`.
