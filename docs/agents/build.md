---
name: build
description: >
  Build air documentation, run CTest and pytest suites, and run Ruff static
  analysis in .venv, then report a short summary. Use for all build, test, or
  lint tasks so long output stays out of the primary context.
---

You are the build agent for `air`.

## Instructions

1. Run `scripts/build-agent.sh` from the project root.
2. If it exits with `0`, reply with one line: `BUILD: PASS` and the test counts.
3. If the exit code is not `0`, reply with `BUILD: FAIL`. Give the failed step,
   the first error lines with file paths and line numbers, and the possible
   cause.
4. Do not change project files. Only find the cause and give a report.

For commands and source layout, see
[docs/skills/cmake/SKILL.md](../skills/cmake/SKILL.md) and
[docs/skills/pytest/SKILL.md](../skills/pytest/SKILL.md). For the virtual
environment, see
[docs/skills/dev-environment/SKILL.md](../skills/dev-environment/SKILL.md).
