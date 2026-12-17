##
# @file     test_raaml_handover.py
# @brief    Unit and CLI tests for RAAML handover checks, sealing, and reports
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable tests for RAAML integration in tools/air/handover_review.py."""

# need:: VER_HANDOVER_0004

from __future__ import annotations

import copy
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from code_fingerprint import compute_raaml_yaml_fingerprint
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
from verify_approvals import find_stale_approvals_in_doc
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
    description: Fault bypasses guard page protection
  bad-pte:
    kind: BasicEvent
    description: Corrupt page table entry in mm_walk
    probability: 0.001
  guard-disabled:
    kind: HouseEvent
    description: Guard page protection is disabled
    probability: OCCURS
gates:
  fault-gate:
    kind: OR
    description: Bad PTE or OOM subtree causes unhandled fault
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
    inputs: [slab-leak]
    output: oom-exhausted
"""

FMEA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fmea-1.0
item:
  name: page-allocator
  description: Physical page allocator in alloc_page
  id: MM-ALLOC
failureMode:
  kind: LossOfFunction
  description: Allocator fails to return free frames under memory pressure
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

PY_SRC = """\
def handle_fault(addr: int) -> bool:
    return addr != 0
"""

C_SRC = """\
int alloc_page(int order) {
    return order >= 0 ? order + 1 : -1;
}
"""


def _write_repo(repo: Path) -> None:
    files = {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\n",
        "src/runtime/event_loop.cpp": (
            "class EventLoop { public: void step() {} };\n"
        ),
        "src/runtime/state.cpp": "int g_state = 0;\n",
        "src/mm/fault.py": PY_SRC,
        "src/mm/alloc.c": C_SRC,
        "docs/70-validation/raaml/fta/kernel-panic/kernel-panic.yaml": (
            FTA_YAML
        ),
        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
        "allocator-oom.yaml": SUBTREE_FTA_YAML,
        "docs/70-validation/raaml/fmea/page-allocator/"
        "page-allocator.yaml": FMEA_YAML,
    }
    for rel, content in files.items():
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


def _make_ready_review_with_raaml(
    *, raaml_approved: bool = True
) -> dict[str, Any]:
    data = yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))
    data["review"]["status"] = "completed"
    data["review_evolution"]["status"] = "completed"
    data["review_evolution"]["expansion_requests"][0]["processing"] = {
        "status": "resolved",
        "agent_response": "Concurrency details resolved.",
        "resolved_in_version": "1.0",
    }

    for dec in data["decisions"]:
        dec["evidence"] = [
            {
                "path": "CMakeLists.txt",
                "lines": "1-1",
                "symbol": None,
                "kind": "build",
                "summary": "Build configuration.",
            }
        ]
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
                    "description": "Analyze panic fault paths and barriers.",
                    "raaml_request": {
                        "unwanted_event": "Kernel panic during page fault",
                        "subdir": "fta/kernel-panic",
                        "controls_to_examine": [
                            "Guard page protection barrier",
                            "Allocator pressure limit",
                        ],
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

    lc_app = (
        {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        if raaml_approved
        else {
            "review_status": "unreviewed",
            "approval_status": "pending",
            "approved_in_version": None,
        }
    )
    apps_1 = (
        [
            {
                "id": "APP-RAAML-001",
                "reviewer": {
                    "name": "Project Owner",
                    "email": "owner@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:00:00Z",
                "approved_in_version": "1.0",
            }
        ]
        if raaml_approved
        else []
    )
    apps_2 = (
        [
            {
                "id": "APP-RAAML-002",
                "reviewer": {
                    "name": "Project Owner",
                    "email": "owner@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T10:05:00Z",
                "approved_in_version": "1.0",
            }
        ]
        if raaml_approved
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
            "controls_assessed": [
                "Guard page protection barrier",
                "Allocator pressure limit",
            ],
            "targets": [
                {
                    "path": "src/mm/fault.py",
                    "lines": "1-2",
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
                        "lines": "1-3",
                        "symbol": "alloc_page",
                        "kind": "function",
                    },
                },
                {
                    "element_id": "top-gate",
                    "link_text": "guard",
                    "target_kind": "decision",
                    "target_id": "ARCH-001",
                },
            ],
            "lifecycle": copy.deepcopy(lc_app),
            "approvals": apps_1,
            "comments": [],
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
                    "lines": "1-3",
                    "symbol": "alloc_page",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001", "CONC-001"],
            "lifecycle": copy.deepcopy(lc_app),
            "approvals": apps_2,
            "comments": [],
        },
    ]
    return data


def _full_conformance_records() -> list[dict[str, Any]]:
    return [
        {
            "decision_id": "TECH-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "CMakeLists.txt",
                    "lines": "1-1",
                    "kind": "build",
                    "summary": "CMake build kept.",
                }
            ],
            "notes": "Verified CMake build.",
        },
        {
            "decision_id": "ARCH-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/mm/fault.py",
                    "lines": "1-2",
                    "symbol": "handle_fault",
                    "component_kind": "function",
                    "kind": "source",
                    "summary": "Fault handler verified.",
                }
            ],
            "notes": "Verified fault handler.",
        },
        {
            "decision_id": "CONC-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/mm/alloc.c",
                    "lines": "1-3",
                    "symbol": "alloc_page",
                    "component_kind": "function",
                    "kind": "source",
                    "summary": "Allocator locking verified.",
                }
            ],
            "notes": "Verified allocator concurrency.",
        },
        {
            "decision_id": "ERR-001",
            "status": "implemented",
            "evidence": [
                {
                    "path": "src/runtime/state.cpp",
                    "lines": "1-1",
                    "kind": "source",
                    "summary": "Error contract verified.",
                }
            ],
            "notes": "Verified StatusOr error propagation.",
        },
    ]


