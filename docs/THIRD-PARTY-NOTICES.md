## Purpose

Record the third-party open-source software, files, snippets, and libraries that
`air` uses. Give the license attribution and the compliance notices.

## Structure

Two numbered sections group the entries. Section 1 lists copied files and
snippets in the repository. Section 2 lists external dependencies and build
tools. Each entry gives a short summary with the source, the license type, and
the function or file path of the component.

## Formatting Rules

- Do not copy full license text blocks into this document. Write a short summary
  of the license type. Give the license name or SPDX identifier, the copyright
  holder, and a link to the license text or upstream repository.
- In Section 1 (copied files and snippets), record `Component(s) Used`,
  `Source`, and `Source License` as a short summary.
- In Section 2 (dependencies and build tools), record `Function`, `Source`, and
  `License` as a short summary.
- Do not erase entries. Add an entry when you add a third-party component, and
  keep source URLs accurate.

---

This document records the third-party open-source software, files, snippets, and
libraries that this project uses. We give thanks to the open-source community
for its work.

The notices, terms, and links below give the attribution for their open-source
licenses. **Note:** these licenses apply only to the third-party files and
dependencies in this document. They do not change the primary license of this
project. The primary license is in [LICENSE.md](../LICENSE.md).

## 1. Copied Files and Snippets

### conventionalcommits.org

* **Component(s) Used:**
  [skills/git/references/COMMITS.md](skills/git/references/COMMITS.md)
* **Source:** [conventionalcommits.org][cc-repo] (v1.0.0,
  `content/v1.0.0/index.md`)
* **Source License:** MIT License (`MIT`, Copyright (c) 2018 Conventional
  Changelog). The full license text is in the conventionalcommits.org repository
  at the source link above.

### agentskills

* **Component(s) Used:** [skills/create-skill/references/SKILLS.mdx][skills-mdx]
* **Source:** [github.com/agentskills/agentskills][agentskills]
* **Source License:** Apache License 2.0 (`Apache-2.0`, Copyright 2025
  Anthropic, PBC). The full license text is in the agentskills repository at the
  source link above.

### Semantic Versioning 2.0.0

* **Component(s) Used:**
  [skills/git/references/semver.md](skills/git/references/semver.md)
* **Source:** [github.com/semver/semver.md](https://github.com/semver/semver.md)
* **Source License:** Creative Commons Attribution 3.0 Unported (`CC-BY-3.0`).
  The full license text is at [creativecommons.org/licenses/by/3.0][cc-by-3].

### keepachangelog.com

* **Component(s) Used:**
  [skills/keepachangelog/SKILL.md](skills/keepachangelog/SKILL.md)
* **Source:** [keepachangelog.com](https://keepachangelog.com)
* **Source License:** MIT License (`MIT`). The skill describes the Keep a
  Changelog format with its own words and copies no text from the source.

## 2. Dependencies and Build Tools

### CMake

* **Function:** Build configuration and test execution (`CTest`).
* **Source:** [cmake.org](https://cmake.org)
* **License:** BSD 3-Clause License (`BSD-3-Clause`, Kitware, Inc. and
  contributors).

### Sphinx

* **Function:** Documentation generator for the HTML and needs builds.
* **Source:** [sphinx-doc.org](https://www.sphinx-doc.org)
* **License:** BSD 2-Clause License (`BSD-2-Clause`, Sphinx team).

### Sphinx-Needs

* **Function:** Docs-as-code traceability model and verification directives.
* **Source:** [sphinx-needs.com](https://sphinx-needs.com)
* **License:** MIT License (`MIT`, useblocks GmbH).

### MyST-Parser

* **Function:** Markdown parser for Sphinx documentation files.
* **Source:** [myst-parser.readthedocs.io](https://myst-parser.readthedocs.io)
* **License:** MIT License (`MIT`, Executable Books Project).

### pytest

* **Function:** Python test framework for unit and integration tests.
* **Source:** [docs.pytest.org](https://docs.pytest.org)
* **License:** MIT License (`MIT`, Holger Krekel and others).

### Ruff

* **Function:** Python linter and source code formatter.
* **Source:** [docs.astral.sh/ruff](https://docs.astral.sh/ruff)
* **License:** MIT License (`MIT`, Astral Software Inc.).

### Node.js

* **Function:** Optional runtime for strict Mermaid diagram content checks
  (`--strict-app` and `tools/air/lint_diagrams.py`).
* **Source:** [nodejs.org](https://nodejs.org)
* **License:** MIT License (`MIT`, OpenJS Foundation and contributors).

### PyYAML

* **Function:** YAML parser and emitter for AIR Review YAML files.
* **Source:** [pyyaml.org](https://pyyaml.org)
* **License:** MIT License (`MIT`, Kirill Simonov and contributors).

### jsonschema-rs

* **Function:** JSON Schema Draft 2020-12 validator for AIR Review YAML files.
* **Source:** [github.com/Stranger6667/jsonschema][jsonschema-rs]
* **License:** MIT License (`MIT`, Dmitry Dygalo and contributors).

### tree-sitter

* **Function:** Python runtime to parse source code components into syntax
  trees.
* **Source:** [github.com/tree-sitter/py-tree-sitter][py-tree-sitter]
* **License:** MIT License (`MIT`, Max Brunsfeld, GitHub, and contributors).

### tree-sitter-c

* **Function:** C language grammar for parsed component fingerprints.
* **Source:** [github.com/tree-sitter/tree-sitter-c][tree-sitter-c]
* **License:** MIT License (`MIT`, Max Brunsfeld, Amaan Qureshi, and
  contributors).

### tree-sitter-cpp

* **Function:** C++ language grammar for parsed component fingerprints.
* **Source:** [github.com/tree-sitter/tree-sitter-cpp][tree-sitter-cpp]
* **License:** MIT License (`MIT`, Max Brunsfeld, Amaan Qureshi, and
  contributors).

[cc-repo]: https://github.com/conventional-commits/conventionalcommits.org
[skills-mdx]: skills/create-skill/references/SKILLS.mdx
[agentskills]:
  https://github.com/agentskills/agentskills/blob/main/docs/specification.mdx
[cc-by-3]: https://creativecommons.org/licenses/by/3.0/legalcode
[jsonschema-rs]: https://github.com/Stranger6667/jsonschema
[py-tree-sitter]: https://github.com/tree-sitter/py-tree-sitter
[tree-sitter-c]: https://github.com/tree-sitter/tree-sitter-c
[tree-sitter-cpp]: https://github.com/tree-sitter/tree-sitter-cpp
