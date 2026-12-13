##
# @file     install_target_hooks.py
# @brief    Install AIR approval governance hooks into a target Git repository
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Install pre-commit, post-commit, and pre-push AIR hooks into target repo."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_TEMPLATES_DIR = REPO_ROOT / "assets" / "templates" / "hooks"
HOOK_NAMES = ("pre-commit", "post-commit", "pre-push")


def _resolve_hooks_dir(target_repo: Path) -> Path | None:
    proc = subprocess.run(
        ["git", "-C", str(target_repo), "rev-parse", "--git-path", "hooks"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else (target_repo / path).resolve()


def install_hooks(
    target_repo: Path, *, check_only: bool = False
) -> tuple[bool, list[str]]:
    """Install or check AIR approval hooks in the target repo hooks dir."""
    hooks_dir = _resolve_hooks_dir(target_repo)
    if hooks_dir is None:
        return False, [f"Not a Git repository: {target_repo}"]
    if check_only and not hooks_dir.is_dir():
        return False, [f"Missing Git hooks directory: {hooks_dir}"]
    if not check_only:
        hooks_dir.mkdir(parents=True, exist_ok=True)

    messages: list[str] = []
    ok = True
    check_script = (
        REPO_ROOT / "tools" / "air" / "verify_approvals.py"
    ).resolve()
    python_exe = sys.executable

    for name in HOOK_NAMES:
        tpl = HOOK_TEMPLATES_DIR / name
        dest = hooks_dir / name
        content = (
            tpl.read_text(encoding="utf-8")
            .replace("@@AIR_CHECK_APPROVALS@@", str(check_script))
            .replace("@@AIR_PYTHON@@", python_exe)
        )
        if check_only:
            if (
                not dest.is_file()
                or not os.access(dest, os.X_OK)
                or dest.read_text(encoding="utf-8") != content
            ):
                ok = False
                messages.append(f"missing, non-executable, or outdated: {dest}")
            else:
                messages.append(f"installed: {dest}")
            continue
        dest.write_text(content, encoding="utf-8")
        dest.chmod(
            dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )
        messages.append(f"installed: {dest}")
    return ok, messages


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for target repository AIR hook installation."""
    parser = argparse.ArgumentParser(
        description="Install AIR approval hooks in a target Git repository."
    )
    parser.add_argument(
        "target_repo",
        type=Path,
        help="Path to the target Git repository root.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check whether AIR hooks are installed without modifying files.",
    )
    args = parser.parse_args(argv)
    ok, messages = install_hooks(
        args.target_repo.resolve(), check_only=args.check
    )
    for msg in messages:
        print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
