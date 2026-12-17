##
# @file     install_target_hooks.py
# @brief    Install AIR approval governance hooks into a target Git repository
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Inspect, snippet, and safely install AIR hooks into a target Git repo."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_TEMPLATES_DIR = REPO_ROOT / "assets" / "templates" / "hooks"
HOOK_NAMES = ("pre-commit", "post-commit", "pre-push")
MANAGED_MARKER_PREFIX = "# air-managed-hook: "
MANUAL_SNIPPET_CMD = (
    '"$SKILL/scripts/air-python" '
    '"$SKILL/tools/air/install_target_hooks.py" --print-snippet'
)


@dataclass(frozen=True)
class HookEntry:
    """Inspection result for one Git hook path."""

    name: str
    path: Path
    status: str
    detail: str = ""


@dataclass(frozen=True)
class HookInspection:
    """Read-only inspection of target repository Git hook configuration."""

    target_repo: Path
    is_git_repo: bool
    hooks_dir: Path | None
    hooks_dir_exists: bool
    hooks_dir_is_symlink: bool
    hooks_dir_symlink_target: str | None
    core_hooks_path: str | None
    entries: tuple[HookEntry, ...]
    blockers: tuple[str, ...]
    all_air_installed: bool
    safe_to_install: bool


def _get_core_hooks_path(target_repo: Path) -> str | None:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(target_repo),
            "config",
            "--get",
            "core.hooksPath",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip()
    return raw if raw else None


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
    if path.is_absolute():
        return Path(os.path.normpath(str(path)))
    return Path(os.path.normpath(str(target_repo / path)))


def _portable_home_path(path: Path) -> str:
    """Format path without any absolute prefix below $HOME."""
    home_raw = Path(os.path.abspath(os.path.expanduser("~")))
    home_resolved = home_raw.resolve()
    raw = Path(os.path.abspath(str(path)))

    for base in (home_raw, home_resolved):
        try:
            rel = raw.relative_to(base)
            return "$HOME" if rel == Path(".") else f"$HOME/{rel.as_posix()}"
        except ValueError:
            pass

    resolved = raw.resolve()
    try:
        rel = resolved.relative_to(home_resolved)
        return "$HOME" if rel == Path(".") else f"$HOME/{rel.as_posix()}"
    except ValueError:
        return raw.as_posix()


def format_display_path(path: Path | str, base: Path | None = None) -> str:
    """Format a path relative to base or ~ without paths below $HOME."""
    p = path if isinstance(path, Path) else Path(path)
    if not p.is_absolute():
        return p.as_posix()

    raw = Path(os.path.abspath(str(p)))
    resolved = raw.resolve(strict=False)

    if base is not None:
        base_raw = Path(os.path.abspath(str(base)))
        base_resolved = base_raw.resolve(strict=False)
        for cand, root in (
            (raw, base_raw),
            (raw, base_resolved),
            (resolved, base_resolved),
        ):
            try:
                rel = cand.relative_to(root)
                return "." if rel == Path(".") else rel.as_posix()
            except ValueError:
                pass

    home_expanded = os.path.expanduser("~")
    if os.path.isabs(home_expanded):
        home_raw = Path(os.path.abspath(home_expanded))
        home_resolved = home_raw.resolve(strict=False)
        if home_raw != Path(home_raw.anchor):
            for cand, root in (
                (raw, home_raw),
                (raw, home_resolved),
                (resolved, home_resolved),
            ):
                try:
                    rel = cand.relative_to(root)
                    return "~" if rel == Path(".") else f"~/{rel.as_posix()}"
                except ValueError:
                    pass

    return raw.as_posix()


def render_hook_content(
    name: str,
    *,
    check_script: Path | None = None,
    skill_dir: Path | None = None,
) -> str:
    """Render one standalone AIR Git hook template."""
    root = (skill_dir if skill_dir is not None else REPO_ROOT).resolve()
    script = (
        check_script
        if check_script is not None
        else (root / "tools" / "air" / "verify_approvals.py").resolve()
    )
    tpl = HOOK_TEMPLATES_DIR / name
    return (
        tpl.read_text(encoding="utf-8")
        .replace("@@AIR_SKILL_DIR@@", str(root))
        .replace("@@AIR_CHECK_APPROVALS@@", str(script))
    )


