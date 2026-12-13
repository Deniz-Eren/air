---
name: pytest
description: >
  Run Python unit and integration test suites for air with pytest and enforce
  VER_ traceability tags in test files. Use this skill when you run or add
  Python tests under tests/.
---

# pytest

`air` uses `pytest` inside `.venv` to execute Python unit, integration, and
end-to-end tests under `tests/`.

## Commands

Run the full Python test suite:

```bash
.venv/bin/pytest -q
```

Run one test file with verbose output:

```bash
.venv/bin/pytest -v tests/traceability/test_tag_scan.py
```

Run tests that match a keyword:

```bash
.venv/bin/pytest -k audit
```

## Traceability rules for test files

- Match one of `model.test_file_patterns` in `.docs-traceability-setup.yml`
  (`test_*`, `*_test.*`, or `check_*`).
- Put at least one `# need:: VER_<DOMAIN>_<NNNN>` tag in each test file outside
  the Doxygen file header.
- Do not put `SYS_` or `SWR_` IDs in test code. Record requirement links one
  time in `:verifies:` on the `{ver}` item in `docs/60-verification/`.

## Build agent integration

`scripts/build-agent.sh` runs `.venv/bin/pytest -q` after CTest checks.
