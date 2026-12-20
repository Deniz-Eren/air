##
# @file     test_skill_structure.py
# @brief    Unit tests for root AIR SKILL.md, references, and starter templates
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit tests verifying the distributable AIR Agent Skill package."""

# need:: VER_CORE_0005

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_review import validate_review_data

CONTENT_DOMAINS = frozenset(
    {
        "project_identity",
        "system_architecture",
        "technology_stack",
        "detailed_design",
        "data_architecture",
        "execution_behaviour",
        "security_reliability",
        "testing_verification",
        "documentation_maintainability",
        "future_evolution",
    }
)
INTEGRATION_DOMAINS = frozenset({"build_and_project_integration"})
SCAFFOLDING_DOMAINS = frozenset({"project_scaffolding", "dev_infrastructure"})
BASELINE_DOMAINS = CONTENT_DOMAINS | INTEGRATION_DOMAINS | SCAFFOLDING_DOMAINS


def _strip_fences(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


class SkillStructureTests(unittest.TestCase):
    """Verify Agent Skills compliance, links, and starter templates."""

    def test_root_skill_frontmatter_and_length(self) -> None:
        skill_path = ROOT / "SKILL.md"
        self.assertTrue(skill_path.is_file())
        text = skill_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        _, fm_raw, body = text.split("---", 2)
        fm = yaml.safe_load(fm_raw)
        self.assertEqual(fm["name"], "air")
        self.assertGreater(len(fm["description"].strip()), 20)
        self.assertLessEqual(len(fm["description"].strip()), 1024)
        self.assertLess(len(body.splitlines()), 500)
        self.assertIn("docs/70-validation/air/", body)
        self.assertIn("build/air/", body)

        # Verify metadata versions match starter template and sample review
        meta = fm["metadata"]
        starter = yaml.safe_load(
            (ROOT / "assets/templates/questionnaire-starter.yaml").read_text(
                encoding="utf-8"
            )
        )
        sample = yaml.safe_load(
            (ROOT / "assets/examples/sample-review.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(meta["schema_version"], starter["schema_version"])
        self.assertEqual(meta["schema_version"], sample["schema_version"])
        self.assertEqual(meta["version"], starter["skill_version"])
        self.assertEqual(meta["version"], sample["skill_version"])

    def test_skill_and_reference_links_resolve(self) -> None:
        files = [ROOT / "SKILL.md", *sorted((ROOT / "references").glob("*.md"))]
        self.assertGreaterEqual(len(files), 6)
        link_re = re.compile(r"\]\(([^) ]+)\)")
        skill_links: set[str] = set()
        for md_file in files:
            body = _strip_fences(md_file.read_text(encoding="utf-8"))
            for match in link_re.finditer(body):
                target = match.group(1).split("#", 1)[0]
                if not target or target.startswith(
                    ("http://", "https://", "mailto:")
                ):
                    continue
                resolved = (md_file.parent / target).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"Broken link in {md_file.relative_to(ROOT)} -> {target}",
                )
                if md_file == ROOT / "SKILL.md":
                    skill_links.add(str(resolved.relative_to(ROOT)))

        required_skill_links = {
            "references/methodology.md",
            "references/workflows.md",
            "references/domain-taxonomy.md",
            "references/questionnaire-design.md",
            "references/yaml-schema.md",
            "references/evolution-and-regeneration.md",
            "references/refactoring-handover.md",
            "references/known-limitations.md",
            "assets/schemas/air-review.schema.json",
            "assets/templates/validation-air-index.md",
            "assets/templates/validation-raaml-index.md",
            "assets/templates/questionnaire-starter.yaml",
            "assets/examples/lifecycle/README.md",
            "assets/examples/raaml-lifecycle/README.md",
        }
        self.assertTrue(
            required_skill_links.issubset(skill_links),
            f"Missing required links in SKILL.md: "
            f"{sorted(required_skill_links - skill_links)}",
        )

    def test_validation_index_files_name_air_skill(self) -> None:
        for rel in (
            "assets/templates/validation-air-index.md",
            "docs/70-validation/air/index.md",
        ):
            idx_path = ROOT / rel
            self.assertTrue(idx_path.is_file(), f"Missing {rel}")
            text = idx_path.read_text(encoding="utf-8")
            self.assertIn("docs/70-validation/air/", text)
            self.assertIn("build/air/", text)
            self.assertIn("`air`", text)

    def test_questionnaire_starter_validates_with_all_baseline_domains(
        self,
    ) -> None:
        starter = ROOT / "assets" / "templates" / "questionnaire-starter.yaml"
        self.assertTrue(starter.is_file())
        data = yaml.safe_load(starter.read_text(encoding="utf-8"))
        self.assertEqual(validate_review_data(data), [])
        ids = {d["id"] for d in data["domains"]}
        self.assertEqual(ids, BASELINE_DOMAINS)

        by_cat: dict[str, set[str]] = {}
        for dom in data["domains"]:
            self.assertIn("category", dom)
            by_cat.setdefault(dom["category"], set()).add(dom["id"])
        self.assertEqual(by_cat["project_content"], CONTENT_DOMAINS)
        self.assertEqual(by_cat["project_integration"], INTEGRATION_DOMAINS)
        self.assertEqual(by_cat["project_scaffolding"], SCAFFOLDING_DOMAINS)

        intg_dom = next(
            d
            for d in data["domains"]
            if d["id"] == "build_and_project_integration"
        )
        self.assertEqual(
            {s["id"] for s in intg_dom["sections"]},
            {
                "build_system_structure",
                "test_harness_integration",
                "structural_consistency",
            },
        )

        scaf_dom = next(
            d for d in data["domains"] if d["id"] == "project_scaffolding"
        )
        scaf_sec_ids = {s["id"] for s in scaf_dom["sections"]}
        self.assertEqual(
            scaf_sec_ids,
            {"agent_governance", "skills", "scripts_and_git_hooks"},
        )

    def test_taxonomy_and_skill_document_scaffolding_segregation(self) -> None:
        taxonomy = (ROOT / "references" / "domain-taxonomy.md").read_text(
            encoding="utf-8"
        )
        for token in (
            "project_content",
            "project_integration",
            "project_scaffolding",
            "build_and_project_integration",
            "INTG-001",
            "CMakeLists.txt",
            "CTest",
            "AGENTS.md",
            "SCAF-001",
            ".agents/skills/",
            "artifact_scope",
            "system_skill",
            "project_local",
            "modifiable_locally",
            "upstream_producer",
            "1:1 `skill_name` and",
            "isolated review",
        ):
            self.assertIn(token, taxonomy)

        self.assertRegex(
            taxonomy,
            r"Give each read-only `system_skill` one decision with 1:1\s+"
            r"`skill_name` and\s+`upstream_producer`",
        )
        self.assertRegex(
            taxonomy,
            r"Equivalent `project_local` skills can use one decision unless\s+"
            r"one skill\s+must have an isolated review",
        )

        workflows = (ROOT / "references" / "workflows.md").read_text(
            encoding="utf-8"
        )
        for token in (
            "project_integration",
            ".agents/skills/",
            "modifiable_locally: false",
            "upstream_producer",
        ):
            self.assertIn(token, workflows)

        skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("project_content", skill_md)
        self.assertIn("project_integration", skill_md)
        self.assertIn("project_scaffolding", skill_md)

    def test_skill_and_references_specify_visual_diagram_review(self) -> None:
        def _extract_section(doc: str, heading: str, next_heading: str) -> str:
            start = doc.index(heading)
            end = doc.index(next_heading, start)
            return doc[start:end]

        skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        q_design = (ROOT / "references" / "questionnaire-design.md").read_text(
            encoding="utf-8"
        )
        workflows = (ROOT / "references" / "workflows.md").read_text(
            encoding="utf-8"
        )
        evolution = (
            ROOT / "references" / "evolution-and-regeneration.md"
        ).read_text(encoding="utf-8")

        skill_p3 = _extract_section(
            skill_md,
            "6. **Visual diagram review",
            "### Phase 4: Human Review",
        )
        skill_p5 = _extract_section(
            skill_md,
            "### Phase 5: Review Evolution Cycle",
            "### Phase 6: Review Completion and Approval",
        )
        wf_p3 = _extract_section(
            workflows,
            "7. **Examine each generated diagram visually",
            "### Sphinx (",
        )
        wf_p5 = _extract_section(
            workflows,
            "7. **Examine added or changed diagrams visually",
            "8. Return",
        )
        q_s51 = _extract_section(
            q_design,
            "### 5.1 Mandatory Visual Inspection of Generated Diagrams",
            "## 6. On-Demand Code Drill-Downs",
        )
        evo_s6 = _extract_section(
            evolution,
            "6. **Examine added or changed diagrams visually",
            "## 7. Versioning, Superseded Decisions, and Change Reports",
        )

        # Phase 3 and Phase 5 in SKILL.md and workflows.md must both require
        # visual diagram review at the exact visual-review step.
        for label, sec in (
            ("SKILL.md Phase 3 Step 6", skill_p3),
            ("workflows.md Phase 3 Step 7", wf_p3),
            ("evolution-and-regeneration.md Section 6 Step 6", evo_s6),
            ("questionnaire-design.md Section 5.1", q_s51),
        ):
            norm = re.sub(r"\s+", " ", sec)
            lower = norm.lower()
            self.assertIn("screenshot", lower, label)
            self.assertIn("build/air/index.html", norm, label)
            self.assertIn("build/air/raaml/", norm, label)
            self.assertIn("stays in the", lower, label)
            self.assertIn("overlap on text", lower, label)
            self.assertIn("no browser", lower, label)
            self.assertIn("generate_app.py", norm, label)
            self.assertIn("--strict-app", norm, label)
            self.assertIn("mermaid-offline.js", norm, label)
            self.assertIn("lint_diagrams.py", norm, label)
            self.assertIn("Node.js", norm, label)

        wf_p5_norm = re.sub(r"\s+", " ", wf_p5)
        q_s51_norm = re.sub(r"\s+", " ", q_s51)
        evo_s6_norm = re.sub(r"\s+", " ", evo_s6)
        wf_p3_norm = re.sub(r"\s+", " ", wf_p3)
        self.assertIn(
            "visual review of diagrams", re.sub(r"\s+", " ", skill_p5).lower()
        )
        self.assertIn("build/air/", skill_p5)
        self.assertIn("Section 5.1", wf_p5_norm)
        self.assertIn("screenshot", wf_p5_norm.lower())
        self.assertIn("build/air/raaml/", wf_p5_norm)
        self.assertIn("no browser", wf_p5_norm.lower())

        # All five checklist items and the repair-regenerate-examine loop must
        # be present in Section 5.1.
        for item in (
            "Correct SVG output:",
            "Page fit:",
            "All text shown:",
            "Clear text:",
            "Correct layout and links:",
            "Repair and examine again:",
            "Platforms without a browser:",
            "inline SVG",
            "--strict-app",
            ".visual-check/",
        ):
            self.assertIn(item, q_s51_norm)
        self.assertIn("Do not commit screenshots", q_s51_norm)
        self.assertIn("Remove temporary screenshots", q_s51_norm)
        self.assertIn("Remove temporary screenshots", evo_s6_norm)
        self.assertIn("Section 5.1", wf_p3_norm)
        self.assertIn("Section 5.1", evo_s6_norm)

    def test_skill_references_document_offline_mermaid_and_validator_rules(
        self,
    ) -> None:
        docs = {
            "SKILL.md": (ROOT / "SKILL.md").read_text(encoding="utf-8"),
            "references/questionnaire-design.md": (
                ROOT / "references" / "questionnaire-design.md"
            ).read_text(encoding="utf-8"),
            "references/workflows.md": (
                ROOT / "references" / "workflows.md"
            ).read_text(encoding="utf-8"),
            "references/known-limitations.md": (
                ROOT / "references" / "known-limitations.md"
            ).read_text(encoding="utf-8"),
            "references/evolution-and-regeneration.md": (
                ROOT / "references" / "evolution-and-regeneration.md"
            ).read_text(encoding="utf-8"),
        }
        for name in (
            "SKILL.md",
            "references/questionnaire-design.md",
            "references/workflows.md",
            "references/known-limitations.md",
            "references/evolution-and-regeneration.md",
        ):
            text = docs[name]
            self.assertIn("subgraph", text, name)
            self.assertIn("-->>", text, name)
            self.assertIn("Note over", text, name)
            self.assertIn("lint_diagrams.py", text, name)
            self.assertIn("Node.js", text, name)

        for name in (
            "SKILL.md",
            "references/workflows.md",
            "references/known-limitations.md",
        ):
            text = docs[name]
            self.assertIn("CODE_TAG_EXCLUDE", text, name)
            self.assertIn("exclude_patterns", text, name)
            self.assertIn("exclude_paths", text, name)
            self.assertIn(
                "does not affect direct",
                re.sub(r"\s+", " ", text),
                name,
            )
            self.assertIn("ste_check.py", text, name)
            self.assertIn("check_text.py", text, name)
            self.assertIn("--check-symbols", text, name)

        conf = (ROOT / "config" / "sphinx" / "conf.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("CODE_TAG_EXCLUDE", conf)
        self.assertIn("separate lists", conf)
        self.assertNotIn("*CODE_TAG_EXCLUDE", conf)

    def test_skill_references_and_readme_document_raaml_workflow_and_configs(
        self,
    ) -> None:
        docs = {
            "SKILL.md": (ROOT / "SKILL.md").read_text(encoding="utf-8"),
            "README.md": (ROOT / "README.md").read_text(encoding="utf-8"),
            "references/workflows.md": (
                ROOT / "references" / "workflows.md"
            ).read_text(encoding="utf-8"),
            "references/evolution-and-regeneration.md": (
                ROOT / "references" / "evolution-and-regeneration.md"
            ).read_text(encoding="utf-8"),
            "references/questionnaire-design.md": (
                ROOT / "references" / "questionnaire-design.md"
            ).read_text(encoding="utf-8"),
            "references/known-limitations.md": (
                ROOT / "references" / "known-limitations.md"
            ).read_text(encoding="utf-8"),
            "assets/templates/validation-raaml-index.md": (
                ROOT / "assets" / "templates" / "validation-raaml-index.md"
            ).read_text(encoding="utf-8"),
        }

        conformance_claim_re = re.compile(
            r"(?<!no\s)(?<!not\s)(?<!never\s)"
            r"(?:"
            r"\b(?:conforms|compliant|conformant)\s+(?:with|to)\s+"
            r"(?:the\s+)?OMG\s+RAAML"
            r"|\bOMG\s+RAAML(?:\s+1\.1)?\s+(?:compliant|conformant)\b"
            r")",
            re.IGNORECASE,
        )
        for name, text in docs.items():
            norm = re.sub(r"\s+", " ", text)
            self.assertIn("based on OMG RAAML 1.1", norm, name)
            self.assertIn("docs/70-validation/raaml/", norm, name)
            self.assertIsNone(
                conformance_claim_re.search(norm),
                f"{name} must not claim OMG RAAML conformance/compliance",
            )

        for name in (
            "SKILL.md",
            "README.md",
            "references/workflows.md",
            "references/evolution-and-regeneration.md",
            "references/questionnaire-design.md",
        ):
            norm = re.sub(r"\s+", " ", docs[name])
            for token in (
                "raaml_fta",
                "raaml_fmea",
                "element_links[]",
                "build/air/raaml/",
                "fta-1.0",
                "fmea-1.0",
            ):
                self.assertIn(token, norm, f"{name} missing {token}")

        for name in (
            "SKILL.md",
            "references/workflows.md",
            "references/known-limitations.md",
        ):
            norm = re.sub(r"\s+", " ", docs[name])
            for token in (
                ".editorconfig",
                "docs/70-validation/raaml/**.{yaml,yml}",
                ".docs-traceability-setup.yml",
                "code_tag_exclude",
                "toctree",
                "raaml/index",
                "exclude_patterns",
                "70-validation/raaml",
            ):
                self.assertIn(token, norm, f"{name} missing {token}")

        # Verify this repository's own .editorconfig and
        # .docs-traceability-setup.yml include the RAAML exclusions.
        editorconfig = (ROOT / ".editorconfig").read_text(encoding="utf-8")
        raaml_section = re.search(
            r"^\[docs/70-validation/raaml/\*\*\.\{yaml,yml\}\]\s*\n"
            r"(?:[^\[]*\n)*?max_line_length\s*=\s*off\b",
            editorconfig,
            re.MULTILINE,
        )
        self.assertIsNotNone(
            raaml_section,
            ".editorconfig must disable max_line_length for "
            "docs/70-validation/raaml/**.{yaml,yml}",
        )

        trace_cfg = yaml.safe_load(
            (ROOT / ".docs-traceability-setup.yml").read_text(encoding="utf-8")
        )
        self.assertIn(
            "docs/70-validation/raaml",
            trace_cfg["model"]["code_tag_exclude"],
        )


if __name__ == "__main__":
    unittest.main()
