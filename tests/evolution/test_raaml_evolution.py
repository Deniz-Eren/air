##
# @file     test_raaml_evolution.py
# @brief    Unit and integration tests for RAAML handover, regen, and merge
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for RAAML handover, regeneration, change_report, and merge."""

# need:: VER_EVOLUTION_0008

from __future__ import annotations

import copy
import io
import json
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
    compute_raaml_analysis_sha256,
    compute_review_body_sha256,
)
from evolve_review import (
    build_handover_manifest,
    compute_change_report,
    freeze_review_document,
    regenerate_review_document,
)
from evolve_review import main as evolve_main
from merge_reviews import main as merge_main
from merge_reviews import merge_review_documents
from raaml_integration import ensure_raaml_validation_dir
from validate_review import compute_content_sha256, validate_review_data
from validate_review import main as validate_main
from verify_approvals import _is_valid_handover_manifest_doc

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"

VALID_FTA_YAML = """\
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
    description: Bad PTE or subtree fault causes unhandled fault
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

VALID_SUBTREE_FTA_YAML = """\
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
    inputs: [slab-leak]
    output: oom-exhausted
"""

VALID_FMEA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fmea-1.0
item:
  name: page-allocator
  description: Core kernel physical page allocator in mm_alloc
  id: MM-ALLOC
failureMode:
  kind: LossOfFunction
  description: Allocator fails to return free frames under pressure
  detectability: 4
  premitigationDetectabilities: [6]
causes:
  slab-exhausted:
    description: Slab cache in mm_slab consumes all free pages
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


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _make_raaml_fta_expansion(
    exp_id: str = "AIR-EXP-002",
    *,
    subdir: str | None = "fta/kernel-panic",
    status: str = "pending",
    resolved_in: str | None = None,
) -> dict[str, Any]:
    return {
        "id": exp_id,
        "type": "raaml_fta",
        "kind": "investigation",
        "priority": "high",
        "target": {
            "domain": "system_architecture",
            "section": "core_topology",
            "question_id": "ARCH-001",
            "code_targets": [
                {
                    "path": "src/runtime/event_loop.cpp",
                    "lines": "10-40",
                    "symbol": "EventLoop::step",
                    "kind": "method",
                }
            ],
        },
        "request": {
            "title": "Fault Tree Analysis for kernel panic",
            "description": (
                "Analyze fault paths leading to kernel panic and evaluate "
                "guard-page controls."
            ),
            "raaml_request": {
                "unwanted_event": "Kernel panic during page fault handling",
                "component_name": "page_fault_handler",
                "subdir": subdir,
                "controls_to_examine": [
                    "Guard page protection barrier",
                    "Allocator pressure limit",
                ],
            },
            "required_coverage": ["INHIBIT barrier gates", "OOM subtree"],
            "expected_outputs": ["Closed fta-1.0 YAML in docs/70-validation/"],
        },
        "requested_actions": [
            "investigate_existing_implementation",
            "generate_raaml_fta",
        ],
        "created_at": "2026-12-17T09:00:00Z",
        "author": {"name": "Alice Reviewer", "email": "alice@example.com"},
        "processing": {
            "status": status,
            "agent_response": None,
            "resolved_in_version": resolved_in,
        },
        "review_impact": {
            "questionnaire_update_required": True,
            "existing_answers_must_be_preserved": True,
            "new_questions_require_approval": True,
        },
    }


def _make_raaml_fmea_expansion(
    exp_id: str = "AIR-EXP-003",
    *,
    subdir: str | None = "fmea/page-allocator",
    status: str = "pending",
    resolved_in: str | None = None,
) -> dict[str, Any]:
    return {
        "id": exp_id,
        "type": "raaml_fmea",
        "kind": "investigation",
        "priority": "medium",
        "target": {
            "domain": "system_architecture",
            "section": "core_topology",
            "question_id": "ARCH-001",
            "code_targets": [
                {
                    "path": "src/storage/sqlite_store.cpp",
                    "lines": "1-35",
                    "symbol": "SqliteStore::flush",
                    "kind": "method",
                }
            ],
        },
        "request": {
            "title": "FMEA for page-allocator component",
            "description": (
                "Assess LossOfFunction and DegradationOfFunction failure modes."
            ),
            "raaml_request": {
                "component_name": "page-allocator",
                "subdir": subdir,
                "failure_modes": ["LossOfFunction", "DegradationOfFunction"],
                "rpn_scale_note": "SEV 1-10, DET 1-10, OCC probability.",
            },
        },
        "requested_actions": [
            "investigate_existing_implementation",
            "generate_raaml_fmea",
        ],
        "created_at": "2026-12-17T09:05:00Z",
        "author": {"name": "Alice Reviewer", "email": "alice@example.com"},
        "processing": {
            "status": status,
            "agent_response": None,
            "resolved_in_version": resolved_in,
        },
        "review_impact": {
            "questionnaire_update_required": True,
            "existing_answers_must_be_preserved": True,
            "new_questions_require_approval": True,
        },
    }


