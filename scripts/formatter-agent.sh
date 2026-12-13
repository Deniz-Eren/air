#!/usr/bin/env bash
##
# @file     formatter-agent.sh
# @brief    Check or apply Ruff Python source formatting in .venv
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

# Command: scripts/formatter-agent.sh [--fix] Exit code is 0 when formatting
# passes and non-zero on violations.
set -euo pipefail
cd "$(dirname "$0")/.."

FIX=0
[ "${1:-}" = "--fix" ] && FIX=1

run() {
  # shellcheck disable=SC1091
  (source .venv/bin/activate && "$@")
}

SRC_DIRS=(config tools tests scripts)
[ -d src ] && SRC_DIRS+=(src)
mode=$([ "$FIX" -eq 1 ] && echo fix || echo check)
echo "==> format ($mode): ${SRC_DIRS[*]}"

if [ "$FIX" -eq 1 ]; then
  run ruff format "${SRC_DIRS[@]}"
else
  run ruff format --check "${SRC_DIRS[@]}"
fi

echo "FORMAT: PASS"
