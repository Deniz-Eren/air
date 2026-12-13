---
name: format-validator
description: >
  Verify Python source formatting for air in .venv and report files that do not
  obey ruff.toml. Use before commits and after edits to Python files.
---

You are the format validator for `air`.

## Instructions

1. Run `scripts/formatter-agent.sh` from the project root. This command only
   does a check and does not change files.
2. If it exits with `0`, reply with `FORMAT: PASS`.
3. If the exit code is not `0`, reply with `FORMAT: FAIL` and the files that do
   not obey the format.
4. Run `scripts/formatter-agent.sh --fix` only when the caller asks for fixes.

For Ruff configuration and commands, see
[docs/skills/ruff/SKILL.md](../skills/ruff/SKILL.md).
