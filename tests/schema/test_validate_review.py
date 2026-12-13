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

    def test_cli_validates_sample_review(self) -> None:
        self.assertEqual(main([str(SAMPLE_PATH), "--json"]), 0)

    def test_missing_required_top_level_field_fails_schema(self) -> None:
        data = _load_sample()
        del data["review_evolution"]
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "schema_error" for f in findings))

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
        self.assertTrue(any(f.code == "missing_evidence" for f in findings))

    def test_unanswered_decision_cannot_be_approved(self) -> None:
        data = _load_sample()
        data["decisions"][0]["human_decision"]["disposition"] = "pending"
        data["decisions"][0]["lifecycle"]["approval_status"] = "approved"
        findings = validate_review_data(data)
        self.assertTrue(any(f.code == "unanswered_approved" for f in findings))

    def test_change_to_option_and_custom_solution_requirements(self) -> None:
        data = _load_sample()
        data["decisions"][1]["human_decision"]["selected_option_id"] = None
        findings = validate_review_data(data)
        self.assertTrue(
            any(f.code == "missing_selected_option" for f in findings)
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
        self.assertTrue(any(f.code == "missing_successor" for f in findings))

    def test_freeze_and_handover_consistency_rules(self) -> None:
        data = _load_sample()
        data["review"]["status"] = "frozen"
        data["review_evolution"]["status"] = "idle"
        findings = validate_review_data(data)
        self.assertTrue(
            any(f.code == "freeze_state_mismatch" for f in findings)
        )

        data2 = _load_sample()
        data2["review"]["status"] = "approved"
        findings2 = validate_review_data(data2)
        self.assertTrue(
            any(f.code == "unresolved_expansions" for f in findings2)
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

        # Same version fails transition check
        same_ver = copy.deepcopy(prev)
        findings_ver = validate_review_data(same_ver, previous_data=prev)
        self.assertTrue(
            any(f.code == "version_not_incremented" for f in findings_ver)
        )

        # Silently altering an existing human decision fails
        altered = copy.deepcopy(curr)
        altered["decisions"][0]["human_decision"]["free_text"] = "Overwritten"
        findings_ans = validate_review_data(altered, previous_data=prev)
        self.assertTrue(
            any(f.code == "answer_not_preserved" for f in findings_ans)
        )

        # Dropping a previous decision ID fails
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
