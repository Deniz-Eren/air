##
# @file     test_mermaid_lint.py
# @brief    Tests for the offline Mermaid renderer, linter, and Node bridge
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for mermaid-offline.js diagnostics and tools/air/lint_diagrams.py."""

# need:: VER_APP_0006

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "air"))

import lint_diagrams
from lint_diagrams import (
    DiagramRef,
    LintFinding,
    iter_review_diagrams,
    lint_mermaid_sources,
    lint_review_diagrams,
)

MERMAID_JS = ROOT / "assets" / "templates" / "app" / "mermaid-offline.js"
HAS_NODE = shutil.which("node") is not None


def _lint(source: str) -> dict:
    proc = subprocess.run(
        [
            shutil.which("node") or "node",
            "-e",
            (
                "const fs=require('fs');"
                f"const M=require({json.dumps(str(MERMAID_JS))});"
                "const input=JSON.parse(fs.readFileSync(0,'utf8'));"
                "process.stdout.write(JSON.stringify(M.lintDiagram("
                "input.source)));"
            ),
        ],
        input=json.dumps({"source": source}),
        text=True,
        capture_output=True,
        check=False,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node lint failed ({proc.returncode}):\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _codes(result: dict) -> list[str]:
    return [d["code"] for d in result["diagnostics"]]


def _svg_size(svg: str) -> tuple[int, int]:
    vb = re.search(r'viewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"', svg)
    w = re.search(r'\bwidth="(\d+)"', svg)
    h = re.search(r'\bheight="(\d+)"', svg)
    assert vb is not None and w is not None and h is not None, svg
    return int(w.group(1)), int(h.group(1))


class DiagramExtractionTests(unittest.TestCase):
    """Verify diagram extraction and CLI behavior."""

    def test_iter_review_diagrams_locations_and_ids(self) -> None:
        data = {
            "project": {
                "diagrams": [{"id": "D-P", "mermaid": "flowchart TD\n A-->B"}]
            },
            "decisions": [
                {
                    "diagrams": [
                        {"id": "D-D", "mermaid": "flowchart TD\n C-->D"}
                    ],
                    "architecture_comparison": {
                        "existing": {"diagram_mermaid": "graph LR\n E-->F"},
                        "recommended": {"diagram_mermaid": "graph LR\n G-->H"},
                        "alternative": {"diagram_mermaid": "graph LR\n I-->J"},
                    },
                }
            ],
            "code_walkthroughs": [
                {
                    "diagrams": [
                        {"id": "D-W", "mermaid": "sequenceDiagram\n A->>B: x"}
                    ]
                }
            ],
        }
        refs = iter_review_diagrams(data)
        self.assertEqual(
            refs,
            [
                DiagramRef(
                    "project.diagrams[0].mermaid",
                    "D-P",
                    "flowchart TD\n A-->B",
                ),
                DiagramRef(
                    "decisions[0].diagrams[0].mermaid",
                    "D-D",
                    "flowchart TD\n C-->D",
                ),
                DiagramRef(
                    "decisions[0].architecture_comparison.existing"
                    ".diagram_mermaid",
                    None,
                    "graph LR\n E-->F",
                ),
                DiagramRef(
                    "decisions[0].architecture_comparison.recommended"
                    ".diagram_mermaid",
                    None,
                    "graph LR\n G-->H",
                ),
                DiagramRef(
                    "decisions[0].architecture_comparison.alternative"
                    ".diagram_mermaid",
                    None,
                    "graph LR\n I-->J",
                ),
                DiagramRef(
                    "code_walkthroughs[0].diagrams[0].mermaid",
                    "D-W",
                    "sequenceDiagram\n A->>B: x",
                ),
            ],
        )

    def test_lint_mermaid_sources_missing_node_and_start_failure(self) -> None:
        with (
            mock.patch.object(lint_diagrams.shutil, "which", return_value=None),
            self.assertRaises(RuntimeError) as ctx,
        ):
            lint_mermaid_sources([("a", "flowchart TD\n A-->B")])
        self.assertEqual(
            str(ctx.exception),
            "Node.js is required for Mermaid diagram linting (--strict-app). "
            "Install Node.js and retry.",
        )
        with (
            mock.patch.object(
                lint_diagrams.shutil, "which", return_value="/no/node"
            ),
            mock.patch.object(
                lint_diagrams.subprocess,
                "run",
                side_effect=OSError("cannot start"),
            ),
            self.assertRaises(RuntimeError) as ctx2,
        ):
            lint_mermaid_sources([("a", "flowchart TD\n A-->B")])
        self.assertEqual(str(ctx2.exception), str(ctx.exception))

    def test_lint_mermaid_sources_failure_modes(self) -> None:
        with mock.patch.object(
            lint_diagrams.shutil, "which", return_value="/usr/bin/node"
        ):
            proc = subprocess.CompletedProcess(
                ["node"], 2, "", "syntax failure"
            )
            with (
                mock.patch.object(
                    lint_diagrams.subprocess, "run", return_value=proc
                ),
                self.assertRaises(RuntimeError) as ctx,
            ):
                lint_mermaid_sources([("a", "x")])
            self.assertIn("Mermaid diagram linter failed:", str(ctx.exception))

            timeout = subprocess.TimeoutExpired(["node"], 60)
            with (
                mock.patch.object(
                    lint_diagrams.subprocess, "run", side_effect=timeout
                ),
                self.assertRaises(RuntimeError) as ctx_t,
            ):
                lint_mermaid_sources([("a", "x")])
            self.assertIn(
                "Mermaid diagram linter failed:", str(ctx_t.exception)
            )

            bad = subprocess.CompletedProcess(["node"], 0, "not json", "")
            with (
                mock.patch.object(
                    lint_diagrams.subprocess, "run", return_value=bad
                ),
                self.assertRaises(RuntimeError) as ctx_j,
            ):
                lint_mermaid_sources([("a", "x")])
            self.assertIn(
                "Mermaid diagram linter failed:", str(ctx_j.exception)
            )

    def test_lint_diagrams_cli_exit_codes_and_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.yaml"
            good.write_text(
                yaml.safe_dump(
                    {
                        "project": {
                            "diagrams": [
                                {
                                    "id": "OK",
                                    "mermaid": "flowchart TD\n A-->B",
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            bad = Path(td) / "bad.yaml"
            bad.write_text(
                yaml.safe_dump(
                    {
                        "project": {
                            "diagrams": [
                                {
                                    "id": "BAD",
                                    "mermaid": "classDiagram\n class A",
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            warn = Path(td) / "warn.yaml"
            warn.write_text(
                yaml.safe_dump(
                    {
                        "project": {
                            "diagrams": [
                                {
                                    "id": "WARN",
                                    "mermaid": "flowchart LR\n A-->B",
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            broken = Path(td) / "broken.yaml"
            broken.write_text("a: [unclosed\n", encoding="utf-8")

            import contextlib
            import io

            if HAS_NODE:
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = lint_diagrams.main([str(good)])
                self.assertEqual(rc, 0)
                self.assertIn(f"OK: {good}", out.getvalue())

                out2 = io.StringIO()
                with contextlib.redirect_stdout(out2):
                    rc2 = lint_diagrams.main([str(bad)])
                self.assertEqual(rc2, 1)
                self.assertIn("(BAD)", out2.getvalue())
                self.assertIn("[unsupported_header] (error)", out2.getvalue())

                out3 = io.StringIO()
                with contextlib.redirect_stdout(out3):
                    rc3 = lint_diagrams.main([str(warn)])
                self.assertEqual(rc3, 0)
                self.assertIn(
                    "[flowchart_direction] (warning)", out3.getvalue()
                )
                self.assertIn("(line 1)", out3.getvalue())

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc4 = lint_diagrams.main([str(Path(td) / "missing.yaml")])
            self.assertEqual(rc4, 2)
            self.assertIn("error:", err.getvalue())

            err2 = io.StringIO()
            with contextlib.redirect_stderr(err2):
                rc5 = lint_diagrams.main([str(broken)])
            self.assertEqual(rc5, 2)
            self.assertIn("error:", err2.getvalue())

    def test_lint_finding_dataclass_shape(self) -> None:
        f = LintFinding("loc", "id", "code", "warning", "msg", 3)
        self.assertEqual(f.severity, "warning")
        self.assertEqual(f.line, 3)


@unittest.skipUnless(HAS_NODE, "Node.js not available")
class MermaidRendererLintTests(unittest.TestCase):
    """Verify renderer fixes and the diagnostic contract."""

    def test_lint_diagram_shape_and_svg_attributes(self) -> None:
        res = _lint("flowchart TD\n A-->B")
        self.assertEqual(set(res), {"svg", "fallback", "diagnostics"})
        self.assertFalse(res["fallback"])
        self.assertEqual(res["diagnostics"], [])
        vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', res["svg"])
        self.assertIsNotNone(vb)
        w, h = _svg_size(res["svg"])
        self.assertEqual((w, h), (int(vb.group(1)), int(vb.group(2))))

    def test_svg_width_height_on_all_types_and_fallback(self) -> None:
        cases = [
            "flowchart TD\n A-->B",
            "sequenceDiagram\n A->>B: hi",
            "stateDiagram-v2\n [*] --> Active",
            "erDiagram\n USER ||--o{ ORDER : places",
            "",
        ]
        for source in cases:
            res = _lint(source)
            w, h = _svg_size(res["svg"])
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)

    def test_unsupported_header_and_empty_diagram(self) -> None:
        res = _lint("erDiagram\n USER ||--o{ ORDER : places")
        self.assertTrue(res["fallback"])
        self.assertEqual(_codes(res), ["unsupported_header"])
        self.assertEqual(res["diagnostics"][0]["severity"], "error")
        self.assertEqual(res["diagnostics"][0]["line"], 1)

        res2 = _lint("   ")
        self.assertTrue(res2["fallback"])
        self.assertIn("empty_diagram", _codes(res2))
        self.assertIsNone(res2["diagnostics"][0]["line"])

    def test_subgraph_rejected_and_no_phantom_nodes(self) -> None:
        source = (
            "flowchart TD\n"
            '  subgraph grp["Group"]\n'
            "    direction TB\n"
            '    S1["Top"] ~~~ S2["Bottom"]\n'
            "    linkStyle 0 stroke:none\n"
            "  end\n"
            "  A --> grp\n"
        )
        res = _lint(source)
        self.assertTrue(res["fallback"])
        codes = _codes(res)
        self.assertIn("unsupported_subgraph", codes)
        self.assertIn("edge_to_subgraph", codes)
        self.assertIn("Mermaid source preview", res["svg"])
        self.assertNotIn("marker-end", res["svg"])
        # Diagnostics sort by line then code then message.
        lines = [d["line"] for d in res["diagnostics"]]
        self.assertEqual(lines, sorted(lines))

    def test_class_style_link_click_lines_ignored(self) -> None:
        source = (
            "flowchart TD\n"
            "  A --> B\n"
            "  classDef red fill:#f00\n"
            "  class A red\n"
            "  style A fill:#fff\n"
            "  linkStyle 0 stroke:none\n"
            '  click A "https://example.org"\n'
        )
        res = _lint(source)
        self.assertEqual(res["diagnostics"], [])
        self.assertFalse(res["fallback"])

    def test_unrecognized_line_and_state_note_and_bad_line(self) -> None:
        res = _lint("flowchart TD\n A --> B\n not a valid line")
        self.assertTrue(res["fallback"])
        self.assertIn("unrecognized_line", _codes(res))
        self.assertEqual(res["diagnostics"][0]["line"], 3)

        st = _lint(
            "stateDiagram-v2\n note right of Active: wait\n [*] --> Active"
        )
        self.assertTrue(st["fallback"])
        self.assertIn("unsupported_construct", _codes(st))

        st2 = _lint("stateDiagram\n [*] --> Active\n bogus line")
        self.assertTrue(st2["fallback"])
        self.assertIn("unrecognized_line", _codes(st2))

    def test_quoted_edge_labels(self) -> None:
        res = _lint('flowchart LR\n A -->|"IPC"| B')
        self.assertFalse(res["fallback"])
        self.assertNotIn("quoted_edge_label", _codes(res))
        self.assertIn("IPC", res["svg"])

        res2 = _lint('flowchart LR\n A -->|""IPC""| B')
        self.assertIn("quoted_edge_label", _codes(res2))
        quoted = [
            d for d in res2["diagnostics"] if d["code"] == "quoted_edge_label"
        ]
        self.assertEqual(quoted[0]["severity"], "error")

    def test_node_label_wrap_no_truncation_and_overflow(self) -> None:
        long_label = (
            "one two three four five six seven eight nine ten eleven twelve"
        )
        res = _lint('flowchart TD\n A["' + long_label + '"] --> B["End"]')
        self.assertNotIn("node_label_truncated", _codes(res))
        svg = res["svg"]
        for token in ("one", "six", "eleven", "twelve"):
            self.assertIn(token, svg)
        # Height must grow for the multi-line label.
        self.assertIn('height="', svg)

        # Terminal circles have a 32px usable width.
        res2 = _lint("flowchart TD\n [*] --> A")
        self.assertIn("node_label_overflow", _codes(res2))
        self.assertFalse(res2["fallback"])

    def test_direction_warning_rule(self) -> None:
        wide = "flowchart TD\n  A --> B\n  A --> C\n  A --> D\n  A --> E"
        res = _lint(wide)
        self.assertIn("flowchart_direction", _codes(res))
        diag = res["diagnostics"][0]
        self.assertEqual(diag["severity"], "warning")
        self.assertEqual(diag["line"], 1)
        self.assertFalse(res["fallback"])

        auto = wide.replace("flowchart TD", "flowchart AUTO")
        self.assertNotIn("flowchart_direction", _codes(_lint(auto)))

        narrow_lr = "flowchart LR\n A --> B"
        self.assertIn("flowchart_direction", _codes(_lint(narrow_lr)))

        good_lr = wide.replace("flowchart TD", "flowchart LR")
        self.assertNotIn("flowchart_direction", _codes(_lint(good_lr)))

    def test_edge_label_overflow_with_many_lines(self) -> None:
        many = "<br/>".join(["line"] * 20)
        res = _lint('flowchart TD\n A -->|"' + many + '"| B')
        self.assertIn("edge_label_overflow", _codes(res))

    def test_edge_label_overlap_when_crowded(self) -> None:
        source = (
            "flowchart TD\n"
            "  A -->|first label| B\n"
            "  A -->|second label| B\n"
            "  A -->|third label| B\n"
            "  A -->|fourth label| B\n"
            "  A -->|fifth label| B\n"
            "  A -->|sixth label| B\n"
            "  A -->|seventh label| B\n"
            "  A -->|eighth label| B\n"
            "  A -->|ninth label| B\n"
            "  A -->|tenth label| B\n"
        )
        res = _lint(source)
        self.assertIn("edge_label_overlap", _codes(res))

    def test_edge_through_node_detour_or_diagnostic(self) -> None:
        source = (
            "flowchart TD\n"
            "  FORMAL --> DOCS\n"
            "  DOCS --> ARM\n"
            "  FORMAL --> ARM\n"
        )
        res = _lint(source)
        self.assertFalse(res["fallback"])
        # The detour must prevent an edge through the intermediate node.
        self.assertNotIn("edge_through_node", _codes(res))

    def test_sequence_arrows_and_hyphenated_actors(self) -> None:
        for line in (
            "Sys-->>App: a",
            "Sys-->App: b",
            "Krn-->>App: c",
            "web-app->>db: d",
        ):
            res = _lint(
                "sequenceDiagram\n  participant Sys\n  participant Krn\n"
                "  participant App\n  participant web-app\n"
                "  participant db\n  " + line
            )
            self.assertFalse(res["fallback"], line)
            self.assertNotIn("unrecognized_line", _codes(res), line)
            self.assertNotIn("Sys-", res["svg"], line)
            self.assertNotIn("Krn-", res["svg"], line)

    def test_sequence_note_over_and_unsupported_constructs(self) -> None:
        res = _lint(
            "sequenceDiagram\n"
            "  participant App\n"
            "  participant Krn\n"
            "  Note over App,Krn: shared state\n"
            "  App->>Krn: call\n"
        )
        self.assertFalse(res["fallback"])
        self.assertIn("shared state", res["svg"])
        self.assertIn("#fef9c3", res["svg"])
        self.assertIn("#ca8a04", res["svg"])

        # Note over creates missing actors.
        res2 = _lint("sequenceDiagram\n  Note over Ghost: hello")
        self.assertFalse(res2["fallback"])
        self.assertIn("Ghost", res2["svg"])

        bad_note = _lint(
            "sequenceDiagram\n  participant A\n"
            "  participant B\n  participant C\n"
            "  Note over A,B,C: too many"
        )
        self.assertTrue(bad_note["fallback"])
        self.assertIn("unrecognized_line", _codes(bad_note))

        malformed = _lint("sequenceDiagram\n  Note over A B")
        self.assertTrue(malformed["fallback"])
        self.assertIn("unrecognized_line", _codes(malformed))

        for directive in (
            "alt x",
            "else",
            "end",
            "loop x",
            "opt x",
            "par x",
            "and x",
            "critical x",
            "option x",
            "break x",
            "rect x",
            "activate A",
            "deactivate A",
            "autonumber",
            "box x",
        ):
            r = _lint("sequenceDiagram\n  participant A\n  " + directive)
            self.assertTrue(r["fallback"], directive)
            self.assertIn("unsupported_construct", _codes(r), directive)

        side = _lint("sequenceDiagram\n  Note left of A: x")
        self.assertTrue(side["fallback"])
        self.assertIn("unsupported_construct", _codes(side))

        right = _lint("sequenceDiagram\n  Note right of A: x")
        self.assertTrue(right["fallback"])
        self.assertIn("unsupported_construct", _codes(right))

        other = _lint("sequenceDiagram\n  participant A\n  ???")
        self.assertTrue(other["fallback"])
        self.assertIn("unrecognized_line", _codes(other))

    def test_sequence_text_wrapping_and_overflow(self) -> None:
        wrapped = _lint(
            "sequenceDiagram\n"
            "  participant A as A Very Long Actor Label Here\n"
            "  participant B\n"
            "  A->>B: a fairly long message that should wrap onto lines\n"
            "  Note over A,B: a note that wraps across the columns\n"
        )
        self.assertFalse(wrapped["fallback"])
        # Wrapped actor label is split into multiple text lines.
        self.assertGreater(wrapped["svg"].count("<text"), 4)

        actor_over = _lint(
            "sequenceDiagram\n"
            "  participant A as ABCDEFGHIJKLMNOPQRSTUVWXYZ\n"
            "  A->>A: x"
        )
        self.assertIn("sequence_text_overflow", _codes(actor_over))

        msg_over = _lint(
            "sequenceDiagram\n"
            "  participant A\n  participant B\n"
            "  A->>B: ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789\n"
        )
        self.assertIn("sequence_text_overflow", _codes(msg_over))

        note_over = _lint(
            "sequenceDiagram\n"
            "  participant A\n  participant B\n"
            "  Note over A,B: ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ\n"
        )
        self.assertIn("sequence_text_overflow", _codes(note_over))

    def test_diagnostic_sorting_and_deduplication(self) -> None:
        source = "flowchart TD\n  bogus line\n  subgraph g\n  end\n  A --> g\n"
        res = _lint(source)
        diags = res["diagnostics"]
        keys = [
            (
                d["line"] if d["line"] is not None else float("inf"),
                d["code"],
                d["message"],
            )
            for d in diags
        ]
        self.assertEqual(keys, sorted(keys))
        tuples = [(d["code"], d["line"], d["message"]) for d in diags]
        self.assertEqual(len(tuples), len(set(tuples)))

    def test_lint_review_diagrams_via_node(self) -> None:
        data = {
            "project": {
                "diagrams": [
                    {
                        "id": "D1",
                        "mermaid": "flowchart TD\n A-->B",
                    }
                ]
            }
        }
        findings = lint_review_diagrams(data)
        self.assertEqual(findings, [])

        bad = {
            "project": {
                "diagrams": [
                    {
                        "id": "D1",
                        "mermaid": "classDiagram\n class A",
                    }
                ]
            }
        }
        findings2 = lint_review_diagrams(bad)
        self.assertEqual(len(findings2), 1)
        self.assertEqual(findings2[0].location, "project.diagrams[0].mermaid")
        self.assertEqual(findings2[0].diagram_id, "D1")
        self.assertEqual(findings2[0].code, "unsupported_header")
        self.assertEqual(findings2[0].severity, "error")


if __name__ == "__main__":
    unittest.main()
