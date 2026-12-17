##
# @file     test_reviewer_clear_app.py
# @brief    Automated tests for reviewer unapprove, item reset, and clear-all
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for current-reviewer unapprove, item reset, and clear-all controls."""

# need:: VER_APP_0010

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))
sys.path.insert(0, str(ROOT / "tests" / "app"))

from generate_app import generate_app
from test_raaml_analyses_app import (
    _MOCK_DOM_HARNESS,
    _create_raaml_fixture_repo,
)
from test_raaml_integration import _build_mock_raaml_backend
from validate_review import validate_review_data
from yaml_format import dump_yaml


def _run_node(script: str, stdin_obj: Any = None) -> Any:
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        input=json.dumps(stdin_obj) if stdin_obj is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node script failed (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _create_multi_reviewer_fixture(
    base_dir: Path,
) -> tuple[Path, Path, dict[str, Any]]:
    """Build a valid review repo with annotations and Alice/Bob records."""
    repo, review_path, model = _create_raaml_fixture_repo(base_dir)

    for dec in model.get("decisions", []):
        dec["human_decision"] = {
            "disposition": "pending",
            "selected_option_id": None,
            "custom_solution": None,
            "additional_requirements": [],
            "approvals": [],
            "comments": [],
        }
        dec["lifecycle"]["review_status"] = "unreviewed"
        dec["lifecycle"]["approval_status"] = "pending"
        dec["lifecycle"]["approved_in_version"] = None

    cw = model["code_walkthroughs"][0]
    cw["mode"] = "line_by_line"
    cw["annotations"] = [
        {
            "path": "src/mm/fault.c",
            "lines": "10-20",
            "symbol": "page_fault_handler",
            "code": "if (!guard_ok(addr)) panic();",
            "explanation": "Checks guard barrier before handling page fault.",
            "approval_status": "pending",
            "approvals": [],
            "comments": [],
        }
    ]
    model["review_evolution"]["expansion_requests"][-1]["request"][
        "drill_down_mode"
    ] = "line_by_line"

    review_path.write_text(dump_yaml(model), encoding="utf-8")
    return repo, review_path, model


class ReviewerClearStateTests(unittest.TestCase):
    """Verify state.js unapprove, item reset, comment removal, and clear-all."""

    def test_unapprove_single_and_multi_reviewer_across_all_item_types(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_multi_reviewer_fixture(
                Path(tmp)
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };
                const bob = { name: "Bob", email: "bob@example.com" };

                function capture(fn) {
                  try { fn(); return null; } catch (e) { return e.message; }
                }

                // 1. Single reviewer unapprove on all 4 item types
                const m1 = AirYaml.parse(raw);
                AirState.updateDecision(
                  m1, "ARCH-001",
                  { disposition: "accept_existing", approve: true },
                  alice, "2026-12-17T12:00:00Z"
                );
                AirState.addDecisionComment(
                  m1, "ARCH-001", "Alice note", [], alice,
                  "2026-12-17T12:01:00Z"
                );
                AirState.approveWalkthrough(
                  m1, "AIR-CW-001", "approved", null, alice,
                  "2026-12-17T12:02:00Z"
                );
                AirState.approveAnnotation(
                  m1, "AIR-CW-001", 0, "approved", alice,
                  "2026-12-17T12:03:00Z"
                );
                AirState.approveRaamlAnalysis(
                  m1, "AIR-RAAML-001", "approved", alice,
                  "2026-12-17T12:04:00Z"
                );

                // Bob cannot unapprove Alice's approvals
                const bobErrs = {
                  dec: capture(() =>
                    AirState.unapproveDecision(m1, "ARCH-001", bob)
                  ),
                  cw: capture(() =>
                    AirState.unapproveWalkthrough(m1, "AIR-CW-001", bob)
                  ),
                  ann: capture(() =>
                    AirState.unapproveAnnotation(m1, "AIR-CW-001", 0, bob)
                  ),
                  raaml: capture(() =>
                    AirState.unapproveRaamlAnalysis(m1, "AIR-RAAML-001", bob)
                  ),
                };

                // Alice unapproves all 4 items
                AirState.unapproveDecision(
                  m1, "ARCH-001", alice, "2026-12-17T12:10:00Z"
                );
                AirState.unapproveWalkthrough(
                  m1, "AIR-CW-001", alice, "2026-12-17T12:11:00Z"
                );
                AirState.unapproveAnnotation(
                  m1, "AIR-CW-001", 0, alice, "2026-12-17T12:12:00Z"
                );
                AirState.unapproveRaamlAnalysis(
                  m1, "AIR-RAAML-001", alice, "2026-12-17T12:13:00Z"
                );
                const singleYaml = AirState.exportYaml(m1);

                // 2. Multi-reviewer: Alice + Bob approve, Alice unapproves ->
                // Bob's approvals remain active and item stays approved.
                const m2 = AirYaml.parse(raw);
                for (const actor of [alice, bob]) {
                  AirState.updateDecision(
                    m2, "ARCH-001",
                    { disposition: "accept_existing", approve: true },
                    actor, "2026-12-17T12:20:00Z"
                  );
                  AirState.approveWalkthrough(
                    m2, "AIR-CW-001", "approved", null, actor,
                    "2026-12-17T12:21:00Z"
                  );
                  AirState.approveAnnotation(
                    m2, "AIR-CW-001", 0, "approved", actor,
                    "2026-12-17T12:22:00Z"
                  );
                  AirState.approveRaamlAnalysis(
                    m2, "AIR-RAAML-001", "approved", actor,
                    "2026-12-17T12:23:00Z"
                  );
                }
                AirState.unapproveDecision(
                  m2, "ARCH-001", alice, "2026-12-17T12:30:00Z"
                );
                AirState.unapproveWalkthrough(
                  m2, "AIR-CW-001", alice, "2026-12-17T12:31:00Z"
                );
                AirState.unapproveAnnotation(
                  m2, "AIR-CW-001", 0, alice, "2026-12-17T12:32:00Z"
                );
                AirState.unapproveRaamlAnalysis(
                  m2, "AIR-RAAML-001", alice, "2026-12-17T12:33:00Z"
                );
                const multiYaml = AirState.exportYaml(m2);

                console.log(JSON.stringify({
                  bobErrs,
                  singleYaml,
                  multiYaml,
                }));
                """,
                raw_yaml,
            )

            for k, msg in res["bobErrs"].items():
                self.assertIsNotNone(msg, f"Expected error for {k}")
                self.assertIn("no active approval", msg.lower())

            s_doc = yaml.safe_load(res["singleYaml"])
            self.assertEqual(validate_review_data(s_doc, repo=repo), [])
            s_dec = next(d for d in s_doc["decisions"] if d["id"] == "ARCH-001")
            self.assertEqual(s_dec["lifecycle"]["approval_status"], "pending")
            self.assertIsNone(s_dec["lifecycle"]["approved_in_version"])
            self.assertEqual(
                s_dec["human_decision"]["disposition"], "accept_existing"
            )
            self.assertEqual(s_dec["human_decision"]["approvals"], [])
            self.assertEqual(len(s_dec["human_decision"]["comments"]), 1)
            self.assertEqual(
                s_doc["code_walkthroughs"][0]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                s_doc["code_walkthroughs"][0]["annotations"][0][
                    "approval_status"
                ],
                "pending",
            )
            self.assertEqual(
                s_doc["raaml_analyses"][0]["lifecycle"]["approval_status"],
                "pending",
            )

            m_doc = yaml.safe_load(res["multiYaml"])
            self.assertEqual(validate_review_data(m_doc, repo=repo), [])
            m_dec = next(d for d in m_doc["decisions"] if d["id"] == "ARCH-001")
            self.assertEqual(m_dec["lifecycle"]["approval_status"], "approved")
            self.assertEqual(len(m_dec["human_decision"]["approvals"]), 1)
            self.assertEqual(
                m_dec["human_decision"]["approvals"][0]["reviewer"]["email"],
                "bob@example.com",
            )
            self.assertEqual(
                m_doc["code_walkthroughs"][0]["lifecycle"]["approval_status"],
                "approved",
            )
            self.assertEqual(
                m_doc["code_walkthroughs"][0]["annotations"][0][
                    "approval_status"
                ],
                "approved",
            )
            self.assertEqual(
                m_doc["raaml_analyses"][0]["lifecycle"]["approval_status"],
                "approved",
            )

    def test_reset_item_to_default_and_comment_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_multi_reviewer_fixture(
                Path(tmp)
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };
                const bob = { name: "Bob", email: "bob@example.com" };

                function capture(fn) {
                  try { fn(); return null; } catch (e) { return e.message; }
                }

                const m = AirYaml.parse(raw);

                // ARCH-001: Alice approves + comments + custom reqs; Bob only
                // comments -> Alice reset returns item to empty defaults while
                // keeping Bob's comment!
                AirState.updateDecision(
                  m, "ARCH-001",
                  {
                    disposition: "custom_solution",
                    custom_solution: "Use async reactor",
                    additional_requirements: ["Keep 0-copy"],
                    approve: true,
                  },
                  alice, "2026-12-17T12:00:00Z"
                );
                const aliceCmt = AirState.addDecisionComment(
                  m, "ARCH-001", "Alice rationale", [], alice,
                  "2026-12-17T12:01:00Z"
                );
                const bobCmt = AirState.addDecisionComment(
                  m, "ARCH-001", "Bob concern", [], bob,
                  "2026-12-17T12:02:00Z"
                );

                const delBobErr = capture(() =>
                  AirState.removeDecisionComment(
                    m, "ARCH-001", bobCmt.id, alice
                  )
                );
                AirState.removeDecisionComment(
                  m, "ARCH-001", aliceCmt.id, alice, "2026-12-17T12:03:00Z"
                );
                AirState.addDecisionComment(
                  m, "ARCH-001", "Second Alice note", [], alice,
                  "2026-12-17T12:04:00Z"
                );
                const archReset = AirState.resetDecisionToDefault(
                  m, "ARCH-001", alice, "2026-12-17T12:05:00Z"
                );
                const archDec = m.decisions.find((d) => d.id === "ARCH-001");
                const effAfterReset = AirState.getEffectiveSelection(archDec);

                // Second decision: both Alice and Bob approve -> Alice reset
                // removes Alice's entries but keeps Bob's approval & outcome!
                const otherDecId = m.decisions.find(
                  (d) => d.id !== "ARCH-001"
                ).id;
                AirState.updateDecision(
                  m, otherDecId,
                  { disposition: "accept_existing", approve: true },
                  alice, "2026-12-17T12:06:00Z"
                );
                AirState.updateDecision(
                  m, otherDecId,
                  { disposition: "accept_existing", approve: true },
                  bob, "2026-12-17T12:07:00Z"
                );
                AirState.addDecisionComment(
                  m, otherDecId, "Alice comment", [], alice,
                  "2026-12-17T12:08:00Z"
                );
                AirState.addDecisionComment(
                  m, otherDecId, "Bob comment", [], bob,
                  "2026-12-17T12:09:00Z"
                );
                const sharedReset = AirState.resetDecisionToDefault(
                  m, otherDecId, alice, "2026-12-17T12:10:00Z"
                );

                // Walkthrough + annotation + RAAML resets
                AirState.approveWalkthrough(
                  m, "AIR-CW-001", "approved", null, alice,
                  "2026-12-17T12:11:00Z"
                );
                AirState.addWalkthroughComment(
                  m, "AIR-CW-001", "Alice CW", alice, "2026-12-17T12:11:00Z"
                );
                AirState.addWalkthroughComment(
                  m, "AIR-CW-001", "Bob CW", bob, "2026-12-17T12:11:00Z"
                );
                AirState.approveAnnotation(
                  m, "AIR-CW-001", 0, "approved", alice,
                  "2026-12-17T12:11:00Z"
                );
                AirState.addAnnotationComment(
                  m, "AIR-CW-001", 0, "Alice Ann", alice,
                  "2026-12-17T12:11:00Z"
                );
                AirState.addAnnotationComment(
                  m, "AIR-CW-001", 0, "Bob Ann", bob,
                  "2026-12-17T12:11:00Z"
                );
                AirState.resetWalkthroughToDefault(
                  m, "AIR-CW-001", alice, "2026-12-17T12:12:00Z"
                );

                AirState.approveRaamlAnalysis(
                  m, "AIR-RAAML-001", "rejected", alice,
                  "2026-12-17T12:13:00Z"
                );
                AirState.addRaamlComment(
                  m, "AIR-RAAML-001", "Alice RAAML", alice,
                  "2026-12-17T12:13:00Z"
                );
                const bobRaamlCmt = AirState.addRaamlComment(
                  m, "AIR-RAAML-001", "Bob RAAML", bob,
                  "2026-12-17T12:13:00Z"
                );
                const delBobRaamlErr = capture(() =>
                  AirState.removeRaamlComment(
                    m, "AIR-RAAML-001", bobRaamlCmt.id, alice
                  )
                );
                AirState.resetRaamlToDefault(
                  m, "AIR-RAAML-001", alice, "2026-12-17T12:14:00Z"
                );

                console.log(JSON.stringify({
                  delBobErr,
                  delBobRaamlErr,
                  archReset: {
                    resetToDefaults: archReset.resetToDefaults,
                    otherApprovalsRemaining: archReset.otherApprovalsRemaining,
                  },
                  effAfterReset,
                  sharedReset: {
                    resetToDefaults: sharedReset.resetToDefaults,
                    otherApprovalsRemaining:
                      sharedReset.otherApprovalsRemaining,
                  },
                  otherDecId,
                  exportedYaml: AirState.exportYaml(m),
                }));
                """,
                raw_yaml,
            )

            self.assertIn("active reviewer", res["delBobErr"].lower())
            self.assertIn("active reviewer", res["delBobRaamlErr"].lower())
            self.assertTrue(res["archReset"]["resetToDefaults"])
            self.assertFalse(res["archReset"]["otherApprovalsRemaining"])
            self.assertTrue(res["effAfterReset"]["isPreselected"])
            self.assertFalse(res["sharedReset"]["resetToDefaults"])
            self.assertTrue(res["sharedReset"]["otherApprovalsRemaining"])

            doc = yaml.safe_load(res["exportedYaml"])
            self.assertEqual(validate_review_data(doc, repo=repo), [])

            arch = next(d for d in doc["decisions"] if d["id"] == "ARCH-001")
            self.assertEqual(arch["human_decision"]["disposition"], "pending")
            self.assertIsNone(arch["human_decision"]["selected_option_id"])
            self.assertIsNone(arch["human_decision"]["custom_solution"])
            self.assertEqual(
                arch["human_decision"]["additional_requirements"], []
            )
            self.assertEqual(arch["lifecycle"]["review_status"], "unreviewed")
            self.assertEqual(arch["lifecycle"]["approval_status"], "pending")
            self.assertEqual(
                [
                    c["author"]["email"]
                    for c in arch["human_decision"]["comments"]
                ],
                ["bob@example.com"],
            )

            shared = next(
                d for d in doc["decisions"] if d["id"] == res["otherDecId"]
            )
            self.assertEqual(shared["lifecycle"]["approval_status"], "approved")
            self.assertEqual(
                [
                    a["reviewer"]["email"]
                    for a in shared["human_decision"]["approvals"]
                ],
                ["bob@example.com"],
            )
            self.assertEqual(
                [
                    c["author"]["email"]
                    for c in shared["human_decision"]["comments"]
                ],
                ["bob@example.com"],
            )

            cw = doc["code_walkthroughs"][0]
            self.assertEqual(cw["lifecycle"]["approval_status"], "pending")
            self.assertEqual(
                [c["author"]["email"] for c in cw["comments"]],
                ["bob@example.com"],
            )
            self.assertEqual(cw["annotations"][0]["approval_status"], "pending")
            self.assertEqual(
                [
                    c["author"]["email"]
                    for c in cw["annotations"][0]["comments"]
                ],
                ["bob@example.com"],
            )

            ra = doc["raaml_analyses"][0]
            self.assertEqual(ra["lifecycle"]["approval_status"], "pending")
            self.assertEqual(
                [c["author"]["email"] for c in ra["comments"]],
                ["bob@example.com"],
            )

    def test_clear_all_report_scopes_strictly_to_active_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_multi_reviewer_fixture(
                Path(tmp)
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };
                const bob = { name: "Bob", email: "bob@example.com" };

                function seedModel() {
                  const m = AirYaml.parse(raw);
                  const d1 = m.decisions[0].id;
                  const d2 = m.decisions[1].id;
                  // d1: Alice only; d2: Alice + Bob
                  AirState.updateDecision(
                    m, d1,
                    {
                      disposition: "custom_solution",
                      custom_solution: "Alice plan",
                      approve: true,
                    },
                    alice, "2026-12-17T12:00:00Z"
                  );
                  AirState.addDecisionComment(
                    m, d1, "Alice d1", [], alice, "2026-12-17T12:00:00Z"
                  );
                  AirState.updateDecision(
                    m, d2,
                    { disposition: "accept_existing", approve: true },
                    alice, "2026-12-17T12:00:00Z"
                  );
                  AirState.updateDecision(
                    m, d2,
                    { disposition: "accept_existing", approve: true },
                    bob, "2026-12-17T12:00:00Z"
                  );
                  AirState.addDecisionComment(
                    m, d2, "Bob d2", [], bob, "2026-12-17T12:00:00Z"
                  );
                  // Walkthrough + Annotation: Alice + Bob
                  for (const actor of [alice, bob]) {
                    AirState.approveWalkthrough(
                      m, "AIR-CW-001", "approved", null, actor,
                      "2026-12-17T12:00:00Z"
                    );
                    AirState.addWalkthroughComment(
                      m, "AIR-CW-001", actor.name + " CW", actor,
                      "2026-12-17T12:00:00Z"
                    );
                    AirState.approveAnnotation(
                      m, "AIR-CW-001", 0, "approved", actor,
                      "2026-12-17T12:00:00Z"
                    );
                    AirState.addAnnotationComment(
                      m, "AIR-CW-001", 0, actor.name + " Ann", actor,
                      "2026-12-17T12:00:00Z"
                    );
                    AirState.approveRaamlAnalysis(
                      m, "AIR-RAAML-001", "approved", actor,
                      "2026-12-17T12:00:00Z"
                    );
                    AirState.addRaamlComment(
                      m, "AIR-RAAML-001", actor.name + " RAAML", actor,
                      "2026-12-17T12:00:00Z"
                    );
                  }
                  return { m, d1, d2 };
                }

                // Mode A: clear approvals & comments without resetting d1
                const a = seedModel();
                const countsBefore = AirState.countReviewerContributions(
                  a.m, alice
                );
                const clearA = AirState.clearReviewerApprovalsAndComments(
                  a.m, alice, { resetItemsToDefaults: false },
                  "2026-12-17T12:30:00Z"
                );
                const countsAfterA = AirState.countReviewerContributions(
                  a.m, alice
                );
                const yamlA = AirState.exportYaml(a.m);

                // Mode B: clear approvals & comments + reset unapproved items
                const b = seedModel();
                const clearB = AirState.clearReviewerApprovalsAndComments(
                  b.m, alice, { resetItemsToDefaults: true },
                  "2026-12-17T12:35:00Z"
                );
                const yamlB = AirState.exportYaml(b.m);

                console.log(JSON.stringify({
                  d1: a.d1,
                  d2: a.d2,
                  countsBefore,
                  clearA,
                  countsAfterA,
                  clearB,
                  yamlA,
                  yamlB,
                }));
                """,
                raw_yaml,
            )

            self.assertEqual(res["countsBefore"]["ownApprovals"], 5)
            self.assertEqual(res["countsBefore"]["ownComments"], 4)
            self.assertEqual(res["countsBefore"]["otherApprovals"], 4)
            self.assertEqual(res["countsBefore"]["otherComments"], 4)

            self.assertEqual(res["clearA"]["approvalsRemoved"], 5)
            self.assertEqual(res["clearA"]["commentsRemoved"], 4)
            self.assertEqual(res["clearA"]["itemsReset"], 0)
            self.assertEqual(res["countsAfterA"]["ownApprovals"], 0)
            self.assertEqual(res["countsAfterA"]["ownComments"], 0)
            self.assertEqual(res["countsAfterA"]["otherApprovals"], 4)
            self.assertEqual(res["countsAfterA"]["otherComments"], 4)

            doc_a = yaml.safe_load(res["yamlA"])
            self.assertEqual(validate_review_data(doc_a, repo=repo), [])
            d1_a = next(d for d in doc_a["decisions"] if d["id"] == res["d1"])
            self.assertEqual(
                d1_a["human_decision"]["disposition"], "custom_solution"
            )
            self.assertEqual(d1_a["lifecycle"]["approval_status"], "pending")

            self.assertEqual(res["clearB"]["itemsReset"], 1)
            doc_b = yaml.safe_load(res["yamlB"])
            self.assertEqual(validate_review_data(doc_b, repo=repo), [])
            d1_b = next(d for d in doc_b["decisions"] if d["id"] == res["d1"])
            self.assertEqual(d1_b["human_decision"]["disposition"], "pending")
            self.assertIsNone(d1_b["human_decision"]["custom_solution"])
            d2_b = next(d for d in doc_b["decisions"] if d["id"] == res["d2"])
            self.assertEqual(d2_b["lifecycle"]["approval_status"], "approved")

    def test_freeze_and_superseded_guards_block_clear_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _repo, review_path, _model = _create_multi_reviewer_fixture(
                Path(tmp)
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            errs = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };

                function capture(fn) {
                  try { fn(); return null; } catch (e) { return e.message; }
                }

                const m = AirYaml.parse(raw);
                AirState.updateDecision(
                  m, "ARCH-001",
                  { disposition: "accept_existing", approve: true },
                  alice, "2026-12-17T12:00:00Z"
                );
                const cmt = AirState.addDecisionComment(
                  m, "ARCH-001", "Alice note", [], alice,
                  "2026-12-17T12:00:00Z"
                );
                AirState.approveWalkthrough(
                  m, "AIR-CW-001", "approved", null, alice,
                  "2026-12-17T12:00:00Z"
                );
                const cwCmt = AirState.addWalkthroughComment(
                  m, "AIR-CW-001", "Alice CW", alice, "2026-12-17T12:00:00Z"
                );
                AirState.approveAnnotation(
                  m, "AIR-CW-001", 0, "approved", alice,
                  "2026-12-17T12:00:00Z"
                );
                const annCmt = AirState.addAnnotationComment(
                  m, "AIR-CW-001", 0, "Alice Ann", alice,
                  "2026-12-17T12:00:00Z"
                );
                AirState.approveRaamlAnalysis(
                  m, "AIR-RAAML-001", "approved", alice,
                  "2026-12-17T12:00:00Z"
                );
                const raamlCmt = AirState.addRaamlComment(
                  m, "AIR-RAAML-001", "Alice RAAML", alice,
                  "2026-12-17T12:00:00Z"
                );

                // Superseded RAAML item is blocked
                m.raaml_analyses[1].lifecycle = {
                  review_status: "superseded",
                  approval_status: "superseded",
                  approved_in_version: null,
                };
                const out = {
                  supersededReset: capture(() =>
                    AirState.resetRaamlToDefault(m, "AIR-RAAML-002", alice)
                  ),
                  invalidActorClearAll: capture(() =>
                    AirState.clearReviewerApprovalsAndComments(
                      m, { name: "", email: "bad" }
                    )
                  ),
                };

                AirState.createRaamlFtaRequest(m, {
                  title: "Pending for freeze",
                  description: "Needed to freeze.",
                  raaml_request: { unwanted_event: "Timeout" },
                }, alice);
                AirState.freezeReview(m, "2026-12-17T12:10:00Z");

                out.frozenUnappDec = capture(() =>
                  AirState.unapproveDecision(m, "ARCH-001", alice)
                );
                out.frozenResetDec = capture(() =>
                  AirState.resetDecisionToDefault(m, "ARCH-001", alice)
                );
                out.frozenDelCmt = capture(() =>
                  AirState.removeDecisionComment(m, "ARCH-001", cmt.id, alice)
                );
                out.frozenUnappCw = capture(() =>
                  AirState.unapproveWalkthrough(m, "AIR-CW-001", alice)
                );
                out.frozenResetCw = capture(() =>
                  AirState.resetWalkthroughToDefault(m, "AIR-CW-001", alice)
                );
                out.frozenDelCwCmt = capture(() =>
                  AirState.removeWalkthroughComment(
                    m, "AIR-CW-001", cwCmt.id, alice
                  )
                );
                out.frozenUnappAnn = capture(() =>
                  AirState.unapproveAnnotation(m, "AIR-CW-001", 0, alice)
                );
                out.frozenResetAnn = capture(() =>
                  AirState.resetAnnotationToDefault(m, "AIR-CW-001", 0, alice)
                );
                out.frozenDelAnnCmt = capture(() =>
                  AirState.removeAnnotationComment(
                    m, "AIR-CW-001", 0, annCmt.id, alice
                  )
                );
                out.frozenUnappRaaml = capture(() =>
                  AirState.unapproveRaamlAnalysis(m, "AIR-RAAML-001", alice)
                );
                out.frozenResetRaaml = capture(() =>
                  AirState.resetRaamlToDefault(m, "AIR-RAAML-001", alice)
                );
                out.frozenDelRaamlCmt = capture(() =>
                  AirState.removeRaamlComment(
                    m, "AIR-RAAML-001", raamlCmt.id, alice
                  )
                );
                out.frozenClearAll = capture(() =>
                  AirState.clearReviewerApprovalsAndComments(m, alice)
                );
                console.log(JSON.stringify(out));
                """,
                raw_yaml,
            )
            self.assertIn("superseded", errs["supersededReset"].lower())
            self.assertIn("required", errs["invalidActorClearAll"].lower())
            for k, msg in errs.items():
                if k in ("supersededReset", "invalidActorClearAll"):
                    continue
                self.assertIsNotNone(msg, f"Expected freeze error for {k}")
                self.assertIn("frozen", msg.lower())


class ReviewerClearAppUiTests(unittest.TestCase):
    """Verify UI buttons, ownership scoping, modal, and freeze locks."""

    def test_ui_unapprove_reset_comment_remove_and_clear_my_review_modal(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, model = _create_multi_reviewer_fixture(Path(tmp))
            alice = {"name": "Alice Reviewer", "email": "alice@example.com"}
            bob = {"name": "Bob Reviewer", "email": "bob@example.com"}

            # Seed both Alice and Bob on ARCH-001, AIR-CW-001, AIR-RAAML-001,
            # and Alice-only on the second decision.
            arch = next(d for d in model["decisions"] if d["id"] == "ARCH-001")
            curr_opt = arch["current_implementation"]["option_id"]
            arch["human_decision"]["disposition"] = "accept_existing"
            arch["human_decision"]["selected_option_id"] = curr_opt
            arch["human_decision"]["approvals"] = [
                {
                    "id": "APP-ARCH-001-1",
                    "reviewer": alice,
                    "disposition": "accept_existing",
                    "selected_option_id": curr_opt,
                    "custom_solution": None,
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                },
                {
                    "id": "APP-ARCH-001-2",
                    "reviewer": bob,
                    "disposition": "accept_existing",
                    "selected_option_id": curr_opt,
                    "custom_solution": None,
                    "decided_at": "2026-12-17T12:01:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                },
            ]
            arch["human_decision"]["comments"] = [
                {
                    "id": "CMT-ARCH-001-1",
                    "author": alice,
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice ARCH note",
                },
                {
                    "id": "CMT-ARCH-001-2",
                    "author": bob,
                    "created_at": "2026-12-17T12:01:00Z",
                    "text": "Bob ARCH note",
                },
            ]
            arch["lifecycle"]["review_status"] = "reviewed"
            arch["lifecycle"]["approval_status"] = "approved"
            arch["lifecycle"]["approved_in_version"] = "1.0"

            dec2 = next(d for d in model["decisions"] if d["id"] != "ARCH-001")
            dec2["human_decision"]["disposition"] = "custom_solution"
            dec2["human_decision"]["selected_option_id"] = None
            dec2["human_decision"]["custom_solution"] = "Alice custom plan"
            dec2["human_decision"]["approvals"] = [
                {
                    "id": f"APP-{dec2['id']}-1",
                    "reviewer": alice,
                    "disposition": "custom_solution",
                    "selected_option_id": None,
                    "custom_solution": "Alice custom plan",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            dec2["lifecycle"]["review_status"] = "reviewed"
            dec2["lifecycle"]["approval_status"] = "approved"
            dec2["lifecycle"]["approved_in_version"] = "1.0"

            cw = model["code_walkthroughs"][0]
            cw["approvals"] = [
                {
                    "id": "APP-AIR-CW-001-1",
                    "reviewer": alice,
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                },
                {
                    "id": "APP-AIR-CW-001-2",
                    "reviewer": bob,
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-17T12:01:00Z",
                    "approved_in_version": "1.0",
                },
            ]
            cw["comments"] = [
                {
                    "id": "CMT-AIR-CW-001-1",
                    "author": alice,
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice CW note",
                },
                {
                    "id": "CMT-AIR-CW-001-2",
                    "author": bob,
                    "created_at": "2026-12-17T12:01:00Z",
                    "text": "Bob CW note",
                },
            ]
            cw["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.0",
            }

            ra = model["raaml_analyses"][0]
            ra["approvals"] = [
                {
                    "id": "APP-AIR-RAAML-001-1",
                    "reviewer": alice,
                    "status": "approved",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                },
                {
                    "id": "APP-AIR-RAAML-001-2",
                    "reviewer": bob,
                    "status": "approved",
                    "decided_at": "2026-12-17T12:01:00Z",
                    "approved_in_version": "1.0",
                },
            ]
            ra["comments"] = [
                {
                    "id": "CMT-AIR-RAAML-001-1",
                    "author": alice,
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice RAAML note",
                },
                {
                    "id": "CMT-AIR-RAAML-001-2",
                    "author": bob,
                    "created_at": "2026-12-17T12:01:00Z",
                    "text": "Bob RAAML note",
                },
            ]
            ra["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.0",
            }

            review_path.write_text(dump_yaml(model), encoding="utf-8")
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name=alice["name"],
                reviewer_email=alice["email"],
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent

            script = (
                _MOCK_DOM_HARNESS
                + r"""
                // 1. Open ARCH-001 as Alice: only Alice's comment has Remove
                docObj.querySelector('[data-decision-id="ARCH-001"]').click();
                const aliceDelBtns = elements["main-content"]
                  .querySelectorAll("[data-del-dec-cmt]")
                  .map((b) => b.dataset.delDecCmt);
                const aliceUnappEnabled =
                  !elements["btn-unapprove-dec"].disabled;

                // Click Unapprove as Alice -> Alice's approval removed, button
                // becomes disabled, Bob's approval remains
                elements["btn-unapprove-dec"].click();
                const aliceUnappAfter = elements["btn-unapprove-dec"].disabled;

                // Switch active reviewer in topbar to Bob -> live re-render
                // enables Unapprove for Bob and shows Remove only on Bob's cmt
                elements["reviewer-name"].value = "Bob Reviewer";
                elements["reviewer-email"].value = "bob@example.com";
                elements["reviewer-email"].dispatch("input");
                const bobUnappEnabled = !elements["btn-unapprove-dec"].disabled;
                const bobDelBtns = elements["main-content"]
                  .querySelectorAll("[data-del-dec-cmt]")
                  .map((b) => b.dataset.delDecCmt);

                // Switch back to Alice and click Clear My Review in topbar
                elements["reviewer-name"].value = "Alice Reviewer";
                elements["reviewer-email"].value = "alice@example.com";
                elements["reviewer-email"].dispatch("input");

                elements["btn-clear-my-review"].click();
                const modalHtml = elements["modal-body"].innerHTML;
                elements["clear-reset-defaults"].checked = true;
                elements["btn-confirm-clear-all"].click();
                const clearToast = elements["toast"].textContent;

                const afterClearDraft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );

                // Freeze review and verify all clear/unapprove/reset disabled
                docObj.querySelector('[data-view="evolution"]').click();
                elements["btn-open-raaml-fta"].click();
                elements["fta-event"].value = "Bus stall";
                elements["fta-title"].value = "Bus stall FTA";
                elements["fta-desc"].value = "Pending request for freeze.";
                elements["raaml-fta-form"].dispatch("submit");
                elements["btn-freeze"].click();

                const frozenClearTopbar =
                  elements["btn-clear-my-review"].disabled;
                docObj.querySelector('[data-decision-id="ARCH-001"]').click();
                const frozenUnappDec = elements["btn-unapprove-dec"].disabled;
                const frozenResetDec = elements["btn-reset-dec"].disabled;
                docObj.querySelector('[data-view="raaml"]').click();
                const frozenResetRaaml = elements["main-content"].querySelector(
                  '[data-raaml-reset="AIR-RAAML-001"]'
                ).disabled;

                console.log(JSON.stringify({
                  aliceDelBtns,
                  aliceUnappEnabled,
                  aliceUnappAfter,
                  bobUnappEnabled,
                  bobDelBtns,
                  modalHtml,
                  clearToast,
                  afterClearYaml: afterClearDraft.yaml,
                  frozen: {
                    topbar: frozenClearTopbar,
                    unappDec: frozenUnappDec,
                    resetDec: frozenResetDec,
                    resetRaaml: frozenResetRaaml,
                  },
                }));
                """
            )
            res = _run_node(
                script,
                {
                    "indexHtmlPath": str(index_path),
                    "reviewDataJsPath": str(out_dir / "review-data.js"),
                },
            )

            self.assertEqual(res["aliceDelBtns"], ["CMT-ARCH-001-1"])
            self.assertTrue(res["aliceUnappEnabled"])
            self.assertTrue(res["aliceUnappAfter"])
            self.assertTrue(res["bobUnappEnabled"])
            self.assertEqual(res["bobDelBtns"], ["CMT-ARCH-001-2"])
            self.assertIn("alice@example.com", res["modalHtml"])
            self.assertIn("other reviewers", res["modalHtml"].lower())
            self.assertIn("cleared", res["clearToast"].lower())

            # Validate exported YAML after Alice's clear-all + reset
            doc = yaml.safe_load(res["afterClearYaml"])
            self.assertEqual(validate_review_data(doc, repo=repo), [])

            # ARCH-001: Bob's approval & comment preserved; Alice's cleared
            arch_after = next(
                d for d in doc["decisions"] if d["id"] == "ARCH-001"
            )
            self.assertEqual(
                arch_after["lifecycle"]["approval_status"], "approved"
            )
            self.assertEqual(
                [
                    a["reviewer"]["email"]
                    for a in arch_after["human_decision"]["approvals"]
                ],
                ["bob@example.com"],
            )
            self.assertEqual(
                [
                    c["author"]["email"]
                    for c in arch_after["human_decision"]["comments"]
                ],
                ["bob@example.com"],
            )

            # dec2 (Alice-only): reset to original empty defaults
            dec2_after = next(
                d for d in doc["decisions"] if d["id"] == dec2["id"]
            )
            self.assertEqual(
                dec2_after["human_decision"]["disposition"], "pending"
            )
            self.assertIsNone(dec2_after["human_decision"]["custom_solution"])
            self.assertEqual(dec2_after["human_decision"]["approvals"], [])
            self.assertEqual(
                dec2_after["lifecycle"]["approval_status"], "pending"
            )

            # Walkthrough & RAAML: Bob's approvals & comments preserved
            cw_after = doc["code_walkthroughs"][0]
            self.assertEqual(
                [a["reviewer"]["email"] for a in cw_after["approvals"]],
                ["bob@example.com"],
            )
            self.assertEqual(
                [c["author"]["email"] for c in cw_after["comments"]],
                ["bob@example.com"],
            )
            ra_after = doc["raaml_analyses"][0]
            self.assertEqual(
                [a["reviewer"]["email"] for a in ra_after["approvals"]],
                ["bob@example.com"],
            )
            self.assertEqual(
                [c["author"]["email"] for c in ra_after["comments"]],
                ["bob@example.com"],
            )

            # Freeze checks
            self.assertTrue(res["frozen"]["topbar"])
            self.assertTrue(res["frozen"]["unappDec"])
            self.assertTrue(res["frozen"]["resetDec"])
            self.assertTrue(res["frozen"]["resetRaaml"])

    def test_ui_item_level_unapprove_reset_and_remove_across_all_views(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, model = _create_multi_reviewer_fixture(Path(tmp))
            alice = {"name": "Alice Reviewer", "email": "alice@example.com"}

            arch = next(d for d in model["decisions"] if d["id"] == "ARCH-001")
            arch["human_decision"]["disposition"] = "custom_solution"
            arch["human_decision"]["custom_solution"] = "Alice custom"
            arch["human_decision"]["approvals"] = [
                {
                    "id": "APP-ARCH-001-1",
                    "reviewer": dict(alice),
                    "disposition": "custom_solution",
                    "selected_option_id": None,
                    "custom_solution": "Alice custom",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            arch["human_decision"]["comments"] = [
                {
                    "id": "CMT-ARCH-001-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice decision note",
                }
            ]
            arch["lifecycle"]["review_status"] = "reviewed"
            arch["lifecycle"]["approval_status"] = "approved"
            arch["lifecycle"]["approved_in_version"] = "1.0"

            cw = model["code_walkthroughs"][0]
            cw["approvals"] = [
                {
                    "id": "APP-AIR-CW-001-1",
                    "reviewer": dict(alice),
                    "status": "approved",
                    "selected_option_id": None,
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            cw["comments"] = [
                {
                    "id": "CMT-AIR-CW-001-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice walkthrough note",
                }
            ]
            cw["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.0",
            }
            ann = cw["annotations"][0]
            ann["approval_status"] = "approved"
            ann["approvals"] = [
                {
                    "id": "APP-AIR-CW-001-A1-1",
                    "reviewer": dict(alice),
                    "status": "approved",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            ann["comments"] = [
                {
                    "id": "CMT-AIR-CW-001-A1-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice annotation note",
                }
            ]

            ra = model["raaml_analyses"][0]
            ra["approvals"] = [
                {
                    "id": "APP-AIR-RAAML-001-1",
                    "reviewer": dict(alice),
                    "status": "approved",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            ra["comments"] = [
                {
                    "id": "CMT-AIR-RAAML-001-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice RAAML note",
                }
            ]
            ra["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.0",
            }

            review_path.write_text(dump_yaml(model), encoding="utf-8")
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name=alice["name"],
                reviewer_email=alice["email"],
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent

            script = (
                _MOCK_DOM_HARNESS
                + r"""
                // Decision: remove comment, then Reset to Defaults
                docObj.querySelector('[data-decision-id="ARCH-001"]').click();
                elements["main-content"]
                  .querySelector('[data-del-dec-cmt="CMT-ARCH-001-1"]')
                  .click();
                elements["btn-reset-dec"].click();

                // Walkthrough + Annotation: unapprove & remove comment, then
                // re-populate and verify [data-cw-reset] clears active entries
                docObj.querySelector('[data-view="walkthroughs"]').click();
                elements["main-content"]
                  .querySelector('[data-ann-unapprove="AIR-CW-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-del-ann-cmt="AIR-CW-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-cw-unapprove="AIR-CW-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-del-cw-cmt="AIR-CW-001"]')
                  .click();

                // Re-approve walkthrough & annotation so [data-cw-reset] must
                // actually clear populated approvals!
                elements["main-content"]
                  .querySelector('[data-cw-approve="AIR-CW-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-ann-approve="AIR-CW-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-cw-reset="AIR-CW-001"]')
                  .click();
                const cwResetToast = elements["toast"].textContent;

                // RAAML: unapprove & remove comment, then re-approve + comment
                // so [data-raaml-reset] actually clears populated entries!
                docObj.querySelector('[data-view="raaml"]').click();
                elements["main-content"]
                  .querySelector('[data-raaml-unapprove="AIR-RAAML-001"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-del-raaml-cmt="AIR-RAAML-001"]')
                  .click();

                elements["main-content"]
                  .querySelector('[data-raaml-approve="AIR-RAAML-001"]')
                  .click();
                elements["raaml-cmt-AIR-RAAML-001"].value = "Second note";
                elements["main-content"]
                  .querySelector('[data-raaml-comment-form="AIR-RAAML-001"]')
                  .dispatch("submit");
                elements["main-content"]
                  .querySelector('[data-raaml-reset="AIR-RAAML-001"]')
                  .click();
                const raamlResetToast = elements["toast"].textContent;

                const draft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );
                console.log(JSON.stringify({
                  cwResetToast,
                  raamlResetToast,
                  exportedYaml: draft.yaml,
                }));
                """
            )
            res = _run_node(
                script,
                {
                    "indexHtmlPath": str(index_path),
                    "reviewDataJsPath": str(out_dir / "review-data.js"),
                },
            )
            self.assertIn("reset walkthrough", res["cwResetToast"].lower())
            self.assertIn("reset raaml", res["raamlResetToast"].lower())
            doc = yaml.safe_load(res["exportedYaml"])
            self.assertEqual(validate_review_data(doc, repo=repo), [])

            arch_d = next(d for d in doc["decisions"] if d["id"] == "ARCH-001")
            self.assertEqual(arch_d["human_decision"]["disposition"], "pending")
            self.assertEqual(arch_d["human_decision"]["approvals"], [])
            self.assertEqual(arch_d["human_decision"]["comments"], [])

            cw_d = doc["code_walkthroughs"][0]
            self.assertEqual(cw_d["approvals"], [])
            self.assertEqual(cw_d["comments"], [])
            self.assertEqual(cw_d["annotations"][0]["approvals"], [])
            self.assertEqual(cw_d["annotations"][0]["comments"], [])

            ra_d = doc["raaml_analyses"][0]
            self.assertEqual(ra_d["approvals"], [])
            self.assertEqual(ra_d["comments"], [])

    def test_noop_resets_deferred_preservation_review_approvals_and_superseded(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_multi_reviewer_fixture(
                Path(tmp)
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };
                const bob = { name: "Bob", email: "bob@example.com" };

                function capture(fn) {
                  try { fn(); return null; } catch (e) { return e.message; }
                }

                // 1. hasReviewerApproval requires valid actor (name + email)
                const m1 = AirYaml.parse(raw);
                AirState.updateDecision(
                  m1, "ARCH-001",
                  { disposition: "accept_existing", approve: true },
                  bob, "2026-12-17T12:00:00Z"
                );
                const invalidActorHasApp = AirState.hasReviewerApproval(
                  m1.decisions[0].human_decision.approvals,
                  { name: "", email: "bob@example.com" }
                );

                // Seed Bob-approved items and a valid approved review state
                m1.review_evolution.status = "completed";
                for (const er of m1.review_evolution.expansion_requests) {
                  er.processing.status = "resolved";
                  er.processing.resolved_in_version = "1.0";
                }
                AirState.approveWalkthrough(
                  m1, "AIR-CW-001", "approved", null, bob,
                  "2026-12-17T12:00:00Z"
                );
                AirState.approveAnnotation(
                  m1, "AIR-CW-001", 0, "approved", bob,
                  "2026-12-17T12:00:00Z"
                );
                AirState.approveRaamlAnalysis(
                  m1, "AIR-RAAML-001", "approved", bob,
                  "2026-12-17T12:00:00Z"
                );
                m1.review.status = "approved";
                m1.review.updated_at = "2026-12-17T12:00:00Z";
                m1.review.approvals = [
                  {
                    reviewer: bob,
                    approved_at: "2026-12-17T12:00:00Z",
                    approved_version: "1.0",
                  },
                ];
                m1.review.integrity = {
                  content_sha256: AirState.computeContentSha256(m1),
                  generator_mode: "single_agent",
                };
                m1.refactoring_handover = {
                  ready_for_handover: true,
                  approved_at: "2026-12-17T12:00:00Z",
                };
                const shaBefore = m1.review.integrity.content_sha256;

                // Alice has zero entries on Bob's items & on pending dec2 ->
                // all 4 resets must be no-ops and preserve approved review!
                const dec2Id = m1.decisions.find(
                  (d) => d.id !== "ARCH-001"
                ).id;
                const noopDec = AirState.resetDecisionToDefault(
                  m1, "ARCH-001", alice, "2026-12-17T12:50:00Z"
                );
                const noopPending = AirState.resetDecisionToDefault(
                  m1, dec2Id, alice, "2026-12-17T12:50:00Z"
                );
                const noopCw = AirState.resetWalkthroughToDefault(
                  m1, "AIR-CW-001", alice, "2026-12-17T12:50:00Z"
                );
                const noopAnn = AirState.resetAnnotationToDefault(
                  m1, "AIR-CW-001", 0, alice, "2026-12-17T12:50:00Z"
                );
                const noopRaaml = AirState.resetRaamlToDefault(
                  m1, "AIR-RAAML-001", alice, "2026-12-17T12:50:00Z"
                );
                const reviewPreserved = {
                  status: m1.review.status,
                  updatedAt: m1.review.updated_at,
                  approvalsLen: m1.review.approvals.length,
                  shaUnchanged:
                    m1.review.integrity.content_sha256 === shaBefore,
                  handoverReady: m1.refactoring_handover.ready_for_handover,
                };

                // 2. review.approvals[] multi-reviewer & single-reviewer clear
                m1.review.approvals.push({
                  reviewer: alice,
                  approved_at: "2026-12-17T12:01:00Z",
                  approved_version: "1.0",
                });
                const revCounts = AirState.countReviewerContributions(
                  m1, alice
                );
                const clearAliceRev =
                  AirState.clearReviewerApprovalsAndComments(
                    m1, alice, { resetItemsToDefaults: false },
                    "2026-12-17T12:51:00Z"
                  );
                const inMemoryShaValid =
                  m1.review.integrity.content_sha256 ===
                  AirState.computeContentSha256(m1);
                const afterAliceRevYaml = AirState.exportYaml(m1);

                const mSingleRev = AirYaml.parse(raw);
                mSingleRev.review.status = "approved";
                mSingleRev.review.approvals = [
                  {
                    reviewer: alice,
                    approved_at: "2026-12-17T12:01:00Z",
                    approved_version: "1.0",
                  },
                ];
                AirState.clearReviewerApprovalsAndComments(
                  mSingleRev, alice, {}, "2026-12-17T12:52:00Z"
                );
                const singleRevYaml = AirState.exportYaml(mSingleRev);

                // 3. Deferred decision from Bob preserved on Alice reset/clear
                const mDef = AirYaml.parse(raw);
                AirState.updateDecision(
                  mDef, "ARCH-001", { disposition: "defer" }, bob,
                  "2026-12-17T12:00:00Z"
                );
                const defReset = AirState.resetDecisionToDefault(
                  mDef, "ARCH-001", alice, "2026-12-17T12:10:00Z"
                );
                const defClear = AirState.clearReviewerApprovalsAndComments(
                  mDef, alice, { resetItemsToDefaults: true },
                  "2026-12-17T12:11:00Z"
                );
                const deferredYaml = AirState.exportYaml(mDef);

                // 3b. Rejected decision from Bob preserved when Alice removes
                // her own comment/approval via reset or clear-all
                const mRej = AirYaml.parse(raw);
                const rejDec = mRej.decisions.find((d) => d.id === "ARCH-001");
                const rejOpt = rejDec.current_implementation.option_id;
                rejDec.human_decision.disposition = "accept_existing";
                rejDec.human_decision.selected_option_id = rejOpt;
                rejDec.human_decision.approvals = [
                  {
                    id: "APP-ARCH-001-1",
                    reviewer: bob,
                    disposition: "accept_existing",
                    selected_option_id: rejOpt,
                    custom_solution: null,
                    decided_at: "2026-12-17T12:00:00Z",
                    approved_in_version: null,
                    status: "rejected",
                  },
                ];
                rejDec.lifecycle.review_status = "reviewed";
                rejDec.lifecycle.approval_status = "rejected";
                rejDec.lifecycle.approved_in_version = null;
                AirState.addDecisionComment(
                  mRej, "ARCH-001", "Alice comment on rejected dec", [], alice,
                  "2026-12-17T12:01:00Z"
                );
                const rejReset = AirState.resetDecisionToDefault(
                  mRej, "ARCH-001", alice, "2026-12-17T12:02:00Z"
                );
                const rejClear = AirState.clearReviewerApprovalsAndComments(
                  mRej, alice, { resetItemsToDefaults: true },
                  "2026-12-17T12:03:00Z"
                );
                const rejectedDecYaml = AirState.exportYaml(mRej);

                // 4. Annotation reset, CW/Ann comment ownership, unknown IDs
                const mOwn = AirYaml.parse(raw);
                AirState.approveAnnotation(
                  mOwn, "AIR-CW-001", 0, "approved", alice,
                  "2026-12-17T12:00:00Z"
                );
                AirState.approveAnnotation(
                  mOwn, "AIR-CW-001", 0, "approved", bob,
                  "2026-12-17T12:00:00Z"
                );
                const bobCwCmt = AirState.addWalkthroughComment(
                  mOwn, "AIR-CW-001", "Bob CW", bob, "2026-12-17T12:00:00Z"
                );
                const bobAnnCmt = AirState.addAnnotationComment(
                  mOwn, "AIR-CW-001", 0, "Bob Ann", bob,
                  "2026-12-17T12:00:00Z"
                );
                AirState.addAnnotationComment(
                  mOwn, "AIR-CW-001", 0, "Alice Ann", alice,
                  "2026-12-17T12:00:00Z"
                );
                const ownErrs = {
                  cwOther: capture(() =>
                    AirState.removeWalkthroughComment(
                      mOwn, "AIR-CW-001", bobCwCmt.id, alice
                    )
                  ),
                  annOther: capture(() =>
                    AirState.removeAnnotationComment(
                      mOwn, "AIR-CW-001", 0, bobAnnCmt.id, alice
                    )
                  ),
                  unknownCmt: capture(() =>
                    AirState.removeDecisionComment(
                      mOwn, "ARCH-001", "CMT-MISSING-99", alice
                    )
                  ),
                };
                const annResetRes = AirState.resetAnnotationToDefault(
                  mOwn, "AIR-CW-001", 0, alice, "2026-12-17T12:15:00Z"
                );
                const annYaml = AirState.exportYaml(mOwn);

                // 5. Unfrozen superseded items skipped by counts & clear-all,
                // and blocked on direct item-level calls
                const mSup = AirYaml.parse(raw);
                const supDec = mSup.decisions[0];
                const succId = mSup.decisions[1].id;
                AirState.updateDecision(
                  mSup, supDec.id,
                  { disposition: "accept_existing", approve: true },
                  alice, "2026-12-17T12:00:00Z"
                );
                const supDecCmt = AirState.addDecisionComment(
                  mSup, supDec.id, "Alice sup dec", [], alice,
                  "2026-12-17T12:00:00Z"
                );
                supDec.lifecycle.review_status = "superseded";
                supDec.lifecycle.approval_status = "superseded";
                supDec.lifecycle.superseded_by = succId;

                AirState.approveWalkthrough(
                  mSup, "AIR-CW-001", "approved", null, alice,
                  "2026-12-17T12:00:00Z"
                );
                const supCwCmt = AirState.addWalkthroughComment(
                  mSup, "AIR-CW-001", "Alice sup cw", alice,
                  "2026-12-17T12:00:00Z"
                );
                mSup.code_walkthroughs[0].lifecycle = {
                  review_status: "superseded",
                  approval_status: "superseded",
                  approved_in_version: null,
                };

                AirState.approveRaamlAnalysis(
                  mSup, "AIR-RAAML-001", "approved", alice,
                  "2026-12-17T12:00:00Z"
                );
                mSup.raaml_analyses[0].lifecycle = {
                  review_status: "superseded",
                  approval_status: "superseded",
                  approved_in_version: null,
                };

                const supCounts = AirState.countReviewerContributions(
                  mSup, alice
                );
                const supClear = AirState.clearReviewerApprovalsAndComments(
                  mSup, alice, { resetItemsToDefaults: true },
                  "2026-12-17T12:20:00Z"
                );
                const supErrs = {
                  decUnapp: capture(() =>
                    AirState.unapproveDecision(mSup, supDec.id, alice)
                  ),
                  decReset: capture(() =>
                    AirState.resetDecisionToDefault(mSup, supDec.id, alice)
                  ),
                  decCmt: capture(() =>
                    AirState.removeDecisionComment(
                      mSup, supDec.id, supDecCmt.id, alice
                    )
                  ),
                  cwUnapp: capture(() =>
                    AirState.unapproveWalkthrough(mSup, "AIR-CW-001", alice)
                  ),
                  cwCmt: capture(() =>
                    AirState.removeWalkthroughComment(
                      mSup, "AIR-CW-001", supCwCmt.id, alice
                    )
                  ),
                  annReset: capture(() =>
                    AirState.resetAnnotationToDefault(
                      mSup, "AIR-CW-001", 0, alice
                    )
                  ),
                  raamlUnapp: capture(() =>
                    AirState.unapproveRaamlAnalysis(
                      mSup, "AIR-RAAML-001", alice
                    )
                  ),
                };

                console.log(JSON.stringify({
                  invalidActorHasApp,
                  noops: {
                    dec: noopDec.changed,
                    pending: noopPending.changed,
                    cw: noopCw.changed,
                    ann: noopAnn.changed,
                    raaml: noopRaaml.changed,
                  },
                  reviewPreserved,
                  revCounts,
                  clearAliceRev,
                  inMemoryShaValid,
                  afterAliceRevYaml,
                  singleRevYaml,
                  defReset,
                  defClear,
                  deferredYaml,
                  rejReset: {
                    changed: rejReset.changed,
                    resetToDefaults: rejReset.resetToDefaults,
                    otherApprovalsRemaining: rejReset.otherApprovalsRemaining,
                  },
                  rejClear,
                  rejectedDecYaml,
                  ownErrs,
                  annResetRes: {
                    changed: annResetRes.changed,
                    otherApprovalsRemaining:
                      annResetRes.otherApprovalsRemaining,
                  },
                  annYaml,
                  supCounts,
                  supClear,
                  supErrs,
                  supPreservedCounts: {
                    decApps: supDec.human_decision.approvals.length,
                    cwApps: mSup.code_walkthroughs[0].approvals.length,
                    raamlApps: mSup.raaml_analyses[0].approvals.length,
                  },
                }));
                """,
                raw_yaml,
            )

            self.assertFalse(res["invalidActorHasApp"])
            self.assertEqual(
                res["noops"],
                {
                    "dec": False,
                    "pending": False,
                    "cw": False,
                    "ann": False,
                    "raaml": False,
                },
            )
            self.assertEqual(
                res["reviewPreserved"],
                {
                    "status": "approved",
                    "updatedAt": "2026-12-17T12:00:00Z",
                    "approvalsLen": 1,
                    "shaUnchanged": True,
                    "handoverReady": True,
                },
            )

            self.assertEqual(res["revCounts"]["ownReviewApprovals"], 1)
            self.assertEqual(res["revCounts"]["otherReviewApprovals"], 1)
            self.assertEqual(res["clearAliceRev"]["reviewApprovalsRemoved"], 1)
            self.assertTrue(res["inMemoryShaValid"])
            doc_rev = yaml.safe_load(res["afterAliceRevYaml"])
            self.assertEqual(validate_review_data(doc_rev, repo=repo), [])
            self.assertEqual(doc_rev["review"]["status"], "approved")
            self.assertEqual(
                [
                    a["reviewer"]["email"]
                    for a in doc_rev["review"]["approvals"]
                ],
                ["bob@example.com"],
            )

            doc_srev = yaml.safe_load(res["singleRevYaml"])
            self.assertEqual(validate_review_data(doc_srev, repo=repo), [])
            self.assertEqual(doc_srev["review"]["status"], "in_progress")
            self.assertEqual(doc_srev["review"]["approvals"], [])

            self.assertFalse(res["defReset"]["changed"])
            self.assertTrue(res["defReset"]["otherApprovalsRemaining"])
            self.assertEqual(res["defClear"]["itemsReset"], 0)
            doc_def = yaml.safe_load(res["deferredYaml"])
            self.assertEqual(validate_review_data(doc_def, repo=repo), [])
            def_arch = next(
                d for d in doc_def["decisions"] if d["id"] == "ARCH-001"
            )
            self.assertEqual(def_arch["human_decision"]["disposition"], "defer")
            self.assertEqual(
                def_arch["lifecycle"]["approval_status"], "deferred"
            )

            self.assertTrue(res["rejReset"]["changed"])
            self.assertFalse(res["rejReset"]["resetToDefaults"])
            self.assertTrue(res["rejReset"]["otherApprovalsRemaining"])
            self.assertEqual(res["rejClear"]["itemsReset"], 0)
            doc_rej = yaml.safe_load(res["rejectedDecYaml"])
            self.assertEqual(validate_review_data(doc_rej, repo=repo), [])
            rej_arch = next(
                d for d in doc_rej["decisions"] if d["id"] == "ARCH-001"
            )
            self.assertEqual(
                rej_arch["lifecycle"]["approval_status"], "rejected"
            )
            self.assertEqual(
                [
                    a["reviewer"]["email"]
                    for a in rej_arch["human_decision"]["approvals"]
                ],
                ["bob@example.com"],
            )
            self.assertEqual(rej_arch["human_decision"]["comments"], [])

            self.assertIn("active reviewer", res["ownErrs"]["cwOther"].lower())
            self.assertIn("active reviewer", res["ownErrs"]["annOther"].lower())
            self.assertIn(
                "unknown comment", res["ownErrs"]["unknownCmt"].lower()
            )
            self.assertTrue(res["annResetRes"]["changed"])
            self.assertTrue(res["annResetRes"]["otherApprovalsRemaining"])
            doc_ann = yaml.safe_load(res["annYaml"])
            self.assertEqual(validate_review_data(doc_ann, repo=repo), [])
            ann_after = doc_ann["code_walkthroughs"][0]["annotations"][0]
            self.assertEqual(ann_after["approval_status"], "approved")
            self.assertEqual(
                [a["reviewer"]["email"] for a in ann_after["approvals"]],
                ["bob@example.com"],
            )
            self.assertEqual(
                [c["author"]["email"] for c in ann_after["comments"]],
                ["bob@example.com"],
            )

            self.assertEqual(res["supCounts"]["ownApprovals"], 0)
            self.assertEqual(res["supCounts"]["ownComments"], 0)
            self.assertEqual(res["supClear"]["approvalsRemoved"], 0)
            self.assertEqual(res["supClear"]["commentsRemoved"], 0)
            self.assertEqual(
                res["supPreservedCounts"],
                {"decApps": 1, "cwApps": 1, "raamlApps": 1},
            )
            for k, msg in res["supErrs"].items():
                self.assertIsNotNone(msg, f"Expected superseded error for {k}")
                self.assertIn("superseded", msg.lower())

    def test_ui_ann_reset_actor_name_toggle_and_superseded_locks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, model = _create_multi_reviewer_fixture(Path(tmp))
            alice = {"name": "Alice Reviewer", "email": "alice@example.com"}

            arch = next(d for d in model["decisions"] if d["id"] == "ARCH-001")
            curr_opt = arch["current_implementation"]["option_id"]
            arch["human_decision"]["disposition"] = "accept_existing"
            arch["human_decision"]["selected_option_id"] = curr_opt
            arch["human_decision"]["approvals"] = [
                {
                    "id": "APP-ARCH-001-1",
                    "reviewer": dict(alice),
                    "disposition": "accept_existing",
                    "selected_option_id": curr_opt,
                    "custom_solution": None,
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                    "status": "approved",
                }
            ]
            arch["human_decision"]["comments"] = [
                {
                    "id": "CMT-ARCH-001-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice note",
                }
            ]
            arch["lifecycle"]["review_status"] = "reviewed"
            arch["lifecycle"]["approval_status"] = "approved"
            arch["lifecycle"]["approved_in_version"] = "1.0"

            dec2 = next(d for d in model["decisions"] if d["id"] != "ARCH-001")
            dec2["lifecycle"]["review_status"] = "superseded"
            dec2["lifecycle"]["approval_status"] = "superseded"
            dec2["lifecycle"]["superseded_by"] = "ARCH-001"

            cw = model["code_walkthroughs"][0]
            cw["options"] = [
                {
                    "id": "opt_keep_guard",
                    "label": "Keep guard check",
                    "summary": "Keep guard page check as implemented.",
                    "advantages": ["Simple"],
                    "disadvantages": ["None"],
                    "consequences": "No change.",
                }
            ]
            ann = cw["annotations"][0]
            ann["approval_status"] = "approved"
            ann["approvals"] = [
                {
                    "id": "APP-AIR-CW-001-A1-1",
                    "reviewer": dict(alice),
                    "status": "approved",
                    "decided_at": "2026-12-17T12:00:00Z",
                    "approved_in_version": "1.0",
                }
            ]
            ann["comments"] = [
                {
                    "id": "CMT-AIR-CW-001-A1-1",
                    "author": dict(alice),
                    "created_at": "2026-12-17T12:00:00Z",
                    "text": "Alice ann note",
                }
            ]

            model["code_walkthroughs"].append(
                {
                    "id": "AIR-CW-002",
                    "title": "Superseded walkthrough",
                    "mode": "function_overview",
                    "expansion_request_id": "AIR-EXP-004",
                    "summary": "Superseded walkthrough for UI lock test.",
                    "targets": [
                        {
                            "path": "src/mm/fault.c",
                            "symbol": "page_fault_handler",
                            "lines": "10-45",
                            "kind": "function",
                        }
                    ],
                    "options": [
                        {
                            "id": "opt_old",
                            "label": "Old option",
                            "summary": "Old summary.",
                            "advantages": ["A"],
                            "disadvantages": ["B"],
                            "consequences": "C.",
                        }
                    ],
                    "lifecycle": {
                        "review_status": "superseded",
                        "approval_status": "superseded",
                        "approved_in_version": None,
                    },
                    "approvals": [],
                    "comments": [],
                }
            )

            review_path.write_text(dump_yaml(model), encoding="utf-8")
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name=alice["name"],
                reviewer_email=alice["email"],
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent

            script = (
                _MOCK_DOM_HARNESS
                + r"""
                // 1. Toggling #reviewer-name blank/valid re-renders main view
                docObj.querySelector('[data-decision-id="ARCH-001"]').click();
                const validBefore = {
                  unappDisabled: elements["btn-unapprove-dec"].disabled,
                  delCount: elements["main-content"].querySelectorAll(
                    "[data-del-dec-cmt]"
                  ).length,
                };
                elements["reviewer-name"].value = "";
                elements["reviewer-name"].dispatch("input");
                const afterBlankName = {
                  unappDisabled: elements["btn-unapprove-dec"].disabled,
                  clearBtnDisabled: elements["btn-clear-my-review"].disabled,
                  delCount: elements["main-content"].querySelectorAll(
                    "[data-del-dec-cmt]"
                  ).length,
                };
                elements["reviewer-name"].value = "Alice Reviewer";
                elements["reviewer-name"].dispatch("input");
                const afterRestoreName = {
                  unappDisabled: elements["btn-unapprove-dec"].disabled,
                  clearBtnDisabled: elements["btn-clear-my-review"].disabled,
                  delCount: elements["main-content"].querySelectorAll(
                    "[data-del-dec-cmt]"
                  ).length,
                };

                // 2. Click [data-ann-reset] directly on AIR-CW-001 annotation
                docObj.querySelector('[data-view="walkthroughs"]').click();
                elements["main-content"]
                  .querySelector('[data-ann-reset="AIR-CW-001"]')
                  .click();

                // Check superseded walkthrough AIR-CW-002 locks option radios
                const supCwCard = elements["walkthrough-card-AIR-CW-002"];
                const supCwLocks = {
                  radioDisabled:
                    supCwCard.querySelector('input[type="radio"]').disabled,
                  approveDisabled:
                    supCwCard.querySelector("[data-cw-approve]").disabled,
                  resetDisabled:
                    supCwCard.querySelector("[data-cw-reset]").disabled,
                };

                // 3. Open superseded decision dec2 -> radios & comment locked
                docObj.querySelector(
                  '[data-decision-id="' + input.supDecId + '"]'
                ).click();
                const supDecLocks = {
                  radioDisabled: elements["main-content"].querySelector(
                    'input[name="dec-option"]'
                  ).disabled,
                  cmtDisabled: elements["dec-comment-text"].disabled,
                  cmtBtnDisabled: elements["comment-form"].querySelector(
                    "button"
                  ).disabled,
                  resetDisabled: elements["btn-reset-dec"].disabled,
                };

                const draft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );
                console.log(JSON.stringify({
                  validBefore,
                  afterBlankName,
                  afterRestoreName,
                  supCwLocks,
                  supDecLocks,
                  exportedYaml: draft.yaml,
                }));
                """
            )
            res = _run_node(
                script,
                {
                    "indexHtmlPath": str(index_path),
                    "reviewDataJsPath": str(out_dir / "review-data.js"),
                    "supDecId": dec2["id"],
                },
            )

            self.assertEqual(
                res["validBefore"], {"unappDisabled": False, "delCount": 1}
            )
            self.assertEqual(
                res["afterBlankName"],
                {
                    "unappDisabled": True,
                    "clearBtnDisabled": True,
                    "delCount": 0,
                },
            )
            self.assertEqual(
                res["afterRestoreName"],
                {
                    "unappDisabled": False,
                    "clearBtnDisabled": False,
                    "delCount": 1,
                },
            )
            self.assertEqual(
                res["supCwLocks"],
                {
                    "radioDisabled": True,
                    "approveDisabled": True,
                    "resetDisabled": True,
                },
            )
            self.assertEqual(
                res["supDecLocks"],
                {
                    "radioDisabled": True,
                    "cmtDisabled": True,
                    "cmtBtnDisabled": True,
                    "resetDisabled": True,
                },
            )

            doc = yaml.safe_load(res["exportedYaml"])
            self.assertEqual(validate_review_data(doc, repo=repo), [])
            ann_after = doc["code_walkthroughs"][0]["annotations"][0]
            self.assertEqual(ann_after["approval_status"], "pending")
            self.assertEqual(ann_after["approvals"], [])
            self.assertEqual(ann_after["comments"], [])


if __name__ == "__main__":
    unittest.main()
