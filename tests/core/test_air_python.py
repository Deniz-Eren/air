##
# @file     test_air_python.py
# @brief    Unit tests for scripts/air-python interpreter selection and hooks
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit tests verifying scripts/air-python selection order and error paths."""

# need:: VER_CORE_0006

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
AIR_PYTHON_SCRIPT = REPO_ROOT / "scripts" / "air-python"
HOOK_TEMPLATES_DIR = REPO_ROOT / "assets" / "templates" / "hooks"
HOOK_NAMES = ("pre-commit", "post-commit", "pre-push")


def _make_stub(path: Path, tag: str, *, exit_code: int = 0) -> None:
    """Create an executable stub script that reports its tag and argv."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/usr/bin/env bash\n"
        f"printf 'SELECTED=%s\\n' '{tag}'\n"
        "printf 'ARGC=%d\\n' \"$#\"\n"
        'for arg in "$@"; do\n'
        "  printf 'ARG=%s\\n' \"$arg\"\n"
        "done\n"
        'if [ "${READ_STDIN:-0}" = "1" ]; then\n'
        "  stdin_data=$(cat)\n"
        "  printf 'STDIN=%s\\n' \"$stdin_data\"\n"
        "fi\n"
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _install_fake_skill(skill_dir: Path) -> Path:
    """Copy scripts/air-python into an isolated temporary skill directory."""
    dest = skill_dir / "scripts" / "air-python"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(AIR_PYTHON_SCRIPT, dest)
    dest.chmod(0o755)
    return dest


def _build_env(
    *,
    path_dirs: list[Path],
    air_python: str | None = None,
    read_stdin: bool = False,
) -> dict[str, str]:
    """Build a minimal isolated environment for testing scripts/air-python."""
    env: dict[str, str] = {
        "PATH": os.pathsep.join(str(p) for p in path_dirs),
    }
    if air_python is not None:
        env["AIR_PYTHON"] = air_python
    if read_stdin:
        env["READ_STDIN"] = "1"
    return env


def _base_util_dirs() -> list[Path]:
    """Return standard directories holding bash and core utilities."""
    return [Path("/usr/bin"), Path("/bin")]