def _make_fta_analysis(
    ra_id: str = "AIR-RAAML-001",
    exp_id: str = "AIR-EXP-002",
    *,
    yaml_path: str = "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
    transfer_paths: list[str] | None = None,
    element_links: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if transfer_paths is None:
        transfer_paths = [
            (
                "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml"
            )
        ]
    if element_links is None:
        element_links = [
            {
                "element_id": "kernel-panic",
                "link_text": "page_fault_handler",
                "target_kind": "decision",
                "target_id": "ARCH-001",
                "code_target": None,
                "note": "Linked architectural decision.",
            },
            {
                "element_id": "bad-pte",
                "link_text": "mm_walk",
                "target_kind": "component",
                "target_id": None,
                "code_target": {
                    "path": "src/runtime/event_loop.cpp",
                    "lines": "10-40",
                    "symbol": "EventLoop::step",
                    "kind": "method",
                },
                "note": "Primary fault path component.",
            },
        ]
    return {
        "id": ra_id,
        "title": "Kernel panic Fault Tree Analysis",
        "analysis_type": "fta",
        "yaml_path": yaml_path,
        "transfer_yaml_paths": transfer_paths,
        "expansion_request_id": exp_id,
        "summary": "Fault tree for kernel panic and guard-page INHIBIT gate.",
        "unwanted_event": "Kernel panic during page fault handling",
        "component_name": "page_fault_handler",
        "controls_assessed": ["Guard page protection barrier"],
        "targets": [
            {
                "path": "src/runtime/event_loop.cpp",
                "lines": "10-40",
                "symbol": "EventLoop::step",
                "kind": "method",
            }
        ],
        "related_decisions": ["ARCH-001"],
        "element_links": element_links,
        "lifecycle": {
            "review_status": "unreviewed",
            "approval_status": "pending",
            "approved_in_version": None,
        },
        "approvals": [],
        "comments": [],
    }


def _make_fmea_analysis(
    ra_id: str = "AIR-RAAML-002",
    exp_id: str = "AIR-EXP-003",
    *,
    yaml_path: str = (
        "docs/70-validation/raaml/fmea/page-allocator/loss-of-function.yaml"
    ),
    element_links: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if element_links is None:
        element_links = [
            {
                "element_id": "page-allocator",
                "link_text": "mm_alloc",
                "target_kind": "component",
                "target_id": None,
                "code_target": {
                    "path": "src/storage/sqlite_store.cpp",
                    "lines": "1-35",
                    "symbol": "SqliteStore::flush",
                    "kind": "method",
                },
                "note": "Allocator implementation.",
            },
            {
                "element_id": "panic-effect",
                "link_text": "Kernel panics",
                "target_kind": "raaml_analysis",
                "target_id": "AIR-RAAML-001",
                "code_target": None,
                "note": "Cross-link to kernel panic FTA.",
            },
        ]
    return {
        "id": ra_id,
        "title": "Page allocator LossOfFunction FMEA",
        "analysis_type": "fmea",
        "yaml_path": yaml_path,
        "expansion_request_id": exp_id,
        "summary": "FMEA for page-allocator exhaustion and RPN reduction.",
        "component_name": "page-allocator",
        "targets": [
            {
                "path": "src/storage/sqlite_store.cpp",
                "lines": "1-35",
                "symbol": "SqliteStore::flush",
                "kind": "method",
            }
        ],
        "related_decisions": ["ARCH-001"],
        "element_links": element_links,
        "lifecycle": {
            "review_status": "unreviewed",
            "approval_status": "pending",
            "approved_in_version": None,
        },
        "approvals": [],
        "comments": [],
    }


def _populate_sample_repo(repo: Path) -> None:
    """Create stub source files referenced by sample-review.yaml + RAAML."""
    stubs = (
        ("CMakeLists.txt", 60),
        ("src/runtime/event_loop.cpp", 200),
        ("src/runtime/metrics.hpp", 100),
        ("src/parser/json_frame.cpp", 120),
        ("src/storage/sqlite_store.cpp", 140),
        ("docs/architecture.md", 80),
        ("docs/storage.md", 80),
    )
    for rel, num_lines in stubs:
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            "\n".join(f"// line {i}" for i in range(1, num_lines + 1)) + "\n",
            encoding="utf-8",
        )
    ensure_raaml_validation_dir(repo)
    fta_file = (
        repo
        / "docs"
        / "70-validation"
        / "raaml"
        / "fta"
        / "kernel-panic"
        / "panic.yaml"
    )
    sub_file = fta_file.parent / "subtrees" / "allocator-oom.yaml"
    fmea_file = (
        repo
        / "docs"
        / "70-validation"
        / "raaml"
        / "fmea"
        / "page-allocator"
        / "loss-of-function.yaml"
    )
    for path, text in (
        (fta_file, VALID_FTA_YAML),
        (sub_file, VALID_SUBTREE_FTA_YAML),
        (fmea_file, VALID_FMEA_YAML),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _run_evolve(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = evolve_main(argv)
    return rc, out.getvalue(), err.getvalue()


def _run_merge(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = merge_main(argv)
    return rc, out.getvalue(), err.getvalue()


def _run_validate(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = validate_main(argv)
    return rc, out.getvalue(), err.getvalue()


class RaamlHandoverManifestTests(unittest.TestCase):
    """Verify RAAML expansion export and instructions in handover manifests."""

    def test_handover_manifest_exports_raaml_fta_and_fmea_requests(
        self,
    ) -> None:
        doc = _load_sample()
        doc["review_evolution"]["expansion_requests"].extend(
            [_make_raaml_fta_expansion(), _make_raaml_fmea_expansion()]
        )
        frozen = freeze_review_document(doc, timestamp="2026-12-17T09:10:00Z")
        manifest = build_handover_manifest(frozen)

        self.assertTrue(_is_valid_handover_manifest_doc(manifest))
        by_id = {p["id"]: p for p in manifest["pending_expansions"]}

        fta_entry = by_id["AIR-EXP-002"]
        self.assertEqual(fta_entry["type"], "raaml_fta")
        self.assertEqual(fta_entry["raaml_format"], "fta-1.0")
        self.assertEqual(
            fta_entry["raaml_target_dir"],
            "docs/70-validation/raaml/fta/kernel-panic",
        )
        self.assertEqual(
            fta_entry["raaml_request"]["unwanted_event"],
            "Kernel panic during page fault handling",
        )
        self.assertEqual(
            fta_entry["raaml_request"]["controls_to_examine"],
            ["Guard page protection barrier", "Allocator pressure limit"],
        )

        fmea_entry = by_id["AIR-EXP-003"]
        self.assertEqual(fmea_entry["type"], "raaml_fmea")
        self.assertEqual(fmea_entry["raaml_format"], "fmea-1.0")
        self.assertEqual(
            fmea_entry["raaml_target_dir"],
            "docs/70-validation/raaml/fmea/page-allocator",
        )
        self.assertEqual(
            fmea_entry["raaml_request"]["component_name"], "page-allocator"
        )
        self.assertEqual(
            fmea_entry["raaml_request"]["failure_modes"],
            ["LossOfFunction", "DegradationOfFunction"],
        )
        self.assertEqual(
            fmea_entry["raaml_request"]["rpn_scale_note"],
            "SEV 1-10, DET 1-10, OCC probability.",
        )

        joined_instr = "\n".join(manifest["regeneration_instructions"])
        self.assertIn("fta-1.0", joined_instr)
        self.assertIn("fmea-1.0", joined_instr)
        self.assertIn("raaml", joined_instr)
        self.assertIn("docs/70-validation/raaml/", joined_instr)
        self.assertIn("based on OMG RAAML 1.1", joined_instr)
        self.assertNotIn("conform", joined_instr.lower())
        self.assertNotIn("complian", joined_instr.lower())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            frozen_path = tmp_dir / "air-review-v1.0-frozen.yaml"
            frozen_path.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            rc, stdout, stderr = _run_evolve(
                [
                    "handover",
                    str(frozen_path),
                    "-o",
                    str(tmp_dir / "pkg"),
                    "--format",
                    "json",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, stderr)
            cli_manifest = json.loads(stdout)["manifest"]
            self.assertEqual(cli_manifest, manifest)

    def test_handover_default_subdir_and_no_raaml_instructions_when_absent(
        self,
    ) -> None:
        base_doc = _load_sample()
        frozen_no_raaml = freeze_review_document(
            base_doc, timestamp="2026-12-17T09:11:00Z"
        )
        manifest_no_raaml = build_handover_manifest(frozen_no_raaml)
        joined_plain = "\n".join(manifest_no_raaml["regeneration_instructions"])
        self.assertNotIn("fta-1.0", joined_plain)
        self.assertNotIn("fmea-1.0", joined_plain)

        doc_default = _load_sample()
        doc_default["review_evolution"]["expansion_requests"].extend(
            [
                _make_raaml_fta_expansion(subdir=None),
                _make_raaml_fmea_expansion(subdir=None),
            ]
        )
        frozen_def = freeze_review_document(
            doc_default, timestamp="2026-12-17T09:12:00Z"
        )
        mf_def = build_handover_manifest(frozen_def)
        by_id = {p["id"]: p for p in mf_def["pending_expansions"]}
        self.assertEqual(
            by_id["AIR-EXP-002"]["raaml_target_dir"],
            "docs/70-validation/raaml/fta/<topic>",
        )
        self.assertEqual(
            by_id["AIR-EXP-003"]["raaml_target_dir"],
            "docs/70-validation/raaml/fmea/<topic>",
        )


class RaamlRegenerationTests(unittest.TestCase):
    """Verify RAAML regeneration patches, --repo validation, and reports."""

    def test_regenerate_add_and_modify_raaml_with_real_repo_validation(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target-repo"
            _populate_sample_repo(repo)
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)

            v10 = _load_sample()
            v10["review_evolution"]["expansion_requests"].extend(
                [_make_raaml_fta_expansion(), _make_raaml_fmea_expansion()]
            )
            frozen_v10 = freeze_review_document(
                v10, timestamp="2026-12-17T09:20:00Z"
            )
            frozen_v10_path = air_dir / "air-review-v1.0-frozen.yaml"
            frozen_v10_path.write_text(
                yaml.safe_dump(frozen_v10, sort_keys=False), encoding="utf-8"
            )

            patch_v11 = {
                "summary": "Add RAAML FTA and FMEA analyses.",
                "add_raaml_analyses": [
                    _make_fta_analysis(),
                    _make_fmea_analysis(),
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-002",
                        "status": "resolved",
                        "agent_response": "Added kernel panic FTA YAML.",
                    },
                    {
                        "id": "AIR-EXP-003",
                        "status": "resolved",
                        "agent_response": "Added page-allocator FMEA YAML.",
                    },
                ],
            }
            patch_v11_path = repo / "patch-v1.1.yaml"
            patch_v11_path.write_text(
                yaml.safe_dump(patch_v11, sort_keys=False), encoding="utf-8"
            )
            v11_path = air_dir / "air-review-v1.1.yaml"

            rc, stdout, stderr = _run_evolve(
                [
                    "regenerate",
                    str(frozen_v10_path),
                    str(patch_v11_path),
                    "-o",
                    str(v11_path),
                    "--repo",
                    str(repo),
                    "--timestamp",
                    "2026-12-17T09:30:00Z",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, stderr)
            reg_out = json.loads(stdout)
            report_v11 = reg_out["change_report"]
            self.assertIn("AIR-RAAML-001", report_v11["diagrams_changed"])
            self.assertIn("AIR-RAAML-002", report_v11["diagrams_changed"])
            self.assertIn(
                "AIR-RAAML-001:docs/70-validation/raaml/fta/kernel-panic/"
                "panic.yaml",
                report_v11["evidence_added"],
            )
            self.assertIn(
                "AIR-RAAML-001:docs/70-validation/raaml/fta/kernel-panic/"
                "subtrees/allocator-oom.yaml",
                report_v11["evidence_added"],
            )
            self.assertIn(
                "AIR-RAAML-002:docs/70-validation/raaml/fmea/page-allocator/"
                "loss-of-function.yaml",
                report_v11["evidence_added"],
            )
            self.assertEqual(
                report_v11["outstanding_expansion_requests"], ["AIR-EXP-001"]
            )

            # Independently verify with validate_review.py --previous --repo
            rc_val, _, err_val = _run_validate(
                [
                    str(v11_path),
                    "--previous",
                    str(frozen_v10_path),
                    "--repo",
                    str(repo),
                ]
            )
            self.assertEqual(rc_val, 0, err_val)

            # Now simulate reviewer approval on AIR-RAAML-001 and comment on
            # AIR-RAAML-002, then freeze and run cycle 2 (v1.1 -> v1.2).
            v11 = yaml.safe_load(v11_path.read_text(encoding="utf-8"))
            ra1 = v11["raaml_analyses"][0]
            ra1["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.1",
            }
            ra1["approvals"] = [
                {
                    "id": "APP-RAAML-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "decided_at": "2026-12-17T09:35:00Z",
                    "approved_in_version": "1.1",
                }
            ]
            ra1["comments"] = [
                {
                    "id": "CMT-RAAML-1",
                    "author": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "created_at": "2026-12-17T09:35:00Z",
                    "text": "Verified guard-page INHIBIT barrier.",
                }
            ]
            ra2 = v11["raaml_analyses"][1]
            ra2["comments"] = [
                {
                    "id": "CMT-RAAML-2",
                    "author": {
                        "name": "Bob Engineer",
                        "email": "bob@example.com",
                    },
                    "created_at": "2026-12-17T09:36:00Z",
                    "text": "Check premitigation RPN scale.",
                }
            ]
            frozen_v11 = freeze_review_document(
                v11, timestamp="2026-12-17T09:40:00Z"
            )
            frozen_v11_path = air_dir / "air-review-v1.1-frozen.yaml"
            frozen_v11_path.write_text(
                yaml.safe_dump(frozen_v11, sort_keys=False), encoding="utf-8"
            )

            patch_v12 = {
                "summary": "Update RAAML summaries and request FTA reapproval.",
                "modify_raaml_analyses": [
                    {
                        "id": "AIR-RAAML-001",
                        "summary": "Updated FTA summary with OOM controls.",
                        "append_controls_assessed": [
                            "Allocator pressure limit"
                        ],
                        "append_element_links": [
                            {
                                "element_id": "top-gate",
                                "link_text": "guard is disabled",
                                "target_kind": "decision",
                                "target_id": "TECH-001",
                                "code_target": None,
                                "note": "Build flag control.",
                            }
                        ],
                        "require_reapproval": True,
                    },
                    {
                        "id": "AIR-RAAML-002",
                        "summary": "Clarified page-allocator RPN narrative.",
                    },
                ],
            }
            v12, report_v12 = regenerate_review_document(
                frozen_v11,
                patch_v12,
                timestamp="2026-12-17T09:50:00Z",
                repo=repo,
            )
            v12_path = air_dir / "air-review-v1.2.yaml"
            v12_path.write_text(
                yaml.safe_dump(v12, sort_keys=False), encoding="utf-8"
            )

            by_id_v12 = {r["id"]: r for r in v12["raaml_analyses"]}
            r1 = by_id_v12["AIR-RAAML-001"]
            self.assertEqual(
                r1["lifecycle"]["review_status"], "needs_reapproval"
            )
            self.assertEqual(r1["lifecycle"]["approval_status"], "pending")
            self.assertIsNone(r1["lifecycle"]["approved_in_version"])
            self.assertEqual(r1["approvals"][0]["status"], "pending")
            self.assertIsNone(r1["approvals"][0]["approved_in_version"])
            self.assertEqual(r1["comments"], ra1["comments"])
            self.assertEqual(
                r1["controls_assessed"],
                ["Guard page protection barrier", "Allocator pressure limit"],
            )
            self.assertEqual(len(r1["element_links"]), 3)

            r2 = by_id_v12["AIR-RAAML-002"]
            self.assertEqual(r2["comments"], ra2["comments"])
            self.assertEqual(r2["lifecycle"]["approval_status"], "pending")

            self.assertIn("AIR-RAAML-001", report_v12["diagrams_changed"])
            self.assertIn("AIR-RAAML-002", report_v12["diagrams_changed"])
            self.assertIn(
                "AIR-RAAML-001", report_v12["decisions_requiring_reapproval"]
            )
            self.assertNotIn(
                "AIR-RAAML-002", report_v12["decisions_requiring_reapproval"]
            )
            self.assertIn("AIR-RAAML-001", report_v12["answers_preserved"])
            self.assertIn("AIR-RAAML-002", report_v12["answers_preserved"])

            rc_val2, _, err_val2 = _run_validate(
                [
                    str(v12_path),
                    "--previous",
                    str(frozen_v11_path),
                    "--repo",
                    str(repo),
                ]
            )
            self.assertEqual(rc_val2, 0, err_val2)

            # Verify diff CLI reports identical RAAML change_report fields
            rc_diff, out_diff, err_diff = _run_evolve(
                ["diff", str(frozen_v11_path), str(v12_path), "--json"]
            )
            self.assertEqual(rc_diff, 0, err_diff)
            diff_report = json.loads(out_diff)
            self.assertEqual(diff_report, report_v12)

    def test_regenerate_rejects_forbidden_raaml_fields_and_bad_patches(
        self,
    ) -> None:
        base = _load_sample()
        base["review_evolution"]["expansion_requests"].append(
            _make_raaml_fta_expansion()
        )
        base["raaml_analyses"] = [_make_fta_analysis()]
        frozen = freeze_review_document(base, timestamp="2026-12-17T10:00:00Z")

        # Reject each protected field in modify_raaml_analyses
        for forbidden_key, forbidden_val in (
            ("approvals", []),
            ("comments", []),
            (
                "lifecycle",
                {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.1",
                },
            ),
            ("expansion_request_id", "AIR-EXP-001"),
        ):
            with (
                self.subTest(forbidden_key=forbidden_key),
                self.assertRaisesRegex(ValueError, forbidden_key),
            ):
                regenerate_review_document(
                    frozen,
                    {
                        "modify_raaml_analyses": [
                            {
                                "id": "AIR-RAAML-001",
                                forbidden_key: forbidden_val,
                            }
                        ]
                    },
                )

        # Reject unknown key, unknown ID, and non-list append_*
        with self.assertRaisesRegex(ValueError, "Unknown keys"):
            regenerate_review_document(
                frozen,
                {
                    "modify_raaml_analyses": [
                        {"id": "AIR-RAAML-001", "bogus_field": True}
                    ]
                },
            )
        with self.assertRaisesRegex(ValueError, "unknown 'AIR-RAAML-999'"):
            regenerate_review_document(
                frozen,
                {
                    "modify_raaml_analyses": [
                        {"id": "AIR-RAAML-999", "summary": "Nope"}
                    ]
                },
            )
        with self.assertRaisesRegex(TypeError, "must be a list"):
            regenerate_review_document(
                frozen,
                {
                    "modify_raaml_analyses": [
                        {
                            "id": "AIR-RAAML-001",
                            "append_controls_assessed": "not-a-list",
                        }
                    ]
                },
            )

        # Reject modifying an already superseded RAAML analysis
        sup_doc = copy.deepcopy(base)
        sup_doc["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "superseded",
            "approval_status": "superseded",
            "approved_in_version": None,
        }
        frozen_sup = freeze_review_document(
            sup_doc, timestamp="2026-12-17T10:01:00Z"
        )
        with self.assertRaisesRegex(ValueError, "superseded"):
            regenerate_review_document(
                frozen_sup,
                {
                    "modify_raaml_analyses": [
                        {"id": "AIR-RAAML-001", "summary": "Illegal edit"}
                    ]
                },
            )

        # Reject duplicate IDs and fabricated approvals or comments in
        # add_raaml_analyses
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                frozen, {"add_raaml_analyses": [_make_fta_analysis()]}
            )

        bad_approved = _make_fta_analysis(ra_id="AIR-RAAML-002")
        bad_approved["approvals"] = [
            {
                "id": "APP-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-17T10:00:00Z",
                "approved_in_version": "1.1",
            }
        ]
        with self.assertRaisesRegex(ValueError, "pre-filled approvals"):
            regenerate_review_document(
                frozen, {"add_raaml_analyses": [bad_approved]}
            )

        bad_commented = _make_fta_analysis(ra_id="AIR-RAAML-002")
        bad_commented["comments"] = [
            {
                "id": "CMT-1",
                "author": {"name": "Alice", "email": "alice@example.com"},
                "created_at": "2026-12-17T10:00:00Z",
                "text": "Fabricated",
            }
        ]
        with self.assertRaisesRegex(ValueError, "pre-filled comments"):
            regenerate_review_document(
                frozen, {"add_raaml_analyses": [bad_commented]}
            )

        bad_lc = _make_fta_analysis(ra_id="AIR-RAAML-002")
        bad_lc["lifecycle"]["approval_status"] = "approved"
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(frozen, {"add_raaml_analyses": [bad_lc]})

        bad_rev = _make_fta_analysis(ra_id="AIR-RAAML-002")
        bad_rev["lifecycle"]["review_status"] = "reviewed"
        with self.assertRaisesRegex(ValueError, "review_status 'unreviewed'"):
            regenerate_review_document(
                frozen, {"add_raaml_analyses": [bad_rev]}
            )

        with self.assertRaisesRegex(TypeError, "add_raaml_analyses"):
            regenerate_review_document(frozen, {"add_raaml_analyses": "bad"})
        with self.assertRaisesRegex(TypeError, "modify_raaml_analyses"):
            regenerate_review_document(frozen, {"modify_raaml_analyses": "bad"})

    def test_regenerate_with_repo_rejects_invalid_raaml_files_and_links(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target-repo"
            _populate_sample_repo(repo)
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)

            v10 = _load_sample()
            v10["review_evolution"]["expansion_requests"].extend(
                [_make_raaml_fta_expansion(), _make_raaml_fmea_expansion()]
            )
            frozen = freeze_review_document(
                v10, timestamp="2026-12-17T10:10:00Z"
            )
            frozen_path = air_dir / "air-review-v1.0-frozen.yaml"
            frozen_path.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )

            # 1. Invalid closed RAAML YAML (extra custom key rejected by raaml)
            bad_fta = (
                repo
                / "docs"
                / "70-validation"
                / "raaml"
                / "fta"
                / "kernel-panic"
                / "bad-closed.yaml"
            )
            bad_fta.write_text(
                VALID_FTA_YAML + "air_custom_link: forbidden\n",
                encoding="utf-8",
            )
            patch_bad_yaml = {
                "add_raaml_analyses": [
                    _make_fta_analysis(
                        yaml_path=(
                            "docs/70-validation/raaml/fta/kernel-panic/"
                            "bad-closed.yaml"
                        )
                    )
                ]
            }
            patch_path = repo / "patch-bad.yaml"
            patch_path.write_text(
                yaml.safe_dump(patch_bad_yaml, sort_keys=False),
                encoding="utf-8",
            )
            out_path = air_dir / "air-review-v1.1-bad.yaml"
            rc, _, stderr = _run_evolve(
                [
                    "regenerate",
                    str(frozen_path),
                    str(patch_path),
                    "-o",
                    str(out_path),
                    "--repo",
                    str(repo),
                ]
            )
            self.assertEqual(rc, 1)
            self.assertIn("RAAML validation failed", stderr)
            self.assertNotIn(str(Path.home().resolve()), stderr)
            self.assertFalse(out_path.exists())

            # 2. Format mismatch: fmea analysis pointing to fta-1.0 file
            with self.assertRaisesRegex(ValueError, "fmea-1.0"):
                regenerate_review_document(
                    frozen,
                    {
                        "add_raaml_analyses": [
                            _make_fmea_analysis(
                                yaml_path=(
                                    "docs/70-validation/raaml/fta/"
                                    "kernel-panic/panic.yaml"
                                ),
                                element_links=[],
                            )
                        ]
                    },
                    repo=repo,
                )

            # 3. Element link pointing to nonexistent RAAML element_id
            bad_link_ra = _make_fta_analysis(
                element_links=[
                    {
                        "element_id": "nonexistent-node",
                        "link_text": "missing",
                        "target_kind": "decision",
                        "target_id": "ARCH-001",
                        "code_target": None,
                    }
                ]
            )
            with self.assertRaisesRegex(ValueError, "nonexistent-node"):
                regenerate_review_document(
                    frozen,
                    {"add_raaml_analyses": [bad_link_ra]},
                    repo=repo,
                )

            # 4. TransferIn subtree missing transferOut: true
            sub_file = (
                repo
                / "docs"
                / "70-validation"
                / "raaml"
                / "fta"
                / "kernel-panic"
                / "subtrees"
                / "allocator-oom.yaml"
            )
            sub_file.write_text(
                VALID_SUBTREE_FTA_YAML.replace(
                    "transferOut: true", "transferOut: false"
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "transferOut"):
                regenerate_review_document(
                    frozen,
                    {"add_raaml_analyses": [_make_fta_analysis()]},
                    repo=repo,
                )

            # 5. Invalid --raaml-bin fails cleanly without $HOME exposure
            sub_file.write_text(VALID_SUBTREE_FTA_YAML, encoding="utf-8")
            patch_good_path = repo / "patch-good.yaml"
            patch_good_path.write_text(
                yaml.safe_dump(
                    {"add_raaml_analyses": [_make_fta_analysis()]},
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            missing_bin = Path.home() / "nonexistent-raaml-bin"
            rc_bin, _, err_bin = _run_evolve(
                [
                    "regenerate",
                    str(frozen_path),
                    str(patch_good_path),
                    "-o",
                    str(out_path),
                    "--repo",
                    str(repo),
                    "--raaml-bin",
                    str(missing_bin),
                ]
            )
            self.assertEqual(rc_bin, 1)
            self.assertIn("RAAML validation failed", err_bin)
            self.assertNotIn(str(Path.home().resolve()), err_bin)
            self.assertFalse(out_path.exists())

            # 6. Unchanged RAAML analysis does not appear in diagrams_changed
            v11, _ = regenerate_review_document(
                frozen,
                {"add_raaml_analyses": [_make_fta_analysis()]},
                timestamp="2026-12-17T10:15:00Z",
                repo=repo,
            )
            noop_report = compute_change_report(v11, copy.deepcopy(v11))
            self.assertEqual(noop_report["diagrams_changed"], [])
            self.assertEqual(noop_report["evidence_added"], [])


class RaamlMergeReviewsTests(unittest.TestCase):
    """Verify multi-reviewer YAML merging for raaml_analyses[]."""

    def _base_with_raaml(self) -> dict[str, Any]:
        doc = _load_sample()
        doc["review_evolution"]["expansion_requests"].extend(
            [
                _make_raaml_fta_expansion(status="resolved", resolved_in="1.0"),
                _make_raaml_fmea_expansion(
                    status="resolved", resolved_in="1.0"
                ),
            ]
        )
        doc["raaml_analyses"] = [_make_fta_analysis()]
        return doc

    def test_merge_preserves_multi_reviewer_raaml_approvals_and_comments(
        self,
    ) -> None:
        alice = self._base_with_raaml()
        bob = self._base_with_raaml()

        shared_cmt = {
            "id": "CMT-SHARED",
            "author": {"name": "Alice Reviewer", "email": "alice@example.com"},
            "created_at": "2026-12-17T10:00:00Z",
            "text": "Shared initial note.",
        }
        alice["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        alice["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-1",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:05:00Z",
                "approved_in_version": "1.0",
            }
        ]
        alice["raaml_analyses"][0]["comments"] = [
            copy.deepcopy(shared_cmt),
            {
                "id": "CMT-1",
                "author": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "created_at": "2026-12-17T10:05:00Z",
                "text": "Alice approved FTA.",
            },
        ]

        # Bob is on v1.1 (also has AIR-RAAML-002) and approves AIR-RAAML-001
        bob["review"]["version"] = "1.1"
        bob["review"]["updated_at"] = "2026-12-17T10:15:00Z"
        bob["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-17T10:10:00Z",
                "summary": "Added FMEA.",
            }
        )
        bob["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.1",
        }
        bob["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-1",
                "reviewer": {
                    "name": "Bob Engineer",
                    "email": "bob@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:15:00Z",
                "approved_in_version": "1.1",
            }
        ]
        bob["raaml_analyses"][0]["comments"] = [
            copy.deepcopy(shared_cmt),
            {
                "id": "CMT-1",
                "author": {"name": "Bob Engineer", "email": "bob@example.com"},
                "created_at": "2026-12-17T10:15:00Z",
                "text": "Bob confirmed INHIBIT gate.",
            },
        ]
        bob["raaml_analyses"].append(_make_fmea_analysis())

        merged, conflicts = merge_review_documents([alice, bob])
        self.assertEqual(conflicts, [])
        self.assertEqual(validate_review_data(merged), [])

        by_id = {r["id"]: r for r in merged["raaml_analyses"]}
        self.assertEqual(set(by_id.keys()), {"AIR-RAAML-001", "AIR-RAAML-002"})
        ra1 = by_id["AIR-RAAML-001"]
        self.assertEqual(
            {a["reviewer"]["email"] for a in ra1["approvals"]},
            {"alice@example.com", "bob@example.com"},
        )
        # Colliding APP-1 / CMT-1 IDs disambiguated, shared comment deduplicated
        self.assertEqual(len({a["id"] for a in ra1["approvals"]}), 2)
        self.assertEqual(len(ra1["comments"]), 3)
        self.assertEqual(len({c["id"] for c in ra1["comments"]}), 3)
        self.assertEqual(ra1["lifecycle"]["approval_status"], "approved")
        self.assertEqual(ra1["lifecycle"]["approved_in_version"], "1.1")

        # Reviews without raaml_analyses must not gain an empty key
        plain_a = _load_sample()
        plain_b = _load_sample()
        plain_merged, plain_conf = merge_review_documents([plain_a, plain_b])
        self.assertEqual(plain_conf, [])
        self.assertNotIn("raaml_analyses", plain_merged)

    def test_merge_reports_conflicting_raaml_approvals_and_allow_conflicts(
        self,
    ) -> None:
        alice = self._base_with_raaml()
        bob = self._base_with_raaml()

        alice["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        alice["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-A",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:20:00Z",
                "approved_in_version": "1.0",
            }
        ]
        bob["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "rejected",
            "approved_in_version": None,
        }
        bob["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-B",
                "reviewer": {
                    "name": "Bob Engineer",
                    "email": "bob@example.com",
                },
                "status": "rejected",
                "decided_at": "2026-12-17T10:25:00Z",
                "approved_in_version": None,
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            p_a = Path(tmp) / "alice.yaml"
            p_b = Path(tmp) / "bob.yaml"
            p_out = Path(tmp) / "merged.yaml"
            p_a.write_text(
                yaml.safe_dump(alice, sort_keys=False), encoding="utf-8"
            )
            p_b.write_text(
                yaml.safe_dump(bob, sort_keys=False), encoding="utf-8"
            )

            rc1, out1, _ = _run_merge(
                [str(p_a), str(p_b), "-o", str(p_out), "--json"]
            )
            self.assertEqual(rc1, 1)
            self.assertFalse(p_out.exists())
            rep1 = json.loads(out1)
            self.assertFalse(rep1["merged"])
            self.assertTrue(
                any("AIR-RAAML-001" in c for c in rep1["conflicts"])
            )

            rc2, _, err2 = _run_merge(
                [str(p_a), str(p_b), "-o", str(p_out), "--allow-conflicts"]
            )
            self.assertEqual(rc2, 0, err2)
            self.assertTrue(p_out.is_file())
            merged = yaml.safe_load(p_out.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(merged), [])
            ra1 = merged["raaml_analyses"][0]
            self.assertEqual(
                ra1["lifecycle"]["review_status"], "needs_reapproval"
            )
            self.assertEqual(ra1["lifecycle"]["approval_status"], "pending")
            self.assertIsNone(ra1["lifecycle"]["approved_in_version"])
            by_email = {a["reviewer"]["email"]: a for a in ra1["approvals"]}
            self.assertEqual(by_email["alice@example.com"]["status"], "pending")
            self.assertEqual(by_email["bob@example.com"]["status"], "rejected")

    def test_merge_reports_incompatible_raaml_identity_and_approved_content(
        self,
    ) -> None:
        # 1. Incompatible yaml_path even when unapproved
        a1 = self._base_with_raaml()
        b1 = self._base_with_raaml()
        b1["raaml_analyses"][0]["yaml_path"] = (
            "docs/70-validation/raaml/fta/kernel-panic/other.yaml"
        )
        _, conf1 = merge_review_documents([a1, b1])
        self.assertTrue(any("AIR-RAAML-001" in c for c in conf1))

        # 2. Incompatible analysis_type (fta vs fmea) even when unapproved
        a2 = self._base_with_raaml()
        b2 = self._base_with_raaml()
        b2["raaml_analyses"][0] = _make_fmea_analysis(
            ra_id="AIR-RAAML-001", exp_id="AIR-EXP-003", element_links=[]
        )
        _, conf2 = merge_review_documents([a2, b2])
        self.assertTrue(any("AIR-RAAML-001" in c for c in conf2))

        # 3. Incompatible yaml_sha256
        a3 = self._base_with_raaml()
        b3 = self._base_with_raaml()
        a3["raaml_analyses"][0]["yaml_sha256"] = "a" * 64
        b3["raaml_analyses"][0]["yaml_sha256"] = "b" * 64
        _, conf3 = merge_review_documents([a3, b3])
        self.assertTrue(any("AIR-RAAML-001" in c for c in conf3))

        # 4. Incompatible summary/content across approved inputs
        a4 = self._base_with_raaml()
        b4 = self._base_with_raaml()
        for doc, email, summary in (
            (a4, "alice@example.com", "Original FTA summary."),
            (b4, "bob@example.com", "Edited FTA summary."),
        ):
            doc["raaml_analyses"][0]["summary"] = summary
            doc["raaml_analyses"][0]["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.0",
            }
            doc["raaml_analyses"][0]["approvals"] = [
                {
                    "id": f"APP-{email}",
                    "reviewer": {"name": email, "email": email},
                    "status": "approved",
                    "decided_at": "2026-12-17T10:30:00Z",
                    "approved_in_version": "1.0",
                }
            ]
        self.assertNotEqual(
            compute_raaml_analysis_sha256(a4["raaml_analyses"][0]),
            compute_raaml_analysis_sha256(b4["raaml_analyses"][0]),
        )
        _, conf4 = merge_review_documents([a4, b4])
        self.assertTrue(any("AIR-RAAML-001" in c for c in conf4))

        # 5. Incompatible approved vs needs_reapproval
        a5 = self._base_with_raaml()
        b5 = self._base_with_raaml()
        a5["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        a5["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-A5",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-17T10:35:00Z",
                "approved_in_version": "1.0",
            }
        ]
        b5["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "needs_reapproval",
            "approval_status": "pending",
            "approved_in_version": None,
        }
        _, conf5 = merge_review_documents([a5, b5])
        self.assertTrue(any("AIR-RAAML-001" in c for c in conf5))

    def test_merge_three_reviewers_and_rejection_over_pending(self) -> None:
        alice = self._base_with_raaml()
        bob = self._base_with_raaml()
        carol = self._base_with_raaml()

        alice["review"]["updated_at"] = "2026-12-17T10:42:00Z"
        bob["review"]["updated_at"] = "2026-12-17T10:41:00Z"
        carol["review"]["updated_at"] = "2026-12-17T10:40:00Z"

        for doc, name, email, status, ver in (
            (alice, "Alice", "alice@example.com", "approved", "1.0"),
            (bob, "Bob", "bob@example.com", "rejected", None),
            (carol, "Carol", "carol@example.com", "approved", "1.0"),
        ):
            doc["raaml_analyses"][0]["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": status,
                "approved_in_version": ver,
            }
            doc["raaml_analyses"][0]["approvals"] = [
                {
                    "id": f"APP-{name}",
                    "reviewer": {"name": name, "email": email},
                    "status": status,
                    "decided_at": "2026-12-17T10:40:00Z",
                    "approved_in_version": ver,
                }
            ]

        _, conf = merge_review_documents([alice, bob, carol])
        self.assertEqual(len(conf), 1)
        self.assertIn("AIR-RAAML-001", conf[0])

        merged_ac, conf_ac = merge_review_documents(
            [alice, bob, carol], allow_conflicts=True
        )
        self.assertEqual(len(conf_ac), 1)
        self.assertEqual(validate_review_data(merged_ac), [])
        by_email = {
            a["reviewer"]["email"]: a["status"]
            for a in merged_ac["raaml_analyses"][0]["approvals"]
        }
        self.assertEqual(
            by_email,
            {
                "alice@example.com": "pending",
                "bob@example.com": "rejected",
                "carol@example.com": "pending",
            },
        )

        # Pending + rejected (no approved entries) preserves rejection cleanly
        pending_doc = self._base_with_raaml()
        pending_doc["review"]["updated_at"] = "2026-12-17T10:45:00Z"
        merged_pr, conf_pr = merge_review_documents([pending_doc, bob])
        self.assertEqual(conf_pr, [])
        self.assertEqual(validate_review_data(merged_pr), [])
        self.assertEqual(
            merged_pr["raaml_analyses"][0]["lifecycle"]["approval_status"],
            "rejected",
        )

    def test_merge_approved_review_clears_review_approval_on_raaml_diff(
        self,
    ) -> None:
        a = self._base_with_raaml()
        b = self._base_with_raaml()
        b["raaml_analyses"].append(_make_fmea_analysis())

        for doc, name, email in (
            (a, "Alice", "alice@example.com"),
            (b, "Bob", "bob@example.com"),
        ):
            for dec in doc["decisions"]:
                if dec["lifecycle"]["approval_status"] != "approved":
                    dec["human_decision"]["disposition"] = "accept_existing"
                    dec["human_decision"]["selected_option_id"] = dec[
                        "current_implementation"
                    ]["option_id"]
                    dec["human_decision"]["approvals"] = [
                        {
                            "id": f"APP-{dec['id']}-{name}",
                            "reviewer": {"name": name, "email": email},
                            "disposition": "accept_existing",
                            "selected_option_id": dec["current_implementation"][
                                "option_id"
                            ],
                            "custom_solution": None,
                            "decided_at": "2026-12-17T10:50:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    ]
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.0"
            for req in doc["review_evolution"]["expansion_requests"]:
                req["processing"]["status"] = "resolved"
                req["processing"]["resolved_in_version"] = "1.0"
            doc["review_evolution"]["status"] = "completed"
            doc["review"]["status"] = "approved"
            doc["review"]["approvals"] = [
                {
                    "reviewer": {"name": name, "email": email},
                    "approved_at": "2026-12-17T10:55:00Z",
                    "approved_version": "1.0",
                }
            ]
            doc["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(doc)
            )

        self.assertNotEqual(
            compute_review_body_sha256(a), compute_review_body_sha256(b)
        )
        # Superset case: Bob approved the full merged body (FTA + FMEA), while
        # Alice only approved FTA, so Alice's review approval is dropped.
        merged_sub, conf_sub = merge_review_documents([a, b])
        self.assertEqual(conf_sub, [])
        self.assertEqual(validate_review_data(merged_sub), [])
        self.assertEqual(
            [
                ap["reviewer"]["email"]
                for ap in merged_sub["review"]["approvals"]
            ],
            ["bob@example.com"],
        )

        # Disjoint case: Alice approved only FTA and Bob approved only FMEA, so
        # neither approved the merged body -> review becomes in_progress.
        b_only_fmea = copy.deepcopy(b)
        b_only_fmea["raaml_analyses"] = [_make_fmea_analysis(element_links=[])]
        b_only_fmea["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(b_only_fmea)
        )
        merged, conf = merge_review_documents([a, b_only_fmea])
        self.assertEqual(conf, [])
        self.assertEqual(validate_review_data(merged), [])
        self.assertEqual(merged["review"]["status"], "in_progress")
        self.assertEqual(merged["review"]["approvals"], [])


if __name__ == "__main__":
    unittest.main()
