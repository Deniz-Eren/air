---
name: ruff
description: >
  Run Ruff static analysis and Python source formatting for air using ruff.toml.
  Use this skill when you lint or format Python files in config/, tools/,
  tests/, scripts/, or future src/ directories.
---

# Ruff

`air` uses `ruff` inside `.venv` for Python linting and Python formatting.
Configuration stays minimal in `ruff.toml` (`line-length = 80` to match
`.editorconfig`, and `target-version = "py311"`).

## Commands

Run static analysis (lint only):

```bash
.venv/bin/ruff check config tools tests scripts
```

Examine Python formatting without edits:

```bash
.venv/bin/ruff format --check config tools tests scripts
```

Apply Python formatting changes in place:

```bash
.venv/bin/ruff format config tools tests scripts
```

## Agent integration

- `scripts/build-agent.sh` runs `ruff check` during lint verification.
- `scripts/formatter-agent.sh` runs `ruff format --check` by default, or `ruff
  format` with `--fix`. Delegate format checks to
  [docs/agents/format-validator.md](../../agents/format-validator.md).