def _is_air_managed_content(text: str, hook_name: str) -> bool:
    """Return True if text matches a standalone AIR-managed hook template."""
    marker = f"{MANAGED_MARKER_PREFIX}{hook_name}"
    lines = text.splitlines()
    if marker in lines:
        return True
    has_file_tag = f"# @file     {hook_name}" in lines
    has_brief = (
        "# @brief    Target-repository " in text
        or "# @brief    Target-repo " in text
    )
    return has_file_tag and has_brief and "verify_approvals.py" in text


def detect_hooks(target_repo: Path) -> HookInspection:
    """Inspect target Git hooks in read-only mode without modifying files."""
    display_target = format_display_path(target_repo)
    hooks_dir = _resolve_hooks_dir(target_repo)
    if hooks_dir is None:
        return HookInspection(
            target_repo=target_repo,
            is_git_repo=False,
            hooks_dir=None,
            hooks_dir_exists=False,
            hooks_dir_is_symlink=False,
            hooks_dir_symlink_target=None,
            core_hooks_path=None,
            entries=(),
            blockers=(f"Not a Git repository: {display_target}",),
            all_air_installed=False,
            safe_to_install=False,
        )

    core_hooks_path = _get_core_hooks_path(target_repo)
    hooks_dir_is_symlink = hooks_dir.is_symlink()
    hooks_dir_symlink_target = (
        os.readlink(hooks_dir) if hooks_dir_is_symlink else None
    )
    hooks_dir_exists = (
        not hooks_dir_is_symlink
        and os.path.lexists(hooks_dir)
        and hooks_dir.is_dir()
    )

    display_hooks_dir = format_display_path(hooks_dir, base=target_repo)
    display_core_hooks = (
        format_display_path(core_hooks_path, base=target_repo)
        if core_hooks_path is not None
        else None
    )
    display_hooks_symlink = (
        format_display_path(hooks_dir_symlink_target, base=target_repo)
        if hooks_dir_symlink_target is not None
        else None
    )

    blockers: list[str] = []
    if core_hooks_path is not None:
        blockers.append(
            f"core.hooksPath is configured ('{display_core_hooks}' -> "
            f"{display_hooks_dir})"
        )
    if hooks_dir_is_symlink:
        blockers.append(
            "hooks directory is a symbolic link: "
            f"{display_hooks_dir} -> {display_hooks_symlink}"
        )
    elif os.path.lexists(hooks_dir) and not hooks_dir.is_dir():
        blockers.append(
            f"hooks path exists and is not a directory: {display_hooks_dir}"
        )

    entries: list[HookEntry] = []
    for name in HOOK_NAMES:
        dest = hooks_dir / name
        display_dest = format_display_path(dest, base=target_repo)
        if hooks_dir_is_symlink:
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="blocked",
                    detail="hooks directory is a symbolic link",
                )
            )
            continue
        if not hooks_dir_exists:
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="missing",
                    detail="hooks directory does not exist",
                )
            )
            continue
        if dest.is_symlink():
            link_target = os.readlink(dest)
            display_link = format_display_path(link_target, base=target_repo)
            broken = " (broken)" if not dest.exists() else ""
            detail = f"-> {display_link}{broken}"
            entries.append(
                HookEntry(name=name, path=dest, status="symlink", detail=detail)
            )
            blockers.append(
                f"hook '{name}' is a symbolic link: {display_dest} {detail}"
            )
            continue
        if not os.path.lexists(dest):
            entries.append(HookEntry(name=name, path=dest, status="missing"))
            continue
        if not dest.is_file():
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="non-file",
                    detail="exists and is not a regular file",
                )
            )
            blockers.append(
                f"hook '{name}' exists and is not a regular file: "
                f"{display_dest}"
            )
            continue

        expected = render_hook_content(name)
        try:
            current = dest.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="non-air-hook",
                    detail="unreadable or binary file",
                )
            )
            blockers.append(
                f"existing non-AIR hook '{name}' found: {display_dest}"
            )
            continue

        if current == expected:
            if os.access(dest, os.X_OK):
                entries.append(
                    HookEntry(
                        name=name,
                        path=dest,
                        status="air-installed",
                        detail="executable",
                    )
                )
            else:
                entries.append(
                    HookEntry(
                        name=name,
                        path=dest,
                        status="air-not-executable",
                        detail="not executable",
                    )
                )
                blockers.append(
                    f"existing AIR hook '{name}' is not executable: "
                    f"{display_dest}"
                )
        elif _is_air_managed_content(current, name):
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="air-outdated",
                    detail="differs from current AIR template",
                )
            )
            blockers.append(
                f"existing AIR hook '{name}' differs from current template: "
                f"{display_dest}"
            )
        else:
            entries.append(
                HookEntry(
                    name=name,
                    path=dest,
                    status="non-air-hook",
                    detail="existing non-AIR hook",
                )
            )
            blockers.append(
                f"existing non-AIR hook '{name}' found: {display_dest}"
            )

    all_air_installed = not blockers and all(
        entry.status == "air-installed" for entry in entries
    )
    return HookInspection(
        target_repo=target_repo,
        is_git_repo=True,
        hooks_dir=hooks_dir,
        hooks_dir_exists=hooks_dir_exists,
        hooks_dir_is_symlink=hooks_dir_is_symlink,
        hooks_dir_symlink_target=hooks_dir_symlink_target,
        core_hooks_path=core_hooks_path,
        entries=tuple(entries),
        blockers=tuple(blockers),
        all_air_installed=all_air_installed,
        safe_to_install=not blockers,
    )


