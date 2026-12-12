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

- Layered Sphinx-Needs traceability model for the `CORE`, `SCHEMA`, `APP`,
  `EVOLUTION`, and `HANDOVER` domains.
- Project scaffolding with `agent-scaffolding` 0.4.0 and
  `docs-traceability-setup` 0.1.0, configured in `.agent-scaffolding.yml` and
  `.docs-traceability-setup.yml`.
- Immutable pre-existing bootstrap specification at
  `docs/records/bootstrap/inception-prompt.md`.
