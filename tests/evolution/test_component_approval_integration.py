##
# @file     test_component_approval_integration.py
# @brief    End-to-end tests for component fingerprints in AIR approval checks
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable integration tests connecting parsed components to approvals."""

# need:: VER_EVOLUTION_0007

from __future__ import annotations

import copy
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

import code_fingerprint
from code_fingerprint import (
    AmbiguousComponentError,
    ComponentNotFoundError,
    ComponentParseError,
    ComponentSyntaxError,
    compute_source_fingerprint,
    stamp_review_hashes,
)
from handover_review import (
    approve_review_document,
    check_handover_readiness,
    run_handover_preflight,
    verify_implementation_conformance,
)
from handover_review import main as handover_main
from install_target_hooks import install_hooks
from validate_review import validate_review_data
from verify_approvals import find_stale_approvals_in_doc
from verify_approvals import main as verify_main

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _setup_signed_repo(tmp_dir: Path) -> tuple[Path, Path]:
    """Create a temp Git repository with an Alice SSH signing key."""
    repo = tmp_dir / "target"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Alice Reviewer")
    _git(repo, "config", "user.email", "alice@example.com")

    alice_key = tmp_dir / "alice_ed25519"
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "alice@example.com",
            "-f",
            str(alice_key),
        ],
        check=True,
    )
    alice_pub = (tmp_dir / "alice_ed25519.pub").read_text(encoding="utf-8")
    allowed = tmp_dir / "allowed_signers"
    allowed.write_text(
        f"alice@example.com {alice_pub.strip()}\n", encoding="utf-8"
    )
    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "gpg.ssh.allowedSignersFile", str(allowed))
    _git(repo, "config", "user.signingkey", str(alice_key))
    _git(repo, "config", "commit.gpgsign", "false")
    return repo, alice_key


def _make_approved_decision(
    template: dict[str, Any],
    dec_id: str,
    *,
    path: str,
    symbol: str | None,
    component_kind: str | None,
    lines: str | None,
    ev_kind: str = "source",
) -> dict[str, Any]:
    dec = copy.deepcopy(template)
    dec["id"] = dec_id
    dec["title"] = f"Approve {symbol or path}"
    dec["relationships"]["depends_on"] = []
    dec["relationships"]["impacts"] = []
    dec["relationships"]["related_decisions"] = []
    dec["relationships"]["related_components"] = [path]
    ev: dict[str, Any] = {
        "path": path,
        "symbol": symbol,
        "kind": ev_kind,
        "summary": f"Target {symbol or path}.",
    }
    if lines is not None:
        ev["lines"] = lines
    if component_kind is not None:
        ev["component_kind"] = component_kind
    dec["evidence"] = [ev]
    dec["lifecycle"]["review_status"] = "reviewed"
    dec["lifecycle"]["approval_status"] = "approved"
    dec["lifecycle"]["approved_in_version"] = "1.0"
    dec["human_decision"]["disposition"] = "accept_existing"
    dec["human_decision"]["approvals"] = [
        {
            "id": f"APP-{dec_id}",
            "reviewer": {
                "name": "Alice Reviewer",
                "email": "alice@example.com",
            },
            "disposition": "accept_existing",
            "selected_option_id": dec["human_decision"]["selected_option_id"],
            "custom_solution": None,
            "decided_at": "2026-12-16T10:00:00Z",
            "approved_in_version": "1.0",
            "status": "approved",
        }
    ]
    dec["human_decision"]["comments"] = [
        {
            "id": f"CMT-{dec_id}",
            "author": {
                "name": "Alice Reviewer",
                "email": "alice@example.com",
            },
            "created_at": "2026-12-16T10:00:00Z",
            "text": f"Approved {symbol or path}.",
        }
    ]
    return dec


def _make_base_review(
    decisions: list[dict[str, Any]],
    *,
    commit_ref: str = "1111111111111111111111111111111111111111",
    walkthroughs: list[dict[str, Any]] | None = None,
    expansions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    review = _load_sample()
    review["project"]["commit_ref"] = commit_ref
    review["review"]["status"] = "completed"
    review["review"]["reviewer"] = {
        "name": "Alice Reviewer",
        "email": "alice@example.com",
    }
    review["review"]["approvals"] = []
    review["review"]["integrity"] = {
        "content_sha256": None,
        "generator_mode": "single_agent",
    }
    review["decisions"] = decisions
    review["uncertainty_register"] = []
    review["review_evolution"]["expansion_requests"] = expansions or []
    review["review_evolution"]["status"] = "completed" if expansions else "idle"
    if walkthroughs is not None:
        review["code_walkthroughs"] = walkthroughs
    else:
        review.pop("code_walkthroughs", None)
    return review


class ComponentFingerprintPolicyTests(unittest.TestCase):
    """Verify strict component hashing, no line fallback, and non-code files."""

    def test_line_slice_helper_is_removed(self) -> None:
        self.assertFalse(hasattr(code_fingerprint, "_extract_line_slice"))

    def test_non_code_files_keep_full_file_fingerprints_regardless_of_lines(
        self,
    ) -> None:
        non_code_files = {
            "config/app.yaml": "ver: 1\nname: demo\nmode: fast\nport: 8080\n",
            "docs/guide.md": "# Title\n\nIntro line.\nBody line.\n",
            "scripts/deploy.sh": "#!/bin/sh\nset -eu\necho step1\necho step2\n",
            "CMakeLists.txt": (
                "cmake_minimum_required(VERSION 3.20)\n"
                "project(demo)\n"
                "enable_testing()\n"
                "add_test(NAME t COMMAND true)\n"
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rel, content in non_code_files.items():
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")

                fp_full = compute_source_fingerprint(repo, rel)
                fp_with_lines = compute_source_fingerprint(
                    repo,
                    rel,
                    lines="3-4",
                    symbol="ignored_non_code_symbol",
                    strict_components=True,
                )
                self.assertIsNotNone(fp_full)
                assert fp_full is not None
                self.assertRegex(fp_full, SHA256_RE)
                self.assertEqual(fp_full, fp_with_lines, rel)

                # Editing line 1 (outside display lines="3-4") MUST change hash
                edited = content.replace(
                    content.splitlines()[0],
                    content.splitlines()[0] + " # changed",
                    1,
                )
                p.write_text(edited, encoding="utf-8")
                fp_after = compute_source_fingerprint(
                    repo, rel, lines="3-4", strict_components=True
                )
                self.assertNotEqual(fp_full, fp_after, rel)

    def test_explicit_file_and_module_kind_hash_full_source_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            py_path = repo / "src" / "mod.py"
            py_path.parent.mkdir(parents=True)
            py_path.write_text(
                "A = 1\ndef run():\n    return A\n", encoding="utf-8"
            )
            full_fp = compute_source_fingerprint(repo, "src/mod.py")
            for kind in ("file", "module"):
                fp = compute_source_fingerprint(
                    repo,
                    "src/mod.py",
                    lines="2-3",
                    symbol=None,
                    component_kind=kind,
                    strict_components=True,
                )
                self.assertEqual(fp, full_fp)

            # Editing line 1 changes full-file hash even with lines="2-3"
            py_path.write_text(
                "A = 2\ndef run():\n    return A\n", encoding="utf-8"
            )
            self.assertNotEqual(
                full_fp,
                compute_source_fingerprint(
                    repo,
                    "src/mod.py",
                    lines="2-3",
                    component_kind="file",
                    strict_components=True,
                ),
            )

    def test_missing_renamed_ambiguous_and_invalid_targets_never_fall_back(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / "src" / "dup.py").write_text(
                "class Box:\n"
                "    @property\n"
                "    def value(self) -> int:\n"
                "        return 1\n"
                "    @value.setter\n"
                "    def value(self, v: int) -> None:\n"
                "        pass\n",
                encoding="utf-8",
            )
            (repo / "src" / "pt.c").write_text(
                "typedef struct Point {\n"
                "    int x;\n"
                "    int y;\n"
                "} Point;\n"
                "int decode(int v) { return v; }\n",
                encoding="utf-8",
            )
            (repo / "src" / "math.cpp").write_text(
                "int add(int a, int b) { return a + b; }\n"
                "double add(double a, double b) { return a + b; }\n",
                encoding="utf-8",
            )
            (repo / "src" / "bad.py").write_text(
                "def broken(:\n    pass\n", encoding="utf-8"
            )

            # Missing / renamed symbols across Python, C, C++
            for rel, sym in (
                ("src/dup.py", "Box.renamed_value"),
                ("src/pt.c", "encode"),
                ("src/math.cpp", "subtract"),
                ("src/dup.py", "   "),
            ):
                self.assertIsNone(
                    compute_source_fingerprint(
                        repo, rel, lines="1-2", symbol=sym
                    )
                )
                with self.assertRaises(ComponentNotFoundError):
                    compute_source_fingerprint(
                        repo,
                        rel,
                        lines="1-2",
                        symbol=sym,
                        strict_components=True,
                    )

            # Non-file component_kind without symbol raises error
            self.assertIsNone(
                compute_source_fingerprint(
                    repo,
                    "src/pt.c",
                    lines="5-5",
                    symbol=None,
                    component_kind="function",
                )
            )
            with self.assertRaises(ComponentNotFoundError):
                compute_source_fingerprint(
                    repo,
                    "src/pt.c",
                    lines="5-5",
                    symbol=None,
                    component_kind="function",
                    strict_components=True,
                )

            # Unknown component_kind raises ComponentParseError
            self.assertIsNone(
                compute_source_fingerprint(
                    repo,
                    "src/pt.c",
                    lines="1-4",
                    symbol=None,
                    component_kind="not_valid",
                )
            )
            with self.assertRaises(ComponentParseError):
                compute_source_fingerprint(
                    repo,
                    "src/pt.c",
                    lines="1-4",
                    symbol=None,
                    component_kind="not_valid",
                    strict_components=True,
                )

            # Ambiguous targets (2+ items) across Python, C, and C++
            for rel, sym in (
                ("src/dup.py", "Box.value"),
                ("src/pt.c", "Point"),
                ("src/math.cpp", "add"),
            ):
                self.assertIsNone(
                    compute_source_fingerprint(
                        repo, rel, lines="1-4", symbol=sym
                    )
                )
                with self.assertRaises(AmbiguousComponentError) as ctx:
                    compute_source_fingerprint(
                        repo,
                        rel,
                        lines="1-4",
                        symbol=sym,
                        strict_components=True,
                    )
                self.assertGreaterEqual(len(ctx.exception.matches), 2)
                self.assertIn("ambiguous", str(ctx.exception))

            # C typedef struct disambiguates cleanly when component_kind is set
            fp_struct = compute_source_fingerprint(
                repo,
                "src/pt.c",
                symbol="Point",
                component_kind="struct",
                strict_components=True,
            )
            fp_typedef = compute_source_fingerprint(
                repo,
                "src/pt.c",
                symbol="Point",
                component_kind="typedef",
                strict_components=True,
            )
            self.assertIsNotNone(fp_struct)
            self.assertIsNotNone(fp_typedef)
            self.assertNotEqual(fp_struct, fp_typedef)

            # Syntax error raises ComponentSyntaxError
            with self.assertRaises(ComponentSyntaxError):
                compute_source_fingerprint(
                    repo,
                    "src/bad.py",
                    lines="1-2",
                    symbol="broken",
                    strict_components=True,
                )

    def test_stamp_review_hashes_strict_errors_and_skips_superseded(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / "src" / "math.cpp").write_text(
                "int add(int a, int b) { return a + b; }\n"
                "double add(double a, double b) { return a + b; }\n"
                "int keep_ok(int x) { return x; }\n",
                encoding="utf-8",
            )
            tmpl = _load_sample()["decisions"][0]

            # Ambiguous symbol raises AmbiguousComponentError with item context
            ambig_dec = _make_approved_decision(
                tmpl,
                "TECH-001",
                path="src/math.cpp",
                symbol="add",
                component_kind="function",
                lines="1-2",
            )
            rev_ambig = _make_base_review([ambig_dec])
            with self.assertRaises(AmbiguousComponentError) as actx:
                stamp_review_hashes(rev_ambig, repo)
            self.assertIn("TECH-001", str(actx.exception))
            self.assertIn("ambiguous", str(actx.exception))
            self.assertEqual(len(actx.exception.matches), 2)

            # Superseded decision with old renamed symbol is skipped cleanly
            old_dec = _make_approved_decision(
                tmpl,
                "TECH-001",
                path="src/math.cpp",
                symbol="removed_legacy_fn",
                component_kind="function",
                lines="1-1",
            )
            old_dec["lifecycle"]["review_status"] = "superseded"
            old_dec["lifecycle"]["superseded_by"] = "TECH-002"
            new_dec = _make_approved_decision(
                tmpl,
                "TECH-002",
                path="src/math.cpp",
                symbol="keep_ok",
                component_kind="function",
                lines="3-3",
            )
            rev_sup = _make_base_review([old_dec, new_dec])
            rev_sup["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-OLD",
                    "title": "Superseded walkthrough",
                    "mode": "function_overview",
                    "expansion_request_id": "AIR-EXP-001",
                    "summary": "Historical walkthrough for removed symbol.",
                    "targets": [
                        {
                            "path": "src/math.cpp",
                            "symbol": "removed_legacy_fn",
                            "kind": "function",
                            "lines": "1-1",
                        }
                    ],
                    "related_decisions": ["TECH-001"],
                    "lifecycle": {
                        "review_status": "superseded",
                        "approval_status": "superseded",
                        "approved_in_version": None,
                    },
                    "approvals": [],
                    "comments": [],
                    "annotations": [
                        {
                            "id": "ANN-OLD",
                            "path": "src/math.cpp",
                            "symbol": "removed_legacy_fn",
                            "component_kind": "function",
                            "lines": "1-1",
                            "code": "int removed_legacy_fn() { return 0; }",
                            "explanation": "Historical note.",
                        }
                    ],
                }
            ]
            stamp_review_hashes(rev_sup, repo)
            self.assertNotIn("content_sha256", old_dec["evidence"][0])
            self.assertNotIn(
                "content_sha256",
                rev_sup["code_walkthroughs"][0]["targets"][0],
            )
            self.assertNotIn(
                "content_sha256",
                rev_sup["code_walkthroughs"][0]["annotations"][0],
            )
            self.assertRegex(
                new_dec["evidence"][0]["content_sha256"], SHA256_RE
            )


class HandoverComponentFingerprintTests(unittest.TestCase):
    """Verify handover_review.py check, approve, preflight, and verify."""

    def _create_target_files(self, repo: Path) -> None:
        files = {
            "src/app.py": (
                "LIMIT = 10\n\ndef compute(x: int) -> int:\n    return x + 1\n"
            ),
            "src/codec.c": (
                "int encode(int v) {\n"
                "    return v * 2;\n"
                "}\n"
                "int decode(int v) {\n"
                "    return v / 2;\n"
                "}\n"
            ),
            "src/engine.cpp": (
                "namespace core {\n"
                "int tick(int x) {\n"
                "    return x + 1;\n"
                "}\n"
                "} // namespace core\n"
            ),
            "config/settings.yaml": "env: dev\nretries: 3\ntimeout: 5\n",
            "CMakeLists.txt": (
                "cmake_minimum_required(VERSION 3.20)\nproject(demo)\n"
            ),
        }
        for rel, text in files.items():
            p = repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    def test_approve_check_preflight_and_verify_enforce_component_hashes(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo = tmp_path / "repo"
            self._create_target_files(repo)

            tmpl = _load_sample()["decisions"][0]
            review = _make_base_review(
                [
                    _make_approved_decision(
                        tmpl,
                        "TECH-001",
                        path="src/app.py",
                        symbol="compute",
                        component_kind="function",
                        lines="3-4",
                    ),
                    _make_approved_decision(
                        tmpl,
                        "TECH-002",
                        path="src/codec.c",
                        symbol="decode",
                        component_kind="function",
                        lines="4-6",
                    ),
                    _make_approved_decision(
                        tmpl,
                        "TECH-003",
                        path="src/engine.cpp",
                        symbol="core::tick",
                        component_kind="function",
                        lines="2-4",
                    ),
                    _make_approved_decision(
                        tmpl,
                        "TECH-004",
                        path="config/settings.yaml",
                        symbol=None,
                        component_kind=None,
                        lines="2-3",
                        ev_kind="config",
                    ),
                ]
            )

            # 1) Approve with --stamp-hashes succeeds and stamps component +
            #    full-file digests.
            in_yaml = tmp_path / "review.yaml"
            out_yaml = tmp_path / "approved.yaml"
            in_yaml.write_text(
                yaml.safe_dump(review, sort_keys=False), encoding="utf-8"
            )
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = handover_main(
                    [
                        "approve",
                        str(in_yaml),
                        "-o",
                        str(out_yaml),
                        "--reviewer-name",
                        "Alice Reviewer",
                        "--reviewer-email",
                        "alice@example.com",
                        "--repo",
                        str(repo),
                        "--stamp-hashes",
                    ]
                )
            self.assertEqual(rc, 0)
            approved = yaml.safe_load(out_yaml.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(approved), [])
            for dec in approved["decisions"]:
                self.assertRegex(
                    dec["evidence"][0]["content_sha256"], SHA256_RE
                )

            # 2) Shift lines above/below in Python, C, and C++ -> check &
            #    preflight MUST remain READY / PASS!
            (repo / "src/app.py").write_text(
                "# Header\nEXTRA = 99\n\nLIMIT = 10\n\n"
                "def compute(x: int) -> int:\n    return x + 1\n\n"
                "def footer() -> int:\n    return 0\n",
                encoding="utf-8",
            )
            (repo / "src/codec.c").write_text(
                "/* Header */\n#define FLAG 1\n\n"
                "int encode(int v) {\n    return v * 3;\n}\n\n"
                "int decode(int v) {\n    return v / 2;\n}\n",
                encoding="utf-8",
            )
            (repo / "src/engine.cpp").write_text(
                "// Header comment\n#define VER 2\n\n"
                "namespace core {\n"
                "int helper() { return 0; }\n"
                "int tick(int x) {\n    return x + 1;\n}\n"
                "} // namespace core\n",
                encoding="utf-8",
            )
            chk_ok = check_handover_readiness(
                approved, strict_completion=True, repo_root=repo
            )
            self.assertTrue(chk_ok["ready_for_approval"], chk_ok["blockers"])
            pre_ok = run_handover_preflight(approved, repo_root=repo)
            self.assertTrue(pre_ok["preflight_passed"], pre_ok["blockers"])

            # 3) Missing / renamed / ambiguous components MUST fail approve,
            #    check, and preflight with explicit error messages (no fallback)
            bad_review = copy.deepcopy(review)
            bad_review["decisions"][0]["evidence"][0]["symbol"] = "missing_fn"
            bad_yaml = tmp_path / "bad-missing.yaml"
            bad_out = tmp_path / "bad-missing-out.yaml"
            bad_yaml.write_text(
                yaml.safe_dump(bad_review, sort_keys=False), encoding="utf-8"
            )
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_bad = handover_main(
                    [
                        "approve",
                        str(bad_yaml),
                        "-o",
                        str(bad_out),
                        "--reviewer-name",
                        "Alice Reviewer",
                        "--reviewer-email",
                        "alice@example.com",
                        "--repo",
                        str(repo),
                        "--stamp-hashes",
                    ]
                )
            self.assertEqual(rc_bad, 2)
            self.assertFalse(bad_out.exists())
            self.assertIn("missing_fn", err_buf.getvalue())
            self.assertIn("not found", err_buf.getvalue())

            # Deferred (non-approved) decision with missing component bypasses
            # approved-only check_handover_readiness and MUST be rejected by
            # stamp_review_hashes(..., strict_components=True) in approve!
            def_review = copy.deepcopy(review)
            def_dec = copy.deepcopy(def_review["decisions"][0])
            def_dec["id"] = "TECH-005"
            def_dec["title"] = "Deferred missing symbol target"
            def_dec["evidence"][0]["symbol"] = "deferred_missing_fn"
            def_dec["lifecycle"]["review_status"] = "reviewed"
            def_dec["lifecycle"]["approval_status"] = "deferred"
            def_dec["lifecycle"]["approved_in_version"] = None
            def_dec["human_decision"]["disposition"] = "defer"
            def_dec["human_decision"]["selected_option_id"] = None
            def_dec["human_decision"]["approvals"] = []
            def_review["decisions"].append(def_dec)
            def_yaml = tmp_path / "deferred-missing.yaml"
            def_out = tmp_path / "deferred-missing-out.yaml"
            def_yaml.write_text(
                yaml.safe_dump(def_review, sort_keys=False), encoding="utf-8"
            )
            def_err = io.StringIO()
            with redirect_stderr(def_err):
                rc_def = handover_main(
                    [
                        "approve",
                        str(def_yaml),
                        "-o",
                        str(def_out),
                        "--reviewer-name",
                        "Alice Reviewer",
                        "--reviewer-email",
                        "alice@example.com",
                        "--repo",
                        str(repo),
                        "--stamp-hashes",
                    ]
                )
            self.assertEqual(rc_def, 2)
            self.assertFalse(def_out.exists())
            self.assertIn("TECH-005", def_err.getvalue())
            self.assertIn("deferred_missing_fn", def_err.getvalue())
            self.assertIn("not found", def_err.getvalue())

            # Rename core::tick in C++ -> preflight blocks with explicit message
            (repo / "src/engine.cpp").write_text(
                "namespace core {\n"
                "int tick_v2(int x) {\n    return x + 1;\n}\n"
                "} // namespace core\n",
                encoding="utf-8",
            )
            pre_ren = run_handover_preflight(approved, repo_root=repo)
            self.assertFalse(pre_ren["preflight_passed"])
            self.assertTrue(
                any(
                    "core::tick" in b and "not found" in b
                    for b in pre_ren["blockers"]
                ),
                pre_ren["blockers"],
            )

            # Ambiguous C++ overload -> check & preflight block explicitly
            (repo / "src/engine.cpp").write_text(
                "namespace core {\n"
                "int tick(int x) {\n    return x + 1;\n}\n"
                "double tick(double x) {\n    return x + 1.0;\n}\n"
                "} // namespace core\n",
                encoding="utf-8",
            )
            pre_amb = run_handover_preflight(approved, repo_root=repo)
            self.assertFalse(pre_amb["preflight_passed"])
            self.assertTrue(
                any(
                    "core::tick" in b and "ambiguous" in b
                    for b in pre_amb["blockers"]
                ),
                pre_amb["blockers"],
            )

            # Restore C++ and edit line 1 of non-code YAML (outside lines="2-3")
            (repo / "src/engine.cpp").write_text(
                "namespace core {\n"
                "int tick(int x) {\n    return x + 1;\n}\n"
                "} // namespace core\n",
                encoding="utf-8",
            )
            (repo / "config/settings.yaml").write_text(
                "env: prod\nretries: 3\ntimeout: 5\n", encoding="utf-8"
            )
            pre_yml = run_handover_preflight(approved, repo_root=repo)
            self.assertFalse(pre_yml["preflight_passed"])
            self.assertTrue(
                any("config/settings.yaml" in b for b in pre_yml["blockers"]),
                pre_yml["blockers"],
            )

            # 4) Phase 8 conformance verification enforces component symbols and
            #    optional recorded content_sha256 on conformance evidence!
            valid_records = [
                {
                    "decision_id": "TECH-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/app.py",
                            "symbol": "compute",
                            "component_kind": "function",
                            "lines": "6-7",
                            "kind": "source",
                            "summary": "Verified compute.",
                        }
                    ],
                    "notes": "Verified.",
                },
                {
                    "decision_id": "TECH-002",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/codec.c",
                            "symbol": "decode",
                            "component_kind": "function",
                            "lines": "8-10",
                            "kind": "source",
                            "summary": "Verified decode.",
                        }
                    ],
                    "notes": "Verified.",
                },
                {
                    "decision_id": "TECH-003",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/engine.cpp",
                            "symbol": "core::tick",
                            "component_kind": "function",
                            "lines": "2-4",
                            "kind": "source",
                            "summary": "Verified tick.",
                        }
                    ],
                    "notes": "Verified.",
                },
                {
                    "decision_id": "TECH-004",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "config/settings.yaml",
                            "symbol": None,
                            "lines": "1-3",
                            "kind": "config",
                            "summary": "Verified settings.",
                        }
                    ],
                    "notes": "Verified.",
                },
            ]
            _, rep_ok = verify_implementation_conformance(
                approved,
                conformance_records=valid_records,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-16T12:00:00Z",
            )
            self.assertEqual(rep_ok["status"], "verified", rep_ok["errors"])

            # Missing symbol in conformance evidence fails cleanly
            bad_recs = copy.deepcopy(valid_records)
            bad_recs[1]["evidence"][0]["symbol"] = "decode_missing"
            _, rep_miss = verify_implementation_conformance(
                approved,
                conformance_records=bad_recs,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-16T12:00:00Z",
            )
            self.assertEqual(rep_miss["status"], "failed")
            self.assertTrue(
                any(
                    "TECH-002" in e and "decode_missing" in e
                    for e in rep_miss["errors"]
                ),
                rep_miss["errors"],
            )

            # Stale content_sha256 in conformance evidence fails cleanly
            stale_recs = copy.deepcopy(valid_records)
            stale_recs[0]["evidence"][0]["content_sha256"] = "0" * 64
            _, rep_stale = verify_implementation_conformance(
                approved,
                conformance_records=stale_recs,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-16T12:00:00Z",
            )
            self.assertEqual(rep_stale["status"], "failed")
            self.assertTrue(
                any(
                    "fingerprint mismatch" in e and "TECH-001" in e
                    for e in rep_stale["errors"]
                ),
                rep_stale["errors"],
            )

            # Malformed non-string symbol or unhashable component_kind in
            # --records MUST fail cleanly (exit 1, status='failed', no crash)
            for field_name, bad_val in (
                ("symbol", 123),
                ("component_kind", ["function"]),
            ):
                mal_recs = copy.deepcopy(valid_records)
                mal_recs[0]["evidence"][0][field_name] = bad_val
                _, rep_mal = verify_implementation_conformance(
                    approved,
                    conformance_records=mal_recs,
                    baseline_data=approved,
                    repo_root=repo,
                    timestamp="2026-12-16T12:00:00Z",
                )
                self.assertEqual(rep_mal["status"], "failed", field_name)
                self.assertTrue(
                    any(
                        f".{field_name} must be a string or null." in e
                        for e in rep_mal["errors"]
                    ),
                    rep_mal["errors"],
                )
                mal_path = tmp_path / f"mal-{field_name}.yaml"
                mal_path.write_text(
                    yaml.safe_dump({"conformance_records": mal_recs}),
                    encoding="utf-8",
                )
                mal_out = io.StringIO()
                with redirect_stdout(mal_out):
                    rc_mal = handover_main(
                        [
                            "verify",
                            str(out_yaml),
                            "--baseline",
                            str(out_yaml),
                            "--records",
                            str(mal_path),
                            "--repo",
                            str(repo),
                            "--json",
                        ]
                    )
                self.assertEqual(rc_mal, 1, field_name)
                self.assertEqual(
                    json.loads(mal_out.getvalue())["status"], "failed"
                )


class MultiLanguageHookIntegrationTests(unittest.TestCase):
    """End-to-end Git hook tests across Python, C, C++, and non-code files."""

    def setUp(self) -> None:
        saved = {
            k: os.environ.pop(k)
            for k in list(os.environ)
            if k.startswith("GIT_")
        }
        self.addCleanup(os.environ.update, saved)

    def test_e2e_hooks_python_c_cpp_line_shifts_errors_and_non_code(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key = _setup_signed_repo(Path(tmp))
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)

            # Create mixed Python, C, C++, and non-code files
            files = {
                "src/service.py": (
                    "RETRY_LIMIT = 3\n"
                    "\n"
                    "class Service:\n"
                    "    def handle(self, req: str) -> str:\n"
                    "        return req.strip()\n"
                ),
                "src/codec.c": (
                    "struct PacketHeader {\n"
                    "    int len;\n"
                    "};\n"
                    "\n"
                    "int decode_packet(const struct PacketHeader *h) {\n"
                    "    return h->len;\n"
                    "}\n"
                ),
                "src/engine.cpp": (
                    "namespace core {\n"
                    "\n"
                    "int clamp_value(int v) {\n"
                    "    return v < 0 ? 0 : v;\n"
                    "}\n"
                    "\n"
                    "class Engine {\n"
                    "public:\n"
                    "    int tick(int x) const {\n"
                    "        return clamp_value(x) + 1;\n"
                    "    }\n"
                    "};\n"
                    "\n"
                    "} // namespace core\n"
                ),
                "CMakeLists.txt": (
                    "cmake_minimum_required(VERSION 3.20)\n"
                    "project(multi_lang)\n"
                    "enable_testing()\n"
                    "add_test(NAME smoke COMMAND true)\n"
                ),
                "config/settings.yaml": (
                    "env: dev\nretries: 3\ntimeout: 10\nlog_level: info\n"
                ),
                "docs/design.md": (
                    "# Design\n\nSection one.\nSection two.\nSection three.\n"
                ),
                "scripts/deploy.sh": (
                    "#!/bin/sh\nset -eu\necho build\necho deploy\n"
                ),
            }
            for rel, content in files.items():
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
            _git(repo, "add", ".")
            c0 = _git(repo, "commit", "-m", "chore: initial multi-lang repo")
            self.assertEqual(c0.returncode, 0, c0.stderr)
            init_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

            # Author review covering Python, C, C++, non-code, and walkthrough
            tmpl = _load_sample()["decisions"][0]
            decisions = [
                _make_approved_decision(
                    tmpl,
                    "TECH-001",
                    path="src/service.py",
                    symbol="RETRY_LIMIT",
                    component_kind="constant",
                    lines="1",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-002",
                    path="src/service.py",
                    symbol="Service.handle",
                    component_kind="method",
                    lines="4-5",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-003",
                    path="src/codec.c",
                    symbol="PacketHeader",
                    component_kind="struct",
                    lines="1-3",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-004",
                    path="src/codec.c",
                    symbol="decode_packet",
                    component_kind="function",
                    lines="5-7",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-005",
                    path="src/engine.cpp",
                    symbol="core::Engine::tick",
                    component_kind="method",
                    lines="9-11",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-006",
                    path="src/engine.cpp",
                    symbol="core::clamp_value",
                    component_kind="function",
                    lines="3-5",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-007",
                    path="CMakeLists.txt",
                    symbol=None,
                    component_kind=None,
                    lines="3-4",
                    ev_kind="build",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-008",
                    path="config/settings.yaml",
                    symbol=None,
                    component_kind=None,
                    lines="3-4",
                    ev_kind="config",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-009",
                    path="docs/design.md",
                    symbol=None,
                    component_kind=None,
                    lines="3-4",
                    ev_kind="doc",
                ),
                _make_approved_decision(
                    tmpl,
                    "TECH-010",
                    path="scripts/deploy.sh",
                    symbol=None,
                    component_kind=None,
                    lines="3-4",
                    ev_kind="build",
                ),
            ]
            expansions = [
                {
                    "id": "AIR-EXP-001",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "technology_stack",
                        "section": "build_tooling",
                        "question_id": "TECH-005",
                        "code_targets": [
                            {
                                "path": "src/engine.cpp",
                                "symbol": "core::Engine::tick",
                                "lines": "9-11",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "Walk through Engine::tick",
                        "description": "Inspect tick implementation.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Annotate tick."],
                    "created_at": "2026-12-16T10:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Added AIR-CW-001.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            ]
            walkthroughs = [
                {
                    "id": "AIR-CW-001",
                    "title": "Engine::tick walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-001",
                    "summary": "Walkthrough of core::Engine::tick.",
                    "targets": [
                        {
                            "path": "src/engine.cpp",
                            "symbol": "core::Engine::tick",
                            "lines": "9-11",
                            "kind": "method",
                        }
                    ],
                    "related_decisions": ["TECH-005"],
                    "lifecycle": {
                        "review_status": "reviewed",
                        "approval_status": "approved",
                        "approved_in_version": "1.0",
                    },
                    "approvals": [
                        {
                            "id": "CW-APP-1",
                            "reviewer": {
                                "name": "Alice Reviewer",
                                "email": "alice@example.com",
                            },
                            "status": "approved",
                            "decided_at": "2026-12-16T10:00:00Z",
                            "approved_in_version": "1.0",
                        }
                    ],
                    "comments": [],
                    "annotations": [
                        {
                            "id": "ANN-1",
                            "path": "src/engine.cpp",
                            "symbol": "core::Engine::tick",
                            "component_kind": "method",
                            "lines": "10-10",
                            "code": "return clamp_value(x) + 1;",
                            "explanation": "Clamps then increments.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "ANN-APP-1",
                                    "reviewer": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-16T10:00:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                            "comments": [],
                        }
                    ],
                }
            ]
            raw_review = _make_base_review(
                decisions,
                commit_ref=init_sha,
                walkthroughs=walkthroughs,
                expansions=expansions,
            )
            approved = approve_review_document(
                raw_review,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-16T10:05:00Z",
            )
            self.assertEqual(validate_review_data(approved), [])

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            ypath = air_dir / "air-review-v1.0.yaml"
            ypath.write_text(
                yaml.safe_dump(approved, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_sign = _git(repo, "commit", "-S", "-m", "docs: signed AIR v1.0")
            self.assertEqual(c_sign.returncode, 0, c_sign.stderr)

            # 1) Shift line numbers in Python, C, AND C++ simultaneously ->
            #    pre-commit MUST pass and keep ALL 10 decisions + walkthrough +
            #    annotation active!
            (repo / "src/service.py").write_text(
                "# Module prelude shifting all Python lines\n"
                "import os\n\n"
                "BANNER = 'v2'\n\n"
                "def extra_above() -> int:\n"
                "    return 1\n\n"
                "RETRY_LIMIT = 3\n\n"
                "class Service:\n"
                "    def prepare(self) -> None:\n"
                "        pass\n\n"
                "    def handle(self, req: str) -> str:\n"
                "        return req.strip()\n\n"
                "    def teardown(self) -> None:\n"
                "        pass\n",
                encoding="utf-8",
            )
            (repo / "src/codec.c").write_text(
                "/* Header comment shifting all C lines */\n"
                "#define CODEC_VER 2\n\n"
                "int helper_above(int a) {\n    return a + 1;\n}\n\n"
                "struct PacketHeader {\n"
                "    int len;\n"
                "};\n\n"
                "int helper_between(int a) {\n    return a + 2;\n}\n\n"
                "int decode_packet(const struct PacketHeader *h) {\n"
                "    return h->len;\n"
                "}\n",
                encoding="utf-8",
            )
            (repo / "src/engine.cpp").write_text(
                "// Header shifting all C++ lines\n"
                "#define ENGINE_VER 2\n\n"
                "namespace core {\n\n"
                "int prelude() { return 0; }\n\n"
                "int clamp_value(int v) {\n"
                "    return v < 0 ? 0 : v;\n"
                "}\n\n"
                "class Engine {\n"
                "public:\n"
                "    int warmup() const { return 1; }\n\n"
                "    int tick(int x) const {\n"
                "        return clamp_value(x) + 1;\n"
                "    }\n\n"
                "    int cooldown() const { return 0; }\n"
                "};\n\n"
                "} // namespace core\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/service.py", "src/codec.c", "src/engine.cpp")
            c_shift = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "refactor: add helpers shifting lines in py, c, cpp",
            )
            self.assertEqual(c_shift.returncode, 0, c_shift.stderr)

            # 2) Edit ONLY C++ core::Engine::tick -> pre-commit blocks ONLY
            #    TECH-005, AIR-CW-001, and ANN-1; fix keeps all other 9
            #    decisions approved!
            (repo / "src/engine.cpp").write_text(
                (repo / "src/engine.cpp")
                .read_text(encoding="utf-8")
                .replace(
                    "return clamp_value(x) + 1;",
                    "return clamp_value(x) + 2;",
                ),
                encoding="utf-8",
            )
            _git(repo, "add", "src/engine.cpp")
            c_tick = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: change tick"
            )
            self.assertNotEqual(c_tick.returncode, 0)
            self.assertIn("TECH-005", c_tick.stderr)
            self.assertIn("AIR-CW-001", c_tick.stderr)
            self.assertIn("ANN-1", c_tick.stderr)
            for untouched in (
                "TECH-001",
                "TECH-002",
                "TECH-003",
                "TECH-004",
                "TECH-006",
                "TECH-007",
                "TECH-008",
                "TECH-009",
                "TECH-010",
            ):
                self.assertNotIn(untouched, c_tick.stderr)

            with redirect_stdout(io.StringIO()):
                self.assertEqual(verify_main(["fix", "--repo", str(repo)]), 0)
            after_tick = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(after_tick), [])
            by_id = {d["id"]: d for d in after_tick["decisions"]}
            self.assertEqual(
                by_id["TECH-005"]["lifecycle"]["approval_status"], "pending"
            )
            self.assertEqual(
                after_tick["code_walkthroughs"][0]["lifecycle"][
                    "approval_status"
                ],
                "pending",
            )
            for kept in (
                "TECH-001",
                "TECH-002",
                "TECH-003",
                "TECH-004",
                "TECH-006",
                "TECH-007",
                "TECH-008",
                "TECH-009",
                "TECH-010",
            ):
                self.assertEqual(
                    by_id[kept]["lifecycle"]["approval_status"],
                    "approved",
                    f"{kept} should remain approved",
                )
            _git(repo, "add", str(ypath.relative_to(repo)), "src/engine.cpp")
            self.assertEqual(
                _git(
                    repo, "commit", "--no-gpg-sign", "-m", "fix: tick+inv"
                ).returncode,
                0,
            )

            # 3) Rename approved C function decode_packet -> pre-commit blocks
            #    with explicit component-not-found error (no line fallback), and
            #    fix --stamp-hashes exits 1 with explicit error!
            c_before_rename = (repo / "src/codec.c").read_text(encoding="utf-8")
            (repo / "src/codec.c").write_text(
                c_before_rename.replace("decode_packet", "decode_packet_v2"),
                encoding="utf-8",
            )
            _git(repo, "add", "src/codec.c")
            c_ren = _git(
                repo, "commit", "--no-gpg-sign", "-m", "refactor: rename C fn"
            )
            self.assertNotEqual(c_ren.returncode, 0)
            self.assertIn("TECH-004", c_ren.stderr)
            self.assertIn("decode_packet", c_ren.stderr)
            self.assertIn("not found", c_ren.stderr)

            # JSON output also reports exact component error reason
            j_out = io.StringIO()
            with redirect_stdout(j_out):
                rc_j = verify_main(
                    ["pre-commit", "--repo", str(repo), "--json"]
                )
            self.assertEqual(rc_j, 1)
            j_data = json.loads(j_out.getvalue())
            self.assertTrue(
                any(
                    s["item_id"] == "TECH-004"
                    and "decode_packet" in s["reason"]
                    and "not found" in s["reason"]
                    for s in j_data["stale_approvals"]
                ),
                j_data,
            )

            # fix --stamp-hashes fails cleanly with exit 1 and keeps YAML intact
            yaml_before_err = ypath.read_text(encoding="utf-8")
            err_fix = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_fix):
                rc_stamp_err = verify_main(
                    ["fix", "--stamp-hashes", "--repo", str(repo)]
                )
            self.assertEqual(rc_stamp_err, 1)
            self.assertIn("AIR COMPONENT FINGERPRINT ERROR", err_fix.getvalue())
            self.assertIn("decode_packet", err_fix.getvalue())
            self.assertEqual(ypath.read_text(encoding="utf-8"), yaml_before_err)

            # Restore C function name before testing ambiguity
            (repo / "src/codec.c").write_text(c_before_rename, encoding="utf-8")
            _git(repo, "add", "src/codec.c")

            # 4) Make approved C++ symbol core::clamp_value ambiguous (2 items)
            #    -> pre-commit blocks with explicit ambiguity error!
            cpp_before_ambig = (repo / "src/engine.cpp").read_text(
                encoding="utf-8"
            )
            (repo / "src/engine.cpp").write_text(
                cpp_before_ambig.replace(
                    "int clamp_value(int v) {\n    return v < 0 ? 0 : v;\n}",
                    "int clamp_value(int v) {\n    return v < 0 ? 0 : v;\n}\n"
                    "double clamp_value(double v) {\n"
                    "    return v < 0.0 ? 0.0 : v;\n"
                    "}",
                ),
                encoding="utf-8",
            )
            _git(repo, "add", "src/engine.cpp")
            c_amb = _git(
                repo, "commit", "--no-gpg-sign", "-m", "feat: overload clamp"
            )
            self.assertNotEqual(c_amb.returncode, 0)
            self.assertIn("TECH-006", c_amb.stderr)
            self.assertIn("core::clamp_value", c_amb.stderr)
            self.assertIn("ambiguous", c_amb.stderr)
            self.assertIn("2 matches", c_amb.stderr)

            err_amb = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_amb):
                rc_amb_fix = verify_main(
                    ["fix", "--stamp-hashes", "--repo", str(repo)]
                )
            self.assertEqual(rc_amb_fix, 1)
            self.assertIn("AIR COMPONENT FINGERPRINT ERROR", err_amb.getvalue())
            self.assertIn("ambiguous", err_amb.getvalue())

            # Restore engine.cpp
            (repo / "src/engine.cpp").write_text(
                cpp_before_ambig, encoding="utf-8"
            )
            _git(repo, "add", "src/engine.cpp")

            # 5) Editing line 1 (outside display lines="3-4") of each non-code
            #    file (CMake, YAML, Markdown, shell) MUST block pre-commit!
            non_code_checks = (
                ("CMakeLists.txt", "TECH-007"),
                ("config/settings.yaml", "TECH-008"),
                ("docs/design.md", "TECH-009"),
                ("scripts/deploy.sh", "TECH-010"),
            )
            for rel, expected_id in non_code_checks:
                p = repo / rel
                orig = p.read_text(encoding="utf-8")
                lines = orig.splitlines()
                lines[0] = lines[0] + " # modified"
                p.write_text("\n".join(lines) + "\n", encoding="utf-8")
                _git(repo, "add", rel)
                c_nc = _git(
                    repo,
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    f"chore: edit {rel}",
                )
                self.assertNotEqual(c_nc.returncode, 0, rel)
                self.assertIn("STALE AIR APPROVAL", c_nc.stderr, rel)
                self.assertIn(expected_id, c_nc.stderr, rel)
                # Verify find_stale_approvals_in_doc reports the same item
                stale_list = find_stale_approvals_in_doc(
                    repo,
                    str(ypath.relative_to(repo)),
                    yaml.safe_load(ypath.read_text(encoding="utf-8")),
                    None,
                    staged=True,
                    changed_files={rel},
                )
                self.assertTrue(
                    any(s.item_id == expected_id for s in stale_list),
                    (rel, stale_list),
                )
                p.write_text(orig, encoding="utf-8")
                _git(repo, "add", rel)


if __name__ == "__main__":
    unittest.main()