def _manual_integration_lines() -> list[str]:
    return [
        "Manual integration instructions:",
        "  1. Print portable AIR hook snippets (no paths below $HOME):",
        f"     {MANUAL_SNIPPET_CMD}",
        "  2. Add the pre-commit, post-commit, and pre-push snippets to your",
        "     existing hook scripts or core.hooksPath scripts.",
        "  3. Ensure each updated hook script remains executable (chmod +x).",
    ]


def format_detection(inspection: HookInspection) -> list[str]:
    """Format a read-only hook inspection report."""
    if not inspection.is_git_repo or inspection.hooks_dir is None:
        display_target = format_display_path(inspection.target_repo)
        return [f"Not a Git repository: {display_target}"]

    display_hooks_dir = format_display_path(
        inspection.hooks_dir, base=inspection.target_repo
    )
    display_core_hooks = (
        format_display_path(
            inspection.core_hooks_path, base=inspection.target_repo
        )
        if inspection.core_hooks_path is not None
        else "(not set)"
    )
    display_symlink_target = (
        format_display_path(
            inspection.hooks_dir_symlink_target, base=inspection.target_repo
        )
        if inspection.hooks_dir_symlink_target is not None
        else ""
    )

    lines = [
        f"hooks_dir: {display_hooks_dir}",
        f"core.hooksPath: {display_core_hooks}",
        (
            f"hooks_dir_symlink: yes -> {display_symlink_target}"
            if inspection.hooks_dir_is_symlink
            else "hooks_dir_symlink: no"
        ),
    ]
    for entry in inspection.entries:
        suffix = f" ({entry.detail})" if entry.detail else ""
        lines.append(f"hook {entry.name}: {entry.status}{suffix}")

    if inspection.all_air_installed:
        lines.append(
            "recommendation: already-installed (all AIR hooks are active)"
        )
    elif inspection.safe_to_install:
        lines.append(
            "recommendation: install (no existing hooks or core.hooksPath "
            "conflicts)"
        )
    else:
        lines.append(
            "recommendation: manual-snippet (existing hooks or custom "
            "configuration detected)"
        )
        for reason in inspection.blockers:
            lines.append(f"blocker: {reason}")
        lines.extend(_manual_integration_lines())
    return lines


