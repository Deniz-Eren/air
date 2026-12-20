##
# @file     test_raaml_sample_lifecycle.py
# @brief    End-to-end tests for the RAAML FTA and FMEA lifecycle sample
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Verify the end-to-end RAAML lifecycle sample (expansion to report)."""

# need:: VER_HANDOVER_0005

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
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from evolve_review import (
    build_handover_manifest,
    regenerate_review_document,
)
from handover_review import (
    approve_review_document,
    build_final_report,
    check_handover_readiness,
    render_final_report_markdown,
    render_preflight_markdown,
    run_handover_preflight,
)
from raaml_integration import validate_raaml_file
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import find_stale_approvals_in_doc

SAMPLE_ROOT = ROOT / "assets" / "examples" / "raaml-lifecycle"
AIR_DIR = SAMPLE_ROOT / "docs" / "70-validation" / "air"
RAAML_DIR = SAMPLE_ROOT / "docs" / "70-validation" / "raaml"


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class RaamlSampleLifecycleTests(unittest.TestCase):
    """Verify expansion, regeneration, offline HTML, and report on sample."""

    def test_sample_layout_and_raaml_files_validate(self) -> None:
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        _, fm_raw, _ = skill_text.split("---", 2)
        meta = yaml.safe_load(fm_raw)["metadata"]

        fta_rel = "docs/70-validation/raaml/fta/data-loss/data-loss.yaml"
        sub_rel = (
            "docs/70-validation/raaml/fta/data-loss/subtrees/"
            "queue-overflow.yaml"
        )
        fmea_rel = (
            "docs/70-validation/raaml/fmea/storage-writer/storage-writer.yaml"
        )
        for path in (
            SAMPLE_ROOT / "README.md",
            AIR_DIR / "index.md",
            RAAML_DIR / "index.md",
            SAMPLE_ROOT / fta_rel,
            SAMPLE_ROOT / sub_rel,
            SAMPLE_ROOT / fmea_rel,
        ):
            self.assertTrue(path.is_file(), f"Missing sample file: {path}")

        for md_path in (SAMPLE_ROOT / "README.md", RAAML_DIR / "index.md"):
            txt = re.sub(r"\s+", " ", md_path.read_text(encoding="utf-8"))
            self.assertIn("based on OMG RAAML 1.1", txt)

        fta_res = validate_raaml_file(fta_rel, SAMPLE_ROOT, expected_type="fta")
        self.assertEqual(fta_res.raaml_format, "fta-1.0")
        self.assertEqual(fta_res.transfer_in_paths, (sub_rel,))
        self.assertIn("barrier-gate", fta_res.metadata["inhibit_gates"])

        fmea_res = validate_raaml_file(
            fmea_rel, SAMPLE_ROOT, expected_type="fmea"
        )
        self.assertEqual(fmea_res.raaml_format, "fmea-1.0")
        self.assertEqual(
            fmea_res.metadata["failure_mode_kind"], "LossOfFunction"
        )
        self.assertEqual(fmea_res.metadata["rpn"], 0.48)
        self.assertEqual(fmea_res.metadata["previous_rpn_values"], [2.7])

        # Every non-manifest YAML file in docs/70-validation/air/ must obey the
        # canonical AIR Review YAML schema (matching target pre-commit).
        non_manifest_yamls = sorted(
            p.name
            for p in AIR_DIR.glob("*.yaml")
            if not p.name.endswith("-handover-manifest.yaml")
        )
        self.assertEqual(
            non_manifest_yamls,
            [
                "v1.0-frozen.yaml",
                "v1.1-approved.yaml",
                "v1.1-regenerated.yaml",
            ],
        )
        for fname in non_manifest_yamls:
            doc = _load_yaml(AIR_DIR / fname)
            self.assertEqual(
                validate_review_data(doc, repo=SAMPLE_ROOT), [], fname
            )
            self.assertEqual(doc["schema_version"], meta["schema_version"])
            self.assertEqual(doc["skill_version"], meta["version"])

        approved = _load_yaml(AIR_DIR / "v1.1-approved.yaml")
        self.assertEqual(
            validate_review_data(
                approved, strict_completion=True, repo=SAMPLE_ROOT
            ),
            [],
        )
        self.assertEqual(
            approved["review"]["integrity"]["content_sha256"],
            compute_content_sha256(approved),
        )

    def test_sample_expansion_manifest_and_regeneration_reproduce(self) -> None:
        v1_frozen = _load_yaml(AIR_DIR / "v1.0-frozen.yaml")
        v1_manifest = _load_yaml(AIR_DIR / "v1.0-handover-manifest.yaml")
        patch = _load_yaml(SAMPLE_ROOT / "v1.0-to-v1.1-patch.yaml")
        v1_1_committed = _load_yaml(AIR_DIR / "v1.1-regenerated.yaml")

        # Pending expansion requests cover both raaml_fta and raaml_fmea.
        exp_types = {
            req["id"]: req["type"]
            for req in v1_frozen["review_evolution"]["expansion_requests"]
        }
        self.assertEqual(
            exp_types,
            {"AIR-EXP-001": "raaml_fta", "AIR-EXP-002": "raaml_fmea"},
        )

        expected_manifest = build_handover_manifest(
            v1_frozen, yaml_filename="v1.0-frozen.yaml"
        )
        self.assertEqual(v1_manifest, expected_manifest)
        instr_text = "\n".join(v1_manifest["regeneration_instructions"])
        self.assertIn("docs/70-validation/raaml/", instr_text)

        regenerated, change_report = regenerate_review_document(
            v1_frozen,
            patch,
            repo=SAMPLE_ROOT,
            timestamp="2026-12-17T10:00:00Z",
        )
        self.assertEqual(regenerated, v1_1_committed)
        self.assertEqual(regenerated["review"]["version"], "1.1")
        self.assertEqual(change_report["outstanding_expansion_requests"], [])
        self.assertEqual(
            validate_review_data(
                v1_1_committed, previous_data=v1_frozen, repo=SAMPLE_ROOT
            ),
            [],
        )
        self.assertEqual(
            [ra["id"] for ra in regenerated["raaml_analyses"]],
            ["AIR-RAAML-001", "AIR-RAAML-002"],
        )

    def test_sample_offline_html_generates_raaml_diagrams_and_links(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "build" / "air"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "air" / "generate_app.py"),
                    str(AIR_DIR / "v1.1-approved.yaml"),
                    "--repo",
                    str(SAMPLE_ROOT),
                    "--output",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            for fname in (
                "index.html",
                "styles.css",
                "yaml-codec.js",
                "mermaid-offline.js",
                "state.js",
                "app.js",
                "review-data.js",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"Missing {fname}")

            fta_html_path = out_dir / "raaml/fta/data-loss/data-loss.html"
            sub_html_path = (
                out_dir / "raaml/fta/data-loss/subtrees/queue-overflow.html"
            )
            fmea_html_path = (
                out_dir / "raaml/fmea/storage-writer/storage-writer.html"
            )
            for hpath in (fta_html_path, sub_html_path, fmea_html_path):
                self.assertTrue(hpath.is_file(), f"Missing {hpath}")
                html_text = hpath.read_text(encoding="utf-8")
                self.assertIn("<svg", html_text)
                self.assertNotRegex(
                    html_text, r"<(?:script|link)\b[^>]+https?://"
                )

            fta_html = fta_html_path.read_text(encoding="utf-8")
            self.assertIn("air-raaml-link", fta_html)
            self.assertIn("#decision/ARCH-001", fta_html)
            self.assertIn("storage-writer.html", fta_html)
            self.assertIn("subtrees/queue-overflow.html", fta_html)
            self.assertIn("src/telemetry/queue.cpp", fta_html)
            self.assertIn("src/telemetry/storage_writer.py", fta_html)

            fmea_html = fmea_html_path.read_text(encoding="utf-8")
            self.assertIn("air-raaml-link", fmea_html)
            self.assertIn("#decision/DATA-001", fmea_html)
            self.assertIn("data-loss.html", fmea_html)
            self.assertIn("src/telemetry/storage_writer.py", fmea_html)

            review_data_js = (out_dir / "review-data.js").read_text(
                encoding="utf-8"
            )
            self.assertIn("AIR-RAAML-001", review_data_js)
            self.assertIn("AIR-RAAML-002", review_data_js)
            self.assertIn("data-loss.html", review_data_js)
            self.assertIn("storage-writer.html", review_data_js)

            if shutil.which("node"):
                codec_js = json.dumps(str(out_dir / "yaml-codec.js"))
                state_js = json.dumps(str(out_dir / "state.js"))
                mermaid_js = json.dumps(str(out_dir / "mermaid-offline.js"))
                app_yaml = json.dumps(str(AIR_DIR / "v1.1-approved.yaml"))
                script = (
                    "const fs = require('fs');\n"
                    f"const codec = require({codec_js});\n"
                    f"const state = require({state_js});\n"
                    f"const mmd = require({mermaid_js});\n"
                    f"const doc = codec.parse(fs.readFileSync({app_yaml}, "
                    "'utf8'));\n"
                    "if (state.computeContentSha256(doc) !== "
                    "doc.review.integrity.content_sha256) process.exit(2);\n"
                    "for (const d of doc.project.diagrams) {\n"
                    "  const svg = mmd.renderSvgSync(d.mermaid);\n"
                    "  if (!svg.includes('<svg') || "
                    "svg.includes('Mermaid source preview')) "
                    "process.exit(3);\n"
                    "}\n"
                )
                node_res = subprocess.run(
                    ["node", "-e", script],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(node_res.returncode, 0, node_res.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_sample_offline_html_strict_app_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "build" / "air"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "air" / "generate_app.py"),
                    str(AIR_DIR / "v1.1-approved.yaml"),
                    "--repo",
                    str(SAMPLE_ROOT),
                    "--output",
                    str(out_dir),
                    "--strict-app",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((out_dir / "index.html").is_file())
            self.assertIn("notice:", proc.stderr)
            self.assertIn("flowchart_direction", proc.stderr)

    def test_sample_handover_approve_preflight_and_report_section(self) -> None:
        v1_1_regen = _load_yaml(AIR_DIR / "v1.1-regenerated.yaml")
        v1_1_approved = _load_yaml(AIR_DIR / "v1.1-approved.yaml")

        # Reproduce approve --stamp-hashes from v1.1-regenerated + approvals.
        pre_app = copy.deepcopy(v1_1_regen)
        pre_app["review"]["status"] = "completed"
        for idx, ra in enumerate(pre_app["raaml_analyses"], start=1):
            ra["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": "1.1",
            }
            ra["approvals"] = [
                {
                    "id": f"APP-RAAML-00{idx}-1",
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "status": "approved",
                    "decided_at": f"2026-12-17T10:1{idx}:00Z",
                    "approved_in_version": "1.1",
                }
            ]
            ra["comments"] = [
                {
                    "id": f"CMT-RAAML-00{idx}-1",
                    "author": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "created_at": f"2026-12-17T10:1{idx}:00Z",
                    "text": f"Approved {ra['id']} after visual diagram review.",
                }
            ]

        reproduced = approve_review_document(
            pre_app,
            reviewer_name="Alice Reviewer",
            reviewer_email="alice@example.com",
            approval_note="Approved architecture and RAAML FTA/FMEA analyses.",
            repo_root=SAMPLE_ROOT,
            stamp_hashes=True,
            priorities=[
                (
                    "Enforce bounded WAL checkpoint monitoring "
                    "(DATA-001, AIR-RAAML-002)."
                )
            ],
            known_risks=[
                (
                    "Disabling BoundedQueue backpressure removes the "
                    "INHIBIT barrier."
                )
            ],
            timestamp="2026-12-17T10:30:00Z",
        )
        self.assertEqual(reproduced, v1_1_approved)

        # Freshness, check, and preflight all pass cleanly.
        self.assertEqual(
            find_stale_approvals_in_doc(
                SAMPLE_ROOT,
                "docs/70-validation/air/v1.1-approved.yaml",
                v1_1_approved,
                None,
                staged=False,
                changed_files=set(),
            ),
            [],
        )
        chk = check_handover_readiness(
            v1_1_approved, strict_completion=True, repo_root=SAMPLE_ROOT
        )
        self.assertTrue(chk["ready_for_approval"], chk["blockers"])
        self.assertTrue(chk["ready_for_handover"], chk["blockers"])
        self.assertEqual(
            chk["approved_raaml_analyses"], ["AIR-RAAML-001", "AIR-RAAML-002"]
        )

        pre = run_handover_preflight(v1_1_approved, repo_root=SAMPLE_ROOT)
        self.assertTrue(pre["preflight_passed"], pre["blockers"])
        pre_md = render_preflight_markdown(pre)
        self.assertIn("## RAAML Analyses (FTA and FMEA)", pre_md)
        self.assertIn("AIR-RAAML-001", pre_md)
        self.assertIn("AIR-RAAML-002", pre_md)

        # Section 15 report renders tables, controls, RPN, paths, HTML & links.
        report = build_final_report(v1_1_approved, repo_root=SAMPLE_ROOT)
        report_md = render_final_report_markdown(report)
        for expected in (
            "## 15. RAAML Analyses (FTA and FMEA)",
            "based on OMG RAAML 1.1",
            "### FTA Summary",
            "| AIR-RAAML-001 | data-loss | 2 (1 INHIBIT) | approved |",
            "### FMEA Summary",
            (
                "| AIR-RAAML-002 | storage-writer | LossOfFunction | "
                "0.48 | 2.7 | approved |"
            ),
            "`barrier-gate`",
            "backpressure-disabled",
            "current=0.48, previous=[2.7], detectability=3",
            "docs/70-validation/raaml/fta/data-loss/data-loss.yaml",
            (
                "docs/70-validation/raaml/fta/data-loss/subtrees/"
                "queue-overflow.yaml"
            ),
            "docs/70-validation/raaml/fmea/storage-writer/storage-writer.yaml",
            "build/air/raaml/fta/data-loss/data-loss.html",
            "build/air/raaml/fta/data-loss/subtrees/queue-overflow.html",
            "build/air/raaml/fmea/storage-writer/storage-writer.html",
            "`src/telemetry/queue.cpp`",
            "`telemetry::EventLoop::step`",
            "`src/telemetry/storage_writer.py`",
            "`StorageWriter.flush_batch`",
        ):
            self.assertIn(expected, report_md)

        for idx, line in enumerate(report_md.splitlines(), start=1):
            self.assertLessEqual(
                len(line),
                80,
                f"Report line {idx} exceeds 80 chars ({len(line)}): {line!r}",
            )


if __name__ == "__main__":
    unittest.main()
