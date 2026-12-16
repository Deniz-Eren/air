##
# @file     test_install_target_hooks.py
# @brief    Tests for safe AIR target Git hook detection, install, and snippets
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for target Git hook safety, --detect, and --print-snippet."""

# need:: VER_EVOLUTION_0004

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "air"))

from install_target_hooks import (
    HOOK_NAMES,
    detect_hooks,
    format_display_path,
    install_hooks,
    render_snippets,
)
from install_target_hooks import main as install_main

HOME_ABS_RE = re.compile(r"/home/[a-z_][a-z0-9_-]*/|/Users/[A-Za-z]")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _init_repo(root: Path, name: str = "target") -> Path:
    repo = root / name
    repo.mkdir()
    res = _git(repo, "init", "-b", "main")
    assert res.returncode == 0, res.stderr
    _git(repo, "config", "user.name", "Test Dev")
    _git(repo, "config", "user.email", "dev@example.com")
    return repo


class InstallTargetHooksTests(unittest.TestCase):
    """Verify safe inspection, installation refusal, and portable snippets."""

    def setUp(self) -> None:
        saved = {
            k: os.environ.pop(k)
            for k in list(os.environ)
            if k.startswith("GIT_")
        }
        self.addCleanup(os.environ.update, saved)

    def test_refuses_symlink_hook_and_preserves_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            tracked_dir = repo / "scripts" / "hooks"
            tracked_dir.mkdir(parents=True)
            tracked_hook = tracked_dir / "pre-commit"
            original = "#!/usr/bin/env bash\necho 'project pre-commit'\n"
            tracked_hook.write_text(original, encoding="utf-8")
            tracked_hook.chmod(0o755)

            hooks_dir = repo / ".git" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            dest = hooks_dir / "pre-commit"
            dest.symlink_to("../../scripts/hooks/pre-commit")

            out = io.StringIO()
            with redirect_stdout(out):
                rc_detect = install_main([str(repo), "--detect"])
            self.assertEqual(rc_detect, 0)
            detect_text = out.getvalue()
            self.assertIn("hook pre-commit: symlink", detect_text)
            self.assertIn("../../scripts/hooks/pre-commit", detect_text)
            self.assertIn("recommendation: manual-snippet", detect_text)
            self.assertIn("--print-snippet", detect_text)

            err = io.StringIO()
            with redirect_stderr(err):
                rc_install = install_main([str(repo)])
            self.assertEqual(rc_install, 1)
            err_text = err.getvalue()
            self.assertIn("symbolic link", err_text)
            self.assertIn("Manual integration instructions:", err_text)
            self.assertIn("--print-snippet", err_text)

            # Target file and symlink stay intact; no sibling hooks written.
            self.assertTrue(dest.is_symlink())
            self.assertEqual(tracked_hook.read_text(encoding="utf-8"), original)
            self.assertFalse((hooks_dir / "post-commit").exists())
            self.assertFalse((hooks_dir / "pre-push").exists())

            chk_err = io.StringIO()
            with redirect_stderr(chk_err):
                rc_check = install_main([str(repo), "--check"])
            self.assertEqual(rc_check, 1)
            self.assertIn("symbolic link", chk_err.getvalue())

    def test_refuses_broken_symlink_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            hooks_dir = repo / ".git" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            missing_target = repo / "missing_dir" / "post-commit"
            dest = hooks_dir / "post-commit"
            dest.symlink_to(missing_target)

            insp = detect_hooks(repo)
            by_name = {e.name: e for e in insp.entries}
            self.assertEqual(by_name["post-commit"].status, "symlink")
            self.assertIn("broken", by_name["post-commit"].detail)
            self.assertFalse(insp.safe_to_install)

            ok, msgs = install_hooks(repo)
            self.assertFalse(ok)
            self.assertIn("symbolic link", "\n".join(msgs))
            self.assertTrue(dest.is_symlink())
            self.assertFalse(missing_target.exists())
            self.assertFalse((hooks_dir / "pre-commit").exists())
            self.assertFalse((hooks_dir / "pre-push").exists())

    def test_refuses_symlinked_hooks_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_repo(root)
            ext_dir = root / "external_hooks"
            ext_dir.mkdir()
            hooks_dir = repo / ".git" / "hooks"
            if hooks_dir.exists():
                shutil.rmtree(hooks_dir)
            hooks_dir.symlink_to(ext_dir)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(install_main([str(repo), "--detect"]), 0)
            self.assertIn("hooks_dir_symlink: yes", out.getvalue())
            self.assertIn("recommendation: manual-snippet", out.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(install_main([str(repo)]), 1)
            self.assertIn("symbolic link", err.getvalue())
            self.assertEqual(list(ext_dir.iterdir()), [])

            chk_err = io.StringIO()
            with redirect_stderr(chk_err):
                self.assertEqual(install_main([str(repo), "--check"]), 1)
            self.assertIn("symbolic link", chk_err.getvalue())

    def test_refuses_core_hooks_path_absent_and_populated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            self.assertEqual(
                _git(repo, "config", "core.hooksPath", ".githooks").returncode,
                0,
            )
            custom_dir = repo / ".githooks"

            # 1) When core.hooksPath directory does not exist yet
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(install_main([str(repo), "--detect"]), 0)
            self.assertIn("core.hooksPath: .githooks", out.getvalue())
            self.assertIn("recommendation: manual-snippet", out.getvalue())
            self.assertFalse(custom_dir.exists())

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(install_main([str(repo)]), 1)
            self.assertIn("core.hooksPath", err.getvalue())
            self.assertIn("--print-snippet", err.getvalue())
            self.assertFalse(custom_dir.exists())

            # 2) When core.hooksPath directory holds a tracked hook
            custom_dir.mkdir()
            custom_pre = custom_dir / "pre-commit"
            original = "#!/bin/sh\necho 'custom hooksPath hook'\n"
            custom_pre.write_text(original, encoding="utf-8")
            custom_pre.chmod(0o755)

            ok, msgs = install_hooks(repo)
            self.assertFalse(ok)
            joined = "\n".join(msgs)
            self.assertIn("core.hooksPath", joined)
            self.assertIn("non-AIR hook", joined)
            self.assertEqual(custom_pre.read_text(encoding="utf-8"), original)
            self.assertFalse((custom_dir / "post-commit").exists())
            self.assertFalse((repo / ".git" / "hooks" / "pre-commit").exists())

            # --check also reports core.hooksPath and non-AIR hook status.
            chk_err = io.StringIO()
            with redirect_stderr(chk_err):
                self.assertEqual(install_main([str(repo), "--check"]), 1)
            chk_text = chk_err.getvalue()
            self.assertIn("core.hooksPath: .githooks", chk_text)
            self.assertIn("non-AIR hook:", chk_text)

    def test_refuses_existing_local_non_air_and_binary_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            hooks_dir = repo / ".git" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)

            local_pre = hooks_dir / "pre-commit"
            original = "#!/usr/bin/env bash\necho 'local check'\n"
            local_pre.write_text(original, encoding="utf-8")
            local_pre.chmod(0o755)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(install_main([str(repo), "--detect"]), 0)
            self.assertIn("hook pre-commit: non-air-hook", out.getvalue())
            self.assertIn("recommendation: manual-snippet", out.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(install_main([str(repo)]), 1)
            self.assertIn("non-AIR hook", err.getvalue())
            self.assertIn("--print-snippet", err.getvalue())
            self.assertEqual(local_pre.read_text(encoding="utf-8"), original)
            self.assertFalse((hooks_dir / "post-commit").exists())
            self.assertFalse((hooks_dir / "pre-push").exists())

            # Custom hook containing manually pasted AIR snippet stays non-AIR.
            with_snippet = original + "\n" + render_snippets(("pre-commit",))
            local_pre.write_text(with_snippet, encoding="utf-8")
            insp_snip = detect_hooks(repo)
            by_name = {e.name: e for e in insp_snip.entries}
            self.assertEqual(by_name["pre-commit"].status, "non-air-hook")
            ok_snip, _ = install_hooks(repo)
            self.assertFalse(ok_snip)
            self.assertEqual(
                local_pre.read_text(encoding="utf-8"), with_snippet
            )

            # Binary hook file must not raise UnicodeDecodeError.
            local_pre.unlink()
            binary_push = hooks_dir / "pre-push"
            binary_push.write_bytes(b"\x7fELF\xff\xfe\x00\x01")
            binary_push.chmod(0o755)
            insp_bin = detect_hooks(repo)
            bin_entries = {e.name: e for e in insp_bin.entries}
            self.assertEqual(bin_entries["pre-push"].status, "non-air-hook")
            ok_bin, _ = install_hooks(repo)
            self.assertFalse(ok_bin)
            self.assertEqual(
                binary_push.read_bytes(), b"\x7fELF\xff\xfe\x00\x01"
            )

    def test_clean_install_idempotent_and_refuses_outdated_or_non_file(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            hooks_dir = repo / ".git" / "hooks"
            if hooks_dir.exists():
                shutil.rmtree(hooks_dir)

            # --detect is strictly read-only even when .git/hooks is absent.
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(install_main([str(repo), "--detect"]), 0)
            self.assertIn("recommendation: install", out.getvalue())
            self.assertFalse(hooks_dir.exists())

            # Clean install creates all three executable hooks via air-python.
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)
            for name in HOOK_NAMES:
                dest = hooks_dir / name
                self.assertTrue(dest.is_file() and not dest.is_symlink())
                self.assertTrue(os.access(dest, os.X_OK))
                self.assertIn(
                    "scripts/air-python", dest.read_text(encoding="utf-8")
                )

            # Second install is idempotent and does not rewrite files.
            inodes_before = {
                name: (hooks_dir / name).stat().st_ino for name in HOOK_NAMES
            }
            ok2, msgs2 = install_hooks(repo)
            self.assertTrue(ok2)
            self.assertTrue(
                all(m.startswith("already installed:") for m in msgs2)
            )
            for name in HOOK_NAMES:
                self.assertEqual(
                    (hooks_dir / name).stat().st_ino, inodes_before[name]
                )

            out_installed = io.StringIO()
            with redirect_stdout(out_installed):
                self.assertEqual(install_main([str(repo), "--detect"]), 0)
            self.assertIn(
                "recommendation: already-installed", out_installed.getvalue()
            )

            # Non-executable exact AIR hook is not silently mutated.
            pre = hooks_dir / "pre-commit"
            pre.chmod(0o644)
            ok_noexec, msgs_noexec = install_hooks(repo)
            self.assertFalse(ok_noexec)
            self.assertIn("not executable", "\n".join(msgs_noexec))
            self.assertFalse(os.access(pre, os.X_OK))
            pre.chmod(0o755)

            # Outdated AIR hook is NOT replaced automatically.
            outdated = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "# air-managed-hook: pre-commit\n"
                "exec /old/python /old/verify_approvals.py pre-commit\n"
            )
            pre.write_text(outdated, encoding="utf-8")
            insp_old = detect_hooks(repo)
            old_map = {e.name: e for e in insp_old.entries}
            self.assertEqual(old_map["pre-commit"].status, "air-outdated")
            ok_old, msgs_old = install_hooks(repo)
            self.assertFalse(ok_old)
            self.assertIn("differs from current template", "\n".join(msgs_old))
            self.assertEqual(pre.read_text(encoding="utf-8"), outdated)

            # Legacy v0.1.0 AIR hook (without marker) is also air-outdated.
            legacy = (
                "#!/usr/bin/env bash\n"
                "# @file     pre-commit\n"
                "# @brief    Target-repository pre-commit hook\n"
                "set -euo pipefail\n"
                "exec /old/python /old/verify_approvals.py pre-commit "
                '--repo "$ROOT"\n'
            )
            pre.write_text(legacy, encoding="utf-8")
            insp_leg = detect_hooks(repo)
            leg_map = {e.name: e for e in insp_leg.entries}
            self.assertEqual(leg_map["pre-commit"].status, "air-outdated")
            ok_leg, _ = install_hooks(repo)
            self.assertFalse(ok_leg)
            self.assertEqual(pre.read_text(encoding="utf-8"), legacy)

            # Non-regular file (directory) at hook destination is blocked.
            pre.unlink()
            pre.mkdir()
            insp_dir = detect_hooks(repo)
            dir_map = {e.name: e for e in insp_dir.entries}
            self.assertEqual(dir_map["pre-commit"].status, "non-file")
            ok_dir, _ = install_hooks(repo)
            self.assertFalse(ok_dir)
            self.assertTrue(pre.is_dir())

    def test_detect_install_check_non_git_and_hooks_dir_as_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plain = root / "plain"
            plain.mkdir()

            for argv in (
                [str(plain), "--detect"],
                [str(plain)],
                [str(plain), "--check"],
            ):
                err = io.StringIO()
                with redirect_stderr(err):
                    self.assertEqual(install_main(argv), 1)
                self.assertIn("Not a Git repository", err.getvalue())

            # .git/hooks exists as a regular file instead of a directory.
            repo = _init_repo(root, "hooks_file_repo")
            hooks_path = repo / ".git" / "hooks"
            if hooks_path.exists():
                shutil.rmtree(hooks_path)
            hooks_path.write_text("not a dir\n", encoding="utf-8")

            insp = detect_hooks(repo)
            self.assertFalse(insp.safe_to_install)
            self.assertFalse(insp.hooks_dir_exists)
            self.assertTrue(any("not a directory" in b for b in insp.blockers))
            ok_ins, msgs_ins = install_hooks(repo)
            self.assertFalse(ok_ins)
            self.assertIn("not a directory", "\n".join(msgs_ins))
            ok_chk, msgs_chk = install_hooks(repo, check_only=True)
            self.assertFalse(ok_chk)
            self.assertIn("Missing Git hooks directory", "\n".join(msgs_chk))

    def test_print_snippet_portable_syntax_and_execution(self) -> None:
        # 1) CLI without target_repo prints all three portable snippets.
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(install_main(["--print-snippet"]), 0)
        snippet_text = out.getvalue()
        for name in HOOK_NAMES:
            self.assertIn(f"# --- AIR {name} snippet ---", snippet_text)
        self.assertNotIn("exec ", snippet_text)
        self.assertIsNone(HOME_ABS_RE.search(snippet_text))
        self.assertNotIn(str(Path.home()), snippet_text)
        self.assertNotIn(str(Path.home().resolve()), snippet_text)

        # 2) Valid bash syntax check via `bash -n`.
        syntax = subprocess.run(
            ["bash", "-n"],
            input=snippet_text,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        # 3) --hook filters to one snippet; target_repo + --print-snippet works;
        #    invalid combos fail with exit 2.
        out_one = io.StringIO()
        with redirect_stdout(out_one):
            self.assertEqual(
                install_main([".", "--print-snippet", "--hook", "pre-commit"]),
                0,
            )
        self.assertIn("# --- AIR pre-commit snippet ---", out_one.getvalue())
        self.assertNotIn("# --- AIR pre-push snippet ---", out_one.getvalue())

        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx_missing:
                install_main([])
            self.assertEqual(ctx_missing.exception.code, 2)
            with self.assertRaises(SystemExit) as ctx_bad_hook:
                install_main(["--hook", "pre-commit"])
            self.assertEqual(ctx_bad_hook.exception.code, 2)

        with self.assertRaises(ValueError):
            render_snippets(("invalid-hook",))

        # 4) Synthetic HOME paths rewrite cleanly to $HOME/... and invoke
        #    scripts/air-python rather than a hardcoded interpreter path.
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home" / "alice"
            fake_skill = fake_home / ".agents" / "skills" / "air"
            with mock.patch.dict(os.environ, {"HOME": str(fake_home)}):
                rendered = render_snippets(
                    ("pre-commit",),
                    repo_root=fake_skill,
                )
            self.assertNotIn(str(fake_home), rendered)
            self.assertNotIn(str(fake_home.resolve()), rendered)
            self.assertIn("$HOME/.agents/skills/air", rendered)
            self.assertIn('"$AIR_SKILL_DIR/scripts/air-python"', rendered)
            self.assertNotIn("AIR_PYTHON=", rendered)

        # 5) End-to-end execution of manually integrated pre-commit snippet
        #    WITHOUT `set -e` (must still fail on invalid AIR YAML even when a
        #    trailing command succeeds) and pre-push snippet over multiple refs.
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            marker_log = repo / ".hook_runs.log"
            hooks_dir = repo / ".git" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            pre = hooks_dir / "pre-commit"
            pre.write_text(
                "#!/usr/bin/env bash\n"
                f'echo "before" >> "{marker_log}"\n'
                + render_snippets(("pre-commit",))
                + f'echo "after" >> "{marker_log}"\n'
                + "exit 0\n",
                encoding="utf-8",
            )
            pre.chmod(0o755)

            # Routine commit with valid/no AIR YAML runs both before & after.
            (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
            _git(repo, "add", "README.md")
            c_ok = _git(repo, "commit", "--no-gpg-sign", "-m", "docs: init")
            self.assertEqual(c_ok.returncode, 0, c_ok.stderr)
            self.assertEqual(
                marker_log.read_text(encoding="utf-8").splitlines(),
                ["before", "after"],
            )

            # Invalid staged AIR YAML is blocked even without `set -e`.
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            (air_dir / "bad.yaml").write_text(
                "schema_version: '1.0.0'\nreview: {}\n", encoding="utf-8"
            )
            _git(repo, "add", "docs/70-validation/air/bad.yaml")
            c_bad = _git(repo, "commit", "--no-gpg-sign", "-m", "docs: bad")
            self.assertNotEqual(c_bad.returncode, 0)
            self.assertIn("AIR VALIDATION ERROR", c_bad.stderr)
            self.assertEqual(
                marker_log.read_text(encoding="utf-8").splitlines(),
                ["before", "after", "before"],
            )

            # pre-push snippet WITHOUT `set -e`: first ref fails verify-range,
            # second ref succeeds -> must exit non-zero on the first failure.
            head_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            zero = "0" * 40
            push_hook = hooks_dir / "pre-push"
            push_hook.write_text(
                "#!/usr/bin/env bash\n"
                + render_snippets(("pre-push",))
                + "exit 0\n",
                encoding="utf-8",
            )
            push_hook.chmod(0o755)
            stdin_lines = (
                f"refs/heads/bad nonexistent_sha_xyz refs/heads/bad {zero}\n"
                f"refs/heads/main {head_sha} refs/heads/main {zero}\n"
            )
            push_res = subprocess.run(
                [str(push_hook)],
                cwd=str(repo),
                input=stdin_lines,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(push_res.returncode, 0)

    def test_docs_document_detect_and_manual_snippet_workflow(self) -> None:
        skill_md = (REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
        workflows_md = (REPO_ROOT / "references" / "workflows.md").read_text(
            encoding="utf-8"
        )
        for text in (skill_md, workflows_md):
            self.assertIn("--detect", text)
            self.assertIn("--print-snippet", text)
            self.assertIn("core.hooksPath", text)
            self.assertIn("symbolic links", text)
            self.assertIn("manual snippet integration", text)

    def test_cli_outputs_relative_paths_without_home_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home" / "alice"
            fake_home.mkdir(parents=True)
            fake_home_str = str(fake_home)
            fake_home_res = str(fake_home.resolve())

            with mock.patch.dict(os.environ, {"HOME": fake_home_str}):
                # 1) Clean repo under $HOME: paths relative to <target>
                repo = _init_repo(fake_home, "demo")
                out_detect = io.StringIO()
                with redirect_stdout(out_detect):
                    self.assertEqual(install_main([str(repo), "--detect"]), 0)
                detect_txt = out_detect.getvalue()
                self.assertIn("hooks_dir: .git/hooks", detect_txt)
                self.assertNotIn(fake_home_str, detect_txt)
                self.assertNotIn(fake_home_res, detect_txt)
                self.assertIsNone(HOME_ABS_RE.search(detect_txt))

                out_inst = io.StringIO()
                with redirect_stdout(out_inst):
                    self.assertEqual(install_main([str(repo)]), 0)
                inst_txt = out_inst.getvalue()
                for name in HOOK_NAMES:
                    self.assertIn(f"installed: .git/hooks/{name}", inst_txt)
                self.assertNotIn(fake_home_str, inst_txt)
                self.assertNotIn(fake_home_res, inst_txt)
                self.assertIsNone(HOME_ABS_RE.search(inst_txt))

                out_again = io.StringIO()
                with redirect_stdout(out_again):
                    self.assertEqual(install_main([str(repo)]), 0)
                again_txt = out_again.getvalue()
                for name in HOOK_NAMES:
                    self.assertIn(
                        f"already installed: .git/hooks/{name}", again_txt
                    )
                self.assertNotIn(fake_home_str, again_txt)
                self.assertNotIn(fake_home_res, again_txt)

                out_chk = io.StringIO()
                with redirect_stdout(out_chk):
                    self.assertEqual(install_main([str(repo), "--check"]), 0)
                chk_txt = out_chk.getvalue()
                for name in HOOK_NAMES:
                    self.assertIn(f"installed: .git/hooks/{name}", chk_txt)
                self.assertNotIn(fake_home_str, chk_txt)
                self.assertNotIn(fake_home_res, chk_txt)

                # 2) core.hooksPath outside <target>, inside $HOME: ~/...
                shared_hooks = fake_home / "shared-hooks"
                shared_hooks.mkdir()
                custom_pre = shared_hooks / "pre-commit"
                custom_pre.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                custom_pre.chmod(0o755)
                repo_cfg = _init_repo(fake_home, "cfg-repo")
                self.assertEqual(
                    _git(
                        repo_cfg,
                        "config",
                        "core.hooksPath",
                        str(shared_hooks),
                    ).returncode,
                    0,
                )

                out_cfg_det = io.StringIO()
                with redirect_stdout(out_cfg_det):
                    self.assertEqual(
                        install_main([str(repo_cfg), "--detect"]), 0
                    )
                cfg_det_txt = out_cfg_det.getvalue()
                self.assertIn("hooks_dir: ~/shared-hooks", cfg_det_txt)
                self.assertIn("core.hooksPath: ~/shared-hooks", cfg_det_txt)
                self.assertIn("~/shared-hooks/pre-commit", cfg_det_txt)
                self.assertNotIn(fake_home_str, cfg_det_txt)
                self.assertNotIn(fake_home_res, cfg_det_txt)

                err_cfg_ins = io.StringIO()
                with redirect_stderr(err_cfg_ins):
                    self.assertEqual(install_main([str(repo_cfg)]), 1)
                cfg_ins_txt = err_cfg_ins.getvalue()
                self.assertIn("~/shared-hooks", cfg_ins_txt)
                self.assertNotIn(fake_home_str, cfg_ins_txt)
                self.assertNotIn(fake_home_res, cfg_ins_txt)

                err_cfg_chk = io.StringIO()
                with redirect_stderr(err_cfg_chk):
                    self.assertEqual(
                        install_main([str(repo_cfg), "--check"]), 1
                    )
                cfg_chk_txt = err_cfg_chk.getvalue()
                self.assertIn("core.hooksPath: ~/shared-hooks", cfg_chk_txt)
                self.assertIn(
                    "non-AIR hook: ~/shared-hooks/pre-commit", cfg_chk_txt
                )
                self.assertNotIn(fake_home_str, cfg_chk_txt)
                self.assertNotIn(fake_home_res, cfg_chk_txt)

                # 3) Symlinked .git/hooks pointing under $HOME -> ~/ext-hooks
                ext_hooks = fake_home / "ext-hooks"
                ext_hooks.mkdir()
                repo_sym = _init_repo(fake_home, "sym-repo")
                sym_hooks_dir = repo_sym / ".git" / "hooks"
                if sym_hooks_dir.exists():
                    shutil.rmtree(sym_hooks_dir)
                sym_hooks_dir.symlink_to(ext_hooks)

                out_sym_det = io.StringIO()
                with redirect_stdout(out_sym_det):
                    self.assertEqual(
                        install_main([str(repo_sym), "--detect"]), 0
                    )
                sym_det_txt = out_sym_det.getvalue()
                self.assertIn("hooks_dir: .git/hooks", sym_det_txt)
                self.assertIn(
                    "hooks_dir_symlink: yes -> ~/ext-hooks", sym_det_txt
                )
                self.assertNotIn(fake_home_str, sym_det_txt)
                self.assertNotIn(fake_home_res, sym_det_txt)

                err_sym_chk = io.StringIO()
                with redirect_stderr(err_sym_chk):
                    self.assertEqual(
                        install_main([str(repo_sym), "--check"]), 1
                    )
                sym_chk_txt = err_sym_chk.getvalue()
                self.assertIn(".git/hooks -> ~/ext-hooks", sym_chk_txt)
                self.assertNotIn(fake_home_str, sym_chk_txt)
                self.assertNotIn(fake_home_res, sym_chk_txt)

                # 4) Broken symlink hook pointing to absolute path in <target>
                repo_brk = _init_repo(fake_home, "brk-repo")
                brk_hooks_dir = repo_brk / ".git" / "hooks"
                brk_hooks_dir.mkdir(parents=True, exist_ok=True)
                (brk_hooks_dir / "post-commit").symlink_to(
                    repo_brk / "missing" / "post-commit"
                )
                out_brk = io.StringIO()
                with redirect_stdout(out_brk):
                    self.assertEqual(
                        install_main([str(repo_brk), "--detect"]), 0
                    )
                brk_txt = out_brk.getvalue()
                self.assertIn("-> missing/post-commit (broken)", brk_txt)
                self.assertIn(".git/hooks/post-commit", brk_txt)
                self.assertNotIn(fake_home_str, brk_txt)
                self.assertNotIn(fake_home_res, brk_txt)

                # 5) Non-Git directory under $HOME formats with ~
                plain = fake_home / "plain-dir"
                plain.mkdir()
                for argv in (
                    [str(plain), "--detect"],
                    [str(plain)],
                    [str(plain), "--check"],
                ):
                    err_plain = io.StringIO()
                    with redirect_stderr(err_plain):
                        self.assertEqual(install_main(argv), 1)
                    plain_txt = err_plain.getvalue()
                    self.assertIn(
                        "Not a Git repository: ~/plain-dir", plain_txt
                    )
                    self.assertNotIn(fake_home_str, plain_txt)
                    self.assertNotIn(fake_home_res, plain_txt)

                # 6) Direct helper edge cases
                self.assertEqual(format_display_path(repo, base=repo), ".")
                self.assertEqual(format_display_path(fake_home, base=repo), "~")
                self.assertEqual(
                    format_display_path(".githooks", base=repo), ".githooks"
                )


if __name__ == "__main__":
    unittest.main()
