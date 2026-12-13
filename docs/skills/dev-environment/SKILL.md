---
name: dev-environment
description: >
  Set up, enter, and maintain the native Python virtual environment (.venv) for
  air. Use before you build docs, run tests, lint, format, add Python
  dependencies, or troubleshoot environment errors.
---

# Development Environment

**Type:** Native (Python virtual environment in `.venv`).

## Setup

Make the virtual environment and install pinned dependencies from
`requirements.txt`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Smoke test

Verify that all necessary packages load from `.venv`:

```bash
.venv/bin/python -c "import sphinx, sphinx_needs, myst_parser"
.venv/bin/pytest --version
.venv/bin/ruff --version
```

## Activate and Run

Activate `.venv` in your shell or call binaries directly through `.venv/bin/`:

```bash
source .venv/bin/activate
```

`scripts/build-agent.sh` and `scripts/formatter-agent.sh` activate `.venv`
automatically before they run CMake, CTest, pytest, and Ruff.

## Dependencies

Declare all Python runtime, documentation, test, static analysis, and formatter
dependencies in `requirements.txt`. After you change `requirements.txt`:

1. Run `.venv/bin/pip install -r requirements.txt`.
2. Add or update the summary attribution entry in
   [docs/THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md).

## Troubleshooting

| Symptom | Correction |
| --- | --- |
| Missing doc packages | Run `.venv/bin/pip install -r requirements.txt`. |
| Missing `.venv` binary | Recreate `.venv` and install `requirements.txt`. |
| Graphviz flow skipped | Install the `graphviz` package (`dot` on `PATH`). |
