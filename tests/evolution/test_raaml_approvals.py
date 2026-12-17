##
# @file     test_raaml_approvals.py
# @brief    Unit and Git hook tests for RAAML fingerprints and signed approvals
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable tests for RAAML SHA-256 hashing, Git hooks, and fix."""

# need:: VER_EVOLUTION_0009

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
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
    ComponentParseError,
    compute_raaml_analysis_sha256,
    compute_raaml_yaml_fingerprint,
    inspect_raaml_yaml_tree,
    stamp_review_hashes,
)
from handover_review import check_handover_readiness
from install_target_hooks import install_hooks, render_snippets
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import find_new_approvals, find_stale_approvals_in_doc
from verify_approvals import main as verify_main
from yaml_format import write_yaml

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"

FTA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fta-1.0
tree:
  name: kernel-panic-tree
  description: Unwanted kernel panic during page fault handling
  transferOut: false
  topEvent: kernel-panic
events:
  kernel-panic:
    kind: TopEvent
    description: The kernel panics inside page_fault_handler
  unhandled-fault:
    kind: IntermediateEvent
    description: A fault bypasses the guard-check barrier
  bad-pte:
    kind: BasicEvent
    description: Corrupt page table entry in mm_walk
    probability: 0.001
  guard-disabled:
    kind: HouseEvent
    description: Guard page protection is disabled in config
    probability: OCCURS
gates:
  fault-gate:
    kind: OR
    description: Bad PTE or allocator subtree triggers unhandled fault
    inputs:
      - bad-pte
      - tree: subtrees/allocator-oom.yaml
    output: unhandled-fault
  top-gate:
    kind: INHIBIT
    description: Unhandled fault triggers panic when guard is disabled
    inputs: [unhandled-fault]
    condition: [guard-disabled]
    output: kernel-panic
"""

SUBTREE_FTA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fta-1.0
tree:
  name: allocator-oom
  description: Page allocator exhaustion subtree
  transferOut: true
  topEvent: oom-exhausted
events:
  oom-exhausted:
    kind: TopEvent
    description: No free pages remain in the page allocator
  slab-leak:
    kind: BasicEvent
    description: Unbounded slab allocation leaks frames
    probability: 0.002
gates:
  oom-gate:
    kind: OR
    inputs:
      - slab-leak
      - tree: nested-slab.yaml
    output: oom-exhausted
"""

NESTED_SUBTREE_FTA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fta-1.0
tree:
  name: nested-slab
  description: Nested slab exhaustion subtree
  transferOut: true
  topEvent: slab-full
events:
  slab-full:
    kind: TopEvent
    description: Slab pool is exhausted
  fragmentation:
    kind: BasicEvent
    description: Severe slab fragmentation
    probability: 0.005
gates:
  slab-gate:
    kind: OR
    inputs: [fragmentation]
    output: slab-full
"""

FMEA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fmea-1.0
item:
  name: page-allocator
  description: Core physical page allocator in alloc_page
  id: MM-ALLOC
failureMode:
  kind: LossOfFunction
  description: Allocator fails to return free frames under pressure
  detectability: 4
  premitigationDetectabilities: [6]
causes:
  slab-exhausted:
    description: Slab cache consumes all free pages
    occurrence: 0.01
    premitigationOccurrences: [0.05]
effects:
  panic-effect:
    description: Kernel panics during page fault handling
    severity: 9
    premitigationSeverities: [9]
rpn:
  RPN: 0.36
  previousRPNValues: [2.7]
"""

PY_FAULT_SRC = """\
def helper_before(x: int) -> int:
    return x + 1


def handle_fault(addr: int) -> bool:
    if addr == 0:
        return False
    return True


def helper_after(x: int) -> int:
    return x - 1
"""

C_ALLOC_SRC = """\
int helper_zero(void) {
    return 0;
}