def render_snippets(
    hooks: tuple[str, ...] = HOOK_NAMES,
    *,
    repo_root: Path | None = None,
) -> str:
    """Render portable shell snippets with no absolute paths below $HOME."""
    skill_root = repo_root if repo_root is not None else REPO_ROOT
    portable_skill = _portable_home_path(skill_root)

    blocks: list[str] = []
    for name in hooks:
        if name == "pre-commit":
            raaml_flag = (
                '  --raaml-dir "${AIR_RAAML_DIR:-docs/70-validation/raaml}"'
                " || exit $?"
            )
            blocks.append(
                "\n".join(
                    [
                        "# --- AIR pre-commit snippet ---",
                        f'AIR_SKILL_DIR="${{AIR_SKILL_DIR:-{portable_skill}}}"',
                        "AIR_ROOT=$(git rev-parse --show-toplevel) || exit $?",
                        '"$AIR_SKILL_DIR/scripts/air-python" \\',
                        '  "$AIR_SKILL_DIR/tools/air/verify_approvals.py" \\',
                        '  pre-commit --repo "$AIR_ROOT" \\',
                        raaml_flag,
                    ]
                )
            )
        elif name == "post-commit":
            blocks.append(
                "\n".join(
                    [
                        "# --- AIR post-commit snippet ---",
                        f'AIR_SKILL_DIR="${{AIR_SKILL_DIR:-{portable_skill}}}"',
                        "AIR_ROOT=$(git rev-parse --show-toplevel) || exit $?",
                        '"$AIR_SKILL_DIR/scripts/air-python" \\',
                        '  "$AIR_SKILL_DIR/tools/air/verify_approvals.py" \\',
                        '  post-commit --repo "$AIR_ROOT" || exit $?',
                    ]
                )
            )
        elif name == "pre-push":
            read_loop = (
                "while read -r _air_lref _air_lsha _air_rref _air_rsha; do"
            )
            verify_cmd = (
                '    verify-range "$_air_range" --repo "$AIR_ROOT" || exit $?'
            )
            blocks.append(
                "\n".join(
                    [
                        "# --- AIR pre-push snippet ---",
                        "# If your existing pre-push hook already reads stdin,",
                        "# call verify-range inside that existing read loop.",
                        f'AIR_SKILL_DIR="${{AIR_SKILL_DIR:-{portable_skill}}}"',
                        "AIR_ROOT=$(git rev-parse --show-toplevel) || exit $?",
                        'AIR_ZERO="0000000000000000000000000000000000000000"',
                        read_loop,
                        '  if [ "$_air_lsha" = "$AIR_ZERO" ]; then',
                        "    continue",
                        "  fi",
                        '  if [ "$_air_rsha" = "$AIR_ZERO" ]; then',
                        '    _air_range="$_air_lsha"',
                        "  else",
                        '    _air_range="${_air_rsha}..${_air_lsha}"',
                        "  fi",
                        '  "$AIR_SKILL_DIR/scripts/air-python" \\',
                        '    "$AIR_SKILL_DIR/tools/air/verify_approvals.py" \\',
                        verify_cmd,
                        "done",
                    ]
                )
            )
        else:
            raise ValueError(f"Unsupported hook name: {name}")
    return "\n\n".join(blocks) + "\n"


