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

BASELINE_DOMAINS = frozenset(
    {
        "project_identity",
        "system_architecture",
        "technology_stack",
        "detailed_design",
        "data_architecture",
        "execution_behaviour",
        "security_reliability",
        "testing_verification",
        "dev_infrastructure",
        "documentation_maintainability",
        "future_evolution",
    }
)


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

    def test_skill_and_reference_links_resolve(self) -> None:
        files = [ROOT / "SKILL.md", *sorted((ROOT / "references").glob("*.md"))]
        self.assertGreaterEqual(len(files), 6)
        link_re = re.compile(r"\]\(([^) ]+)\)")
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

    def test_validation_index_template_names_air_skill(self) -> None:
        tpl = ROOT / "assets" / "templates" / "validation-air-index.md"
        self.assertTrue(tpl.is_file())
        text = tpl.read_text(encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()