int alloc_page(int order) {
    if (order < 0) {
        return -1;
    }
    return order + 1;
}
"""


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


def _populate_raaml_repo(repo: Path) -> None:
    """Write RAAML FTA/subtree/FMEA YAML and Python/C source files."""
    files = {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\n",
        "src/runtime/event_loop.cpp": (
            "class EventLoop { public: void step() {} };\n"
        ),
        "src/runtime/state.cpp": "int g_state = 0;\n",
        "src/mm/fault.py": PY_FAULT_SRC,
        "src/mm/alloc.c": C_ALLOC_SRC,
        "docs/70-validation/raaml/fta/kernel-panic/kernel-panic.yaml": (
            FTA_YAML
        ),
        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
        "allocator-oom.yaml": SUBTREE_FTA_YAML,
        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
        "nested-slab.yaml": NESTED_SUBTREE_FTA_YAML,
        "docs/70-validation/raaml/fmea/page-allocator/"
        "page-allocator.yaml": FMEA_YAML,
    }
    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _make_review_with_raaml(*, approved: bool = True) -> dict[str, Any]:
    """Build a valid AIR review YAML containing FTA and FMEA analyses."""
    data = yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))
    # Keep decision evidence pointed to simple files in our test repo.
    for dec in data["decisions"]:
        dec["evidence"] = [
            {
                "path": "CMakeLists.txt",
                "lines": "1-1",
                "symbol": None,
                "kind": "build",
                "summary": "Build root file.",
            }
        ]
        # Start with decisions pending unless needed so only RAAML triggers
        # approval checks in focused tests.
        dec["human_decision"]["disposition"] = "pending"
        dec["human_decision"]["selected_option_id"] = None
        dec["human_decision"]["custom_solution"] = None
        dec["human_decision"]["approvals"] = []
        dec["human_decision"]["comments"] = []
        dec["lifecycle"]["review_status"] = "unreviewed"
        dec["lifecycle"]["approval_status"] = "pending"
        dec["lifecycle"]["approved_in_version"] = None

    data["review_evolution"]["expansion_requests"].extend(
        [
            {
                "id": "AIR-EXP-002",
                "type": "raaml_fta",
                "kind": "investigation",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "section": "core_topology",
                    "question_id": "ARCH-001",
                },
                "request": {
                    "title": "FTA for kernel panic",
                    "description": "Analyze page fault panic paths.",
                    "raaml_request": {
                        "unwanted_event": "Kernel panic during page fault",
                        "subdir": "fta/kernel-panic",
                        "controls_to_examine": ["Guard page barrier"],
                    },
                },
                "requested_actions": ["generate_raaml_fta"],
                "created_at": "2026-12-17T09:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Generated FTA.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            },
            {
                "id": "AIR-EXP-003",
                "type": "raaml_fmea",
                "kind": "investigation",
                "priority": "medium",
                "target": {
                    "domain": "system_architecture",
                    "section": "core_topology",
                    "question_id": "ARCH-001",
                },
                "request": {
                    "title": "FMEA for page allocator",
                    "description": "Analyze allocator failure modes.",
                    "raaml_request": {
                        "component_name": "page-allocator",
                        "subdir": "fmea/page-allocator",
                        "failure_modes": ["LossOfFunction"],
                    },
                },
                "requested_actions": ["generate_raaml_fmea"],
                "created_at": "2026-12-17T09:05:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Generated FMEA.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            },
        ]
    )

    fta_lc = (
        {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        if approved
        else {
            "review_status": "unreviewed",
            "approval_status": "pending",
            "approved_in_version": None,
        }
    )
    fta_apps = (
        [
            {
                "id": "APP-RAAML-001",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:00:00Z",
                "approved_in_version": "1.0",
            }
        ]
        if approved
        else []
    )
    fta_cmts = (
        [
            {
                "id": "CMT-RAAML-001",
                "author": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "created_at": "2026-12-17T10:00:00Z",
                "text": "Verified guard-disabled INHIBIT barrier.",
            }
        ]
        if approved
        else []
    )

    fmea_lc = copy.deepcopy(fta_lc)
    fmea_apps = (
        [
            {
                "id": "APP-RAAML-002",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:05:00Z",
                "approved_in_version": "1.0",
            }
        ]
        if approved
        else []
    )

    data["raaml_analyses"] = [
        {
            "id": "AIR-RAAML-001",
            "title": "Kernel Panic Fault Tree",
            "analysis_type": "fta",
            "yaml_path": (
                "docs/70-validation/raaml/fta/kernel-panic/kernel-panic.yaml"
            ),
            "transfer_yaml_paths": [
                (
                    "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                    "allocator-oom.yaml"
                )
            ],
            "expansion_request_id": "AIR-EXP-002",
            "summary": "Fault tree for page fault panic and guard barrier.",
            "unwanted_event": "Kernel panic during page fault",
            "controls_assessed": ["Guard page protection barrier"],
            "targets": [
                {
                    "path": "src/mm/fault.py",
                    "lines": "5-8",
                    "symbol": "handle_fault",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "element_links": [
                {
                    "element_id": "bad-pte",
                    "link_text": "mm_walk",
                    "target_kind": "component",
                    "code_target": {
                        "path": "src/mm/alloc.c",
                        "lines": "5-10",
                        "symbol": "alloc_page",
                        "kind": "function",
                    },
                }
            ],
            "lifecycle": fta_lc,
            "approvals": fta_apps,
            "comments": fta_cmts,
        },
        {
            "id": "AIR-RAAML-002",
            "title": "Page Allocator FMEA",
            "analysis_type": "fmea",
            "yaml_path": (
                "docs/70-validation/raaml/fmea/page-allocator/"
                "page-allocator.yaml"
            ),
            "expansion_request_id": "AIR-EXP-003",
            "summary": "LossOfFunction FMEA for physical page allocator.",
            "component_name": "page-allocator",
            "targets": [
                {
                    "path": "src/mm/alloc.c",
                    "lines": "5-10",
                    "symbol": "alloc_page",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "lifecycle": fmea_lc,
            "approvals": fmea_apps,
            "comments": [],
        },
    ]
    return data


class RaamlFingerprintTests(unittest.TestCase):
    """Falsifiable unit tests for RAAML YAML and component fingerprints."""

    def test_single_file_fmea_fingerprint_normalizes_crlf_and_tracks_edits(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _populate_raaml_repo(repo)
            rel = (
                "docs/70-validation/raaml/fmea/page-allocator/"
                "page-allocator.yaml"
            )
            fp_lf = compute_raaml_yaml_fingerprint(repo, rel)
            expected = hashlib.sha256(FMEA_YAML.encode("utf-8")).hexdigest()
            self.assertEqual(fp_lf, expected)

            # CRLF line endings normalize to identical SHA-256.
            (repo / rel).write_bytes(
                FMEA_YAML.replace("\n", "\r\n").encode("utf-8")
            )
            self.assertEqual(compute_raaml_yaml_fingerprint(repo, rel), fp_lf)

            # Modifying RPN value changes the SHA-256.
            (repo / rel).write_text(
                FMEA_YAML.replace("RPN: 0.36", "RPN: 1.44"), encoding="utf-8"
            )
            fp_edited = compute_raaml_yaml_fingerprint(repo, rel)
            self.assertIsNotNone(fp_edited)
            self.assertNotEqual(fp_edited, fp_lf)

    def test_fta_fingerprint_includes_recursive_transfer_in_and_errors(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _populate_raaml_repo(repo)
            primary = (
                "docs/70-validation/raaml/fta/kernel-panic/kernel-panic.yaml"
            )
            sub = (
                "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml"
            )
            nested = (
                "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "nested-slab.yaml"
            )

            fp1, paths1, err1 = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(err1)
            self.assertIsNotNone(fp1)
            self.assertEqual(paths1, sorted([primary, sub, nested]))

            # Editing ONLY the nested TransferIn subtree changes the hash!
            (repo / nested).write_text(
                NESTED_SUBTREE_FTA_YAML.replace("0.005", "0.025"),
                encoding="utf-8",
            )
            fp2, paths2, err2 = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(err2)
            self.assertEqual(paths2, paths1)
            self.assertNotEqual(fp2, fp1)

            # Deleting nested subtree returns explicit missing error.
            (repo / nested).unlink()
            fp_miss, _, err_miss = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(fp_miss)
            self.assertIsNotNone(err_miss)
            self.assertIn("nested-slab.yaml", err_miss or "")
            self.assertIn("missing", err_miss or "")

            # Cyclic TransferIn (A -> B -> A) is caught without infinite loop.
            (repo / nested).write_text(
                NESTED_SUBTREE_FTA_YAML.replace(
                    "inputs: [fragmentation]",
                    "inputs:\n      - fragmentation\n"
                    "      - tree: allocator-oom.yaml",
                ),
                encoding="utf-8",
            )
            fp_cyc, _, err_cyc = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(fp_cyc)
            self.assertIn("cyclic TransferIn", err_cyc or "")

            # Path traversal outside docs/70-validation/raaml/ is rejected.
            (repo / nested).write_text(
                NESTED_SUBTREE_FTA_YAML.replace(
                    "inputs: [fragmentation]",
                    "inputs:\n      - tree: ../../../../../CMakeLists.txt",
                ),
                encoding="utf-8",
            )
            fp_esc, _, err_esc = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(fp_esc)
            self.assertIn("escapes", err_esc or "")

            # Symlink pointing outside docs/70-validation/raaml/ is rejected.
            (repo / nested).unlink()
            (repo / nested).symlink_to(repo / "CMakeLists.txt")
            fp_sym, _, err_sym = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(fp_sym)
            self.assertIn("symlink", err_sym or "")

            # Symlinked docs/70-validation/raaml directory pointing outside
            # repo_root (even to valid identical YAML files) is rejected by
            # fingerprint, stale-approval, and handover-readiness checks.
            (repo / nested).unlink()
            (repo / nested).write_text(
                NESTED_SUBTREE_FTA_YAML, encoding="utf-8"
            )
            data = _make_review_with_raaml(approved=True)
            data["decisions"][0]["human_decision"]["disposition"] = (
                "accept_existing"
            )
            data["decisions"][0]["human_decision"]["selected_option_id"] = (
                "opt_cmake"
            )
            data["decisions"][0]["human_decision"]["approvals"] = [
                {
                    "id": "APP-TECH-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "disposition": "accept_existing",
                    "selected_option_id": "opt_cmake",
                    "custom_solution": None,
                    "decided_at": "2026-12-17T10:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            data["decisions"][0]["lifecycle"]["review_status"] = "reviewed"
            data["decisions"][0]["lifecycle"]["approval_status"] = "approved"
            data["decisions"][0]["lifecycle"]["approved_in_version"] = "1.0"
            stamp_review_hashes(data, repo, strict_components=True)

            ext_raaml = Path(tmp) / "external_raaml_copy"
            raaml_dir = repo / "docs" / "70-validation" / "raaml"
            shutil.move(str(raaml_dir), str(ext_raaml))
            raaml_dir.symlink_to(ext_raaml)

            fp_dir_sym, _, err_dir_sym = inspect_raaml_yaml_tree(repo, primary)
            self.assertIsNone(fp_dir_sym)
            self.assertIn("resolves outside", err_dir_sym or "")

            stale_dir_sym = find_stale_approvals_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                data,
                None,
                staged=False,
                changed_files=set(),
            )
            self.assertTrue(
                any(
                    s.item_kind == "raaml_analysis"
                    and s.item_id == "AIR-RAAML-001"
                    and "resolves outside" in s.reason
                    for s in stale_dir_sym
                ),
                stale_dir_sym,
            )

            chk_dir_sym = check_handover_readiness(data, repo_root=repo)
            self.assertFalse(chk_dir_sym["ready_for_approval"])
            self.assertTrue(
                any("resolves outside" in b for b in chk_dir_sym["blockers"]),
                chk_dir_sym["blockers"],
            )

    def test_stamp_review_hashes_stamps_raaml_and_rejects_bad_symbols(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _populate_raaml_repo(repo)
            data = _make_review_with_raaml(approved=True)
            # Add a superseded RAAML entry that must be skipped.
            sup_ra = copy.deepcopy(data["raaml_analyses"][1])
            sup_ra["id"] = "AIR-RAAML-099"
            sup_ra["lifecycle"] = {
                "review_status": "superseded",
                "approval_status": "superseded",
                "approved_in_version": None,
            }
            sup_ra["approvals"] = []
            sup_ra["targets"] = [
                {
                    "path": "src/mm/alloc.c",
                    "lines": "5-10",
                    "symbol": "nonexistent_superseded_fn",
                    "kind": "function",
                }
            ]
            data["raaml_analyses"].append(sup_ra)

            stamp_review_hashes(data, repo, strict_components=True)

            fta = data["raaml_analyses"][0]
            fmea = data["raaml_analyses"][1]
            self.assertEqual(len(fta["yaml_sha256"]), 64)
            self.assertEqual(len(fmea["yaml_sha256"]), 64)
            self.assertEqual(len(fta["targets"][0]["content_sha256"]), 64)
            self.assertEqual(
                len(fta["element_links"][0]["code_target"]["content_sha256"]),
                64,
            )
            self.assertEqual(
                fta["approvals"][0]["item_sha256"],
                compute_raaml_analysis_sha256(fta),
            )
            self.assertEqual(
                fmea["approvals"][0]["item_sha256"],
                compute_raaml_analysis_sha256(fmea),
            )
            self.assertNotIn("yaml_sha256", data["raaml_analyses"][2])
            self.assertEqual(validate_review_data(data), [])

            # Missing symbol on element_links[].code_target raises explicit err.
            bad_data = _make_review_with_raaml(approved=True)
            bad_data["raaml_analyses"][0]["element_links"][0]["code_target"][
                "symbol"
            ] = "missing_c_symbol"
            with self.assertRaises(ComponentParseError) as ctx:
                stamp_review_hashes(bad_data, repo, strict_components=True)
            self.assertIn("AIR-RAAML-001 element_links[0]", str(ctx.exception))


class RaamlApprovalHooksTests(unittest.TestCase):
    """End-to-end Git hook tests for RAAML signing and stale invalidation."""

    def setUp(self) -> None:
        saved = {
            k: os.environ.pop(k)
            for k in list(os.environ)
            if k.startswith("GIT_")
        }
        self.addCleanup(os.environ.update, saved)

    def test_signed_commit_gates_enforce_new_raaml_approvals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key, bob_key = _setup_signed_repo(Path(tmp))
            _populate_raaml_repo(repo)
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)
            pre_hook = (repo / ".git" / "hooks" / "pre-commit").read_text(
                encoding="utf-8"
            )
            self.assertIn("--raaml-dir", pre_hook)

            # Portable pre-commit snippet includes --raaml-dir and parses clean.
            snippet = render_snippets(("pre-commit",))
            self.assertIn(
                '--raaml-dir "${AIR_RAAML_DIR:-docs/70-validation/raaml}"',
                snippet,
            )
            syn = subprocess.run(
                ["bash", "-n"],
                input=snippet,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(syn.returncode, 0, syn.stderr)

            # 1) Initial unsigned commit with pending RAAML analyses succeeds.
            pending = _make_review_with_raaml(approved=False)
            air_yaml = repo / "docs/70-validation/air/review.yaml"
            write_yaml(air_yaml, pending)
            _git(repo, "add", ".")
            c0 = _git(repo, "commit", "--no-gpg-sign", "-m", "docs: add review")
            self.assertEqual(c0.returncode, 0, c0.stderr)

            # Verify find_new_approvals reports the new RAAML approvals.
            approved = _make_review_with_raaml(approved=True)
            stamp_review_hashes(approved, repo, strict_components=True)
            new_apps = find_new_approvals(
                pending, approved, "docs/70-validation/air/review.yaml"
            )
            self.assertEqual(
                {a.item_id for a in new_apps},
                {"AIR-RAAML-001", "AIR-RAAML-002"},
            )

            # 2) Unsigned commit with new RAAML approval is rolled back.
            write_yaml(air_yaml, approved)
            _git(repo, "add", "docs/70-validation/air/review.yaml")
            head_before = _git(repo, "rev-parse", "HEAD").stdout.strip()
            c_unsigned = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: approve raaml"
            )
            self.assertIn("AIR APPROVAL SIGNATURE ERROR", c_unsigned.stderr)
            self.assertIn("Rolled back", c_unsigned.stderr)
            self.assertEqual(
                _git(repo, "rev-parse", "HEAD").stdout.strip(), head_before
            )

            # 3) Signed by Bob (wrong reviewer email) is also rolled back.
            _git(repo, "config", "user.signingkey", str(bob_key))
            c_wrong = _git(
                repo, "commit", "-S", "-m", "docs: bob signs alice raaml"
            )
            self.assertIn("does not match reviewer email", c_wrong.stderr)
            self.assertIn("Rolled back", c_wrong.stderr)
            self.assertEqual(
                _git(repo, "rev-parse", "HEAD").stdout.strip(), head_before
            )

            # 4) Signed by Alice passes pre-commit, post-commit, verify-range.
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_signed = _git(repo, "commit", "-S", "-m", "docs: alice approves")
            self.assertEqual(c_signed.returncode, 0, c_signed.stderr)
            out_rng = io.StringIO()
            with redirect_stdout(out_rng):
                rc_rng = verify_main(
                    [
                        "verify-range",
                        f"{head_before}..HEAD",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_rng, 0)

            # 5) verify-range catches an unsigned RAAML approval commit on push.
            approved2 = copy.deepcopy(approved)
            approved2["raaml_analyses"][0]["approvals"].append(
                {
                    "id": "APP-RAAML-001-BOB",
                    "reviewer": {
                        "name": "Bob Engineer",
                        "email": "bob@example.com",
                    },
                    "status": "approved",
                    "decided_at": "2026-12-17T10:20:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": approved["raaml_analyses"][0]["approvals"][
                        0
                    ]["item_sha256"],
                }
            )
            write_yaml(air_yaml, approved2)
            _git(repo, "add", "docs/70-validation/air/review.yaml")
            signed_head = _git(repo, "rev-parse", "HEAD").stdout.strip()
            c_bypass = _git(
                repo,
                "-c",
                "core.hooksPath=/dev/null",
                "commit",
                "--no-gpg-sign",
                "-m",
                "docs: unsigned bob raaml approval",
            )
            self.assertEqual(c_bypass.returncode, 0, c_bypass.stderr)
            err_rng = io.StringIO()
            with redirect_stderr(err_rng):
                rc_fail = verify_main(
                    [
                        "verify-range",
                        f"{signed_head}..HEAD",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_fail, 1)
            self.assertIn("AIR APPROVAL SIGNATURE ERROR", err_rng.getvalue())

    def test_stale_raaml_on_transfer_in_edit_unstamped_edit_and_fix(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key, _ = _setup_signed_repo(Path(tmp))
            _populate_raaml_repo(repo)
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)

            approved = _make_review_with_raaml(approved=True)
            stamp_review_hashes(approved, repo, strict_components=True)
            air_yaml = repo / "docs/70-validation/air/review.yaml"
            write_yaml(air_yaml, approved)
            _git(repo, "add", ".")
            c0 = _git(repo, "commit", "-S", "-m", "docs: signed raaml baseline")
            self.assertEqual(c0.returncode, 0, c0.stderr)

            # 1) Edit ONLY the nested TransferIn subtree -> pre-commit blocks!
            nested = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "nested-slab.yaml"
            )
            nested.write_text(
                NESTED_SUBTREE_FTA_YAML.replace("0.005", "0.099"),
                encoding="utf-8",
            )
            _git(repo, "add", str(nested.relative_to(repo)))
            c_blocked = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: edit subtree"
            )
            self.assertNotEqual(c_blocked.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_blocked.stderr)
            self.assertIn("raaml_analysis AIR-RAAML-001", c_blocked.stderr)
            # FMEA (AIR-RAAML-002) was NOT touched and must NOT be flagged.
            self.assertNotIn("AIR-RAAML-002", c_blocked.stderr)

            # 2) verify_approvals.py fix invalidates AIR-RAAML-001 only.
            out_fix = io.StringIO()
            with redirect_stdout(out_fix):
                rc_fix = verify_main(["fix", "--repo", str(repo)])
            self.assertEqual(rc_fix, 0)
            self.assertIn(
                "INVALIDATED: 1 stale approval(s)", out_fix.getvalue()
            )

            fixed_doc = yaml.safe_load(air_yaml.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed_doc), [])
            ra0 = fixed_doc["raaml_analyses"][0]
            ra1 = fixed_doc["raaml_analyses"][1]
            self.assertEqual(
                ra0["lifecycle"]["review_status"], "needs_reapproval"
            )
            self.assertEqual(ra0["lifecycle"]["approval_status"], "pending")
            self.assertIsNone(ra0["lifecycle"]["approved_in_version"])
            self.assertEqual(ra0["approvals"], [])
            self.assertEqual(ra0["comments"], [])
            # yaml_sha256 refreshed to new subtree hash.
            self.assertEqual(
                ra0["yaml_sha256"],
                compute_raaml_yaml_fingerprint(
                    repo,
                    ra0["yaml_path"],
                    transfer_yaml_paths=ra0["transfer_yaml_paths"],
                ),
            )
            # Unchanged FMEA remains approved.
            self.assertEqual(ra1["lifecycle"]["approval_status"], "approved")

            _git(repo, "add", "docs/70-validation/air/review.yaml")
            c_ok = _git(
                repo, "commit", "--no-gpg-sign", "-m", "docs: invalidated fta"
            )
            self.assertEqual(c_ok.returncode, 0, c_ok.stderr)

            # 3) Unstamped RAAML approval (yaml_sha256 omitted) STILL detects
            #    TransferIn subtree edits since HEAD.
            unstamped = copy.deepcopy(fixed_doc)
            unstamped_fta = copy.deepcopy(
                _make_review_with_raaml(approved=True)["raaml_analyses"][0]
            )
            unstamped_fta.pop("yaml_sha256", None)
            unstamped["raaml_analyses"][0] = unstamped_fta
            write_yaml(air_yaml, unstamped)
            _git(repo, "add", "docs/70-validation/air/review.yaml")
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_un = _git(
                repo, "commit", "-S", "-m", "docs: unstamped raaml approval"
            )
            self.assertEqual(c_un.returncode, 0, c_un.stderr)

            sub_file = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml"
            )
            sub_file.write_text(
                SUBTREE_FTA_YAML.replace("0.002", "0.042"), encoding="utf-8"
            )
            _git(repo, "add", str(sub_file.relative_to(repo)))
            c_un_block = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "docs: edit sub unstamped",
            )
            self.assertNotEqual(c_un_block.returncode, 0)
            self.assertIn("raaml_analysis AIR-RAAML-001", c_un_block.stderr)

    def test_cited_component_invalidation_retention_and_malformed_raaml(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, _, _ = _setup_signed_repo(Path(tmp))
            _populate_raaml_repo(repo)
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)

            approved = _make_review_with_raaml(approved=True)
            stamp_review_hashes(approved, repo, strict_components=True)
            air_yaml = repo / "docs/70-validation/air/review.yaml"
            write_yaml(air_yaml, approved)
            _git(repo, "add", ".")
            c0 = _git(repo, "commit", "-S", "-m", "docs: signed baseline")
            self.assertEqual(c0.returncode, 0, c0.stderr)

            # 1) Edit an UNRELATED function in src/mm/fault.py -> approval kept!
            py_file = repo / "src/mm/fault.py"
            py_file.write_text(
                "# Added header comment\n# shifting line numbers\n"
                + PY_FAULT_SRC.replace("return x + 1", "return x + 99"),
                encoding="utf-8",
            )
            _git(repo, "add", "src/mm/fault.py")
            c_keep = _git(
                repo, "commit", "--no-gpg-sign", "-m", "chore: edit helper"
            )
            self.assertEqual(c_keep.returncode, 0, c_keep.stderr)

            # 2) Edit cited C function alloc_page (element_links & FMEA target)
            #    -> pre-commit blocks BOTH AIR-RAAML-001 and AIR-RAAML-002!
            c_file = repo / "src/mm/alloc.c"
            c_file.write_text(
                C_ALLOC_SRC.replace("return order + 1;", "return order + 2;"),
                encoding="utf-8",
            )
            _git(repo, "add", "src/mm/alloc.c")
            c_block = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: change alloc_page"
            )
            self.assertNotEqual(c_block.returncode, 0)
            self.assertIn("raaml_analysis AIR-RAAML-001", c_block.stderr)
            self.assertIn("raaml_analysis AIR-RAAML-002", c_block.stderr)

            # Fix invalidates both and refreshes component content_sha256.
            with redirect_stdout(io.StringIO()):
                rc_fix = verify_main(["fix", "--repo", str(repo)])
            self.assertEqual(rc_fix, 0)
            _git(repo, "add", "docs/70-validation/air/review.yaml")
            c_after = _git(
                repo, "commit", "--no-gpg-sign", "-m", "fix: commit alloc_page"
            )
            self.assertEqual(c_after.returncode, 0, c_after.stderr)

            # 3) Editing approved RAAML metadata inside AIR YAML triggers stale.
            re_app = _make_review_with_raaml(approved=True)
            stamp_review_hashes(re_app, repo, strict_components=True)
            re_app["raaml_analyses"][0]["summary"] = "Mutated summary!"
            stale_meta = find_stale_approvals_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                re_app,
                None,
                staged=False,
                changed_files=set(),
            )
            self.assertTrue(
                any(
                    s.item_kind == "raaml_analysis"
                    and s.item_id == "AIR-RAAML-001"
                    and "content changed after approval" in s.reason
                    for s in stale_meta
                )
            )

            # 4) Malformed staged YAML in docs/70-validation/raaml/ is blocked.
            bad_raaml = (
                repo / "docs/70-validation/raaml/fta/broken/malformed.yaml"
            )
            bad_raaml.parent.mkdir(parents=True, exist_ok=True)
            bad_raaml.write_text("format: [unclosed\n", encoding="utf-8")
            _git(repo, "add", str(bad_raaml.relative_to(repo)))
            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc_pre = verify_main(
                    ["pre-commit", "--repo", str(repo), "--json"]
                )
            self.assertEqual(rc_pre, 1)
            payload = json.loads(out_json.getvalue())
            self.assertTrue(
                any(
                    "raaml_yaml_error" in e
                    for e in payload["validation_errors"]
                )
            )

            # Ensure --stamp-hashes in fix refreshes sealed frozen review.
            _git(repo, "reset", "HEAD", "--", str(bad_raaml.relative_to(repo)))
            bad_raaml.unlink()
            re_clean = _make_review_with_raaml(approved=True)
            re_clean["review"]["status"] = "frozen"
            re_clean["review_evolution"]["status"] = "frozen"
            re_clean["review_evolution"]["frozen_at"] = "2026-12-17T10:30:00Z"
            re_clean["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(re_clean)
            )
            write_yaml(air_yaml, re_clean)
            with redirect_stdout(io.StringIO()):
                rc_stamp = verify_main(
                    ["fix", "--repo", str(repo), "--stamp-hashes"]
                )
            self.assertEqual(rc_stamp, 0)
            stamped_doc = yaml.safe_load(air_yaml.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(stamped_doc), [])
            self.assertEqual(
                len(stamped_doc["raaml_analyses"][0]["yaml_sha256"]), 64
            )

            # 5) Replacing a connected RAAML YAML file with a symlink pointing
            #    outside docs/70-validation/raaml/ (even to identical content)
            #    is flagged as stale for both unstaged and staged checks.
            external_copy = Path(tmp) / "outside-fmea.yaml"
            external_copy.write_text(FMEA_YAML, encoding="utf-8")
            fmea_path = (
                repo / "docs/70-validation/raaml/fmea/page-allocator/"
                "page-allocator.yaml"
            )
            fmea_path.unlink()
            fmea_path.symlink_to(external_copy)

            stale_sym_disk = find_stale_approvals_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                stamped_doc,
                None,
                staged=False,
                changed_files=set(),
            )
            self.assertTrue(
                any(
                    s.item_kind == "raaml_analysis"
                    and s.item_id == "AIR-RAAML-002"
                    and "symlink" in s.reason
                    for s in stale_sym_disk
                ),
                stale_sym_disk,
            )

            _git(repo, "add", str(fmea_path.relative_to(repo)))
            _git(repo, "add", "docs/70-validation/air/review.yaml")
            out_sym = io.StringIO()
            with redirect_stdout(out_sym):
                rc_sym = verify_main(
                    ["pre-commit", "--repo", str(repo), "--json"]
                )
            self.assertEqual(rc_sym, 1)
            sym_payload = json.loads(out_sym.getvalue())
            self.assertTrue(
                any(
                    s["item_kind"] == "raaml_analysis"
                    and s["item_id"] == "AIR-RAAML-002"
                    and "symlink" in s["reason"]
                    for s in sym_payload["stale_approvals"]
                ),
                sym_payload,
            )


if __name__ == "__main__":
    unittest.main()
