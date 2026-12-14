##
# @file     test_readme_include.py
# @brief    Unit and live Sphinx tests for README inclusion on docs/index.md
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit and live Sphinx HTML tests for `config/sphinx/readme_include.py`."""

# need:: VER_CORE_0001

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from sphinx.application import Sphinx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config" / "sphinx"))

import readme_include
from readme_include import (
    README_MARKER,
    _inject_root_readme,
    rewrite_readme_for_docs,
    setup,
)


class ReadmeIncludeTests(unittest.TestCase):
    """Verify README.md link updates, index injection, and live HTML output."""

    def test_rewrite_readme_links_code_spans_excludes_and_branches(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            docs = repo / "docs"
            (docs / "00-overview").mkdir(parents=True)
            (docs / "skills" / "git").mkdir(parents=True)
            (docs / "records" / "bootstrap").mkdir(parents=True)
            (docs / "00-overview" / "context.md").write_text(
                "# Context\n", encoding="utf-8"
            )
            (docs / "index.md").write_text("# Index\n", encoding="utf-8")
            (docs / "CMakeLists.txt").write_text("# cmake\n", encoding="utf-8")
            (docs / "skills" / "git" / "SKILL.md").write_text(
                "# Git\n", encoding="utf-8"
            )
            (docs / "records" / "bootstrap" / "inception-prompt.md").write_text(
                "# Brief\n", encoding="utf-8"
            )
            (repo / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            (repo / "assets").mkdir()

            raw = (
                "# Demo\n\n"
                '- [Context](./docs/00-overview/context.md#top "Ctx")\n'
                "- [Docs](docs/index.md)\n"
                '- [AGENTS.md](AGENTS.md "Governance")\n'
                "- [`AGENTS.md`](AGENTS.md)\n"
                "- [the `git` skill](docs/skills/git/SKILL.md)\n"
                "- [Brief](docs/records/bootstrap/inception-prompt.md)\n"
                "- [Build](docs/CMakeLists.txt)\n"
                "- [Assets](assets)\n"
                "- ![Logo](docs/logo.png)\n"
                "- Inline `[AGENTS.md](AGENTS.md)` and "
                "``[Context](docs/00-overview/context.md)``\n"
                "- [Web](https://example.com)\n\n"
                "```markdown\n"
                "[Keep](AGENTS.md)\n"
                "```\n"
            )

            excludes = ["skills", "records/bootstrap", ""]
            local_out = rewrite_readme_for_docs(
                raw,
                repo_root=repo,
                docs_dir=docs,
                exclude_patterns=excludes,
            )
            self.assertIn(
                '[Context](00-overview/context.md#top "Ctx")', local_out
            )
            self.assertIn("[Docs](#traceability-documentation)", local_out)
            self.assertEqual(local_out.count("- `AGENTS.md`"), 2)
            self.assertIn(
                "the `git` skill (`docs/skills/git/SKILL.md`)", local_out
            )
            self.assertIn(
                "Brief (`docs/records/bootstrap/inception-prompt.md`)",
                local_out,
            )
            self.assertIn("Build (`docs/CMakeLists.txt`)", local_out)
            self.assertIn("![Logo](docs/logo.png)", local_out)
            self.assertIn("`[AGENTS.md](AGENTS.md)`", local_out)
            self.assertIn(
                "``[Context](docs/00-overview/context.md)``", local_out
            )
            self.assertIn("[Web](https://example.com)", local_out)
            self.assertIn("[Keep](AGENTS.md)", local_out)

            url_out = rewrite_readme_for_docs(
                raw,
                repo_root=repo,
                docs_dir=docs,
                exclude_patterns=excludes,
                repo_url="https://example.org/org/air/",
            )
            self.assertIn(
                "[AGENTS.md](https://example.org/org/air/blob/main/"
                'AGENTS.md "Governance")',
                url_out,
            )
            self.assertIn(
                "[Assets](https://example.org/org/air/tree/main/assets)",
                url_out,
            )

    def test_inject_root_readme_guards_and_extension_setup(self) -> None:
        noted: list[str] = []
        fake_app = SimpleNamespace(
            srcdir=str(ROOT / "docs"),
            config=SimpleNamespace(
                exclude_patterns=[
                    "README.md",
                    "THIRD-PARTY-NOTICES.md",
                    "skills",
                    "agents",
                    "records/bootstrap",
                ]
            ),
            env=SimpleNamespace(note_dependency=noted.append),
        )

        # Non-index document is ignored.
        other_src = [f"{README_MARKER}\n\n## Other\n"]
        _inject_root_readme(fake_app, "00-overview/index", other_src)
        self.assertEqual(other_src[0], f"{README_MARKER}\n\n## Other\n")
        self.assertEqual(noted, [])

        # Index without marker is ignored.
        no_marker = ["# Plain index\n"]
        _inject_root_readme(fake_app, "index", no_marker)
        self.assertEqual(no_marker[0], "# Plain index\n")
        self.assertEqual(noted, [])

        # Missing README.md leaves marker intact without raising.
        with tempfile.TemporaryDirectory() as empty_tmp:
            missing_src = [f"{README_MARKER}\n"]
            with mock.patch.object(
                readme_include, "REPO_ROOT", Path(empty_tmp)
            ):
                _inject_root_readme(fake_app, "index", missing_src)
            self.assertEqual(missing_src[0], f"{README_MARKER}\n")
            self.assertEqual(noted, [])

        # Index with marker injects rewritten README.md and notes dependency.
        idx_src = [f"{README_MARKER}\n\n## Traceability Documentation\n"]
        _inject_root_readme(fake_app, "index", idx_src)
        self.assertNotIn(README_MARKER, idx_src[0])
        self.assertTrue(idx_src[0].startswith("# air\n"))
        self.assertIn("(00-overview/context.md)", idx_src[0])
        self.assertIn("## Traceability Documentation", idx_src[0])
        self.assertEqual(noted, [str(ROOT / "README.md")])

        # setup() registration.
        hooks: list[tuple[str, object]] = []
        reg_app = SimpleNamespace(connect=lambda ev, fn: hooks.append((ev, fn)))
        meta = setup(reg_app)
        self.assertTrue(meta["parallel_read_safe"])
        self.assertEqual(hooks, [("source-read", _inject_root_readme)])

    def test_live_sphinx_build_renders_readme_at_top_of_index_html(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "html"
            doctree_dir = Path(tmp) / "doctrees"
            status_buf = io.StringIO()
            warn_buf = io.StringIO()
            app = Sphinx(
                srcdir=str(ROOT / "docs"),
                confdir=str(ROOT / "config" / "sphinx"),
                outdir=str(out_dir),
                doctreedir=str(doctree_dir),
                buildername="html",
                status=status_buf,
                warning=warn_buf,
                warningiserror=True,
            )
            app.build(force_all=True)

            index_html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertNotIn(README_MARKER, index_html)
            body_marker = '<div class="body" role="main">'
            body_idx = index_html.find(body_marker)
            self.assertGreater(body_idx, -1)
            main_body = index_html[body_idx:]

            readme_h1 = main_body.find("<h1>air")
            readme_intro = main_body.find(
                "Architectural and Implementation Review (AIR) agent skill"
            )
            trace_h2 = main_body.find("Traceability Documentation")
            self.assertGreater(readme_h1, -1)
            self.assertGreater(readme_intro, readme_h1)
            self.assertGreater(trace_h2, readme_intro)
            self.assertIn(
                '<a class="reference internal" '
                'href="00-overview/context.html">',
                main_body,
            )
            self.assertNotIn('href="AGENTS.md"', main_body)
            self.assertIn("AGENTS.md", main_body)


if __name__ == "__main__":
    unittest.main()
