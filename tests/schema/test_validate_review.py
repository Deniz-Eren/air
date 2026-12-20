##
# @file     test_validate_review.py
# @brief    Unit tests for AIR Review YAML schema and semantic validator
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit tests for `scripts/validate_review.py`."""

# need:: VER_SCHEMA_0002 VER_SCHEMA_0005 VER_EVOLUTION_0002

from __future__ import annotations

import copy
import datetime
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_review import (
    _check_all_datetimes,
    _check_artifact_scope,
    _check_human_decision,
    _check_line_range,
    _check_symbol_field,
    compute_content_sha256,
    main,
    validate_review_data,
)

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _make_approved_review() -> dict[str, Any]:
    good = _load_sample()
    good["review"]["status"] = "approved"
    good["review"]["approvals"] = [
        {
            "reviewer": {
                "name": "Project Owner",
                "email": "owner@example.com",
            },
            "approved_at": "2026-12-13T11:30:00Z",
            "approved_version": "1.0",
            "approval_note": "Approved for phased refactoring.",
        }
    ]
    good["review_evolution"]["status"] = "completed"
    good["review_evolution"]["expansion_requests"][0]["processing"][
        "status"
    ] = "resolved"
    good["review_evolution"]["expansion_requests"][0]["processing"][
        "resolved_in_version"
    ] = "1.0"
    good["refactoring_handover"]["ready_for_handover"] = True
    good["refactoring_handover"]["approved_at"] = "2026-12-13T11:30:00Z"
    good["review"]["integrity"]["content_sha256"] = compute_content_sha256(good)
    return good


class ValidateReviewTests(unittest.TestCase):
    """Falsifiable tests for AIR Review YAML schema and semantic rules."""

    def test_sample_review_is_valid(self) -> None:
        self.assertEqual(validate_review_data(_load_sample()), [])

    def test_cli_json_print_sha256_and_exit_codes(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main([str(SAMPLE_PATH), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["valid"])
        self.assertEqual(payload["findings"], [])

        sha_out = io.StringIO()
        with redirect_stdout(sha_out):
            rc_sha = main([str(SAMPLE_PATH), "--print-sha256"])
        self.assertEqual(rc_sha, 0)
        self.assertEqual(
            sha_out.getvalue().strip(), compute_content_sha256(_load_sample())
        )

        with tempfile.TemporaryDirectory() as tmp:
            bad_yaml = Path(tmp) / "invalid.yaml"
            bad_data = _load_sample()
            bad_data["decisions"][0]["domain"] = "missing"
            bad_yaml.write_text(yaml.safe_dump(bad_data), encoding="utf-8")
            err_out = io.StringIO()
            with redirect_stdout(err_out):
                rc1 = main([str(bad_yaml), "--json"])
            self.assertEqual(rc1, 1)
            rep = json.loads(err_out.getvalue())
            self.assertFalse(rep["valid"])
            self.assertEqual(rep["findings"][0]["code"], "unknown_domain")

            missing_err = io.StringIO()
            with redirect_stderr(missing_err):
                rc2 = main([str(Path(tmp) / "does-not-exist.yaml")])
            self.assertEqual(rc2, 2)
            self.assertIn("error:", missing_err.getvalue())

            # Syntactically broken YAML returns exit code 2
            broken_yaml = Path(tmp) / "broken.yaml"
            broken_yaml.write_text("review: [unclosed\n", encoding="utf-8")
            broken_err = io.StringIO()
            with redirect_stderr(broken_err):
                rc_broken = main([str(broken_yaml)])
            self.assertEqual(rc_broken, 2)
            self.assertIn("error:", broken_err.getvalue())
            self.assertIn("parsing", broken_err.getvalue())

            unquoted = Path(tmp) / "unquoted.yaml"
            unquoted.write_text(
                SAMPLE_PATH.read_text(encoding="utf-8").replace(
                    '"2026-12-13T09:00:00Z"', "2026-12-13T09:00:00Z", 1
                ),
                encoding="utf-8",
            )
            uq_err = io.StringIO()
            with redirect_stderr(uq_err):
                rc_uq_sha = main([str(unquoted), "--print-sha256"])
            self.assertEqual(rc_uq_sha, 2)

            uq_out = io.StringIO()
            with redirect_stdout(uq_out):
                rc_uq_val = main([str(unquoted), "--json"])
            self.assertEqual(rc_uq_val, 1)
            self.assertEqual(
                json.loads(uq_out.getvalue())["findings"][0]["code"],
                "schema_error",
            )

            # Plain-text stdout for valid and invalid YAML
            plain_ok = io.StringIO()
            with redirect_stdout(plain_ok):
                self.assertEqual(main([str(SAMPLE_PATH)]), 0)
            self.assertIn("VALID:", plain_ok.getvalue())

            plain_bad = io.StringIO()
            with redirect_stdout(plain_bad):
                self.assertEqual(main([str(bad_yaml)]), 1)
            self.assertIn("[unknown_domain]", plain_bad.getvalue())

            # Non-mapping YAML with --print-sha256 returns exit code 2
            list_yaml = Path(tmp) / "list.yaml"
            list_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
            list_err = io.StringIO()
            with redirect_stderr(list_err):
                self.assertEqual(main([str(list_yaml), "--print-sha256"]), 2)
            self.assertIn("mapping", list_err.getvalue())

            # CLI --strict-completion returns exit code 1 on sample
            sc_out = io.StringIO()
            with redirect_stdout(sc_out):
                self.assertEqual(
                    main([str(SAMPLE_PATH), "--strict-completion"]), 1
                )
            self.assertIn("[incomplete_decision]", sc_out.getvalue())

            # CLI --previous succeeds on valid v1.1 and fails on same version
            v11 = Path(tmp) / "v11.yaml"
            v11_data = _load_sample()
            v11_data["review"]["version"] = "1.1"
            v11_data["version_history"].append(
                {
                    "version": "1.1",
                    "timestamp": "2026-12-13T11:00:00Z",
                    "summary": "Expansion.",
                }
            )
            v11.write_text(yaml.safe_dump(v11_data), encoding="utf-8")
            prev_ok = io.StringIO()
            with redirect_stdout(prev_ok):
                self.assertEqual(
                    main([str(v11), "--previous", str(SAMPLE_PATH)]), 0
                )
            self.assertIn("VALID:", prev_ok.getvalue())

            prev_bad = io.StringIO()
            with redirect_stdout(prev_bad):
                self.assertEqual(
                    main([str(SAMPLE_PATH), "--previous", str(SAMPLE_PATH)]), 1
                )
            self.assertIn("[version_not_incremented]", prev_bad.getvalue())

            # CLI --schema valid path returns 0; missing path returns 2
            schema_file = ROOT / "assets" / "schemas" / "air-review.schema.json"
            sch_ok = io.StringIO()
            with redirect_stdout(sch_ok):
                self.assertEqual(
                    main([str(SAMPLE_PATH), "--schema", str(schema_file)]), 0
                )
            self.assertIn("VALID:", sch_ok.getvalue())

            sch_err = io.StringIO()
            with redirect_stderr(sch_err):
                self.assertEqual(
                    main(
                        [
                            str(SAMPLE_PATH),
                            "--schema",
                            str(Path(tmp) / "missing-schema.json"),
                        ]
                    ),
                    2,
                )
            self.assertIn("error:", sch_err.getvalue())

    def test_invalid_iso_datetime_rejected_by_schema_and_semantic_check(
        self,
    ) -> None:
        data = _load_sample()
        data["decisions"][0]["human_decision"]["approvals"][0]["decided_at"] = (
            "not-a-date"
        )
        findings = validate_review_data(data)
        self.assertTrue(findings)
        self.assertTrue(all(f.code == "schema_error" for f in findings))
        self.assertTrue(any("not-a-date" in f.message for f in findings))

        sem_findings: list[Any] = []
        _check_all_datetimes(data, sem_findings)
        self.assertEqual([f.code for f in sem_findings], ["invalid_datetime"])

    def test_missing_required_field_and_bad_schema_major_fail(self) -> None:
        data = _load_sample()
        del data["review_evolution"]
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(data))
        )

        data2 = _load_sample()
        data2["schema_version"] = "2.0.0"
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(data2))
        )

    def test_strict_standardization_rejects_unlisted_keys(self) -> None:
        for mutator in (
            lambda d: d.__setitem__("unlisted_root_key", "drift"),
            lambda d: d["project"].__setitem__("custom_field", "drift"),
            lambda d: d["domains"][0].__setitem__("extra_key", True),
            lambda d: d["decisions"][0].__setitem__("ad_hoc_owner", "alice"),
        ):
            data = _load_sample()
            mutator(data)
            self.assertTrue(
                any(
                    f.code == "schema_error" for f in validate_review_data(data)
                )
            )

        ext_data = _load_sample()
        ext_data["extensions"] = {"org": "acme"}
        ext_data["project"]["extensions"] = {"team": "platform"}
        ext_data["domains"][0]["extensions"] = {"criticality": "high"}
        ext_data["decisions"][0]["extensions"] = {"jira_key": "PLT-42"}
        self.assertEqual(validate_review_data(ext_data), [])

    def test_duplicate_identifiers_across_all_collections_fail(self) -> None:
        d_dom = _load_sample()
        d_dom["domains"].append(copy.deepcopy(d_dom["domains"][0]))
        self.assertIn(
            "duplicate_domain_id",
            {f.code for f in validate_review_data(d_dom)},
        )

        d_sec = _load_sample()
        d_sec["domains"][0]["sections"].append(
            copy.deepcopy(d_sec["domains"][0]["sections"][0])
        )
        self.assertIn(
            "duplicate_section_id",
            {f.code for f in validate_review_data(d_sec)},
        )

        d_kc = _load_sample()
        d_kc["domains"][0]["knowledge_checks"].append(
            copy.deepcopy(d_kc["domains"][0]["knowledge_checks"][0])
        )
        self.assertIn(
            "duplicate_knowledge_check_id",
            {f.code for f in validate_review_data(d_kc)},
        )

        d_dec = _load_sample()
        d_dec["decisions"].append(copy.deepcopy(d_dec["decisions"][0]))
        self.assertIn(
            "duplicate_decision_id",
            {f.code for f in validate_review_data(d_dec)},
        )

        d_opt = _load_sample()
        d_opt["decisions"][0]["options"].append(
            copy.deepcopy(d_opt["decisions"][0]["options"][0])
        )
        self.assertIn(
            "duplicate_option_id",
            {f.code for f in validate_review_data(d_opt)},
        )

        d_diag = _load_sample()
        d_diag["decisions"][1]["diagrams"].append(
            copy.deepcopy(d_diag["project"]["diagrams"][0])
        )
        self.assertIn(
            "duplicate_diagram_id",
            {f.code for f in validate_review_data(d_diag)},
        )

        # Duplicate diagram ID within project.diagrams
        d_pdiag = _load_sample()
        d_pdiag["project"]["diagrams"].append(
            copy.deepcopy(d_pdiag["project"]["diagrams"][0])
        )
        self.assertIn(
            "duplicate_diagram_id",
            {f.code for f in validate_review_data(d_pdiag)},
        )

        d_unc = _load_sample()
        d_unc["uncertainty_register"].append(
            copy.deepcopy(d_unc["uncertainty_register"][0])
        )
        self.assertIn(
            "duplicate_uncertainty_id",
            {f.code for f in validate_review_data(d_unc)},
        )

        d_exp = _load_sample()
        d_exp["review_evolution"]["expansion_requests"].append(
            copy.deepcopy(d_exp["review_evolution"]["expansion_requests"][0])
        )
        self.assertIn(
            "duplicate_expansion_id",
            {f.code for f in validate_review_data(d_exp)},
        )

    def test_domain_section_and_inapplicable_domain_rules(self) -> None:
        data = _load_sample()
        data["decisions"][0]["domain"] = "missing_domain"
        self.assertIn(
            "unknown_domain", {f.code for f in validate_review_data(data)}
        )

        data2 = _load_sample()
        data2["decisions"][0]["section"] = "missing_section"
        self.assertIn(
            "unknown_section", {f.code for f in validate_review_data(data2)}
        )

        data3 = _load_sample()
        data3["domains"][3]["sections"] = [
            {"id": "board", "title": "Board", "description": "HW."}
        ]
        data3["decisions"][0]["domain"] = "embedded_hardware"
        data3["decisions"][0]["section"] = "board"
        self.assertIn(
            "inapplicable_domain", {f.code for f in validate_review_data(data3)}
        )

        # Inapplicable domain requires non-blank not_applicable_reason
        na_null = _load_sample()
        na_null["domains"][3]["not_applicable_reason"] = None
        self.assertEqual(
            [f.code for f in validate_review_data(na_null)], ["schema_error"]
        )

        na_ws = _load_sample()
        na_ws["domains"][3]["not_applicable_reason"] = "   "
        self.assertIn(
            "missing_not_applicable_reason",
            {f.code for f in validate_review_data(na_ws)},
        )

        # Applicable domain requires at least one section
        empty_sec = _load_sample()
        empty_sec["domains"][0]["sections"] = []
        self.assertEqual(
            [f.code for f in validate_review_data(empty_sec)], ["schema_error"]
        )

    def test_domain_category_segregation_and_backward_compatibility(
        self,
    ) -> None:
        # Omitted category stays valid for backward compatibility.
        omitted = _load_sample()
        for dom in omitted["domains"]:
            dom.pop("category", None)
        self.assertEqual(validate_review_data(omitted), [])

        # Explicit project_content, project_integration, and project_scaffolding
        # values are valid.
        categorized = _load_sample()
        categorized["domains"][0]["category"] = "project_content"
        categorized["domains"][1]["category"] = "project_integration"
        categorized["domains"][2]["category"] = "project_scaffolding"
        self.assertEqual(validate_review_data(categorized), [])

        # Unknown or null category values are rejected by schema.
        for bad_val in ("unknown_category", "", None):
            bad = _load_sample()
            bad["domains"][0]["category"] = bad_val
            findings = validate_review_data(bad)
            self.assertTrue(findings)
            self.assertTrue(all(f.code == "schema_error" for f in findings))

    def test_artifact_scope_for_local_and_system_skills(self) -> None:
        # Embedded local skill (modifiable locally) is valid.
        local = _load_sample()
        local["decisions"][0]["artifact_scope"] = {
            "ownership": "project_local",
            "modifiable_locally": True,
            "skill_name": "git",
            "skill_version": "0.1.0",
            "installed_path": "docs/skills/git/SKILL.md",
        }
        self.assertEqual(validate_review_data(local), [])

        # Read-only system skill in .agents/skills/ with upstream producer.
        sys_skill = _load_sample()
        sys_skill["decisions"][0]["artifact_scope"] = {
            "ownership": "system_skill",
            "modifiable_locally": False,
            "skill_name": "agent-scaffolding",
            "skill_version": "0.4.0",
            "installed_path": ".agents/skills/agent-scaffolding/SKILL.md",
            "upstream_producer": "https://example.org/agent-scaffolding",
            "upstream_communication_note": "Send choices after v1.0 approval.",
        }
        self.assertEqual(validate_review_data(sys_skill), [])

        # External read-only artifact with upstream producer is valid.
        ext = _load_sample()
        ext["decisions"][0]["artifact_scope"] = {
            "ownership": "external_readonly",
            "modifiable_locally": False,
            "upstream_producer": "platform-team",
        }
        self.assertEqual(validate_review_data(ext), [])

        # system_skill cannot set modifiable_locally: true.
        bad_sys_mod = copy.deepcopy(sys_skill)
        bad_sys_mod["decisions"][0]["artifact_scope"]["modifiable_locally"] = (
            True
        )
        findings = validate_review_data(bad_sys_mod)
        self.assertTrue(findings)
        self.assertTrue(all(f.code == "schema_error" for f in findings))
        sem_mod: list[Any] = []
        _check_artifact_scope(bad_sys_mod["decisions"][0], "d[0]", sem_mod)
        self.assertEqual([f.code for f in sem_mod], ["artifact_scope_mismatch"])

        # project_local cannot set modifiable_locally: false.
        bad_loc_mod = copy.deepcopy(local)
        bad_loc_mod["decisions"][0]["artifact_scope"]["modifiable_locally"] = (
            False
        )
        findings_loc = validate_review_data(bad_loc_mod)
        self.assertTrue(findings_loc)
        self.assertTrue(all(f.code == "schema_error" for f in findings_loc))
        sem_loc: list[Any] = []
        _check_artifact_scope(bad_loc_mod["decisions"][0], "d[0]", sem_loc)
        self.assertEqual([f.code for f in sem_loc], ["artifact_scope_mismatch"])

        # system_skill missing required provenance fields fails schema.
        for req_key in ("skill_name", "installed_path", "upstream_producer"):
            missing = copy.deepcopy(sys_skill)
            del missing["decisions"][0]["artifact_scope"][req_key]
            m_findings = validate_review_data(missing)
            self.assertTrue(m_findings)
            self.assertTrue(all(f.code == "schema_error" for f in m_findings))

            ws = copy.deepcopy(sys_skill)
            ws["decisions"][0]["artifact_scope"][req_key] = "   "
            self.assertIn(
                "blank_artifact_scope_field",
                {f.code for f in validate_review_data(ws)},
            )

        # external_readonly requires modifiable_locally: false and producer.
        bad_ext = copy.deepcopy(ext)
        del bad_ext["decisions"][0]["artifact_scope"]["upstream_producer"]
        ext_findings = validate_review_data(bad_ext)
        self.assertTrue(ext_findings)
        self.assertTrue(all(f.code == "schema_error" for f in ext_findings))

        bad_ext_mod = copy.deepcopy(ext)
        bad_ext_mod["decisions"][0]["artifact_scope"]["modifiable_locally"] = (
            True
        )
        ext_mod_findings = validate_review_data(bad_ext_mod)
        self.assertTrue(ext_mod_findings)
        self.assertTrue(all(f.code == "schema_error" for f in ext_mod_findings))
        sem_ext: list[Any] = []
        _check_artifact_scope(bad_ext_mod["decisions"][0], "d[0]", sem_ext)
        self.assertEqual([f.code for f in sem_ext], ["artifact_scope_mismatch"])

        bad_ext_ws = copy.deepcopy(ext)
        bad_ext_ws["decisions"][0]["artifact_scope"]["upstream_producer"] = (
            "   "
        )
        self.assertIn(
            "blank_artifact_scope_field",
            {f.code for f in validate_review_data(bad_ext_ws)},
        )

        # Unlisted keys inside artifact_scope fail strict schema.
        drift = copy.deepcopy(sys_skill)
        drift["decisions"][0]["artifact_scope"]["unexpected"] = "nope"
        drift_findings = validate_review_data(drift)
        self.assertTrue(drift_findings)
        self.assertTrue(all(f.code == "schema_error" for f in drift_findings))

    def test_option_preselection_and_spans_multiple_rules(self) -> None:
        for setter in (
            lambda d: d["decisions"][0]["current_implementation"].__setitem__(
                "option_id", "bad_opt"
            ),
            lambda d: d["decisions"][0]["recommendation"].__setitem__(
                "option_id", "bad_opt"
            ),
            lambda d: d["decisions"][0]["human_decision"].__setitem__(
                "selected_option_id", "bad_opt"
            ),
        ):
            data = _load_sample()
            setter(data)
            self.assertIn(
                "unknown_option", {f.code for f in validate_review_data(data)}
            )

        data_u = _load_sample()
        data_u["decisions"][0]["confidence"] = "unknown"
        self.assertIn(
            "fabricated_preselection",
            {f.code for f in validate_review_data(data_u)},
        )

        data_m = _load_sample()
        data_m["decisions"][0]["current_implementation"]["spans_multiple"] = (
            True
        )
        self.assertIn(
            "spans_multiple_preselection",
            {f.code for f in validate_review_data(data_m)},
        )

    def test_verified_decision_without_evidence_fails_schema(self) -> None:
        for conf in ("verified", "documented"):
            data = _load_sample()
            data["decisions"][0]["confidence"] = conf
            data["decisions"][0]["evidence"] = []
            self.assertEqual(
                [f.code for f in validate_review_data(data)], ["schema_error"]
            )

    def test_decision_approval_traceability_and_whitespace_rules(self) -> None:
        data = _load_sample()
        data["decisions"][0]["human_decision"]["disposition"] = "pending"
        data["decisions"][0]["lifecycle"]["approval_status"] = "approved"
        self.assertEqual(
            [f.code for f in validate_review_data(data)], ["schema_error"]
        )
        sem_unapp: list[Any] = []
        opt_ids = {o["id"] for o in data["decisions"][0]["options"]}
        _check_human_decision(
            data["decisions"][0], "decisions[0]", opt_ids, sem_unapp
        )
        self.assertIn("unapprovable_disposition", {f.code for f in sem_unapp})

        for setter in (
            lambda d: d["decisions"][0]["human_decision"].__setitem__(
                "approvals", []
            ),
            lambda d: d["decisions"][0]["human_decision"]["approvals"][0][
                "reviewer"
            ].__setitem__("email", "not-an-email"),
            lambda d: d["decisions"][0]["human_decision"]["approvals"][
                0
            ].__setitem__("decided_at", None),
            lambda d: d["decisions"][0]["lifecycle"].__setitem__(
                "approved_in_version", None
            ),
        ):
            bad = _load_sample()
            setter(bad)
            self.assertEqual(
                [f.code for f in validate_review_data(bad)], ["schema_error"]
            )

        ws = _load_sample()
        ws["decisions"][0]["human_decision"]["approvals"][0]["reviewer"][
            "name"
        ] = "   "
        self.assertIn(
            "blank_actor_name", {f.code for f in validate_review_data(ws)}
        )

        # Duplicate approval ID and duplicate/blank comment checks
        dup_app = _load_sample()
        dup_app["decisions"][0]["human_decision"]["approvals"].append(
            copy.deepcopy(
                dup_app["decisions"][0]["human_decision"]["approvals"][0]
            )
        )
        self.assertIn(
            "duplicate_approval_id",
            {f.code for f in validate_review_data(dup_app)},
        )

        dup_cmt = _load_sample()
        dup_cmt["decisions"][0]["human_decision"]["comments"].append(
            copy.deepcopy(
                dup_cmt["decisions"][0]["human_decision"]["comments"][0]
            )
        )
        self.assertIn(
            "duplicate_comment_id",
            {f.code for f in validate_review_data(dup_cmt)},
        )

        blank_cmt = _load_sample()
        blank_cmt["decisions"][0]["human_decision"]["comments"][0]["text"] = (
            "   "
        )
        self.assertIn(
            "blank_comment_text",
            {f.code for f in validate_review_data(blank_cmt)},
        )

        # Approved decision with only pending approval entry fails
        miss_app = _load_sample()
        miss_app["decisions"][0]["human_decision"]["approvals"][0]["status"] = (
            "pending"
        )
        miss_app["decisions"][0]["human_decision"]["approvals"][0][
            "approved_in_version"
        ] = None
        self.assertIn(
            "missing_decision_approval",
            {f.code for f in validate_review_data(miss_app)},
        )

        # Pending decision containing an approved entry fails
        unexp_app = _load_sample()
        unexp_app["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        unexp_app["decisions"][0]["lifecycle"]["approved_in_version"] = None
        self.assertIn(
            "unexpected_decision_approval",
            {f.code for f in validate_review_data(unexp_app)},
        )

        # Approved decision requires review_status == 'reviewed'
        for bad_rev_status in (
            "unreviewed",
            "needs_investigation",
            "needs_reapproval",
        ):
            bad_rs = _load_sample()
            bad_rs["decisions"][0]["lifecycle"]["review_status"] = (
                bad_rev_status
            )
            self.assertEqual(
                [f.code for f in validate_review_data(bad_rs)], ["schema_error"]
            )

        unexp = _load_sample()
        unexp["decisions"][3]["lifecycle"]["approved_in_version"] = "1.0"
        self.assertIn(
            "unexpected_approved_in_version",
            {f.code for f in validate_review_data(unexp)},
        )

        mismatch = _load_sample()
        mismatch["decisions"][0]["human_decision"]["selected_option_id"] = (
            "opt_meson"
        )
        self.assertIn(
            "accept_existing_option_mismatch",
            {f.code for f in validate_review_data(mismatch)},
        )

        # accept_existing on spans_multiple (option_id: null) rejects non-null
        # selected_option_id
        span_mismatch = _load_sample()
        span_mismatch["decisions"][4]["human_decision"]["disposition"] = (
            "accept_existing"
        )
        span_mismatch["decisions"][4]["human_decision"][
            "selected_option_id"
        ] = "opt_expected"
        self.assertIn(
            "accept_existing_option_mismatch",
            {f.code for f in validate_review_data(span_mismatch)},
        )

        # Pending and requires_investigation cannot be reviewed or
        # deferred/rejected
        pend_rev = _load_sample()
        pend_rev["decisions"][2]["human_decision"]["disposition"] = "pending"
        pend_rev["decisions"][2]["lifecycle"]["review_status"] = "reviewed"
        self.assertIn(
            "pending_marked_reviewed",
            {f.code for f in validate_review_data(pend_rev)},
        )

        inv_rev = _load_sample()
        inv_rev["decisions"][2]["lifecycle"]["review_status"] = "reviewed"
        self.assertIn(
            "unresolved_marked_reviewed",
            {f.code for f in validate_review_data(inv_rev)},
        )

        for bad_app_st in ("deferred", "rejected"):
            pend_app = _load_sample()
            pend_app["decisions"][2]["human_decision"]["disposition"] = (
                "pending"
            )
            pend_app["decisions"][2]["lifecycle"]["approval_status"] = (
                bad_app_st
            )
            self.assertIn(
                "pending_approval_conflict",
                {f.code for f in validate_review_data(pend_app)},
            )

            inv_app = _load_sample()
            inv_app["decisions"][2]["lifecycle"]["approval_status"] = bad_app_st
            self.assertIn(
                "unresolved_approval_conflict",
                {f.code for f in validate_review_data(inv_app)},
            )

    def test_change_to_option_and_custom_solution_requirements(self) -> None:
        data = _load_sample()
        data["decisions"][1]["human_decision"]["selected_option_id"] = None
        self.assertEqual(
            [f.code for f in validate_review_data(data)], ["schema_error"]
        )

        data2 = _load_sample()
        data2["decisions"][4]["human_decision"]["custom_solution"] = "   "
        self.assertIn(
            "missing_custom_solution",
            {f.code for f in validate_review_data(data2)},
        )

    def test_decision_relationships_and_superseded_rules(self) -> None:
        data = _load_sample()
        data["decisions"][0]["relationships"]["depends_on"] = ["TECH-001"]
        self.assertIn(
            "self_reference", {f.code for f in validate_review_data(data)}
        )

        data2 = _load_sample()
        data2["decisions"][0]["relationships"]["impacts"] = ["NOPE-999"]
        self.assertIn(
            "unknown_decision_ref",
            {f.code for f in validate_review_data(data2)},
        )

        # Missing successor fails schema
        sup_none = _load_sample()
        sup_none["decisions"][0]["lifecycle"]["review_status"] = "superseded"
        sup_none["decisions"][0]["lifecycle"]["approval_status"] = "superseded"
        sup_none["decisions"][0]["lifecycle"]["superseded_by"] = None
        self.assertEqual(
            [f.code for f in validate_review_data(sup_none)], ["schema_error"]
        )

        # Contradictory superseded + approved fails schema
        sup_mix = _load_sample()
        sup_mix["decisions"][0]["lifecycle"]["review_status"] = "superseded"
        sup_mix["decisions"][0]["lifecycle"]["superseded_by"] = "ARCH-001"
        sup_mix_findings = validate_review_data(sup_mix)
        self.assertTrue(sup_mix_findings)
        self.assertTrue(all(f.code == "schema_error" for f in sup_mix_findings))

        # Independent superseded anyOf synchronization branches fail schema
        sup_rev_only = _load_sample()
        sup_rev_only["decisions"][0]["lifecycle"]["review_status"] = (
            "superseded"
        )
        sup_rev_only["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        sup_rev_only["decisions"][0]["lifecycle"]["approved_in_version"] = None
        sup_rev_only["decisions"][0]["lifecycle"]["superseded_by"] = "ARCH-001"
        self.assertEqual(
            [f.code for f in validate_review_data(sup_rev_only)],
            ["schema_error"],
        )

        sup_app_only = _load_sample()
        sup_app_only["decisions"][0]["lifecycle"]["review_status"] = "reviewed"
        sup_app_only["decisions"][0]["lifecycle"]["approval_status"] = (
            "superseded"
        )
        sup_app_only["decisions"][0]["lifecycle"]["approved_in_version"] = None
        sup_app_only["decisions"][0]["lifecycle"]["superseded_by"] = "ARCH-001"
        self.assertEqual(
            [f.code for f in validate_review_data(sup_app_only)],
            ["schema_error"],
        )

        # Self-supersede and unknown successor
        sup_self = _load_sample()
        sup_self["decisions"][0]["lifecycle"]["review_status"] = "superseded"
        sup_self["decisions"][0]["lifecycle"]["approval_status"] = "superseded"
        sup_self["decisions"][0]["lifecycle"]["approved_in_version"] = None
        sup_self["decisions"][0]["lifecycle"]["superseded_by"] = "TECH-001"
        self.assertIn(
            "self_reference", {f.code for f in validate_review_data(sup_self)}
        )

        sup_bad = copy.deepcopy(sup_self)
        sup_bad["decisions"][0]["lifecycle"]["superseded_by"] = "NOPE-999"
        self.assertIn(
            "unknown_decision_ref",
            {f.code for f in validate_review_data(sup_bad)},
        )

        # superseded_by set on non-superseded decision
        unexp_sup = _load_sample()
        unexp_sup["decisions"][0]["lifecycle"]["superseded_by"] = "ARCH-001"
        self.assertIn(
            "unexpected_successor",
            {f.code for f in validate_review_data(unexp_sup)},
        )

    def test_uncertainty_expansion_and_conformance_references(self) -> None:
        u_dom = _load_sample()
        u_dom["uncertainty_register"][0]["domain"] = "no_domain"
        self.assertIn(
            "unknown_domain", {f.code for f in validate_review_data(u_dom)}
        )

        u_dec = _load_sample()
        u_dec["uncertainty_register"][0]["related_decisions"] = ["NOPE-999"]
        self.assertIn(
            "unknown_decision_ref",
            {f.code for f in validate_review_data(u_dec)},
        )

        # Verified/documented uncertainty requires at least one evidence record
        for conf_val in ("verified", "documented"):
            u_ev = _load_sample()
            u_ev["uncertainty_register"][0]["confidence"] = conf_val
            u_ev["uncertainty_register"][0]["evidence_examined"] = []
            self.assertEqual(
                [f.code for f in validate_review_data(u_ev)], ["schema_error"]
            )

        e_dom = _load_sample()
        e_dom["review_evolution"]["expansion_requests"][0]["target"][
            "domain"
        ] = "no_domain"
        self.assertIn(
            "unknown_domain", {f.code for f in validate_review_data(e_dom)}
        )

        # add_domain permits a new domain name not yet in domains[]
        e_add = _load_sample()
        e_add["review_evolution"]["expansion_requests"][0]["type"] = (
            "add_domain"
        )
        e_add["review_evolution"]["expansion_requests"][0]["target"][
            "domain"
        ] = "new_custom_domain"
        e_add["review_evolution"]["expansion_requests"][0]["target"][
            "section"
        ] = None
        e_add["review_evolution"]["expansion_requests"][0]["target"][
            "question_id"
        ] = None
        self.assertEqual(validate_review_data(e_add), [])

        e_sec = _load_sample()
        e_sec["review_evolution"]["expansion_requests"][0]["target"][
            "section"
        ] = "no_section"
        self.assertIn(
            "unknown_section", {f.code for f in validate_review_data(e_sec)}
        )

        # Target section without target domain fails
        e_sec_nodom = _load_sample()
        e_sec_nodom["review_evolution"]["expansion_requests"][0]["target"][
            "domain"
        ] = None
        e_sec_nodom["review_evolution"]["expansion_requests"][0]["target"][
            "section"
        ] = "build_system"
        self.assertIn(
            "section_without_domain",
            {f.code for f in validate_review_data(e_sec_nodom)},
        )

        # add_section permits a new section ID inside an existing domain
        e_add_sec = _load_sample()
        e_add_sec["review_evolution"]["expansion_requests"][0]["type"] = (
            "add_section"
        )
        e_add_sec["review_evolution"]["expansion_requests"][0]["target"][
            "section"
        ] = "new_memory_section"
        e_add_sec["review_evolution"]["expansion_requests"][0]["target"][
            "question_id"
        ] = None
        self.assertEqual(validate_review_data(e_add_sec), [])

        e_q = _load_sample()
        e_q["review_evolution"]["expansion_requests"][0]["target"][
            "question_id"
        ] = "NOPE-999"
        self.assertIn(
            "unknown_decision_ref", {f.code for f in validate_review_data(e_q)}
        )

        e_ver = _load_sample()
        e_ver["review_evolution"]["expansion_requests"][0]["processing"][
            "resolved_in_version"
        ] = "9.9"
        self.assertIn(
            "unknown_version_ref", {f.code for f in validate_review_data(e_ver)}
        )

        conf = _load_sample()
        conf["implementation_verification"]["conformance_records"] = [
            {
                "decision_id": "NOPE-999",
                "status": "implemented",
                "evidence": [],
                "notes": "Done.",
            }
        ]
        self.assertIn(
            "unknown_decision_ref", {f.code for f in validate_review_data(conf)}
        )

    def test_approved_handover_and_freeze_rules(self) -> None:
        good = _make_approved_review()
        self.assertEqual(validate_review_data(good), [])

        # ready_for_handover without approved status fails
        unapp = _load_sample()
        unapp["review_evolution"]["expansion_requests"][0]["processing"][
            "status"
        ] = "resolved"
        unapp["refactoring_handover"]["ready_for_handover"] = True
        unapp["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            unapp
        )
        self.assertIn(
            "unapproved_handover", {f.code for f in validate_review_data(unapp)}
        )

        # ready_for_handover without commit_ref or integrity hash fails
        no_meta = copy.deepcopy(unapp)
        no_meta["project"]["commit_ref"] = "   "
        no_meta["review"]["integrity"]["content_sha256"] = None
        codes = {f.code for f in validate_review_data(no_meta)}
        self.assertIn("missing_commit_ref", codes)
        self.assertIn("missing_integrity_hash", codes)

        # Approved with open expansion fails
        open_exp = copy.deepcopy(good)
        open_exp["review_evolution"]["expansion_requests"][0]["processing"][
            "status"
        ] = "pending"
        open_exp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(open_exp)
        )
        self.assertIn(
            "unresolved_expansions",
            {f.code for f in validate_review_data(open_exp)},
        )

        # Approved with blank reviewer name fails
        blank_app = copy.deepcopy(good)
        blank_app["review"]["approvals"][0]["reviewer"]["name"] = "   "
        blank_app["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(blank_app)
        )
        self.assertIn(
            "blank_actor_name",
            {f.code for f in validate_review_data(blank_app)},
        )

        # Approved with mismatched approved_version fails
        wrong_ver = copy.deepcopy(good)
        wrong_ver["review"]["approvals"][0]["approved_version"] = "0.9"
        wrong_ver["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(wrong_ver)
        )
        self.assertIn(
            "approved_version_mismatch",
            {f.code for f in validate_review_data(wrong_ver)},
        )

        # Approved with empty decisions fails
        empty_dec = copy.deepcopy(good)
        empty_dec["decisions"] = []
        empty_dec["uncertainty_register"] = []
        empty_dec["review_evolution"]["expansion_requests"] = []
        empty_dec["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(empty_dec)
        )
        self.assertIn(
            "empty_approved_review",
            {f.code for f in validate_review_data(empty_dec)},
        )

        # Approved with zero approved decisions (all pending) fails
        all_pend = copy.deepcopy(good)
        for dec in all_pend["decisions"]:
            dec["human_decision"]["disposition"] = "pending"
            dec["human_decision"]["selected_option_id"] = None
            dec["human_decision"]["custom_solution"] = None
            dec["human_decision"]["approvals"] = []
            dec["lifecycle"]["review_status"] = "unreviewed"
            dec["lifecycle"]["approval_status"] = "pending"
            dec["lifecycle"]["approved_in_version"] = None
        all_pend["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(all_pend)
        )
        self.assertIn(
            "no_approved_decisions",
            {f.code for f in validate_review_data(all_pend)},
        )

        # Approved with frozen or incomplete evolution status fails
        frz_app = copy.deepcopy(good)
        frz_app["review_evolution"]["status"] = "frozen"
        frz_app["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(frz_app)
        )
        codes_fa = {f.code for f in validate_review_data(frz_app)}
        self.assertIn("frozen_handover", codes_fa)
        self.assertIn("freeze_state_mismatch", codes_fa)

        for bad_evo in ("expansion_requested", "regenerating"):
            inc_evo = copy.deepcopy(good)
            inc_evo["review_evolution"]["status"] = bad_evo
            inc_evo["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(inc_evo)
            )
            self.assertIn(
                "incomplete_evolution_state",
                {f.code for f in validate_review_data(inc_evo)},
            )

        # Frozen review without active expansion fails
        frz_no_exp = _load_sample()
        frz_no_exp["review"]["status"] = "frozen"
        frz_no_exp["review_evolution"]["status"] = "frozen"
        frz_no_exp["review_evolution"]["frozen_at"] = "2026-12-13T10:35:00Z"
        frz_no_exp["review_evolution"]["expansion_requests"][0]["processing"][
            "status"
        ] = "resolved"
        frz_no_exp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(frz_no_exp)
        )
        self.assertIn(
            "frozen_without_expansion",
            {f.code for f in validate_review_data(frz_no_exp)},
        )

        # Valid sealed frozen review passes
        frz_ok = _load_sample()
        frz_ok["review"]["status"] = "frozen"
        frz_ok["review_evolution"]["status"] = "frozen"
        frz_ok["review_evolution"]["frozen_at"] = "2026-12-13T10:35:00Z"
        frz_ok["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(frz_ok)
        )
        self.assertEqual(validate_review_data(frz_ok), [])

        # Non-approved review carrying review.approvals fails
        unexp_rev_app = _load_sample()
        unexp_rev_app["review"]["approvals"] = [
            {
                "reviewer": {
                    "name": "Project Owner",
                    "email": "owner@example.com",
                },
                "approved_at": "2026-12-13T10:35:00Z",
                "approved_version": "1.0",
            }
        ]
        self.assertIn(
            "unexpected_review_approval",
            {f.code for f in validate_review_data(unexp_rev_app)},
        )

        # Top-level schema allOf rules for frozen review
        for mutate_frz in (
            lambda d: d["project"].__setitem__("commit_ref", None),
            lambda d: d["review"]["integrity"].__setitem__(
                "content_sha256", None
            ),
            lambda d: d["review"].pop("integrity", None),
            lambda d: d["review_evolution"].__setitem__("frozen_at", None),
            lambda d: d["review_evolution"].__setitem__(
                "status", "expansion_requested"
            ),
        ):
            bad_frz = copy.deepcopy(frz_ok)
            mutate_frz(bad_frz)
            self.assertIn(
                "schema_error", {f.code for f in validate_review_data(bad_frz)}
            )

        # Frozen review with whitespace-only commit_ref fails missing_commit_ref
        frz_ws_ref = copy.deepcopy(frz_ok)
        frz_ws_ref["project"]["commit_ref"] = "   "
        frz_ws_ref["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(frz_ws_ref)
        )
        self.assertIn(
            "missing_commit_ref",
            {f.code for f in validate_review_data(frz_ws_ref)},
        )

        # Top-level schema allOf rules for approved review
        for mutate_app in (
            lambda d: d["review"].__setitem__("approvals", []),
            lambda d: d["review"]["approvals"][0]["reviewer"].__setitem__(
                "email", "bad-email"
            ),
            lambda d: d["review"]["approvals"][0].__setitem__(
                "approved_at", None
            ),
            lambda d: d["review"]["approvals"][0].__setitem__(
                "approved_version", None
            ),
            lambda d: d["project"].__setitem__("commit_ref", None),
            lambda d: d["review"]["integrity"].__setitem__(
                "content_sha256", None
            ),
        ):
            bad_app = copy.deepcopy(good)
            mutate_app(bad_app)
            self.assertIn(
                "schema_error", {f.code for f in validate_review_data(bad_app)}
            )

    def test_sha256_matches_when_integrity_initially_absent(self) -> None:
        data = _load_sample()
        del data["review"]["integrity"]
        digest = compute_content_sha256(data)
        data["review"]["integrity"] = {"content_sha256": digest}
        self.assertEqual(validate_review_data(data), [])

        data["project"]["summary"] = "Tampered summary."
        self.assertIn(
            "integrity_hash_mismatch",
            {f.code for f in validate_review_data(data)},
        )

        bad_dt = _load_sample()
        bad_dt["review"]["created_at"] = datetime.datetime(2026, 12, 13)
        with self.assertRaises(ValueError):
            compute_content_sha256(bad_dt)

    def test_version_history_order_current_and_references(self) -> None:
        for field in (
            "approved_in_version",
            "introduced_in_version",
            "last_modified_in_version",
        ):
            data = _load_sample()
            data["decisions"][0]["lifecycle"][field] = "9.9"
            self.assertIn(
                "unknown_version_ref",
                {f.code for f in validate_review_data(data)},
            )

        # Equivalent 1.0 -> 1.0.0 is not strictly increasing
        eq_ver = _load_sample()
        eq_ver["review"]["version"] = "1.0.0"
        eq_ver["version_history"].append(
            {
                "version": "1.0.0",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Equivalent patch zero.",
            }
        )
        self.assertIn(
            "unordered_version_history",
            {f.code for f in validate_review_data(eq_ver)},
        )

        dup = _load_sample()
        dup["version_history"].append(
            {
                "version": "1.0",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Duplicate entry.",
            }
        )
        self.assertIn(
            "duplicate_version_history",
            {f.code for f in validate_review_data(dup)},
        )

        unord = _load_sample()
        unord["review"]["version"] = "0.9"
        unord["version_history"].append(
            {
                "version": "0.9",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Out of order.",
            }
        )
        self.assertIn(
            "unordered_version_history",
            {f.code for f in validate_review_data(unord)},
        )

        miss = _load_sample()
        miss["review"]["version"] = "1.2"
        self.assertIn(
            "missing_current_version",
            {f.code for f in validate_review_data(miss)},
        )

        # last_modified_in_version or approved_in_version before
        # introduced_in_version fails invalid_version_order
        for bad_field in ("last_modified_in_version", "approved_in_version"):
            ord_dec = _load_sample()
            ord_dec["review"]["version"] = "1.1"
            ord_dec["version_history"].append(
                {
                    "version": "1.1",
                    "timestamp": "2026-12-13T11:00:00Z",
                    "summary": "Expansion.",
                }
            )
            ord_dec["decisions"][0]["lifecycle"]["introduced_in_version"] = (
                "1.1"
            )
            ord_dec["decisions"][0]["lifecycle"]["last_modified_in_version"] = (
                "1.1"
            )
            ord_dec["decisions"][0]["lifecycle"]["approved_in_version"] = "1.1"
            ord_dec["decisions"][0]["lifecycle"][bad_field] = "1.0"
            self.assertIn(
                "invalid_version_order",
                {f.code for f in validate_review_data(ord_dec)},
            )

    def test_transition_checks_provenance_pending_notes_and_invalid_prev(
        self,
    ) -> None:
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

        # Malformed previous review does not crash
        self.assertIn(
            "invalid_previous_review",
            {f.code for f in validate_review_data(curr, previous_data={})},
        )

        # Schema-valid frozen previous review with tampered SHA-256 fails
        tampered_prev = _load_sample()
        tampered_prev["review"]["status"] = "frozen"
        tampered_prev["review_evolution"]["status"] = "frozen"
        tampered_prev["review_evolution"]["frozen_at"] = "2026-12-13T10:35:00Z"
        tampered_prev["review"]["integrity"]["content_sha256"] = "0" * 64
        self.assertIn(
            "invalid_previous_review",
            {
                f.code
                for f in validate_review_data(curr, previous_data=tampered_prev)
            },
        )

        # Changed review ID fails
        bad_id = copy.deepcopy(curr)
        bad_id["review"]["id"] = "AIR-REV-999"
        self.assertIn(
            "review_id_changed",
            {f.code for f in validate_review_data(bad_id, previous_data=prev)},
        )

        # Dropped prior version history entry fails
        bad_hist = copy.deepcopy(curr)
        bad_hist["version_history"] = [bad_hist["version_history"][-1]]
        for d in bad_hist["decisions"]:
            d["lifecycle"]["introduced_in_version"] = "1.1"
            d["lifecycle"]["last_modified_in_version"] = "1.1"
            if d["lifecycle"]["approved_in_version"] is not None:
                d["lifecycle"]["approved_in_version"] = "1.1"
        self.assertIn(
            "dropped_version_history",
            {
                f.code
                for f in validate_review_data(bad_hist, previous_data=prev)
            },
        )

        # Same version or equivalent 1.0 -> 1.0.0 fails
        self.assertIn(
            "version_not_incremented",
            {
                f.code
                for f in validate_review_data(
                    copy.deepcopy(prev), previous_data=prev
                )
            },
        )
        eq_curr = _load_sample()
        eq_curr["review"]["version"] = "1.0.0"
        eq_curr["version_history"].append(
            {
                "version": "1.0.0",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Equivalent version.",
            }
        )
        self.assertIn(
            "version_not_incremented",
            {f.code for f in validate_review_data(eq_curr, previous_data=prev)},
        )

        # Valid needs_reapproval transition recorded in change_report passes
        reapp_ok = copy.deepcopy(curr)
        reapp_ok["version_history"][-1]["change_report"] = {
            "decisions_requiring_reapproval": ["TECH-001"]
        }
        reapp_ok["decisions"][0]["lifecycle"]["review_status"] = (
            "needs_reapproval"
        )
        reapp_ok["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        reapp_ok["decisions"][0]["lifecycle"]["approved_in_version"] = None
        reapp_ok["decisions"][0]["human_decision"]["approvals"] = []
        self.assertEqual(validate_review_data(reapp_ok, previous_data=prev), [])

        # Unrecorded needs_reapproval transition fails approval_not_preserved
        reapp_unrec = copy.deepcopy(curr)
        reapp_unrec["decisions"][0]["lifecycle"]["review_status"] = (
            "needs_reapproval"
        )
        reapp_unrec["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        reapp_unrec["decisions"][0]["lifecycle"]["approved_in_version"] = None
        reapp_unrec["decisions"][0]["human_decision"]["approvals"] = []
        self.assertIn(
            "approval_not_preserved",
            {
                f.code
                for f in validate_review_data(reapp_unrec, previous_data=prev)
            },
        )

        # Altering approval reviewer identity or approval_status fails
        bad_by = copy.deepcopy(curr)
        bad_by["decisions"][0]["human_decision"]["approvals"][0]["reviewer"][
            "name"
        ] = "Someone Else"
        self.assertIn(
            "answer_not_preserved",
            {f.code for f in validate_review_data(bad_by, previous_data=prev)},
        )

        bad_app = copy.deepcopy(curr)
        bad_app["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        bad_app["decisions"][0]["lifecycle"]["approved_in_version"] = None
        bad_app["decisions"][0]["human_decision"]["approvals"] = []
        self.assertIn(
            "approval_not_preserved",
            {f.code for f in validate_review_data(bad_app, previous_data=prev)},
        )

        # Flipping deferred -> pending fails approval_not_preserved
        flip_def = copy.deepcopy(curr)
        flip_def["decisions"][3]["lifecycle"]["approval_status"] = "pending"
        self.assertIn(
            "approval_not_preserved",
            {
                f.code
                for f in validate_review_data(flip_def, previous_data=prev)
            },
        )

        # Manufacturing pending -> approved on non-pending disposition fails
        prev_unapp = _load_sample()
        prev_unapp["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        prev_unapp["decisions"][0]["lifecycle"]["approved_in_version"] = None
        prev_unapp["decisions"][0]["human_decision"]["approvals"] = []
        mfg_app = copy.deepcopy(prev_unapp)
        mfg_app["review"]["version"] = "1.1"
        mfg_app["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Expansion.",
            }
        )
        mfg_app["decisions"][0]["lifecycle"]["approval_status"] = "approved"
        mfg_app["decisions"][0]["lifecycle"]["approved_in_version"] = "1.1"
        mfg_app["decisions"][0]["human_decision"]["approvals"] = [
            {
                "id": "APP-MFG-1",
                "reviewer": {"name": "Agent", "email": "agent@example.com"},
                "disposition": "accept_existing",
                "selected_option_id": "opt_cmake",
                "custom_solution": None,
                "decided_at": "2026-12-13T11:00:00Z",
                "approved_in_version": "1.1",
                "status": "approved",
            }
        ]
        self.assertIn(
            "approval_not_preserved",
            {
                f.code
                for f in validate_review_data(mfg_app, previous_data=prev_unapp)
            },
        )

        # Mutating introduced_in_version fails provenance_not_preserved
        bad_intro = copy.deepcopy(curr)
        bad_intro["decisions"][0]["lifecycle"]["introduced_in_version"] = "1.1"
        self.assertIn(
            "provenance_not_preserved",
            {
                f.code
                for f in validate_review_data(bad_intro, previous_data=prev)
            },
        )

        # Wiping draft fields on a pending decision fails
        prev_pend = _load_sample()
        prev_pend["decisions"][2]["human_decision"]["disposition"] = "pending"
        prev_pend["decisions"][2]["human_decision"][
            "additional_requirements"
        ] = ["Keep requirement."]
        prev_pend["decisions"][2]["human_decision"]["selected_option_id"] = (
            prev_pend["decisions"][2]["options"][0]["id"]
        )
        prev_pend["decisions"][2]["human_decision"]["custom_solution"] = (
            "Draft approach."
        )
        for wipe_key, empty_val in (
            ("comments", []),
            ("additional_requirements", []),
            ("selected_option_id", None),
            ("custom_solution", None),
        ):
            curr_pend = copy.deepcopy(prev_pend)
            curr_pend["review"]["version"] = "1.1"
            curr_pend["version_history"].append(
                {
                    "version": "1.1",
                    "timestamp": "2026-12-13T11:00:00Z",
                    "summary": "Expansion.",
                }
            )
            curr_pend["decisions"][2]["human_decision"][wipe_key] = empty_val
            self.assertIn(
                "answer_not_preserved",
                {
                    f.code
                    for f in validate_review_data(
                        curr_pend, previous_data=prev_pend
                    )
                },
            )

        # Silently manufacturing approval on a pending decision fails
        mfg_pend = copy.deepcopy(prev_pend)
        mfg_pend["review"]["version"] = "1.1"
        mfg_pend["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Expansion.",
            }
        )
        mfg_pend["decisions"][2]["human_decision"]["disposition"] = (
            "accept_existing"
        )
        mfg_pend["decisions"][2]["human_decision"]["selected_option_id"] = (
            mfg_pend["decisions"][2]["current_implementation"]["option_id"]
        )
        mfg_pend["decisions"][2]["human_decision"]["approvals"] = [
            {
                "id": "APP-PEND-1",
                "reviewer": {"name": "Agent", "email": "agent@example.com"},
                "disposition": "accept_existing",
                "selected_option_id": mfg_pend["decisions"][2][
                    "current_implementation"
                ]["option_id"],
                "custom_solution": None,
                "decided_at": "2026-12-13T11:00:00Z",
                "approved_in_version": "1.1",
                "status": "approved",
            }
        ]
        mfg_pend["decisions"][2]["lifecycle"]["review_status"] = "reviewed"
        mfg_pend["decisions"][2]["lifecycle"]["approval_status"] = "approved"
        mfg_pend["decisions"][2]["lifecycle"]["approved_in_version"] = "1.1"
        mfg_pend_codes = {
            f.code
            for f in validate_review_data(mfg_pend, previous_data=prev_pend)
        }
        self.assertIn("answer_not_preserved", mfg_pend_codes)
        self.assertIn("approval_not_preserved", mfg_pend_codes)

        # Fabricating human input on initially empty pending decision fails
        prev_empty = _load_sample()
        prev_empty["decisions"][2]["human_decision"]["disposition"] = "pending"
        prev_empty["decisions"][2]["human_decision"]["comments"] = []
        prev_empty["decisions"][2]["human_decision"]["approvals"] = []
        prev_empty["decisions"][2]["human_decision"][
            "additional_requirements"
        ] = []
        prev_empty["decisions"][2]["human_decision"]["selected_option_id"] = (
            None
        )
        prev_empty["decisions"][2]["human_decision"]["custom_solution"] = None
        for inj_key, inj_val in (
            (
                "comments",
                [
                    {
                        "id": "CMT-INJ-1",
                        "author": {
                            "name": "Agent",
                            "email": "agent@example.com",
                        },
                        "created_at": "2026-12-13T11:00:00Z",
                        "text": "Injected note.",
                    }
                ],
            ),
            ("additional_requirements", ["Injected req."]),
            (
                "selected_option_id",
                prev_empty["decisions"][2]["options"][0]["id"],
            ),
            ("custom_solution", "Injected solution."),
        ):
            inj_curr = copy.deepcopy(prev_empty)
            inj_curr["review"]["version"] = "1.1"
            inj_curr["version_history"].append(
                {
                    "version": "1.1",
                    "timestamp": "2026-12-13T11:00:00Z",
                    "summary": "Expansion.",
                }
            )
            inj_curr["decisions"][2]["human_decision"][inj_key] = inj_val
            self.assertIn(
                "answer_not_preserved",
                {
                    f.code
                    for f in validate_review_data(
                        inj_curr, previous_data=prev_empty
                    )
                },
            )

        # Overwriting disposition while superseding a pending decision fails
        sup_pend = copy.deepcopy(prev_empty)
        sup_pend["review"]["version"] = "1.1"
        sup_pend["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Expansion.",
            }
        )
        sup_pend["decisions"][2]["lifecycle"]["review_status"] = "superseded"
        sup_pend["decisions"][2]["lifecycle"]["approval_status"] = "superseded"
        sup_pend["decisions"][2]["lifecycle"]["superseded_by"] = "ARCH-001"
        sup_pend["decisions"][2]["human_decision"]["disposition"] = (
            "accept_existing"
        )
        sup_pend["decisions"][2]["human_decision"]["selected_option_id"] = (
            sup_pend["decisions"][2]["current_implementation"]["option_id"]
        )
        self.assertIn(
            "answer_not_preserved",
            {
                f.code
                for f in validate_review_data(
                    sup_pend, previous_data=prev_empty
                )
            },
        )

        # Dropping a previous decision ID fails
        dropped = copy.deepcopy(curr)
        dropped["decisions"] = [
            d for d in dropped["decisions"] if d["id"] != "DATA-001"
        ]
        self.assertIn(
            "dropped_decision_id",
            {f.code for f in validate_review_data(dropped, previous_data=prev)},
        )

        # Dropping a prior expansion request fails
        dropped_exp = copy.deepcopy(curr)
        dropped_exp["review_evolution"]["expansion_requests"] = []
        self.assertIn(
            "dropped_expansion_request",
            {
                f.code
                for f in validate_review_data(dropped_exp, previous_data=prev)
            },
        )

    def test_strict_completion_skips_superseded_and_allows_defer(self) -> None:
        # Active requires_investigation (CONC-001) fails strict completion
        self.assertIn(
            "incomplete_decision",
            {
                f.code
                for f in validate_review_data(
                    _load_sample(), strict_completion=True
                )
            },
        )

        # Active pending fails strict completion
        pend = _load_sample()
        pend["decisions"][2]["human_decision"]["disposition"] = "pending"
        self.assertIn(
            "incomplete_decision",
            {
                f.code
                for f in validate_review_data(pend, strict_completion=True)
            },
        )

        # Superseded decision with archived requires_investigation + deferred
        # DATA-001 passes strict completion
        sup = _load_sample()
        sup["decisions"][2]["lifecycle"]["review_status"] = "superseded"
        sup["decisions"][2]["lifecycle"]["approval_status"] = "superseded"
        sup["decisions"][2]["lifecycle"]["superseded_by"] = "ARCH-001"
        self.assertEqual(validate_review_data(sup, strict_completion=True), [])

        # needs_reapproval or unreviewed with approval_status pending fails
        for bad_rev_st in ("needs_reapproval", "unreviewed"):
            incomp = copy.deepcopy(sup)
            incomp["decisions"][0]["lifecycle"]["review_status"] = bad_rev_st
            incomp["decisions"][0]["lifecycle"]["approval_status"] = "pending"
            incomp["decisions"][0]["lifecycle"]["approved_in_version"] = None
            incomp["decisions"][0]["human_decision"]["approvals"] = []
            self.assertIn(
                "incomplete_decision",
                {
                    f.code
                    for f in validate_review_data(
                        incomp, strict_completion=True
                    )
                },
            )

        # Reviewed decision still awaiting approval fails strict completion
        pend_app = copy.deepcopy(sup)
        pend_app["decisions"][0]["lifecycle"]["approval_status"] = "pending"
        pend_app["decisions"][0]["lifecycle"]["approved_in_version"] = None
        pend_app["decisions"][0]["human_decision"]["approvals"] = []
        self.assertIn(
            "incomplete_decision",
            {
                f.code
                for f in validate_review_data(pend_app, strict_completion=True)
            },
        )

    def test_on_demand_code_drill_down_and_walkthrough_rules(self) -> None:
        def _make_drill_down_review() -> dict[str, Any]:
            data = _load_sample()
            data["review_evolution"]["expansion_requests"].append(
                {
                    "id": "AIR-EXP-002",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "detailed_design",
                        "section": "concurrency",
                        "question_id": "CONC-001",
                        "code_targets": [
                            {
                                "path": "src/loop.cpp",
                                "symbol": "EventLoop::step",
                                "lines": "42-78",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "Walk through EventLoop::step line by line",
                        "description": (
                            "Explain how EventLoop::step updates stats and "
                            "present safer implementation options."
                        ),
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": [
                        "Annotate src/loop.cpp lines 42-78 with alternatives."
                    ],
                    "created_at": "2026-12-13T10:32:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Added AIR-CW-001 walkthrough.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            )
            data["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-001",
                    "title": "EventLoop::step line-by-line walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-002",
                    "summary": (
                        "Step-by-step trace of packet intake, stats mutation, "
                        "and inline SQLite commit."
                    ),
                    "targets": [
                        {
                            "path": "src/loop.cpp",
                            "symbol": "EventLoop::step",
                            "lines": "42-78",
                            "kind": "method",
                        }
                    ],
                    "related_decisions": ["CONC-001", "ARCH-001"],
                    "diagrams": [
                        {
                            "id": "DIAG-CW-001",
                            "type": "sequence",
                            "title": "EventLoop::step execution flow",
                            "mermaid": (
                                "sequenceDiagram\n"
                                "  UDP->>EventLoop: recv()\n"
                                "  EventLoop->>Stats: mutate\n"
                                "  EventLoop->>SQLite: commit()"
                            ),
                        }
                    ],
                    "annotations": [
                        {
                            "path": "src/loop.cpp",
                            "symbol": "EventLoop::step",
                            "lines": "55-62",
                            "code": "g_stats.packets++;",
                            "explanation": (
                                "Increments global counter without atomic "
                                "synchronization."
                            ),
                            "observations": ["Data race under multi-threading"],
                            "alternatives": [
                                "Use std::atomic<uint64_t> relaxed counter.",
                                "Keep thread-local counter merged on flush.",
                            ],
                            "related_decision_id": "CONC-001",
                        }
                    ],
                    "options": [
                        {
                            "id": "opt_atomic_counter",
                            "label": "Atomic stats counter",
                            "summary": "Replace raw uint64_t with std::atomic.",
                            "advantages": ["Lock-free and race-free."],
                            "disadvantages": ["Minor header churn."],
                            "consequences": "Fixes data race in step().",
                        }
                    ],
                }
            ]
            return data

        valid_dd = _make_drill_down_review()
        self.assertEqual(validate_review_data(valid_dd), [])

        # Architectural structure and function_overview modes permit empty
        # annotations while carrying walkthrough-level options
        for non_line_mode in ("architectural_structure", "function_overview"):
            mode_dd = _make_drill_down_review()
            mode_dd["review_evolution"]["expansion_requests"][1]["request"][
                "drill_down_mode"
            ] = non_line_mode
            mode_dd["code_walkthroughs"][0]["mode"] = non_line_mode
            mode_dd["code_walkthroughs"][0]["annotations"] = []
            self.assertEqual(validate_review_data(mode_dd), [])

        # drill_down_code schema rules, line patterns, and strict keys
        for mutator in (
            lambda d: d["review_evolution"]["expansion_requests"][1][
                "target"
            ].__setitem__("code_targets", []),
            lambda d: d["review_evolution"]["expansion_requests"][1][
                "target"
            ].pop("code_targets", None),
            lambda d: d["review_evolution"]["expansion_requests"][1][
                "request"
            ].__setitem__("drill_down_mode", None),
            lambda d: d["review_evolution"]["expansion_requests"][1][
                "request"
            ].pop("drill_down_mode", None),
            lambda d: d["code_walkthroughs"][0].__setitem__("annotations", []),
            lambda d: d["code_walkthroughs"][0].pop("annotations", None),
            lambda d: d["code_walkthroughs"][0].__setitem__("extra_key", True),
            lambda d: d["code_walkthroughs"][0]["targets"][0].__setitem__(
                "extra_key", True
            ),
            lambda d: d["code_walkthroughs"][0]["annotations"][0].__setitem__(
                "extra_key", True
            ),
            lambda d: d["code_walkthroughs"][0]["options"][0].__setitem__(
                "extra_key", True
            ),
            lambda d: d["review_evolution"]["expansion_requests"][1]["target"][
                "code_targets"
            ][0].__setitem__("lines", ""),
            lambda d: d["review_evolution"]["expansion_requests"][1]["target"][
                "code_targets"
            ][0].__setitem__("lines", "   "),
            lambda d: d["review_evolution"]["expansion_requests"][1]["target"][
                "code_targets"
            ][0].__setitem__("lines", "abc"),
            lambda d: d["code_walkthroughs"][0]["annotations"][0].__setitem__(
                "lines", "   "
            ),
            lambda d: d["code_walkthroughs"][0]["annotations"][0].__setitem__(
                "lines", "bad-lines"
            ),
        ):
            bad = _make_drill_down_review()
            mutator(bad)
            self.assertIn(
                "schema_error", {f.code for f in validate_review_data(bad)}
            )

        # Duplicate option ID inside a walkthrough fails
        dup_cw_opt = _make_drill_down_review()
        dup_cw_opt["code_walkthroughs"][0]["options"].append(
            copy.deepcopy(dup_cw_opt["code_walkthroughs"][0]["options"][0])
        )
        self.assertIn(
            "duplicate_option_id",
            {f.code for f in validate_review_data(dup_cw_opt)},
        )

        # Duplicate walkthrough ID fails
        dup_cw = _make_drill_down_review()
        dup_cw["code_walkthroughs"].append(
            copy.deepcopy(dup_cw["code_walkthroughs"][0])
        )
        dup_cw["code_walkthroughs"][1]["diagrams"][0]["id"] = "DIAG-CW-002"
        self.assertIn(
            "duplicate_walkthrough_id",
            {f.code for f in validate_review_data(dup_cw)},
        )

        # Duplicate diagram ID colliding with project diagram fails
        dup_diag = _make_drill_down_review()
        dup_diag["code_walkthroughs"][0]["diagrams"][0]["id"] = dup_diag[
            "project"
        ]["diagrams"][0]["id"]
        self.assertIn(
            "duplicate_diagram_id",
            {f.code for f in validate_review_data(dup_diag)},
        )

        # Unknown expansion_request_id or non-drill_down_code request fails
        bad_exp_ref = _make_drill_down_review()
        bad_exp_ref["code_walkthroughs"][0]["expansion_request_id"] = (
            "AIR-EXP-999"
        )
        self.assertIn(
            "unknown_expansion_ref",
            {f.code for f in validate_review_data(bad_exp_ref)},
        )

        wrong_exp_type = _make_drill_down_review()
        wrong_exp_type["code_walkthroughs"][0]["expansion_request_id"] = (
            "AIR-EXP-001"
        )
        self.assertIn(
            "invalid_walkthrough_expansion_type",
            {f.code for f in validate_review_data(wrong_exp_type)},
        )

        # Unknown decision references in related_decisions and annotation fail
        bad_rel = _make_drill_down_review()
        bad_rel["code_walkthroughs"][0]["related_decisions"] = ["NOPE-999"]
        self.assertIn(
            "unknown_decision_ref",
            {f.code for f in validate_review_data(bad_rel)},
        )

        bad_ann_rel = _make_drill_down_review()
        bad_ann_rel["code_walkthroughs"][0]["annotations"][0][
            "related_decision_id"
        ] = "NOPE-999"
        self.assertIn(
            "unknown_decision_ref",
            {f.code for f in validate_review_data(bad_ann_rel)},
        )

        # Blank code target or annotation paths fail
        for blank_mut in (
            lambda d: d["review_evolution"]["expansion_requests"][1]["target"][
                "code_targets"
            ][0].__setitem__("path", "   "),
            lambda d: d["code_walkthroughs"][0]["targets"][0].__setitem__(
                "path", "   "
            ),
            lambda d: d["code_walkthroughs"][0]["annotations"][0].__setitem__(
                "path", "   "
            ),
        ):
            bad_path = _make_drill_down_review()
            blank_mut(bad_path)
            self.assertIn(
                "blank_code_target_path",
                {f.code for f in validate_review_data(bad_path)},
            )

        # Dropping a prior code walkthrough during --previous fails
        next_dd = _make_drill_down_review()
        next_dd["review"]["version"] = "1.1"
        next_dd["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Continued review.",
            }
        )
        self.assertEqual(
            validate_review_data(next_dd, previous_data=valid_dd), []
        )
        dropped_cw = copy.deepcopy(next_dd)
        dropped_cw["code_walkthroughs"] = []
        self.assertIn(
            "dropped_walkthrough_id",
            {
                f.code
                for f in validate_review_data(
                    dropped_cw, previous_data=valid_dd
                )
            },
        )

        # Reassigning expansion_request_id on a prior walkthrough fails
        reassigned_cw = copy.deepcopy(next_dd)
        reassigned_cw["review_evolution"]["expansion_requests"].append(
            copy.deepcopy(
                reassigned_cw["review_evolution"]["expansion_requests"][1]
            )
        )
        reassigned_cw["review_evolution"]["expansion_requests"][2]["id"] = (
            "AIR-EXP-003"
        )
        reassigned_cw["code_walkthroughs"][0]["expansion_request_id"] = (
            "AIR-EXP-003"
        )
        self.assertIn(
            "provenance_not_preserved",
            {
                f.code
                for f in validate_review_data(
                    reassigned_cw, previous_data=valid_dd
                )
            },
        )

        # Walkthrough and annotation per-item approvals and comments
        cw_app = _make_drill_down_review()
        cw_app["code_walkthroughs"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        cw_app["code_walkthroughs"][0]["approvals"] = [
            {
                "id": "CW-APP-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "selected_option_id": "opt_atomic_counter",
                "decided_at": "2026-12-13T10:35:00Z",
                "approved_in_version": "1.0",
            }
        ]
        cw_app["code_walkthroughs"][0]["comments"] = [
            {
                "id": "CW-CMT-1",
                "author": {"name": "Bob", "email": "bob@example.com"},
                "created_at": "2026-12-13T10:36:00Z",
                "text": "Verified line-by-line.",
            }
        ]
        cw_app["code_walkthroughs"][0]["annotations"][0]["approval_status"] = (
            "approved"
        )
        cw_app["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-APP-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-13T10:35:00Z",
                "approved_in_version": "1.0",
            }
        ]
        cw_app["code_walkthroughs"][0]["annotations"][0]["comments"] = [
            {
                "id": "ANN-CMT-1",
                "author": {"name": "Bob", "email": "bob@example.com"},
                "created_at": "2026-12-13T10:36:00Z",
                "text": "Good atomic fix.",
            }
        ]
        self.assertEqual(validate_review_data(cw_app), [])

        # Missing / unexpected walkthrough & annotation approvals and bad option
        bad_cw_opt = copy.deepcopy(cw_app)
        bad_cw_opt["code_walkthroughs"][0]["approvals"][0][
            "selected_option_id"
        ] = "opt_missing"
        self.assertIn(
            "unknown_option",
            {f.code for f in validate_review_data(bad_cw_opt)},
        )

        miss_cw_app = copy.deepcopy(cw_app)
        miss_cw_app["code_walkthroughs"][0]["approvals"][0]["status"] = (
            "pending"
        )
        miss_cw_app["code_walkthroughs"][0]["approvals"][0][
            "approved_in_version"
        ] = None
        self.assertIn(
            "missing_walkthrough_approval",
            {f.code for f in validate_review_data(miss_cw_app)},
        )

        unexp_cw_app = copy.deepcopy(cw_app)
        unexp_cw_app["code_walkthroughs"][0]["lifecycle"]["approval_status"] = (
            "pending"
        )
        unexp_cw_app["code_walkthroughs"][0]["lifecycle"][
            "approved_in_version"
        ] = None
        self.assertIn(
            "unexpected_walkthrough_approval",
            {f.code for f in validate_review_data(unexp_cw_app)},
        )

        miss_ann_app = copy.deepcopy(cw_app)
        miss_ann_app["code_walkthroughs"][0]["annotations"][0]["approvals"][0][
            "status"
        ] = "pending"
        miss_ann_app["code_walkthroughs"][0]["annotations"][0]["approvals"][0][
            "approved_in_version"
        ] = None
        self.assertIn(
            "missing_annotation_approval",
            {f.code for f in validate_review_data(miss_ann_app)},
        )

        unexp_ann_app = copy.deepcopy(cw_app)
        unexp_ann_app["code_walkthroughs"][0]["annotations"][0][
            "approval_status"
        ] = "pending"
        self.assertIn(
            "unexpected_annotation_approval",
            {f.code for f in validate_review_data(unexp_ann_app)},
        )

        bad_cw_ver = copy.deepcopy(cw_app)
        bad_cw_ver["code_walkthroughs"][0]["approvals"][0][
            "approved_in_version"
        ] = "9.9"
        self.assertIn(
            "unknown_version_ref",
            {f.code for f in validate_review_data(bad_cw_ver)},
        )

        # Transition must preserve walkthrough/annotation approvals and comments
        prev_cw = copy.deepcopy(cw_app)
        next_cw = copy.deepcopy(cw_app)
        next_cw["review"]["version"] = "1.1"
        next_cw["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Routine update.",
            }
        )
        self.assertEqual(
            validate_review_data(next_cw, previous_data=prev_cw), []
        )

        wiped_cw = copy.deepcopy(next_cw)
        wiped_cw["code_walkthroughs"][0]["approvals"] = []
        wiped_cw["code_walkthroughs"][0]["comments"] = []
        wiped_cw["code_walkthroughs"][0]["lifecycle"]["approval_status"] = (
            "pending"
        )
        wiped_cw["code_walkthroughs"][0]["lifecycle"]["approved_in_version"] = (
            None
        )
        wiped_cw["code_walkthroughs"][0]["annotations"][0][
            "approval_status"
        ] = "pending"
        wiped_cw["code_walkthroughs"][0]["annotations"][0]["approvals"] = []
        wiped_cw["code_walkthroughs"][0]["annotations"][0]["comments"] = []
        wiped_codes = {
            f.code
            for f in validate_review_data(wiped_cw, previous_data=prev_cw)
        }
        self.assertIn("walkthrough_answer_not_preserved", wiped_codes)
        self.assertIn("walkthrough_approval_not_preserved", wiped_codes)
        self.assertIn("annotation_answer_not_preserved", wiped_codes)

        dropped_ann = copy.deepcopy(next_cw)
        dropped_ann["code_walkthroughs"][0]["annotations"] = [
            {
                "path": "src/other.cpp",
                "lines": "1-1",
                "code": "return;",
                "explanation": "Other line.",
            }
        ]
        self.assertIn(
            "dropped_reviewed_annotation",
            {
                f.code
                for f in validate_review_data(
                    dropped_ann, previous_data=prev_cw
                )
            },
        )

    def test_author_actor_validation_and_approval_outcome_mismatch(
        self,
    ) -> None:
        bad_author = _load_sample()
        bad_author["review"]["author"] = {
            "name": "   ",
            "email": "bot@example.com",
        }
        self.assertIn(
            "blank_actor_name",
            {f.code for f in validate_review_data(bad_author)},
        )

        tampered = _load_sample()
        d0 = tampered["decisions"][0]
        d0["human_decision"]["disposition"] = "change_to_option"
        d0["human_decision"]["selected_option_id"] = d0["options"][1]["id"]
        self.assertIn(
            "approval_disposition_mismatch",
            {f.code for f in validate_review_data(tampered)},
        )

        bad_accept = _load_sample()
        d0_acc = bad_accept["decisions"][0]
        d0_acc["human_decision"]["approvals"][0]["selected_option_id"] = d0_acc[
            "options"
        ][1]["id"]
        codes = {f.code for f in validate_review_data(bad_accept)}
        self.assertIn("accept_existing_option_mismatch", codes)
        self.assertIn("approval_disposition_mismatch", codes)

        # Walkthrough without lifecycle cannot hold approved entries; annotation
        # IDs must be non-blank/unique and option refs must exist.
        cw_bad = _load_sample()
        cw_bad["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-011",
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
        cw_bad["code_walkthroughs"] = [
            {
                "id": "AIR-CW-011",
                "title": "No lifecycle walkthrough",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-011",
                "summary": "Summary.",
                "targets": [{"path": "src/a.py", "kind": "file"}],
                "approvals": [
                    {
                        "id": "CW-APP-NOLC",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T10:35:00Z",
                        "approved_in_version": "1.0",
                    }
                ],
                "annotations": [
                    {
                        "id": "   ",
                        "path": "src/a.py",
                        "lines": "1-1",
                        "code": "a = 1",
                        "explanation": "Blank ID.",
                    },
                    {
                        "id": "ANN-DUP",
                        "path": "src/a.py",
                        "lines": "2-2",
                        "code": "b = 2",
                        "explanation": "First.",
                        "approval_status": "approved",
                        "approvals": [
                            {
                                "id": "ANN-APP-OPT",
                                "reviewer": {
                                    "name": "Alice",
                                    "email": "alice@example.com",
                                },
                                "status": "approved",
                                "selected_option_id": "opt_nonexistent",
                                "decided_at": "2026-12-13T10:35:00Z",
                                "approved_in_version": "1.0",
                            }
                        ],
                    },
                    {
                        "id": "ANN-DUP",
                        "path": "src/a.py",
                        "lines": "3-3",
                        "code": "c = 3",
                        "explanation": "Duplicate ID.",
                    },
                ],
            }
        ]
        cw_bad_codes = {f.code for f in validate_review_data(cw_bad)}
        self.assertIn("unexpected_walkthrough_approval", cw_bad_codes)
        self.assertIn("blank_annotation_id", cw_bad_codes)
        self.assertIn("duplicate_annotation_id", cw_bad_codes)
        self.assertIn("unknown_option", cw_bad_codes)

        # code_annotation.id: null is valid; unsynchronized superseded fails
        cw_null_id = copy.deepcopy(cw_bad)
        cw_null_id["code_walkthroughs"][0]["approvals"] = []
        cw_null_id["code_walkthroughs"][0]["annotations"] = [
            {
                "id": None,
                "path": "src/a.py",
                "lines": "1-1",
                "code": "a = 1",
                "explanation": "Null annotation ID allowed by schema.",
            }
        ]
        self.assertEqual(validate_review_data(cw_null_id), [])

        cw_unsync = copy.deepcopy(cw_null_id)
        cw_unsync["code_walkthroughs"][0]["lifecycle"] = {
            "review_status": "superseded",
            "approval_status": "pending",
            "approved_in_version": None,
        }
        self.assertIn(
            "schema_error",
            {f.code for f in validate_review_data(cw_unsync)},
        )

        # Deferred decision cannot drop approvals even if in reapproval list
        prev_def = _load_sample()
        prev_def["decisions"][2]["human_decision"]["disposition"] = "defer"
        prev_def["decisions"][2]["lifecycle"]["review_status"] = "reviewed"
        prev_def["decisions"][2]["lifecycle"]["approval_status"] = "deferred"
        prev_def["decisions"][2]["lifecycle"]["approved_in_version"] = None
        prev_def["decisions"][2]["human_decision"]["approvals"] = [
            {
                "id": "APP-DEF-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "pending",
                "disposition": "defer",
                "selected_option_id": None,
                "custom_solution": None,
                "decided_at": "2026-12-13T10:30:00Z",
                "approved_in_version": None,
            }
        ]
        self.assertEqual(validate_review_data(prev_def), [])
        curr_def = copy.deepcopy(prev_def)
        curr_def["review"]["version"] = "1.1"
        curr_def["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Reapproval test.",
                "change_report": {
                    "decisions_requiring_reapproval": [
                        prev_def["decisions"][2]["id"]
                    ]
                },
            }
        )
        curr_def["decisions"][2]["lifecycle"]["review_status"] = (
            "needs_reapproval"
        )
        curr_def["decisions"][2]["lifecycle"]["approval_status"] = "pending"
        curr_def["decisions"][2]["human_decision"]["approvals"] = []
        self.assertIn(
            "answer_not_preserved",
            {
                f.code
                for f in validate_review_data(curr_def, previous_data=prev_def)
            },
        )

        # Fabricating walkthrough comments or annotation approvals/comments on
        # previously empty items during --previous regeneration must fail!
        prev_empty_cw = copy.deepcopy(cw_null_id)
        curr_fab_cw = copy.deepcopy(prev_empty_cw)
        curr_fab_cw["review"]["version"] = "1.1"
        curr_fab_cw["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Fabrication check.",
            }
        )
        curr_fab_cw["code_walkthroughs"][0]["comments"] = [
            {
                "id": "CW-FAB-1",
                "author": {"name": "Agent", "email": "agent@example.com"},
                "created_at": "2026-12-13T11:05:00Z",
                "text": "Fabricated walkthrough comment.",
            }
        ]
        curr_fab_cw["code_walkthroughs"][0]["annotations"][0][
            "approval_status"
        ] = "approved"
        curr_fab_cw["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-FAB-APP",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-13T11:05:00Z",
                "approved_in_version": "1.1",
            }
        ]
        curr_fab_cw["code_walkthroughs"][0]["annotations"][0]["comments"] = [
            {
                "id": "ANN-FAB-CMT",
                "author": {"name": "Agent", "email": "agent@example.com"},
                "created_at": "2026-12-13T11:05:00Z",
                "text": "Fabricated annotation comment.",
            }
        ]
        fab_codes = {
            f.code
            for f in validate_review_data(
                curr_fab_cw, previous_data=prev_empty_cw
            )
        }
        self.assertIn("walkthrough_answer_not_preserved", fab_codes)
        self.assertIn("annotation_answer_not_preserved", fab_codes)

        # Per-approval approved_in_version preceding introduced_in_version fails
        bad_ver_ord = _load_sample()
        bad_ver_ord["review"]["version"] = "1.1"
        bad_ver_ord["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Version 1.1.",
            }
        )
        d0_vo = bad_ver_ord["decisions"][0]
        d0_vo["lifecycle"]["introduced_in_version"] = "1.1"
        d0_vo["lifecycle"]["last_modified_in_version"] = "1.1"
        d0_vo["lifecycle"]["approved_in_version"] = "1.1"
        d0_vo["human_decision"]["approvals"][0]["approved_in_version"] = "1.0"
        self.assertIn(
            "invalid_version_order",
            {f.code for f in validate_review_data(bad_ver_ord)},
        )

        # Whitespace-only comment and approval IDs must be rejected
        for kind in ("comment", "dec_app", "cw_app"):
            ws_doc = _load_sample()
            if kind == "comment":
                ws_doc["decisions"][0]["human_decision"]["comments"][0][
                    "id"
                ] = "   "
            elif kind == "dec_app":
                ws_doc["decisions"][0]["human_decision"]["approvals"][0][
                    "id"
                ] = "   "
            else:
                ws_doc = copy.deepcopy(cw_null_id)
                ws_doc["code_walkthroughs"][0]["lifecycle"] = {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                }
                ws_doc["code_walkthroughs"][0]["approvals"] = [
                    {
                        "id": "   ",
                        "reviewer": {
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T10:35:00Z",
                        "approved_in_version": "1.0",
                    }
                ]
            self.assertIn(
                "schema_error",
                {f.code for f in validate_review_data(ws_doc)},
                kind,
            )

        # Recorded needs_reapproval on walkthrough & annotation passes when
        # comments are preserved, and fails when comments are dropped!
        prev_re = copy.deepcopy(cw_null_id)
        prev_re["code_walkthroughs"][0]["lifecycle"] = {
            "review_status": "reviewed",
            "approval_status": "approved",
            "approved_in_version": "1.0",
        }
        prev_re["code_walkthroughs"][0]["approvals"] = [
            {
                "id": "CW-RE-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-13T10:35:00Z",
                "approved_in_version": "1.0",
            }
        ]
        prev_re["code_walkthroughs"][0]["comments"] = [
            {
                "id": "CW-RE-CMT",
                "author": {"name": "Alice", "email": "alice@example.com"},
                "created_at": "2026-12-13T10:35:00Z",
                "text": "Keep this walkthrough note.",
            }
        ]
        prev_re["code_walkthroughs"][0]["annotations"][0]["approval_status"] = (
            "approved"
        )
        prev_re["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-RE-1",
                "reviewer": {"name": "Alice", "email": "alice@example.com"},
                "status": "approved",
                "decided_at": "2026-12-13T10:35:00Z",
                "approved_in_version": "1.0",
            }
        ]
        prev_re["code_walkthroughs"][0]["annotations"][0]["comments"] = [
            {
                "id": "ANN-RE-CMT",
                "author": {"name": "Alice", "email": "alice@example.com"},
                "created_at": "2026-12-13T10:35:00Z",
                "text": "Keep this annotation note.",
            }
        ]
        self.assertEqual(validate_review_data(prev_re), [])

        curr_re_ok = copy.deepcopy(prev_re)
        curr_re_ok["review"]["version"] = "1.1"
        curr_re_ok["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-13T11:00:00Z",
                "summary": "Walkthrough reapproval.",
                "change_report": {
                    "decisions_requiring_reapproval": ["AIR-CW-011"]
                },
            }
        )
        curr_re_ok["code_walkthroughs"][0]["lifecycle"] = {
            "review_status": "needs_reapproval",
            "approval_status": "pending",
            "approved_in_version": None,
        }
        curr_re_ok["code_walkthroughs"][0]["approvals"] = []
        curr_re_ok["code_walkthroughs"][0]["annotations"][0][
            "approval_status"
        ] = "needs_reapproval"
        curr_re_ok["code_walkthroughs"][0]["annotations"][0]["approvals"] = []
        self.assertEqual(
            validate_review_data(curr_re_ok, previous_data=prev_re), []
        )

        curr_re_drop = copy.deepcopy(curr_re_ok)
        curr_re_drop["code_walkthroughs"][0]["comments"] = []
        curr_re_drop["code_walkthroughs"][0]["annotations"][0]["comments"] = []
        drop_codes = {
            f.code
            for f in validate_review_data(curr_re_drop, previous_data=prev_re)
        }
        self.assertIn("walkthrough_answer_not_preserved", drop_codes)
        self.assertIn("annotation_answer_not_preserved", drop_codes)

        # During walkthrough needs_reapproval, fabricating an approval on a
        # previously pending annotation or swapping approvals on an approved
        # annotation while keeping approval_status == approved must fail!
        prev_pend_ann = copy.deepcopy(prev_re)
        prev_pend_ann["code_walkthroughs"][0]["annotations"].append(
            {
                "id": "ANN-PEND",
                "path": "src/a.py",
                "lines": "2-2",
                "code": "b = 2",
                "explanation": "Pending note.",
                "approval_status": "pending",
                "approvals": [],
            }
        )
        curr_fab_ann = copy.deepcopy(curr_re_ok)
        curr_fab_ann["code_walkthroughs"][0]["annotations"].append(
            {
                "id": "ANN-PEND",
                "path": "src/a.py",
                "lines": "2-2",
                "code": "b = 2",
                "explanation": "Pending note.",
                "approval_status": "approved",
                "approvals": [
                    {
                        "id": "ANN-FAKE",
                        "reviewer": {
                            "name": "Eve",
                            "email": "eve@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-13T11:05:00Z",
                        "approved_in_version": "1.1",
                    }
                ],
            }
        )
        self.assertIn(
            "annotation_answer_not_preserved",
            {
                f.code
                for f in validate_review_data(
                    curr_fab_ann, previous_data=prev_pend_ann
                )
            },
        )

        curr_swap_ann = copy.deepcopy(curr_re_ok)
        curr_swap_ann["code_walkthroughs"][0]["annotations"][0][
            "approval_status"
        ] = "approved"
        curr_swap_ann["code_walkthroughs"][0]["annotations"][0]["approvals"] = [
            {
                "id": "ANN-SWAP",
                "reviewer": {"name": "Eve", "email": "eve@example.com"},
                "status": "approved",
                "decided_at": "2026-12-13T11:05:00Z",
                "approved_in_version": "1.1",
            }
        ]
        self.assertIn(
            "annotation_answer_not_preserved",
            {
                f.code
                for f in validate_review_data(
                    curr_swap_ann, previous_data=prev_re
                )
            },
        )

    def test_component_identity_schema_and_backward_compatibility(self) -> None:
        all_kinds = (
            "file",
            "module",
            "namespace",
            "class",
            "struct",
            "union",
            "enum",
            "function",
            "method",
            "template",
            "typedef",
            "using",
            "define",
            "constant",
            "block",
            "other",
            None,
        )
        for ckind in all_kinds:
            data = _load_sample()
            dec0 = data["decisions"][0]
            dec0["evidence"][0]["symbol"] = "ns::Engine::step"
            dec0["evidence"][0]["component_kind"] = ckind
            data["review_evolution"]["expansion_requests"].append(
                {
                    "id": "AIR-EXP-090",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "medium",
                    "target": {
                        "domain": dec0["domain"],
                        "section": dec0["section"],
                        "question_id": dec0["id"],
                        "code_targets": [
                            {
                                "path": "src/engine.hpp",
                                "symbol": "ns::Engine::step",
                                "lines": "10-25",
                                "kind": ckind,
                            }
                        ],
                    },
                    "request": {
                        "title": "Inspect component",
                        "description": "Check parsed component identity.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Inspect"],
                    "created_at": "2026-12-16T10:00:00Z",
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
                }
            )
            data["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-090",
                    "title": "Engine step walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-090",
                    "summary": "Component walkthrough.",
                    "targets": [
                        {
                            "path": "src/engine.hpp",
                            "symbol": "ns::Engine::step",
                            "lines": "10-25",
                            "kind": ckind,
                        }
                    ],
                    "annotations": [
                        {
                            "id": "ANN-090",
                            "path": "src/engine.hpp",
                            "symbol": "ns::Engine::step",
                            "component_kind": ckind,
                            "lines": "10-25",
                            "code": "void step() {}",
                            "explanation": "Runs one step.",
                        }
                    ],
                }
            ]
            self.assertEqual(
                validate_review_data(data), [], f"failed for kind={ckind!r}"
            )

        # Invalid component_kind / kind values fail schema validation
        bad_ev_kind = _load_sample()
        bad_ev_kind["decisions"][0]["evidence"][0]["component_kind"] = "widget"
        self.assertIn(
            "schema_error", {f.code for f in validate_review_data(bad_ev_kind)}
        )

        bad_ct_kind = _load_sample()
        bad_ct_kind["review_evolution"]["expansion_requests"][0]["target"][
            "code_targets"
        ] = [{"path": "src/a.py", "kind": "widget"}]
        self.assertIn(
            "schema_error", {f.code for f in validate_review_data(bad_ct_kind)}
        )

        # Invalid component_kind on annotation and kind on walkthrough target
        bad_ann_kind = _load_sample()
        dec0 = bad_ann_kind["decisions"][0]
        bad_ann_kind["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-092",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "low",
                "target": {
                    "domain": dec0["domain"],
                    "section": dec0["section"],
                    "question_id": dec0["id"],
                    "code_targets": [{"path": "src/a.c", "kind": "struct"}],
                },
                "request": {
                    "title": "Inspect struct",
                    "description": "Inspect.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["Inspect"],
                "created_at": "2026-12-16T10:00:00Z",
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
            }
        )
        bad_ann_kind["code_walkthroughs"] = [
            {
                "id": "AIR-CW-092",
                "title": "Struct walkthrough",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-092",
                "summary": "Walkthrough.",
                "targets": [{"path": "src/a.c", "kind": "struct"}],
                "annotations": [
                    {
                        "id": "ANN-092",
                        "path": "src/a.c",
                        "symbol": "Packet",
                        "component_kind": "widget",
                        "lines": "1-4",
                        "code": "struct Packet { int x; };",
                        "explanation": "Packet layout.",
                    }
                ],
            }
        ]
        self.assertIn(
            "schema_error", {f.code for f in validate_review_data(bad_ann_kind)}
        )

        bad_wt_kind = copy.deepcopy(bad_ann_kind)
        bad_wt_kind["code_walkthroughs"][0]["annotations"][0][
            "component_kind"
        ] = "struct"
        bad_wt_kind["code_walkthroughs"][0]["targets"][0]["kind"] = "widget"
        self.assertIn(
            "schema_error", {f.code for f in validate_review_data(bad_wt_kind)}
        )

        # Blank, padded, or multi-line symbols fail everywhere
        for bad_sym in ("", "   ", " Foo", "Foo ", "Foo\nBar"):
            bad_s = _load_sample()
            bad_s["decisions"][0]["evidence"][0]["symbol"] = bad_sym
            self.assertIn(
                "schema_error", {f.code for f in validate_review_data(bad_s)}
            )
            bad_ct_s = copy.deepcopy(bad_ann_kind)
            bad_ct_s["code_walkthroughs"][0]["annotations"][0][
                "component_kind"
            ] = "struct"
            bad_ct_s["code_walkthroughs"][0]["targets"][0]["symbol"] = bad_sym
            self.assertIn(
                "schema_error", {f.code for f in validate_review_data(bad_ct_s)}
            )
            bad_ann_s = copy.deepcopy(bad_ann_kind)
            bad_ann_s["code_walkthroughs"][0]["annotations"][0][
                "component_kind"
            ] = "struct"
            bad_ann_s["code_walkthroughs"][0]["annotations"][0]["symbol"] = (
                bad_sym
            )
            self.assertIn(
                "schema_error",
                {f.code for f in validate_review_data(bad_ann_s)},
            )
            sem_f: list[Any] = []
            _check_symbol_field(
                bad_sym, "decisions[0].evidence[0].symbol", sem_f
            )
            self.assertEqual([f.code for f in sem_f], ["invalid_symbol"])

        # Qualified Python, C/C++, and macro symbols pass
        for good_sym in (
            "Outer.Inner.run",
            "ns::Box::get",
            "MAX_BUFFER_SIZE",
            "project(pulse_telemetry)",
            None,
        ):
            ok_s = _load_sample()
            ok_s["decisions"][0]["evidence"][0]["symbol"] = good_sym
            self.assertEqual(validate_review_data(ok_s), [])

        # Existing sample-review.yaml without component_kind remains valid
        sample = _load_sample()
        for dec in sample["decisions"]:
            for ev in dec["evidence"]:
                self.assertNotIn("component_kind", ev)
        self.assertEqual(validate_review_data(sample), [])

    def test_line_range_single_range_and_start_le_end_validation(self) -> None:
        # Valid single-line, equal-bound, and ordered ranges pass
        for valid_range in ("1", "42", "10-10", "10-45", None):
            ok_data = _load_sample()
            ok_data["decisions"][0]["evidence"][0]["lines"] = valid_range
            self.assertEqual(
                validate_review_data(ok_data),
                [],
                f"expected valid range {valid_range!r}",
            )

        # Zero-based, malformed, and comma-separated multi-ranges fail schema
        for bad_fmt in ("0", "0-5", "1-0", "1-5,10-15", "1-5, 10-15", "abc"):
            bad_data = _load_sample()
            bad_data["decisions"][0]["evidence"][0]["lines"] = bad_fmt
            self.assertIn(
                "schema_error",
                {f.code for f in validate_review_data(bad_data)},
                f"expected schema_error for {bad_fmt!r}",
            )
            sem_f: list[Any] = []
            _check_line_range(bad_fmt, "decisions[0].evidence[0].lines", sem_f)
            self.assertEqual([f.code for f in sem_f], ["invalid_line_range"])

        # Reversed ranges (start > end) fail semantic check at all 7 locations
        def _with_walkthrough_and_conformance() -> dict[str, Any]:
            d = _make_approved_review()
            dec0 = d["decisions"][0]
            d["review_evolution"]["expansion_requests"].append(
                {
                    "id": "AIR-EXP-091",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "low",
                    "target": {
                        "domain": dec0["domain"],
                        "section": dec0["section"],
                        "question_id": dec0["id"],
                        "code_targets": [
                            {
                                "path": "src/a.cpp",
                                "symbol": "run",
                                "lines": "10-20",
                                "kind": "function",
                            }
                        ],
                    },
                    "request": {
                        "title": "Drill down",
                        "description": "Inspect run.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["Inspect"],
                    "created_at": "2026-12-16T10:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Done.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            )
            d["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-091",
                    "title": "Run walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-091",
                    "summary": "Walkthrough.",
                    "targets": [
                        {
                            "path": "src/a.cpp",
                            "symbol": "run",
                            "lines": "10-20",
                            "kind": "function",
                        }
                    ],
                    "annotations": [
                        {
                            "id": "ANN-091",
                            "path": "src/a.cpp",
                            "symbol": "run",
                            "component_kind": "function",
                            "lines": "10-20",
                            "code": "void run() {}",
                            "explanation": "Runs.",
                        }
                    ],
                }
            ]
            d["implementation_verification"] = {
                "status": "in_progress",
                "verified_at": None,
                "conformance_records": [
                    {
                        "decision_id": dec0["id"],
                        "status": "implemented",
                        "evidence": [
                            {
                                "path": "src/a.cpp",
                                "lines": "10-20",
                                "symbol": "run",
                                "component_kind": "function",
                                "kind": "source",
                                "summary": "Implemented.",
                            }
                        ],
                        "notes": "Verified.",
                    }
                ],
            }
            d["review"]["integrity"]["content_sha256"] = compute_content_sha256(
                d
            )
            return d

        base = _with_walkthrough_and_conformance()
        self.assertEqual(validate_review_data(base), [])

        mutators = [
            (
                "domains[0].knowledge_checks[0].evidence[0].lines",
                lambda d: d["domains"][0]["knowledge_checks"][0]["evidence"][
                    0
                ].__setitem__("lines", "20-10"),
            ),
            (
                "decisions[0].evidence[0].lines",
                lambda d: d["decisions"][0]["evidence"][0].__setitem__(
                    "lines", "45-10"
                ),
            ),
            (
                "uncertainty_register[0].evidence_examined[0].lines",
                lambda d: d["uncertainty_register"][0]["evidence_examined"][
                    0
                ].__setitem__("lines", "15-5"),
            ),
            (
                (
                    "implementation_verification.conformance_records[0]"
                    ".evidence[0].lines"
                ),
                lambda d: d["implementation_verification"][
                    "conformance_records"
                ][0]["evidence"][0].__setitem__("lines", "25-24"),
            ),
            (
                (
                    "review_evolution.expansion_requests[1].target"
                    ".code_targets[0].lines"
                ),
                lambda d: d["review_evolution"]["expansion_requests"][1][
                    "target"
                ]["code_targets"][0].__setitem__("lines", "30-10"),
            ),
            (
                "code_walkthroughs[0].targets[0].lines",
                lambda d: d["code_walkthroughs"][0]["targets"][0].__setitem__(
                    "lines", "50-49"
                ),
            ),
            (
                "code_walkthroughs[0].annotations[0].lines",
                lambda d: d["code_walkthroughs"][0]["annotations"][
                    0
                ].__setitem__("lines", "12-8"),
            ),
        ]
        for expected_loc, mutate in mutators:
            rev = copy.deepcopy(base)
            mutate(rev)
            rev["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(rev)
            )
            findings = validate_review_data(rev)
            self.assertTrue(
                any(
                    f.code == "invalid_line_range"
                    and f.location == expected_loc
                    for f in findings
                ),
                f"expected invalid_line_range at {expected_loc}, got "
                f"{findings}",
            )

    def test_repo_evidence_paths_and_line_limits_all_locations(self) -> None:
        d = _make_approved_review()
        dec0 = d["decisions"][0]
        d["review_evolution"]["expansion_requests"].append(
            {
                "id": "AIR-EXP-092",
                "type": "drill_down_code",
                "kind": "expansion",
                "priority": "low",
                "target": {
                    "domain": dec0["domain"],
                    "section": dec0["section"],
                    "question_id": dec0["id"],
                    "code_targets": [
                        {
                            "path": "src/a.cpp",
                            "symbol": "run",
                            "lines": "1-10",
                            "kind": "function",
                        }
                    ],
                },
                "request": {
                    "title": "Drill down",
                    "description": "Inspect run.",
                    "drill_down_mode": "line_by_line",
                },
                "requested_actions": ["Inspect"],
                "created_at": "2026-12-16T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Done.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            }
        )
        d["code_walkthroughs"] = [
            {
                "id": "AIR-CW-092",
                "title": "Run walkthrough",
                "mode": "line_by_line",
                "expansion_request_id": "AIR-EXP-092",
                "summary": "Walkthrough.",
                "targets": [
                    {
                        "path": "src/a.cpp",
                        "symbol": "run",
                        "lines": "1-10",
                        "kind": "function",
                    }
                ],
                "annotations": [
                    {
                        "id": "ANN-092",
                        "path": "src/a.cpp",
                        "symbol": "run",
                        "component_kind": "function",
                        "lines": "1-10",
                        "code": "void run() {}",
                        "explanation": "Runs.",
                    }
                ],
            }
        ]
        d["implementation_verification"] = {
            "status": "in_progress",
            "verified_at": None,
            "conformance_records": [
                {
                    "decision_id": dec0["id"],
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/a.cpp",
                            "lines": "1-10",
                            "symbol": "run",
                            "component_kind": "function",
                            "kind": "source",
                            "summary": "Implemented.",
                        }
                    ],
                    "notes": "Verified.",
                }
            ],
        }
        d["review"]["integrity"]["content_sha256"] = compute_content_sha256(d)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "target"
            repo.mkdir()

            # Create every cited file and src/a.cpp with exact line counts
            cited_files = {
                "CMakeLists.txt": 50,
                "src/runtime/event_loop.cpp": 200,
                "src/runtime/metrics.hpp": 100,
                "src/parser/json_frame.cpp": 120,
                "src/storage/sqlite_store.cpp": 140,
                "docs/architecture.md": 60,
                "docs/storage.md": 60,
                "src/a.cpp": 10,
                "src/empty.cpp": 0,
            }
            for rel, count in cited_files.items():
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                content = (
                    "\n".join(f"// line {i}" for i in range(1, count + 1))
                    + "\n"
                    if count > 0
                    else ""
                )
                fp.write_text(content, encoding="utf-8")

            # Inside symlink and directory without lines are valid
            (repo / "src" / "alias.cpp").symlink_to("a.cpp")
            (repo / "src" / "loop_a.cpp").symlink_to("loop_b.cpp")
            (repo / "src" / "loop_b.cpp").symlink_to("loop_a.cpp")
            outside = root / "outside.txt"
            outside.write_text("secret\n", encoding="utf-8")
            (repo / "src" / "escape.cpp").symlink_to(outside)

            # All valid paths and exact-bound line ranges (1-10 on 10-line file)
            self.assertEqual(validate_review_data(d, repo=repo), [])

            # Directory with lines=None and internal symlink pass
            dir_ok = copy.deepcopy(d)
            dir_ok["decisions"][0]["evidence"][0]["path"] = "src"
            dir_ok["decisions"][0]["evidence"][0]["lines"] = None
            dir_ok["code_walkthroughs"][0]["targets"][0]["path"] = (
                "src/alias.cpp"
            )
            dir_ok["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(dir_ok)
            )
            self.assertEqual(validate_review_data(dir_ok, repo=repo), [])

            # Missing repository root raises FileNotFoundError and CLI returns 2
            missing_repo = root / "no-such-repo"
            with self.assertRaises(FileNotFoundError):
                validate_review_data(d, repo=missing_repo)

            yaml_path = root / "review.yaml"
            yaml_path.write_text(
                yaml.safe_dump(d, sort_keys=False), encoding="utf-8"
            )
            self.assertEqual(main([str(yaml_path), "--repo", str(repo)]), 0)
            self.assertEqual(
                main([str(yaml_path), "--repo", str(missing_repo)]),
                2,
            )

            # Missing path fails at all 7 locations
            missing_mutators = [
                (
                    "domains[0].knowledge_checks[0].evidence[0].path",
                    lambda rev: rev["domains"][0]["knowledge_checks"][0][
                        "evidence"
                    ][0].__setitem__("path", "src/missing_kc.cpp"),
                ),
                (
                    "decisions[0].evidence[0].path",
                    lambda rev: rev["decisions"][0]["evidence"][0].__setitem__(
                        "path", "src/missing_dec.cpp"
                    ),
                ),
                (
                    "uncertainty_register[0].evidence_examined[0].path",
                    lambda rev: rev["uncertainty_register"][0][
                        "evidence_examined"
                    ][0].__setitem__("path", "docs/missing_unc.md"),
                ),
                (
                    (
                        "review_evolution.expansion_requests[1].target"
                        ".code_targets[0].path"
                    ),
                    lambda rev: rev["review_evolution"]["expansion_requests"][
                        1
                    ]["target"]["code_targets"][0].__setitem__(
                        "path", "src/missing_ct.cpp"
                    ),
                ),
                (
                    "code_walkthroughs[0].targets[0].path",
                    lambda rev: rev["code_walkthroughs"][0]["targets"][
                        0
                    ].__setitem__("path", "src/missing_cw_target.cpp"),
                ),
                (
                    "code_walkthroughs[0].annotations[0].path",
                    lambda rev: rev["code_walkthroughs"][0]["annotations"][
                        0
                    ].__setitem__("path", "src/missing_ann.cpp"),
                ),
                (
                    (
                        "implementation_verification.conformance_records[0]"
                        ".evidence[0].path"
                    ),
                    lambda rev: rev["implementation_verification"][
                        "conformance_records"
                    ][0]["evidence"][0].__setitem__(
                        "path", "src/missing_conf.cpp"
                    ),
                ),
            ]
            for expected_loc, mutate in missing_mutators:
                rev = copy.deepcopy(d)
                mutate(rev)
                rev["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(rev)
                )
                findings = validate_review_data(rev, repo=repo)
                self.assertTrue(
                    any(
                        f.code == "missing_repo_path"
                        and f.location == expected_loc
                        for f in findings
                    ),
                    f"expected missing_repo_path at {expected_loc}, got "
                    f"{findings}",
                )

            # Out-of-bounds line range fails at all 7 locations
            oob_mutators = [
                (
                    "domains[0].knowledge_checks[0].evidence[0].lines",
                    lambda rev: rev["domains"][0]["knowledge_checks"][0][
                        "evidence"
                    ][0].__setitem__("lines", "1-201"),
                ),
                (
                    "decisions[0].evidence[0].lines",
                    lambda rev: rev["decisions"][0]["evidence"][0].__setitem__(
                        "lines", "51"
                    ),
                ),
                (
                    "uncertainty_register[0].evidence_examined[0].lines",
                    lambda rev: rev["uncertainty_register"][0][
                        "evidence_examined"
                    ][0].__setitem__("lines", "1-61"),
                ),
                (
                    (
                        "review_evolution.expansion_requests[1].target"
                        ".code_targets[0].lines"
                    ),
                    lambda rev: rev["review_evolution"]["expansion_requests"][
                        1
                    ]["target"]["code_targets"][0].__setitem__("lines", "1-11"),
                ),
                (
                    "code_walkthroughs[0].targets[0].lines",
                    lambda rev: rev["code_walkthroughs"][0]["targets"][
                        0
                    ].__setitem__("lines", "11-12"),
                ),
                (
                    "code_walkthroughs[0].annotations[0].lines",
                    lambda rev: rev["code_walkthroughs"][0]["annotations"][
                        0
                    ].__setitem__("lines", "5-11"),
                ),
                (
                    (
                        "implementation_verification.conformance_records[0]"
                        ".evidence[0].lines"
                    ),
                    lambda rev: rev["implementation_verification"][
                        "conformance_records"
                    ][0]["evidence"][0].__setitem__("lines", "1-11"),
                ),
            ]
            for expected_loc, mutate in oob_mutators:
                rev = copy.deepcopy(d)
                mutate(rev)
                rev["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(rev)
                )
                findings = validate_review_data(rev, repo=repo)
                self.assertTrue(
                    any(
                        f.code == "line_range_out_of_bounds"
                        and f.location == expected_loc
                        for f in findings
                    ),
                    f"expected line_range_out_of_bounds at {expected_loc}, "
                    f"got {findings}",
                )

            # Empty (0-line) file fails line_range_out_of_bounds
            empty_rev = copy.deepcopy(d)
            empty_rev["decisions"][0]["evidence"][0]["path"] = "src/empty.cpp"
            empty_rev["decisions"][0]["evidence"][0]["lines"] = "1"
            empty_rev["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(empty_rev)
            )
            self.assertIn(
                "line_range_out_of_bounds",
                {f.code for f in validate_review_data(empty_rev, repo=repo)},
            )

            # Directory with explicit line range fails line_range_on_directory
            dir_lines = copy.deepcopy(d)
            dir_lines["decisions"][0]["evidence"][0]["path"] = "src"
            dir_lines["decisions"][0]["evidence"][0]["lines"] = "1-2"
            dir_lines["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(dir_lines)
            )
            self.assertIn(
                "line_range_on_directory",
                {f.code for f in validate_review_data(dir_lines, repo=repo)},
            )

            # Blank path fails blank_evidence_path
            blank_rev = copy.deepcopy(d)
            blank_rev["decisions"][0]["evidence"][0]["path"] = "   "
            blank_rev["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(blank_rev)
            )
            self.assertIn(
                "blank_evidence_path",
                {f.code for f in validate_review_data(blank_rev, repo=repo)},
            )

            # Absolute path, .. traversal, and escaping symlink fail
            for bad_path in (
                str(outside),
                "../outside.txt",
                "src/escape.cpp",
            ):
                esc_rev = copy.deepcopy(d)
                esc_rev["decisions"][0]["evidence"][0]["path"] = bad_path
                esc_rev["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(esc_rev)
                )
                self.assertIn(
                    "path_outside_repo",
                    {f.code for f in validate_review_data(esc_rev, repo=repo)},
                    f"expected path_outside_repo for {bad_path!r}",
                )

            # Embedded NUL byte and symlink loop report invalid_repo_path
            for bad_resolve in ("src/bad\x00.cpp", "src/loop_a.cpp"):
                inv_rev = copy.deepcopy(d)
                inv_rev["decisions"][0]["evidence"][0]["path"] = bad_resolve
                inv_rev["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(inv_rev)
                )
                inv_findings = validate_review_data(inv_rev, repo=repo)
                self.assertTrue(
                    any(
                        f.code == "invalid_repo_path"
                        and f.location == "decisions[0].evidence[0].path"
                        for f in inv_findings
                    ),
                    f"expected invalid_repo_path for {bad_resolve!r}, "
                    f"got {inv_findings}",
                )

            # OSError while reading target file reports invalid_repo_path
            orig_read_text = Path.read_text

            def _deny_cmake(self_path: Path, *args: Any, **kwargs: Any) -> str:
                if self_path.name == "CMakeLists.txt":
                    raise PermissionError("read denied")
                return orig_read_text(self_path, *args, **kwargs)

            with mock.patch.object(Path, "read_text", _deny_cmake):
                unreadable_findings = validate_review_data(d, repo=repo)
            self.assertTrue(
                any(
                    f.code == "invalid_repo_path"
                    and f.location == "decisions[0].evidence[0].path"
                    for f in unreadable_findings
                ),
                f"expected invalid_repo_path on read error, got "
                f"{unreadable_findings}",
            )

            # CLI --repo --json exits 1 with structured findings
            bad_cli_rev = copy.deepcopy(d)
            bad_cli_rev["decisions"][0]["evidence"][0]["path"] = (
                "src/does_not_exist.cpp"
            )
            bad_cli_rev["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(bad_cli_rev)
            )
            bad_yaml = root / "bad-repo-review.yaml"
            bad_yaml.write_text(
                yaml.safe_dump(bad_cli_rev, sort_keys=False), encoding="utf-8"
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_bad = main([str(bad_yaml), "--repo", str(repo), "--json"])
            self.assertEqual(rc_bad, 1)
            report = json.loads(buf.getvalue())
            self.assertFalse(report["valid"])
            self.assertTrue(
                any(
                    f["code"] == "missing_repo_path"
                    and f["location"] == "decisions[0].evidence[0].path"
                    for f in report["findings"]
                )
            )

    def _make_raaml_review(self) -> dict[str, Any]:
        """Build a valid review containing raaml_fta and raaml_fmea items."""
        d = _make_approved_review()
        dec0 = d["decisions"][0]
        d["review_evolution"]["expansion_requests"].extend(
            [
                {
                    "id": "AIR-EXP-101",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "medium",
                    "target": {
                        "domain": dec0["domain"],
                        "section": dec0["section"],
                        "question_id": dec0["id"],
                        "code_targets": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::tick",
                                "lines": "1-10",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "Walkthrough event loop",
                        "description": "Examine tick.",
                        "drill_down_mode": "function_overview",
                    },
                    "requested_actions": ["Examine"],
                    "created_at": "2026-12-17T08:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Done.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
                {
                    "id": "AIR-EXP-102",
                    "type": "raaml_fta",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": dec0["domain"],
                        "section": dec0["section"],
                        "question_id": dec0["id"],
                        "code_targets": [
                            {
                                "path": "src/runtime/event_loop.cpp",
                                "symbol": "EventLoop::tick",
                                "lines": "1-20",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "FTA for event loop stall",
                        "description": "Assess stall causes and controls.",
                        "raaml_request": {
                            "unwanted_event": "Event loop permanent stall",
                            "component_name": "event-loop",
                            "subdir": "fta/event-loop-stall",
                            "controls_to_examine": [
                                "Watchdog timeout",
                                "Non-blocking socket I/O",
                            ],
                        },
                    },
                    "requested_actions": ["Run RAAML FTA"],
                    "created_at": "2026-12-17T08:05:00Z",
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
                    "id": "AIR-EXP-103",
                    "type": "raaml_fmea",
                    "kind": "expansion",
                    "priority": "medium",
                    "target": {
                        "domain": dec0["domain"],
                        "section": dec0["section"],
                        "question_id": dec0["id"],
                        "code_targets": [
                            {
                                "path": "src/storage/sqlite_store.cpp",
                                "symbol": "SqliteStore::commit",
                                "lines": "1-15",
                                "kind": "method",
                            }
                        ],
                    },
                    "request": {
                        "title": "FMEA for SQLite store",
                        "description": "Examine store failure modes.",
                        "raaml_request": {
                            "component_name": "sqlite-store",
                            "subdir": "fmea/sqlite-store",
                            "failure_modes": [
                                "LossOfFunction",
                                "DelayedFunction",
                            ],
                            "rpn_scale_note": "1-10 SEV/DET, 0-1 OCC.",
                        },
                    },
                    "requested_actions": ["Run RAAML FMEA"],
                    "created_at": "2026-12-17T08:10:00Z",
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
        d["code_walkthroughs"] = [
            {
                "id": "AIR-CW-101",
                "title": "Event loop overview",
                "mode": "function_overview",
                "expansion_request_id": "AIR-EXP-101",
                "summary": "Overview of EventLoop::tick.",
                "targets": [
                    {
                        "path": "src/runtime/event_loop.cpp",
                        "symbol": "EventLoop::tick",
                        "lines": "1-10",
                        "kind": "method",
                    }
                ],
            }
        ]
        d["raaml_analyses"] = [
            {
                "id": "AIR-RAAML-001",
                "title": "Event loop stall FTA",
                "analysis_type": "fta",
                "yaml_path": (
                    "docs/70-validation/raaml/fta/event-loop-stall/stall.yaml"
                ),
                "yaml_sha256": "a" * 64,
                "transfer_yaml_paths": [
                    (
                        "docs/70-validation/raaml/fta/event-loop-stall/"
                        "subtrees/io-deadlock.yaml"
                    )
                ],
                "expansion_request_id": "AIR-EXP-102",
                "summary": "Fault tree for event loop stalls.",
                "unwanted_event": "Event loop permanent stall",
                "controls_assessed": ["Watchdog timeout"],
                "targets": [
                    {
                        "path": "src/runtime/event_loop.cpp",
                        "symbol": "EventLoop::tick",
                        "lines": "1-20",
                        "kind": "method",
                    }
                ],
                "related_decisions": [dec0["id"]],
                "element_links": [
                    {
                        "element_id": "loop-stall",
                        "link_text": "event loop decision",
                        "target_kind": "decision",
                        "target_id": dec0["id"],
                    },
                    {
                        "element_id": "blocking-call",
                        "link_text": "EventLoop::tick",
                        "target_kind": "walkthrough",
                        "target_id": "AIR-CW-101",
                    },
                    {
                        "element_id": "store-lock",
                        "link_text": "sqlite-store FMEA",
                        "target_kind": "raaml_analysis",
                        "target_id": "AIR-RAAML-002",
                    },
                    {
                        "element_id": "watchdog-off",
                        "link_text": "event_loop.cpp",
                        "target_kind": "component",
                        "code_target": {
                            "path": "src/runtime/event_loop.cpp",
                            "symbol": "EventLoop::tick",
                            "lines": "5-15",
                            "kind": "method",
                        },
                        "note": "Check watchdog reset.",
                    },
                ],
                "lifecycle": {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                "approvals": [
                    {
                        "id": "APP-RAAML-001",
                        "reviewer": {
                            "name": "Alice Reviewer",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-17T08:30:00Z",
                        "approved_in_version": "1.0",
                        "item_sha256": "b" * 64,
                    }
                ],
                "comments": [
                    {
                        "id": "CMT-RAAML-001",
                        "author": {
                            "name": "Alice Reviewer",
                            "email": "alice@example.com",
                        },
                        "created_at": "2026-12-17T08:25:00Z",
                        "text": "Watchdog control verified.",
                    }
                ],
            },
            {
                "id": "AIR-RAAML-002",
                "title": "SQLite store FMEA",
                "analysis_type": "fmea",
                "yaml_path": (
                    "docs/70-validation/raaml/fmea/sqlite-store/"
                    "commit-loss.yaml"
                ),
                "expansion_request_id": "AIR-EXP-103",
                "summary": "FMEA for SqliteStore::commit loss of function.",
                "component_name": "sqlite-store",
                "targets": [
                    {
                        "path": "src/storage/sqlite_store.cpp",
                        "symbol": "SqliteStore::commit",
                        "lines": "1-15",
                        "kind": "method",
                    }
                ],
                "related_decisions": [dec0["id"]],
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                },
                "approvals": [],
                "comments": [],
            },
        ]
        d["review"]["integrity"]["content_sha256"] = compute_content_sha256(d)
        return d

    def test_raaml_schema_valid_and_strict_rejections(self) -> None:
        base = self._make_raaml_review()
        self.assertEqual(validate_review_data(base), [])

        # Missing or null raaml_request on raaml_fta and raaml_fmea fails
        for exp_idx in (-2, -1):
            for mode in ("omit", "null"):
                bad_rr = copy.deepcopy(base)
                req_obj = bad_rr["review_evolution"]["expansion_requests"][
                    exp_idx
                ]["request"]
                if mode == "omit":
                    del req_obj["raaml_request"]
                else:
                    req_obj["raaml_request"] = None
                bad_rr["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(bad_rr)
                )
                self.assertTrue(
                    any(
                        f.code == "schema_error"
                        for f in validate_review_data(bad_rr)
                    ),
                    f"expected schema_error for idx={exp_idx}, mode={mode}",
                )

        # raaml_analysis allOf approval and superseded guards fail schema
        lc_bad_cases = [
            (
                {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                [],
            ),
            (
                {
                    "review_status": "unreviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                },
                base["raaml_analyses"][0]["approvals"],
            ),
            (
                {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": None,
                },
                base["raaml_analyses"][0]["approvals"],
            ),
            (
                {
                    "review_status": "superseded",
                    "approval_status": "pending",
                    "approved_in_version": None,
                },
                [],
            ),
            (
                {
                    "review_status": "reviewed",
                    "approval_status": "superseded",
                    "approved_in_version": None,
                },
                [],
            ),
        ]
        for bad_lc_obj, bad_apps in lc_bad_cases:
            c = copy.deepcopy(base)
            c["raaml_analyses"][0]["lifecycle"] = bad_lc_obj
            c["raaml_analyses"][0]["approvals"] = copy.deepcopy(bad_apps)
            c["review"]["integrity"]["content_sha256"] = compute_content_sha256(
                c
            )
            self.assertTrue(
                any(f.code == "schema_error" for f in validate_review_data(c)),
                f"expected schema_error for lifecycle={bad_lc_obj}",
            )

        # raaml_approval with status=approved and approved_in_version=None fails
        null_app_ver = copy.deepcopy(base)
        null_app_ver["raaml_analyses"][0]["approvals"][0][
            "approved_in_version"
        ] = None
        null_app_ver["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(null_app_ver)
        )
        self.assertTrue(
            any(
                f.code == "schema_error"
                for f in validate_review_data(null_app_ver)
            )
        )

        # Missing unwanted_event on raaml_fta fails schema
        no_ev = copy.deepcopy(base)
        del no_ev["review_evolution"]["expansion_requests"][-2]["request"][
            "raaml_request"
        ]["unwanted_event"]
        no_ev["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            no_ev
        )
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(no_ev))
        )

        # Missing component_name on raaml_fmea fails schema
        no_comp = copy.deepcopy(base)
        del no_comp["review_evolution"]["expansion_requests"][-1]["request"][
            "raaml_request"
        ]["component_name"]
        no_comp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(no_comp)
        )
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(no_comp))
        )

        # Unknown key on raaml_analysis fails closed schema
        extra_key = copy.deepcopy(base)
        extra_key["raaml_analyses"][0]["extra_field"] = "nope"
        extra_key["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(extra_key)
        )
        self.assertTrue(
            any(
                f.code == "schema_error"
                for f in validate_review_data(extra_key)
            )
        )

        # Invalid failure mode enum fails schema
        bad_fm = copy.deepcopy(base)
        bad_fm["review_evolution"]["expansion_requests"][-1]["request"][
            "raaml_request"
        ]["failure_modes"] = ["MadeUpMode"]
        bad_fm["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_fm)
        )
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(bad_fm))
        )

        # Invalid subdir patterns fail schema
        for bad_sub in ("../escape", "/fta/a", "FTA/Upper", "fta/./a"):
            bad_sd = copy.deepcopy(base)
            bad_sd["review_evolution"]["expansion_requests"][-2]["request"][
                "raaml_request"
            ]["subdir"] = bad_sub
            bad_sd["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(bad_sd)
            )
            self.assertTrue(
                any(
                    f.code == "schema_error"
                    for f in validate_review_data(bad_sd)
                ),
                f"expected schema_error for subdir '{bad_sub}'",
            )

        # Invalid symbol with leading space on targets and element_links fails
        bad_sym = copy.deepcopy(base)
        bad_sym["raaml_analyses"][0]["targets"][0]["symbol"] = " bad"
        bad_sym["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_sym)
        )
        self.assertTrue(
            any(f.code == "schema_error" for f in validate_review_data(bad_sym))
        )
        bad_esym = copy.deepcopy(base)
        bad_esym["raaml_analyses"][0]["element_links"][-1]["code_target"][
            "symbol"
        ] = " bad"
        bad_esym["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_esym)
        )
        self.assertTrue(
            any(
                f.code == "schema_error" for f in validate_review_data(bad_esym)
            )
        )

        # element_link with target_kind=component missing code_target fails
        bad_link = copy.deepcopy(base)
        bad_link["raaml_analyses"][0]["element_links"][-1] = {
            "element_id": "watchdog-off",
            "link_text": "event_loop.cpp",
            "target_kind": "component",
            "target_id": "AIR-CW-101",
        }
        bad_link["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_link)
        )
        self.assertTrue(
            any(
                f.code == "schema_error" for f in validate_review_data(bad_link)
            )
        )

        # element_link for decision/walkthrough/raaml_analysis rejects missing
        # target_id or non-null code_target
        for kind in ("decision", "walkthrough", "raaml_analysis"):
            no_tid = copy.deepcopy(base)
            no_tid["raaml_analyses"][0]["element_links"][0] = {
                "element_id": "loop-stall",
                "link_text": "x",
                "target_kind": kind,
            }
            no_tid["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(no_tid)
            )
            self.assertTrue(
                any(
                    f.code == "schema_error"
                    for f in validate_review_data(no_tid)
                ),
                f"expected schema_error for missing target_id ({kind})",
            )

            with_ct = copy.deepcopy(base)
            with_ct["raaml_analyses"][0]["element_links"][0] = {
                "element_id": "loop-stall",
                "link_text": "x",
                "target_kind": kind,
                "target_id": base["decisions"][0]["id"],
                "code_target": {"path": "src/runtime/event_loop.cpp"},
            }
            with_ct["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(with_ct)
            )
            self.assertTrue(
                any(
                    f.code == "schema_error"
                    for f in validate_review_data(with_ct)
                ),
                f"expected schema_error for non-null code_target ({kind})",
            )

    def test_raaml_semantic_paths_links_and_approvals(self) -> None:
        base = self._make_raaml_review()

        # Non-RAAML request setting raaml_request fails
        unexp_req = copy.deepcopy(base)
        unexp_req["review_evolution"]["expansion_requests"][-3]["request"][
            "raaml_request"
        ] = {"component_name": "loop"}
        unexp_req["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(unexp_req)
        )
        self.assertTrue(
            any(
                f.code == "unexpected_raaml_request"
                for f in validate_review_data(unexp_req)
            )
        )

        # FTA expansion request with FMEA-only fields fails
        fta_fmea = copy.deepcopy(base)
        fta_fmea["review_evolution"]["expansion_requests"][-2]["request"][
            "raaml_request"
        ]["failure_modes"] = ["LossOfFunction"]
        fta_fmea["review_evolution"]["expansion_requests"][-2]["request"][
            "raaml_request"
        ]["rpn_scale_note"] = "1-10"
        fta_fmea["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(fta_fmea)
        )
        fta_fmea_findings = validate_review_data(fta_fmea)
        self.assertEqual(
            sum(
                1
                for f in fta_fmea_findings
                if f.code == "unexpected_fmea_request_field"
            ),
            2,
        )

        # FMEA expansion request setting FTA-only unwanted_event fails
        fmea_fta = copy.deepcopy(base)
        fmea_fta["review_evolution"]["expansion_requests"][-1]["request"][
            "raaml_request"
        ]["unwanted_event"] = "Should not be on FMEA"
        fmea_fta["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(fmea_fta)
        )
        self.assertTrue(
            any(
                f.code == "unexpected_fta_request_field"
                for f in validate_review_data(fmea_fta)
            )
        )

        # Whitespace-only raaml_request fields fail with blank_raaml_field
        blank_req = copy.deepcopy(base)
        blank_req["review_evolution"]["expansion_requests"][-2]["request"][
            "raaml_request"
        ]["unwanted_event"] = "   "
        blank_req["review_evolution"]["expansion_requests"][-2]["request"][
            "raaml_request"
        ]["controls_to_examine"] = ["   "]
        blank_req["review_evolution"]["expansion_requests"][-1]["request"][
            "raaml_request"
        ]["component_name"] = "   "
        blank_req["review_evolution"]["expansion_requests"][-1]["request"][
            "raaml_request"
        ]["rpn_scale_note"] = "   "
        blank_req["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(blank_req)
        )
        blank_findings = validate_review_data(blank_req)
        self.assertEqual(
            sum(1 for f in blank_findings if f.code == "blank_raaml_field"),
            4,
            f"expected 4 blank_raaml_field findings, got {blank_findings}",
        )

        # Unknown expansion_request_id fails with unknown_expansion_ref
        unk_exp = copy.deepcopy(base)
        unk_exp["raaml_analyses"][0]["expansion_request_id"] = "AIR-EXP-999"
        unk_exp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(unk_exp)
        )
        self.assertTrue(
            any(
                f.code == "unknown_expansion_ref"
                for f in validate_review_data(unk_exp)
            )
        )

        # Mismatched expansion request type (fta -> raaml_fmea) fails
        bad_exp = copy.deepcopy(base)
        bad_exp["raaml_analyses"][0]["expansion_request_id"] = "AIR-EXP-103"
        bad_exp["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_exp)
        )
        self.assertTrue(
            any(
                f.code == "invalid_raaml_expansion_type"
                for f in validate_review_data(bad_exp)
            )
        )

        # YAML path directly in docs/70-validation/raaml/ (no subdir) fails
        flat_path = copy.deepcopy(base)
        flat_path["raaml_analyses"][0]["yaml_path"] = (
            "docs/70-validation/raaml/stall.yaml"
        )
        flat_path["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(flat_path)
        )
        self.assertTrue(
            any(
                f.code == "schema_error"
                for f in validate_review_data(flat_path)
            )
        )

        # YAML path with .. traversal inside docs/70-validation/raaml/ fails
        dotdot = copy.deepcopy(base)
        dotdot["raaml_analyses"][0]["yaml_path"] = (
            "docs/70-validation/raaml/fta/../../air/leak.yaml"
        )
        dotdot["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(dotdot)
        )
        self.assertTrue(
            any(
                f.code == "invalid_raaml_yaml_path"
                for f in validate_review_data(dotdot)
            )
        )

        # FMEA setting transfer_yaml_paths fails
        fmea_tx = copy.deepcopy(base)
        fmea_tx["raaml_analyses"][1]["transfer_yaml_paths"] = [
            "docs/70-validation/raaml/fmea/sqlite-store/sub.yaml"
        ]
        fmea_tx["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(fmea_tx)
        )
        self.assertTrue(
            any(
                f.code == "unexpected_transfer_yaml_paths"
                for f in validate_review_data(fmea_tx)
            )
        )

        # Duplicate transfer path fails
        dup_tx = copy.deepcopy(base)
        dup_tx["raaml_analyses"][0]["transfer_yaml_paths"].append(
            dup_tx["raaml_analyses"][0]["yaml_path"]
        )
        dup_tx["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(dup_tx)
        )
        self.assertTrue(
            any(
                f.code == "duplicate_transfer_yaml_path"
                for f in validate_review_data(dup_tx)
            )
        )

        # Duplicate AIR-RAAML ID and dangling element_links fail
        bad_refs = copy.deepcopy(base)
        bad_refs["raaml_analyses"][0]["element_links"] = [
            {
                "element_id": "e1",
                "link_text": "missing dec",
                "target_kind": "decision",
                "target_id": "AIR-UNKNOWN-999",
            },
            {
                "element_id": "e2",
                "link_text": "missing cw",
                "target_kind": "walkthrough",
                "target_id": "AIR-CW-999",
            },
            {
                "element_id": "e3",
                "link_text": "missing raaml",
                "target_kind": "raaml_analysis",
                "target_id": "AIR-RAAML-999",
            },
            {
                "element_id": "e4",
                "link_text": "self",
                "target_kind": "raaml_analysis",
                "target_id": "AIR-RAAML-001",
            },
        ]
        bad_refs["raaml_analyses"].append(
            copy.deepcopy(bad_refs["raaml_analyses"][1])
        )
        bad_refs["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_refs)
        )
        codes = {f.code for f in validate_review_data(bad_refs)}
        self.assertTrue(
            {
                "duplicate_raaml_analysis_id",
                "unknown_decision_ref",
                "unknown_walkthrough_ref",
                "unknown_raaml_ref",
                "self_reference",
            }.issubset(codes),
            f"missing expected codes in {codes}",
        )

        # Targets, related_decisions, and element_links semantic checks
        bad_meta = copy.deepcopy(base)
        bad_meta["raaml_analyses"][0]["targets"] = [
            {
                "path": "   ",
                "symbol": "EventLoop::tick",
                "lines": "20-10",
                "kind": "method",
            }
        ]
        bad_meta["raaml_analyses"][0]["related_decisions"] = ["AIR-MISSING-999"]
        bad_meta["raaml_analyses"][0]["element_links"][-1] = {
            "element_id": "watchdog-off",
            "link_text": "   ",
            "target_kind": "component",
            "code_target": {
                "path": "   ",
                "symbol": "EventLoop::tick",
                "lines": "30-5",
                "kind": "method",
            },
        }
        bad_meta["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_meta)
        )
        meta_codes = {f.code for f in validate_review_data(bad_meta)}
        self.assertTrue(
            {
                "blank_code_target_path",
                "invalid_line_range",
                "unknown_decision_ref",
                "blank_raaml_field",
            }.issubset(meta_codes),
            f"missing expected semantic codes in {meta_codes}",
        )

        # Pending RAAML analysis with approved entry or unknown version fails
        bad_app = copy.deepcopy(base)
        bad_app["raaml_analyses"][1]["approvals"] = [
            {
                "id": "APP-RAAML-BAD",
                "reviewer": {
                    "name": "Bob Reviewer",
                    "email": "bob@example.com",
                },
                "status": "approved",
                "decided_at": "2026-12-17T08:30:00Z",
                "approved_in_version": "9.9",
            }
        ]
        bad_app["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_app)
        )
        app_codes = {f.code for f in validate_review_data(bad_app)}
        self.assertIn("unexpected_raaml_approval", app_codes)
        self.assertIn("unknown_version_ref", app_codes)

        # Comments, approvals, and lifecycle edge cases on RAAML analyses
        bad_lc = copy.deepcopy(base)
        bad_lc["raaml_analyses"][0]["comments"].append(
            {
                "id": "CMT-RAAML-001",
                "author": {
                    "name": "   ",
                    "email": "alice@example.com",
                },
                "created_at": "2026-12-17T08:26:00Z",
                "text": "   ",
            }
        )
        bad_lc["raaml_analyses"][0]["lifecycle"]["approved_in_version"] = "8.8"
        bad_lc["raaml_analyses"][0]["approvals"] = [
            {
                "id": "APP-RAAML-001",
                "reviewer": {
                    "name": "   ",
                    "email": "alice@example.com",
                },
                "status": "pending",
                "decided_at": "2026-12-17T08:30:00Z",
                "approved_in_version": "1.0",
            },
            {
                "id": "APP-RAAML-001",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "status": "pending",
                "decided_at": "2026-12-17T08:31:00Z",
                "approved_in_version": None,
            },
        ]
        bad_lc["raaml_analyses"][1]["lifecycle"]["approved_in_version"] = "1.0"
        bad_lc["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_lc)
        )
        lc_codes = {f.code for f in validate_review_data(bad_lc)}
        self.assertTrue(
            {
                "duplicate_comment_id",
                "blank_comment_text",
                "blank_actor_name",
                "duplicate_approval_id",
                "unexpected_approved_in_version",
                "missing_raaml_approval",
                "unknown_version_ref",
            }.issubset(lc_codes),
            f"missing expected lifecycle/approval codes in {lc_codes}",
        )

        # Approved entry without lifecycle block fails
        no_lc = copy.deepcopy(base)
        del no_lc["raaml_analyses"][0]["lifecycle"]
        no_lc["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            no_lc
        )
        self.assertTrue(
            any(
                f.code == "unexpected_raaml_approval"
                for f in validate_review_data(no_lc)
            )
        )

        # Invalid ISO-8601 datetimes on RAAML approvals and comments fail
        dt_doc = copy.deepcopy(base)
        dt_doc["raaml_analyses"][0]["approvals"][0]["decided_at"] = "not-a-date"
        dt_doc["raaml_analyses"][0]["comments"][0]["created_at"] = "bad-time"
        dt_findings: list[Any] = []
        _check_all_datetimes(dt_doc, dt_findings)
        dt_locs = {
            f.location for f in dt_findings if f.code == "invalid_datetime"
        }
        self.assertIn("raaml_analyses[0].approvals[0].decided_at", dt_locs)
        self.assertIn("raaml_analyses[0].comments[0].created_at", dt_locs)

    def test_raaml_repo_checks_and_transition_preservation(self) -> None:
        base = self._make_raaml_review()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "target"
            repo.mkdir()
            cited = {
                "CMakeLists.txt": 50,
                "src/runtime/event_loop.cpp": 200,
                "src/runtime/metrics.hpp": 100,
                "src/parser/json_frame.cpp": 120,
                "src/storage/sqlite_store.cpp": 140,
                "docs/architecture.md": 60,
                "docs/storage.md": 60,
            }
            for rel, count in cited.items():
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(
                    "\n".join(f"// line {i}" for i in range(1, count + 1))
                    + "\n",
                    encoding="utf-8",
                )
            raaml_files = [
                "docs/70-validation/raaml/fta/event-loop-stall/stall.yaml",
                (
                    "docs/70-validation/raaml/fta/event-loop-stall/subtrees/"
                    "io-deadlock.yaml"
                ),
                "docs/70-validation/raaml/fmea/sqlite-store/commit-loss.yaml",
            ]
            for rel in raaml_files:
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text("format: fta-1.0\n", encoding="utf-8")

            # Valid repository with all RAAML YAML and component files passes
            self.assertEqual(validate_review_data(base, repo=repo), [])

            # Missing yaml_path fails with missing_repo_path
            (repo / raaml_files[0]).unlink()
            miss_main = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "missing_repo_path"
                    and f.location == "raaml_analyses[0].yaml_path"
                    for f in miss_main
                ),
                f"expected missing_repo_path on yaml_path, got {miss_main}",
            )

            # Directory at yaml_path fails with invalid_raaml_yaml_path
            (repo / raaml_files[0]).mkdir()
            dir_main = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "invalid_raaml_yaml_path"
                    and f.location == "raaml_analyses[0].yaml_path"
                    for f in dir_main
                ),
                f"expected invalid_raaml_yaml_path on dir, got {dir_main}",
            )
            (repo / raaml_files[0]).rmdir()

            # Symlink resolving to flat file in docs/70-validation/raaml/ fails
            flat_file = repo / "docs/70-validation/raaml/flat.yaml"
            flat_file.write_text("format: fta-1.0\n", encoding="utf-8")
            (repo / raaml_files[0]).symlink_to(flat_file)
            flat_sym = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "invalid_raaml_yaml_path"
                    and f.location == "raaml_analyses[0].yaml_path"
                    for f in flat_sym
                ),
                f"expected invalid_raaml_yaml_path on flat symlink: {flat_sym}",
            )
            (repo / raaml_files[0]).unlink()
            flat_file.unlink()
            (repo / raaml_files[0]).write_text(
                "format: fta-1.0\n", encoding="utf-8"
            )

            # Missing transfer_yaml_paths fails with missing_repo_path
            (repo / raaml_files[1]).unlink()
            miss_findings = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "missing_repo_path"
                    and f.location == "raaml_analyses[0].transfer_yaml_paths[0]"
                    for f in miss_findings
                ),
                f"expected missing_repo_path, got {miss_findings}",
            )

            # Symlink escaping docs/70-validation/raaml/ fails
            escape_target = repo / "docs" / "architecture.md"
            (repo / raaml_files[1]).symlink_to(escape_target)
            esc_findings = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "path_outside_raaml_dir"
                    and f.location == "raaml_analyses[0].transfer_yaml_paths[0]"
                    for f in esc_findings
                ),
                f"expected path_outside_raaml_dir, got {esc_findings}",
            )
            (repo / raaml_files[1]).unlink()
            (repo / raaml_files[1]).write_text(
                "format: fta-1.0\n", encoding="utf-8"
            )

            # Out-of-bounds lines and missing path on raaml_analyses[].targets[]
            bad_tgt = copy.deepcopy(base)
            bad_tgt["raaml_analyses"][0]["targets"][0]["lines"] = "1-999"
            bad_tgt["raaml_analyses"][1]["targets"][0]["path"] = "src/nope.cpp"
            bad_tgt["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(bad_tgt)
            )
            tgt_findings = validate_review_data(bad_tgt, repo=repo)
            self.assertTrue(
                any(
                    f.code == "line_range_out_of_bounds"
                    and f.location == "raaml_analyses[0].targets[0].lines"
                    for f in tgt_findings
                )
            )
            self.assertTrue(
                any(
                    f.code == "missing_repo_path"
                    and f.location == "raaml_analyses[1].targets[0].path"
                    for f in tgt_findings
                )
            )

            # Out-of-bounds lines on element_links[].code_target fails
            oob = copy.deepcopy(base)
            oob["raaml_analyses"][0]["element_links"][-1]["code_target"][
                "lines"
            ] = "1-999"
            oob["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(oob)
            )
            self.assertTrue(
                any(
                    f.code == "line_range_out_of_bounds"
                    and f.location
                    == "raaml_analyses[0].element_links[3].code_target.lines"
                    for f in validate_review_data(oob, repo=repo)
                )
            )

            # Symlinked docs/70-validation/raaml escaping repo_root fails
            outside_raaml = root / "external_raaml"
            for rel in raaml_files:
                sub = Path(rel).relative_to("docs/70-validation/raaml")
                ext_fp = outside_raaml / sub
                ext_fp.parent.mkdir(parents=True, exist_ok=True)
                ext_fp.write_text("format: fta-1.0\n", encoding="utf-8")
            shutil.rmtree(repo / "docs/70-validation/raaml")
            (repo / "docs/70-validation/raaml").symlink_to(outside_raaml)
            parent_esc = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "path_outside_raaml_dir"
                    and f.location == "raaml_analyses[0].yaml_path"
                    for f in parent_esc
                ),
                f"expected path_outside_raaml_dir on escaped dir: {parent_esc}",
            )

            # Symlink loop on docs/70-validation/raaml emits invalid_repo_path
            (repo / "docs/70-validation/raaml").unlink()
            (repo / "docs/70-validation/loop_b").symlink_to("raaml")
            (repo / "docs/70-validation/raaml").symlink_to("loop_b")
            loop_findings = validate_review_data(base, repo=repo)
            self.assertTrue(
                any(
                    f.code == "invalid_repo_path"
                    and f.location == "raaml_analyses[0].yaml_path"
                    for f in loop_findings
                ),
                f"expected invalid_repo_path on symlink loop: {loop_findings}",
            )

        # Transition (--previous) preserves RAAML IDs, comments, and approvals
        nxt = copy.deepcopy(base)
        nxt["review"]["version"] = "1.1"
        nxt["review"]["approvals"][0]["approved_version"] = "1.1"
        nxt["version_history"].append(
            {
                "version": "1.1",
                "timestamp": "2026-12-17T09:00:00Z",
                "summary": "Regenerated.",
            }
        )
        nxt["review"]["integrity"]["content_sha256"] = compute_content_sha256(
            nxt
        )
        self.assertEqual(validate_review_data(nxt, previous_data=base), [])

        dropped = copy.deepcopy(nxt)
        dropped["raaml_analyses"] = [dropped["raaml_analyses"][0]]
        dropped["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(dropped)
        )
        self.assertTrue(
            any(
                f.code == "dropped_raaml_analysis_id"
                for f in validate_review_data(dropped, previous_data=base)
            )
        )

        tampered = copy.deepcopy(nxt)
        tampered["raaml_analyses"][0]["comments"] = []
        tampered["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "unreviewed",
            "approval_status": "pending",
            "approved_in_version": None,
        }
        tampered["raaml_analyses"][0]["approvals"] = []
        tampered["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(tampered)
        )
        t_codes = {
            f.code for f in validate_review_data(tampered, previous_data=base)
        }
        self.assertIn("raaml_answer_not_preserved", t_codes)
        self.assertIn("raaml_approval_not_preserved", t_codes)

        # Changed expansion_request_id fails with provenance_not_preserved
        bad_prov = copy.deepcopy(nxt)
        bad_prov["review_evolution"]["expansion_requests"].append(
            copy.deepcopy(
                bad_prov["review_evolution"]["expansion_requests"][-2]
            )
        )
        bad_prov["review_evolution"]["expansion_requests"][-1]["id"] = (
            "AIR-EXP-199"
        )
        bad_prov["raaml_analyses"][0]["expansion_request_id"] = "AIR-EXP-199"
        bad_prov["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(bad_prov)
        )
        self.assertTrue(
            any(
                f.code == "provenance_not_preserved"
                for f in validate_review_data(bad_prov, previous_data=base)
            )
        )

        # Allowed needs_reapproval transition when listed in change_report
        reapp_ok = copy.deepcopy(nxt)
        reapp_ok["version_history"][-1]["change_report"] = {
            "decisions_requiring_reapproval": ["AIR-RAAML-001"]
        }
        reapp_ok["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "needs_reapproval",
            "approval_status": "pending",
            "approved_in_version": None,
        }
        reapp_ok["raaml_analyses"][0]["approvals"] = []
        reapp_ok["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(reapp_ok)
        )
        self.assertEqual(validate_review_data(reapp_ok, previous_data=base), [])

        # Unrecorded needs_reapproval (not in change_report) fails
        reapp_unrec = copy.deepcopy(reapp_ok)
        reapp_unrec["version_history"][-1]["change_report"] = {
            "decisions_requiring_reapproval": []
        }
        reapp_unrec["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(reapp_unrec)
        )
        unrec_codes = {
            f.code
            for f in validate_review_data(reapp_unrec, previous_data=base)
        }
        self.assertIn("raaml_answer_not_preserved", unrec_codes)
        self.assertIn("raaml_approval_not_preserved", unrec_codes)

        # Dropping comments[] during a recorded needs_reapproval still fails
        reapp_drop_cmt = copy.deepcopy(reapp_ok)
        reapp_drop_cmt["raaml_analyses"][0]["comments"] = []
        reapp_drop_cmt["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(reapp_drop_cmt)
        )
        self.assertTrue(
            any(
                f.code == "raaml_answer_not_preserved"
                and f.location == "raaml_analyses.AIR-RAAML-001.comments"
                for f in validate_review_data(
                    reapp_drop_cmt, previous_data=base
                )
            )
        )

        # Allowed superseded transition on RAAML analysis
        sup_ok = copy.deepcopy(nxt)
        sup_ok["raaml_analyses"][0]["lifecycle"] = {
            "review_status": "superseded",
            "approval_status": "superseded",
            "approved_in_version": None,
        }
        sup_ok["review"]["integrity"]["content_sha256"] = (
            compute_content_sha256(sup_ok)
        )
        self.assertEqual(validate_review_data(sup_ok, previous_data=base), [])

    def _make_repo_fixture(self, root: Path) -> Path:
        repo = root / "target"
        repo.mkdir()
        cited_files = {
            "CMakeLists.txt": 50,
            "src/runtime/event_loop.cpp": 200,
            "src/runtime/metrics.hpp": 100,
            "src/parser/json_frame.cpp": 120,
            "src/storage/sqlite_store.cpp": 140,
            "docs/architecture.md": 60,
            "docs/storage.md": 60,
            "src/app.py": 10,
        }
        for rel, count in cited_files.items():
            fp = repo / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(
                "\n".join(f"// line {i}" for i in range(1, count + 1)) + "\n",
                encoding="utf-8",
            )
        return repo

    def test_related_components_paths_are_validated_with_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo_fixture(root)
            outside = root / "outside.txt"
            outside.write_text("secret\n", encoding="utf-8")
            (repo / "src" / "escape.py").symlink_to(outside)
            (repo / "src" / "loop_a.py").symlink_to("loop_b.py")
            (repo / "src" / "loop_b.py").symlink_to("loop_a.py")

            def check(comp: str) -> list[Any]:
                data = _load_sample()
                data["decisions"][0]["relationships"]["related_components"] = [
                    comp
                ]
                data["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(data)
                )
                return validate_review_data(data, repo=repo)

            self.assertEqual(check("src/app.py"), [])
            self.assertEqual(check("src"), [])

            cases = [
                ("   ", "blank_related_component_path"),
                (str(outside), "path_outside_repo"),
                ("../outside.txt", "path_outside_repo"),
                ("src/escape.py", "path_outside_repo"),
                ("src/missing.py", "missing_related_component_path"),
                ("src/bad\x00.py", "invalid_repo_path"),
                ("src/loop_a.py", "invalid_repo_path"),
            ]
            loc = "decisions[0].relationships.related_components[0]"
            for comp, expected in cases:
                findings = check(comp)
                self.assertTrue(
                    any(
                        f.code == expected and f.location == loc
                        for f in findings
                    ),
                    f"expected {expected} for {comp!r}, got {findings}",
                )

    def test_evidence_symbols_warning_only_and_scope_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo_fixture(root)
            mod = repo / "pkg" / "mod.py"
            mod.parent.mkdir(parents=True)
            mod.write_text(
                "def alpha():\n"
                "    return beta()\n"
                "\n"
                "def beta():\n"
                "    return 1\n"
                "\n"
                "value = alpha()\n",
                encoding="utf-8",
            )
            main_c = repo / "src" / "main.c"
            main_c.write_text(
                "int helper(int x) {\n"
                "    return x + 1;\n"
                "}\n"
                "\n"
                "int main(void) {\n"
                "    return helper(2);\n"
                "}\n",
                encoding="utf-8",
            )

            def with_evidence(
                path: str, symbol: str, lines: str
            ) -> dict[str, Any]:
                data = _load_sample()

                def clear_symbols(obj: Any) -> None:
                    if isinstance(obj, dict):
                        if "symbol" in obj:
                            obj["symbol"] = None
                        for value in obj.values():
                            clear_symbols(value)
                    elif isinstance(obj, list):
                        for value in obj:
                            clear_symbols(value)

                clear_symbols(data)
                data["decisions"][0]["evidence"][0].update(
                    {
                        "path": path,
                        "symbol": symbol,
                        "lines": lines,
                        "kind": "source",
                    }
                )
                data["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(data)
                )
                return data

            ok = with_evidence("pkg/mod.py", "pkg.mod.alpha", "1-2")
            self.assertEqual(
                validate_review_data(ok, repo=repo, check_symbols=True), []
            )

            enclosing = with_evidence("pkg/mod.py", "pkg.mod.alpha", "2")
            self.assertEqual(
                validate_review_data(enclosing, repo=repo, check_symbols=True),
                [],
            )

            missing = with_evidence("pkg/mod.py", "pkg.mod.missing_fn", "1-2")
            findings = validate_review_data(
                missing, repo=repo, check_symbols=True
            )
            self.assertEqual(len(findings), 1)
            finding = findings[0]
            self.assertEqual(finding.code, "symbol_not_in_evidence")
            self.assertEqual(finding.severity, "warning")
            self.assertEqual(
                finding.location, "decisions[0].evidence[0].symbol"
            )
            self.assertEqual(
                finding.message,
                "Symbol 'pkg.mod.missing_fn' was not found in lines 1-2 or "
                "an enclosing definition of 'pkg/mod.py'.",
            )

            not_enclosing = with_evidence("pkg/mod.py", "pkg.mod.beta", "3")
            self.assertEqual(
                [
                    f.code
                    for f in validate_review_data(
                        not_enclosing, repo=repo, check_symbols=True
                    )
                ],
                ["symbol_not_in_evidence"],
            )

            c_ok = with_evidence("src/main.c", "helper", "2")
            self.assertEqual(
                validate_review_data(c_ok, repo=repo, check_symbols=True), []
            )
            c_bad = with_evidence("src/main.c", "helper", "7")
            self.assertEqual(
                [
                    f.code
                    for f in validate_review_data(
                        c_bad, repo=repo, check_symbols=True
                    )
                ],
                ["symbol_not_in_evidence"],
            )

            # CLI: warning-only succeeds, JSON valid true, plain format shows
            # severity. --check-symbols without --repo is an input error.
            warn_yaml = root / "warn-symbol.yaml"
            warn_yaml.write_text(
                yaml.safe_dump(missing, sort_keys=False), encoding="utf-8"
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(
                    [
                        str(warn_yaml),
                        "--repo",
                        str(repo),
                        "--check-symbols",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload["valid"])
            self.assertEqual(payload["findings"][0]["severity"], "warning")

            plain = io.StringIO()
            with redirect_stdout(plain):
                rc_plain = main(
                    [
                        str(warn_yaml),
                        "--repo",
                        str(repo),
                        "--check-symbols",
                    ]
                )
            self.assertEqual(rc_plain, 0)
            self.assertIn(
                "decisions[0].evidence[0].symbol: "
                "[symbol_not_in_evidence] (warning)",
                plain.getvalue(),
            )
            self.assertNotIn("VALID:", plain.getvalue())

            err = io.StringIO()
            with redirect_stderr(err):
                rc_bad = main([str(SAMPLE_PATH), "--check-symbols"])
            self.assertEqual(rc_bad, 2)
            self.assertIn(
                "error: --check-symbols requires --repo <target>.",
                err.getvalue(),
            )
            with self.assertRaises(ValueError) as ctx:
                validate_review_data(_load_sample(), check_symbols=True)
            self.assertEqual(
                str(ctx.exception),
                "--check-symbols requires --repo <target>.",
            )

    def test_validation_finding_severity_plain_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.yaml"
            data = _load_sample()
            data["decisions"][0]["domain"] = "missing"
            bad.write_text(yaml.safe_dump(data), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([str(bad)])
            self.assertEqual(rc, 1)
            self.assertRegex(
                out.getvalue(),
                r"decisions\[0\]\.domain: \[unknown_domain\] "
                r"\(error\) ",
            )

            jout = io.StringIO()
            with redirect_stdout(jout):
                rc_j = main([str(bad), "--json"])
            self.assertEqual(rc_j, 1)
            payload = json.loads(jout.getvalue())
            self.assertFalse(payload["valid"])
            self.assertEqual(payload["findings"][0]["severity"], "error")

    def test_validation_raaml_index_template_rules(self) -> None:
        tpl = ROOT / "assets" / "templates" / "validation-raaml-index.md"
        self.assertTrue(tpl.is_file(), f"Missing {tpl}")
        text = tpl.read_text(encoding="utf-8")
        self.assertIn("docs/70-validation/raaml/", text)
        self.assertIn("build/air/", text)
        self.assertIn("`raaml`", text)
        self.assertIn("`air`", text)
        self.assertIn("based on OMG RAAML 1.1", text)
        self.assertNotIn("conforms to omg raaml", text.lower())
        self.assertNotIn("compliant with omg raaml", text.lower())


if __name__ == "__main__":
    unittest.main()