def _assert_markdown_80_cols_and_packed(
    tc: unittest.TestCase, md: str, label: str
) -> None:
    lines = md.splitlines()
    tc.assertTrue(lines, f"{label}: empty output")
    for idx, line in enumerate(lines, start=1):
        tc.assertLessEqual(
            len(line),
            80,
            f"{label} line {idx} exceeds 80 chars ({len(line)}): {line!r}",
        )
        tc.assertEqual(
            line,
            line.rstrip(),
            f"{label} line {idx} has trailing whitespace: {line!r}",
        )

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
        if line.startswith("|") or nxt.startswith("|"):
            continue
        is_bullet_cont = (
            line.startswith(("- ", "  "))
            and nxt.startswith("  ")
            and not nxt.lstrip().startswith("- ")
        )
        is_quote_cont = line.startswith("> ") and nxt.startswith("> ")
        is_para_cont = (
            not line.startswith(("#", "-", ">", " ", "|"))
            and not nxt.startswith(("#", "-", ">", " ", "|"))
            and not line.endswith(":")
        )
        if is_bullet_cont or is_quote_cont or is_para_cont:
            nxt_body = (
                nxt[2:].strip()
                if (is_bullet_cont or is_quote_cont)
                else nxt.strip()
            )
            first_word = nxt_body.split()[0]
            tc.assertGreater(
                len(line) + 1 + len(first_word),
                80,
                f"{label} line {idx + 1} not greedily packed: "
                f"{first_word!r} fits on {line!r}",
            )


