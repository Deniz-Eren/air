##
# @file     test_handover_review.py
# @brief    Unit tests for AIR handover contract, approval sealing, conformance
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable tests for tools/air/handover_review.py and conformance rules."""

# need:: VER_HANDOVER_0001

from __future__ import annotations

import copy
import importlib.util
import io
import json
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

from code_fingerprint import compute_review_body_sha256, stamp_review_hashes
from handover_review import (
    approve_review_document,
    build_final_report,
    check_handover_readiness,
    render_conformance_markdown,
    render_final_report_markdown,
    render_preflight_markdown,
    run_handover_preflight,
    verify_implementation_conformance,
)
from handover_review import main as handover_main
from validate_review import compute_content_sha256, validate_review_data

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _make_ready_review(*, include_system_skill: bool = True) -> dict[str, Any]:
    """Return a clean review ready for approval with approved + deferred."""
    data = _load_sample()
    data["review"]["status"] = "completed"
    data["review_evolution"]["status"] = "completed"
    data["review_evolution"]["expansion_requests"][0]["processing"] = {
        "status": "resolved",
        "agent_response": "Concurrency details resolved.",
        "resolved_in_version": "1.0",
    }

    # Resolve CONC-001 as approved
    for dec in data["decisions"]:
        if dec["id"] == "CONC-001":
            dec["human_decision"]["disposition"] = "change_to_option"
            dec["human_decision"]["selected_option_id"] = (
                "opt_atomics_and_mutex"
            )
            dec["human_decision"]["approvals"] = [
                {
                    "id": "APP-CONC-001-1",
                    "reviewer": {
                        "name": "Project Owner",
                        "email": "owner@example.com",
                    },
                    "disposition": "change_to_option",
                    "selected_option_id": "opt_atomics_and_mutex",
                    "custom_solution": None,
                    "decided_at": "2026-12-13T11:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            dec["lifecycle"]["review_status"] = "reviewed"
            dec["lifecycle"]["approval_status"] = "approved"
            dec["lifecycle"]["approved_in_version"] = "1.0"

    if include_system_skill:
        data["domains"].append(
            {
                "id": "build_and_project_integration",
                "title": "Build and Project Integration",
                "description": "Modular build and test harness wiring.",
                "category": "project_integration",
                "applicable": True,
                "sections": [
                    {
                        "id": "build_system_structure",
                        "title": "Build System Structure",
                    }
                ],
            }
        )
        data["domains"].append(
            {
                "id": "project_scaffolding",
                "title": "Project Scaffolding",
                "description": "Agent governance and installed skills.",
                "category": "project_scaffolding",
                "applicable": True,
                "sections": [
                    {
                        "id": "skills",
                        "title": "Local and System Skills",
                    }
                ],
            }
        )
        data["decisions"].append(
            {
                "id": "SCAF-001",
                "domain": "project_scaffolding",
                "section": "skills",
                "title": "Shared read-only system skill feedback",
                "question": "What feedback should be sent upstream?",
                "context": "Installed under .agents/skills/shared-lint/.",
                "why_it_matters": "System skills stay read-only locally.",
                "current_implementation": {
                    "summary": "Read-only system skill v1.2.0.",
                    "option_id": "opt_keep_upstream",
                    "spans_multiple": False,
                },
                "evidence": [
                    {
                        "path": ".agents/skills/shared-lint/SKILL.md",
                        "lines": "1-15",
                        "symbol": None,
                        "kind": "doc",
                        "summary": "Installed read-only system skill.",
                    }
                ],
                "documented_intention": "Managed by upstream platform team.",
                "inferred_rationale": None,
                "confidence": "verified",
                "options": [
                    {
                        "id": "opt_keep_upstream",
                        "label": "Keep unchanged",
                        "summary": "No upstream change request.",
                        "advantages": ["Zero upstream coordination"],
                        "disadvantages": ["Current warning remains"],
                        "consequences": "No upstream change.",
                    },
                    {
                        "id": "opt_request_upstream",
                        "label": "Request upstream option",
                        "summary": "Send YAML feedback to upstream producer.",
                        "advantages": ["Improves shared skill cleanly"],
                        "disadvantages": ["Waits on upstream release"],
                        "consequences": "Tracked as upstream feedback only.",
                    },
                ],
                "recommendation": {
                    "option_id": "opt_request_upstream",
                    "rationale": "Send structured feedback upstream.",
                    "subjective_tradeoff": False,
                },
                "consequences": {
                    "accept_existing": "Keep current skill behavior.",
                    "change": "Communicate request to upstream producer.",
                },
                "human_decision": {
                    "disposition": "change_to_option",
                    "selected_option_id": "opt_request_upstream",
                    "custom_solution": None,
                    "additional_requirements": [],
                    "approvals": [
                        {
                            "id": "APP-SCAF-001-1",
                            "reviewer": {
                                "name": "Project Owner",
                                "email": "owner@example.com",
                            },
                            "disposition": "change_to_option",
                            "selected_option_id": "opt_request_upstream",
                            "custom_solution": None,
                            "decided_at": "2026-12-13T11:10:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    ],
                    "comments": [
                        {
                            "id": "CMT-SCAF-001-1",
                            "author": {
                                "name": "Project Owner",
                                "email": "owner@example.com",
                            },
                            "created_at": "2026-12-13T11:10:00Z",
                            "text": "Send this request to platform-skills.",
                        }
                    ],
                },
                "relationships": {
                    "depends_on": [],
                    "impacts": [],
                    "related_decisions": [],
                    "related_requirements": [],
                    "related_components": [
                        ".agents/skills/shared-lint/SKILL.md"
                    ],
                },
                "artifact_scope": {
                    "ownership": "system_skill",
                    "modifiable_locally": False,
                    "skill_name": "shared-lint",
                    "skill_version": "1.2.0",
                    "installed_path": ".agents/skills/shared-lint/SKILL.md",
                    "upstream_producer": "platform-skills-team",
                    "upstream_communication_note": "Submit upstream PR/issue.",
                },
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                    "superseded_by": None,
                    "introduced_in_version": "1.0",
                    "last_modified_in_version": "1.0",
                },
            }
        )

    return data


def _make_approved_review(
    *, include_system_skill: bool = True
) -> dict[str, Any]:
    return approve_review_document(
        _make_ready_review(include_system_skill=include_system_skill),
        reviewer_name="Project Owner",
        reviewer_email="owner@example.com",
        approval_note="Approved for refactoring handover.",
        timestamp="2026-12-14T10:00:00Z",
    )


def _full_local_conformance_records() -> list[dict[str, Any]]:
    return [
        {
            "decision_id": "TECH-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "CMakeLists.txt",
                    "lines": "1-10",
                    "symbol": None,
                    "kind": "build",
                    "summary": "Out-of-source CMake + CTest build kept.",
                }
            ],
            "notes": "Verified CMake out-of-source build.",
        },
        {
            "decision_id": "ARCH-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/runtime/event_loop.cpp",
                    "lines": "1-20",
                    "symbol": "BoundedQueue",
                    "kind": "source",
                    "summary": "UDP reader decoupled from SQLite writer.",
                }
            ],
            "notes": "Bounded 4096-frame queue implemented with tests.",
        },
        {
            "decision_id": "CONC-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/runtime/metrics.hpp",
                    "lines": "1-15",
                    "symbol": "RuntimeMetrics",
                    "kind": "source",
                    "summary": "Atomic metrics and mutex-guarded queue.",
                }
            ],
            "notes": "Synchronised with atomics and mutex.",
        },
        {
            "decision_id": "ERR-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/parser/json_frame.cpp",
                    "lines": "1-20",
                    "symbol": "parse_frame",
                    "kind": "source",
                    "summary": "Returns StatusOr<Frame> with retry logging.",
                }
            ],
            "notes": "StatusOr<T> adopted across parser and storage.",
        },
    ]


class HandoverReviewTests(unittest.TestCase):
    """Falsifiable unit tests for Phase 6, Phase 7, and Phase 8 handover."""

    def test_validate_review_conformance_rules(self) -> None:
        # Non-approved review cannot carry verification results
        unapp = _make_ready_review()
        unapp["implementation_verification"] = {
            "status": "verified",
            "verified_at": "2026-12-14T12:00:00Z",
            "conformance_records": _full_local_conformance_records(),
        }
        codes = {f.code for f in validate_review_data(unapp)}
        self.assertIn("unapproved_verification", codes)

        # Approved review with valid full local records passes (DATA-001
        # deferred and SCAF-001 read-only are excluded cleanly).
        good = _make_approved_review()
        good["implementation_verification"] = {
            "status": "verified",
            "verified_at": "2026-12-14T12:00:00Z",
            "conformance_records": _full_local_conformance_records(),
        }
        good["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            good
        )
        self.assertEqual(validate_review_data(good), [])

        # Missing verified_at fails
        no_ts = copy.deepcopy(good)
        no_ts["implementation_verification"]["verified_at"] = None
        no_ts["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            no_ts
        )
        self.assertIn(
            "missing_verified_at", {f.code for f in validate_review_data(no_ts)}
        )

        # Duplicate decision_id in conformance_records fails
        dup = copy.deepcopy(good)
        dup["implementation_verification"]["conformance_records"].append(
            copy.deepcopy(_full_local_conformance_records()[0])
        )
        dup["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            dup
        )
        self.assertIn(
            "duplicate_conformance_record",
            {f.code for f in validate_review_data(dup)},
        )

        # Targeting deferred decision fails
        def_target = copy.deepcopy(good)
        def_target["implementation_verification"]["conformance_records"].append(
            {
                "decision_id": "DATA-001",
                "status": "implemented",
                "evidence": [
                    {
                        "path": "src/storage/sqlite_store.cpp",
                        "kind": "source",
                        "summary": "Unexpected conformance on deferred item.",
                    }
                ],
                "notes": "Should fail.",
            }
        )
        def_target["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(def_target)
        )
        self.assertIn(
            "unapproved_conformance_target",
            {f.code for f in validate_review_data(def_target)},
        )

        # Targeting read-only upstream decision (SCAF-001) fails
        ro_target = copy.deepcopy(good)
        ro_target["implementation_verification"]["conformance_records"].append(
            {
                "decision_id": "SCAF-001",
                "status": "implemented",
                "evidence": [
                    {
                        "path": ".agents/skills/shared-lint/SKILL.md",
                        "kind": "doc",
                        "summary": "Should not map read-only upstream skill.",
                    }
                ],
                "notes": "Non-actionable target.",
            }
        )
        ro_target["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(ro_target)
        )
        self.assertIn(
            "non_actionable_conformance_target",
            {f.code for f in validate_review_data(ro_target)},
        )

        # Deviated record without evidence or notes fails validator
        bad_notes = copy.deepcopy(good)
        bad_notes["implementation_verification"]["status"] = (
            "verified_with_deviations"
        )
        bad_notes["implementation_verification"]["conformance_records"][1] = {
            "decision_id": "ARCH-001",
            "status": "deviated",
            "evidence": [],
            "notes": "   ",
        }
        bad_notes["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_notes)
        )
        bad_notes_codes = {f.code for f in validate_review_data(bad_notes)}
        self.assertIn("missing_conformance_evidence", bad_notes_codes)
        self.assertIn("missing_conformance_notes", bad_notes_codes)

        # Missing evidence on implemented record fails
        no_ev = copy.deepcopy(good)
        no_ev["implementation_verification"]["conformance_records"][0][
            "evidence"
        ] = []
        no_ev["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            no_ev
        )
        self.assertIn(
            "missing_conformance_evidence",
            {f.code for f in validate_review_data(no_ev)},
        )

        # Missing conformance record for an actionable approved decision fails
        missing_rec = copy.deepcopy(good)
        missing_rec["implementation_verification"]["conformance_records"].pop()
        missing_rec["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(missing_rec)
        )
        self.assertIn(
            "missing_conformance_records",
            {f.code for f in validate_review_data(missing_rec)},
        )

        # Status 'verified' with a 'deviated' record conflicts
        conflict = copy.deepcopy(good)
        conflict["implementation_verification"]["conformance_records"][1][
            "status"
        ] = "deviated"
        conflict["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(conflict)
        )
        self.assertIn(
            "conformance_status_conflict",
            {f.code for f in validate_review_data(conflict)},
        )

        # Status 'verified_with_deviations' with 'deviated' record passes
        conflict["implementation_verification"]["status"] = (
            "verified_with_deviations"
        )
        conflict["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(conflict)
        )
        self.assertEqual(validate_review_data(conflict), [])

        # Status 'verified_with_deviations' with 'not_implemented' fails
        bad_dev = copy.deepcopy(conflict)
        bad_dev["implementation_verification"]["conformance_records"][2][
            "status"
        ] = "not_implemented"
        bad_dev["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_dev)
        )
        self.assertIn(
            "conformance_status_conflict",
            {f.code for f in validate_review_data(bad_dev)},
        )

        # Status 'verified_with_deviations' with zero deviations fails
        all_imp = copy.deepcopy(good)
        all_imp["implementation_verification"]["status"] = (
            "verified_with_deviations"
        )
        all_imp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(all_imp)
        )
        self.assertIn(
            "conformance_status_conflict",
            {f.code for f in validate_review_data(all_imp)},
        )

    def test_check_readiness_blockers_dependencies_and_categories(self) -> None:
        # Raw sample review has open expansion and unresolved CONC-001
        sample = _load_sample()
        res_sample = check_handover_readiness(sample, strict_completion=True)
        self.assertFalse(res_sample["ready_for_approval"])
        self.assertEqual(res_sample["open_expansions"], ["AIR-EXP-001"])
        self.assertEqual(res_sample["unresolved_decisions"], ["CONC-001"])
        self.assertEqual(res_sample["deferred_decisions"], ["DATA-001"])

        # Clean ready review passes check with strict_completion=True
        ready = _make_ready_review()
        res_ready = check_handover_readiness(ready, strict_completion=True)
        self.assertTrue(res_ready["ready_for_approval"])
        self.assertFalse(res_ready["ready_for_handover"])
        self.assertEqual(res_ready["deferred_decisions"], ["DATA-001"])
        self.assertEqual(len(res_ready["upstream_feedback_decisions"]), 1)
        self.assertEqual(
            res_ready["upstream_feedback_decisions"][0]["decision_id"],
            "SCAF-001",
        )
        self.assertNotIn("SCAF-001", res_ready["local_actionable_decisions"])
        self.assertIn(
            "project_scaffolding", res_ready["coverage"]["by_category"]
        )
        self.assertIn(
            "project_integration", res_ready["coverage"]["by_category"]
        )
        self.assertIn(
            "rejected", res_ready["coverage"]["by_category"]["project_content"]
        )

        # Rejected decision increments by_category rejected counter
        with_rej = copy.deepcopy(ready)
        for d in with_rej["decisions"]:
            if d["id"] == "DATA-001":
                d["lifecycle"]["approval_status"] = "rejected"
                d["human_decision"]["approvals"][0]["status"] = "rejected"
        res_rej = check_handover_readiness(with_rej, strict_completion=True)
        self.assertEqual(
            res_rej["coverage"]["by_category"]["project_content"]["rejected"], 1
        )

        # Approved decision depending on deferred DATA-001 blocks handover
        dep_conflict = copy.deepcopy(ready)
        dep_conflict["decisions"][1]["relationships"]["depends_on"] = [
            "DATA-001"
        ]
        res_dep = check_handover_readiness(dep_conflict, strict_completion=True)
        self.assertFalse(res_dep["ready_for_approval"])
        self.assertTrue(
            any("DATA-001" in b for b in res_dep["blockers"]),
            res_dep["blockers"],
        )

        # Circular dependency (ARCH-001 -> ERR-001 -> ARCH-001) blocks handover
        cyc = copy.deepcopy(ready)
        cyc["decisions"][1]["relationships"]["depends_on"] = ["ERR-001"]
        res_cyc = check_handover_readiness(cyc, strict_completion=True)
        self.assertFalse(res_cyc["ready_for_approval"])
        self.assertTrue(
            any(
                "Circular decision dependency" in b for b in res_cyc["blockers"]
            )
        )

        # Missing commit_ref blocks handover
        no_ref = copy.deepcopy(ready)
        no_ref["project"]["commit_ref"] = ""
        res_ref = check_handover_readiness(no_ref, strict_completion=True)
        self.assertFalse(res_ref["ready_for_approval"])
        self.assertFalse(res_ref["commit_ref_present"])

        # Stale source code detected when --repo is provided
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "CMakeLists.txt").write_text("cmake v1\n", encoding="utf-8")
            (repo / "src/runtime").mkdir(parents=True)
            (repo / "src/runtime/event_loop.cpp").write_text(
                "void step() {}\n", encoding="utf-8"
            )
            (repo / "src/runtime/metrics.hpp").write_text(
                "struct Metrics {};\n", encoding="utf-8"
            )
            (repo / "src/parser").mkdir(parents=True)
            (repo / "src/parser/json_frame.cpp").write_text(
                "bool parse_frame() { return true; }\n", encoding="utf-8"
            )
            (repo / "src/storage").mkdir(parents=True)
            (repo / "src/storage/sqlite_store.cpp").write_text(
                "void flush() {}\n", encoding="utf-8"
            )
            (repo / "docs").mkdir(parents=True)
            (repo / "docs/architecture.md").write_text(
                "# Arch\n", encoding="utf-8"
            )
            (repo / "docs/storage.md").write_text("# Store\n", encoding="utf-8")
            (repo / ".agents/skills/shared-lint").mkdir(parents=True)
            (repo / ".agents/skills/shared-lint/SKILL.md").write_text(
                "# Skill\n", encoding="utf-8"
            )

            stamped = copy.deepcopy(ready)
            stamp_review_hashes(stamped, repo)
            self.assertTrue(
                check_handover_readiness(
                    stamped, strict_completion=True, repo_root=repo
                )["ready_for_approval"]
            )

            # Mutate cited source file -> stale approval blocker triggers
            (repo / "CMakeLists.txt").write_text("cmake v2\n", encoding="utf-8")
            res_stale = check_handover_readiness(
                stamped, strict_completion=True, repo_root=repo
            )
            self.assertFalse(res_stale["ready_for_approval"])
            self.assertTrue(res_stale["stale_approvals"])

        # Invalid schema returns clean structured error without KeyError or
        # AttributeError even on null or non-dict top-level blocks.
        for bad_doc in (
            {"broken": True},
            {"review": None, "refactoring_handover": "bad"},
            {"review": "bad", "project": []},
        ):
            res_bad = check_handover_readiness(bad_doc)
            self.assertFalse(res_bad["ready_for_approval"])
            self.assertTrue(res_bad["blockers"])
            pre_bad = run_handover_preflight(bad_doc)
            self.assertFalse(pre_bad["preflight_passed"])
            self.assertTrue(pre_bad["blockers"])

    def test_approve_seals_and_never_manufactures_approval(self) -> None:
        ready = _make_ready_review()
        sealed = approve_review_document(
            ready,
            reviewer_name="Project Owner",
            reviewer_email="owner@example.com",
            approval_note="Ready for Phase 7.",
            priorities=["Refactor ingestion first."],
            known_risks=["Queue sizing risk."],
            technical_debt=["Align architecture docs."],
            timestamp="2026-12-14T10:30:00Z",
        )
        self.assertEqual(
            validate_review_data(sealed, strict_completion=True), []
        )
        self.assertEqual(sealed["review"]["status"], "approved")
        self.assertTrue(sealed["refactoring_handover"]["ready_for_handover"])
        self.assertEqual(
            sealed["refactoring_handover"]["approved_at"],
            "2026-12-14T10:30:00Z",
        )
        self.assertEqual(
            sealed["review"]["integrity"]["content_sha256"],
            compute_content_sha256(sealed),
        )
        # Deferred DATA-001 must remain explicitly deferred and NOT approved
        data_dec = next(d for d in sealed["decisions"] if d["id"] == "DATA-001")
        self.assertEqual(data_dec["human_decision"]["disposition"], "defer")
        self.assertEqual(data_dec["lifecycle"]["approval_status"], "deferred")
        self.assertIsNone(data_dec["lifecycle"]["approved_in_version"])

        # Unresolved pending decision fails by default, preserved with flag
        with_pending = _make_ready_review()
        conc = next(
            d for d in with_pending["decisions"] if d["id"] == "CONC-001"
        )
        conc["human_decision"]["disposition"] = "pending"
        conc["human_decision"]["selected_option_id"] = None
        conc["human_decision"]["approvals"] = []
        conc["lifecycle"]["review_status"] = "unreviewed"
        conc["lifecycle"]["approval_status"] = "pending"
        conc["lifecycle"]["approved_in_version"] = None

        with self.assertRaisesRegex(ValueError, "not ready for approval"):
            approve_review_document(
                with_pending,
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
            )

        approved_with_pending = approve_review_document(
            with_pending,
            reviewer_name="Project Owner",
            reviewer_email="owner@example.com",
            allow_unresolved=True,
        )
        self.assertEqual(validate_review_data(approved_with_pending), [])
        conc_after = next(
            d
            for d in approved_with_pending["decisions"]
            if d["id"] == "CONC-001"
        )
        self.assertEqual(conc_after["human_decision"]["disposition"], "pending")
        self.assertEqual(conc_after["lifecycle"]["approval_status"], "pending")

        # Open expansion always blocks approval even with allow_unresolved=True
        with self.assertRaisesRegex(ValueError, "Open expansion"):
            approve_review_document(
                _load_sample(),
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
                allow_unresolved=True,
            )

        # Partial reviewer flags rejected
        with self.assertRaisesRegex(ValueError, "both --reviewer-name"):
            approve_review_document(ready, reviewer_name="Only Name")

        # Updating commit_ref on a pre-hashed YAML succeeds cleanly
        pre_hashed = copy.deepcopy(ready)
        pre_hashed["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(pre_hashed)
        )
        re_ref = approve_review_document(
            pre_hashed,
            reviewer_name="Project Owner",
            reviewer_email="owner@example.com",
            commit_ref="deadbeef1234",
            timestamp="2026-12-14T10:35:00Z",
        )
        self.assertEqual(re_ref["project"]["commit_ref"], "deadbeef1234")
        self.assertEqual(validate_review_data(re_ref), [])

    def test_final_report_covers_all_14_sections_and_separates_states(
        self,
    ) -> None:
        approved = _make_approved_review()
        report = build_final_report(approved)
        md = render_final_report_markdown(report)

        expected_headings = [
            "## 1. Project Overview",
            "## 2. Discovered Architecture",
            "## 3. Key Design Decisions",
            "## 4. Approved Decisions",
            "## 5. Deferred Decisions",
            "## 6. Rejected Existing Decisions",
            "## 7. Major Recommended Changes",
            "## 8. Uncertainty Register",
            "## 9. Technical Debt",
            "## 10. Architectural Risks",
            "## 11. Requirements and Verification Gaps",
            "## 12. Review Coverage",
            "## 13. Outstanding Issues",
            "## 14. Refactoring Priorities",
        ]
        for heading in expected_headings:
            self.assertIn(heading, md, f"Missing report heading: {heading}")

        # Deferred item must appear in Deferred section, not Approved section
        approved_ids = {d["id"] for d in report["approved_decisions"]}
        deferred_ids = {d["id"] for d in report["deferred_decisions"]}
        self.assertIn("DATA-001", deferred_ids)
        self.assertNotIn("DATA-001", approved_ids)
        self.assertIn("DATA-001", md)
        self.assertIn("NOT approved", md)

        # Rejected existing choices include ARCH-001 and ERR-001.
        rej_ids = {d["id"] for d in report["rejected_existing_decisions"]}
        self.assertIn("ARCH-001", rej_ids)
        self.assertIn("ERR-001", rej_ids)
        self.assertNotIn("TECH-001", rej_ids)

        # Read-only upstream skill feedback surfaced in report
        self.assertEqual(len(report["upstream_feedback"]), 1)
        self.assertIn("platform-skills-team", md)

        # Rejected decision renders clearly in Section 6 and Section 12
        with_rej = copy.deepcopy(approved)
        for dec in with_rej["decisions"]:
            if dec["id"] == "DATA-001":
                dec["lifecycle"]["approval_status"] = "rejected"
                dec["human_decision"]["approvals"][0]["status"] = "rejected"
        with_rej["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(with_rej)
        )
        rej_md = render_final_report_markdown(build_final_report(with_rej))
        rej_flat = " ".join(rej_md.split())
        self.assertIn(
            "rejected current approach without an approved replacement "
            "(NOT approved).",
            rej_flat,
        )
        self.assertIn("1 rejected,", rej_flat)

        # Malformed YAML rejected
        with self.assertRaises(ValueError):
            build_final_report({"invalid": True})

    def test_preflight_handover_gate_phased_plan_and_readonly_segregation(
        self,
    ) -> None:
        # Unapproved review fails preflight
        unapp_pre = run_handover_preflight(_make_ready_review())
        self.assertFalse(unapp_pre["preflight_passed"])
        self.assertTrue(
            any(
                "review.status == 'approved'" in b
                for b in unapp_pre["blockers"]
            )
        )

        # Sealed approved review passes preflight
        approved = _make_approved_review()
        pre = run_handover_preflight(approved)
        self.assertTrue(pre["preflight_passed"], pre["blockers"])
        self.assertTrue(pre["human_plan_approval_required"])
        self.assertFalse(pre["ready_for_implementation"])

        # Topological order: ARCH-001 before CONC-001 and ERR-001
        phases = pre["phased_plan_outline"]
        self.assertGreaterEqual(len(phases), 2)
        self.assertIn("ARCH-001", phases[0]["decision_ids"])
        self.assertIn("TECH-001", phases[0]["decision_ids"])
        phase2_ids = phases[1]["decision_ids"]
        self.assertIn("CONC-001", phase2_ids)
        self.assertIn("ERR-001", phase2_ids)

        # Read-only system skill SCAF-001 excluded from local actionable plan
        actionable_ids = {d["decision_id"] for d in pre["actionable_decisions"]}
        self.assertNotIn("SCAF-001", actionable_ids)
        self.assertNotIn("DATA-001", actionable_ids)
        self.assertEqual(
            [u["decision_id"] for u in pre["upstream_feedback"]], ["SCAF-001"]
        )
        self.assertEqual(
            [
                e["decision_id"]
                for e in pre["deferred_and_unresolved_exclusions"]
            ],
            ["DATA-001"],
        )

        # Affected requirements and components extracted
        self.assertIn("SYS_INGEST_0001", pre["affected_requirements"])
        self.assertIn("src/runtime/event_loop.cpp", pre["affected_components"])

        md = render_preflight_markdown(pre)
        self.assertIn("Human Plan Approval Required", md)
        self.assertIn("## Warnings and Impact Alerts", md)
        self.assertIn("## Interface and Contract Impacts", md)
        self.assertIn("## Test and Verification Impacts", md)
        self.assertIn("Read-Only Upstream Skill Feedback", md)
        self.assertIn("SCAF-001", md)

    def test_verify_conformance_immutability_evidence_and_statuses(
        self,
    ) -> None:
        approved = _make_approved_review()
        orig_body_hash = compute_review_body_sha256(approved)

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for rel in (
                "CMakeLists.txt",
                "src/runtime/event_loop.cpp",
                "src/runtime/metrics.hpp",
                "src/parser/json_frame.cpp",
            ):
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("// implemented\n", encoding="utf-8")

            # 1) Full verified conformance
            updated, rep = verify_implementation_conformance(
                approved,
                conformance_records=_full_local_conformance_records(),
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-14T15:00:00Z",
            )
            self.assertEqual(rep["status"], "verified", rep["errors"])
            self.assertTrue(rep["immutability_verified"])
            self.assertTrue(rep["schema_valid"])
            self.assertEqual(
                compute_review_body_sha256(updated), orig_body_hash
            )
            self.assertEqual(validate_review_data(updated), [])
            self.assertEqual(rep["summary"]["implemented"], 4)
            self.assertEqual(rep["summary"]["unverified"], 0)
            self.assertEqual(rep["summary"]["deferred_unapproved"], 1)
            self.assertEqual(rep["summary"]["upstream_readonly_excluded"], 1)
            md = render_conformance_markdown(rep)
            self.assertIn("AIR Implementation Conformance Report", md)
            self.assertIn("SCAF-001", md)

            # 2) Documented deviation -> verified_with_deviations
            dev_records = copy.deepcopy(_full_local_conformance_records())
            dev_records[1]["status"] = "deviated"
            dev_records[1]["notes"] = (
                "Used 2048-frame default due to RAM limit; human signed off."
            )
            upd_dev, rep_dev = verify_implementation_conformance(
                approved,
                conformance_records=dev_records,
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep_dev["status"], "verified_with_deviations")
            self.assertEqual(validate_review_data(upd_dev), [])

            # 3) Missing conformance record -> failed with unverified list
            incomplete_records = _full_local_conformance_records()[:-1]
            _, rep_inc = verify_implementation_conformance(
                approved,
                conformance_records=incomplete_records,
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep_inc["status"], "failed")
            self.assertEqual(rep_inc["unverified"], ["ERR-001"])

            # 4) Missing cited file in --repo -> failed
            bad_path_records = copy.deepcopy(_full_local_conformance_records())
            bad_path_records[0]["evidence"][0]["path"] = "src/does_not_exist.py"
            _, rep_missing_file = verify_implementation_conformance(
                approved,
                conformance_records=bad_path_records,
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep_missing_file["status"], "failed")
            self.assertTrue(
                any("existing file" in e for e in rep_missing_file["errors"])
            )

            # 5) Silently altered approved decision -> immutability failure!
            tampered = copy.deepcopy(approved)
            arch = next(
                d for d in tampered["decisions"] if d["id"] == "ARCH-001"
            )
            arch["human_decision"]["disposition"] = "accept_existing"
            arch["human_decision"]["selected_option_id"] = "opt_monolithic_loop"
            arch["human_decision"]["approvals"][0]["disposition"] = (
                "accept_existing"
            )
            arch["human_decision"]["approvals"][0]["selected_option_id"] = (
                "opt_monolithic_loop"
            )
            tampered["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(tampered)
            )
            _, rep_tamp = verify_implementation_conformance(
                tampered,
                conformance_records=_full_local_conformance_records(),
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep_tamp["status"], "failed")
            self.assertFalse(rep_tamp["immutability_verified"])
            self.assertTrue(
                any("Immutability violation" in e for e in rep_tamp["errors"])
            )

            # 6) Tampered content_sha256 without --baseline fails, keeps
            # immutability_verified False, and does NOT re-seal the digest!
            bad_sha = copy.deepcopy(approved)
            orig_bad_digest = bad_sha["review"]["integrity"]["content_sha256"]
            bad_sha["decisions"][0]["title"] = "Silently edited title"
            upd_bad_sha, rep_sha = verify_implementation_conformance(
                bad_sha,
                conformance_records=_full_local_conformance_records(),
                repo_root=repo,
            )
            self.assertEqual(rep_sha["status"], "failed")
            self.assertFalse(rep_sha["immutability_verified"])
            self.assertEqual(
                upd_bad_sha["review"]["integrity"]["content_sha256"],
                orig_bad_digest,
            )
            self.assertTrue(
                any("integrity_hash_mismatch" in e for e in rep_sha["errors"])
            )

            # 6b) Invalid --baseline (hash or schema) yields
            # immutability_verified False without crashing
            for bad_base in (
                {
                    **copy.deepcopy(approved),
                    "review": {
                        **copy.deepcopy(approved["review"]),
                        "integrity": {
                            "content_sha256": "0" * 64,
                            "generator_mode": "single_agent",
                        },
                    },
                },
                {"review": "bad"},
            ):
                _, rep_bad_base = verify_implementation_conformance(
                    approved,
                    conformance_records=_full_local_conformance_records(),
                    baseline_data=bad_base,
                    repo_root=repo,
                )
                self.assertEqual(rep_bad_base["status"], "failed")
                self.assertFalse(rep_bad_base["immutability_verified"])

            # 7) Non-actionable read-only target SCAF-001 rejected
            ro_recs = [
                *_full_local_conformance_records(),
                {
                    "decision_id": "SCAF-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "CMakeLists.txt",
                            "kind": "doc",
                            "summary": "Invalid local conformance.",
                        }
                    ],
                    "notes": "Should fail.",
                },
            ]
            _, rep_ro = verify_implementation_conformance(
                approved,
                conformance_records=ro_recs,
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep_ro["status"], "failed")
            self.assertTrue(
                any("non-actionable" in e for e in rep_ro["errors"])
            )

            # 8) Evidence path traversal, absolute path, and directory rejected
            for bad_ev_path in ("/etc/passwd", "../outside.txt", "."):
                trav_recs = copy.deepcopy(_full_local_conformance_records())
                trav_recs[0]["evidence"][0]["path"] = bad_ev_path
                _, rep_trav = verify_implementation_conformance(
                    approved,
                    conformance_records=trav_recs,
                    baseline_data=approved,
                    repo_root=repo,
                )
                self.assertEqual(
                    rep_trav["status"], "failed", f"Accepted {bad_ev_path}"
                )

            # 9) Walkthrough annotation approval tampering caught by baseline
            with_cw = copy.deepcopy(_make_ready_review())
            with_cw["review_evolution"]["expansion_requests"].append(
                {
                    "id": "AIR-EXP-009",
                    "type": "drill_down_code",
                    "kind": "investigation",
                    "priority": "low",
                    "target": {
                        "domain": "system_architecture",
                        "section": "core_topology",
                        "question_id": "ARCH-001",
                        "code_targets": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "lines": "1-10",
                                "kind": "file",
                            }
                        ],
                    },
                    "request": {
                        "title": "Inspect event loop",
                        "description": "Line walkthrough.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["generate_code_walkthrough"],
                    "created_at": "2026-12-13T10:30:00Z",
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
            with_cw["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-001",
                    "title": "Loop walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-009",
                    "summary": "Walks loop lines.",
                    "targets": [
                        {
                            "path": "src/runtime/event_loop.cpp",
                            "lines": "1-10",
                            "kind": "file",
                        }
                    ],
                    "annotations": [
                        {
                            "id": "ANN-1",
                            "path": "src/runtime/event_loop.cpp",
                            "lines": "1-2",
                            "code": "void step() {}",
                            "explanation": "Step body.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "APP-ANN-1",
                                    "reviewer": {
                                        "name": "Project Owner",
                                        "email": "owner@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-13T11:00:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                            "comments": [],
                        }
                    ],
                }
            ]
            cw_approved = approve_review_document(
                with_cw,
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
                timestamp="2026-12-14T10:00:00Z",
            )
            cw_tampered = copy.deepcopy(cw_approved)
            cw_tampered["code_walkthroughs"][0]["annotations"][0][
                "comments"
            ].append(
                {
                    "id": "CMT-TAMP",
                    "author": {
                        "name": "Mallory",
                        "email": "mallory@example.com",
                    },
                    "created_at": "2026-12-14T12:00:00Z",
                    "text": "Injected comment.",
                }
            )
            cw_tampered["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(cw_tampered)
            )
            _, rep_cw = verify_implementation_conformance(
                cw_tampered,
                conformance_records=_full_local_conformance_records(),
                baseline_data=cw_approved,
                repo_root=repo,
            )
            self.assertEqual(rep_cw["status"], "failed")
            self.assertFalse(rep_cw["immutability_verified"])

    def test_cli_subcommands_exit_codes_and_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = tmp / "repo"
            for rel in (
                "CMakeLists.txt",
                "src/runtime/event_loop.cpp",
                "src/runtime/metrics.hpp",
                "src/parser/json_frame.cpp",
                "src/storage/sqlite_store.cpp",
                "docs/architecture.md",
                "docs/storage.md",
                ".agents/skills/shared-lint/SKILL.md",
            ):
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("// sample\n", encoding="utf-8")

            ready_path = tmp / "v1.0.yaml"
            approved_path = tmp / "v1.0-approved.yaml"
            report_path = tmp / "report.md"
            plan_path = tmp / "plan.md"
            records_path = tmp / "records.yaml"
            verified_path = tmp / "v1.0-verified.yaml"
            conf_md_path = tmp / "conformance.md"

            ready_path.write_text(
                yaml.safe_dump(_make_ready_review(), sort_keys=False),
                encoding="utf-8",
            )
            records_path.write_text(
                yaml.safe_dump(
                    {"conformance_records": _full_local_conformance_records()},
                    sort_keys=False,
                ),
                encoding="utf-8",
            )

            # check -> 0
            out = io.StringIO()
            with redirect_stdout(out):
                rc = handover_main(
                    ["check", str(ready_path), "--strict-completion", "--json"]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(out.getvalue())["ready_for_approval"])

            # approve -> 0
            out = io.StringIO()
            with redirect_stdout(out):
                rc = handover_main(
                    [
                        "approve",
                        str(ready_path),
                        "-o",
                        str(approved_path),
                        "--reviewer-name",
                        "Project Owner",
                        "--reviewer-email",
                        "owner@example.com",
                        "--repo",
                        str(repo),
                        "--stamp-hashes",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(approved_path.is_file())
            self.assertTrue(json.loads(out.getvalue())["ready_for_handover"])

            # report -> 0
            rc = handover_main(
                ["report", str(approved_path), "-o", str(report_path)]
            )
            self.assertEqual(rc, 0)
            self.assertIn(
                "## 14. Refactoring Priorities",
                report_path.read_text(encoding="utf-8"),
            )

            # preflight -> 0
            rc = handover_main(
                [
                    "preflight",
                    str(approved_path),
                    "--repo",
                    str(repo),
                    "-o",
                    str(plan_path),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertIn(
                "Phased Refactoring Plan Outline",
                plan_path.read_text(encoding="utf-8"),
            )

            # verify -> 0
            rc = handover_main(
                [
                    "verify",
                    str(approved_path),
                    "--baseline",
                    str(approved_path),
                    "--records",
                    str(records_path),
                    "--repo",
                    str(repo),
                    "-o",
                    str(verified_path),
                    "--report",
                    str(conf_md_path),
                    "--strict",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(verified_path.is_file())
            self.assertIn("verified", conf_md_path.read_text(encoding="utf-8"))

            # verify --strict fails on verified_with_deviations
            dev_records = copy.deepcopy(_full_local_conformance_records())
            dev_records[0]["status"] = "deviated"
            dev_records[0]["notes"] = "Adjusted CMake preset."
            dev_rec_path = tmp / "dev-records.yaml"
            dev_rec_path.write_text(
                yaml.safe_dump({"conformance_records": dev_records}),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc_non_strict = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--baseline",
                        str(approved_path),
                        "--records",
                        str(dev_rec_path),
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_non_strict, 0)

            out = io.StringIO()
            with redirect_stdout(out):
                rc_strict = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--baseline",
                        str(approved_path),
                        "--records",
                        str(dev_rec_path),
                        "--repo",
                        str(repo),
                        "--strict",
                    ]
                )
            self.assertEqual(rc_strict, 1)

            # verify -o must NOT write semantically invalid YAML
            bad_ev_recs = copy.deepcopy(_full_local_conformance_records())
            bad_ev_recs[0]["evidence"] = []
            bad_ev_path = tmp / "bad-ev-records.yaml"
            bad_ev_path.write_text(
                yaml.safe_dump({"conformance_records": bad_ev_recs}),
                encoding="utf-8",
            )
            no_write_path = tmp / "should-not-exist.yaml"
            out = io.StringIO()
            with redirect_stdout(out):
                rc_bad = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--baseline",
                        str(approved_path),
                        "--records",
                        str(bad_ev_path),
                        "--repo",
                        str(repo),
                        "-o",
                        str(no_write_path),
                    ]
                )
            self.assertEqual(rc_bad, 1)
            self.assertFalse(no_write_path.exists())

            # verify -o must NOT write on tampered content_sha256
            tampered_doc = yaml.safe_load(
                approved_path.read_text(encoding="utf-8")
            )
            tampered_doc["decisions"][0]["title"] = "Tampered"
            tampered_path = tmp / "tampered.yaml"
            tampered_path.write_text(
                yaml.safe_dump(tampered_doc, sort_keys=False), encoding="utf-8"
            )
            forged_out = tmp / "forged-out.yaml"
            out = io.StringIO()
            with redirect_stdout(out):
                rc_tamp = handover_main(
                    [
                        "verify",
                        str(tampered_path),
                        "--records",
                        str(records_path),
                        "--repo",
                        str(repo),
                        "-o",
                        str(forged_out),
                    ]
                )
            self.assertEqual(rc_tamp, 1)
            self.assertFalse(forged_out.exists())

            # verify -o must NOT write on read-only target or missing file
            ro_bad_recs = [
                *_full_local_conformance_records(),
                {
                    "decision_id": "SCAF-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "CMakeLists.txt",
                            "kind": "doc",
                            "summary": "Invalid read-only target.",
                        }
                    ],
                    "notes": "Should not write output.",
                },
            ]
            ro_bad_path = tmp / "ro-bad-records.yaml"
            ro_bad_path.write_text(
                yaml.safe_dump({"conformance_records": ro_bad_recs}),
                encoding="utf-8",
            )
            ro_out = tmp / "ro-out.yaml"
            out = io.StringIO()
            with redirect_stdout(out):
                rc_ro_cli = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--baseline",
                        str(approved_path),
                        "--records",
                        str(ro_bad_path),
                        "--repo",
                        str(repo),
                        "-o",
                        str(ro_out),
                    ]
                )
            self.assertEqual(rc_ro_cli, 1)
            self.assertFalse(ro_out.exists())

            missing_ev_recs = copy.deepcopy(_full_local_conformance_records())
            missing_ev_recs[0]["evidence"][0]["path"] = "no/such/file.py"
            missing_ev_path = tmp / "missing-ev-records.yaml"
            missing_ev_path.write_text(
                yaml.safe_dump({"conformance_records": missing_ev_recs}),
                encoding="utf-8",
            )
            missing_out = tmp / "missing-out.yaml"
            out = io.StringIO()
            with redirect_stdout(out):
                rc_miss_cli = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--baseline",
                        str(approved_path),
                        "--records",
                        str(missing_ev_path),
                        "--repo",
                        str(repo),
                        "-o",
                        str(missing_out),
                    ]
                )
            self.assertEqual(rc_miss_cli, 1)
            self.assertFalse(missing_out.exists())

            # Malformed --records mapping returns exit code 2 without traceback
            malformed_recs = tmp / "malformed-records.yaml"
            malformed_recs.write_text(
                yaml.safe_dump({"implementation_verification": "bad"}),
                encoding="utf-8",
            )
            err = io.StringIO()
            with redirect_stderr(err):
                rc_malformed = handover_main(
                    [
                        "verify",
                        str(approved_path),
                        "--records",
                        str(malformed_recs),
                    ]
                )
            self.assertEqual(rc_malformed, 2)

            # Missing file returns exit code 2
            err = io.StringIO()
            with redirect_stderr(err):
                rc_missing = handover_main(["check", str(tmp / "nope.yaml")])
            self.assertEqual(rc_missing, 2)

    def _assert_markdown_80_columns_and_greedy_packed(
        self, md: str, label: str
    ) -> None:
        lines = md.splitlines()
        self.assertTrue(lines, f"{label}: empty Markdown output")
        for idx, line in enumerate(lines, start=1):
            self.assertLessEqual(
                len(line),
                80,
                f"{label} line {idx} exceeds 80 chars ({len(line)}): {line!r}",
            )
            self.assertEqual(
                line,
                line.rstrip(),
                f"{label} line {idx} has trailing whitespace: {line!r}",
            )

        # Verify greedy prose packing across continuation lines in bullets,
        # blockquotes, and prose paragraphs (matching check_line_length.py).
        in_fm = False
        for idx, line in enumerate(lines):
            if idx == 0 and line == "---":
                in_fm = True
                continue
            if in_fm:
                if line == "---":
                    in_fm = False
                continue
            if idx + 1 >= len(lines):
                continue
            nxt = lines[idx + 1]
            if not line or not nxt:
                continue
            is_bullet_cont = (
                line.startswith(("- ", "  "))
                and nxt.startswith("  ")
                and not nxt.lstrip().startswith("- ")
            )
            is_quote_cont = line.startswith("> ") and nxt.startswith("> ")
            is_para_cont = (
                not line.startswith(("#", "-", ">", " "))
                and not nxt.startswith(("#", "-", ">", " "))
                and not line.endswith(":")
            )
            if is_bullet_cont or is_quote_cont or is_para_cont:
                nxt_body = (
                    nxt[2:].strip()
                    if (is_bullet_cont or is_quote_cont)
                    else nxt.strip()
                )
                first_word = nxt_body.split()[0]
                self.assertGreater(
                    len(line) + 1 + len(first_word),
                    80,
                    f"{label} line {idx + 1} not greedily packed: "
                    f"{first_word!r} fits on {line!r}",
                )

    def test_markdown_reports_wrap_to_80_columns_and_support_orphan(
        self,
    ) -> None:
        approved = _make_approved_review()
        approved["project"]["description"] = (
            "Telemetry collector service that receives UDP frames, validates "
            "JSON payloads, buffers writes, and persists batches to SQLite."
        )
        approved["project"]["summary"] = (
            "First paragraph describing the discovered architecture across "
            "the ingestion loop, parser module, and storage writer in detail.\n"
            "\n"
            "Second paragraph confirming that multi-paragraph summaries wrap "
            "cleanly to eighty columns with greedy prose packing."
        )
        approved["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(approved)
        )

        final_rep = build_final_report(approved)
        preflight = run_handover_preflight(approved)
        long_records = _full_local_conformance_records()
        long_records[0]["notes"] = (
            "Verified out-of-source CMake configuration and CTest execution "
            "across unit, integration, and traceability checks cleanly."
        )
        _, conf_rep = verify_implementation_conformance(
            approved,
            conformance_records=long_records,
            baseline_data=approved,
            timestamp="2026-12-14T15:00:00Z",
        )

        orphan_prefix = "---\norphan: true\n---\n\n"
        for label, fn, payload in (
            ("report", render_final_report_markdown, final_rep),
            ("preflight", render_preflight_markdown, preflight),
            ("verify", render_conformance_markdown, conf_rep),
        ):
            md_plain = fn(payload)
            self.assertFalse(md_plain.startswith("---\n"), label)
            self.assertTrue(md_plain.startswith("# "), label)
            self._assert_markdown_80_columns_and_greedy_packed(
                md_plain, f"{label}(plain)"
            )

            md_orphan = fn(payload, orphan=True)
            self.assertTrue(md_orphan.startswith(orphan_prefix), label)
            self.assertEqual(md_orphan[len(orphan_prefix) :], md_plain)
            self._assert_markdown_80_columns_and_greedy_packed(
                md_orphan, f"{label}(orphan)"
            )

        # Long or multi-line project.name stays within 80 columns on H1 while
        # preserving the full name wrapped in Section 1.
        long_name_app = copy.deepcopy(approved)
        long_name = (
            "distributed-autonomous-telemetry-collector-and-storage-"
            "platform-service-v2"
        )
        long_name_app["project"]["name"] = f"{long_name}\nextra-line"
        long_name_app["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(long_name_app)
        )
        long_md = render_final_report_markdown(
            build_final_report(long_name_app)
        )
        self.assertTrue(long_md.startswith("# Final AIR Review Report\n\n"))
        self.assertIn(long_name, long_md)
        self._assert_markdown_80_columns_and_greedy_packed(
            long_md, "report(long-name)"
        )

        # CLI --orphan works for report, preflight, and verify, and does not
        # corrupt --json output.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = tmp / "repo"
            for rel in (
                "CMakeLists.txt",
                "src/runtime/event_loop.cpp",
                "src/runtime/metrics.hpp",
                "src/parser/json_frame.cpp",
            ):
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("// ok\n", encoding="utf-8")

            app_path = tmp / "approved.yaml"
            rec_path = tmp / "records.yaml"
            rep_md = tmp / "report.md"
            pre_md = tmp / "preflight.md"
            ver_md = tmp / "conformance.md"
            rep_plain_md = tmp / "report-plain.md"
            app_path.write_text(
                yaml.safe_dump(approved, sort_keys=False), encoding="utf-8"
            )
            rec_path.write_text(
                yaml.safe_dump({"conformance_records": long_records}),
                encoding="utf-8",
            )

            self.assertEqual(
                handover_main(
                    ["report", str(app_path), "-o", str(rep_md), "--orphan"]
                ),
                0,
            )
            self.assertEqual(
                handover_main(
                    ["report", str(app_path), "-o", str(rep_plain_md)]
                ),
                0,
            )
            self.assertEqual(
                handover_main(
                    [
                        "preflight",
                        str(app_path),
                        "-o",
                        str(pre_md),
                        "--orphan",
                    ]
                ),
                0,
            )
            self.assertEqual(
                handover_main(
                    [
                        "verify",
                        str(app_path),
                        "--baseline",
                        str(app_path),
                        "--records",
                        str(rec_path),
                        "--repo",
                        str(repo),
                        "--report",
                        str(ver_md),
                        "--orphan",
                    ]
                ),
                0,
            )

            for path in (rep_md, pre_md, ver_md):
                text = path.read_text(encoding="utf-8")
                self.assertTrue(text.startswith(orphan_prefix), path.name)
                self._assert_markdown_80_columns_and_greedy_packed(
                    text, f"cli-{path.name}"
                )
            self.assertFalse(
                rep_plain_md.read_text(encoding="utf-8").startswith("---\n")
            )

            # --json with --orphan stays valid JSON
            out = io.StringIO()
            with redirect_stdout(out):
                rc_json = handover_main(
                    ["report", str(app_path), "--json", "--orphan"]
                )
            self.assertEqual(rc_json, 0)
            self.assertEqual(
                json.loads(out.getvalue())["review_id"],
                approved["review"]["id"],
            )

            # Falsifiable Sphinx -W test matching docs-traceability-setup config
            if (
                importlib.util.find_spec("sphinx") is not None
                and importlib.util.find_spec("myst_parser") is not None
            ):
                docs_src = tmp / "sphinx_src"
                docs_out = tmp / "sphinx_out"
                docs_src.mkdir()
                (docs_src / "conf.py").write_text(
                    'extensions = ["myst_parser"]\n'
                    'myst_enable_extensions = ["colon_fence"]\n',
                    encoding="utf-8",
                )
                (docs_src / "index.md").write_text("# Docs\n", encoding="utf-8")
                # Without --orphan, sphinx -W fails with toc.not_included
                (docs_src / "plain.md").write_text(
                    rep_plain_md.read_text(encoding="utf-8"), encoding="utf-8"
                )
                proc_fail = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "sphinx",
                        "-b",
                        "html",
                        "-W",
                        str(docs_src),
                        str(docs_out / "fail"),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(proc_fail.returncode, 0)
                self.assertIn("toc.not_included", proc_fail.stderr)

                # With --orphan on all 3 reports, sphinx -W succeeds cleanly
                (docs_src / "plain.md").unlink()
                for src_path in (rep_md, pre_md, ver_md):
                    (docs_src / src_path.name).write_text(
                        src_path.read_text(encoding="utf-8"), encoding="utf-8"
                    )
                proc_ok = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "sphinx",
                        "-b",
                        "html",
                        "-W",
                        str(docs_src),
                        str(docs_out / "ok"),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)


if __name__ == "__main__":
    unittest.main()
