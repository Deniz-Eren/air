#!/usr/bin/env bash
##
# @file     build-agent.sh
# @brief    Build documentation, run CTest and pytest, and lint Python code
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

# Exit code is 0 for PASS and non-zero for FAIL.
set -euo pipefail
cd "$(dirname "$0")/.."

run() {
  # shellcheck disable=SC1091
  (source .venv/bin/activate && "$@")
}

PY_DIRS=(config tools tests scripts)
[ -d src ] && PY_DIRS+=(src)

echo "==> build"
run cmake -B build -S .
run cmake --build build

echo "==> test"
run ctest --test-dir build --output-on-failure
run pytest -q

echo "==> lint"
run ruff check "${PY_DIRS[@]}"

echo "BUILD: PASS"
