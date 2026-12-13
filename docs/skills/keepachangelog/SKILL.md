---
name: keepachangelog
description: >
  Keep CHANGELOG.md in the Keep a Changelog format. Use this skill when you
  record a change, make a release, or update release notes.
license: MIT
---

# Keep a Changelog

`CHANGELOG.md` at the project root records the important changes of `air` for
its users. The format uses [Keep a Changelog](https://keepachangelog.com).

## Structure

- The file starts with `## Purpose`, `## Structure`, and `## Formatting Rules`.
  The release sections follow them.
- Use one section for each release: `## [VERSION] - YYYY-MM-DD`, newest first.
- Keep `## [Unreleased]` at the top for changes without a release.
- Use level-3 headings only when they have content: `### Added`, `### Changed`,
  `### Deprecated`, `### Removed`, `### Fixed`, and `### Security`.
- Put entries in each category newest first.

## Procedure

1. Add each important change at the top of its category in `## [Unreleased]`.
   Write one complete sentence with a period for users, not a raw git log.
2. For a release, change `## [Unreleased]` to `## [VERSION] - YYYY-MM-DD`, then
   add an empty `## [Unreleased]` section above it.
3. Follow [Semantic Versioning](../git/references/semver.md) for version
   numbers.
4. Group related commits into one clear user-facing entry.
