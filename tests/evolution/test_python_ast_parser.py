##
# @file     test_python_ast_parser.py
# @brief    Unit and Git integration tests for Python AST component fingerprints
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable tests for component_parser.py and python_ast_parser.py."""

# need:: VER_EVOLUTION_0005

from __future__ import annotations

import copy
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from code_fingerprint import (
    AmbiguousComponentError,
    ComponentNotFoundError,
    ComponentParseError,
    ComponentParser,
    ComponentSyntaxError,
    ParsedComponent,
    ParserRegistry,
    PythonAstParser,
    compute_annotation_sha256,
    compute_component_sha256,
    compute_source_fingerprint,
    get_parser_for_path,
    parse_source_components,
    resolve_source_component,
    stamp_review_hashes,
)
from install_target_hooks import install_hooks
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import (
    find_stale_approvals_in_doc,
    invalidate_stale_in_doc,
)
from verify_approvals import main as verify_main

SAMPLE_PATH = ROOT / "assets" / "examples" / "sample-review.yaml"
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def _load_sample() -> dict[str, Any]:
    return yaml.safe_load(SAMPLE_PATH.read_text(encoding="utf-8"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _setup_signed_repo(tmp_dir: Path) -> tuple[Path, Path]:
    """Create a temp Git repository with an Alice SSH signing key."""
    repo = tmp_dir / "target"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Alice Reviewer")
    _git(repo, "config", "user.email", "alice@example.com")

    alice_key = tmp_dir / "alice_ed25519"
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "alice@example.com",
            "-f",
            str(alice_key),
        ],
        check=True,
    )
    alice_pub = (tmp_dir / "alice_ed25519.pub").read_text(encoding="utf-8")
    allowed = tmp_dir / "allowed_signers"
    allowed.write_text(
        f"alice@example.com {alice_pub.strip()}\n", encoding="utf-8"
    )
    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "gpg.ssh.allowedSignersFile", str(allowed))
    _git(repo, "config", "user.signingkey", str(alice_key))
    _git(repo, "config", "commit.gpgsign", "false")
    return repo, alice_key


class _DummyParser(ComponentParser):
    language = "dummy"
    extensions = (".dmy",)

    def parse(
        self, source_text: str, *, rel_path: str = "<string>"
    ) -> list[ParsedComponent]:
        digest = compute_component_sha256(
            language=self.language,
            kind="function",
            symbol="entry",
            canonical_source=source_text,
        )
        return [
            ParsedComponent(
                symbol="entry",
                kind="function",
                language=self.language,
                start_line=1,
                end_line=1,
                canonical_source=source_text,
                sha256=digest,
            )
        ]


class ComponentParserInterfaceTests(unittest.TestCase):
    """Tests for ComponentParser, ParserRegistry, and digest helpers."""

    def test_registry_registration_lookup_and_replacement(self) -> None:
        reg = ParserRegistry()
        dummy_v1 = _DummyParser()
        reg.register(dummy_v1)

        self.assertIs(reg.get_for_path("src/demo.dmy"), dummy_v1)
        self.assertIs(reg.get_for_path("src/DEMO.DMY"), dummy_v1)
        self.assertIs(reg.get_by_language("dummy"), dummy_v1)
        self.assertIsNone(reg.get_for_path("docs/readme.md"))
        self.assertIsNone(reg.get_by_language("unknown"))
        self.assertEqual(reg.supported_extensions(), (".dmy",))

        dummy_v2 = _DummyParser()
        reg.register(dummy_v2)
        self.assertIs(reg.get_by_language("dummy"), dummy_v2)

    def test_default_registry_maps_python_extensions_only(self) -> None:
        for py_path in ("src/a.py", "stubs/b.pyi", "gui/c.pyw", "APP.PY"):
            parser = get_parser_for_path(py_path)
            self.assertIsInstance(parser, PythonAstParser)
        for non_py in ("README.md", "config.yaml", "CMakeLists.txt", "run.sh"):
            self.assertIsNone(get_parser_for_path(non_py))

    def test_compute_component_sha256_normalizes_crlf_and_binds_metadata(
        self,
    ) -> None:
        h_lf = compute_component_sha256(
            language="python",
            kind="function",
            symbol="alpha",
            canonical_source="def alpha():\n    return 1",
        )
        h_crlf = compute_component_sha256(
            language="python",
            kind="function",
            symbol="alpha",
            canonical_source="def alpha():\r\n    return 1",
        )
        self.assertRegex(h_lf, SHA256_RE)
        self.assertEqual(h_lf, h_crlf)

        h_method = compute_component_sha256(
            language="python",
            kind="method",
            symbol="alpha",
            canonical_source="def alpha():\n    return 1",
        )
        h_renamed = compute_component_sha256(
            language="python",
            kind="function",
            symbol="beta",
            canonical_source="def alpha():\n    return 1",
        )
        self.assertNotEqual(h_lf, h_method)
        self.assertNotEqual(h_lf, h_renamed)

    def test_resolve_rejects_empty_symbol_and_unknown_kind(self) -> None:
        parser = PythonAstParser()
        src = "def run():\n    return 1\n"
        with self.assertRaises(ComponentNotFoundError):
            parser.resolve(src, "   ", rel_path="src/app.py")
        with self.assertRaises(ComponentParseError):
            parser.resolve(
                src, "run", component_kind="not_a_kind", rel_path="src/app.py"
            )


class PythonAstParserTests(unittest.TestCase):
    """Falsifiable unit tests for full Python AST component extraction."""

    def setUp(self) -> None:
        self.parser = PythonAstParser()

    def test_extracts_all_required_python_component_categories(self) -> None:
        src = (
            "from dataclasses import dataclass\n"
            "from typing import Final\n"
            "\n"
            "MAX_RETRIES = 3\n"
            "DEFAULT_TIMEOUT: Final[float] = 2.5\n"
            "HOST, PORT = '127.0.0.1', 8080\n"
            "PRIMARY = SECONDARY = 'utf-8'\n"
            "\n"
            "def decorator_factory(tag: str):\n"
            "    def wrap(fn):\n"
            "        def inner(*args, **kwargs):\n"
            "            return fn(*args, **kwargs)\n"
            "        return inner\n"
            "    return wrap\n"
            "\n"
            "@decorator_factory('v1')\n"
            "async def fetch(url: str) -> str:\n"
            "    async def parse_body() -> str:\n"
            "        local_val = url\n"
            "        return local_val\n"
            "    class LocalBox:\n"
            "        def unwrap(self) -> str:\n"
            "            return url\n"
            "    return await parse_body()\n"
            "\n"
            "@dataclass(frozen=True)\n"
            "class Outer:\n"
            "    @staticmethod\n"
            "    def sync_step(x: int) -> int:\n"
            "        def helper(v: int) -> int:\n"
            "            return v + 1\n"
            "        return helper(x)\n"
            "\n"
            "    async def async_step(self) -> int:\n"
            "        return 2\n"
            "\n"
            "    class Inner:\n"
            "        def compute(self) -> int:\n"
            "            return 3\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    script_local = 99\n"
        )
        items = self.parser.parse(src, rel_path="src/sample.py")
        by_sym = {c.symbol: c for c in items}

        expected_kinds = {
            "MAX_RETRIES": "constant",
            "DEFAULT_TIMEOUT": "constant",
            "HOST": "constant",
            "PORT": "constant",
            "PRIMARY": "constant",
            "SECONDARY": "constant",
            "decorator_factory": "function",
            "decorator_factory.wrap": "function",
            "decorator_factory.wrap.inner": "function",
            "fetch": "function",
            "fetch.parse_body": "function",
            "fetch.LocalBox": "class",
            "fetch.LocalBox.unwrap": "method",
            "Outer": "class",
            "Outer.sync_step": "method",
            "Outer.sync_step.helper": "function",
            "Outer.async_step": "method",
            "Outer.Inner": "class",
            "Outer.Inner.compute": "method",
        }
        for sym, kind in expected_kinds.items():
            self.assertIn(sym, by_sym, f"Missing symbol {sym}")
            comp = by_sym[sym]
            self.assertEqual(comp.kind, kind, f"Wrong kind for {sym}")
            self.assertEqual(comp.language, "python")
            self.assertRegex(comp.sha256, SHA256_RE)

        # Local variables and __main__ guard assignments are NOT constants
        self.assertNotIn("local_val", by_sym)
        self.assertNotIn("script_local", by_sym)

        # Distinct fingerprints for tuple-unpacked and chained constants
        self.assertNotEqual(by_sym["HOST"].sha256, by_sym["PORT"].sha256)
        self.assertNotEqual(
            by_sym["PRIMARY"].sha256, by_sym["SECONDARY"].sha256
        )

        # Decorated items include @decorator lines in start_line & source
        self.assertEqual(
            by_sym["fetch"].decorators, ("decorator_factory('v1')",)
        )
        self.assertTrue(
            by_sym["fetch"].canonical_source.startswith(
                "@decorator_factory('v1')\nasync def fetch"
            )
        )
        self.assertEqual(
            by_sym["Outer"].decorators, ("dataclass(frozen=True)",)
        )
        self.assertTrue(
            by_sym["Outer"].canonical_source.startswith(
                "@dataclass(frozen=True)\nclass Outer:"
            )
        )
        self.assertEqual(
            by_sym["Outer.sync_step"].decorators, ("staticmethod",)
        )
        self.assertTrue(
            by_sym["Outer.sync_step"].canonical_source.startswith(
                "@staticmethod\ndef sync_step"
            )
        )

    def test_line_and_sibling_changes_preserve_component_fingerprints(
        self,
    ) -> None:
        base_src = (
            "MAX_SIZE = 1024\n"
            "\n"
            "@trace\n"
            "def compute(x: int) -> int:\n"
            "    def scale(v: int) -> int:\n"
            "        return v * 2\n"
            "    return scale(x)\n"
            "\n"
            "class Worker:\n"
            "    @classmethod\n"
            "    def run(cls) -> int:\n"
            "        return 1\n"
            "\n"
            "    async def drain(self) -> None:\n"
            "        return None\n"
        )
        shifted_src = (
            "# Added header comment\n"
            "import os\n"
            "import sys\n"
            "\n"
            "BANNER = 'shifted by many lines'\n"
            "\n"
            "def unrelated_above() -> int:\n"
            "    return 111\n"
            "\n"
            "\n"
            "MAX_SIZE = 1024\n"
            "\n"
            "# Comment between components\n"
            "@trace\n"
            "def compute(x: int) -> int:\n"
            "    def scale(v: int) -> int:\n"
            "        return v * 2\n"
            "    return scale(x)\n"
            "\n"
            "class Worker:\n"
            "    def added_sibling_above(self) -> int:\n"
            "        return 999\n"
            "\n"
            "    @classmethod\n"
            "    def run(cls) -> int:\n"
            "        return 1\n"
            "\n"
            "    async def drain(self) -> None:\n"
            "        return None\n"
            "\n"
            "    def added_sibling_below(self) -> int:\n"
            "        return 888\n"
            "\n"
            "def unrelated_below() -> int:\n"
            "    return 222\n"
        )

        stable_symbols = (
            "MAX_SIZE",
            "compute",
            "compute.scale",
            "Worker.run",
            "Worker.drain",
        )
        for sym in stable_symbols:
            c1 = self.parser.resolve(base_src, sym, rel_path="src/w.py")
            c2 = self.parser.resolve(shifted_src, sym, rel_path="src/w.py")
            self.assertGreater(c2.start_line, c1.start_line)
            self.assertEqual(
                c1.sha256,
                c2.sha256,
                f"Fingerprint for {sym} changed on line/sibling shift",
            )

        # Enclosing class Worker DOES change because sibling methods were added
        w1 = self.parser.resolve(base_src, "Worker", rel_path="src/w.py")
        w2 = self.parser.resolve(shifted_src, "Worker", rel_path="src/w.py")
        self.assertNotEqual(w1.sha256, w2.sha256)

    def test_inner_function_stays_stable_when_outer_lines_shift(self) -> None:
        v1 = (
            "def outer(x):\n"
            "    def inner(y):\n"
            "        return y + 1\n"
            "    return inner(x)\n"
        )
        v2 = (
            "def outer(x):\n"
            "    # Added preamble inside outer\n"
            "    z = x * 2\n"
            "    def inner(y):\n"
            "        return y + 1\n"
            "    return inner(z)\n"
        )
        inner1 = self.parser.resolve(v1, "outer.inner", rel_path="src/n.py")
        inner2 = self.parser.resolve(v2, "outer.inner", rel_path="src/n.py")
        self.assertGreater(inner2.start_line, inner1.start_line)
        self.assertEqual(inner1.sha256, inner2.sha256)

        outer1 = self.parser.resolve(v1, "outer", rel_path="src/n.py")
        outer2 = self.parser.resolve(v2, "outer", rel_path="src/n.py")
        self.assertNotEqual(outer1.sha256, outer2.sha256)

    def test_decorator_changes_and_async_toggle_invalidate_fingerprint(
        self,
    ) -> None:
        base = (
            "@dec_a\n@dec_b(\n    retries=3,\n)\ndef send():\n    return True\n"
        )
        reordered = (
            "@dec_b(\n    retries=3,\n)\n@dec_a\ndef send():\n    return True\n"
        )
        edited_arg = (
            "@dec_a\n@dec_b(\n    retries=5,\n)\ndef send():\n    return True\n"
        )
        async_ver = (
            "@dec_a\n"
            "@dec_b(\n"
            "    retries=3,\n"
            ")\n"
            "async def send():\n"
            "    return True\n"
        )
        c_base = self.parser.resolve(base, "send")
        c_reord = self.parser.resolve(reordered, "send")
        c_arg = self.parser.resolve(edited_arg, "send")
        c_async = self.parser.resolve(async_ver, "send")

        self.assertEqual(c_base.start_line, 1)
        self.assertEqual(c_base.end_line, 6)
        self.assertNotEqual(c_base.sha256, c_reord.sha256)
        self.assertNotEqual(c_base.sha256, c_arg.sha256)
        self.assertNotEqual(c_base.sha256, c_async.sha256)

    def test_utf8_bom_and_parenthesized_multiline_decorator(self) -> None:
        bom_v1 = "\ufeffMAX = 1\ndef alpha():\n    return MAX\n"
        bom_v2 = "\ufeffMAX = 9\ndef alpha():\n    return MAX\n"
        bom_shifted = (
            "\ufeff# Header comment\n\nMAX = 1\ndef alpha():\n    return MAX\n"
        )
        c1 = self.parser.resolve(bom_v1, "MAX", rel_path="src/bom.py")
        c2 = self.parser.resolve(bom_v2, "MAX", rel_path="src/bom.py")
        c_shift = self.parser.resolve(bom_shifted, "MAX", rel_path="src/bom.py")
        self.assertEqual(c1.canonical_source, "MAX = 1")
        self.assertEqual(c2.canonical_source, "MAX = 9")
        self.assertNotEqual(c1.sha256, c2.sha256)
        self.assertEqual(c1.sha256, c_shift.sha256)

        a1 = self.parser.resolve(bom_v1, "alpha", rel_path="src/bom.py")
        a_shift = self.parser.resolve(
            bom_shifted, "alpha", rel_path="src/bom.py"
        )
        self.assertEqual(a1.sha256, a_shift.sha256)

        # PEP 614 multi-line parenthesized decorator with comment containing @
        paren_v1 = (
            "@(\n"
            "    # owner@example.com\n"
            "    my_dec\n"
            ")\n"
            "def run():\n"
            "    return 1\n"
        )
        paren_v2 = (
            "@(\n"
            "    # owner@example.com\n"
            "    other_dec\n"
            ")\n"
            "def run():\n"
            "    return 1\n"
        )
        p1 = self.parser.resolve(paren_v1, "run", rel_path="src/p.py")
        p2 = self.parser.resolve(paren_v2, "run", rel_path="src/p.py")
        self.assertEqual(p1.start_line, 1)
        self.assertEqual(p1.end_line, 6)
        self.assertTrue(p1.canonical_source.startswith("@(\n"))
        self.assertNotEqual(p1.sha256, p2.sha256)

    def test_annotation_hash_and_walkthrough_component_kind_paths(
        self,
    ) -> None:
        base_ann: dict[str, Any] = {
            "path": "src/loop.py",
            "symbol": "Loop.step",
            "lines": "2-3",
            "code": "def step(self): return 1",
            "explanation": "Steps once.",
        }
        ann_none = {**base_ann, "component_kind": None}
        ann_method = {**base_ann, "component_kind": "method"}
        ann_func = {**base_ann, "component_kind": "function"}
        self.assertEqual(
            compute_annotation_sha256(base_ann),
            compute_annotation_sha256(ann_none),
        )
        self.assertNotEqual(
            compute_annotation_sha256(base_ann),
            compute_annotation_sha256(ann_method),
        )
        self.assertNotEqual(
            compute_annotation_sha256(ann_method),
            compute_annotation_sha256(ann_func),
        )

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            src = repo / "src" / "loop.py"
            src.parent.mkdir(parents=True)
            src.write_text(
                "class Loop:\n    def step(self):\n        return 1\n",
                encoding="utf-8",
            )

            doc = _load_sample()
            doc["decisions"] = []
            doc["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-001",
                    "title": "Loop.step walkthrough",
                    "mode": "line_by_line",
                    "expansion_request_id": "AIR-EXP-001",
                    "summary": "Walkthrough of Loop.step.",
                    "targets": [
                        {
                            "path": "src/loop.py",
                            "symbol": "Loop.step",
                            "lines": "2-3",
                            "kind": "method",
                        }
                    ],
                    "related_decisions": [],
                    "lifecycle": {
                        "review_status": "reviewed",
                        "approval_status": "approved",
                        "approved_in_version": "1.0",
                    },
                    "approvals": [
                        {
                            "id": "CW-APP-1",
                            "reviewer": {
                                "name": "Alice Reviewer",
                                "email": "alice@example.com",
                            },
                            "status": "approved",
                            "decided_at": "2026-12-16T10:00:00Z",
                            "approved_in_version": "1.0",
                        }
                    ],
                    "comments": [],
                    "annotations": [
                        {
                            "id": "ANN-1",
                            "path": "src/loop.py",
                            "symbol": "Loop.step",
                            "component_kind": "method",
                            "lines": "2-3",
                            "code": "def step(self): return 1",
                            "explanation": "Steps once.",
                            "approval_status": "approved",
                            "approvals": [
                                {
                                    "id": "ANN-APP-1",
                                    "reviewer": {
                                        "name": "Alice Reviewer",
                                        "email": "alice@example.com",
                                    },
                                    "status": "approved",
                                    "decided_at": "2026-12-16T10:00:00Z",
                                    "approved_in_version": "1.0",
                                }
                            ],
                            "comments": [],
                        }
                    ],
                }
            ]
            stamp_review_hashes(doc, repo)
            cw = doc["code_walkthroughs"][0]
            self.assertRegex(cw["targets"][0]["content_sha256"], SHA256_RE)
            self.assertRegex(cw["annotations"][0]["content_sha256"], SHA256_RE)

            # Shifting Loop.step down by adding lines keeps approvals active
            src.write_text(
                "# Added lines above\n\ndef extra():\n    return 0\n\n"
                "class Loop:\n    def step(self):\n        return 1\n",
                encoding="utf-8",
            )
            stale_shifted = find_stale_approvals_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                doc,
                None,
                staged=False,
                changed_files={"src/loop.py"},
            )
            self.assertEqual(stale_shifted, [])

            # Kind mismatch on target & annotation makes both stale and fix
            # clears content_sha256 via _refresh_source_sha(is_target=True)
            bad_doc = copy.deepcopy(doc)
            bad_doc["code_walkthroughs"][0]["targets"][0]["kind"] = "function"
            bad_doc["code_walkthroughs"][0]["annotations"][0][
                "component_kind"
            ] = "function"
            # Re-stamp item_sha256 so only source kind resolution is tested
            bad_cw = bad_doc["code_walkthroughs"][0]
            bad_cw["approvals"][0]["item_sha256"] = None
            bad_cw["annotations"][0]["approvals"][0]["item_sha256"] = None
            stale_bad = find_stale_approvals_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                bad_doc,
                None,
                staged=False,
                changed_files={"src/loop.py"},
            )
            stale_kinds = {(s.item_kind, s.item_id) for s in stale_bad}
            self.assertIn(("walkthrough", "AIR-CW-001"), stale_kinds)
            self.assertIn(("annotation", "ANN-1"), stale_kinds)

            inv_count = invalidate_stale_in_doc(
                repo,
                "docs/70-validation/air/review.yaml",
                bad_doc,
                stale_bad,
                use_index=False,
            )
            self.assertGreaterEqual(inv_count, 2)
            self.assertNotIn("content_sha256", bad_cw["targets"][0])
            self.assertNotIn("content_sha256", bad_cw["annotations"][0])

    def test_utf8_semicolon_constants_and_control_flow_definitions(
        self,
    ) -> None:
        src = (
            "LABEL = 'café — résumé'; COUNT = 7\n"
            "cfg.attr = 1\n"
            "items[0] = 2\n"
            "try:\n"
            "    def fast_op():\n"
            "        return 1\n"
            "except ImportError:\n"
            "    def fallback_op():\n"
            "        return 0\n"
            "if True:\n"
            "    COND_CONST = 'ok'\n"
            "match 1:\n"
            "    case 1:\n"
            "        def matched_fn():\n"
            "            return 42\n"
        )
        items = self.parser.parse(src, rel_path="src/utf8.py")
        by_sym = {c.symbol: c for c in items}
        self.assertEqual(
            by_sym["LABEL"].canonical_source, "LABEL = 'café — résumé'"
        )
        self.assertEqual(by_sym["COUNT"].canonical_source, "COUNT = 7")
        self.assertNotIn("cfg", by_sym)
        self.assertNotIn("items", by_sym)
        self.assertEqual(by_sym["fast_op"].kind, "function")
        self.assertEqual(by_sym["fallback_op"].kind, "function")
        self.assertEqual(by_sym["COND_CONST"].kind, "constant")
        self.assertEqual(by_sym["matched_fn"].kind, "function")

        # Editing COUNT on the same line keeps LABEL fingerprint unchanged
        src2 = src.replace("COUNT = 7", "COUNT = 999")
        lbl1 = self.parser.resolve(src, "LABEL")
        lbl2 = self.parser.resolve(src2, "LABEL")
        cnt2 = self.parser.resolve(src2, "COUNT")
        self.assertEqual(lbl1.sha256, lbl2.sha256)
        self.assertNotEqual(by_sym["COUNT"].sha256, cnt2.sha256)

    def test_ambiguous_missing_kind_mismatch_and_syntax_errors(self) -> None:
        dup_src = (
            "class Box:\n"
            "    @property\n"
            "    def value(self) -> int:\n"
            "        return 1\n"
            "\n"
            "    @value.setter\n"
            "    def value(self, v: int) -> None:\n"
            "        pass\n"
        )
        with self.assertRaises(AmbiguousComponentError) as ctx:
            self.parser.resolve(dup_src, "Box.value", rel_path="src/box.py")
        self.assertEqual(len(ctx.exception.matches), 2)
        self.assertIn("ambiguous", str(ctx.exception))

        # Unqualified method name must NOT silently match Box.value
        with self.assertRaises(ComponentNotFoundError):
            self.parser.resolve(dup_src, "value", rel_path="src/box.py")

        # Kind mismatch must fail cleanly
        simple_src = "class Box:\n    def get(self):\n        return 1\n"
        self.assertEqual(
            self.parser.resolve(
                simple_src, "Box.get", component_kind="method"
            ).kind,
            "method",
        )
        with self.assertRaises(ComponentNotFoundError):
            self.parser.resolve(
                simple_src, "Box.get", component_kind="function"
            )

        # Syntax error raises ComponentSyntaxError with line info
        with self.assertRaises(ComponentSyntaxError) as sctx:
            self.parser.parse("def broken(:\n    pass\n", rel_path="src/bad.py")
        self.assertEqual(sctx.exception.path, "src/bad.py")
        self.assertEqual(sctx.exception.lineno, 1)

    def test_code_fingerprint_helpers_and_no_silent_line_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            py_file = repo / "src" / "mod.py"
            py_file.parent.mkdir(parents=True)
            py_file.write_text(
                "LIMIT = 10\n\ndef calc(x):\n    return x + LIMIT\n",
                encoding="utf-8",
            )

            comps = parse_source_components(repo, "src/mod.py")
            self.assertIsNotNone(comps)
            assert comps is not None
            self.assertEqual([c.symbol for c in comps], ["LIMIT", "calc"])
            self.assertIsNone(parse_source_components(repo, "README.md"))

            comp = resolve_source_component(
                repo, "src/mod.py", "calc", component_kind="function"
            )
            self.assertIsNotNone(comp)
            assert comp is not None
            fp = compute_source_fingerprint(
                repo,
                "src/mod.py",
                lines="3-4",
                symbol="calc",
                component_kind="function",
            )
            self.assertEqual(fp, comp.sha256)

            # Missing Python symbol must NOT fall back to lines="1-4"
            self.assertIsNone(
                compute_source_fingerprint(
                    repo,
                    "src/mod.py",
                    lines="1-4",
                    symbol="renamed_calc",
                )
            )
            with self.assertRaises(ComponentNotFoundError):
                compute_source_fingerprint(
                    repo,
                    "src/mod.py",
                    lines="1-4",
                    symbol="renamed_calc",
                    strict_components=True,
                )


class PythonApprovalRetentionTests(unittest.TestCase):
    """Git hook tests verifying approvals stay active across line changes."""

    def setUp(self) -> None:
        saved = {
            k: os.environ.pop(k)
            for k in list(os.environ)
            if k.startswith("GIT_")
        }
        self.addCleanup(os.environ.update, saved)

    def _make_decision(
        self,
        template: dict[str, Any],
        dec_id: str,
        title: str,
        path: str,
        symbol: str,
        component_kind: str,
        lines: str,
    ) -> dict[str, Any]:
        dec = copy.deepcopy(template)
        dec["id"] = dec_id
        dec["title"] = title
        dec["relationships"]["depends_on"] = []
        dec["relationships"]["impacts"] = []
        dec["relationships"]["related_decisions"] = []
        dec["relationships"]["related_components"] = [path]
        dec["evidence"] = [
            {
                "path": path,
                "lines": lines,
                "symbol": symbol,
                "component_kind": component_kind,
                "kind": "source",
                "summary": f"Approved {component_kind} {symbol}.",
            }
        ]
        dec["lifecycle"]["review_status"] = "reviewed"
        dec["lifecycle"]["approval_status"] = "approved"
        dec["lifecycle"]["approved_in_version"] = "1.0"
        dec["human_decision"]["approvals"] = [
            {
                "id": f"APP-{dec_id}",
                "reviewer": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "disposition": "accept_existing",
                "selected_option_id": dec["human_decision"][
                    "selected_option_id"
                ],
                "custom_solution": None,
                "decided_at": "2026-12-16T10:00:00Z",
                "approved_in_version": "1.0",
                "status": "approved",
            }
        ]
        dec["human_decision"]["comments"] = [
            {
                "id": f"CMT-{dec_id}",
                "author": {
                    "name": "Alice Reviewer",
                    "email": "alice@example.com",
                },
                "created_at": "2026-12-16T10:00:00Z",
                "text": f"Approved {symbol}.",
            }
        ]
        return dec

    def test_code_changes_above_and_below_keep_python_approvals_active(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key = _setup_signed_repo(Path(tmp))
            ok, msgs = install_hooks(repo)
            self.assertTrue(ok, msgs)

            src = repo / "src" / "pipeline.py"
            src.parent.mkdir(parents=True)
            v1_code = (
                "MAX_BATCH = 64\n"
                "\n"
                "def keep_decorator(fn):\n"
                "    return fn\n"
                "\n"
                "@keep_decorator\n"
                "def normalize(text: str) -> str:\n"
                "    return text.strip().lower()\n"
                "\n"
                "class Pipeline:\n"
                "    def run(self, items: list[str]) -> list[str]:\n"
                "        return [normalize(x) for x in items]\n"
            )
            src.write_text(v1_code, encoding="utf-8")
            _git(repo, "add", "src/pipeline.py")
            c0 = _git(repo, "commit", "-m", "chore: add pipeline")
            self.assertEqual(c0.returncode, 0, c0.stderr)

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            review = _load_sample()
            base_dec = review["decisions"][0]
            review["review"]["reviewer"] = {
                "name": "Alice Reviewer",
                "email": "alice@example.com",
            }
            review["decisions"] = [
                self._make_decision(
                    base_dec,
                    "TECH-001",
                    "Approve normalize function",
                    "src/pipeline.py",
                    "normalize",
                    "function",
                    "6-8",
                ),
                self._make_decision(
                    base_dec,
                    "TECH-002",
                    "Approve Pipeline class",
                    "src/pipeline.py",
                    "Pipeline",
                    "class",
                    "10-12",
                ),
                self._make_decision(
                    base_dec,
                    "TECH-003",
                    "Approve MAX_BATCH constant",
                    "src/pipeline.py",
                    "MAX_BATCH",
                    "constant",
                    "1-1",
                ),
            ]
            review["uncertainty_register"] = []
            review["review_evolution"]["expansion_requests"] = []
            review["review_evolution"]["status"] = "completed"
            review["review"]["status"] = "approved"
            review["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-16T10:05:00Z",
                    "approved_version": "1.0",
                }
            ]
            review["refactoring_handover"]["ready_for_handover"] = True
            stamp_review_hashes(review, repo)
            review["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(review)
            )
            self.assertEqual(validate_review_data(review), [])

            yaml_path = air_dir / "air-review-v1.0.yaml"
            yaml_path.write_text(
                yaml.safe_dump(review, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(yaml_path.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_sign = _git(repo, "commit", "-S", "-m", "docs: signed approvals")
            self.assertEqual(c_sign.returncode, 0, c_sign.stderr)

            # 1) Add substantial code ABOVE and BELOW all approved components:
            #    line numbers shift, yet approvals MUST stay active!
            v2_code = (
                "# Module header added above approved items\n"
                "from __future__ import annotations\n"
                "\n"
                "DEFAULT_ENV = 'prod'\n"
                "\n"
                "def prelude_one() -> int:\n"
                "    return 1\n"
                "\n"
                "def prelude_two() -> int:\n"
                "    return 2\n"
                "\n"
                "class PreludeHelper:\n"
                "    def ping(self) -> str:\n"
                "        return 'pong'\n"
                "\n"
                "MAX_BATCH = 64\n"
                "\n"
                "def keep_decorator(fn):\n"
                "    return fn\n"
                "\n"
                "# Extra lines between decorator helper and approved function\n"
                "def middle_helper() -> bool:\n"
                "    return True\n"
                "\n"
                "@keep_decorator\n"
                "def normalize(text: str) -> str:\n"
                "    return text.strip().lower()\n"
                "\n"
                "# Extra lines between approved function and approved class\n"
                "def between_helper() -> int:\n"
                "    return 7\n"
                "\n"
                "class Pipeline:\n"
                "    def run(self, items: list[str]) -> list[str]:\n"
                "        return [normalize(x) for x in items]\n"
                "\n"
                "# New code added below approved class\n"
                "async def trailing_task() -> int:\n"
                "    return 42\n"
                "\n"
                "class TrailingSink:\n"
                "    def close(self) -> None:\n"
                "        pass\n"
            )
            src.write_text(v2_code, encoding="utf-8")
            _git(repo, "add", "src/pipeline.py")
            c_shift = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "feat: add helpers above and below approved components",
            )
            self.assertEqual(c_shift.returncode, 0, c_shift.stderr)

            still_ok = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            for dec in still_ok["decisions"]:
                self.assertEqual(
                    dec["lifecycle"]["approval_status"], "approved"
                )
                self.assertEqual(len(dec["human_decision"]["approvals"]), 1)

            # 2) Modify ONLY approved function normalize -> blocks commit, and
            #    fix invalidates ONLY TECH-001 while TECH-002 and TECH-003 keep
            #    active approvals!
            v3_code = v2_code.replace(
                "return text.strip().lower()",
                "return text.strip().upper()",
            )
            src.write_text(v3_code, encoding="utf-8")
            _git(repo, "add", "src/pipeline.py")
            c_edit = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "fix: change normalize behavior",
            )
            self.assertNotEqual(c_edit.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_edit.stderr)
            self.assertIn("TECH-001", c_edit.stderr)
            self.assertNotIn("TECH-002", c_edit.stderr)
            self.assertNotIn("TECH-003", c_edit.stderr)

            fix_buf = io.StringIO()
            with redirect_stdout(fix_buf):
                rc_fix = verify_main(["fix", "--repo", str(repo)])
            self.assertEqual(rc_fix, 0)

            after_fix = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(after_fix), [])
            by_id = {d["id"]: d for d in after_fix["decisions"]}
            self.assertEqual(
                by_id["TECH-001"]["lifecycle"]["approval_status"], "pending"
            )
            self.assertEqual(
                by_id["TECH-001"]["lifecycle"]["review_status"],
                "needs_reapproval",
            )
            self.assertEqual(
                by_id["TECH-001"]["human_decision"]["approvals"], []
            )
            # Unchanged class Pipeline and constant MAX_BATCH stay approved!
            self.assertEqual(
                by_id["TECH-002"]["lifecycle"]["approval_status"], "approved"
            )
            self.assertEqual(
                len(by_id["TECH-002"]["human_decision"]["approvals"]), 1
            )
            self.assertEqual(
                by_id["TECH-003"]["lifecycle"]["approval_status"], "approved"
            )
            self.assertEqual(
                len(by_id["TECH-003"]["human_decision"]["approvals"]), 1
            )

            # Commit the fixed YAML + modified normalize cleanly
            _git(
                repo,
                "add",
                str(yaml_path.relative_to(repo)),
                "src/pipeline.py",
            )
            c_clean = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "fix: update normalize and clear its stale approval",
            )
            self.assertEqual(c_clean.returncode, 0, c_clean.stderr)

            # 3) Rename approved constant MAX_BATCH -> blocks commit (no silent
            #    line-range fallback)
            v4_code = v3_code.replace("MAX_BATCH = 64", "MAX_BATCH_SIZE = 64")
            src.write_text(v4_code, encoding="utf-8")
            _git(repo, "add", "src/pipeline.py")
            c_rename = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "refactor: rename MAX_BATCH",
            )
            self.assertNotEqual(c_rename.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_rename.stderr)
            self.assertIn("TECH-003", c_rename.stderr)


if __name__ == "__main__":
    unittest.main()
