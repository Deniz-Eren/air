##
# @file     test_evolve_review.py
# @brief    Unit and lifecycle tests for AIR freeze, handover, and regeneration
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for tools/air/evolve_review.py freeze, handover, diff, regenerate."""

# need:: VER_EVOLUTION_0001
# need:: VER_EVOLUTION_0002

from __future__ import annotations

import copy
import io
import json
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

from evolve_review import (
    build_handover_manifest,
    compute_change_report,
    export_handover_package,
    freeze_review_document,
    increment_review_version,
    regenerate_review_document,
)
from evolve_review import main as evolve_main
from merge_reviews import merge_review_documents
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import main as verify_approvals_main

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _make_decision(
    dec_id: str,
    domain: str,
    section: str,
    title: str,
    *,
    version: str = "1.0",
    approved: bool = False,
) -> dict[str, Any]:
    dec: dict[str, Any] = {
        "id": dec_id,
        "domain": domain,
        "section": section,
        "title": title,
        "question": f"How should {title.lower()} be structured?",
        "context": f"Current implementation context for {dec_id}.",
        "why_it_matters": f"Reliability impact for {dec_id}.",
        "current_implementation": {
            "summary": f"Existing mechanism for {dec_id}.",
            "option_id": "opt_existing",
            "spans_multiple": False,
        },
        "evidence": [
            {
                "path": f"src/{domain}/{dec_id.lower()}.cpp",
                "lines": "10-40",
                "symbol": f"{dec_id.replace('-', '_')}::run",
                "kind": "source",
                "summary": "Primary implementation path.",
            }
        ],
        "documented_intention": "Keep deterministic lifecycle.",
        "inferred_rationale": "Simple initial setup.",
        "confidence": "verified",
        "options": [
            {
                "id": "opt_existing",
                "label": "Keep existing approach",
                "summary": "Preserve current implementation.",
                "advantages": ["Zero migration cost"],
                "disadvantages": ["Manual cleanup risk"],
                "consequences": "Current cleanup behavior stays unchanged.",
            },
            {
                "id": "opt_raii",
                "label": "Adopt scoped RAII ownership",
                "summary": "Use scoped handles for deterministic release.",
                "advantages": ["Leak-free teardown"],
                "disadvantages": ["Refactor call sites"],
                "consequences": "Call sites adopt RAII handle wrappers.",
            },
        ],
        "recommendation": {
            "option_id": "opt_raii",
            "rationale": "Deterministic cleanup prevents handle leaks.",
            "subjective_tradeoff": False,
        },
        "consequences": {
            "accept_existing": "Manual teardown stays error-prone.",
            "change": "Call sites move to scoped handle types.",
        },
        "diagrams": [],
        "architecture_comparison": None,
        "human_decision": {
            "disposition": "accept_existing" if approved else "pending",
            "selected_option_id": "opt_existing" if approved else None,
            "custom_solution": None,
            "additional_requirements": [],
            "approvals": (
                [
                    {
                        "id": f"APP-{dec_id}-1",
                        "reviewer": {
                            "name": "Alice Reviewer",
                            "email": "alice@example.com",
                        },
                        "disposition": "accept_existing",
                        "selected_option_id": "opt_existing",
                        "custom_solution": None,
                        "decided_at": "2026-12-13T10:25:00Z",
                        "approved_in_version": version,
                        "status": "approved",
                    }
                ]
                if approved
                else []
            ),
            "comments": (
                [
                    {
                        "id": f"CMT-{dec_id}-1",
                        "author": {
                            "name": "Alice Reviewer",
                            "email": "alice@example.com",
                        },
                        "created_at": "2026-12-13T10:25:00Z",
                        "text": "Keep existing for now.",
                    }
                ]
                if approved
                else []
            ),
        },
        "relationships": {
            "depends_on": [],
            "impacts": [],
            "related_decisions": [],
            "related_requirements": [],
            "related_components": [],
        },
        "lifecycle": {
            "review_status": "reviewed" if approved else "unreviewed",
            "approval_status": "approved" if approved else "pending",
            "approved_in_version": version if approved else None,
            "superseded_by": None,
            "introduced_in_version": version,
            "last_modified_in_version": version,
        },
    }
    return dec


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = evolve_main(argv)
    return rc, out.getvalue(), err.getvalue()


class EvolutionWorkflowTests(unittest.TestCase):
    """Verify AIR freeze, handover packages, diff, and safe regeneration."""

    def test_increment_review_version(self) -> None:
        self.assertEqual(increment_review_version("1.0"), "1.1")
        self.assertEqual(increment_review_version("1.9"), "1.10")
        self.assertEqual(increment_review_version("2.3.4"), "2.4.0")
        with self.assertRaises(ValueError):
            increment_review_version("invalid")

    def test_freeze_seals_sha256_and_writes_handover_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_yaml = tmp_dir / "air-review-v1.0.yaml"
            frozen_yaml = tmp_dir / "air-review-v1.0-frozen.yaml"
            manifest_yaml = tmp_dir / "air-review-v1.0-manifest.yaml"
            shutil.copyfile(SAMPLE_PATH, src_yaml)

            rc, stdout, stderr = _run_cli(
                [
                    "freeze",
                    str(src_yaml),
                    "-o",
                    str(frozen_yaml),
                    "--manifest",
                    str(manifest_yaml),
                    "--timestamp",
                    "2026-12-14T11:00:00Z",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, stderr)
            summary = json.loads(stdout)
            self.assertEqual(summary["status"], "frozen")
            self.assertEqual(summary["pending_expansion_ids"], ["AIR-EXP-001"])

            frozen = yaml.safe_load(frozen_yaml.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(frozen), [])
            self.assertEqual(frozen["review"]["status"], "frozen")
            self.assertEqual(frozen["review_evolution"]["status"], "frozen")
            self.assertEqual(
                frozen["review_evolution"]["frozen_at"], "2026-12-14T11:00:00Z"
            )
            expected_sha = compute_content_sha256(frozen)
            self.assertEqual(
                frozen["review"]["integrity"]["content_sha256"], expected_sha
            )

            manifest = yaml.safe_load(manifest_yaml.read_text(encoding="utf-8"))
            self.assertEqual(manifest["handover_type"], "air_review_evolution")
            self.assertEqual(manifest["review_version"], "1.0")
            self.assertEqual(manifest["suggested_next_version"], "1.1")
            self.assertEqual(manifest["content_sha256"], expected_sha)
            self.assertEqual(manifest["pending_expansion_ids"], ["AIR-EXP-001"])
            self.assertEqual(len(manifest["pending_expansions"]), 1)
            self.assertTrue(manifest["regeneration_instructions"])

    def test_freeze_rejects_missing_commit_ref_and_zero_expansions(
        self,
    ) -> None:
        no_commit = _load_sample()
        no_commit["project"]["commit_ref"] = ""
        with self.assertRaisesRegex(ValueError, "commit_ref"):
            freeze_review_document(no_commit)

        no_exp = _load_sample()
        no_exp["review_evolution"]["expansion_requests"][0]["processing"][
            "status"
        ] = "resolved"
        no_exp["review_evolution"]["expansion_requests"][0]["processing"][
            "resolved_in_version"
        ] = "1.0"
        with self.assertRaisesRegex(ValueError, "expansion request"):
            freeze_review_document(no_exp)

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad.yaml"
            bad_path.write_text(
                yaml.safe_dump(no_exp, sort_keys=False), encoding="utf-8"
            )
            rc, _, stderr = _run_cli(["freeze", str(bad_path)])
            self.assertEqual(rc, 1)
            self.assertIn("expansion request", stderr)

    def test_handover_package_export_and_tamper_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Reject non-frozen YAML
            rc_nf, _, err_nf = _run_cli(["handover", str(SAMPLE_PATH)])
            self.assertEqual(rc_nf, 1)
            self.assertIn("frozen", err_nf)

            # Freeze and export handover package in YAML and JSON formats
            frozen = freeze_review_document(
                _load_sample(), timestamp="2026-12-14T11:05:00Z"
            )
            frozen_src = tmp_dir / "source-frozen.yaml"
            frozen_src.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            pkg_dir = tmp_dir / "pkg"
            rc, stdout, stderr = _run_cli(
                [
                    "handover",
                    str(frozen_src),
                    "-o",
                    str(pkg_dir),
                    "--format",
                    "json",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, stderr)
            payload = json.loads(stdout)
            self.assertTrue(Path(payload["frozen_yaml"]).is_file())
            manifest_path = Path(payload["manifest_path"])
            self.assertTrue(manifest_path.is_file())
            self.assertEqual(manifest_path.suffix, ".json")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["content_sha256"],
                frozen["review"]["integrity"]["content_sha256"],
            )

            # Tamper with frozen YAML without updating content_sha256 -> reject
            tampered = copy.deepcopy(frozen)
            tampered["project"]["summary"] = "Tampered summary"
            tampered_path = tmp_dir / "tampered.yaml"
            tampered_path.write_text(
                yaml.safe_dump(tampered, sort_keys=False), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "integrity_hash_mismatch"):
                export_handover_package(tampered_path, output_dir=pkg_dir)

    def test_full_evolution_regeneration_lifecycle_end_to_end(self) -> None:
        """Merge two reviewers -> drill_down_code -> freeze -> v1.1 -> v1.2."""
        base = _load_sample()
        # Add an extra approved decision (ARCH-002) that will be superseded
        base["decisions"].append(
            _make_decision(
                "ARCH-002",
                "system_architecture",
                "core_topology",
                "Legacy plugin registration",
                version="1.0",
                approved=True,
            )
        )
        self.assertEqual(validate_review_data(base), [])

        # Reviewer A (Alice) and Reviewer B (Bob) both approve ARCH-001 and add
        # independent comments and expansion requests.
        alice_doc = copy.deepcopy(base)
        bob_doc = copy.deepcopy(base)
        bob_arch1 = next(
            d for d in bob_doc["decisions"] if d["id"] == "ARCH-001"
        )
        bob_arch1["human_decision"]["approvals"].append(
            {
                "id": "APP-ARCH-001-2",
                "reviewer": {
                    "name": "Bob Architect",
                    "email": "bob@example.com",
                },
                "disposition": "change_to_option",
                "selected_option_id": "opt_bounded_queue",
                "custom_solution": None,
                "decided_at": "2026-12-13T10:40:00Z",
                "approved_in_version": "1.0",
                "status": "approved",
            }
        )
        bob_arch1["human_decision"]["comments"].append(
            {
                "id": "CMT-ARCH-001-2",
                "author": {
                    "name": "Bob Architect",
                    "email": "bob@example.com",
                },
                "created_at": "2026-12-13T10:40:00Z",
                "text": "Agreed with worker pool separation.",
            }
        )
        # Bob submits a drill_down_code request and an add_domain request
        bob_doc["review_evolution"]["expansion_requests"].extend(
            [
                {
                    "id": "AIR-EXP-002",
                    "type": "drill_down_code",
                    "kind": "investigation",
                    "priority": "high",
                    "target": {
                        "domain": "system_architecture",
                        "section": "core_topology",
                        "question_id": "ARCH-001",
                        "code_targets": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "84-119",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "Line-by-line EventLoop::step walkthrough",
                        "description": "Inspect blocking flush and options.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": [
                        "inspect_source_targets",
                        "generate_code_walkthrough",
                    ],
                    "created_at": "2026-12-13T10:45:00Z",
                    "author": {
                        "name": "Bob Architect",
                        "email": "bob@example.com",
                    },
                    "processing": {
                        "status": "pending",
                        "agent_response": None,
                        "resolved_in_version": None,
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
                {
                    "id": "AIR-EXP-003",
                    "type": "add_domain",
                    "kind": "expansion",
                    "priority": "medium",
                    "target": {
                        "domain": "observability",
                        "section": None,
                        "question_id": None,
                    },
                    "request": {
                        "title": "Add observability domain",
                        "description": "Examine metrics and trace export.",
                    },
                    "requested_actions": ["generate_additional_questions"],
                    "created_at": "2026-12-13T10:50:00Z",
                    "author": {
                        "name": "Bob Architect",
                        "email": "bob@example.com",
                    },
                    "processing": {
                        "status": "pending",
                        "agent_response": None,
                        "resolved_in_version": None,
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
            ]
        )

        merged_v10, conflicts = merge_review_documents([alice_doc, bob_doc])
        self.assertEqual(conflicts, [])
        merged_arch1 = next(
            d for d in merged_v10["decisions"] if d["id"] == "ARCH-001"
        )
        self.assertEqual(len(merged_arch1["human_decision"]["approvals"]), 2)

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target-repo"
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            for rel_stub, num_lines in (
                ("CMakeLists.txt", 50),
                ("src/runtime/event_loop.cpp", 200),
                ("src/runtime/metrics.hpp", 100),
                ("src/parser/json_frame.cpp", 120),
                ("src/storage/sqlite_store.cpp", 140),
                ("src/system_architecture/arch-002.cpp", 40),
                ("src/system_architecture/arch-003.cpp", 40),
                ("src/resource_management/res-001.cpp", 40),
                ("docs/architecture.md", 60),
                ("docs/storage.md", 60),
                ("docs/storage-policy.md", 40),
            ):
                stub_path = repo / rel_stub
                stub_path.parent.mkdir(parents=True, exist_ok=True)
                stub_path.write_text(
                    "\n".join(f"// line {i}" for i in range(1, num_lines + 1))
                    + "\n",
                    encoding="utf-8",
                )
            v10_path = air_dir / "air-review-v1.0.yaml"
            v10_path.write_text(
                yaml.safe_dump(merged_v10, sort_keys=False), encoding="utf-8"
            )

            # Freeze v1.0 and verify handover manifest
            frozen_v10_path = air_dir / "air-review-v1.0-frozen.yaml"
            rc_frz, _, err_frz = _run_cli(
                [
                    "freeze",
                    str(v10_path),
                    "-o",
                    str(frozen_v10_path),
                    "--timestamp",
                    "2026-12-14T12:00:00Z",
                ]
            )
            self.assertEqual(rc_frz, 0, err_frz)
            frozen_v10 = yaml.safe_load(
                frozen_v10_path.read_text(encoding="utf-8")
            )
            manifest = build_handover_manifest(frozen_v10)
            self.assertEqual(
                manifest["pending_expansion_ids"],
                ["AIR-EXP-001", "AIR-EXP-002", "AIR-EXP-003"],
            )

            # Prepare evolution patch for v1.0 -> v1.1 (leaves AIR-EXP-003 open)
            patch_v11 = {
                "summary": (
                    "Add resource management domain, EventLoop walkthrough, "
                    "and supersede legacy plugin decision."
                ),
                "add_domains": [
                    {
                        "id": "resource_management",
                        "title": "Resource Management",
                        "description": "Handle allocation and teardown rules.",
                        "category": "project_content",
                        "applicable": True,
                        "not_applicable_reason": None,
                        "sections": [
                            {
                                "id": "handle_lifecycle",
                                "title": "Handle Lifecycle",
                                "description": "FD and socket ownership.",
                            }
                        ],
                    }
                ],
                "add_sections": [
                    {
                        "domain": "system_architecture",
                        "section": {
                            "id": "plugin_boundary",
                            "title": "Plugin Boundary",
                            "description": "Plugin registration ABI.",
                        },
                    }
                ],
                "add_project_diagrams": [
                    {
                        "id": "DIAG-RES-001",
                        "title": "Resource Ownership Flow",
                        "type": "data_flow",
                        "description": "Handle allocation and teardown path.",
                        "mermaid": "flowchart TD\n  A[Open] --> B[Close]",
                    }
                ],
                "add_decisions": [
                    _make_decision(
                        "RES-001",
                        "resource_management",
                        "handle_lifecycle",
                        "File descriptor ownership",
                        version="1.1",
                    )
                ],
                "modify_decisions": [
                    {
                        "id": "DATA-001",
                        "append_evidence": [
                            {
                                "path": "docs/storage-policy.md",
                                "lines": "1-20",
                                "symbol": None,
                                "kind": "doc",
                                "summary": "Documented retention window.",
                            }
                        ],
                        "append_diagrams": [
                            {
                                "id": "DIAG-DATA-001",
                                "title": "Retention Policy Flow",
                                "type": "data_flow",
                                "description": "SQLite archival and pruning.",
                                "mermaid": (
                                    "flowchart TD\n  W[Write] --> P[Prune]"
                                ),
                            }
                        ],
                    },
                    {
                        "id": "ARCH-001",
                        "context": (
                            "Updated reactor context after EventLoop::step "
                            "inspection uncovered lock contention on flush."
                        ),
                        "require_reapproval": True,
                    },
                ],
                "supersede_decisions": [
                    {
                        "old_id": "ARCH-002",
                        "new_decision": _make_decision(
                            "ARCH-003",
                            "system_architecture",
                            "plugin_boundary",
                            "Versioned plugin ABI contract",
                            version="1.1",
                        ),
                    }
                ],
                "add_walkthroughs": [
                    {
                        "id": "AIR-CW-001",
                        "title": "EventLoop::step blocking flush walkthrough",
                        "mode": "line_by_line",
                        "expansion_request_id": "AIR-EXP-002",
                        "summary": "Line-by-line review of blocking flush.",
                        "targets": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "84-119",
                                "kind": "method",
                            }
                        ],
                        "related_decisions": ["ARCH-001"],
                        "diagrams": [
                            {
                                "id": "DIAG-CW-001",
                                "title": "EventLoop::step sequence",
                                "type": "sequence",
                                "description": "Step loop calls flush inline.",
                                "mermaid": (
                                    "sequenceDiagram\n"
                                    "  Loop->>Flush: write_sync()\n"
                                    "  Flush-->>Loop: done"
                                ),
                            }
                        ],
                        "annotations": [
                            {
                                "id": "ANN-CW-001-1",
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "92-99",
                                "code": "flush_socket(fd);",
                                "explanation": "Blocks main reactor thread.",
                                "observations": ["Can stall timers >50ms"],
                                "alternatives": ["Queue async write"],
                                "related_decision_id": "ARCH-001",
                            }
                        ],
                        "options": [
                            {
                                "id": "cw_opt_async",
                                "label": "Move flush to async worker queue",
                                "summary": "Non-blocking reactor tick.",
                                "advantages": ["Bounded tick latency"],
                                "disadvantages": ["Adds backpressure queue"],
                                "consequences": (
                                    "Requires bounded queue shutdown drain."
                                ),
                            }
                        ],
                    }
                ],
                "add_uncertainties": [
                    {
                        "id": "AIR-UNC-002",
                        "description": "Flush queue memory cap is undefined.",
                        "domain": "resource_management",
                        "evidence_examined": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "lines": "92-99",
                                "symbol": "EventLoop::step",
                                "kind": "source",
                                "summary": "No cap constant found.",
                            }
                        ],
                        "confidence": "unknown",
                        "potential_impact": "OOM under burst load.",
                        "recommended_investigation": "Benchmark burst queues.",
                        "resolution_status": "open",
                        "related_decisions": ["ARCH-001", "RES-001"],
                    }
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-001",
                        "status": "resolved",
                        "agent_response": "Added RES-001 and ARCH-001 context.",
                    },
                    {
                        "id": "AIR-EXP-002",
                        "status": "resolved",
                        "agent_response": "Added AIR-CW-001 walkthrough.",
                    },
                ],
                "new_issues_discovered": [
                    "Lock contention in EventLoop::step flush path."
                ],
            }
            patch_v11_path = tmp_dir_patch = repo / "patch-v1.1.yaml"
            patch_v11_path.write_text(
                yaml.safe_dump(patch_v11, sort_keys=False), encoding="utf-8"
            )

            v11_path = air_dir / "air-review-v1.1.yaml"
            rc_reg, out_reg, err_reg = _run_cli(
                [
                    "regenerate",
                    str(frozen_v10_path),
                    str(tmp_dir_patch),
                    "-o",
                    str(v11_path),
                    "--timestamp",
                    "2026-12-14T12:30:00Z",
                    "--generate-app",
                    "--repo",
                    str(repo),
                    "--json",
                ]
            )
            self.assertEqual(rc_reg, 0, err_reg)
            reg_info = json.loads(out_reg)
            self.assertEqual(reg_info["version"], "1.1")
            self.assertTrue((repo / "build" / "air" / "index.html").is_file())
            self.assertTrue(
                (repo / "build" / "air" / "review-data.js").is_file()
            )

            v11 = yaml.safe_load(v11_path.read_text(encoding="utf-8"))
            self.assertEqual(
                validate_review_data(v11, previous_data=frozen_v10), []
            )
            self.assertEqual(v11["review"]["status"], "expansion_requested")
            self.assertEqual(
                v11["review_evolution"]["status"], "expansion_requested"
            )
            self.assertIsNone(v11["review_evolution"]["frozen_at"])
            self.assertIsNone(v11["review"]["integrity"]["content_sha256"])

            # Verify ARCH-001 downgraded cleanly for reapproval while keeping
            # both Alice & Bob comments and disposition.
            by_id = {d["id"]: d for d in v11["decisions"]}
            arch1 = by_id["ARCH-001"]
            self.assertEqual(
                arch1["lifecycle"]["review_status"], "needs_reapproval"
            )
            self.assertEqual(arch1["lifecycle"]["approval_status"], "pending")
            self.assertIsNone(arch1["lifecycle"]["approved_in_version"])
            self.assertEqual(len(arch1["human_decision"]["comments"]), 2)
            self.assertEqual(
                arch1["human_decision"]["disposition"], "change_to_option"
            )

            # Verify ARCH-002 superseded cleanly with historical answer intact
            arch2 = by_id["ARCH-002"]
            self.assertEqual(arch2["lifecycle"]["review_status"], "superseded")
            self.assertEqual(
                arch2["lifecycle"]["approval_status"], "superseded"
            )
            self.assertEqual(arch2["lifecycle"]["superseded_by"], "ARCH-003")
            self.assertIsNone(arch2["lifecycle"]["approved_in_version"])
            self.assertEqual(
                arch2["human_decision"]["disposition"], "accept_existing"
            )

            # Verify DATA-001 preserved deferred human answer
            data1 = by_id["DATA-001"]
            self.assertEqual(data1["human_decision"]["disposition"], "defer")
            self.assertEqual(data1["lifecycle"]["approval_status"], "deferred")
            self.assertEqual(
                data1["lifecycle"]["last_modified_in_version"], "1.1"
            )

            # Verify all 10 fields of change_report in version_history[-1]
            cr = v11["version_history"][-1]["change_report"]
            self.assertEqual(cr["questions_added"], ["RES-001", "ARCH-003"])
            self.assertEqual(cr["questions_modified"], ["ARCH-001", "DATA-001"])
            self.assertEqual(cr["questions_superseded"], ["ARCH-002"])
            self.assertEqual(cr["questions_removed"], [])
            self.assertEqual(
                set(cr["diagrams_changed"]),
                {"DIAG-RES-001", "DIAG-DATA-001", "DIAG-CW-001"},
            )
            self.assertTrue(
                any("docs/storage-policy.md" in e for e in cr["evidence_added"])
            )
            self.assertTrue(
                any("AIR-CW-001:" in e for e in cr["evidence_added"])
            )
            self.assertTrue(
                {"TECH-001", "ARCH-001", "DATA-001", "ERR-001", "ARCH-002"}
                <= set(cr["answers_preserved"])
            )
            self.assertEqual(cr["decisions_requiring_reapproval"], ["ARCH-001"])
            self.assertEqual(
                cr["outstanding_expansion_requests"], ["AIR-EXP-003"]
            )
            self.assertIn("AIR-UNC-002", cr["new_issues_discovered"])
            self.assertIn(
                "Lock contention in EventLoop::step flush path.",
                cr["new_issues_discovered"],
            )

            # Verify generated HTML app loads regenerated v1.1 via Node.js
            node_bin = shutil.which("node")
            if node_bin:
                proc = subprocess.run(
                    [
                        node_bin,
                        "-e",
                        """
                        const fs = require("fs");
                        const vm = require("vm");
                        const AirYaml = require(
                          "./assets/templates/app/yaml-codec.js"
                        );
                        const AirState = require(
                          "./assets/templates/app/state.js"
                        );
                        const sandbox = { window: {} };
                        vm.runInNewContext(
                          fs.readFileSync(process.argv[1], "utf8"), sandbox
                        );
                        const model = AirYaml.parse(
                          sandbox.window.AIR_BOOTSTRAP.reviewYaml
                        );
                        const m = AirState.computeDashboardMetrics(model);
                        console.log(JSON.stringify({
                          version: model.review.version,
                          walkthroughCount: m.walkthroughCount,
                          reapprovalCount: m.reapprovalCount,
                          supersededCount: m.supersededCount,
                          openExpansionRequests: m.openExpansionRequests,
                        }));
                        """,
                        str(repo / "build" / "air" / "review-data.js"),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                    cwd=str(ROOT),
                )
                app_stats = json.loads(proc.stdout)
                self.assertEqual(app_stats["version"], "1.1")
                self.assertEqual(app_stats["walkthroughCount"], 1)
                self.assertEqual(app_stats["reapprovalCount"], 1)
                self.assertEqual(app_stats["supersededCount"], 1)
                self.assertEqual(app_stats["openExpansionRequests"], 1)

            # Cycle 2 (v1.1 -> v1.2): approve AIR-CW-001 in v1.1, then modify it
            # with require_reapproval and resolve AIR-EXP-003.
            v11_reviewed = copy.deepcopy(v11)
            cw1 = v11_reviewed["code_walkthroughs"][0]
            cw1["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.1",
            }
            cw1["approvals"] = [
                {
                    "id": "APP-CW-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "selected_option_id": "cw_opt_async",
                    "decided_at": "2026-12-14T13:00:00Z",
                    "approved_in_version": "1.1",
                }
            ]
            cw1["comments"] = [
                {
                    "id": "CMT-CW-1",
                    "author": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "created_at": "2026-12-14T13:00:00Z",
                    "text": "Good catch on line 95.",
                }
            ]
            self.assertEqual(validate_review_data(v11_reviewed), [])

            patch_v12 = {
                "add_domains": [
                    {
                        "id": "observability",
                        "title": "Observability",
                        "description": "Metrics, logs, and tracing export.",
                        "category": "project_content",
                        "applicable": True,
                        "not_applicable_reason": None,
                        "sections": [
                            {
                                "id": "metrics",
                                "title": "Metrics Export",
                                "description": "Runtime telemetry counters.",
                            }
                        ],
                    }
                ],
                "add_decisions": [
                    _make_decision(
                        "OBS-001",
                        "observability",
                        "metrics",
                        "Prometheus metrics endpoint",
                        version="1.2",
                    )
                ],
                "modify_walkthroughs": [
                    {
                        "id": "AIR-CW-001",
                        "summary": "Expanded walkthrough with timeout check.",
                        "append_annotations": [
                            {
                                "id": "ANN-CW-001-2",
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "100-112",
                                "code": "check_timeouts();",
                                "explanation": "Delayed when flush blocks.",
                            }
                        ],
                        "require_reapproval": True,
                    }
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-003",
                        "status": "resolved",
                        "agent_response": "Added observability domain OBS-001.",
                    }
                ],
            }
            v12, cr12 = regenerate_review_document(
                v11_reviewed, patch_v12, timestamp="2026-12-14T13:30:00Z"
            )
            self.assertEqual(v12["review"]["version"], "1.2")
            self.assertEqual(v12["review"]["status"], "in_progress")
            self.assertEqual(v12["review_evolution"]["status"], "completed")
            self.assertEqual(
                [h["version"] for h in v12["version_history"]],
                ["1.0", "1.1", "1.2"],
            )
            self.assertEqual(cr12["outstanding_expansion_requests"], [])
            self.assertEqual(
                cr12["decisions_requiring_reapproval"], ["AIR-CW-001"]
            )
            self.assertIn("AIR-CW-001", cr12["answers_preserved"])
            self.assertEqual(
                validate_review_data(v12, previous_data=v11_reviewed), []
            )

    def test_regenerate_rejects_protected_fields_and_bad_patches(self) -> None:
        base = _load_sample()

        with self.assertRaisesRegex(ValueError, "Unknown evolution patch keys"):
            regenerate_review_document(base, {"bogus_key": True})

        with self.assertRaisesRegex(ValueError, "must be greater"):
            regenerate_review_document(base, {"next_version": "1.0"})

        with self.assertRaisesRegex(ValueError, "protected fields"):
            regenerate_review_document(
                base,
                {
                    "modify_decisions": [
                        {
                            "id": "ARCH-001",
                            "human_decision": {"disposition": "defer"},
                        }
                    ]
                },
            )

        with self.assertRaisesRegex(ValueError, "protected fields"):
            regenerate_review_document(
                base,
                {
                    "modify_decisions": [
                        {
                            "id": "ARCH-001",
                            "introduced_in_version": "1.1",
                        }
                    ]
                },
            )

        with self.assertRaisesRegex(ValueError, "unknown decision"):
            regenerate_review_document(
                base,
                {"modify_decisions": [{"id": "NOPE-999", "context": "x"}]},
            )

        with self.assertRaisesRegex(ValueError, "unknown request"):
            regenerate_review_document(
                base,
                {
                    "resolve_expansions": [
                        {"id": "AIR-EXP-999", "status": "resolved"}
                    ]
                },
            )

        # Reject modifying walkthrough protected fields
        with_cw = copy.deepcopy(base)
        with_cw["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-002",
                "type": "drill_down_code",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "code_targets": [{"path": "src/a.cpp"}],
                },
                "request": {
                    "title": "Inspect a.cpp",
                    "description": "Inspect structure.",
                    "drill_down_mode": "architectural_structure",
                },
                "requested_actions": ["generate_code_walkthrough"],
                "created_at": "2026-12-13T10:35:00Z",
                "processing": {"status": "pending", "agent_response": None},
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        with_cw["code_walkthroughs"] = [
            {
                "id": "AIR-CW-001",
                "title": "Structure of a.cpp",
                "mode": "architectural_structure",
                "expansion_request_id": "AIR-EXP-002",
                "summary": "Class diagram of a.cpp.",
                "targets": [{"path": "src/a.cpp"}],
            }
        ]
        with self.assertRaisesRegex(ValueError, "protected fields"):
            regenerate_review_document(
                with_cw,
                {"modify_walkthroughs": [{"id": "AIR-CW-001", "comments": []}]},
            )

    def test_diff_cli_outputs_yaml_and_json_change_report(self) -> None:
        base = _load_sample()
        v11, expected = regenerate_review_document(
            base,
            {
                "add_decisions": [
                    _make_decision(
                        "ARCH-099",
                        "system_architecture",
                        "core_topology",
                        "Async signal handling",
                        version="1.1",
                    )
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-001",
                        "status": "resolved",
                        "agent_response": "Added ARCH-099.",
                    }
                ],
            },
            timestamp="2026-12-14T14:00:00Z",
        )
        self.assertEqual(compute_change_report(base, v11), expected)

        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "v1.0.yaml"
            p2 = Path(tmp) / "v1.1.yaml"
            p1.write_text(
                yaml.safe_dump(base, sort_keys=False), encoding="utf-8"
            )
            p2.write_text(
                yaml.safe_dump(v11, sort_keys=False), encoding="utf-8"
            )

            rc_json, out_json, err_json = _run_cli(
                ["diff", str(p1), str(p2), "--issue", "Extra finding", "--json"]
            )
            self.assertEqual(rc_json, 0, err_json)
            parsed = json.loads(out_json)
            self.assertEqual(parsed["questions_added"], ["ARCH-099"])
            self.assertIn("Extra finding", parsed["new_issues_discovered"])
            self.assertEqual(len(parsed), 10)

            rc_yaml, out_yaml, err_yaml = _run_cli(["diff", str(p1), str(p2)])
            self.assertEqual(rc_yaml, 0, err_yaml)
            parsed_yaml = yaml.safe_load(out_yaml)
            self.assertEqual(parsed_yaml, expected)

    def test_handover_yaml_format_and_malformed_review_null(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            frozen = freeze_review_document(
                _load_sample(), timestamp="2026-12-14T14:10:00Z"
            )
            frozen_src = tmp_dir / "frozen.yaml"
            frozen_src.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            pkg_dir = tmp_dir / "pkg_yaml"
            rc, stdout, stderr = _run_cli(
                ["handover", str(frozen_src), "-o", str(pkg_dir)]
            )
            self.assertEqual(rc, 0, stderr)
            self.assertIn("HANDOVER MANIFEST:", stdout)
            mf_path = pkg_dir / "air-review-v1.0-handover-manifest.yaml"
            self.assertTrue(mf_path.is_file())
            mf = yaml.safe_load(mf_path.read_text(encoding="utf-8"))
            self.assertEqual(mf["handover_type"], "air_review_evolution")

            # Malformed YAML with review: null must exit 1 (no AttributeError)
            bad_yaml = tmp_dir / "null-review.yaml"
            bad_yaml.write_text("review: null\n", encoding="utf-8")
            rc_bad, _, err_bad = _run_cli(["handover", str(bad_yaml)])
            self.assertEqual(rc_bad, 1)
            self.assertIn("error:", err_bad)

    def test_walkthrough_answers_preserved_and_removed_questions(self) -> None:
        base = _load_sample()
        base["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-002",
                "type": "drill_down_code",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "code_targets": [{"path": "src/a.cpp", "lines": "1-20"}],
                },
                "request": {
                    "title": "Inspect a.cpp",
                    "description": "Line walkthrough.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["generate_code_walkthrough"],
                "created_at": "2026-12-13T10:35:00Z",
                "processing": {"status": "resolved", "agent_response": "Done"},
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        base["code_walkthroughs"] = [
            {
                "id": "AIR-CW-001",
                "title": "Walkthrough a.cpp",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-002",
                "summary": "Review a.cpp lines.",
                "targets": [{"path": "src/a.cpp", "lines": "1-20"}],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "APP-CW-1",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "selected_option_id": None,
                        "decided_at": "2026-12-13T11:00:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
                "comments": [],
                "annotations": [
                    {
                        "id": "ANN-1",
                        "path": "src/a.cpp",
                        "lines": "5-10",
                        "code": "init();",
                        "explanation": "Initializes state.",
                        "approval_status": "approved",
                        "approvals": [
                            {
                                "id": "APP-ANN-1",
                                "reviewer": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "status": "approved",
                                "selected_option_id": None,
                                "decided_at": "2026-12-13T11:00:00Z",
                                "approved_in_version": "1.0",
                            }
                        ],
                        "comments": [
                            {
                                "id": "CMT-ANN-1",
                                "author": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "created_at": "2026-12-13T11:00:00Z",
                                "text": "Verified safe.",
                            }
                        ],
                    }
                ],
            }
        ]

        # 1. Silently clearing walkthrough approvals must NOT mark preserved.
        lost_app = copy.deepcopy(base)
        lost_app["code_walkthroughs"][0]["approvals"] = []
        cr_lost_app = compute_change_report(base, lost_app)
        self.assertNotIn("AIR-CW-001", cr_lost_app["answers_preserved"])

        # 2. Altering annotation comment must NOT mark preserved.
        lost_ann_cmt = copy.deepcopy(base)
        lost_ann_cmt["code_walkthroughs"][0]["annotations"][0]["comments"] = []
        cr_lost_cmt = compute_change_report(base, lost_ann_cmt)
        self.assertNotIn("AIR-CW-001", cr_lost_cmt["answers_preserved"])

        # 3. Dropping reviewed annotation must NOT mark preserved.
        dropped_ann = copy.deepcopy(base)
        dropped_ann["code_walkthroughs"][0]["annotations"] = []
        cr_dropped_ann = compute_change_report(base, dropped_ann)
        self.assertNotIn("AIR-CW-001", cr_dropped_ann["answers_preserved"])

        # 4. Recording annotation needs_reapproval lists ANN-1 and preserves.
        reapp_ann = copy.deepcopy(base)
        ann0 = reapp_ann["code_walkthroughs"][0]["annotations"][0]
        ann0["approval_status"] = "needs_reapproval"
        ann0["approvals"][0]["status"] = "pending"
        ann0["approvals"][0]["approved_in_version"] = None
        cr_reapp = compute_change_report(base, reapp_ann)
        self.assertIn("ANN-1", cr_reapp["decisions_requiring_reapproval"])
        self.assertIn("AIR-CW-001", cr_reapp["answers_preserved"])

        # 5. Removed decision shows up in questions_removed.
        removed = copy.deepcopy(base)
        removed["decisions"] = [
            d for d in removed["decisions"] if d["id"] != "ERR-001"
        ]
        cr_rem = compute_change_report(base, removed)
        self.assertEqual(cr_rem["questions_removed"], ["ERR-001"])

    def test_patch_append_helpers_uncertainty_updates_and_error_paths(
        self,
    ) -> None:
        base = _load_sample()
        base["review_evolution"]["expansion_requests"].extend(
            [
                {
                    "id": "AIR-EXP-002",
                    "type": "drill_down_code",
                    "priority": "high",
                    "target": {
                        "domain": "system_architecture",
                        "code_targets": [{"path": "src/a.cpp"}],
                    },
                    "request": {
                        "title": "Inspect a.cpp",
                        "description": "Inspect structure.",
                        "drill_down_mode": "architectural_structure",
                    },
                    "requested_actions": ["generate_code_walkthrough"],
                    "created_at": "2026-12-13T10:35:00Z",
                    "processing": {"status": "pending", "agent_response": None},
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
                {
                    "id": "AIR-EXP-003",
                    "type": "investigate",
                    "priority": "low",
                    "target": {"domain": "system_architecture"},
                    "request": {
                        "title": "Check optional plugin",
                        "description": "Out of scope check.",
                    },
                    "requested_actions": ["investigate"],
                    "created_at": "2026-12-13T10:36:00Z",
                    "processing": {"status": "pending", "agent_response": None},
                    "review_impact": {
                        "questionnaire_update_required": False,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": False,
                    },
                },
            ]
        )
        base["code_walkthroughs"] = [
            {
                "id": "AIR-CW-001",
                "title": "Structure of a.cpp",
                "mode": "architectural_structure",
                "expansion_request_id": "AIR-EXP-002",
                "summary": "Class diagram of a.cpp.",
                "targets": [{"path": "src/a.cpp"}],
            },
            {
                "id": "AIR-CW-002",
                "title": "Old walkthrough",
                "mode": "architectural_structure",
                "expansion_request_id": "AIR-EXP-002",
                "summary": "Superseded walkthrough.",
                "targets": [{"path": "src/a.cpp"}],
                "lifecycle": {
                    "review_status": "superseded",
                    "approval_status": "superseded",
                    "approved_in_version": None,
                },
            },
        ]

        # Test append_options, walkthrough append_diagrams/append_options,
        # update_uncertainties, lifecycle=None default, and deferred/rejected
        # resolve_expansions.
        new_dec_no_lc = _make_decision(
            "ARCH-050",
            "system_architecture",
            "core_topology",
            "Lifecycle null defaulting",
        )
        new_dec_no_lc["lifecycle"] = None
        v11, _ = regenerate_review_document(
            base,
            {
                "add_decisions": [new_dec_no_lc],
                "modify_decisions": [
                    {
                        "id": "CONC-001",
                        "append_options": [
                            {
                                "id": "opt_lock_free",
                                "label": "Lock-free ring buffer",
                                "summary": "SPSC atomic queue.",
                                "advantages": ["Zero mutex contention"],
                                "disadvantages": ["Harder to audit"],
                                "consequences": "Requires memory-order tests.",
                            }
                        ],
                    }
                ],
                "modify_walkthroughs": [
                    {
                        "id": "AIR-CW-001",
                        "append_diagrams": [
                            {
                                "id": "DIAG-CW-EXTRA",
                                "title": "Class map",
                                "type": "component",
                                "description": "Modules in a.cpp.",
                                "mermaid": "flowchart TD\n  A --> B",
                            }
                        ],
                        "append_options": [
                            {
                                "id": "cw_opt_split",
                                "label": "Split helper class",
                                "summary": "Extract parser helper.",
                                "advantages": ["Smaller unit"],
                                "disadvantages": ["Extra header"],
                                "consequences": "Cleaner ownership.",
                            }
                        ],
                    }
                ],
                "update_uncertainties": [
                    {"id": "AIR-UNC-001", "resolution_status": "resolved"}
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-001",
                        "status": "deferred",
                        "agent_response": "Deferred to next milestone.",
                    },
                    {
                        "id": "AIR-EXP-002",
                        "status": "resolved",
                        "agent_response": "Walkthrough expanded.",
                    },
                    {
                        "id": "AIR-EXP-003",
                        "status": "rejected",
                        "agent_response": "Out of scope.",
                    },
                ],
            },
            timestamp="2026-12-14T14:20:00Z",
        )
        conc = next(d for d in v11["decisions"] if d["id"] == "CONC-001")
        self.assertIn("opt_lock_free", [o["id"] for o in conc["options"]])
        cw1 = next(
            c for c in v11["code_walkthroughs"] if c["id"] == "AIR-CW-001"
        )
        self.assertEqual(cw1["diagrams"][0]["id"], "DIAG-CW-EXTRA")
        self.assertEqual(cw1["options"][0]["id"], "cw_opt_split")
        self.assertEqual(
            v11["uncertainty_register"][0]["resolution_status"], "resolved"
        )
        exps = {
            r["id"]: r["processing"]
            for r in v11["review_evolution"]["expansion_requests"]
        }
        self.assertEqual(exps["AIR-EXP-001"]["status"], "deferred")
        self.assertIsNone(exps["AIR-EXP-001"]["resolved_in_version"])
        self.assertEqual(exps["AIR-EXP-003"]["status"], "rejected")
        self.assertIsNone(exps["AIR-EXP-003"]["resolved_in_version"])

        # Reject modifying a superseded walkthrough
        with self.assertRaisesRegex(ValueError, "already superseded"):
            regenerate_review_document(
                base,
                {
                    "modify_walkthroughs": [
                        {"id": "AIR-CW-002", "summary": "Should fail"}
                    ]
                },
            )

        # Reject non-mapping lifecycle on new decision (TypeError, not AttrErr)
        bad_lc_dec = _make_decision(
            "ARCH-051",
            "system_architecture",
            "core_topology",
            "Bad lifecycle type",
        )
        bad_lc_dec["lifecycle"] = "not-a-dict"
        with self.assertRaisesRegex(TypeError, "lifecycle"):
            regenerate_review_document(base, {"add_decisions": [bad_lc_dec]})

        # Reject invalid expansion status
        with self.assertRaisesRegex(ValueError, "Invalid expansion"):
            regenerate_review_document(
                base,
                {
                    "resolve_expansions": [
                        {"id": "AIR-EXP-001", "status": "bogus"}
                    ]
                },
            )

        # Reject duplicate IDs across add_* collections
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                base, {"add_domains": [{"id": "system_architecture"}]}
            )
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                base,
                {
                    "add_sections": [
                        {
                            "domain": "system_architecture",
                            "section": {"id": "core_topology"},
                        }
                    ]
                },
            )
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                base, {"add_decisions": [{"id": "ARCH-001"}]}
            )
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                base, {"add_walkthroughs": [{"id": "AIR-CW-001"}]}
            )
        with self.assertRaisesRegex(ValueError, "already exists"):
            regenerate_review_document(
                base, {"add_uncertainties": [{"id": "AIR-UNC-001"}]}
            )
        with self.assertRaisesRegex(ValueError, "unknown"):
            regenerate_review_document(
                base,
                {
                    "update_uncertainties": [
                        {"id": "AIR-UNC-999", "resolution_status": "resolved"}
                    ]
                },
            )

        # Reject bad supersede_decisions and modifying superseded decision
        with self.assertRaisesRegex(ValueError, "unknown old_id"):
            regenerate_review_document(
                base,
                {
                    "supersede_decisions": [
                        {
                            "old_id": "NOPE-001",
                            "new_decision": _make_decision(
                                "ARCH-060",
                                "system_architecture",
                                "core_topology",
                                "Replacement",
                            ),
                        }
                    ]
                },
            )
        with self.assertRaisesRegex(ValueError, "new and unique"):
            regenerate_review_document(
                base,
                {
                    "supersede_decisions": [
                        {
                            "old_id": "ARCH-001",
                            "new_decision": _make_decision(
                                "TECH-001",
                                "system_architecture",
                                "core_topology",
                                "Duplicate",
                            ),
                        }
                    ]
                },
            )
        sup_v11, _ = regenerate_review_document(
            base,
            {
                "supersede_decisions": [
                    {
                        "old_id": "CONC-001",
                        "new_decision": _make_decision(
                            "CONC-002",
                            "detailed_design",
                            "concurrency",
                            "New concurrency model",
                        ),
                    }
                ]
            },
            timestamp="2026-12-14T14:25:00Z",
        )
        with self.assertRaisesRegex(ValueError, "already superseded"):
            regenerate_review_document(
                sup_v11,
                {"modify_decisions": [{"id": "CONC-001", "context": "Nope"}]},
            )
        with self.assertRaisesRegex(ValueError, "already superseded"):
            regenerate_review_document(
                sup_v11,
                {
                    "supersede_decisions": [
                        {
                            "old_id": "CONC-001",
                            "new_decision": _make_decision(
                                "CONC-003",
                                "detailed_design",
                                "concurrency",
                                "Double supersede",
                            ),
                        }
                    ]
                },
            )

        # Verify regenerate CLI returns exit code 1 on invalid patch
        with tempfile.TemporaryDirectory() as tmp:
            bad_patch = Path(tmp) / "bad-patch.yaml"
            bad_patch.write_text("bogus_key: 123\n", encoding="utf-8")
            rc_err, _, err_msg = _run_cli(
                ["regenerate", str(SAMPLE_PATH), str(bad_patch)]
            )
            self.assertEqual(rc_err, 1)
            self.assertIn("Unknown evolution patch keys", err_msg)

    def test_resolve_classification_preapproved_rejection_and_cli_flags(
        self,
    ) -> None:
        base = _load_sample()
        # Add an unclassified "other" expansion request to classify during regen
        base["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-002",
                "type": "other",
                "priority": "medium",
                "target": {"domain": "system_architecture"},
                "request": {
                    "title": "Resource cleanup looks wrong",
                    "description": "Plain-language report of wrong finding.",
                },
                "requested_actions": ["investigate"],
                "created_at": "2026-12-13T10:40:00Z",
                "processing": {"status": "pending", "agent_response": None},
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )

        # 1. Classify type & kind in resolve_expansions
        v11, _ = regenerate_review_document(
            base,
            {
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-002",
                        "type": "correct_finding",
                        "kind": "correction",
                        "status": "resolved",
                        "agent_response": "Classified and corrected finding.",
                    }
                ]
            },
            timestamp="2026-12-14T15:00:00Z",
        )
        exp2 = next(
            r
            for r in v11["review_evolution"]["expansion_requests"]
            if r["id"] == "AIR-EXP-002"
        )
        self.assertEqual(exp2["type"], "correct_finding")
        self.assertEqual(exp2["kind"], "correction")
        self.assertEqual(exp2["processing"]["status"], "resolved")

        # 2. Reject unknown keys in resolve_expansions, modify_decisions,
        #    modify_walkthroughs, and add_sections with unknown domain.
        with self.assertRaisesRegex(ValueError, "Unknown keys in resolve"):
            regenerate_review_document(
                base,
                {
                    "resolve_expansions": [
                        {
                            "id": "AIR-EXP-001",
                            "status": "resolved",
                            "agent_repsonse": "typo",
                        }
                    ]
                },
            )
        with self.assertRaisesRegex(ValueError, "Unknown keys in modify_dec"):
            regenerate_review_document(
                base,
                {"modify_decisions": [{"id": "ARCH-001", "bogus_field": 1}]},
            )
        with self.assertRaisesRegex(ValueError, "unknown domain"):
            regenerate_review_document(
                base,
                {
                    "add_sections": [
                        {
                            "domain": "nonexistent_domain",
                            "section": {
                                "id": "sec1",
                                "title": "Sec",
                                "description": "Desc",
                            },
                        }
                    ]
                },
            )

        with_cw = copy.deepcopy(base)
        with_cw["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-003",
                "type": "drill_down_code",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "code_targets": [{"path": "src/a.cpp"}],
                },
                "request": {
                    "title": "Inspect a.cpp",
                    "description": "Structure walkthrough.",
                    "drill_down_mode": "architectural_structure",
                },
                "requested_actions": ["generate_code_walkthrough"],
                "created_at": "2026-12-13T10:45:00Z",
                "processing": {"status": "pending", "agent_response": None},
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        with_cw["code_walkthroughs"] = [
            {
                "id": "AIR-CW-001",
                "title": "Structure of a.cpp",
                "mode": "architectural_structure",
                "expansion_request_id": "AIR-EXP-003",
                "summary": "Class diagram.",
                "targets": [{"path": "src/a.cpp"}],
            }
        ]
        with self.assertRaisesRegex(ValueError, "Unknown keys in modify_walk"):
            regenerate_review_document(
                with_cw,
                {
                    "modify_walkthroughs": [
                        {"id": "AIR-CW-001", "bogus_cw_key": True}
                    ]
                },
            )

        # 3. Reject pre-approved brand-new decisions (add_decisions and
        #    supersede_decisions) and pre-approved walkthroughs/annotations.
        pre_approved_dec = _make_decision(
            "ARCH-070",
            "system_architecture",
            "core_topology",
            "Fabricated approval",
            version="1.1",
            approved=True,
        )
        with self.assertRaisesRegex(ValueError, "disposition 'pending'"):
            regenerate_review_document(
                base, {"add_decisions": [pre_approved_dec]}
            )
        with self.assertRaisesRegex(ValueError, "disposition 'pending'"):
            regenerate_review_document(
                base,
                {
                    "supersede_decisions": [
                        {
                            "old_id": "CONC-001",
                            "new_decision": pre_approved_dec,
                        }
                    ]
                },
            )

        pre_app_lc = _make_decision(
            "ARCH-071",
            "system_architecture",
            "core_topology",
            "Fabricated lifecycle",
        )
        pre_app_lc["lifecycle"]["approval_status"] = "approved"
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(base, {"add_decisions": [pre_app_lc]})

        pre_app_cw = {
            "id": "AIR-CW-009",
            "title": "Fabricated walkthrough approval",
            "mode": "architectural_structure",
            "expansion_request_id": "AIR-EXP-003",
            "summary": "Should be rejected.",
            "targets": [{"path": "src/a.cpp"}],
            "lifecycle": {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.1",
            },
            "approvals": [
                {
                    "id": "APP-CW-9",
                    "reviewer": {
                        "name": "Alice",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-14T15:00:00Z",
                    "approved_in_version": "1.1",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "pre-filled approvals"):
            regenerate_review_document(
                with_cw, {"add_walkthroughs": [pre_app_cw]}
            )

        pre_app_ann_cw = {
            "id": "AIR-CW-010",
            "title": "Fabricated annotation approval",
            "mode": "line_by_line",
            "expansion_request_id": "AIR-EXP-003",
            "summary": "Should be rejected.",
            "targets": [{"path": "src/a.cpp"}],
            "annotations": [
                {
                    "id": "ANN-9",
                    "path": "src/a.cpp",
                    "lines": "1-5",
                    "code": "run();",
                    "explanation": "Runs loop.",
                    "approval_status": "approved",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(
                with_cw, {"add_walkthroughs": [pre_app_ann_cw]}
            )

        # Reject pre-filled human_decision fields on new decisions
        for field, val in (
            ("selected_option_id", "opt_existing"),
            ("custom_solution", "Custom text"),
            ("additional_requirements", ["Extra req"]),
            (
                "comments",
                [
                    {
                        "id": "CMT-1",
                        "author": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "created_at": "2026-12-14T15:00:00Z",
                        "text": "Fabricated comment",
                    }
                ],
            ),
        ):
            bad_dec = _make_decision(
                "ARCH-072",
                "system_architecture",
                "core_topology",
                "Pre-filled human field",
            )
            bad_dec["human_decision"][field] = val
            with self.assertRaisesRegex(ValueError, field):
                regenerate_review_document(base, {"add_decisions": [bad_dec]})

        # Reject pre-filled comments on new walkthroughs and annotations
        pre_cmt_cw = {
            "id": "AIR-CW-011",
            "title": "Pre-commented walkthrough",
            "mode": "architectural_structure",
            "expansion_request_id": "AIR-EXP-003",
            "summary": "Should be rejected.",
            "targets": [{"path": "src/a.cpp"}],
            "comments": [
                {
                    "id": "CMT-CW-11",
                    "author": {"name": "Alice", "email": "alice@example.com"},
                    "created_at": "2026-12-14T15:00:00Z",
                    "text": "Fabricated",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "pre-filled comments"):
            regenerate_review_document(
                with_cw, {"add_walkthroughs": [pre_cmt_cw]}
            )

        # Reject injecting pre-approved or pre-commented annotations through
        # modify_walkthroughs (both append_annotations and annotations replace)
        injected_ann = {
            "id": "ANN-INJ-1",
            "path": "src/a.cpp",
            "lines": "10-15",
            "code": "flush();",
            "explanation": "Injected.",
            "approval_status": "approved",
            "approvals": [
                {
                    "id": "APP-INJ-1",
                    "reviewer": {
                        "name": "Alice",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-14T15:00:00Z",
                    "approved_in_version": "1.1",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(
                with_cw,
                {
                    "modify_walkthroughs": [
                        {
                            "id": "AIR-CW-001",
                            "append_annotations": [injected_ann],
                        }
                    ]
                },
            )
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(
                with_cw,
                {
                    "modify_walkthroughs": [
                        {"id": "AIR-CW-001", "annotations": [injected_ann]}
                    ]
                },
            )
        injected_cmt_ann = {
            "id": "ANN-INJ-2",
            "path": "src/a.cpp",
            "lines": "20-25",
            "code": "close();",
            "explanation": "Injected comment.",
            "comments": [
                {
                    "id": "CMT-INJ-2",
                    "author": {"name": "Alice", "email": "alice@example.com"},
                    "created_at": "2026-12-14T15:00:00Z",
                    "text": "Fabricated",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "pre-filled comments"):
            regenerate_review_document(
                with_cw,
                {
                    "modify_walkthroughs": [
                        {
                            "id": "AIR-CW-001",
                            "append_annotations": [injected_cmt_ann],
                        }
                    ]
                },
            )

        # Reject injecting a pre-approved/pre-commented annotation that shares
        # (path, lines) with an existing annotation (both ID-ed and id-less).
        with_existing_ann = copy.deepcopy(with_cw)
        existing_id_ann = {
            "id": "ANN-1",
            "path": "src/a.cpp",
            "lines": "1-5",
            "code": "init();",
            "explanation": "Initializes loop.",
        }
        existing_idless_ann = {
            "path": "src/a.cpp",
            "lines": "6-9",
            "code": "step();",
            "explanation": "Steps loop.",
        }
        with_existing_ann["code_walkthroughs"][0]["annotations"] = [
            existing_id_ann,
            existing_idless_ann,
        ]
        sneaky_id_ann = {
            "id": "ANN-2",
            "path": "src/a.cpp",
            "lines": "1-5",
            "code": "init();",
            "explanation": "Duplicate loc with new ID.",
            "approval_status": "approved",
            "approvals": injected_ann["approvals"],
        }
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(
                with_existing_ann,
                {
                    "modify_walkthroughs": [
                        {
                            "id": "AIR-CW-001",
                            "annotations": [
                                existing_id_ann,
                                sneaky_id_ann,
                                existing_idless_ann,
                            ],
                        }
                    ]
                },
            )
        sneaky_idless_ann = {
            "path": "src/a.cpp",
            "lines": "6-9",
            "code": "step();",
            "explanation": "Duplicate id-less placed first.",
            "approval_status": "approved",
            "approvals": injected_ann["approvals"],
        }
        with self.assertRaisesRegex(ValueError, "approval_status 'pending'"):
            regenerate_review_document(
                with_existing_ann,
                {
                    "modify_walkthroughs": [
                        {
                            "id": "AIR-CW-001",
                            "annotations": [
                                existing_id_ann,
                                sneaky_idless_ann,
                                existing_idless_ann,
                            ],
                        }
                    ]
                },
            )
        sneaky_idless_cmt = {
            "path": "src/a.cpp",
            "lines": "6-9",
            "code": "step();",
            "explanation": "Duplicate id-less with comment.",
            "comments": injected_cmt_ann["comments"],
        }
        with self.assertRaisesRegex(ValueError, "pre-filled comments"):
            regenerate_review_document(
                with_existing_ann,
                {
                    "modify_walkthroughs": [
                        {
                            "id": "AIR-CW-001",
                            "annotations": [
                                existing_id_ann,
                                sneaky_idless_cmt,
                                existing_idless_ann,
                            ],
                        }
                    ]
                },
            )

        # 4. CLI error paths: missing file, malformed YAML, non-mapping YAML,
        #    and incomplete YAML passed to diff.
        with tempfile.TemporaryDirectory() as tmp:
            err_dir = Path(tmp)
            missing_file = err_dir / "does-not-exist.yaml"
            rc_miss, _, msg_miss = _run_cli(["freeze", str(missing_file)])
            self.assertEqual(rc_miss, 1)
            self.assertIn("not found", msg_miss)

            bad_syntax = err_dir / "bad.yaml"
            bad_syntax.write_text("review: [unclosed\n", encoding="utf-8")
            rc_syn, _, msg_syn = _run_cli(["freeze", str(bad_syntax)])
            self.assertEqual(rc_syn, 1)
            self.assertIn("Malformed YAML", msg_syn)

            list_root = err_dir / "list.yaml"
            list_root.write_text("- item1\n- item2\n", encoding="utf-8")
            rc_list, _, msg_list = _run_cli(["freeze", str(list_root)])
            self.assertEqual(rc_list, 1)
            self.assertIn("YAML mapping", msg_list)

            incomplete = err_dir / "incomplete.yaml"
            incomplete.write_text("decisions:\n  - {}\n", encoding="utf-8")
            rc_inc, _, msg_inc = _run_cli(
                ["diff", str(incomplete), str(SAMPLE_PATH)]
            )
            self.assertEqual(rc_inc, 1)
            self.assertIn("Incomplete review YAML", msg_inc)

        # 4. CLI freeze --manifest <path>.json and regenerate --next-version /
        #    --summary overrides (valid and invalid).
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "v1.0.yaml"
            frozen_out = tmp_dir / "v1.0-frozen.yaml"
            json_mf = tmp_dir / "manifest.json"
            shutil.copyfile(SAMPLE_PATH, src)

            rc_f, _, err_f = _run_cli(
                [
                    "freeze",
                    str(src),
                    "-o",
                    str(frozen_out),
                    "--manifest",
                    str(json_mf),
                    "--timestamp",
                    "2026-12-14T15:10:00Z",
                ]
            )
            self.assertEqual(rc_f, 0, err_f)
            mf_data = json.loads(json_mf.read_text(encoding="utf-8"))
            self.assertEqual(mf_data["handover_type"], "air_review_evolution")

            patch_file = tmp_dir / "patch.yaml"
            patch_file.write_text(
                yaml.safe_dump(
                    {
                        "resolve_expansions": [
                            {
                                "id": "AIR-EXP-001",
                                "status": "resolved",
                                "agent_response": "Resolved via CLI.",
                            }
                        ]
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            out_v20 = tmp_dir / "v2.0.yaml"
            rc_r, _, err_r = _run_cli(
                [
                    "regenerate",
                    str(frozen_out),
                    str(patch_file),
                    "-o",
                    str(out_v20),
                    "--next-version",
                    "2.0",
                    "--summary",
                    "Custom CLI summary",
                    "--timestamp",
                    "2026-12-14T15:15:00Z",
                ]
            )
            self.assertEqual(rc_r, 0, err_r)
            v20 = yaml.safe_load(out_v20.read_text(encoding="utf-8"))
            self.assertEqual(v20["review"]["version"], "2.0")
            self.assertEqual(
                v20["version_history"][-1]["summary"], "Custom CLI summary"
            )

            rc_bad_v, _, err_bad_v = _run_cli(
                [
                    "regenerate",
                    str(frozen_out),
                    str(patch_file),
                    "--next-version",
                    "0.9",
                ]
            )
            self.assertEqual(rc_bad_v, 1)
            self.assertIn("must be greater", err_bad_v)

            # Reject scalar string / non-list new_issues_discovered
            with self.assertRaisesRegex(TypeError, "list of strings"):
                regenerate_review_document(
                    base, {"new_issues_discovered": "Scalar string bug"}
                )
            with self.assertRaisesRegex(TypeError, "list of strings"):
                compute_change_report(
                    base,
                    base,
                    extra_issues="Scalar string",  # type: ignore[arg-type]
                )
            scalar_patch = tmp_dir / "scalar-issue.yaml"
            scalar_patch.write_text(
                "new_issues_discovered: 'Scalar string bug'\n", encoding="utf-8"
            )
            rc_sc, _, err_sc = _run_cli(
                ["regenerate", str(frozen_out), str(scalar_patch)]
            )
            self.assertEqual(rc_sc, 1)
            self.assertIn("list of strings", err_sc)

    def test_verify_approvals_allows_handover_manifest_and_blocks_bypass(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()
            subprocess.run(
                ["git", "-C", str(repo), "init", "-b", "main"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(repo), "config", "user.name", "Alice"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "config",
                    "user.email",
                    "alice@example.com",
                ],
                check=True,
                capture_output=True,
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            frozen = freeze_review_document(
                _load_sample(), timestamp="2026-12-14T15:30:00Z"
            )
            frozen_path = air_dir / "air-review-v1.0-frozen.yaml"
            frozen_path.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            _, manifest_path, manifest = export_handover_package(
                frozen_path, output_dir=air_dir, manifest_format="yaml"
            )

            # 1. Staging valid frozen YAML + handover manifest passes pre-commit
            #    and fix does not warn SKIPPED INVALID AIR YAML.
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "add",
                    str(frozen_path.relative_to(repo)),
                    str(manifest_path.relative_to(repo)),
                ],
                check=True,
                capture_output=True,
            )
            out_pc, err_pc = io.StringIO(), io.StringIO()
            with redirect_stdout(out_pc), redirect_stderr(err_pc):
                rc_pc = verify_approvals_main(
                    ["pre-commit", "--repo", str(repo)]
                )
            self.assertEqual(rc_pc, 0, err_pc.getvalue())

            out_fix, err_fix = io.StringIO(), io.StringIO()
            with redirect_stdout(out_fix), redirect_stderr(err_fix):
                rc_fix = verify_approvals_main(["fix", "--repo", str(repo)])
            self.assertEqual(rc_fix, 0, err_fix.getvalue())
            self.assertNotIn("SKIPPED INVALID", err_fix.getvalue())

            # Commit initial frozen YAML and a tracked review YAML named with
            # the manifest suffix to test overwrite-bypass protection.
            tricky_review = air_dir / "fake-handover-manifest.yaml"
            tricky_review.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "add",
                    str(tricky_review.relative_to(repo)),
                ],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "add initial air files",
                ],
                check=True,
                capture_output=True,
            )

            # 2. Overwriting a tracked review YAML with a handover manifest must
            #    be blocked by pre-commit.
            tricky_review.write_text(
                yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8"
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "add",
                    str(tricky_review.relative_to(repo)),
                ],
                check=True,
                capture_output=True,
            )
            out_ov, err_ov = io.StringIO(), io.StringIO()
            with redirect_stdout(out_ov), redirect_stderr(err_ov):
                rc_ov = verify_approvals_main(
                    ["pre-commit", "--repo", str(repo)]
                )
            self.assertEqual(rc_ov, 1)
            self.assertIn("AIR VALIDATION ERROR", err_ov.getvalue())

            # Restore tricky_review and test staging a malformed manifest
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "checkout",
                    "HEAD",
                    "--",
                    str(tricky_review.relative_to(repo)),
                ],
                check=True,
                capture_output=True,
            )
            bad_mf = air_dir / "air-review-v1.1-handover-manifest.yaml"
            bad_mf.write_text(
                "handover_type: air_review_evolution\nreview_id: x\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "add",
                    str(bad_mf.relative_to(repo)),
                ],
                check=True,
                capture_output=True,
            )
            out_bm, err_bm = io.StringIO(), io.StringIO()
            with redirect_stdout(out_bm), redirect_stderr(err_bm):
                rc_bm = verify_approvals_main(
                    ["pre-commit", "--repo", str(repo)]
                )
            self.assertEqual(rc_bm, 1)
            self.assertIn("AIR VALIDATION ERROR", err_bm.getvalue())

    def test_modify_walkthroughs_require_reapproval_downgrades_annotations(
        self,
    ) -> None:
        base = _load_sample()
        base["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-002",
                "type": "drill_down_code",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "code_targets": [{"path": "src/a.cpp", "lines": "1-20"}],
                },
                "request": {
                    "title": "Inspect a.cpp",
                    "description": "Line walkthrough.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["generate_code_walkthrough"],
                "created_at": "2026-12-13T10:35:00Z",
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
        )
        # Parent walkthrough is pending, while ANN-1 is approved with a stamped
        # item_sha256 digest.
        approved_ann = {
            "id": "ANN-1",
            "path": "src/a.cpp",
            "lines": "5-10",
            "code": "init();",
            "explanation": "Initializes state.",
            "approval_status": "approved",
            "approvals": [
                {
                    "id": "APP-ANN-1",
                    "reviewer": {
                        "name": "Alice",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "item_sha256": "a" * 64,
                }
            ],
            "comments": [
                {
                    "id": "CMT-ANN-1",
                    "author": {"name": "Alice", "email": "alice@example.com"},
                    "created_at": "2026-12-13T11:00:00Z",
                    "text": "Looks good.",
                }
            ],
        }
        base["code_walkthroughs"] = [
            {
                "id": "AIR-CW-001",
                "title": "Walkthrough a.cpp",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-002",
                "summary": "Review a.cpp lines.",
                "targets": [{"path": "src/a.cpp", "lines": "1-20"}],
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                },
                "annotations": [approved_ann],
            }
        ]
        self.assertEqual(validate_review_data(base), [])

        updated_ann = copy.deepcopy(approved_ann)
        updated_ann["explanation"] = "Updated explanation after deep check."
        v11, report = regenerate_review_document(
            base,
            {
                "modify_walkthroughs": [
                    {
                        "id": "AIR-CW-001",
                        "annotations": [updated_ann],
                        "require_reapproval": True,
                    }
                ]
            },
            timestamp="2026-12-14T16:00:00Z",
        )
        ann_after = v11["code_walkthroughs"][0]["annotations"][0]
        self.assertEqual(ann_after["approval_status"], "needs_reapproval")
        self.assertEqual(ann_after["approvals"][0]["status"], "pending")
        self.assertIsNone(ann_after["approvals"][0]["approved_in_version"])
        self.assertNotIn("item_sha256", ann_after["approvals"][0])
        self.assertIn("ANN-1", report["decisions_requiring_reapproval"])
        self.assertEqual(validate_review_data(v11, previous_data=base), [])


if __name__ == "__main__":
    unittest.main()
