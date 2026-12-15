##
# @file     test_sample_lifecycle.py
# @brief    Verify sample lifecycle review, limitations, and criteria matrix
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for full-lifecycle sample review, limitations, and 28-item matrix."""

# need:: VER_HANDOVER_0003

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from evolve_review import (
    build_handover_manifest,
    freeze_review_document,
    regenerate_review_document,
)
from handover_review import (
    build_final_report,
    check_handover_readiness,
    render_conformance_markdown,
    render_final_report_markdown,
    render_preflight_markdown,
    run_handover_preflight,
    verify_implementation_conformance,
)
from validate_review import compute_content_sha256, validate_review_data

LIFE_DIR = ROOT / "assets" / "examples" / "lifecycle"
LIMITATIONS_PATH = ROOT / "references" / "known-limitations.md"
MATRIX_PATH = ROOT / "docs" / "60-verification" / "acceptance-matrix.md"


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class SampleLifecycleTests(unittest.TestCase):
    """Validate sample lifecycle artifacts, limitations, and criteria matrix."""

    def test_all_lifecycle_yaml_artifacts_validate_and_match_versions(
        self,
    ) -> None:
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        _, fm_raw, _ = skill_text.split("---", 2)
        meta = yaml.safe_load(fm_raw)["metadata"]

        v1_init = _load_yaml(LIFE_DIR / "v1.0-initial.yaml")
        v1_frozen = _load_yaml(LIFE_DIR / "v1.0-frozen.yaml")
        v1_manifest = _load_yaml(LIFE_DIR / "v1.0-handover-manifest.yaml")
        v1_1_regen = _load_yaml(LIFE_DIR / "v1.1-regenerated.yaml")
        v1_1_approved = _load_yaml(LIFE_DIR / "v1.1-approved.yaml")
        v1_1_verified = _load_yaml(LIFE_DIR / "v1.1-verified.yaml")

        for label, doc in (
            ("v1.0-initial", v1_init),
            ("v1.0-frozen", v1_frozen),
            ("v1.1-regenerated", v1_1_regen),
            ("v1.1-approved", v1_1_approved),
            ("v1.1-verified", v1_1_verified),
        ):
            self.assertEqual(
                validate_review_data(doc), [], f"{label} failed validation"
            )
            self.assertEqual(doc["schema_version"], meta["schema_version"])
            self.assertEqual(doc["skill_version"], meta["version"])

        self.assertEqual(
            validate_review_data(v1_1_approved, strict_completion=True), []
        )
        self.assertEqual(
            validate_review_data(v1_1_verified, strict_completion=True), []
        )

        # Verify SHA-256 seals and handover manifest parity
        for sealed in (v1_frozen, v1_1_approved, v1_1_verified):
            digest = sealed["review"]["integrity"]["content_sha256"]
            self.assertEqual(digest, compute_content_sha256(sealed))

        expected_manifest = build_handover_manifest(
            v1_frozen, yaml_filename="air-review-v1.0-frozen.yaml"
        )
        self.assertEqual(v1_manifest, expected_manifest)

        # Verify categories, read-only system skill, preselection, dispositions
        categories = {d["category"] for d in v1_init["domains"]}
        self.assertEqual(
            categories,
            {"project_content", "project_integration", "project_scaffolding"},
        )
        by_id_init = {d["id"]: d for d in v1_init["decisions"]}
        self.assertEqual(
            by_id_init["ARCH-001"]["current_implementation"]["option_id"],
            "opt_monolithic_loop",
        )
        self.assertEqual(
            by_id_init["ARCH-001"]["recommendation"]["option_id"],
            "opt_bounded_queue",
        )
        self.assertTrue(
            by_id_init["ERR-001"]["current_implementation"]["spans_multiple"]
        )
        self.assertFalse(
            by_id_init["SCAF-001"]["artifact_scope"]["modifiable_locally"]
        )
        self.assertIn("architecture_comparison", by_id_init["ARCH-001"])

        dispositions_frozen = {
            d["human_decision"]["disposition"] for d in v1_frozen["decisions"]
        }
        self.assertTrue(
            {
                "accept_existing",
                "change_to_option",
                "custom_solution",
                "defer",
                "requires_investigation",
            }.issubset(dispositions_frozen)
        )

    def test_freeze_and_regeneration_reproduce_and_preserve_answers(
        self,
    ) -> None:
        v1_frozen = _load_yaml(LIFE_DIR / "v1.0-frozen.yaml")
        patch = _load_yaml(LIFE_DIR / "v1.0-to-v1.1-patch.yaml")
        v1_1_committed = _load_yaml(LIFE_DIR / "v1.1-regenerated.yaml")

        # Reproduce freeze_review_document from pre-freeze reviewed v1.0 state
        pre_freeze = copy.deepcopy(v1_frozen)
        pre_freeze["review"]["status"] = "expansion_requested"
        pre_freeze["review"]["updated_at"] = "2026-12-14T09:30:00Z"
        pre_freeze["review"]["integrity"]["content_sha256"] = None
        pre_freeze["review_evolution"]["status"] = "expansion_requested"
        pre_freeze["review_evolution"]["frozen_at"] = None
        reproduced_freeze = freeze_review_document(
            pre_freeze, timestamp="2026-12-14T09:35:00Z"
        )
        self.assertEqual(reproduced_freeze, v1_frozen)

        self.assertEqual(
            validate_review_data(v1_1_committed, previous_data=v1_frozen), []
        )

        regenerated, change_report = regenerate_review_document(
            v1_frozen, patch, timestamp="2026-12-14T10:15:00Z"
        )
        self.assertEqual(regenerated, v1_1_committed)
        self.assertEqual(regenerated["review"]["version"], "1.1")
        self.assertIn("CONC-002", change_report["questions_added"])
        self.assertIn("CONC-001", change_report["questions_modified"])
        self.assertEqual(change_report["outstanding_expansion_requests"], [])
        self.assertEqual(len(regenerated["code_walkthroughs"]), 1)
        self.assertEqual(
            regenerated["code_walkthroughs"][0]["expansion_request_id"],
            "AIR-EXP-002",
        )

    def test_html_app_generates_and_renders_sample_v1_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "build" / "air"
            cli_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "air" / "generate_app.py"),
                    str(LIFE_DIR / "v1.1-regenerated.yaml"),
                    "--output",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                cli_proc.returncode,
                0,
                f"generate_app.py CLI failed: {cli_proc.stderr}",
            )
            for fname in (
                "index.html",
                "styles.css",
                "yaml-codec.js",
                "mermaid-offline.js",
                "state.js",
                "app.js",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"Missing {fname}")

            if shutil.which("node"):
                codec_js = json.dumps(str(out_dir / "yaml-codec.js"))
                state_js = json.dumps(str(out_dir / "state.js"))
                mermaid_js = json.dumps(str(out_dir / "mermaid-offline.js"))
                approved_yaml = json.dumps(str(LIFE_DIR / "v1.1-approved.yaml"))
                regen_yaml = json.dumps(str(LIFE_DIR / "v1.1-regenerated.yaml"))
                script = (
                    "const fs = require('fs');\n"
                    f"const codec = require({codec_js});\n"
                    f"const state = require({state_js});\n"
                    f"const mmd = require({mermaid_js});\n"
                    f"const appRaw = fs.readFileSync({approved_yaml}, 'utf8');"
                    "\n"
                    "const appDoc = codec.parse(appRaw);\n"
                    "const sha = state.computeContentSha256(appDoc);\n"
                    "if (sha !== appDoc.review.integrity.content_sha256) "
                    "process.exit(2);\n"
                    f"const regRaw = fs.readFileSync({regen_yaml}, 'utf8');\n"
                    "const regDoc = codec.parse(regRaw);\n"
                    "const diags = [\n"
                    "  ...regDoc.project.diagrams,\n"
                    "  ...regDoc.decisions.flatMap((d) => d.diagrams || []),\n"
                    "  ...regDoc.code_walkthroughs.flatMap("
                    "(c) => c.diagrams || []),\n"
                    "];\n"
                    "if (diags.length < 4) process.exit(3);\n"
                    "for (const d of diags) {\n"
                    "  const svg = mmd.renderSvgSync(d.mermaid);\n"
                    "  if (!svg.includes('<svg') || "
                    "svg.includes('Mermaid source preview')) process.exit(4);\n"
                    "}\n"
                )
                proc = subprocess.run(
                    ["node", "-e", script],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    proc.returncode, 0, f"Node check failed: {proc.stderr}"
                )

    def test_handover_check_report_preflight_and_conformance_reproduce(
        self,
    ) -> None:
        v1_1_approved = _load_yaml(LIFE_DIR / "v1.1-approved.yaml")
        v1_1_verified = _load_yaml(LIFE_DIR / "v1.1-verified.yaml")
        records = _load_yaml(LIFE_DIR / "v1.1-conformance-records.yaml")[
            "conformance_records"
        ]

        check = check_handover_readiness(v1_1_approved, strict_completion=True)
        self.assertTrue(check["ready_for_approval"], check)
        self.assertTrue(check["ready_for_handover"], check)
        self.assertEqual(check["deferred_decisions"], ["DATA-001"])
        self.assertEqual(
            [u["decision_id"] for u in check["upstream_feedback_decisions"]],
            ["SCAF-001"],
        )

        report = build_final_report(v1_1_approved)
        report_md = render_final_report_markdown(report)
        for heading in (
            "## 1. Project Overview",
            "## 4. Approved Decisions",
            "## 5. Deferred Decisions",
            "## 8. Uncertainty Register",
            "## 14. Refactoring Priorities",
        ):
            self.assertIn(heading, report_md)
        self.assertIn("DATA-001", report_md)

        preflight = run_handover_preflight(v1_1_approved)
        self.assertTrue(preflight["preflight_passed"], preflight)
        self.assertTrue(preflight["human_plan_approval_required"])
        self.assertFalse(preflight["ready_for_implementation"])
        self.assertEqual(
            [u["decision_id"] for u in preflight["upstream_feedback"]],
            ["SCAF-001"],
        )
        plan_md = render_preflight_markdown(preflight)
        self.assertIn("SCAF-001", plan_md)
        self.assertIn("shared-tooling-team", plan_md)

        verified_out, conf_report = verify_implementation_conformance(
            v1_1_approved,
            baseline_data=v1_1_approved,
            conformance_records=records,
            timestamp="2026-12-14T14:00:00Z",
        )
        self.assertEqual(conf_report["status"], "verified")
        self.assertTrue(conf_report["immutability_verified"])
        self.assertEqual(verified_out, v1_1_verified)
        conf_md = render_conformance_markdown(conf_report)
        self.assertIn("ARCH-001", conf_md)
        self.assertIn("DATA-001", conf_md)
        self.assertIn("SCAF-001", conf_md)

    def test_known_limitations_document_covers_boundaries_and_mitigations(
        self,
    ) -> None:
        self.assertTrue(LIMITATIONS_PATH.is_file())
        text = LIMITATIONS_PATH.read_text(encoding="utf-8")
        skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/known-limitations.md", skill_md)
        self.assertIn("assets/examples/lifecycle/README.md", skill_md)

        self.assertGreaterEqual(text.count("**Limitation:**"), 10)
        self.assertGreaterEqual(text.count("**Mitigation:**"), 10)
        for expected in (
            "localStorage",
            "mermaid-offline.js",
            "yaml-codec.js",
            "code_fingerprint.py",
            "install_target_hooks.py",
            "verify_approvals.py",
            "validate_review.py",
            "docs-traceability-setup",
            "toctree",
            "exclude_patterns",
            "ste_check.py",
            "--orphan",
        ):
            self.assertIn(expected, text)

        workflows_md = (ROOT / "references" / "workflows.md").read_text(
            encoding="utf-8"
        )
        for doc_name, doc_text in (
            ("SKILL.md", skill_md),
            ("references/workflows.md", workflows_md),
        ):
            for expected in (
                "docs-traceability-setup",
                "toctree",
                "exclude_patterns",
                "70-validation/air",
                "ste_check.py",
                "--orphan",
            ):
                self.assertIn(expected, doc_text, f"{doc_name}: {expected}")

    def test_acceptance_matrix_maps_all_28_criteria_to_existing_files(
        self,
    ) -> None:
        self.assertTrue(MATRIX_PATH.is_file())
        text = MATRIX_PATH.read_text(encoding="utf-8")

        for idx in range(1, 29):
            ac_id = f"AC-{idx:02d}"
            self.assertRegex(
                text,
                re.compile(rf"^\|\s*{ac_id}\s*\|", re.MULTILINE),
                f"Missing summary row for {ac_id}",
            )
            heading_re = re.compile(
                rf"^### {ac_id} — .+$",
                re.MULTILINE,
            )
            match = heading_re.search(text)
            self.assertIsNotNone(match, f"Missing detailed section for {ac_id}")
            start = match.start() if match else 0
            next_h = re.search(
                r"^### AC-\d\d — ", text[start + 1 :], re.MULTILINE
            )
            block = (
                text[start : start + 1 + next_h.start()]
                if next_h
                else text[start:]
            )
            for field in (
                "- **Criterion:**",
                "- **Needs:**",
                "- **Artifacts:**",
                "- **Tests:**",
                "- **Sample:**",
            ):
                self.assertIn(field, block, f"{ac_id} missing {field}")

        # Verify every backticked repository path referenced in the matrix
        path_re = re.compile(
            r"`(SKILL\.md|(?:references|assets|scripts|tools|tests|docs)"
            r"/[A-Za-z0-9_./-]+)`"
        )
        found_paths = set(path_re.findall(text))
        self.assertGreaterEqual(len(found_paths), 20)
        for rel_path in sorted(found_paths):
            self.assertTrue(
                (ROOT / rel_path).exists(),
                f"Acceptance matrix cites non-existent path: {rel_path}",
            )

        # Verify every cited test symbol exists inside its cited test file
        test_ref_re = re.compile(
            r"`(tests/[A-Za-z0-9_./-]+\.py)`\s*\(([^)]+)\)"
        )
        test_refs = test_ref_re.findall(text)
        self.assertGreaterEqual(len(test_refs), 28)
        file_cache: dict[str, str] = {}
        for rel_test, symbols_raw in test_refs:
            content = file_cache.setdefault(
                rel_test, (ROOT / rel_test).read_text(encoding="utf-8")
            )
            for sym in re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", symbols_raw):
                self.assertRegex(
                    content,
                    rf"\b(?:class|def)\s+{re.escape(sym)}\b",
                    f"Matrix cites missing test symbol {sym} in {rel_test}",
                )


if __name__ == "__main__":
    unittest.main()
