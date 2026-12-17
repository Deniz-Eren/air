##
# @file     test_raaml_integration.py
# @brief    Unit tests for AIR RAAML validation, HTML generation, and links
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Unit tests for `tools/air/raaml_integration.py`."""

# need:: VER_APP_0007

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "air"))

from raaml_integration import (
    RaamlBackend,
    RaamlIntegrationError,
    RaamlLinkError,
    RaamlUnavailableError,
    RaamlValidationError,
    discover_raaml_backend,
    ensure_raaml_validation_dir,
    format_display_path,
    inject_element_links,
    main,
    render_raaml_analysis,
    render_review_raaml_analyses,
    validate_raaml_file,
)

VALID_FTA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fta-1.0
tree:
  name: kernel-panic-tree
  description: Unwanted kernel panic during page fault handling
  transferOut: false
  topEvent: kernel-panic
events:
  kernel-panic:
    kind: TopEvent
    description: The kernel panics inside page_fault_handler
  unhandled-fault:
    kind: IntermediateEvent
    description: A fault bypasses the guard-check barrier
  bad-pte:
    kind: BasicEvent
    description: Corrupt page table entry in mm_walk
    probability: 0.001
  guard-disabled:
    kind: HouseEvent
    description: Guard page protection is disabled in config
    probability: OCCURS
gates:
  fault-gate:
    kind: OR
    description: Bad PTE or subtree fault causes unhandled fault
    inputs:
      - bad-pte
      - tree: subtrees/allocator-oom.yaml
    output: unhandled-fault
  top-gate:
    kind: INHIBIT
    description: Unhandled fault triggers panic when guard is disabled
    inputs: [unhandled-fault]
    condition: [guard-disabled]
    output: kernel-panic
"""

VALID_SUBTREE_FTA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fta-1.0
tree:
  name: allocator-oom
  description: Page allocator exhaustion subtree
  transferOut: true
  topEvent: oom-exhausted
events:
  oom-exhausted:
    kind: TopEvent
    description: No free pages remain in the page allocator
  slab-leak:
    kind: BasicEvent
    description: Unbounded slab allocation leaks frames
    probability: 0.002
gates:
  oom-gate:
    kind: OR
    inputs: [slab-leak]
    output: oom-exhausted
"""

VALID_FMEA_YAML = """\
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
format: fmea-1.0
item:
  name: page-allocator
  description: Core kernel physical page allocator in mm_alloc
  id: MM-ALLOC
failureMode:
  kind: LossOfFunction
  description: Allocator fails to return free frames under pressure
  detectability: 4
  premitigationDetectabilities: [6]
causes:
  slab-exhausted:
    description: Slab cache in mm_slab consumes all free pages
    occurrence: 0.01
    premitigationOccurrences: [0.05]
effects:
  panic-effect:
    description: Kernel panics during page fault handling
    severity: 9
    premitigationSeverities: [9]
rpn:
  RPN: 0.36
  previousRPNValues: [2.7]