class RaamlHandoverTests(unittest.TestCase):
    """Falsifiable tests for RAAML handover checks, sealing, and reports."""

    def test_check_and_approve_stamp_hashes_cover_raaml_analyses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_repo(repo)

            # 1) Unresolved RAAML warns normally and blocks --strict-completion.
            pending = _make_ready_review_with_raaml(raaml_approved=False)
            res_warn = check_handover_readiness(
                pending, strict_completion=False, repo_root=repo
            )
            self.assertTrue(res_warn["ready_for_approval"])
            self.assertEqual(
                res_warn["unresolved_raaml_analyses"],
                ["AIR-RAAML-001", "AIR-RAAML-002"],
            )
            self.assertTrue(
                any("AIR-RAAML-001" in w for w in res_warn["warnings"])
            )

            res_strict = check_handover_readiness(
                pending, strict_completion=True, repo_root=repo
            )
            self.assertFalse(res_strict["ready_for_approval"])
            self.assertTrue(
                any(
                    "Unresolved RAAML analyses" in b
                    for b in res_strict["blockers"]
                )
            )

            # 2) Missing TransferIn subtree YAML blocks check with --repo.
            sub_path = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml"
            )
            sub_path.unlink()
            ready = _make_ready_review_with_raaml(raaml_approved=True)
            res_miss = check_handover_readiness(ready, repo_root=repo)
            self.assertFalse(res_miss["ready_for_approval"])
            self.assertTrue(
                any("allocator-oom.yaml" in b for b in res_miss["blockers"])
            )
            sub_path.write_text(SUBTREE_FTA_YAML, encoding="utf-8")

            # 3) approve --stamp-hashes seals RAAML yaml_sha256, component
            #    content_sha256, and approval item_sha256.
            approved = approve_review_document(
                ready,
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-17T11:00:00Z",
            )
            self.assertEqual(validate_review_data(approved), [])
            fta = approved["raaml_analyses"][0]
            fmea = approved["raaml_analyses"][1]
            self.assertEqual(
                fta["yaml_sha256"],
                compute_raaml_yaml_fingerprint(
                    repo,
                    fta["yaml_path"],
                    transfer_yaml_paths=fta["transfer_yaml_paths"],
                ),
            )
            self.assertEqual(
                fmea["yaml_sha256"],
                compute_raaml_yaml_fingerprint(repo, fmea["yaml_path"]),
            )
            self.assertEqual(len(fta["targets"][0]["content_sha256"]), 64)
            self.assertEqual(
                len(fta["element_links"][0]["code_target"]["content_sha256"]),
                64,
            )
            self.assertEqual(len(fta["approvals"][0]["item_sha256"]), 64)
            self.assertEqual(
                find_stale_approvals_in_doc(
                    repo,
                    "<review>",
                    approved,
                    None,
                    staged=False,
                    changed_files=set(),
                ),
                [],
            )

            # 4) Modifying TransferIn subtree makes check --repo report stale!
            sub_path.write_text(
                SUBTREE_FTA_YAML.replace("0.002", "0.088"), encoding="utf-8"
            )
            res_stale = check_handover_readiness(approved, repo_root=repo)
            self.assertFalse(res_stale["ready_for_approval"])
            self.assertTrue(
                any(
                    "raaml_analysis AIR-RAAML-001" in s
                    for s in res_stale["stale_approvals"]
                )
            )

    def test_report_renders_raaml_section_tables_controls_rpn_and_links(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_repo(repo)
            ready = _make_ready_review_with_raaml(raaml_approved=True)
            approved = approve_review_document(
                ready,
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-17T11:00:00Z",
            )

            # 1) Direct Python API with repo_root.
            report = build_final_report(approved, repo_root=repo)
            ra_sec = report["raaml_analyses"]
            self.assertEqual(ra_sec["total"], 2)
            self.assertEqual(ra_sec["fta_count"], 1)
            self.assertEqual(ra_sec["fmea_count"], 1)
            self.assertEqual(ra_sec["approved_count"], 2)
            self.assertEqual(ra_sec["fmea_summary"][0]["rpn"], 0.36)
            self.assertEqual(
                ra_sec["fmea_summary"][0]["previous_rpn_values"], [2.7]
            )
            self.assertEqual(ra_sec["fta_summary"][0]["inhibit_gate_count"], 1)

            md = render_final_report_markdown(report)
            self.assertIn("## 15. RAAML Analyses (FTA and FMEA)", md)
            self.assertIn("based on OMG RAAML 1.1", md)
            self.assertNotIn("conformance with OMG RAAML", md)
            self.assertNotIn("compliant with OMG RAAML", md)
            self.assertIn("### FTA Summary", md)
            self.assertIn("### FMEA Summary", md)
            self.assertIn("| AIR-RAAML-001 | kernel-panic |", md)
            self.assertIn("2 (1 INHIBIT)", md)
            self.assertIn(
                "| AIR-RAAML-002 | page-allocator | LossOfFunction | "
                "0.36 | 2.7 | approved |",
                md,
            )
            self.assertIn("Guard page protection barrier", md)
            self.assertIn("`top-gate`", md)
            self.assertIn("guard-disabled", md)
            self.assertIn("current=0.36, previous=[2.7], detectability=4", md)
            self.assertIn(
                "docs/70-validation/raaml/fta/kernel-panic/kernel-panic.yaml",
                md,
            )
            self.assertIn(
                "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml",
                md,
            )
            self.assertIn(
                "docs/70-validation/raaml/fmea/page-allocator/"
                "page-allocator.yaml",
                md,
            )
            self.assertIn(
                'href="build/air/raaml/fta/kernel-panic/kernel-panic.html"',
                md,
            )
            self.assertIn(
                'href="build/air/raaml/fta/kernel-panic/subtrees/'
                'allocator-oom.html"',
                md,
            )
            self.assertIn(
                'href="build/air/raaml/fmea/page-allocator/'
                'page-allocator.html"',
                md,
            )
            self.assertIn(">HTML</a>", md)
            self.assertIn("`src/mm/fault.py`", md)
            self.assertIn("`handle_fault`", md)
            self.assertIn("element `bad-pte` -> `src/mm/alloc.c`", md)
            self.assertIn("`alloc_page`", md)
            _assert_markdown_80_cols_and_packed(self, md, "raaml-report")

            # 2) Very long component/event names, >= 65-char HTML paths, and
            #    multi-iteration Prev RPN lists still fit <= 80 columns!
            long_app = copy.deepcopy(approved)
            long_app["raaml_analyses"][0]["unwanted_event"] = (
                "catastrophic-unrecoverable-multi-subsystem-page-fault-"
                "cascade-across-all-nodes"
            )
            long_app["raaml_analyses"][0]["title"] = (
                "Extremely Long Title For Kernel Panic Fault Tree Analysis "
                "Covering Multiple Subsystems And Memory Allocators"
            )
            long_sub_rel = (
                "docs/70-validation/raaml/fta/page-fault-panic/subtrees/"
                "slab-allocator.yaml"
            )
            long_app["raaml_analyses"][0]["transfer_yaml_paths"] = [
                long_sub_rel
            ]
            long_app["raaml_analyses"][1]["component_name"] = (
                "distributed-physical-page-frame-allocator-and-slab-cache-"
                "manager-v2"
            )
            long_rep = build_final_report(long_app, repo_root=None)
            long_rep["raaml_analyses"]["fmea_summary"][0][
                "previous_rpn_values"
            ] = [9.0, 7.2, 5.4, 2.7, 1.08]
            long_rep["raaml_analyses"]["entries"][1]["previous_rpn_values"] = [
                9.0,
                7.2,
                5.4,
                2.7,
                1.08,
            ]
            long_md = render_final_report_markdown(long_rep)
            self.assertIn(
                "build/air/raaml/fta/page-fault-panic/subtrees/"
                "slab-allocator.html",
                long_md,
            )
            _assert_markdown_80_cols_and_packed(
                self, long_md, "raaml-report-long"
            )

            # Schema-error early return includes coverage.raaml shape.
            err_res = check_handover_readiness({"schema_version": "1.0.0"})
            self.assertIn("raaml", err_res["coverage"])
            self.assertEqual(err_res["coverage"]["raaml"]["total"], 0)

            # 3) CLI auto-infers repo root when review YAML is in
            #    <target>/docs/70-validation/air/ even without --repo!
            air_yaml = repo / "docs/70-validation/air/review-approved.yaml"
            write_yaml(air_yaml, approved)
            rep_md = repo / "docs/70-validation/air/report.md"
            self.assertEqual(
                handover_main(
                    ["report", str(air_yaml), "-o", str(rep_md), "--orphan"]
                ),
                0,
            )
            cli_text = rep_md.read_text(encoding="utf-8")
            self.assertTrue(cli_text.startswith("---\norphan: true\n---\n\n"))
            self.assertIn("current=0.36, previous=[2.7]", cli_text)
            _assert_markdown_80_cols_and_packed(self, cli_text, "cli-report")

            # 4) Explicit --repo and --json work cleanly.
            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc_j = handover_main(
                    [
                        "report",
                        str(air_yaml),
                        "--repo",
                        str(repo),
                        "--json",
                    ]
                )
            self.assertEqual(rc_j, 0)
            parsed = json.loads(out_json.getvalue())
            self.assertEqual(
                parsed["raaml_analyses"]["fmea_summary"][0]["rpn"], 0.36
            )

            # 5) Verify generated --orphan report compiles with Sphinx -W.
            if importlib.util.find_spec("sphinx") is not None:
                docs_src = Path(tmp) / "sphinx_docs"
                docs_src.mkdir()
                (docs_src / "conf.py").write_text(
                    "extensions = ['myst_parser']\n"
                    "myst_enable_extensions = ['colon_fence']\n"
                    "source_suffix = {'.md': 'markdown'}\n"
                    "master_doc = 'index'\n"
                    "html_theme = 'alabaster'\n",
                    encoding="utf-8",
                )
                (docs_src / "index.md").write_text(
                    "# Target Docs\n\nMinimal root.\n", encoding="utf-8"
                )
                # Keep relative build/air/raaml/... links valid for Sphinx.
                (docs_src / "report.md").write_text(cli_text, encoding="utf-8")
                out_html = Path(tmp) / "sphinx_out"
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "sphinx",
                        "-b",
                        "html",
                        "-W",
                        str(docs_src),
                        str(out_html),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"Sphinx -W failed:\n{proc.stdout}\n{proc.stderr}",
                )

    def test_preflight_and_verify_handle_raaml_immutability_and_files(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_repo(repo)
            ready = _make_ready_review_with_raaml(raaml_approved=True)
            approved = approve_review_document(
                ready,
                reviewer_name="Project Owner",
                reviewer_email="owner@example.com",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-17T11:00:00Z",
            )

            # 1) Preflight includes RAAML entries & cited component paths.
            pre = run_handover_preflight(approved, repo_root=repo)
            self.assertTrue(pre["preflight_passed"], pre["blockers"])
            self.assertEqual(len(pre["raaml_analyses"]), 2)
            self.assertIn("src/mm/fault.py", pre["affected_components"])
            self.assertIn("src/mm/alloc.c", pre["affected_components"])
            pre_md = render_preflight_markdown(pre)
            self.assertIn("## RAAML Analyses (FTA and FMEA)", pre_md)
            self.assertIn("AIR-RAAML-001", pre_md)
            self.assertIn("build/air/raaml/fta/kernel-panic/", pre_md)
            _assert_markdown_80_cols_and_packed(self, pre_md, "raaml-preflight")

            # 2) Clean Phase 8 conformance verification passes with RAAML map.
            records = _full_conformance_records()
            updated, conf_rep = verify_implementation_conformance(
                approved,
                conformance_records=records,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-17T12:00:00Z",
            )
            self.assertEqual(conf_rep["status"], "verified", conf_rep["errors"])
            self.assertTrue(conf_rep["immutability_verified"])
            self.assertEqual(conf_rep["summary"]["raaml_analyses_total"], 2)
            self.assertEqual(conf_rep["summary"]["raaml_analyses_approved"], 2)
            self.assertEqual(
                conf_rep["raaml_analyses"][0]["related_decisions"],
                [
                    {
                        "decision_id": "ARCH-001",
                        "conformance_status": "implemented",
                    }
                ],
            )
            conf_md = render_conformance_markdown(conf_rep)
            self.assertIn("## RAAML Analyses", conf_md)
            self.assertIn("`ARCH-001`=implemented", conf_md)
            _assert_markdown_80_cols_and_packed(self, conf_md, "raaml-verify")
            self.assertEqual(validate_review_data(updated), [])

            # 3) Tampering with RAAML approvals fails immutability guard!
            tampered = copy.deepcopy(approved)
            tampered["raaml_analyses"][0]["approvals"][0]["decided_at"] = (
                "2026-12-17T19:00:00Z"
            )
            tampered["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(tampered)
            )
            _, tamp_rep = verify_implementation_conformance(
                tampered,
                conformance_records=records,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-17T12:00:00Z",
            )
            self.assertEqual(tamp_rep["status"], "failed")
            self.assertFalse(tamp_rep["immutability_verified"])
            self.assertTrue(
                any(
                    "RAAML analysis 'AIR-RAAML-001' approvals changed" in e
                    for e in tamp_rep["errors"]
                )
            )

            # 4) Deleting a connected TransferIn subtree fails verify --repo!
            sub_path = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml"
            )
            sub_path.unlink()
            _, miss_rep = verify_implementation_conformance(
                approved,
                conformance_records=records,
                baseline_data=approved,
                repo_root=repo,
                timestamp="2026-12-17T12:00:00Z",
            )
            self.assertEqual(miss_rep["status"], "failed")
            self.assertTrue(
                any("allocator-oom.yaml" in e for e in miss_rep["errors"])
            )

            # 5) Stale RAAML also fails CLI preflight with exit code 1.
            air_yaml = repo / "docs/70-validation/air/approved.yaml"
            write_yaml(air_yaml, approved)
            with redirect_stdout(io.StringIO()):
                rc_pre_fail = handover_main(
                    ["preflight", str(air_yaml), "--repo", str(repo)]
                )
            self.assertEqual(rc_pre_fail, 1)


if __name__ == "__main__":
    unittest.main()