class AirPythonTests(unittest.TestCase):
    """Verify AIR_PYTHON, $SKILL/.venv, and PATH python3 selection rules."""

    def test_script_exists_mode_0755_and_valid_syntax(self) -> None:
        self.assertTrue(AIR_PYTHON_SCRIPT.is_file())
        self.assertFalse(AIR_PYTHON_SCRIPT.is_symlink())
        self.assertTrue(os.access(AIR_PYTHON_SCRIPT, os.X_OK))
        mode = stat.S_IMODE(AIR_PYTHON_SCRIPT.stat().st_mode)
        self.assertEqual(mode, 0o755)

        syntax = subprocess.run(
            ["bash", "-n", str(AIR_PYTHON_SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_selects_air_python_override_before_venv_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "skill"
            wrapper = _install_fake_skill(skill_dir)

            _make_stub(skill_dir / ".venv" / "bin" / "python3", "venv")
            path_bin = root / "path_bin"
            _make_stub(path_bin / "python3", "path")
            override = root / "override" / "custom-python3"
            _make_stub(override, "override", exit_code=42)

            # 1) Explicit path in AIR_PYTHON wins over .venv and PATH, forwards
            #    argv (spaces, empty string, flags), stdin, and exit code.
            res = subprocess.run(
                [
                    str(wrapper),
                    "-c",
                    "hello world",
                    "",
                    "--flag=1",
                ],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python=str(override),
                    read_stdin=True,
                ),
                input="payload-line",
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 42, res.stderr)
            self.assertEqual(
                res.stdout.splitlines(),
                [
                    "SELECTED=override",
                    "ARGC=4",
                    "ARG=-c",
                    "ARG=hello world",
                    "ARG=",
                    "ARG=--flag=1",
                    "STDIN=payload-line",
                ],
            )

            # 2) Bare command name in AIR_PYTHON resolves on PATH before .venv.
            _make_stub(path_bin / "my-air-py", "cmd-override")
            res_cmd = subprocess.run(
                [str(wrapper), "--version"],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python="my-air-py",
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_cmd.returncode, 0, res_cmd.stderr)
            self.assertEqual(
                res_cmd.stdout.splitlines(),
                ["SELECTED=cmd-override", "ARGC=1", "ARG=--version"],
            )

    def test_empty_air_python_falls_through_to_venv_then_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "skill"
            wrapper = _install_fake_skill(skill_dir)

            venv_py = skill_dir / ".venv" / "bin" / "python3"
            _make_stub(venv_py, "venv")
            path_bin = root / "path_bin"
            _make_stub(path_bin / "python3", "path")

            res_venv = subprocess.run(
                [str(wrapper), "script.py"],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python="",
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_venv.returncode, 0, res_venv.stderr)
            self.assertEqual(
                res_venv.stdout.splitlines(),
                ["SELECTED=venv", "ARGC=1", "ARG=script.py"],
            )

            # Without .venv, empty AIR_PYTHON falls through to PATH python3.
            venv_py.unlink()
            res_path = subprocess.run(
                [str(wrapper), "script.py"],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python="",
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_path.returncode, 0, res_path.stderr)
            self.assertEqual(
                res_path.stdout.splitlines(),
                ["SELECTED=path", "ARGC=1", "ARG=script.py"],
            )

    def test_selects_skill_venv_with_spaces_symlinks_and_zero_args(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "my air skill"
            wrapper = _install_fake_skill(skill_dir)

            real_py = root / "real_py"
            _make_stub(real_py, "venv-symlink")
            venv_py = skill_dir / ".venv" / "bin" / "python3"
            venv_py.parent.mkdir(parents=True, exist_ok=True)
            venv_py.symlink_to(real_py)

            path_bin = root / "path_bin"
            _make_stub(path_bin / "python3", "path")
            env = _build_env(path_dirs=[path_bin, *_base_util_dirs()])

            # 1) Direct invocation with spaces in path and zero arguments.
            res_direct = subprocess.run(
                [str(wrapper)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_direct.returncode, 0, res_direct.stderr)
            self.assertEqual(
                res_direct.stdout.splitlines(),
                ["SELECTED=venv-symlink", "ARGC=0"],
            )

            # 2) Invocation via symlinked skill directory.
            skill_link = root / "skill-link"
            skill_link.symlink_to(skill_dir)
            res_dir_link = subprocess.run(
                [str(skill_link / "scripts" / "air-python"), "a"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_dir_link.returncode, 0, res_dir_link.stderr)
            self.assertEqual(
                res_dir_link.stdout.splitlines(),
                ["SELECTED=venv-symlink", "ARGC=1", "ARG=a"],
            )

            # 3) Invocation via absolute and relative symlinks to air-python.
            bin_link_dir = root / "local_bin"
            bin_link_dir.mkdir()
            bin_link = bin_link_dir / "air-python"
            bin_link.symlink_to(wrapper)
            res_file_link = subprocess.run(
                [str(bin_link), "b"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_file_link.returncode, 0, res_file_link.stderr)
            self.assertEqual(
                res_file_link.stdout.splitlines(),
                ["SELECTED=venv-symlink", "ARGC=1", "ARG=b"],
            )

            rel_target = Path("..") / "my air skill" / "scripts" / "air-python"
            rel_link = bin_link_dir / "air-python-rel"
            rel_link.symlink_to(rel_target)
            res_rel_link = subprocess.run(
                [str(rel_link), "c"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_rel_link.returncode, 0, res_rel_link.stderr)
            self.assertEqual(
                res_rel_link.stdout.splitlines(),
                ["SELECTED=venv-symlink", "ARGC=1", "ARG=c"],
            )

            # 4) Relative invocation (`scripts/air-python`) with CDPATH set to
            #    `<decoy>:.` must not be corrupted or hijacked by CDPATH.
            decoy = root / "decoy"
            (decoy / "scripts").mkdir(parents=True)
            _make_stub(decoy / ".venv" / "bin" / "python3", "decoy-venv")
            cdpath_env = dict(env)
            cdpath_env["CDPATH"] = f"{decoy}{os.pathsep}."
            res_cdpath = subprocess.run(
                ["scripts/air-python", "d"],
                cwd=str(skill_dir),
                env=cdpath_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_cdpath.returncode, 0, res_cdpath.stderr)
            self.assertEqual(
                res_cdpath.stdout.splitlines(),
                ["SELECTED=venv-symlink", "ARGC=1", "ARG=d"],
            )

    def test_falls_back_to_path_python3_when_venv_absent_or_unusable(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "skill"
            wrapper = _install_fake_skill(skill_dir)

            path_bin = root / "path_bin"
            _make_stub(path_bin / "python3", "path")
            env = _build_env(path_dirs=[path_bin, *_base_util_dirs()])

            # 1) Absent .venv
            res_absent = subprocess.run(
                [str(wrapper), "one"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_absent.returncode, 0, res_absent.stderr)
            self.assertEqual(
                res_absent.stdout.splitlines(),
                ["SELECTED=path", "ARGC=1", "ARG=one"],
            )

            # 2) Non-executable .venv/bin/python3
            venv_py = skill_dir / ".venv" / "bin" / "python3"
            _make_stub(venv_py, "venv")
            venv_py.chmod(0o644)
            res_noexec = subprocess.run(
                [str(wrapper), "two"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_noexec.returncode, 0, res_noexec.stderr)
            self.assertEqual(
                res_noexec.stdout.splitlines(),
                ["SELECTED=path", "ARGC=1", "ARG=two"],
            )

            # 3) Broken symlink at .venv/bin/python3
            venv_py.unlink()
            venv_py.symlink_to(root / "does-not-exist")
            res_broken = subprocess.run(
                [str(wrapper), "three"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_broken.returncode, 0, res_broken.stderr)
            self.assertEqual(
                res_broken.stdout.splitlines(),
                ["SELECTED=path", "ARGC=1", "ARG=three"],
            )

            # 4) Directory at .venv/bin/python3
            venv_py.unlink()
            venv_py.mkdir()
            res_dir = subprocess.run(
                [str(wrapper), "four"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_dir.returncode, 0, res_dir.stderr)
            self.assertEqual(
                res_dir.stdout.splitlines(),
                ["SELECTED=path", "ARGC=1", "ARG=four"],
            )

    def test_errors_on_invalid_air_python_and_missing_python3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "skill"
            wrapper = _install_fake_skill(skill_dir)

            # Populate both .venv and PATH python3 so invalid AIR_PYTHON must
            # fail loudly instead of silently falling back.
            _make_stub(skill_dir / ".venv" / "bin" / "python3", "venv")
            path_bin = root / "path_bin"
            _make_stub(path_bin / "python3", "path")

            missing_path = root / "no-such-python3"
            res_missing = subprocess.run(
                [str(wrapper), "--version"],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python=str(missing_path),
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_missing.returncode, 127)
            self.assertEqual(res_missing.stdout, "")
            self.assertIn("AIR_PYTHON is not executable", res_missing.stderr)

            # Non-executable file in AIR_PYTHON
            non_exec = root / "non_exec_py"
            non_exec.write_text("#!/bin/sh\n", encoding="utf-8")
            non_exec.chmod(0o644)
            res_noexec = subprocess.run(
                [str(wrapper)],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python=str(non_exec),
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_noexec.returncode, 127)
            self.assertIn("AIR_PYTHON is not executable", res_noexec.stderr)

            # Directory in AIR_PYTHON
            dir_py = root / "dir_py"
            dir_py.mkdir()
            res_dir = subprocess.run(
                [str(wrapper)],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python=str(dir_py),
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_dir.returncode, 127)
            self.assertIn("AIR_PYTHON is not executable", res_dir.stderr)

            # Unknown bare command name in AIR_PYTHON
            res_cmd = subprocess.run(
                [str(wrapper)],
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python="nonexistent-air-python-cmd",
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_cmd.returncode, 127)
            self.assertIn("AIR_PYTHON command not found", res_cmd.stderr)

            # Shell builtin names must be rejected even when an executable file
            # with the same name exists in cwd (regression for command -v).
            cwd_dir = root / "cwd_builtin_check"
            _make_stub(cwd_dir / "eval", "cwd-eval")
            _make_stub(cwd_dir / "true", "cwd-true")
            res_eval = subprocess.run(
                [str(wrapper)],
                cwd=str(cwd_dir),
                env=_build_env(
                    path_dirs=[path_bin, *_base_util_dirs()],
                    air_python="eval",
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_eval.returncode, 127)
            self.assertEqual(res_eval.stdout, "")
            self.assertIn("AIR_PYTHON command not found", res_eval.stderr)

            bash_bin = shutil.which("bash") or "/usr/bin/bash"
            res_true = subprocess.run(
                [bash_bin, str(wrapper)],
                cwd=str(cwd_dir),
                env=_build_env(path_dirs=[path_bin], air_python="true"),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_true.returncode, 127)
            self.assertEqual(res_true.stdout, "")
            self.assertIn("AIR_PYTHON command not found", res_true.stderr)

            # No AIR_PYTHON, no .venv, and empty PATH -> error exit 127.
            (skill_dir / ".venv" / "bin" / "python3").unlink()
            res_none = subprocess.run(
                [bash_bin, str(wrapper), "--version"],
                env={"PATH": ""},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_none.returncode, 127)
            self.assertIn("no Python 3 interpreter found", res_none.stderr)

    def test_real_air_python_validates_sample_review(self) -> None:
        env = dict(os.environ)
        env.pop("AIR_PYTHON", None)
        res = subprocess.run(
            [
                str(AIR_PYTHON_SCRIPT),
                str(REPO_ROOT / "scripts" / "validate_review.py"),
                str(REPO_ROOT / "assets" / "examples" / "sample-review.yaml"),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_docs_and_hook_templates_start_air_python(self) -> None:
        bare_py_re = re.compile(
            r'^\s*python3\s+(?:"\$SKILL/|scripts/|tools/)', re.MULTILINE
        )
        doc_paths = (
            REPO_ROOT / "SKILL.md",
            REPO_ROOT / "references" / "workflows.md",
            REPO_ROOT / "references" / "yaml-schema.md",
            REPO_ROOT / "references" / "known-limitations.md",
            REPO_ROOT / "references" / "evolution-and-regeneration.md",
            REPO_ROOT / "references" / "refactoring-handover.md",
            REPO_ROOT / "assets" / "examples" / "lifecycle" / "README.md",
        )
        for doc in doc_paths:
            text = doc.read_text(encoding="utf-8")
            self.assertIn(
                "scripts/air-python",
                text,
                f"Missing scripts/air-python in {doc.relative_to(REPO_ROOT)}",
            )
            self.assertIsNone(
                bare_py_re.search(text),
                f"Bare python3 CLI invocation left in "
                f"{doc.relative_to(REPO_ROOT)}",
            )

        for name in HOOK_NAMES:
            tpl_text = (HOOK_TEMPLATES_DIR / name).read_text(encoding="utf-8")
            self.assertIn("scripts/air-python", tpl_text)
            self.assertNotIn("@@AIR_PYTHON@@", tpl_text)


if __name__ == "__main__":
    unittest.main()