"""


def _build_mock_raaml_backend() -> RaamlBackend:
    """Create a deterministic in-process Python raaml backend for unit tests."""

    class _MockFinding:
        def __init__(self, message: str) -> None:
            self._msg = message

        def render(self) -> str:
            return self._msg

    class _MockResult:
        def __init__(self, findings: list[_MockFinding]) -> None:
            self.findings = findings

        @property
        def ok(self) -> bool:
            return len(self.findings) == 0

    def _validate_file(path: Path) -> _MockResult:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return _MockResult([_MockFinding("root must be a mapping")])
        fmt = doc.get("format")
        if fmt == "fta-1.0":
            allowed = {"format", "tree", "events", "gates"}
            extra = set(doc.keys()) - allowed
            if extra:
                return _MockResult(
                    [_MockFinding(f"unknown keys: {sorted(extra)}")]
                )
            return _MockResult([])
        if fmt == "fmea-1.0":
            allowed = {
                "format",
                "item",
                "failureMode",
                "causes",
                "effects",
                "rpn",
            }
            extra = set(doc.keys()) - allowed
            if extra:
                return _MockResult(
                    [_MockFinding(f"unknown keys: {sorted(extra)}")]
                )
            rpn = doc.get("rpn") or {}
            if rpn.get("RPN") == 999:
                return _MockResult([_MockFinding("RPN mismatch")])
            return _MockResult([])
        return _MockResult([_MockFinding(f"unsupported format '{fmt}'")])

    def _render_analysis(file_path: Path, output_format: str = "html") -> str:
        assert output_format == "html"
        res = _validate_file(file_path)
        if not res.ok:
            raise ValueError("; ".join(f.render() for f in res.findings))
        doc = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        fmt = doc["format"]
        if fmt == "fta-1.0":
            name = doc["tree"]["name"]
            desc = doc["tree"].get("description", "")
            divs: list[str] = []
            for ename, edata in doc["events"].items():
                kind = edata["kind"]
                edesc = edata.get("description", "")
                divs.append(
                    f"<div class='node-box' title='{kind}: {ename}\n{edesc}' "
                    f"style='left:10px;top:10px;width:200px;height:80px;'>"
                    f"<div class='node-title'>{ename}</div>"
                    f"<div class='node-desc'>{edesc}</div></div>"
                )
            for gname, gdata in (doc.get("gates") or {}).items():
                gkind = gdata["kind"]
                divs.append(
                    f"<div class='gate-label' title='{gkind}: {gname}' "
                    f"style='left:10px;top:100px;width:100px;height:40px;'>"
                    f"<div class='node-title'>{gname}</div></div>"
                )
                for inp in gdata.get("inputs") or []:
                    if isinstance(inp, dict) and "tree" in inp:
                        tref = inp["tree"]
                        divs.append(
                            f"<div class='transfer-label' "
                            f"title='TransferIn: {tref}' "
                            f"style='left:120px;top:100px;width:160px;"
                            f"height:40px;'>{tref}</div>"
                        )
            labels = "\n".join(divs)
        else:
            name = doc["item"]["name"]
            desc = doc["item"].get("description", "")
            fm = doc["failureMode"]
            divs = [
                (
                    f"<div class='node-box fmea-card' title='Item: {name}' "
                    f"style='left:200px;top:20px;width:240px;height:120px;'>"
                    f"<div class='card-header'><span class='node-title'>{name}"
                    f"</span></div><div class='node-desc'>{desc}</div>"
                    f"<div class='node-badges'><span class='badge badge-rpn'>"
                    f"RPN 0.36</span></div></div>"
                ),
                (
                    f"<div class='node-box fmea-card' "
                    f"title='FailureMode: {fm['kind']}' "
                    f"style='left:200px;top:160px;width:240px;height:100px;'>"
                    f"<div class='card-header'><span class='node-title'>"
                    f"{fm['kind']}</span></div>"
                    f"<div class='node-desc'>{fm.get('description', '')}</div>"
                    f"</div>"
                ),
            ]
            for cname, cdata in (doc.get("causes") or {}).items():
                divs.append(
                    f"<div class='node-box fmea-card' title='Cause: {cname}' "
                    f"style='left:10px;top:80px;width:220px;height:100px;'>"
                    f"<div class='card-header'><span class='node-title'>"
                    f"{cname}</span></div>"
                    f"<div class='node-desc'>{cdata.get('description', '')}"
                    f"</div></div>"
                )
            for ename, edata in (doc.get("effects") or {}).items():
                divs.append(
                    f"<div class='node-box fmea-card' title='Effect: {ename}' "
                    f"style='left:480px;top:80px;width:220px;height:100px;'>"
                    f"<div class='card-header'><span class='node-title'>"
                    f"{ename}</span></div>"
                    f"<div class='node-desc'>{edata.get('description', '')}"
                    f"</div></div>"
                )
            labels = "\n".join(divs)

        return (
            "<!DOCTYPE html>\n"
            "<html lang='en'>\n<head>\n<meta charset='UTF-8'>\n"
            f"<title>{name}</title>\n"
            "<style>\n"
            "  * { box-sizing: border-box; }\n"
            "  body { margin: 24px; }\n"
            "  .diagram-stage { position: relative; }\n"
            "  .node-title { font-weight: 700; }\n"
            "</style>\n</head>\n<body>\n"
            f"<h1>{name}</h1>\n"
            "<div class='diagram'>\n"
            "<div class='diagram-stage' style='width:600px;height:300px;'>\n"
            "<svg class='diagram-svg' width='600' height='300'>"
            "<defs><marker id='arrowhead'></marker></defs>"
            "<path d='M 0 0 L 10 10' marker-end='url(#arrowhead)'/></svg>\n"
            f"<div class='diagram-labels'>\n{labels}\n</div>\n"
            "</div>\n</div>\n"
            "<div class='legend'><h2>Legend</h2><table>"
            "<tr><th>Symbol</th><th>Kind</th><th>Provenance</th></tr>"
            "</table></div>\n"
            "<div class='analysis-info'><h2>Analysis Identification</h2>"
            f"<p><strong>Name:</strong> {name}</p>"
            f"<p><strong>Source:</strong> {file_path}</p>"
            "</div>\n</body>\n</html>"
        )

    val_mod = types.SimpleNamespace(validate_file=_validate_file)
    diag_mod = types.SimpleNamespace(render_analysis=_render_analysis)
    return RaamlBackend(
        mode="python", validator_mod=val_mod, diagram_mod=diag_mod
    )


def _setup_target_repo(repo: Path) -> dict[str, Any]:
    """Populate a temporary target repo with source files and RAAML YAMLs."""
    files = {
        "src/mm/fault.c": "\n".join(f"// line {i}" for i in range(1, 51))
        + "\n",
        "src/mm/alloc.c": "\n".join(f"// line {i}" for i in range(1, 41))
        + "\n",
        "docs/70-validation/raaml/fta/kernel-panic/panic.yaml": VALID_FTA_YAML,
        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
        "allocator-oom.yaml": VALID_SUBTREE_FTA_YAML,
        "docs/70-validation/raaml/fmea/page-allocator/alloc-loss.yaml": (
            VALID_FMEA_YAML
        ),
    }
    for rel, content in files.items():
        fp = repo / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    return {
        "decisions": [{"id": "AIR-MM-001"}],
        "code_walkthroughs": [{"id": "AIR-CW-001"}],
        "raaml_analyses": [
            {
                "id": "AIR-RAAML-001",
                "title": "Kernel panic FTA",
                "analysis_type": "fta",
                "yaml_path": (
                    "docs/70-validation/raaml/fta/kernel-panic/panic.yaml"
                ),
                "transfer_yaml_paths": [
                    (
                        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                        "allocator-oom.yaml"
                    )
                ],
                "expansion_request_id": "AIR-EXP-001",
                "summary": "FTA for kernel panic during page faults.",
                "element_links": [
                    {
                        "element_id": "kernel-panic",
                        "link_text": "page_fault_handler",
                        "target_kind": "component",
                        "code_target": {
                            "path": "src/mm/fault.c",
                            "symbol": "page_fault_handler",
                            "lines": "10-30",
                            "kind": "function",
                        },
                    },
                    {
                        "element_id": "unhandled-fault",
                        "link_text": "guard-check",
                        "target_kind": "decision",
                        "target_id": "AIR-MM-001",
                    },
                    {
                        "element_id": "bad-pte",
                        "link_text": "mm_walk",
                        "target_kind": "walkthrough",
                        "target_id": "AIR-CW-001",
                    },
                    {
                        "element_id": "top-gate",
                        "link_text": "top-gate",
                        "target_kind": "raaml_analysis",
                        "target_id": "AIR-RAAML-002",
                    },
                ],
            },
            {
                "id": "AIR-RAAML-002",
                "title": "Page allocator FMEA",
                "analysis_type": "fmea",
                "yaml_path": (
                    "docs/70-validation/raaml/fmea/page-allocator/"
                    "alloc-loss.yaml"
                ),
                "expansion_request_id": "AIR-EXP-002",
                "summary": "FMEA for physical page allocator.",
                "element_links": [
                    {
                        "element_id": "page-allocator",
                        "link_text": "mm_alloc",
                        "target_kind": "component",
                        "code_target": {
                            "path": "src/mm/alloc.c",
                            "symbol": "mm_alloc",
                            "lines": "1-20",
                            "kind": "function",
                        },
                    },
                    {
                        "element_id": "failureMode",
                        "link_text": "under pressure",
                        "target_kind": "decision",
                        "target_id": "AIR-MM-001",
                    },
                    {
                        "element_id": "slab-exhausted",
                        "link_text": "External Badge Note",
                        "target_kind": "raaml_analysis",
                        "target_id": "AIR-RAAML-001",
                    },
                ],
            },
        ],
    }


class RaamlIntegrationTests(unittest.TestCase):
    """Verify RAAML backend discovery, validation, rendering, and links."""

    def test_discover_backend_missing_and_env_errors(self) -> None:
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch("raaml_integration.shutil.which", return_value=None),
            self.assertRaises(RaamlUnavailableError) as ctx,
        ):
            discover_raaml_backend(
                allow_python_import=False, search_skill_dirs=False
            )
        self.assertIn("raaml", str(ctx.exception))
        self.assertNotIn(str(Path.home()), str(ctx.exception))

        # Explicit nonexistent raaml_bin raises RaamlUnavailableError with '~'
        missing_in_home = Path.home() / "nonexistent-raaml-bin-test"
        with self.assertRaises(RaamlUnavailableError) as ctx2:
            discover_raaml_backend(raaml_bin=missing_in_home)
        self.assertNotIn(str(Path.home()), str(ctx2.exception))
        self.assertIn("~/", str(ctx2.exception))

        # Invalid RAAML_BIN raises RaamlUnavailableError
        with (
            mock.patch.dict(
                os.environ, {"RAAML_BIN": str(missing_in_home)}, clear=True
            ),
            self.assertRaises(RaamlUnavailableError) as ctx3,
        ):
            discover_raaml_backend(
                allow_python_import=False, search_skill_dirs=False
            )
        self.assertNotIn(str(Path.home()), str(ctx3.exception))

    def test_ensure_raaml_validation_dir_and_symlink_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "target"
            repo.mkdir()

            created = ensure_raaml_validation_dir(repo)
            self.assertEqual(created, repo / "docs/70-validation/raaml")
            index_fp = created / "index.md"
            self.assertTrue(index_fp.is_file())
            text = index_fp.read_text(encoding="utf-8")
            self.assertIn("based on OMG RAAML 1.1", text)
            self.assertIn("docs/70-validation/raaml/", text)

            # Custom index.md is preserved on subsequent calls
            index_fp.write_text("# Custom index\n", encoding="utf-8")
            ensure_raaml_validation_dir(repo)
            self.assertEqual(
                index_fp.read_text(encoding="utf-8"), "# Custom index\n"
            )

            # Escaping symlink for docs/70-validation/raaml raises error
            repo2 = root / "target_escape"
            (repo2 / "docs/70-validation").mkdir(parents=True)
            outside = root / "outside_dir"
            outside.mkdir()
            (repo2 / "docs/70-validation/raaml").symlink_to(outside)
            with self.assertRaises(RaamlValidationError):
                ensure_raaml_validation_dir(repo2)

            # Dangling symlink at index.md escaping repo raises error and does
            # not write outside repo_root
            repo3 = root / "target_dangling"
            (repo3 / "docs/70-validation/raaml").mkdir(parents=True)
            outside_file = root / "do_not_write.md"
            (repo3 / "docs/70-validation/raaml/index.md").symlink_to(
                outside_file
            )
            with self.assertRaises(RaamlValidationError):
                ensure_raaml_validation_dir(repo3)
            self.assertFalse(outside_file.exists())

    def test_validate_closed_fta_transfer_and_fmea_with_mock_backend(
        self,
    ) -> None:
        backend = _build_mock_raaml_backend()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()
            _setup_target_repo(repo)

            fta_path = "docs/70-validation/raaml/fta/kernel-panic/panic.yaml"
            orig_bytes = (repo / fta_path).read_bytes()
            fta_res = validate_raaml_file(
                fta_path, repo, expected_type="fta", backend=backend
            )
            self.assertEqual(fta_res.raaml_format, "fta-1.0")
            self.assertEqual(fta_res.analysis_type, "fta")
            self.assertIn("kernel-panic", fta_res.element_ids)
            self.assertIn("top-gate", fta_res.element_ids)
            self.assertIn("subtrees/allocator-oom.yaml", fta_res.element_ids)
            self.assertEqual(
                fta_res.transfer_in_paths,
                (
                    (
                        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                        "allocator-oom.yaml"
                    ),
                ),
            )
            # Closed YAML file stays byte-identical
            self.assertEqual((repo / fta_path).read_bytes(), orig_bytes)

            fmea_path = (
                "docs/70-validation/raaml/fmea/page-allocator/alloc-loss.yaml"
            )
            fmea_res = validate_raaml_file(
                fmea_path, repo, expected_type="fmea", backend=backend
            )
            self.assertEqual(fmea_res.raaml_format, "fmea-1.0")
            self.assertIn("page-allocator", fmea_res.element_ids)
            self.assertIn("failureMode", fmea_res.element_ids)
            self.assertIn("LossOfFunction", fmea_res.element_ids)
            self.assertEqual(fmea_res.metadata["rpn"], 0.36)

            # Format/type mismatch fails
            with self.assertRaises(RaamlValidationError):
                validate_raaml_file(
                    fmea_path, repo, expected_type="fta", backend=backend
                )

            # Extra key in closed RAAML YAML fails
            bad_yaml = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/bad.yaml"
            )
            bad_yaml.write_text(
                VALID_FTA_YAML + "\nextra_link_key: forbidden\n",
                encoding="utf-8",
            )
            with self.assertRaises(RaamlValidationError):
                validate_raaml_file(
                    "docs/70-validation/raaml/fta/kernel-panic/bad.yaml",
                    repo,
                    backend=backend,
                )

            # Cyclic TransferIn fails cleanly
            cyc_a = repo / "docs/70-validation/raaml/fta/cyc/a.yaml"
            cyc_b = repo / "docs/70-validation/raaml/fta/cyc/b.yaml"
            cyc_a.parent.mkdir(parents=True, exist_ok=True)
            cyc_a.write_text(
                "format: fta-1.0\ntree:\n  name: a\n  transferOut: true\n"
                "  topEvent: t\nevents:\n  t:\n    kind: TopEvent\n"
                "gates:\n  g:\n    kind: OR\n    inputs: [{tree: b.yaml}]\n"
                "    output: t\n",
                encoding="utf-8",
            )
            cyc_b.write_text(
                "format: fta-1.0\ntree:\n  name: b\n  transferOut: true\n"
                "  topEvent: t\nevents:\n  t:\n    kind: TopEvent\n"
                "gates:\n  g:\n    kind: OR\n    inputs: [{tree: a.yaml}]\n"
                "    output: t\n",
                encoding="utf-8",
            )
            with self.assertRaises(RaamlValidationError) as cyc_ctx:
                validate_raaml_file(
                    "docs/70-validation/raaml/fta/cyc/a.yaml",
                    repo,
                    backend=backend,
                )
            self.assertIn("Cyclic TransferIn", str(cyc_ctx.exception))

            # TransferIn targeting a file with transferOut: false fails
            nt_parent = repo / "docs/70-validation/raaml/fta/nt/parent.yaml"
            nt_child = repo / "docs/70-validation/raaml/fta/nt/child.yaml"
            nt_parent.parent.mkdir(parents=True, exist_ok=True)
            nt_child.write_text(
                "format: fta-1.0\ntree:\n  name: child\n  transferOut: false\n"
                "  topEvent: c\nevents:\n  c:\n    kind: TopEvent\n",
                encoding="utf-8",
            )
            nt_parent.write_text(
                "format: fta-1.0\ntree:\n  name: parent\n  topEvent: p\n"
                "events:\n  p:\n    kind: TopEvent\n"
                "gates:\n  g:\n    kind: OR\n"
                "    inputs: [{tree: child.yaml}]\n"
                "    output: p\n",
                encoding="utf-8",
            )
            with self.assertRaises(RaamlValidationError) as nt_ctx:
                validate_raaml_file(
                    "docs/70-validation/raaml/fta/nt/parent.yaml",
                    repo,
                    backend=backend,
                )
            self.assertIn("tree.transferOut: true", str(nt_ctx.exception))

    def test_render_embedded_and_standalone_html_with_links(self) -> None:
        backend = _build_mock_raaml_backend()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()
            review = _setup_target_repo(repo)
            out_dir = repo / "build" / "air"

            results = render_review_raaml_analyses(
                review,
                repo,
                out_dir=out_dir,
                backend=backend,
                ensure_validation_dir=True,
            )
            self.assertEqual(len(results), 2)
            self.assertTrue(
                (repo / "docs/70-validation/raaml/index.md").is_file()
            )

            fta_r, fmea_r = results[0], results[1]
            # Standalone HTML files and TransferOut subtree HTML written
            fta_html_fp = out_dir / fta_r.standalone_rel_path
            sub_html_fp = (
                out_dir / "raaml/fta/kernel-panic/subtrees/allocator-oom.html"
            )
            fmea_html_fp = out_dir / fmea_r.standalone_rel_path
            self.assertTrue(fta_html_fp.is_file())
            self.assertTrue(sub_html_fp.is_file())
            self.assertTrue(fmea_html_fp.is_file())

            # Source path is repo-relative with no absolute path leakage
            self.assertIn(
                "<strong>Source:</strong> "
                "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
                fta_r.embedded_info_html,
            )
            self.assertNotIn(str(repo), fta_r.standalone_html)

            # Scoped embedded CSS does not leak unscoped body/* rules
            self.assertIn(".raaml-embed .diagram-stage", fta_r.embedded_style)
            self.assertNotIn("body {", fta_r.embedded_style)

            # Scoped SVG arrowhead marker IDs prevent multi-diagram collisions
            self.assertIn(
                "id='raaml-arrowhead-AIR-RAAML-001'",
                fta_r.embedded_diagram_html,
            )
            self.assertIn(
                "marker-end='url(#raaml-arrowhead-AIR-RAAML-001)'",
                fta_r.embedded_diagram_html,
            )
            self.assertNotIn("id='arrowhead'", fta_r.embedded_diagram_html)
            self.assertIn(
                "id='raaml-arrowhead-AIR-RAAML-002'",
                fmea_r.embedded_diagram_html,
            )
            self.assertIn(
                "marker-end='url(#raaml-arrowhead-AIR-RAAML-002)'",
                fmea_r.embedded_diagram_html,
            )
            self.assertNotIn("id='arrowhead'", fmea_r.embedded_diagram_html)

            # Embedded links use in-app hash targets and data-air-* attributes
            self.assertIn(
                "href='#component/src%2Fmm%2Ffault.c'",
                fta_r.embedded_diagram_html,
            )
            self.assertIn(
                "data-air-symbol='page_fault_handler'",
                fta_r.embedded_diagram_html,
            )
            self.assertIn(
                "href='#decision/AIR-MM-001'", fta_r.embedded_diagram_html
            )
            self.assertIn(
                "href='#walkthrough/AIR-CW-001'", fta_r.embedded_diagram_html
            )
            self.assertIn(
                "href='#raaml/AIR-RAAML-002'", fta_r.embedded_diagram_html
            )
            # Embedded TransferIn links resolve from build/air/index.html
            self.assertIn(
                "href='raaml/fta/kernel-panic/subtrees/allocator-oom.html'",
                fta_r.embedded_diagram_html,
            )

            # Unnormalized './subtrees/...' TransferIn matches cleanly too
            dot_fta = VALID_FTA_YAML.replace(
                "tree: subtrees/allocator-oom.yaml",
                "tree: ./subtrees/allocator-oom.yaml",
            )
            dot_fp = repo / "docs/70-validation/raaml/fta/kernel-panic/dot.yaml"
            dot_fp.write_text(dot_fta, encoding="utf-8")
            dot_entry = dict(
                review["raaml_analyses"][0],
                yaml_path="docs/70-validation/raaml/fta/kernel-panic/dot.yaml",
                element_links=[],
            )
            dot_r = render_raaml_analysis(dot_entry, repo, backend=backend)
            self.assertIn(
                "href='raaml/fta/kernel-panic/subtrees/allocator-oom.html'",
                dot_r.embedded_diagram_html,
            )
            self.assertIn(
                "href='subtrees/allocator-oom.html'", dot_r.standalone_html
            )

            # Standalone FTA links directly to FMEA HTML and TransferOut HTML
            self.assertIn(
                "href='../../fmea/page-allocator/alloc-loss.html'",
                fta_r.standalone_html,
            )
            self.assertIn(
                "href='subtrees/allocator-oom.html'", fta_r.standalone_html
            )
            self.assertIn(
                "href='../../../index.html#raaml/AIR-RAAML-001'",
                fta_r.standalone_html,
            )
            self.assertIn("based on OMG RAAML 1.1", fta_r.standalone_html)

            # FMEA links cover Item, failureMode alias, and fallback badge
            self.assertIn(
                "href='#component/src%2Fmm%2Falloc.c'",
                fmea_r.embedded_diagram_html,
            )
            self.assertIn(
                "href='#decision/AIR-MM-001'", fmea_r.embedded_diagram_html
            )
            self.assertIn(
                "class='air-raaml-link badge badge-link'",
                fmea_r.embedded_diagram_html,
            )
            self.assertIn("External Badge Note", fmea_r.embedded_diagram_html)

    def test_hyperlink_xss_escaping_and_non_nesting(self) -> None:
        raw = (
            "<div class='diagram-labels'>"
            "<div class='node-box' title='BasicEvent: e1'>"
            "<div class='node-title'>e1</div>"
            "<div class='node-desc'>Check &lt;script&gt; and foo</div>"
            "</div></div>"
        )
        links = [
            {
                "element_id": "e1",
                "link_text": "<script>",
                "target_kind": "decision",
                "target_id": "AIR-DEC-1",
                "note": "Alert '<script>x()</script>' & \"quotes\"",
            },
            {
                "element_id": "e1",
                "link_text": "foo",
                "target_kind": "component",
                "code_target": {
                    "path": "src/a.c",
                    "symbol": "fn<T>'\"",
                    "lines": "1-2",
                },
            },
            {
                # Second link matching text already inside the first <a> must
                # fall back to a badge rather than nesting <a> inside <a>.
                "element_id": "e1",
                "link_text": "<script>",
                "target_kind": "walkthrough",
                "target_id": "AIR-CW-1",
            },
        ]
        out = inject_element_links(
            raw,
            links,
            mode="embedded",
            current_standalone_rel="raaml/fta/s/t.html",
        )
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("data-air-symbol='fn&lt;T&gt;&#x27;&quot;'", out)
        self.assertEqual(out.count("<a "), 3)
        self.assertEqual(out.count("</a>"), 3)
        # Ensure no nested <a> tags
        self.assertNotRegex(out, r"<a\b[^>]*>[^<]*<a\b")

        # Entities like &#x27; and &amp; must never be split by short link_text
        entity_raw = (
            "<div class='diagram-labels'>"
            "<div class='node-box' title='BasicEvent: e2'>"
            "<div class='node-title'>e2</div>"
            "<div class='node-desc'>Don&#x27;t break x &amp; amp</div>"
            "</div></div>"
        )
        entity_links = [
            {
                "element_id": "e2",
                "link_text": "x",
                "target_kind": "decision",
                "target_id": "AIR-DEC-X",
            },
            {
                "element_id": "e2",
                "link_text": "amp",
                "target_kind": "decision",
                "target_id": "AIR-DEC-AMP",
            },
        ]
        ent_out = inject_element_links(
            entity_raw,
            entity_links,
            mode="embedded",
            current_standalone_rel="raaml/fta/s/t.html",
        )
        self.assertIn("Don&#x27;t break <a ", ent_out)
        self.assertIn("&amp; <a ", ent_out)
        self.assertNotIn("&#<a", ent_out)
        self.assertNotIn("&<a", ent_out)

        # Empty title='' attribute must not raise IndexError
        empty_title_raw = (
            "<div class='diagram-labels'>"
            "<div class='node-box' title=''>"
            "<div class='node-title'>blank</div></div></div>"
        )
        self.assertEqual(
            inject_element_links(
                empty_title_raw,
                [],
                mode="embedded",
                current_standalone_rel="raaml/fta/s/t.html",
            ),
            empty_title_raw,
        )

    def test_broken_link_targets_rejected(self) -> None:
        backend = _build_mock_raaml_backend()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()
            review = _setup_target_repo(repo)
            base_analysis = review["raaml_analyses"][0]

            # Unknown RAAML element_id
            bad_elem = dict(
                base_analysis,
                element_links=[
                    {
                        "element_id": "no-such-node",
                        "link_text": "x",
                        "target_kind": "decision",
                        "target_id": "AIR-MM-001",
                    }
                ],
            )
            with self.assertRaises(RaamlLinkError):
                render_raaml_analysis(
                    bad_elem,
                    repo,
                    backend=backend,
                    decisions_by_id={"AIR-MM-001"},
                )

            # Unknown decision / walkthrough / raaml_analysis / self-link
            for kind, tid in (
                ("decision", "AIR-NOPE"),
                ("walkthrough", "AIR-CW-NOPE"),
                ("raaml_analysis", "AIR-RAAML-NOPE"),
                ("raaml_analysis", "AIR-RAAML-001"),
            ):
                bad_ref = dict(
                    base_analysis,
                    element_links=[
                        {
                            "element_id": "kernel-panic",
                            "link_text": "page_fault_handler",
                            "target_kind": kind,
                            "target_id": tid,
                        }
                    ],
                )
                with self.assertRaises(RaamlLinkError):
                    render_raaml_analysis(
                        bad_ref,
                        repo,
                        backend=backend,
                        decisions_by_id={"AIR-MM-001"},
                        walkthrough_ids={"AIR-CW-001"},
                        raaml_ids={"AIR-RAAML-001", "AIR-RAAML-002"},
                    )

            # Missing component file, invalid lines, and invalid symbol fail
            for ct in (
                {"path": "src/mm/missing.c"},
                {"path": "src/mm/fault.c", "lines": "1-999"},
                {"path": "src/mm/fault.c", "lines": "30-10"},
                {"path": "src/mm/fault.c", "lines": "0-5"},
                {"path": "src/mm/fault.c", "lines": "abc"},
                {"path": "src/mm/fault.c", "symbol": "   "},
                {"path": "src/mm/fault.c", "symbol": "line1\nline2"},
            ):
                bad_comp = dict(
                    base_analysis,
                    element_links=[
                        {
                            "element_id": "kernel-panic",
                            "link_text": "page_fault_handler",
                            "target_kind": "component",
                            "code_target": ct,
                        }
                    ],
                )
                with self.assertRaises(RaamlLinkError):
                    render_raaml_analysis(bad_comp, repo, backend=backend)

            # Malformed element_links entries (blank text, missing targets,
            # unsupported target_kind) raise RaamlLinkError
            malformed_links: list[dict[str, Any]] = [
                {
                    "element_id": "kernel-panic",
                    "link_text": "   ",
                    "target_kind": "decision",
                    "target_id": "AIR-MM-001",
                },
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "decision",
                },
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "walkthrough",
                    "target_id": "",
                },
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "raaml_analysis",
                    "target_id": None,
                },
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "component",
                },
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "unknown_kind",
                    "target_id": "AIR-MM-001",
                },
            ]
            for bad_entry in malformed_links:
                bad_a = dict(base_analysis, element_links=[bad_entry])
                with self.assertRaises(RaamlLinkError):
                    render_raaml_analysis(bad_a, repo, backend=backend)

    def test_cli_validate_render_and_real_raaml_when_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()
            review = _setup_target_repo(repo)
            review_fp = repo / "docs/70-validation/air/review.yaml"
            review_fp.parent.mkdir(parents=True, exist_ok=True)
            review_fp.write_text(
                yaml.safe_dump(review, sort_keys=False), encoding="utf-8"
            )

            # Missing raaml executable returns CLI exit code 2
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_missing = main(
                    [
                        "validate",
                        "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
                        "--repo",
                        str(repo),
                        "--raaml-bin",
                        str(repo / "no-such-raaml"),
                    ]
                )
            self.assertEqual(rc_missing, 2)
            self.assertNotIn(str(Path.home()), err_buf.getvalue())

            # Missing --repo and review_yaml under $HOME never leak $HOME
            missing_home_repo = Path.home() / "air-nonexistent-repo-test"
            err_repo = io.StringIO()
            with redirect_stderr(err_repo):
                rc_mr = main(
                    [
                        "validate",
                        "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
                        "--repo",
                        str(missing_home_repo),
                    ]
                )
            self.assertEqual(rc_mr, 2)
            self.assertNotIn(str(Path.home()), err_repo.getvalue())
            self.assertIn("~/", err_repo.getvalue())

            missing_home_rev = Path.home() / "air-nonexistent-review.yaml"
            err_rev = io.StringIO()
            with redirect_stderr(err_rev):
                rc_mrev = main(
                    [
                        "render",
                        str(missing_home_rev),
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_mrev, 2)
            self.assertNotIn(str(Path.home()), err_rev.getvalue())
            self.assertIn("~/", err_rev.getvalue())

            # Unconditional CLI validate and render tests (plain + --json)
            mock_backend = _build_mock_raaml_backend()
            with mock.patch(
                "raaml_integration.discover_raaml_backend",
                return_value=mock_backend,
            ):
                out_vp = io.StringIO()
                with redirect_stdout(out_vp):
                    rc_vp = main(
                        [
                            "validate",
                            (
                                "docs/70-validation/raaml/fta/kernel-panic/"
                                "panic.yaml"
                            ),
                            "--repo",
                            str(repo),
                            "--expected-type",
                            "fta",
                            "--ensure-validation-dir",
                        ]
                    )
                self.assertEqual(rc_vp, 0)
                self.assertIn("VALID RAAML (fta-1.0)", out_vp.getvalue())
                self.assertNotIn(str(Path.home()), out_vp.getvalue())

                out_vj = io.StringIO()
                with redirect_stdout(out_vj):
                    rc_vj = main(
                        [
                            "validate",
                            (
                                "docs/70-validation/raaml/fta/kernel-panic/"
                                "panic.yaml"
                            ),
                            "--repo",
                            str(repo),
                            "--json",
                        ]
                    )
                self.assertEqual(rc_vj, 0)
                self.assertEqual(
                    json.loads(out_vj.getvalue())["raaml_format"], "fta-1.0"
                )

                out_rp = io.StringIO()
                with redirect_stdout(out_rp):
                    rc_rp = main(
                        [
                            "render",
                            str(review_fp),
                            "--repo",
                            str(repo),
                        ]
                    )
                self.assertEqual(rc_rp, 0)
                self.assertIn("RENDERED 2 RAAML", out_rp.getvalue())
                self.assertNotIn(str(Path.home()), out_rp.getvalue())

                out_rj = io.StringIO()
                with redirect_stdout(out_rj):
                    rc_rj = main(
                        [
                            "render",
                            str(review_fp),
                            "--repo",
                            str(repo),
                            "--json",
                        ]
                    )
                self.assertEqual(rc_rj, 0)
                rj_data = json.loads(out_rj.getvalue())
                self.assertEqual(len(rj_data), 2)
                self.assertEqual(
                    rj_data[0]["standalone_html"],
                    "build/air/raaml/fta/kernel-panic/panic.html",
                )
                self.assertNotIn(str(Path.home()), out_rj.getvalue())

            # Test live raaml backend end-to-end when installed
            try:
                real_backend = discover_raaml_backend()
            except RaamlUnavailableError:
                real_backend = None

            if real_backend is not None:
                out_v = io.StringIO()
                with redirect_stdout(out_v):
                    rc_v = main(
                        [
                            "validate",
                            (
                                "docs/70-validation/raaml/fta/kernel-panic/"
                                "panic.yaml"
                            ),
                            "--repo",
                            str(repo),
                            "--expected-type",
                            "fta",
                            "--ensure-validation-dir",
                            "--json",
                        ]
                    )
                self.assertEqual(rc_v, 0)
                v_payload = json.loads(out_v.getvalue())
                self.assertEqual(v_payload["raaml_format"], "fta-1.0")
                self.assertTrue(
                    (repo / "docs/70-validation/raaml/index.md").is_file()
                )

                out_r = io.StringIO()
                with redirect_stdout(out_r):
                    rc_r = main(
                        [
                            "render",
                            str(review_fp),
                            "--repo",
                            str(repo),
                            "--json",
                        ]
                    )
                self.assertEqual(rc_r, 0)
                r_payload = json.loads(out_r.getvalue())
                self.assertEqual(len(r_payload), 2)
                self.assertEqual(
                    r_payload[0]["standalone_html"],
                    "build/air/raaml/fta/kernel-panic/panic.html",
                )
                self.assertNotIn(str(Path.home()), out_r.getvalue())
                fta_out = (
                    repo / "build/air/raaml/fta/kernel-panic/panic.html"
                ).read_text(encoding="utf-8")
                self.assertIn("<svg class='diagram-svg'", fta_out)
                self.assertIn("page_fault_handler", fta_out)
                self.assertIn("href='subtrees/allocator-oom.html'", fta_out)
                self.assertNotIn(str(Path.home()), fta_out)

    def test_format_display_path_hides_home(self) -> None:
        in_home = Path.home() / "example-air-path"
        shown = format_display_path(in_home)
        self.assertEqual(shown, "~/example-air-path")
        self.assertNotIn(str(Path.home()), shown)

    def test_discovery_modes_transfer_override_and_cli_exit_1(self) -> None:
        mock_backend = _build_mock_raaml_backend()

        # Python import discovery path
        def _fake_import(name: str) -> Any:
            if name == "raaml.validator":
                return mock_backend.validator_mod
            if name == "raaml.diagram":
                return mock_backend.diagram_mod
            raise ImportError(name)

        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch(
                "raaml_integration.importlib.import_module",
                side_effect=_fake_import,
            ),
        ):
            found_py = discover_raaml_backend(search_skill_dirs=False)
        self.assertEqual(found_py.mode, "python")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # RAAML_SKILL discovery path
            fake_skill = root / "skill-raaml"
            fake_bin = fake_skill / ".venv/bin/raaml"
            fake_bin.parent.mkdir(parents=True)
            fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake_bin.chmod(0o755)
            with (
                mock.patch.dict(
                    os.environ, {"RAAML_SKILL": str(fake_skill)}, clear=True
                ),
                mock.patch("raaml_integration.shutil.which", return_value=None),
            ):
                found_skill = discover_raaml_backend(
                    allow_python_import=False, search_skill_dirs=False
                )
            self.assertEqual(found_skill.mode, "cli")
            self.assertEqual(found_skill.cli_path, fake_bin)

            # TransferIn explicit element_link override & escaping TransferIn
            repo = root / "target"
            repo.mkdir()
            review = _setup_target_repo(repo)
            fta_override = dict(
                review["raaml_analyses"][0],
                element_links=[
                    {
                        "element_id": "subtrees/allocator-oom.yaml",
                        "link_text": "subtrees/allocator-oom.yaml",
                        "target_kind": "decision",
                        "target_id": "AIR-MM-001",
                    }
                ],
            )
            res_ov = render_raaml_analysis(
                fta_override,
                repo,
                backend=mock_backend,
                decisions_by_id={"AIR-MM-001"},
            )
            self.assertIn(
                "href='#decision/AIR-MM-001'", res_ov.embedded_diagram_html
            )

            # Escaping TransferIn target outside docs/70-validation/raaml/
            esc_fta = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/esc.yaml"
            )
            esc_fta.write_text(
                "format: fta-1.0\ntree:\n  name: esc\n  topEvent: t\n"
                "events:\n  t:\n    kind: TopEvent\n"
                "gates:\n  g:\n    kind: OR\n"
                "    inputs: [{tree: ../../../air/outside.yaml}]\n"
                "    output: t\n",
                encoding="utf-8",
            )
            with self.assertRaises(RaamlValidationError):
                validate_raaml_file(
                    "docs/70-validation/raaml/fta/kernel-panic/esc.yaml",
                    repo,
                    backend=mock_backend,
                )

            # FMEA with transfer_yaml_paths fails
            fmea_with_tx = dict(
                review["raaml_analyses"][1],
                transfer_yaml_paths=[
                    (
                        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                        "allocator-oom.yaml"
                    )
                ],
            )
            with self.assertRaises(RaamlValidationError):
                render_raaml_analysis(
                    fmea_with_tx,
                    repo,
                    backend=mock_backend,
                    decisions_by_id={"AIR-MM-001"},
                    walkthrough_ids={"AIR-CW-001"},
                    raaml_ids={"AIR-RAAML-001", "AIR-RAAML-002"},
                )

            # Self-referencing transfer_yaml_paths on transferOut: true fails
            self_tx = {
                "id": "AIR-RAAML-009",
                "title": "Subtree self ref",
                "analysis_type": "fta",
                "yaml_path": (
                    "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                    "allocator-oom.yaml"
                ),
                "transfer_yaml_paths": [
                    (
                        "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                        "allocator-oom.yaml"
                    )
                ],
                "expansion_request_id": "AIR-EXP-009",
                "summary": "Self reference.",
            }
            with self.assertRaises(RaamlValidationError):
                render_raaml_analysis(self_tx, repo, backend=mock_backend)

            # Declared transfer_yaml_paths with nested TransferIn renders both
            leaf_fp = repo / "docs/70-validation/raaml/fta/nested/leaf.yaml"
            mid_fp = repo / "docs/70-validation/raaml/fta/nested/mid.yaml"
            leaf_fp.parent.mkdir(parents=True, exist_ok=True)
            leaf_fp.write_text(
                "format: fta-1.0\ntree:\n  name: leaf\n  transferOut: true\n"
                "  topEvent: l\nevents:\n  l:\n    kind: TopEvent\n",
                encoding="utf-8",
            )
            mid_fp.write_text(
                "format: fta-1.0\ntree:\n  name: mid\n  transferOut: true\n"
                "  topEvent: m\nevents:\n  m:\n    kind: TopEvent\n"
                "gates:\n  g:\n    kind: OR\n    inputs: [{tree: leaf.yaml}]\n"
                "    output: m\n",
                encoding="utf-8",
            )
            nested_entry = dict(
                review["raaml_analyses"][0],
                transfer_yaml_paths=[
                    "docs/70-validation/raaml/fta/nested/mid.yaml"
                ],
            )
            nested_res = render_raaml_analysis(
                nested_entry,
                repo,
                backend=mock_backend,
                decisions_by_id={"AIR-MM-001"},
                walkthrough_ids={"AIR-CW-001"},
                raaml_ids={"AIR-RAAML-001", "AIR-RAAML-002"},
            )
            self.assertIn(
                "raaml/fta/nested/mid.html",
                nested_res.transfer_standalone_html,
            )
            self.assertIn(
                "raaml/fta/nested/leaf.html",
                nested_res.transfer_standalone_html,
            )

            # Declared transfer_yaml_paths with transferOut: false fails
            not_tx_fp = (
                repo
                / "docs/70-validation/raaml/fta/kernel-panic/"
                / "not-transfer-out.yaml"
            )
            not_tx_fp.write_text(
                "format: fta-1.0\ntree:\n  name: plain\n  transferOut: false\n"
                "  topEvent: p\nevents:\n  p:\n    kind: TopEvent\n",
                encoding="utf-8",
            )
            bad_decl = dict(
                review["raaml_analyses"][0],
                transfer_yaml_paths=[
                    (
                        "docs/70-validation/raaml/fta/kernel-panic/"
                        "not-transfer-out.yaml"
                    )
                ],
            )
            with self.assertRaises(RaamlValidationError) as bd_ctx:
                render_raaml_analysis(
                    bad_decl,
                    repo,
                    backend=mock_backend,
                    decisions_by_id={"AIR-MM-001"},
                    walkthrough_ids={"AIR-CW-001"},
                    raaml_ids={"AIR-RAAML-001", "AIR-RAAML-002"},
                )
            self.assertIn("tree.transferOut: true", str(bd_ctx.exception))

            # Output dir build/air/raaml symlink escape fails
            out_dir = repo / "build/air"
            out_dir.mkdir(parents=True)
            ext_out = root / "ext_out"
            ext_out.mkdir()
            (out_dir / "raaml").symlink_to(ext_out)
            with self.assertRaises(RaamlValidationError):
                render_review_raaml_analyses(
                    review, repo, out_dir=out_dir, backend=mock_backend
                )

            # CLI exit code 1 on validation failure (using mock backend)
            err_buf = io.StringIO()
            with (
                mock.patch(
                    "raaml_integration.discover_raaml_backend",
                    return_value=mock_backend,
                ),
                redirect_stderr(err_buf),
            ):
                rc_fail = main(
                    [
                        "validate",
                        "docs/70-validation/raaml/flat.yaml",
                        "--repo",
                        str(repo),
                    ]
                )
            self.assertEqual(rc_fail, 1)
            self.assertIn("invalid_raaml_yaml_path", err_buf.getvalue())

            # Unconditional stub-CLI backend tests (success & non-zero exits)
            stub_bin = root / "stub-raaml"
            stub_bin.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "cmd = sys.argv[1]\n"
                "target = sys.argv[2]\n"
                "if 'fail_val' in target and cmd == 'validate':\n"
                "    sys.stderr.write('stub validate fail\\n')\n"
                "    raise SystemExit(1)\n"
                "if 'fail_diag' in target and cmd == 'diagram':\n"
                "    sys.stderr.write('stub diagram fail\\n')\n"
                "    raise SystemExit(1)\n"
                "if cmd == 'validate':\n"
                "    raise SystemExit(0)\n"
                "if cmd == 'diagram':\n"
                "    html_doc = (\n"
                "        \"<!DOCTYPE html><html lang='en'><head><style>\"\n"
                '        ".diagram-stage{position:relative;}</style></head>"\n'
                "        \"<body><div class='diagram'>\"\n"
                "        \"<div class='diagram-stage'>\"\n"
                "        \"<svg class='diagram-svg'></svg>\"\n"
                "        \"<div class='diagram-labels'>\"\n"
                "        \"<div class='node-box' \"\n"
                "        \"title='TopEvent: kernel-panic'>\"\n"
                "        \"<div class='node-title'>kernel-panic</div>\"\n"
                "        \"<div class='node-desc'>page_fault_handler</div>\"\n"
                '        "</div></div></div></div>"\n'
                "        \"<div class='legend'><h2>Legend</h2></div>\"\n"
                "        \"<div class='analysis-info'>\"\n"
                '        "<p><strong>Source:</strong> " + target\n'
                '        + "</p></div></body></html>"\n'
                "    )\n"
                "    print(html_doc)\n"
                "    raise SystemExit(0)\n",
                encoding="utf-8",
            )
            stub_bin.chmod(0o755)

            cli_backend = discover_raaml_backend(raaml_bin=stub_bin)
            self.assertEqual(cli_backend.mode, "cli")
            cli_val = validate_raaml_file(
                "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
                repo,
                expected_type="fta",
                backend=cli_backend,
            )
            self.assertEqual(cli_val.raaml_format, "fta-1.0")
            cli_ren = render_raaml_analysis(
                dict(review["raaml_analyses"][0], element_links=[]),
                repo,
                backend=cli_backend,
            )
            self.assertIn("<svg class='diagram-svg'", cli_ren.standalone_html)
            self.assertIn("air-standalone-nav", cli_ren.standalone_html)

            # Stub CLI validate and diagram non-zero exit error paths
            fv = (
                repo / "docs/70-validation/raaml/fta/kernel-panic/fail_val.yaml"
            )
            fv.write_text(VALID_FTA_YAML, encoding="utf-8")
            with self.assertRaises(RaamlValidationError) as fv_ctx:
                validate_raaml_file(
                    "docs/70-validation/raaml/fta/kernel-panic/fail_val.yaml",
                    repo,
                    backend=cli_backend,
                )
            self.assertIn("stub validate fail", str(fv_ctx.exception))

            fd = (
                repo
                / "docs/70-validation/raaml/fta/kernel-panic/fail_diag.yaml"
            )
            fd.write_text(VALID_FTA_YAML, encoding="utf-8")
            with self.assertRaises(RaamlValidationError) as fd_ctx:
                render_raaml_analysis(
                    dict(
                        review["raaml_analyses"][0],
                        yaml_path=(
                            "docs/70-validation/raaml/fta/kernel-panic/"
                            "fail_diag.yaml"
                        ),
                        element_links=[],
                    ),
                    repo,
                    backend=cli_backend,
                )
            self.assertIn("stub diagram fail", str(fd_ctx.exception))

            # Python backend render_analysis raising OSError/ValueError
            def _boom_render(path: Path, output_format: str = "html") -> str:
                raise OSError(f"missing symbol at {Path.home() / 'sym.svg'}")

            boom_backend = RaamlBackend(
                mode="python",
                validator_mod=mock_backend.validator_mod,
                diagram_mod=types.SimpleNamespace(render_analysis=_boom_render),
            )
            bad_rev_fp = repo / "docs/70-validation/air/boom-review.yaml"
            bad_rev_fp.parent.mkdir(parents=True, exist_ok=True)
            bad_rev_fp.write_text(
                yaml.safe_dump(review, sort_keys=False), encoding="utf-8"
            )
            err_boom = io.StringIO()
            with (
                mock.patch(
                    "raaml_integration.discover_raaml_backend",
                    return_value=boom_backend,
                ),
                redirect_stderr(err_boom),
            ):
                rc_boom = main(["render", str(bad_rev_fp), "--repo", str(repo)])
            self.assertEqual(rc_boom, 1)
            self.assertNotIn(str(Path.home()), err_boom.getvalue())
            self.assertIn("~/sym.svg", err_boom.getvalue())

            # main() catches base RaamlIntegrationError (exit 1) & KeyError (2)
            err_int = io.StringIO()
            with (
                mock.patch(
                    "raaml_integration.render_review_raaml_analyses",
                    side_effect=RaamlIntegrationError(
                        f"malformed HTML near {Path.home() / 'x.html'}"
                    ),
                ),
                redirect_stderr(err_int),
            ):
                rc_int = main(["render", str(bad_rev_fp), "--repo", str(repo)])
            self.assertEqual(rc_int, 1)
            self.assertNotIn(str(Path.home()), err_int.getvalue())

            incomplete_rev = repo / "docs/70-validation/air/missing-key.yaml"
            incomplete_rev.write_text(
                yaml.safe_dump(
                    {
                        "raaml_analyses": [
                            {
                                "id": "AIR-RAAML-001",
                                "yaml_path": (
                                    "docs/70-validation/raaml/fta/"
                                    "kernel-panic/panic.yaml"
                                ),
                            }
                        ]
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            err_key = io.StringIO()
            with (
                mock.patch(
                    "raaml_integration.discover_raaml_backend",
                    return_value=mock_backend,
                ),
                redirect_stderr(err_key),
            ):
                rc_key = main(
                    ["render", str(incomplete_rev), "--repo", str(repo)]
                )
            self.assertEqual(rc_key, 2)
            self.assertNotIn(str(Path.home()), err_key.getvalue())

            # yaml_path: null or empty dir raises RaamlValidationError & exits 1
            for bad_yp in (None, "docs/70-validation/raaml/"):
                bad_path_rev = repo / "docs/70-validation/air/bad-path.yaml"
                bad_payload = {
                    "raaml_analyses": [
                        {
                            "id": "AIR-RAAML-001",
                            "analysis_type": "fta",
                            "yaml_path": bad_yp,
                        }
                    ]
                }
                bad_path_rev.write_text(
                    yaml.safe_dump(bad_payload, sort_keys=False),
                    encoding="utf-8",
                )
                with self.assertRaises(RaamlValidationError):
                    render_review_raaml_analyses(
                        bad_payload, repo, backend=mock_backend
                    )
                err_bad = io.StringIO()
                with (
                    mock.patch(
                        "raaml_integration.discover_raaml_backend",
                        return_value=mock_backend,
                    ),
                    redirect_stderr(err_bad),
                ):
                    rc_bad = main(
                        ["render", str(bad_path_rev), "--repo", str(repo)]
                    )
                self.assertEqual(rc_bad, 1)
                self.assertNotIn(str(Path.home()), err_bad.getvalue())


if __name__ == "__main__":
    unittest.main()
