##
# @file     test_validate_review.py
# @brief    Unit tests for AIR Review YAML schema and semantic validator
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit tests for `scripts/validate_review.py`."""

# need:: VER_SCHEMA_0002

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_review import (
    compute_content_sha256,
    main,
    validate_review_data,
)

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


class ValidateReviewTests(unittest.TestCase):
    """Tests for AIR Review YAML JSON Schema and integrity validation."""

    def test_sample_review_is_valid(self) -> None:
        data = _load_sample()
        self.assertEqual(validate_review_data(data), [])

    def test_cli_validates_and_prints_sha256(self) -> None:
        self.assertEqual(main([str(SAMPLE_PATH), "--json"]), 0)
        self.assertEqual(main([str(SAMPLE_PATH), "--print-sha256"]), 0)

    def test_missing_required_field_and_bad_schema_major_fail(self) -> None:
        data = _load_sample()
        del data["review_evolution"]
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "schema_error" for f in findings))

        data2 = _load_sample()
        data2["schema_version"] = "2.0.0"
        findings2 = validate_review_data(data2)
        self.assertTrue(any(f.code == "schema_error" for f in findings2))

    def test_strict_standardization_rejects_unlisted_keys(self) -> None:
        for mutator in (
            lambda d: d["project"].__setitem__("custom_field", "drift"),
            lambda d: d["domains"][0].__setitem__("extra_key", True),
            lambda d: d["decisions"][0].__setitem__("ad_hoc_owner", "alice"),
        ):
            data = _load_sample()
            mutator(data)
            findings = validate_review_data(data)
            self.assertTrue(any(f.code == "schema_error" for f in findings))

        # Explicit extensions container is permitted
        ext_data = _load_sample()
        ext_data["project"]["extensions"] = {"team": "platform"}
        ext_data["domains"][0]["extensions"] = {"criticality": "high"}
        ext_data["decisions"][0]["extensions"] = {"jira_key": "PLT-42"}
        self.assertEqual(validate_review_data(ext_data), [])

    def test_duplicate_decision_id_fails(self) -> None:
        data = _load_sample()
        data["decisions"].append(copy.deepcopy(data["decisions"][0]))
        findings = validate_review_data(data)
        self.assertTrue(
            any(f.code == "duplicate_decision_id" for f in findings)
        )

    def test_unknown_domain_and_section_fail(self) -> None:
        data = _load_sample()
        data["decisions"][0]["domain"] = "missing_domain"
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "unknown_domain" for f in findings))

        data2 = _load_sample()
        data2["decisions"][0]["section"] = "missing_section"
        findings2 = validate_review_data(data2)
        self.assertTrue(any(f.code == "unknown_section" for f in findings2))

    def test_unknown_option_and_fabricated_preselection_fail(self) -> None:
        data = _load_sample()
        data["decisions"][0]["current_implementation"]["option_id"] = "bad_opt"
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "unknown_option" for f in findings))

        data2 = _load_sample()
        data2["decisions"][0]["confidence"] = "unknown"
        findings2 = validate_review_data(data2)
        self.assertTrue(
            any(f.code == "fabricated_preselection" for f in findings2)
        )

    def test_verified_decision_without_evidence_fails(self) -> None:
        data = _load_sample()
        data["decisions"][0]["evidence"] = []
        findings = validate_review_data(data)
        self.assertTrue(
            any(
                f.code in {"schema_error", "missing_evidence"} for f in findings
            )
        )

    def test_decision_approval_traceability_rules(self) -> None:
        # Unanswered cannot be approved
        data = _load_sample()
        data["decisions"][0]["human_decision"]["disposition"] = "pending"
        data["decisions"][0]["lifecycle"]["approval_status"] = "approved"
        findings = validate_review_data(data)
        self.assertTrue(
            any(
                f.code in {"schema_error", "unanswered_approved"}
                for f in findings
            )
        )

        # Approved decision requires decided_by, decided_at, approved_in_version
        for field_setter in (
            lambda d: d["decisions"][0]["human_decision"].__setitem__(
                "decided_by", None
            ),
            lambda d: d["decisions"][0]["human_decision"].__setitem__(
                "decided_at", None
            ),
            lambda d: d["decisions"][0]["lifecycle"].__setitem__(
                "approved_in_version", None
            ),
        ):
            bad = _load_sample()
            field_setter(bad)
            res = validate_review_data(bad)
            self.assertTrue(any(f.code == "schema_error" for f in res))

        # accept_existing must match current_implementation.option_id
        mismatch = _load_sample()
        mismatch["decisions"][0]["human_decision"]["selected_option_id"] = (
            "opt_meson"
        )
        res_mis = validate_review_data(mismatch)
        self.assertTrue(
            any(f.code == "accept_existing_option_mismatch" for f in res_mis)
        )

    def test_change_to_option_and_custom_solution_requirements(self) -> None:
        data = _load_sample()
        data["decisions"][1]["human_decision"]["selected_option_id"] = None
        findings = validate_review_data(data)
        self.assertTrue(
            any(
                f.code in {"schema_error", "missing_selected_option"}
                for f in findings
            )
        )

        data2 = _load_sample()
        data2["decisions"][4]["human_decision"]["custom_solution"] = "   "
        findings2 = validate_review_data(data2)
        self.assertTrue(
            any(f.code == "missing_custom_solution" for f in findings2)
        )

    def test_self_reference_and_dangling_dependency_fail(self) -> None:
        data = _load_sample()
        data["decisions"][0]["relationships"]["depends_on"] = ["TECH-001"]
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "self_reference" for f in findings))

        data2 = _load_sample()
        data2["decisions"][0]["relationships"]["impacts"] = ["NOPE-999"]
        findings2 = validate_review_data(data2)
        self.assertTrue(
            any(f.code == "unknown_decision_ref" for f in findings2)
        )

    def test_superseded_decision_requires_valid_successor(self) -> None:
        data = _load_sample()
        data["decisions"][0]["lifecycle"]["review_status"] = "superseded"
        data["decisions"][0]["lifecycle"]["approval_status"] = "superseded"
        data["decisions"][0]["lifecycle"]["superseded_by"] = None
        findings = validate_review_data(data)
        self.assertTrue(
            any(
                f.code in {"schema_error", "missing_successor"}
                for f in findings
            )
        )

    def test_sealed_approved_review_passes_and_unsealed_fails(self) -> None:
        # Unsealed approved review fails schema
        bad = _load_sample()
        bad["review"]["status"] = "approved"
        findings = validate_review_data(bad)
        self.assertTrue(any(f.code == "schema_error" for f in findings))

        # Properly sealed approved review passes
        good = _load_sample()
        good["review"]["status"] = "approved"
        good["review"]["approval"] = {
            "approved_by": "Project Owner",
            "approved_at": "2026-12-13T11:30:00Z",
            "approved_version": "1.0",
            "approval_note": "Approved for phased refactoring.",
        }
        good["review_evolution"]["status"] = "completed"
        good["review_evolution"]["expansion_requests"][0]["processing"][
            "status"
        ] = "resolved"
        good["refactoring_handover"]["ready_for_handover"] = True
        good["refactoring_handover"]["approved_at"] = "2026-12-13T11:30:00Z"
        good["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            good
        )
        self.assertEqual(validate_review_data(good), [])

        # Mismatched approved_version fails
        wrong_ver = copy.deepcopy(good)
        wrong_ver["review"]["approval"]["approved_version"] = "0.9"
        wrong_ver["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(wrong_ver)
        )
        res_ver = validate_review_data(wrong_ver)
        self.assertTrue(
            any(f.code == "approved_version_mismatch" for f in res_ver)
        )

    def test_frozen_review_requires_seal_and_timestamp(self) -> None:
        bad = _load_sample()
        bad["review"]["status"] = "frozen"
        bad["review_evolution"]["status"] = "idle"
        findings = validate_review_data(bad)
        self.assertTrue(
            any(
                f.code in {"schema_error", "freeze_state_mismatch"}
                for f in findings
            )
        )

        good = _load_sample()
        good["review"]["status"] = "frozen"
        good["review_evolution"]["status"] = "frozen"
        good["review_evolution"]["frozen_at"] = "2026-12-13T10:35:00Z"
        good["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            good
        )
        self.assertEqual(validate_review_data(good), [])

    def test_version_history_order_and_references(self) -> None:
        data = _load_sample()
        data["decisions"][0]["lifecycle"]["approved_in_version"] = "9.9"
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "unknown_version_ref" for f in findings))

        data2 = _load_sample()
        data2["version_history"].append(
            {
                "version": "1.0",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Duplicate entry.",
            }
        )
        findings2 = validate_review_data(data2)
        self.assertTrue(
            any(f.code == "duplicate_version_history" for f in findings2)
        )

    def test_integrity_sha256_validation(self) -> None:
        data = _load_sample()
        data["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            data
        )
        self.assertEqual(validate_review_data(data), [])

        data["project"]["summary"] = "Tampered summary."
        findings = validate_review_data(data)
        self.assertTrue(
            any(f.code == "integrity_hash_mismatch" for f in findings)
        )

    def test_transition_checks_version_ids_and_preserved_answers(self) -> None:
        prev = _load_sample()
        curr = _load_sample()
        curr["review"]["version"] = "1.1"
        curr["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Expanded concurrency examination.",
            }
        )
        self.assertEqual(validate_review_data(curr, previous_data=prev), [])

        same_ver = copy.deepcopy(prev)
        findings_ver = validate_review_data(same_ver, previous_data=prev)
        self.assertTrue(
            any(f.code == "version_not_incremented" for f in findings_ver)
        )

        altered = copy.deepcopy(curr)
        altered["decisions"][0]["human_decision"]["free_text"] = "Overwritten"
        findings_ans = validate_review_data(altered, previous_data=prev)
        self.assertTrue(
            any(f.code == "answer_not_preserved" for f in findings_ans)
        )

        dropped = copy.deepcopy(curr)
        dropped["decisions"] = [
            d for d in dropped["decisions"] if d["id"] != "DATA-001"
        ]
        findings_drop = validate_review_data(dropped, previous_data=prev)
        self.assertTrue(
            any(f.code == "dropped_decision_id" for f in findings_drop)
        )

    def test_strict_completion_flags_unresolved_decisions(self) -> None:
        data = _load_sample()
        findings = validate_review_data(data, strict_completion=True)
        self.assertTrue(any(f.code == "incomplete_decision" for f in findings))


if __name__ == "__main__":
    unittest.main()
