---
name: cmake
description: >
  Configure, build, test, and clean air with CMake, CTest, and Sphinx-Needs
  out-of-source in build/. Use this skill when you build documentation, export
  needs.json, or run CTest traceability checks.
---

# CMake and CTest

`air` builds documentation out-of-source with CMake (`build.cmake_mode:`
`subdirectory`), root `CMakeLists.txt`, and `docs/CMakeLists.txt`. All generated
artifacts stay in `build/docs/`.

## Commands

Configure and build HTML documentation (with warnings as errors):

```bash
cmake -B build -S .
cmake --build build
```

Export `build/docs/needs/needs.json` explicitly:

```bash
cmake --build build --target docs-needs
```

Run all CTest checks (`traceability.unit`, `docs.html`, `docs.needs`,
`docs.audit`):

```bash
ctest --test-dir build --output-on-failure
```

Clean generated build output:

```bash
rm -rf build
```

## Source layout

- `CMakeLists.txt`: Root CMake project (`air`), enables CTest and adds `docs/`.
- `docs/CMakeLists.txt`: Detects `.venv/bin/python`, defines `docs` and
  `docs-needs` targets, and registers CTest checks.
- `config/sphinx/`: Sphinx configuration, `needs_model.py`, `tag_scan.py`,
  `need_tag_check.py`, and `readme_include.py`.
- `tools/traceability/check_needs_audit.py`: Standalone `needs.json` auditor.

## Build agent integration

`scripts/build-agent.sh` runs `cmake -B build -S .`, `cmake --build build`, and
`ctest --test-dir build --output-on-failure` inside `.venv`. Delegate normal
build runs to [docs/agents/build.md](../../agents/build.md).