def _write_hook_exclusively(dest: Path, content: str) -> None:
    """Create a new executable hook file without following symbolic links."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(dest, flags, 0o755)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        mode = os.fstat(handle.fileno()).st_mode
        os.fchmod(
            handle.fileno(),
            mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
        )


def install_hooks(
    target_repo: Path, *, check_only: bool = False
) -> tuple[bool, list[str]]:
    """Install or check AIR approval hooks in the target repo hooks dir."""
    inspection = detect_hooks(target_repo)
    if not inspection.is_git_repo or inspection.hooks_dir is None:
        display_target = format_display_path(target_repo)
        return False, [f"Not a Git repository: {display_target}"]

    display_hooks_dir = format_display_path(
        inspection.hooks_dir, base=target_repo
    )
    if check_only:
        if inspection.hooks_dir_is_symlink:
            display_symlink = (
                format_display_path(
                    inspection.hooks_dir_symlink_target, base=target_repo
                )
                if inspection.hooks_dir_symlink_target is not None
                else ""
            )
            symlink_msg = (
                "symbolic link hooks directory (refused): "
                f"{display_hooks_dir} -> {display_symlink}"
            )
            return False, [symlink_msg]
        if not inspection.hooks_dir_exists:
            return False, [f"Missing Git hooks directory: {display_hooks_dir}"]
        messages: list[str] = []
        if inspection.core_hooks_path is not None:
            display_core = format_display_path(
                inspection.core_hooks_path, base=target_repo
            )
            messages.append(f"core.hooksPath: {display_core}")
        ok = True
        for entry in inspection.entries:
            display_entry = format_display_path(entry.path, base=target_repo)
            if entry.status == "air-installed":
                messages.append(f"installed: {display_entry}")
            elif entry.status == "symlink":
                ok = False
                messages.append(
                    f"symbolic link: {display_entry} ({entry.detail})"
                )
            elif entry.status == "non-air-hook":
                ok = False
                messages.append(f"non-AIR hook: {display_entry}")
            else:
                ok = False
                messages.append(
                    f"missing, non-executable, or outdated: {display_entry}"
                )
        return ok, messages

    if inspection.blockers:
        header = (
            "error: cannot install AIR hooks automatically; no files were "
            "written or replaced."
        )
        messages = [header]
        for reason in inspection.blockers:
            messages.append(f"  - {reason}")
        messages.extend(_manual_integration_lines())
        return False, messages

    inspection.hooks_dir.mkdir(parents=True, exist_ok=True)
    messages = []
    for entry in inspection.entries:
        display_entry = format_display_path(entry.path, base=target_repo)
        if entry.status == "air-installed":
            messages.append(f"already installed: {display_entry}")
            continue
        content = render_hook_content(entry.name)
        _write_hook_exclusively(entry.path, content)
        messages.append(f"installed: {display_entry}")
    return True, messages


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for target repository AIR hook installation."""
    parser = argparse.ArgumentParser(
        description="Inspect or install AIR approval hooks in a target Git "
        "repository."
    )
    parser.add_argument(
        "target_repo",
        nargs="?",
        type=Path,
        help="Path to the target Git repository root (not required for "
        "--print-snippet).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check whether AIR hooks are installed without modifying files.",
    )
    mode.add_argument(
        "--detect",
        action="store_true",
        help="Inspect core.hooksPath, symbolic links, and existing hooks "
        "without modifying files.",
    )
    mode.add_argument(
        "--print-snippet",
        action="store_true",
        help="Print portable shell snippets for manual hook integration "
        "(with no absolute paths below $HOME).",
    )
    parser.add_argument(
        "--hook",
        choices=HOOK_NAMES,
        help="Limit --print-snippet output to a single hook name.",
    )
    args = parser.parse_args(argv)

    if args.hook and not args.print_snippet:
        parser.error("--hook can only be used with --print-snippet")

    if args.print_snippet:
        selected = (args.hook,) if args.hook else HOOK_NAMES
        sys.stdout.write(render_snippets(selected))
        return 0

    if args.target_repo is None:
        parser.error("target_repo is required unless --print-snippet is set")

    target = args.target_repo.resolve()
    if args.detect:
        inspection = detect_hooks(target)
        lines = format_detection(inspection)
        stream = sys.stdout if inspection.is_git_repo else sys.stderr
        for line in lines:
            print(line, file=stream)
        return 0 if inspection.is_git_repo else 1

    ok, messages = install_hooks(target, check_only=args.check)
    stream = sys.stdout if ok else sys.stderr
    for msg in messages:
        print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
