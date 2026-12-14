##
# @file     test_merge_and_approvals.py
# @brief    Unit and Git integration tests for AIR merge and approval hooks
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for tools/air/ merge, fingerprinting, signing, and invalidation."""

# need:: VER_EVOLUTION_0003 VER_EVOLUTION_0004

from __future__ import annotations

import copy
import io
import json
import os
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

from code_fingerprint import (
    compute_annotation_sha256,
    compute_decision_sha256,
    compute_source_fingerprint,
    compute_walkthrough_sha256,
    get_git_user_identity,
    stamp_review_hashes,
)
from install_target_hooks import install_hooks
from install_target_hooks import main as install_main
from merge_reviews import main as merge_main
from merge_reviews import merge_review_documents
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import find_new_approvals
from verify_approvals import main as check_main

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _setup_signed_repo(tmp_dir: Path) -> tuple[Path, Path, Path]:
    """Create a temp Git repo with Alice & Bob SSH signing keys."""
    repo = tmp_dir / "target"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Alice Reviewer")
    _git(repo, "config", "user.email", "alice@example.com")

    alice_key = tmp_dir / "alice_ed25519"
    bob_key = tmp_dir / "bob_ed25519"
    for key_path, email in (
        (alice_key, "alice@example.com"),
        (bob_key, "bob@example.com"),
    ):
        subprocess.run(
            [
                "ssh-keygen",
                "-q",
                "-t",
                "ed25519",
                "-N",
                "",
                "-C",
                email,
                "-f",
                str(key_path),
            ],
            check=True,
        )

    allowed = tmp_dir / "allowed_signers"
    alice_pub = (tmp_dir / "alice_ed25519.pub").read_text(encoding="utf-8")
    bob_pub = (tmp_dir / "bob_ed25519.pub").read_text(encoding="utf-8")
    allowed.write_text(
        f"alice@example.com {alice_pub.strip()}\n"
        f"bob@example.com {bob_pub.strip()}\n",
        encoding="utf-8",
    )

    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "gpg.ssh.allowedSignersFile", str(allowed))
    _git(repo, "config", "user.signingkey", str(alice_key))
    _git(repo, "config", "commit.gpgsign", "false")
    return repo, alice_key, bob_key


class MergeReviewsTests(unittest.TestCase):
    """Falsifiable unit tests for multi-reviewer YAML merging."""

    def test_merge_preserves_multiple_reviewers_approvals_and_comments(
        self,
    ) -> None:
        alice = _load_sample()
        bob = _load_sample()

        # Alice approves TECH-001; Bob also approves TECH-001 and adds comment
        alice["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-1",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "disposition": "accept_existing",
                "selected_option_id": "opt_cmake",
                "custom_solution": None,
                "decided_at": "2026-12-13T09:45:00Z",
                "approved_in_version": "1.0",
                "status": "approved",
            }
        ]
        alice["decisions"][0]["human_decision"]["comments"] = [
            {
                "id": "CMT-1",
                "author": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "created_at": "2026-12-13T09:45:00Z",
                "text": "Alice agrees on CMake.",
            }
        ]
        bob["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-1",
                "reviewer": {
                    "name": "Bob Engineer",
                    "email": "bob@example.com",
                },
                "disposition": "accept_existing",
                "selected_option_id": "opt_cmake",
                "custom_solution": None,
                "decided_at": "2026-12-13T10:10:00Z",
                "approved_in_version": "1.0",
                "status": "approved",
            }
        ]
        bob["decisions"][0]["human_decision"]["comments"] = [
            {
                "id": "CMT-1",
                "author": {
                    "name": "Bob Engineer",
                    "email": "bob@example.com",
                },
                "created_at": "2026-12-13T10:10:00Z",
                "text": "Bob confirmed Ninja preset speed.",
            }
        ]

        merged, conflicts = merge_review_documents([alice, bob])
        self.assertEqual(conflicts, [])
        self.assertEqual(validate_review_data(merged), [])

        hd0 = merged["decisions"][0]["human_decision"]
        app_emails = {a["reviewer"]["email"] for a in hd0["approvals"]}
        cmt_emails = {c["author"]["email"] for c in hd0["comments"]}
        self.assertEqual(app_emails, {"alice@example.com", "bob@example.com"})
        self.assertEqual(cmt_emails, {"alice@example.com", "bob@example.com"})
        # Colliding IDs were disambiguated
        self.assertEqual(len({a["id"] for a in hd0["approvals"]}), 2)
        self.assertEqual(len({c["id"] for c in hd0["comments"]}), 2)

    def test_merge_detects_conflicts_and_supports_allow_conflicts(self) -> None:
        alice = _load_sample()
        bob = _load_sample()
        bob["decisions"][0]["human_decision"]["disposition"] = (
            "change_to_option"
        )
        bob["decisions"][0]["human_decision"]["selected_option_id"] = (
            "opt_meson"
        )
        bob["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-BOB-1",
                "reviewer": {
                    "name": "Bob Engineer",
                    "email": "bob@example.com",
                },
                "disposition": "change_to_option",
                "selected_option_id": "opt_meson",
                "custom_solution": None,
                "decided_at": "2026-12-13T10:15:00Z",
                "approved_in_version": "1.0",
                "status": "approved",
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            p_a = Path(tmp) / "alice.yaml"
            p_b = Path(tmp) / "bob.yaml"
            p_out = Path(tmp) / "merged.yaml"
            p_a.write_text(yaml.safe_dump(alice), encoding="utf-8")
            p_b.write_text(yaml.safe_dump(bob), encoding="utf-8")

            # Without --allow-conflicts returns exit code 1 and writes no file
            out1 = io.StringIO()
            with redirect_stdout(out1):
                rc1 = merge_main(
                    [str(p_a), str(p_b), "-o", str(p_out), "--json"]
                )
            self.assertEqual(rc1, 1)
            self.assertFalse(p_out.exists())
            rep1 = json.loads(out1.getvalue())
            self.assertFalse(rep1["merged"])
            self.assertTrue(rep1["conflicts"])

            # With --allow-conflicts writes valid YAML with needs_reapproval
            out2 = io.StringIO()
            with redirect_stdout(out2):
                rc2 = merge_main(
                    [
                        str(p_a),
                        str(p_b),
                        "-o",
                        str(p_out),
                        "--allow-conflicts",
                    ]
                )
            self.assertEqual(rc2, 0)
            self.assertTrue(p_out.is_file())
            merged_data = yaml.safe_load(p_out.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(merged_data), [])
            self.assertEqual(
                merged_data["decisions"][0]["lifecycle"]["review_status"],
                "needs_reapproval",
            )
            self.assertEqual(
                merged_data["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                len(merged_data["decisions"][0]["human_decision"]["approvals"]),
                2,
            )

    def test_merge_rejects_mismatched_review_ids_and_invalid_input(
        self,
    ) -> None:
        a = _load_sample()
        b = _load_sample()
        b["review"]["id"] = "AIR-REV-999"
        with self.assertRaises(ValueError):
            merge_review_documents([a, b])

        err_buf = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            p_a = Path(tmp) / "a.yaml"
            p_a.write_text(yaml.safe_dump(a), encoding="utf-8")
            with redirect_stderr(err_buf):
                rc = merge_main([str(p_a), "-o", str(Path(tmp) / "out.yaml")])
            self.assertEqual(rc, 2)


class ApprovalHooksTests(unittest.TestCase):
    """Real-Git integration tests for signing gates and stale invalidation."""

    def setUp(self) -> None:
        saved = {
            k: os.environ.pop(k)
            for k in list(os.environ)
            if k.startswith("GIT_")
        }
        self.addCleanup(os.environ.update, saved)

    def test_git_identity_prefill_and_symbol_line_file_fingerprints(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, _, _ = _setup_signed_repo(Path(tmp))
            ident = get_git_user_identity(repo)
            self.assertEqual(
                ident,
                {"name": "Alice Reviewer", "email": "alice@example.com"},
            )

            py_file = repo / "src" / "loop.py"
            py_file.parent.mkdir(parents=True)
            py_file.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 1\n\n"
                "    def helper(self):\n"
                "        return 2\n",
                encoding="utf-8",
            )
            fp_step_1 = compute_source_fingerprint(
                repo, "src/loop.py", symbol="EventLoop.step"
            )
            fp_file_1 = compute_source_fingerprint(repo, "src/loop.py")

            # Editing unrelated helper() keeps EventLoop.step hash identical
            py_file.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 1\n\n"
                "    def helper(self):\n"
                "        return 999\n",
                encoding="utf-8",
            )
            fp_step_2 = compute_source_fingerprint(
                repo, "src/loop.py", symbol="EventLoop.step"
            )
            fp_file_2 = compute_source_fingerprint(repo, "src/loop.py")
            self.assertEqual(fp_step_1, fp_step_2)
            self.assertNotEqual(fp_file_1, fp_file_2)

            # Editing EventLoop.step() changes its symbol fingerprint
            py_file.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 42\n\n"
                "    def helper(self):\n"
                "        return 999\n",
                encoding="utf-8",
            )
            fp_step_3 = compute_source_fingerprint(
                repo, "src/loop.py", symbol="EventLoop.step"
            )
            self.assertNotEqual(fp_step_1, fp_step_3)

    def test_end_to_end_conditional_signing_email_match_and_stale_fix(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key, bob_key = _setup_signed_repo(Path(tmp))
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)
            ok_chk, _ = install_hooks(repo, check_only=True)
            self.assertTrue(ok_chk)

            # Initial source file (unsigned routine commit passes!)
            src = repo / "src" / "loop.py"
            src.parent.mkdir(parents=True)
            src.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 1\n\n"
                "    def helper(self):\n"
                "        return 2\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/loop.py")
            c0 = _git(repo, "commit", "-m", "chore: initial source")
            self.assertEqual(c0.returncode, 0, c0.stderr)

            # Prepare AIR YAML with Alice's approval bound to EventLoop.step
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            review = _load_sample()
            review["review"]["reviewer"] = {
                "name": "Alice Reviewer",
                "email": "alice@example.com",
            }
            # Keep only TECH-001 pointing at src/loop.py EventLoop.step
            dec0 = copy.deepcopy(review["decisions"][0])
            dec0["evidence"] = [
                {
                    "path": "src/loop.py",
                    "lines": "2-3",
                    "symbol": "EventLoop.step",
                    "kind": "source",
                    "summary": "Core step method.",
                }
            ]
            dec0["human_decision"]["approvals"] = [
                {
                    "id": "APP-ALICE-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T10:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            dec0["human_decision"]["comments"] = [
                {
                    "id": "CMT-ALICE-1",
                    "author": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "created_at": "2026-12-13T10:00:00Z",
                    "text": "Step logic approved by Alice.",
                }
            ]
            review["decisions"] = [dec0]
            review["uncertainty_register"] = []
            review["review_evolution"]["expansion_requests"] = []
            review["review_evolution"]["status"] = "completed"
            review["review"]["status"] = "approved"
            review["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-13T10:05:00Z",
                    "approved_version": "1.0",
                }
            ]
            review["refactoring_handover"]["ready_for_handover"] = True
            stamp_review_hashes(review, repo)
            review["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(review)
            )
            self.assertEqual(validate_review_data(review), [])

            yaml_path = air_dir / "air-review-v1.0-alice.yaml"
            yaml_path.write_text(
                yaml.safe_dump(review, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(yaml_path.relative_to(repo)))

            # 1) Unsigned commit with newly approved item -> post-commit rolls
            #    back HEAD via reset --soft HEAD~1!
            head_before = _git(repo, "rev-parse", "HEAD").stdout.strip()
            c_unsigned = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: unsigned approval"
            )
            head_after_unsigned = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertEqual(head_before, head_after_unsigned)
            self.assertIn("AIR APPROVAL SIGNATURE ERROR", c_unsigned.stderr)

            # 2) Signed with Bob's key while approval says alice@example.com ->
            #    rejected & rolled back!
            _git(repo, "config", "user.signingkey", str(bob_key))
            c_wrong_key = _git(
                repo, "commit", "-S", "-m", "docs: wrong signer approval"
            )
            self.assertEqual(
                head_before, _git(repo, "rev-parse", "HEAD").stdout.strip()
            )
            self.assertIn("does not match reviewer email", c_wrong_key.stderr)

            # 3) Signed with Alice's key -> passes post-commit & verify-range!
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_signed = _git(
                repo, "commit", "-S", "-m", "docs: signed approval by Alice"
            )
            self.assertEqual(c_signed.returncode, 0, c_signed.stderr)
            head_signed = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertNotEqual(head_before, head_signed)

            vr_out = io.StringIO()
            with redirect_stdout(vr_out):
                rc_vr = check_main(
                    [
                        "verify-range",
                        f"{head_before}..{head_signed}",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_vr, 0)

            # 4) Editing unrelated helper() in src/loop.py passes pre-commit
            #    unsigned because EventLoop.step symbol hash did not change!
            src.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 1\n\n"
                "    def helper(self):\n"
                "        return 99\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/loop.py")
            c_unrel = _git(
                repo, "commit", "--no-gpg-sign", "-m", "refactor: update helper"
            )
            self.assertEqual(c_unrel.returncode, 0, c_unrel.stderr)

            # 5) Editing approved EventLoop.step() -> pre-commit BLOCKS commit!
            src.write_text(
                "class EventLoop:\n"
                "    def step(self):\n"
                "        return 42\n\n"
                "    def helper(self):\n"
                "        return 99\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/loop.py")
            c_blocked = _git(
                repo, "commit", "--no-gpg-sign", "-m", "feat: modify step"
            )
            self.assertNotEqual(c_blocked.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_blocked.stderr)
            self.assertIn("verify_approvals.py fix", c_blocked.stderr)

            # 6) Running 'fix' invalidates approval & clears stale comments
            fix_out = io.StringIO()
            with redirect_stdout(fix_out):
                rc_fix = check_main(["fix", "--repo", str(repo)])
            self.assertEqual(rc_fix, 0)
            self.assertIn("INVALIDATED: 1", fix_out.getvalue())

            fixed = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed), [])
            self.assertEqual(fixed["review"]["status"], "in_progress")
            self.assertEqual(fixed["review"]["approvals"], [])
            self.assertEqual(
                fixed["decisions"][0]["lifecycle"]["review_status"],
                "needs_reapproval",
            )
            self.assertEqual(
                fixed["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                fixed["decisions"][0]["human_decision"]["approvals"], []
            )
            self.assertEqual(
                fixed["decisions"][0]["human_decision"]["comments"], []
            )

            # 7) Staging fixed YAML + code change commits cleanly UNSIGNED!
            _git(repo, "add", str(yaml_path.relative_to(repo)), "src/loop.py")
            c_after_fix = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "feat: modify step and invalidate stale approval",
            )
            self.assertEqual(c_after_fix.returncode, 0, c_after_fix.stderr)

    def test_cpp_walkthrough_invalidation_yaml_edit_and_verify_range_fail(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key, _ = _setup_signed_repo(Path(tmp))
            install_hooks(repo)

            cpp = repo / "src" / "loop.cpp"
            cpp.parent.mkdir(parents=True)
            cpp.write_text(
                "void EventLoop::step() {\n"
                "    g_stats.packets++;\n"
                "}\n\n"
                "void EventLoop::idle() {\n"
                "    return;\n"
                "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/loop.cpp")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add cpp").returncode, 0
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            rev = _load_sample()
            rev["decisions"] = [copy.deepcopy(rev["decisions"][0])]
            rev["decisions"][0]["evidence"] = [
                {
                    "path": "src/loop.cpp",
                    "lines": "5-7",
                    "symbol": "EventLoop::idle",
                    "kind": "source",
                    "summary": "C++ idle function.",
                }
            ]
            rev["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ] = {"name": "Alice Reviewer", "email": "alice@example.com"}
            rev["uncertainty_register"] = []
            rev["review_evolution"]["expansion_requests"] = [
                {
                    "id": "AIR-EXP-002",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "technology_stack",
                        "section": "build_tooling",
                        "question_id": "TECH-001",
                        "code_targets": [
                            {
                                "path": "src/loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "1-3",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "Walk through EventLoop::step",
                        "description": "Line-by-line review.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Annotate step."],
                    "created_at": "2026-12-13T10:00:00Z",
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
            rev["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-001",
                    "title": "EventLoop::step walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-002",
                    "summary": "Walkthrough of step.",
                    "targets": [
                        {
                            "path": "src/loop.cpp",
                            "symbol": "EventLoop::step",
                            "lines": "1-3",
                            "kind": "method",
                        }
                    ],
                    "related_decisions": ["TECH-001"],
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
                            "decided_at": "2026-12-13T10:10:00Z",
                            "approved_in_version": "1.0",
                        }
                    ],
                    "comments": [
                        {
                            "id": "CW-CMT-1",
                            "author": {
                                "name": "Alice Reviewer",
                                "email": "alice@example.com",
                            },
                            "created_at": "2026-12-13T10:10:00Z",
                            "text": "Walkthrough looks solid.",
                        }
                    ],
                    "annotations": [
                        {
                            "id": "ANN-1",
                            "path": "src/loop.cpp",
                            "symbol": "EventLoop::step",
                            "lines": "2-2",
                            "code": "g_stats.packets++;",
                            "explanation": "Mutates counter.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "ANN-APP-1",
                                    "reviewer": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-13T10:10:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                            "comments": [
                                {
                                    "id": "ANN-CMT-1",
                                    "author": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "created_at": "2026-12-13T10:10:00Z",
                                    "text": "Line 2 verified.",
                                }
                            ],
                        }
                    ],
                }
            ]
            stamp_review_hashes(rev, repo)
            self.assertEqual(validate_review_data(rev), [])

            ypath = air_dir / "air-review-v1.0.yaml"
            ypath.write_text(
                yaml.safe_dump(rev, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))

            # Commit without hooks to confirm verify-range catches an unsigned
            # approval commit in pre-push or CI!
            base_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertEqual(
                _git(
                    repo,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "docs: bypassed unsigned approval",
                ).returncode,
                0,
            )
            bad_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertNotEqual(bad_sha, base_sha)
            vr_err = io.StringIO()
            with redirect_stderr(vr_err):
                rc_bad = check_main(
                    [
                        "verify-range",
                        f"{base_sha}..{bad_sha}",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_bad, 1)
            self.assertIn("without a valid signature", vr_err.getvalue())

            # Replace with a properly signed commit by Alice
            _git(repo, "reset", "--soft", "HEAD~1")
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(
                    repo, "commit", "-S", "-m", "docs: signed walkthrough"
                ).returncode,
                0,
            )

            # Edit C++ EventLoop::step -> blocks commit & fix clears walkthrough
            # and annotation approvals + comments!
            cpp.write_text(
                "void EventLoop::step() {\n"
                "    g_stats.packets.fetch_add(1);\n"
                "}\n\n"
                "void EventLoop::idle() {\n"
                "    return;\n"
                "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/loop.cpp")
            c_blk = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: atomic counter"
            )
            self.assertNotEqual(c_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_blk.stderr)

            fix_out = io.StringIO()
            with redirect_stdout(fix_out):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            fixed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed), [])
            cw0 = fixed["code_walkthroughs"][0]
            self.assertEqual(
                cw0["lifecycle"]["review_status"], "needs_reapproval"
            )
            self.assertEqual(cw0["lifecycle"]["approval_status"], "pending")
            self.assertEqual(cw0["approvals"], [])
            self.assertEqual(cw0["comments"], [])
            self.assertEqual(
                cw0["annotations"][0]["approval_status"], "needs_reapproval"
            )
            self.assertEqual(cw0["annotations"][0]["approvals"], [])
            self.assertEqual(cw0["annotations"][0]["comments"], [])
            # Decision citing untouched EventLoop::idle remains approved!
            self.assertEqual(
                fixed["decisions"][0]["lifecycle"]["approval_status"],
                "approved",
            )

            # Also verify editing an approved YAML decision body triggers stale
            # approval blocking and fix invalidation.
            _git(repo, "add", str(ypath.relative_to(repo)))
            self.assertEqual(
                _git(
                    repo, "commit", "--no-gpg-sign", "-m", "fix: invalidate cw"
                ).returncode,
                0,
            )
            d0 = fixed["decisions"][0]
            d0["question"] = "Changed question text after approval?"
            ypath.write_text(
                yaml.safe_dump(fixed, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            c_yaml_blk = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: edit approved q"
            )
            self.assertNotEqual(c_yaml_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_yaml_blk.stderr)

            fix_yaml_out = io.StringIO()
            with redirect_stdout(fix_yaml_out):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            fixed2 = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed2), [])
            self.assertEqual(
                fixed2["decisions"][0]["lifecycle"]["review_status"],
                "needs_reapproval",
            )
            self.assertEqual(
                fixed2["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                fixed2["decisions"][0]["human_decision"]["approvals"], []
            )
            self.assertEqual(
                fixed2["decisions"][0]["human_decision"]["comments"], []
            )

    def test_merge_conflict_edge_cases_and_optional_sections(self) -> None:
        # 1) approved vs rejected decision conflict
        a_doc = _load_sample()
        b_doc = _load_sample()
        b_doc["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-REJ",
                "reviewer": {
                    "name": "Bob Reviewer",
                    "email": "bob@example.com",
                },
                "status": "rejected",
                "disposition": "accept_existing",
                "selected_option_id": "opt_cmake",
                "custom_solution": None,
                "decided_at": "2026-12-13T10:30:00Z",
                "approved_in_version": None,
            }
        ]
        b_doc["decisions"][0]["lifecycle"]["approval_status"] = "rejected"
        b_doc["decisions"][0]["lifecycle"]["approved_in_version"] = None
        _, conflicts = merge_review_documents([a_doc, b_doc])
        self.assertTrue(
            any("approved and rejected" in c for c in conflicts), conflicts
        )
        merged_rej, _ = merge_review_documents(
            [a_doc, b_doc], allow_conflicts=True
        )
        self.assertEqual(validate_review_data(merged_rej), [])
        self.assertEqual(
            merged_rej["decisions"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )

        # 2) walkthrough option conflict and annotation approved vs rejected
        cw_base = _load_sample()
        cw_base["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-009",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "high",
                "target": {
                    "domain": "technology_stack",
                    "section": "build_tooling",
                    "code_targets": [{"path": "src/a.py", "kind": "file"}],
                },
                "request": {
                    "title": "Drill down",
                    "description": "Inspect code.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["Annotate"],
                "created_at": "2026-12-13T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Added walkthrough.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        cw_base["code_walkthroughs"] = [
            {
                "id": "AIR-CW-009",
                "title": "A walkthrough",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-009",
                "summary": "Summary.",
                "targets": [{"path": "src/a.py", "kind": "file"}],
                "options": [
                    {
                        "id": "opt_a",
                        "label": "Option A",
                        "summary": "Keep A.",
                        "advantages": ["Simple"],
                        "disadvantages": ["None"],
                        "consequences": "None.",
                    },
                    {
                        "id": "opt_b",
                        "label": "Option B",
                        "summary": "Use B.",
                        "advantages": ["Fast"],
                        "disadvantages": ["Complex"],
                        "consequences": "Refactor.",
                    },
                ],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "CW-A",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "selected_option_id": "opt_a",
                        "decided_at": "2026-12-13T10:15:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
                "annotations": [
                    {
                        "id": "ANN-9",
                        "path": "src/a.py",
                        "lines": "1-2",
                        "code": "x = 1",
                        "explanation": "Assign x.",
                        "approval_status": "approved",
                        "approvals": [
                            {
                                "id": "ANN-A",
                                "reviewer": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "status": "approved",
                                "decided_at": "2026-12-13T10:15:00Z",
                                "approved_in_version": "1.0",
                            }
                        ],
                    }
                ],
            }
        ]
        cw_bob = copy.deepcopy(cw_base)
        cw_bob["code_walkthroughs"][0]["approvals"] = [
            {
                "id": "CW-B",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "approved",
                "selected_option_id": "opt_b",
                "decided_at": "2026-12-13T10:20:00Z",
                "approved_in_version": "1.0",
            }
        ]
        cw_bob["code_walkthroughs"][0]["annotations"][0]["approval_status"] = (
            "pending"
        )
        cw_bob["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-B",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "rejected",
                "decided_at": "2026-12-13T10:20:00Z",
                "approved_in_version": None,
            }
        ]
        _, cw_conflicts = merge_review_documents([cw_base, cw_bob])
        self.assertEqual(len(cw_conflicts), 2, cw_conflicts)
        cw_merged, _ = merge_review_documents(
            [cw_base, cw_bob], allow_conflicts=True
        )
        self.assertEqual(validate_review_data(cw_merged), [])
        self.assertEqual(
            cw_merged["code_walkthroughs"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )
        self.assertEqual(
            cw_merged["code_walkthroughs"][0]["annotations"][0][
                "approval_status"
            ],
            "needs_reapproval",
        )

        # 3) Frozen review merge conflict + omitted refactoring_handover
        f1 = _load_sample()
        f1.pop("refactoring_handover", None)
        f1["review"]["status"] = "frozen"
        f1["review_evolution"]["status"] = "frozen"
        f1["review_evolution"]["frozen_at"] = "2026-12-13T10:40:00Z"
        f1["review"]["integrity"]["content_sha256"] = compute_content_sha256(f1)
        f2 = copy.deepcopy(f1)
        alt_opt = f2["decisions"][0]["options"][1]["id"]
        f2["decisions"][0]["human_decision"]["disposition"] = "change_to_option"
        f2["decisions"][0]["human_decision"]["selected_option_id"] = alt_opt
        f2["decisions"][0]["human_decision"]["approvals"][0] = {
            "id": "APP-F2",
            "reviewer": {"name": "Bob", "email": "bob@example.com"},
            "status": "approved",
            "disposition": "change_to_option",
            "selected_option_id": alt_opt,
            "custom_solution": None,
            "decided_at": "2026-12-13T10:45:00Z",
            "approved_in_version": "1.0",
        }
        f2["review"]["integrity"]["content_sha256"] = compute_content_sha256(f2)
        f_merged, f_conflicts = merge_review_documents(
            [f1, f2], allow_conflicts=True
        )
        self.assertTrue(f_conflicts)
        self.assertEqual(f_merged["review"]["status"], "frozen")
        self.assertEqual(validate_review_data(f_merged), [])

    def test_merged_yaml_commit_git_branch_merge_and_tamper_detection(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, bob_key = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            # Verify install_hooks --check catches non-executable hooks
            pre_hook = repo / ".git" / "hooks" / "pre-commit"
            pre_hook.chmod(0o644)
            ok_chk, _ = install_hooks(repo, check_only=True)
            self.assertFalse(ok_chk)
            pre_hook.chmod(0o755)
            ok_chk2, _ = install_hooks(repo, check_only=True)
            self.assertTrue(ok_chk2)

            src = repo / "src"
            src.mkdir()
            (src / "app.py").write_text(
                "@staticmethod\ndef run():\n    return 1\n", encoding="utf-8"
            )
            (src / "loop.cpp").write_text(
                "void Other::step() {\n    return;\n}\n\n"
                "void EventLoop::step() {\n    int x = 1;\n}\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/app.py", "src/loop.cpp")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add sources").returncode, 0
            )

            # Verify Python decorator sensitivity and C++ qualified symbol match
            fp_py1 = compute_source_fingerprint(
                repo, "src/app.py", symbol="run"
            )
            fp_py2 = compute_source_fingerprint(
                repo,
                "src/app.py",
                symbol="run",
                source_text="def run():\n    return 1\n",
            )
            self.assertNotEqual(fp_py1, fp_py2)

            fp_cpp1 = compute_source_fingerprint(
                repo, "src/loop.cpp", symbol="EventLoop::step"
            )
            fp_cpp2 = compute_source_fingerprint(
                repo,
                "src/loop.cpp",
                symbol="EventLoop::step",
                source_text=(
                    "void Other::step() {\n    int changed = 9;\n}\n\n"
                    "void EventLoop::step() {\n    int x = 1;\n}\n"
                ),
            )
            self.assertEqual(fp_cpp1, fp_cpp2)

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)

            # Alice approves TECH-001 in alice.yaml (signed by Alice)
            alice_doc = _load_sample()
            alice_doc.pop("refactoring_handover", None)
            alice_doc["review"].pop("integrity", None)
            alice_doc["decisions"] = [copy.deepcopy(alice_doc["decisions"][0])]
            alice_doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/app.py",
                    "symbol": "run",
                    "kind": "source",
                    "summary": "App entry point.",
                }
            ]
            alice_doc["decisions"][0]["human_decision"]["approvals"] = [
                {
                    "id": "APP-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T09:45:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            alice_doc["uncertainty_register"] = []
            alice_doc["review_evolution"]["expansion_requests"] = []
            alice_path = air_dir / "alice.yaml"
            alice_path.write_text(
                yaml.safe_dump(alice_doc, sort_keys=False), encoding="utf-8"
            )
            # Also exercise fix --stamp-hashes when review.integrity is absent
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            _git(repo, "add", str(alice_path.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_alice = _git(repo, "commit", "-S", "-m", "docs: alice approval")
            self.assertEqual(c_alice.returncode, 0, c_alice.stderr)

            # Bob commits bob.yaml on a feature branch (signed by Bob)
            self.assertEqual(
                _git(repo, "checkout", "-b", "bob-review").returncode, 0
            )
            bob_doc = copy.deepcopy(
                yaml.safe_load(alice_path.read_text(encoding="utf-8"))
            )
            bob_doc["decisions"][0]["human_decision"]["approvals"] = [
                {
                    "id": "APP-1",
                    "reviewer": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T10:15:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            bob_doc["decisions"][0]["human_decision"]["comments"] = [
                {
                    "id": "CMT-B",
                    "author": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "created_at": "2026-12-13T10:16:00Z",
                    "text": "Bob concurs.",
                }
            ]
            stamp_review_hashes(bob_doc, repo)
            bob_path = air_dir / "bob.yaml"
            bob_path.write_text(
                yaml.safe_dump(bob_doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(bob_path.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(bob_key))
            c_bob = _git(repo, "commit", "-S", "-m", "docs: bob approval")
            self.assertEqual(c_bob.returncode, 0, c_bob.stderr)

            # Merge bob-review into main (no-ff merge commit) -> must pass!
            self.assertEqual(_git(repo, "checkout", "main").returncode, 0)
            c_mbranch = _git(
                repo,
                "merge",
                "--no-ff",
                "--no-gpg-sign",
                "bob-review",
                "-m",
                "merge: bob review branch",
            )
            self.assertEqual(c_mbranch.returncode, 0, c_mbranch.stderr)

            # Merge alice.yaml + bob.yaml -> air-review-v1.0.yaml and commit
            merged_path = air_dir / "air-review-v1.0.yaml"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    merge_main(
                        [
                            str(alice_path),
                            str(bob_path),
                            "-o",
                            str(merged_path),
                        ]
                    ),
                    0,
                )
            _git(repo, "add", str(merged_path.relative_to(repo)))
            head_pre_merge = _git(repo, "rev-parse", "HEAD").stdout.strip()
            c_merged = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "docs: commit merged alice+bob review",
            )
            self.assertEqual(c_merged.returncode, 0, c_merged.stderr)
            head_post_merge = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertNotEqual(head_pre_merge, head_post_merge)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(
                        [
                            "verify-range",
                            f"{head_pre_merge}..{head_post_merge}",
                            "--repo",
                            str(repo),
                        ]
                    ),
                    0,
                )

            # Forging a brand-new unapproved entry in merged file -> rejected!
            forged = yaml.safe_load(merged_path.read_text(encoding="utf-8"))
            forged["decisions"][0]["human_decision"]["approvals"].append(
                {
                    "id": "APP-FORGED",
                    "reviewer": {
                        "name": "Carol",
                        "email": "carol@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": compute_decision_sha256(
                        forged["decisions"][0]
                    ),
                }
            )
            merged_path.write_text(
                yaml.safe_dump(forged, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(merged_path.relative_to(repo)))
            c_forged = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: forged approval"
            )
            self.assertEqual(
                _git(repo, "rev-parse", "HEAD").stdout.strip(), head_post_merge
            )
            self.assertIn("AIR APPROVAL SIGNATURE ERROR", c_forged.stderr)

            # Restore merged_path and verify tampering additional_requirements
            # changes decision SHA-256 and blocks pre-commit!
            _git(
                repo,
                "checkout",
                "HEAD",
                "--",
                str(merged_path.relative_to(repo)),
            )
            tampered = yaml.safe_load(merged_path.read_text(encoding="utf-8"))
            tampered["decisions"][0]["human_decision"][
                "additional_requirements"
            ] = ["Silent tampered requirement"]
            merged_path.write_text(
                yaml.safe_dump(tampered, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(merged_path.relative_to(repo)))
            c_tamper = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: tamper outcome"
            )
            self.assertNotEqual(c_tamper.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_tamper.stderr)

            # Restore and verify git rm --cached <cited file> blocks pre-commit!
            _git(
                repo,
                "checkout",
                "HEAD",
                "--",
                str(merged_path.relative_to(repo)),
            )
            self.assertEqual(
                _git(repo, "rm", "--cached", "src/app.py").returncode, 0
            )
            self.assertTrue((repo / "src" / "app.py").is_file())
            c_rm = _git(
                repo, "commit", "--no-gpg-sign", "-m", "chore: untrack app.py"
            )
            self.assertNotEqual(c_rm.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_rm.stderr)
            _git(repo, "add", "src/app.py")

            # Verify unstamped annotation edit against HEAD blocks pre-commit!
            unstamped = yaml.safe_load(merged_path.read_text(encoding="utf-8"))
            unstamped["review_evolution"]["expansion_requests"] = [
                {
                    "id": "AIR-EXP-010",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "technology_stack",
                        "section": "build_tooling",
                        "code_targets": [
                            {"path": "src/app.py", "kind": "file"}
                        ],
                    },
                    "request": {
                        "title": "Inspect app",
                        "description": "Annotate app.py.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Annotate"],
                    "created_at": "2026-12-13T10:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Added.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            ]
            unstamped["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-010",
                    "title": "App walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-010",
                    "summary": "Summary.",
                    "targets": [{"path": "src/app.py", "kind": "file"}],
                    "annotations": [
                        {
                            "id": "ANN-10",
                            "path": "src/app.py",
                            "lines": "2-3",
                            "code": "def run(): return 1",
                            "explanation": "Original note.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "ANN-APP-10",
                                    "reviewer": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-13T10:50:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                        }
                    ],
                }
            ]
            merged_path.write_text(
                yaml.safe_dump(unstamped, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(merged_path.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(
                    repo, "commit", "-S", "-m", "docs: unstamped ann"
                ).returncode,
                0,
            )
            unstamped["code_walkthroughs"][0]["annotations"][0][
                "explanation"
            ] = "Edited note without reapproval."
            merged_path.write_text(
                yaml.safe_dump(unstamped, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(merged_path.relative_to(repo)))
            c_ann_blk = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: edit ann"
            )
            self.assertNotEqual(c_ann_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_ann_blk.stderr)

            # Verify reordering review.approvals[] does not flag new approvals,
            # while mutating an approval payload DOES flag a new approval.
            base_rev = _load_sample()
            base_rev["review"]["status"] = "approved"
            base_rev["review"]["approvals"] = [
                {
                    "reviewer": {"name": "Alice", "email": "alice@example.com"},
                    "approved_at": "2026-12-13T10:00:00Z",
                    "approved_version": "1.0",
                },
                {
                    "reviewer": {"name": "Bob", "email": "bob@example.com"},
                    "approved_at": "2026-12-13T10:05:00Z",
                    "approved_version": "1.0",
                },
            ]
            reordered = copy.deepcopy(base_rev)
            reordered["review"]["approvals"].reverse()
            self.assertEqual(
                find_new_approvals(base_rev, reordered, "r.yaml"), []
            )
            mutated = copy.deepcopy(base_rev)
            mutated["decisions"][0]["human_decision"]["approvals"][0][
                "selected_option_id"
            ] = "opt_make"
            self.assertEqual(
                len(find_new_approvals(base_rev, mutated, "r.yaml")), 1
            )

            # Verify install_hooks works in a Git worktree (.git is a file)
            wt_dir = root / "worktree"
            self.assertEqual(
                _git(
                    repo, "worktree", "add", str(wt_dir), "-b", "wt"
                ).returncode,
                0,
            )
            self.assertTrue((wt_dir / ".git").is_file())
            ok_wt, _ = install_hooks(wt_dir)
            self.assertTrue(ok_wt)
            ok_wt_chk, _ = install_hooks(wt_dir, check_only=True)
            self.assertTrue(ok_wt_chk)

    def test_fix_untouched_unstamped_root_commit_and_verify_range(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Unborn HEAD (initial commit): pre-commit must still validate!
            init_repo = root / "init_repo"
            init_repo.mkdir()
            _git(init_repo, "init", "-b", "main")
            _git(init_repo, "config", "user.name", "Dev")
            _git(init_repo, "config", "user.email", "dev@example.com")
            ok_i, _ = install_hooks(init_repo)
            self.assertTrue(ok_i)
            bad_dir = init_repo / "docs" / "70-validation" / "air"
            bad_dir.mkdir(parents=True)
            (bad_dir / "bad.yaml").write_text(
                "schema_version: '1.0.0'\nreview: {}\n", encoding="utf-8"
            )
            _git(init_repo, "add", "docs/70-validation/air/bad.yaml")
            c_bad_init = _git(
                init_repo, "commit", "--no-gpg-sign", "-m", "docs: invalid root"
            )
            self.assertNotEqual(c_bad_init.returncode, 0)
            self.assertIn("AIR VALIDATION ERROR", c_bad_init.stderr)

            # 2) Subdirectory YAML + untouched unstamped approval survives fix
            #    in an unsigned commit + verify-range catches content tampering
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "a.py").write_text(
                "def fa():\n    return 1\n", encoding="utf-8"
            )
            (src / "b.py").write_text(
                "def fb():\n    return 2\n", encoding="utf-8"
            )
            _git(repo, "add", "src/a.py", "src/b.py")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add a and b").returncode, 0
            )

            sub_dir = repo / "docs" / "70-validation" / "air" / "team-a"
            sub_dir.mkdir(parents=True)
            doc = _load_sample()
            doc["decisions"] = [
                copy.deepcopy(doc["decisions"][0]),
                copy.deepcopy(doc["decisions"][1]),
            ]
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/a.py",
                    "symbol": "fa",
                    "kind": "source",
                    "summary": "Function fa.",
                }
            ]
            doc["decisions"][1]["evidence"] = [
                {
                    "path": "src/b.py",
                    "symbol": "fb",
                    "kind": "source",
                    "summary": "Function fb.",
                }
            ]
            for d in doc["decisions"]:
                d["relationships"]["depends_on"] = []
                d["relationships"]["impacts"] = []
                d["relationships"]["related_decisions"] = []
                d["human_decision"]["approvals"][0]["reviewer"] = {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                }
                d["human_decision"]["approvals"][0].pop("item_sha256", None)
            doc["uncertainty_register"] = []
            doc["review_evolution"]["expansion_requests"] = []
            self.assertEqual(validate_review_data(doc), [])

            sub_yaml = sub_dir / "review.yaml"
            sub_yaml.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(sub_yaml.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(repo, "commit", "-S", "-m", "docs: unstamped").returncode,
                0,
            )

            # Change src/a.py (only decisions[0]); decisions[1] stays untouched
            (src / "a.py").write_text(
                "def fa():\n    return 99\n", encoding="utf-8"
            )
            _git(repo, "add", "src/a.py")
            c_blk = _git(repo, "commit", "--no-gpg-sign", "-m", "fix: fa")
            self.assertNotEqual(c_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_blk.stderr)

            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            after_fix = yaml.safe_load(sub_yaml.read_text(encoding="utf-8"))
            self.assertEqual(
                after_fix["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                after_fix["decisions"][1]["lifecycle"]["approval_status"],
                "approved",
            )
            # Untouched unstamped approval must NOT gain item_sha256!
            self.assertNotIn(
                "item_sha256",
                after_fix["decisions"][1]["human_decision"]["approvals"][0],
            )
            _git(repo, "add", str(sub_yaml.relative_to(repo)))
            head_before_fix = _git(repo, "rev-parse", "HEAD").stdout.strip()
            c_fix = _git(repo, "commit", "--no-gpg-sign", "-m", "fix: fa+air")
            self.assertEqual(c_fix.returncode, 0, c_fix.stderr)
            head_after_fix = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertNotEqual(head_before_fix, head_after_fix)

            # Bypass hooks to tamper untouched approved decision's question ->
            # verify-range MUST catch it even without item_sha256!
            after_fix["decisions"][1]["question"] = "Tampered question text?"
            sub_yaml.write_text(
                yaml.safe_dump(after_fix, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(sub_yaml.relative_to(repo)))
            self.assertEqual(
                _git(
                    repo,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "docs: tampered without hooks",
                ).returncode,
                0,
            )
            tamper_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            vr_err = io.StringIO()
            with redirect_stderr(vr_err):
                rc_vr = check_main(
                    [
                        "verify-range",
                        f"{head_after_fix}..{tamper_sha}",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_vr, 1)
            self.assertIn("without a valid signature", vr_err.getvalue())

    def test_merge_cross_version_approved_and_superseded_preservation(
        self,
    ) -> None:
        # 1) Cross-version approved merge (v1.1 + v1.0) filters review.approvals
        v10 = _load_sample()
        v10["review_evolution"]["status"] = "idle"
        v10["review_evolution"]["expansion_requests"] = []
        v10["review"]["status"] = "approved"
        v10["review"]["approvals"] = [
            {
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "approved_at": "2026-12-13T10:30:00Z",
                "approved_version": "1.0",
            }
        ]
        v10["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            v10
        )

        v11 = copy.deepcopy(v10)
        v11["review"]["version"] = "1.1"
        v11["review"]["updated_at"] = "2026-12-13T11:30:00Z"
        v11["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Version 1.1 update.",
            }
        )
        v11["review"]["approvals"] = [
            {
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "approved_at": "2026-12-13T11:30:00Z",
                "approved_version": "1.1",
            }
        ]
        v11["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            v11
        )
        merged_v, conflicts_v = merge_review_documents([v10, v11])
        self.assertEqual(conflicts_v, [])
        self.assertEqual(validate_review_data(merged_v), [])
        self.assertEqual(
            [a["approved_version"] for a in merged_v["review"]["approvals"]],
            ["1.1"],
        )

        # 2) Superseded decision & walkthrough with historical approvals stay
        #    superseded across merges
        s1 = _load_sample()
        s1["decisions"][0]["lifecycle"]["review_status"] = "superseded"
        s1["decisions"][0]["lifecycle"]["approval_status"] = "superseded"
        s1["decisions"][0]["lifecycle"]["approved_in_version"] = None
        s1["decisions"][0]["lifecycle"]["superseded_by"] = s1["decisions"][1][
            "id"
        ]
        s1["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-012",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "high",
                "target": {
                    "domain": "technology_stack",
                    "section": "build_tooling",
                    "code_targets": [{"path": "src/a.py", "kind": "file"}],
                },
                "request": {
                    "title": "Drill down",
                    "description": "Inspect code.",
                    "drill_down_mode": "function_overview",
                },
                "requested_actions": ["Summarize"],
                "created_at": "2026-12-13T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Added.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        s1["code_walkthroughs"] = [
            {
                "id": "AIR-CW-012",
                "title": "Superseded walkthrough",
                "mode": "function_overview",
                "expansion_request_id": "AIR-EXP-012",
                "summary": "Superseded.",
                "targets": [{"path": "src/a.py", "kind": "file"}],
                "lifecycle": {
                    "review_status": "superseded",
                    "approval_status": "superseded",
                    "approved_in_version": None,
                },
                "approvals": [
                    {
                        "id": "CW-HIST-1",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T10:15:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
            }
        ]
        s2 = copy.deepcopy(s1)
        s2["decisions"][0]["human_decision"]["comments"] = [
            {
                "id": "CMT-SUP",
                "author": {"name": "Bob", "email": "bob@example.com"},
                "created_at": "2026-12-13T10:25:00Z",
                "text": "Noted supersession.",
            }
        ]
        merged_s, conflicts_s = merge_review_documents([s1, s2])
        self.assertEqual(conflicts_s, [])
        self.assertEqual(validate_review_data(merged_s), [])
        self.assertEqual(
            merged_s["decisions"][0]["lifecycle"]["review_status"], "superseded"
        )
        self.assertEqual(
            merged_s["decisions"][0]["lifecycle"]["superseded_by"],
            s1["decisions"][1]["id"],
        )
        self.assertEqual(
            merged_s["code_walkthroughs"][0]["lifecycle"]["review_status"],
            "superseded",
        )

    def test_malformed_yaml_line_range_review_tamper_and_staged_fix(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "cfg.txt").write_text(
                "line1=header\nline2=alpha\nline3=beta\nline4=footer\n",
                encoding="utf-8",
            )
            (src / "extra.py").write_text(
                "def extra():\n    return 42\n", encoding="utf-8"
            )
            _git(repo, "add", "src/cfg.txt", "src/extra.py")
            self.assertEqual(
                _git(
                    repo, "commit", "-m", "chore: add cfg and extra"
                ).returncode,
                0,
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)

            # 1) Syntax-broken, non-mapping, empty, and partial-decision YAML
            #    must return exit 1 cleanly (no traceback) including --json!
            for label, bad_text in (
                ("syntax", "review: [unclosed\n"),
                ("nonmap", "- just\n- a\n- list\n"),
                ("empty", "   \n"),
                ("partial", "schema_version: '1.0.0'\ndecisions:\n  - id: X\n"),
            ):
                bad_file = air_dir / f"{label}.yaml"
                bad_file.write_text(bad_text, encoding="utf-8")
                _git(repo, "add", str(bad_file.relative_to(repo)))
                out_json = io.StringIO()
                with redirect_stdout(out_json):
                    rc = check_main(
                        ["pre-commit", "--repo", str(repo), "--json"]
                    )
                self.assertEqual(rc, 1, label)
                payload = json.loads(out_json.getvalue())
                self.assertFalse(payload["ok"])
                self.assertTrue(payload["validation_errors"], label)
                _git(
                    repo, "reset", "HEAD", "--", str(bad_file.relative_to(repo))
                )
                bad_file.unlink()

            # 2) Falsifiable line-range fingerprinting (symbol=None) + fix
            #    --stamp-hashes + git rm --cached fix + review-level tamper
            doc = _load_sample()
            doc["review_evolution"]["status"] = "idle"
            doc["review_evolution"]["expansion_requests"] = []
            doc["uncertainty_register"] = []
            doc["decisions"] = [
                copy.deepcopy(doc["decisions"][0]),
                copy.deepcopy(doc["decisions"][1]),
            ]
            for d in doc["decisions"]:
                d["relationships"]["depends_on"] = []
                d["relationships"]["impacts"] = []
                d["relationships"]["related_decisions"] = []
                d["human_decision"]["approvals"][0]["reviewer"] = {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                }
                d["human_decision"]["approvals"][0].pop("item_sha256", None)
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/cfg.txt",
                    "lines": "2-3",
                    "symbol": None,
                    "kind": "config",
                    "summary": "Lines 2-3 only.",
                }
            ]
            doc["decisions"][1]["evidence"] = [
                {
                    "path": "src/extra.py",
                    "symbol": "extra",
                    "kind": "source",
                    "summary": "Extra helper.",
                }
            ]
            doc["review"]["status"] = "approved"
            doc["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-13T10:30:00Z",
                    "approved_version": "1.0",
                    "approval_note": "Initial sign-off.",
                }
            ]
            doc["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(doc)
            )
            self.assertEqual(validate_review_data(doc), [])

            ypath = air_dir / "review.yaml"
            ypath.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(repo, "commit", "-S", "-m", "docs: approved").returncode,
                0,
            )

            # Out-of-range edit (line 1) preserves line-range hash and passes!
            fp_before = compute_source_fingerprint(
                repo, "src/cfg.txt", lines="2-3", symbol=None
            )
            (src / "cfg.txt").write_text(
                "line1=UPDATED\nline2=alpha\nline3=beta\nline4=footer\n",
                encoding="utf-8",
            )
            fp_out = compute_source_fingerprint(
                repo, "src/cfg.txt", lines="2-3", symbol=None
            )
            self.assertEqual(fp_before, fp_out)
            _git(repo, "add", "src/cfg.txt")
            self.assertEqual(
                _git(
                    repo, "commit", "--no-gpg-sign", "-m", "chore: edit line 1"
                ).returncode,
                0,
            )

            # Review-level tamper (project.commit_ref) -> pre-commit blocks!
            rev_tamp = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            rev_tamp["project"]["commit_ref"] = "deadbeef1234"
            rev_tamp["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(rev_tamp)
            )
            ypath.write_text(
                yaml.safe_dump(rev_tamp, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            c_rt = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: tamper commit_ref"
            )
            self.assertNotEqual(c_rt.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_rt.stderr)
            self.assertIn(
                str((ROOT / "tools" / "air" / "verify_approvals.py").resolve()),
                c_rt.stderr,
            )
            # Also confirm bypassing pre-commit fails verify-range!
            pre_rt_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertEqual(
                _git(
                    repo,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "docs: bypass review tamper",
                ).returncode,
                0,
            )
            rt_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            with redirect_stderr(io.StringIO()):
                self.assertEqual(
                    check_main(
                        [
                            "verify-range",
                            f"{pre_rt_sha}..{rt_sha}",
                            "--repo",
                            str(repo),
                        ]
                    ),
                    1,
                )
            _git(repo, "reset", "--hard", pre_rt_sha)

            # In-range edit (line 2) changes hash -> pre-commit blocks; fix
            # --stamp-hashes invalidates decisions[0] AND stamps decisions[1]!
            (src / "cfg.txt").write_text(
                "line1=UPDATED\nline2=CHANGED\nline3=beta\nline4=footer\n",
                encoding="utf-8",
            )
            fp_in = compute_source_fingerprint(
                repo, "src/cfg.txt", lines="2-3", symbol=None
            )
            self.assertNotEqual(fp_before, fp_in)
            _git(repo, "add", "src/cfg.txt")
            c_in = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: edit line 2"
            )
            self.assertNotEqual(c_in.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_in.stderr)

            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            stamped = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(
                stamped["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                stamped["decisions"][1]["lifecycle"]["approval_status"],
                "approved",
            )
            self.assertIn(
                "item_sha256",
                stamped["decisions"][1]["human_decision"]["approvals"][0],
            )
            # Re-sign since Alice's approval gained item_sha256 via --stamp
            _git(repo, "add", str(ypath.relative_to(repo)))
            self.assertEqual(
                _git(
                    repo, "commit", "-S", "-m", "fix: line 2+stamp"
                ).returncode,
                0,
            )

            # git rm --cached src/extra.py -> pre-commit blocks -> fix unblocks!
            self.assertEqual(
                _git(repo, "rm", "--cached", "src/extra.py").returncode, 0
            )
            self.assertTrue((repo / "src" / "extra.py").is_file())
            c_rm_blk = _git(
                repo, "commit", "--no-gpg-sign", "-m", "chore: untrack extra"
            )
            self.assertNotEqual(c_rm_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_rm_blk.stderr)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            _git(repo, "add", str(ypath.relative_to(repo)))
            c_rm_ok = _git(
                repo, "commit", "--no-gpg-sign", "-m", "chore: untrack+fix"
            )
            self.assertEqual(c_rm_ok.returncode, 0, c_rm_ok.stderr)

    def test_content_sha_tamper_untracked_yaml_and_merge_content_conflicts(
        self,
    ) -> None:
        # 1) Merge rejects differing additional_requirements or walkthrough/
        #    annotation content on approved items
        m1 = _load_sample()
        m2 = copy.deepcopy(m1)
        m1["decisions"][0]["human_decision"]["additional_requirements"] = [
            "Req A"
        ]
        m2["decisions"][0]["human_decision"]["additional_requirements"] = [
            "Req B"
        ]
        m2["decisions"][0]["human_decision"]["approvals"][0] = {
            "id": "APP-M2",
            "reviewer": {"name": "Bob", "email": "bob@example.com"},
            "status": "approved",
            "disposition": "accept_existing",
            "selected_option_id": "opt_cmake",
            "custom_solution": None,
            "decided_at": "2026-12-13T10:40:00Z",
            "approved_in_version": "1.0",
        }
        _, req_conflicts = merge_review_documents([m1, m2])
        self.assertTrue(
            any("additional_requirements" in c for c in req_conflicts),
            req_conflicts,
        )
        m_res, _ = merge_review_documents([m1, m2], allow_conflicts=True)
        self.assertEqual(validate_review_data(m_res), [])
        self.assertEqual(
            m_res["decisions"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )
        for app in m_res["decisions"][0]["human_decision"]["approvals"]:
            self.assertEqual(app["status"], "pending")
            self.assertNotIn("item_sha256", app)

        # Walkthrough and annotation technical content conflict during merge
        w1 = _load_sample()
        w1["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-020",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "high",
                "target": {
                    "domain": "technology_stack",
                    "section": "build_tooling",
                    "code_targets": [{"path": "src/w.py", "kind": "file"}],
                },
                "request": {
                    "title": "Drill down",
                    "description": "Inspect w.py.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["Annotate"],
                "created_at": "2026-12-13T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Added.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        w1["code_walkthroughs"] = [
            {
                "id": "AIR-CW-020",
                "title": "Walkthrough W",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-020",
                "summary": "Summary A.",
                "targets": [{"path": "src/w.py", "kind": "file"}],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "CW-W1",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T10:15:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
                "annotations": [
                    {
                        "id": "ANN-W1",
                        "path": "src/w.py",
                        "lines": "1-1",
                        "code": "x = 1",
                        "explanation": "Note A.",
                        "approval_status": "approved",
                        "approvals": [
                            {
                                "id": "ANN-WA",
                                "reviewer": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "status": "approved",
                                "decided_at": "2026-12-13T10:15:00Z",
                                "approved_in_version": "1.0",
                            }
                        ],
                    }
                ],
            }
        ]
        w2 = copy.deepcopy(w1)
        w2["code_walkthroughs"][0]["summary"] = "Summary B."
        w2["code_walkthroughs"][0]["annotations"][0]["explanation"] = "Note B."
        _, w_conflicts = merge_review_documents([w1, w2])
        self.assertEqual(len(w_conflicts), 2, w_conflicts)
        w_res, _ = merge_review_documents([w1, w2], allow_conflicts=True)
        self.assertEqual(validate_review_data(w_res), [])
        self.assertEqual(
            w_res["code_walkthroughs"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )
        self.assertEqual(
            w_res["code_walkthroughs"][0]["annotations"][0]["approval_status"],
            "needs_reapproval",
        )

        # 2) Rewriting evidence.content_sha256 after source edit cannot bypass
        #    pre-commit or verify-range; untracked malformed YAML does not crash
        #    unrelated commits or fix; --stamp-hashes reseals existing seal.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "mod.py").write_text(
                "def calc():\n    return 1\n", encoding="utf-8"
            )
            (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
            _git(repo, "add", "src/mod.py", "README.md")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: init").returncode, 0
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            doc = _load_sample()
            doc["review_evolution"]["status"] = "idle"
            doc["review_evolution"]["expansion_requests"] = []
            doc["uncertainty_register"] = []
            doc["decisions"] = [copy.deepcopy(doc["decisions"][0])]
            doc["decisions"][0]["relationships"]["depends_on"] = []
            doc["decisions"][0]["relationships"]["impacts"] = []
            doc["decisions"][0]["relationships"]["related_decisions"] = []
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/mod.py",
                    "symbol": "calc",
                    "kind": "source",
                    "summary": "Calc helper.",
                }
            ]
            doc["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ] = {"name": "Alice Reviewer", "email": "alice@example.com"}
            stamp_review_hashes(doc, repo)
            # Keep non-null integrity seal on in_progress review to test reseal
            doc["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(doc)
            )
            self.assertEqual(validate_review_data(doc), [])

            ypath = air_dir / "review.yaml"
            ypath.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(repo, "commit", "-S", "-m", "docs: signed mod").returncode,
                0,
            )

            # Untracked malformed YAML in air_dir must not crash/block commits!
            untracked = air_dir / "scratch-broken.yaml"
            untracked.write_text(
                "schema_version: '1.0.0'\ndecisions:\n  - id: BROKEN\n",
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# Demo v2\n", encoding="utf-8")
            _git(repo, "add", "README.md")
            c_unrel = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: readme"
            )
            self.assertEqual(c_unrel.returncode, 0, c_unrel.stderr)

            # fix --stamp-hashes skips invalid untracked YAML and reseals valid
            # in_progress review with non-null content_sha256!
            err_fix = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err_fix):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            self.assertIn("SKIPPED INVALID AIR YAML", err_fix.getvalue())
            resealed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(resealed), [])
            untracked.unlink()

            # Modify src/mod.py AND forge new evidence.content_sha256 without
            # re-signing -> pre-commit blocks AND verify-range catches bypass!
            (src / "mod.py").write_text(
                "def calc():\n    return 999\n", encoding="utf-8"
            )
            new_fp = compute_source_fingerprint(
                repo, "src/mod.py", symbol="calc"
            )
            forged = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            forged["decisions"][0]["evidence"][0]["content_sha256"] = new_fp
            forged["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(forged)
            )
            ypath.write_text(
                yaml.safe_dump(forged, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", "src/mod.py", str(ypath.relative_to(repo)))
            c_bypass = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: forge sha"
            )
            self.assertNotEqual(c_bypass.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_bypass.stderr)

            base_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            self.assertEqual(
                _git(
                    repo,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "fix: bypassed forged sha",
                ).returncode,
                0,
            )
            bad_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            with redirect_stderr(io.StringIO()):
                self.assertEqual(
                    check_main(
                        [
                            "verify-range",
                            f"{base_sha}..{bad_sha}",
                            "--repo",
                            str(repo),
                        ]
                    ),
                    1,
                )

    def test_sealed_yaml_edit_fix_and_installed_pre_push_hook_and_clis(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) install_target_hooks CLI + non-Git error path + invalid
            #    verify-range exit code 2
            non_git = root / "not_a_repo"
            non_git.mkdir()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(install_main([str(non_git)]), 1)

            repo, alice_key, _ = _setup_signed_repo(root)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(install_main([str(repo)]), 0)
                self.assertEqual(install_main([str(repo), "--check"]), 0)

            src = repo / "src"
            src.mkdir()
            (src / "svc.py").write_text(
                "def handle():\n    return 'ok'\n", encoding="utf-8"
            )
            _git(repo, "add", "src/svc.py")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add svc").returncode, 0
            )
            with redirect_stderr(io.StringIO()):
                self.assertEqual(
                    check_main(
                        [
                            "verify-range",
                            "nonexistent_ref_xyz..HEAD",
                            "--repo",
                            str(repo),
                        ]
                    ),
                    2,
                )

            # 2) Create a sealed approved review with outdated content_sha256,
            #    run fix --stamp-hashes -> stamps & reseals validly!
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            doc = _load_sample()
            doc["review_evolution"]["status"] = "idle"
            doc["review_evolution"]["expansion_requests"] = []
            doc["uncertainty_register"] = []
            doc["decisions"] = [copy.deepcopy(doc["decisions"][0])]
            doc["decisions"][0]["relationships"]["depends_on"] = []
            doc["decisions"][0]["relationships"]["impacts"] = []
            doc["decisions"][0]["relationships"]["related_decisions"] = []
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/svc.py",
                    "symbol": "handle",
                    "kind": "source",
                    "summary": "Service handler.",
                }
            ]
            doc["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ] = {"name": "Alice Reviewer", "email": "alice@example.com"}
            doc["review"]["status"] = "approved"
            doc["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-13T10:30:00Z",
                    "approved_version": "1.0",
                }
            ]
            # Deliberately outdated seal before fix --stamp-hashes
            doc["review"]["integrity"]["content_sha256"] = "0" * 64
            ypath = air_dir / "approved.yaml"
            ypath.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            sealed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(sealed), [])
            self.assertIn(
                "item_sha256",
                sealed["decisions"][0]["human_decision"]["approvals"][0],
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_signed = _git(repo, "commit", "-S", "-m", "docs: signed review")
            self.assertEqual(c_signed.returncode, 0, c_signed.stderr)

            # 3) Edit a decision inside the sealed approved YAML WITHOUT
            #    recomputing content_sha256 -> pre-commit MUST report STALE AIR
            #    APPROVAL, and fix MUST invalidate & clear seal so unsigned
            #    commit succeeds!
            edited = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            edited["decisions"][0]["question"] = "Edited sealed question?"
            ypath.write_text(
                yaml.safe_dump(edited, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            c_sealed_blk = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: edit sealed"
            )
            self.assertNotEqual(c_sealed_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_sealed_blk.stderr)
            self.assertIn("verify_approvals.py fix", c_sealed_blk.stderr)

            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            fixed_sealed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed_sealed), [])
            self.assertEqual(fixed_sealed["review"]["status"], "in_progress")
            self.assertEqual(fixed_sealed["review"]["approvals"], [])
            self.assertEqual(
                fixed_sealed["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            c_fixed_ok = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: invalidated"
            )
            self.assertEqual(c_fixed_ok.returncode, 0, c_fixed_ok.stderr)

            # 4) Real-Git pre-push hook against a bare remote repository:
            #    - new branch push (remote_sha == ZERO) with signed approval
            #    - update push (remote_sha..local_sha) with unsigned approval
            #    - delete remote branch push (local_sha == ZERO)
            remote = root / "remote.git"
            remote.mkdir()
            self.assertEqual(_git(remote, "init", "--bare").returncode, 0)
            self.assertEqual(
                _git(repo, "remote", "add", "origin", str(remote)).returncode,
                0,
            )
            p_new = _git(repo, "push", "-u", "origin", "main")
            self.assertEqual(p_new.returncode, 0, p_new.stderr)

            self.assertEqual(
                _git(repo, "checkout", "-b", "unsigned-push").returncode, 0
            )
            # Push branch cleanly first so remote_sha != ZERO on next push
            self.assertEqual(
                _git(repo, "push", "-u", "origin", "unsigned-push").returncode,
                0,
            )
            # Add an unsigned approval commit bypassing local commit hooks
            unapp = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            unapp["decisions"][0]["human_decision"]["disposition"] = (
                "accept_existing"
            )
            unapp["decisions"][0]["human_decision"]["selected_option_id"] = (
                "opt_cmake"
            )
            unapp["decisions"][0]["human_decision"]["approvals"] = [
                {
                    "id": "APP-PUSH-BAD",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T12:00:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            unapp["decisions"][0]["lifecycle"]["review_status"] = "reviewed"
            unapp["decisions"][0]["lifecycle"]["approval_status"] = "approved"
            unapp["decisions"][0]["lifecycle"]["approved_in_version"] = "1.0"
            ypath.write_text(
                yaml.safe_dump(unapp, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            self.assertEqual(
                _git(
                    repo,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "docs: unsigned approval for pre-push",
                ).returncode,
                0,
            )
            p_bad = _git(repo, "push", "origin", "unsigned-push")
            self.assertNotEqual(p_bad.returncode, 0)
            self.assertIn("AIR APPROVAL SIGNATURE ERROR", p_bad.stderr)

            # Deleting remote branch (local_sha == ZERO) passes pre-push hook!
            self.assertEqual(_git(repo, "checkout", "main").returncode, 0)
            p_del = _git(repo, "push", "origin", "--delete", "unsigned-push")
            self.assertEqual(p_del.returncode, 0, p_del.stderr)

    def test_unsealed_fix_unstaged_yaml_delete_and_3way_disposition_merges(
        self,
    ) -> None:
        # 1) 3-way merge [alice, bob, carol] with allow_conflicts=True must keep
        #    decision, walkthrough, and annotation at needs_reapproval!
        a_doc = _load_sample()
        a_doc["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-030",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "high",
                "target": {
                    "domain": "technology_stack",
                    "section": "build_tooling",
                    "code_targets": [{"path": "src/t.py", "kind": "file"}],
                },
                "request": {
                    "title": "Drill down",
                    "description": "Inspect t.py.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["Annotate"],
                "created_at": "2026-12-13T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Added.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        a_doc["code_walkthroughs"] = [
            {
                "id": "AIR-CW-030",
                "title": "Walkthrough T",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-030",
                "summary": "Summary.",
                "targets": [{"path": "src/t.py", "kind": "file"}],
                "options": [
                    {
                        "id": "opt_x",
                        "label": "X",
                        "summary": "X.",
                        "advantages": ["A"],
                        "disadvantages": ["B"],
                        "consequences": "C.",
                    },
                    {
                        "id": "opt_y",
                        "label": "Y",
                        "summary": "Y.",
                        "advantages": ["A"],
                        "disadvantages": ["B"],
                        "consequences": "C.",
                    },
                ],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "CW-A3",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "selected_option_id": "opt_x",
                        "decided_at": "2026-12-13T10:10:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
                "annotations": [
                    {
                        "id": "ANN-30",
                        "path": "src/t.py",
                        "lines": "1-1",
                        "code": "t = 1",
                        "explanation": "Set t.",
                        "approval_status": "approved",
                        "approvals": [
                            {
                                "id": "ANN-A3",
                                "reviewer": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "status": "approved",
                                "selected_option_id": "opt_x",
                                "decided_at": "2026-12-13T10:10:00Z",
                                "approved_in_version": "1.0",
                            }
                        ],
                    }
                ],
            }
        ]
        alt_opt = a_doc["decisions"][0]["options"][1]["id"]
        b_doc = copy.deepcopy(a_doc)
        b_doc["review"]["updated_at"] = "2026-12-13T10:20:00Z"
        b_doc["decisions"][0]["human_decision"]["disposition"] = (
            "change_to_option"
        )
        b_doc["decisions"][0]["human_decision"]["selected_option_id"] = alt_opt
        b_doc["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-B3",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "approved",
                "disposition": "change_to_option",
                "selected_option_id": alt_opt,
                "custom_solution": None,
                "decided_at": "2026-12-13T10:20:00Z",
                "approved_in_version": "1.0",
            }
        ]
        b_doc["code_walkthroughs"][0]["approvals"] = [
            {
                "id": "CW-B3",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "approved",
                "selected_option_id": "opt_y",
                "decided_at": "2026-12-13T10:20:00Z",
                "approved_in_version": "1.0",
            }
        ]
        b_doc["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-B3",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "approved",
                "selected_option_id": "opt_y",
                "decided_at": "2026-12-13T10:20:00Z",
                "approved_in_version": "1.0",
            }
        ]
        c_doc = copy.deepcopy(a_doc)
        c_doc["review"]["updated_at"] = "2026-12-13T10:05:00Z"
        c_doc["decisions"][0]["human_decision"]["approvals"][0] = {
            "id": "APP-C3",
            "reviewer": {"name": "Carol", "email": "carol@example.com"},
            "status": "approved",
            "disposition": "accept_existing",
            "selected_option_id": "opt_cmake",
            "custom_solution": None,
            "decided_at": "2026-12-13T10:05:00Z",
            "approved_in_version": "1.0",
        }
        c_doc["code_walkthroughs"][0]["approvals"][0] = {
            "id": "CW-C3",
            "reviewer": {"name": "Carol", "email": "carol@example.com"},
            "status": "approved",
            "selected_option_id": "opt_x",
            "decided_at": "2026-12-13T10:05:00Z",
            "approved_in_version": "1.0",
        }
        c_doc["code_walkthroughs"][0]["annotations"][0]["approvals"][0] = {
            "id": "ANN-C3",
            "reviewer": {"name": "Carol", "email": "carol@example.com"},
            "status": "approved",
            "selected_option_id": "opt_x",
            "decided_at": "2026-12-13T10:05:00Z",
            "approved_in_version": "1.0",
        }
        m3, c3 = merge_review_documents(
            [a_doc, b_doc, c_doc], allow_conflicts=True
        )
        self.assertTrue(c3)
        self.assertEqual(validate_review_data(m3), [])
        self.assertEqual(
            m3["decisions"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )
        self.assertEqual(
            m3["decisions"][0]["lifecycle"]["approval_status"], "pending"
        )
        self.assertEqual(
            m3["code_walkthroughs"][0]["lifecycle"]["review_status"],
            "needs_reapproval",
        )
        self.assertEqual(
            m3["code_walkthroughs"][0]["lifecycle"]["approval_status"],
            "pending",
        )
        self.assertEqual(
            m3["code_walkthroughs"][0]["annotations"][0]["approval_status"],
            "needs_reapproval",
        )

        # 2) defer vs approved, requires_investigation vs approved, and defer vs
        #    requires_investigation must all report conflicts!
        defer_doc = _load_sample()
        defer_doc["decisions"][0]["human_decision"]["disposition"] = "defer"
        defer_doc["decisions"][0]["human_decision"]["selected_option_id"] = None
        defer_doc["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-DEF",
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "status": "deferred",
                "disposition": "defer",
                "selected_option_id": None,
                "custom_solution": None,
                "decided_at": "2026-12-13T10:25:00Z",
                "approved_in_version": None,
            }
        ]
        defer_doc["decisions"][0]["lifecycle"]["review_status"] = "reviewed"
        defer_doc["decisions"][0]["lifecycle"]["approval_status"] = "deferred"
        defer_doc["decisions"][0]["lifecycle"]["approved_in_version"] = None

        inv_doc = _load_sample()
        inv_doc["decisions"][0]["human_decision"]["disposition"] = (
            "requires_investigation"
        )
        inv_doc["decisions"][0]["human_decision"]["selected_option_id"] = None
        inv_doc["decisions"][0]["human_decision"]["approvals"] = []
        inv_doc["decisions"][0]["lifecycle"]["review_status"] = (
            "needs_investigation"
        )
        inv_doc["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        inv_doc["decisions"][0]["lifecycle"]["approved_in_version"] = None

        app_doc = _load_sample()
        for pair_name, d_a, d_b in (
            ("defer_vs_approved", defer_doc, app_doc),
            ("inv_vs_approved", inv_doc, app_doc),
            ("defer_vs_inv", defer_doc, inv_doc),
        ):
            _, pair_conf = merge_review_documents([d_a, d_b])
            self.assertTrue(pair_conf, pair_name)
            pair_merged, _ = merge_review_documents(
                [d_a, d_b], allow_conflicts=True
            )
            self.assertEqual(validate_review_data(pair_merged), [], pair_name)
            self.assertEqual(
                pair_merged["decisions"][0]["lifecycle"]["review_status"],
                "needs_reapproval",
                pair_name,
            )

        # 3) fix --stamp-hashes on approved YAML with content_sha256: null and
        #    with review.integrity omitted; fix on stale approved YAML with
        #    content_sha256: null; and unstaged rm of tracked AIR YAML cannot
        #    bypass pre-commit!
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "k.py").write_text(
                "def k():\n    return 1\n", encoding="utf-8"
            )
            _git(repo, "add", "src/k.py")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add k").returncode, 0
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            base_app = _load_sample()
            base_app["review_evolution"]["status"] = "idle"
            base_app["review_evolution"]["expansion_requests"] = []
            base_app["uncertainty_register"] = []
            base_app["decisions"] = [copy.deepcopy(base_app["decisions"][0])]
            base_app["decisions"][0]["relationships"]["depends_on"] = []
            base_app["decisions"][0]["relationships"]["impacts"] = []
            base_app["decisions"][0]["relationships"]["related_decisions"] = []
            base_app["decisions"][0]["evidence"] = [
                {
                    "path": "src/k.py",
                    "symbol": "k",
                    "kind": "source",
                    "summary": "Function k.",
                }
            ]
            base_app["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ] = {"name": "Alice Reviewer", "email": "alice@example.com"}
            base_app["review"]["status"] = "approved"
            base_app["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-13T10:30:00Z",
                    "approved_version": "1.0",
                }
            ]

            # Case A: content_sha256 is null
            null_seal = copy.deepcopy(base_app)
            null_seal["review"]["integrity"]["content_sha256"] = None
            ypath = air_dir / "review.yaml"
            ypath.write_text(
                yaml.safe_dump(null_seal, sort_keys=False), encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            stamped_a = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(stamped_a), [])
            self.assertIn(
                "item_sha256",
                stamped_a["decisions"][0]["human_decision"]["approvals"][0],
            )

            # Case B: review.integrity omitted completely
            no_int = copy.deepcopy(base_app)
            no_int["review"].pop("integrity", None)
            ypath.write_text(
                yaml.safe_dump(no_int, sort_keys=False), encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    check_main(["fix", "--stamp-hashes", "--repo", str(repo)]),
                    0,
                )
            stamped_b = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(stamped_b), [])

            # Commit validly signed review
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(repo, "commit", "-S", "-m", "docs: signed k").returncode,
                0,
            )

            # Case C: stale approved review with content_sha256: null -> fix
            # invalidates cleanly!
            stale_null = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            stale_null["decisions"][0]["question"] = "Edited with null seal?"
            stale_null["review"]["integrity"]["content_sha256"] = None
            ypath.write_text(
                yaml.safe_dump(stale_null, sort_keys=False), encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_main(["fix", "--repo", str(repo)]), 0)
            fixed_c = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed_c), [])
            self.assertEqual(
                fixed_c["decisions"][0]["lifecycle"]["approval_status"],
                "pending",
            )

            # Restore tracked YAML, delete it ONLY in working tree (no git rm),
            # stage edit to src/k.py -> pre-commit MUST still block!
            _git(repo, "checkout", "HEAD", "--", str(ypath.relative_to(repo)))
            ypath.unlink()
            (src / "k.py").write_text(
                "def k():\n    return 2\n", encoding="utf-8"
            )
            _git(repo, "add", "src/k.py")
            c_del_bypass = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: edit k"
            )
            self.assertNotEqual(c_del_bypass.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_del_bypass.stderr)

    def test_review_level_merge_downgrade_and_mixed_stamped_unstamped_stale(
        self,
    ) -> None:
        # 1a) Approved + identical-body multi-reviewer merge keeps both
        #     reviewers in review.approvals[]
        r_a = _load_sample()
        r_a["review_evolution"]["status"] = "idle"
        r_a["review_evolution"]["expansion_requests"] = []
        r_a["review"]["status"] = "approved"
        r_a["review"]["approvals"] = [
            {
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "approved_at": "2026-12-13T10:30:00Z",
                "approved_version": "1.0",
            }
        ]
        r_a["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            r_a
        )
        r_b_same = copy.deepcopy(r_a)
        r_b_same["review"]["approvals"] = [
            {
                "reviewer": {"name": "Bob", "email": "bob@example.com"},
                "approved_at": "2026-12-13T10:35:00Z",
                "approved_version": "1.0",
            }
        ]
        r_b_same["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(r_b_same)
        )
        m_same, c_same = merge_review_documents([r_a, r_b_same])
        self.assertEqual(c_same, [])
        self.assertEqual(m_same["review"]["status"], "approved")
        self.assertEqual(
            {a["reviewer"]["email"] for a in m_same["review"]["approvals"]},
            {"alice@example.com", "bob@example.com"},
        )

        # 1b) Approved + content-changing merge (Bob resolves pending CONC-001)
        #     must downgrade review.status to in_progress and clear
        #     review.approvals[]!
        r_a_pend = copy.deepcopy(r_a)
        r_a_pend["decisions"][2]["human_decision"]["disposition"] = "pending"
        r_a_pend["decisions"][2]["lifecycle"]["review_status"] = "unreviewed"
        r_a_pend["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(r_a_pend)
        )
        r_b_diff = copy.deepcopy(r_a_pend)
        r_b_diff["review"]["status"] = "in_progress"
        r_b_diff["review"]["approvals"] = []
        r_b_diff["review"]["integrity"]["content_sha256"] = None
        d_pend = r_b_diff["decisions"][2]
        d_pend["human_decision"]["disposition"] = "defer"
        d_pend["lifecycle"]["review_status"] = "reviewed"
        d_pend["lifecycle"]["approval_status"] = "deferred"
        d_pend["lifecycle"]["approved_in_version"] = None
        m_diff, c_diff = merge_review_documents([r_a_pend, r_b_diff])
        self.assertEqual(c_diff, [])
        self.assertEqual(validate_review_data(m_diff), [])
        self.assertEqual(m_diff["review"]["status"], "in_progress")
        self.assertEqual(m_diff["review"]["approvals"], [])
        self.assertFalse(m_diff["refactoring_handover"]["ready_for_handover"])

        # 2) Mixed unstamped HEAD approval (Alice) + newly stamped approval
        #    (Bob) on an edited decision, walkthrough, and annotation MUST still
        #    trigger STALE AIR APPROVAL in pre-commit!
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "m.py").write_text(
                "def m():\n    return 1\n", encoding="utf-8"
            )
            _git(repo, "add", "src/m.py")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add m").returncode, 0
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            doc = _load_sample()
            doc["review_evolution"]["status"] = "idle"
            doc["review_evolution"]["expansion_requests"] = [
                {
                    "id": "AIR-EXP-040",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "technology_stack",
                        "section": "build_tooling",
                        "code_targets": [{"path": "src/m.py", "kind": "file"}],
                    },
                    "request": {
                        "title": "Drill down",
                        "description": "Inspect m.py.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Annotate"],
                    "created_at": "2026-12-13T10:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Added.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            ]
            doc["uncertainty_register"] = []
            doc["decisions"] = [copy.deepcopy(doc["decisions"][0])]
            doc["decisions"][0]["relationships"]["depends_on"] = []
            doc["decisions"][0]["relationships"]["impacts"] = []
            doc["decisions"][0]["relationships"]["related_decisions"] = []
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/m.py",
                    "symbol": "m",
                    "kind": "source",
                    "summary": "Func m.",
                }
            ]
            doc["decisions"][0]["human_decision"]["approvals"] = [
                {
                    "id": "APP-A-UNST",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T09:45:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            doc["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-040",
                    "title": "M walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-040",
                    "summary": "Original summary.",
                    "targets": [{"path": "src/m.py", "kind": "file"}],
                    "lifecycle": {
                        "review_status": "reviewed",
                        "approval_status": "approved",
                        "approved_in_version": "1.0",
                    },
                    "approvals": [
                        {
                            "id": "CW-A-UNST",
                            "reviewer": {
                                "name": "Alice Reviewer",
                                "email": "alice@example.com",
                            },
                            "status": "approved",
                            "decided_at": "2026-12-13T10:10:00Z",
                            "approved_in_version": "1.0",
                        }
                    ],
                    "annotations": [
                        {
                            "id": "ANN-40",
                            "path": "src/m.py",
                            "lines": "1-2",
                            "code": "def m(): return 1",
                            "explanation": "Original note.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "ANN-A-UNST",
                                    "reviewer": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-13T10:10:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                        }
                    ],
                }
            ]
            ypath = air_dir / "review.yaml"
            ypath.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(
                    repo, "commit", "-S", "-m", "docs: alice unstamped"
                ).returncode,
                0,
            )

            # Edit decision, walkthrough, and annotation AND append stamped Bob
            # approvals matching the new hashes -> all 3 MUST be flagged stale!
            edited = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            edited["decisions"][0]["question"] = "Edited question!"
            edited["decisions"][0]["human_decision"]["approvals"].append(
                {
                    "id": "APP-B-ST",
                    "reviewer": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "status": "approved",
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": compute_decision_sha256(
                        edited["decisions"][0]
                    ),
                }
            )
            cw = edited["code_walkthroughs"][0]
            cw["summary"] = "Edited summary!"
            ann = cw["annotations"][0]
            ann["explanation"] = "Edited note!"
            # Stamp Bob on annotation and walkthrough
            ann["approvals"].append(
                {
                    "id": "ANN-B-ST",
                    "reviewer": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "status": "approved",
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": compute_annotation_sha256(ann),
                }
            )
            cw["approvals"].append(
                {
                    "id": "CW-B-ST",
                    "reviewer": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "status": "approved",
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": compute_walkthrough_sha256(cw),
                }
            )
            ypath.write_text(
                yaml.safe_dump(edited, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc = check_main(["pre-commit", "--repo", str(repo), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(out_json.getvalue())
            stale_kinds = {s["item_kind"] for s in payload["stale_approvals"]}
            self.assertEqual(
                stale_kinds, {"decision", "walkthrough", "annotation"}
            )

    def test_expansion_merge_downgrade_extensions_tamper_and_empty_app_reject(
        self,
    ) -> None:
        # 1) Merging an approved review with a reviewer YAML that adds a pending
        #    expansion request must downgrade review.status to in_progress,
        #    clear review.approvals, set ready_for_handover=False, and validate!
        r_app = _load_sample()
        r_app["review_evolution"]["status"] = "idle"
        r_app["review_evolution"]["expansion_requests"] = []
        r_app["review"]["status"] = "approved"
        r_app["review"]["approvals"] = [
            {
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "approved_at": "2026-12-13T10:30:00Z",
                "approved_version": "1.0",
            }
        ]
        r_app["refactoring_handover"]["ready_for_handover"] = True
        r_app["refactoring_handover"]["approved_at"] = "2026-12-13T10:30:00Z"
        r_app["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            r_app
        )

        r_exp = _load_sample()  # has pending AIR-EXP-001
        m_exp, c_exp = merge_review_documents([r_app, r_exp])
        self.assertEqual(c_exp, [])
        self.assertEqual(validate_review_data(m_exp), [])
        self.assertEqual(m_exp["review"]["status"], "in_progress")
        self.assertEqual(m_exp["review"]["approvals"], [])
        self.assertFalse(m_exp["refactoring_handover"]["ready_for_handover"])

        # 2) Approved vs lifecycle.approval_status == rejected with empty
        #    approvals[] on both a decision and a walkthrough reports conflicts!
        dec_ok = _load_sample()
        dec_rej = copy.deepcopy(dec_ok)
        dec_rej["decisions"][0]["human_decision"]["approvals"] = []
        dec_rej["decisions"][0]["lifecycle"]["approval_status"] = "rejected"
        dec_rej["decisions"][0]["lifecycle"]["approved_in_version"] = None
        _, d_conf = merge_review_documents([dec_ok, dec_rej])
        self.assertTrue(d_conf)

        cw_ok = _load_sample()
        cw_ok["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-050",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "high",
                "target": {
                    "domain": "technology_stack",
                    "section": "build_tooling",
                    "code_targets": [{"path": "src/x.py", "kind": "file"}],
                },
                "request": {
                    "title": "Inspect x",
                    "description": "Overview.",
                    "drill_down_mode": "function_overview",
                },
                "requested_actions": ["Summarize"],
                "created_at": "2026-12-13T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Added.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        cw_ok["code_walkthroughs"] = [
            {
                "id": "AIR-CW-050",
                "title": "X walkthrough",
                "mode": "function_overview",
                "expansion_request_id": "AIR-EXP-050",
                "summary": "Overview.",
                "targets": [{"path": "src/x.py", "kind": "file"}],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "CW-50-A",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T10:10:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
            }
        ]
        cw_rej = copy.deepcopy(cw_ok)
        cw_rej["code_walkthroughs"][0]["lifecycle"]["approval_status"] = (
            "rejected"
        )
        cw_rej["code_walkthroughs"][0]["lifecycle"]["approved_in_version"] = (
            None
        )
        cw_rej["code_walkthroughs"][0]["approvals"] = []
        _, cw_conf = merge_review_documents([cw_ok, cw_rej])
        self.assertTrue(cw_conf)

        # 3) Editing review_evolution, version_history, root extensions, or
        #    decisions[0].extensions on a signed approved review blocks
        #    pre-commit AND fails verify-range when hooks are bypassed!
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, alice_key, _ = _setup_signed_repo(root)
            ok, _ = install_hooks(repo)
            self.assertTrue(ok)

            src = repo / "src"
            src.mkdir()
            (src / "e.py").write_text(
                "def e():\n    return 1\n", encoding="utf-8"
            )
            _git(repo, "add", "src/e.py")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add e").returncode, 0
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            doc = _load_sample()
            doc["review_evolution"]["status"] = "idle"
            doc["review_evolution"]["expansion_requests"] = []
            doc["uncertainty_register"] = []
            doc["decisions"] = [copy.deepcopy(doc["decisions"][0])]
            doc["decisions"][0]["relationships"]["depends_on"] = []
            doc["decisions"][0]["relationships"]["impacts"] = []
            doc["decisions"][0]["relationships"]["related_decisions"] = []
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/e.py",
                    "symbol": "e",
                    "kind": "source",
                    "summary": "Func e.",
                }
            ]
            doc["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ] = {"name": "Alice Reviewer", "email": "alice@example.com"}
            doc["review"]["status"] = "approved"
            doc["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-13T10:30:00Z",
                    "approved_version": "1.0",
                }
            ]
            stamp_review_hashes(doc, repo)
            doc["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(doc)
            )
            ypath = air_dir / "review.yaml"
            ypath.write_text(
                yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            self.assertEqual(
                _git(repo, "commit", "-S", "-m", "docs: signed e").returncode,
                0,
            )
            base_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

            def _apply_tamper(label: str, mutator: Any) -> None:
                _git(repo, "reset", "--hard", base_sha)
                t_doc = yaml.safe_load(ypath.read_text(encoding="utf-8"))
                mutator(t_doc)
                t_doc["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(t_doc)
                )
                ypath.write_text(
                    yaml.safe_dump(t_doc, sort_keys=False), encoding="utf-8"
                )
                _git(repo, "add", str(ypath.relative_to(repo)))
                c_blk = _git(
                    repo, "commit", "--no-gpg-sign", "-m", f"docs: {label}"
                )
                self.assertNotEqual(c_blk.returncode, 0, label)
                self.assertIn("STALE AIR APPROVAL", c_blk.stderr, label)
                self.assertEqual(
                    _git(
                        repo,
                        "-c",
                        "core.hooksPath=/dev/null",
                        "commit",
                        "--no-gpg-sign",
                        "-m",
                        f"docs: bypass {label}",
                    ).returncode,
                    0,
                    label,
                )
                bad_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        check_main(
                            [
                                "verify-range",
                                f"{base_sha}..{bad_sha}",
                                "--repo",
                                str(repo),
                            ]
                        ),
                        1,
                        label,
                    )

            _apply_tamper(
                "root_extensions",
                lambda d: d.__setitem__("extensions", {"injected": True}),
            )
            _apply_tamper(
                "decision_extensions",
                lambda d: d["decisions"][0].__setitem__(
                    "extensions", {"tier": "tampered"}
                ),
            )
            _apply_tamper(
                "decision_artifact_scope",
                lambda d: d["decisions"][0].__setitem__(
                    "artifact_scope",
                    {
                        "ownership": "system_skill",
                        "modifiable_locally": False,
                        "skill_name": "agent-scaffolding",
                        "installed_path": ".agents/skills/as/SKILL.md",
                        "upstream_producer": "https://example.org/as",
                    },
                ),
            )
            _apply_tamper(
                "version_history",
                lambda d: d["version_history"][0].__setitem__(
                    "summary", "Rewritten history."
                ),
            )
            _apply_tamper(
                "review_evolution",
                lambda d: d["review_evolution"].__setitem__(
                    "evolution_version", "1.1"
                ),
            )

    def test_artifact_scope_mutation_changes_hash_and_triggers_merge_conflict(
        self,
    ) -> None:
        alice = _load_sample()
        bob = _load_sample()
        alice["decisions"][0]["artifact_scope"] = {
            "ownership": "system_skill",
            "modifiable_locally": False,
            "skill_name": "agent-scaffolding",
            "installed_path": ".agents/skills/agent-scaffolding/SKILL.md",
            "upstream_producer": "https://example.org/agent-scaffolding",
        }
        bob["decisions"][0]["artifact_scope"] = {
            "ownership": "project_local",
            "modifiable_locally": True,
            "skill_name": "agent-scaffolding",
            "installed_path": "docs/skills/agent-scaffolding/SKILL.md",
        }
        bob["decisions"][0]["human_decision"]["approvals"][0]["reviewer"] = {
            "name": "Bob Reviewer",
            "email": "bob@example.com",
        }
        self.assertNotEqual(
            compute_decision_sha256(alice["decisions"][0]),
            compute_decision_sha256(bob["decisions"][0]),
        )
        _, conflicts = merge_review_documents([alice, bob])
        self.assertTrue(
            any("TECH-001" in c for c in conflicts),
            f"Expected artifact_scope conflict on TECH-001, got {conflicts}",
        )
        merged, conflicts_allowed = merge_review_documents(
            [alice, bob], allow_conflicts=True
        )
        self.assertEqual(validate_review_data(merged), [])
        self.assertTrue(any("TECH-001" in c for c in conflicts_allowed))
        tech = next(d for d in merged["decisions"] if d["id"] == "TECH-001")
        self.assertEqual(tech["lifecycle"]["review_status"], "needs_reapproval")
        self.assertEqual(tech["lifecycle"]["approval_status"], "pending")


if __name__ == "__main__":
    unittest.main()
