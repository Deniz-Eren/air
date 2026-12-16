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
            "assets/templates/questionnaire-starter.yaml",
            "assets/examples/lifecycle/README.md",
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


if __name__ == "__main__":
    unittest.main()
