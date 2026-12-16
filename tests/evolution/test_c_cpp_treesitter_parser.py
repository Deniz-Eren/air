##
# @file     test_c_cpp_treesitter_parser.py
# @brief    Unit and Git integration tests for C and C++ component fingerprints
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Falsifiable tests for C and C++ tree-sitter component fingerprints."""

# need:: VER_EVOLUTION_0006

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

import code_fingerprint
from code_fingerprint import (
    AmbiguousComponentError,
    ComponentNotFoundError,
    ComponentSyntaxError,
    CppTreeSitterParser,
    CTreeSitterParser,
    compute_source_fingerprint,
    get_parser_for_path,
    parse_source_components,
    resolve_source_component,
    stamp_review_hashes,
)
from install_target_hooks import install_hooks
from validate_review import compute_content_sha256, validate_review_data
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


class CCppParserRegistryTests(unittest.TestCase):
    """Verify parser registration and removal of the brace-count heuristic."""

    def test_default_registry_maps_c_and_cpp_extensions(self) -> None:
        for c_path in ("src/codec.c", "drivers/INIT.C"):
            self.assertIsInstance(
                get_parser_for_path(c_path), CTreeSitterParser
            )

        cpp_paths = (
            "src/a.cpp",
            "src/b.cc",
            "src/c.cxx",
            "src/d.c++",
            "inc/e.hpp",
            "inc/f.hh",
            "inc/g.hxx",
            "inc/h.h++",
            "inc/i.h",
            "inc/j.ipp",
            "inc/k.tpp",
            "inc/l.inl",
            "INC/UPPER.CPP",
            "INC/API.H",
        )
        for cpp_path in cpp_paths:
            self.assertIsInstance(
                get_parser_for_path(cpp_path),
                CppTreeSitterParser,
                f"Expected CppTreeSitterParser for {cpp_path}",
            )

        for non_code in ("README.md", "config.yaml", "CMakeLists.txt", "a.sh"):
            self.assertIsNone(get_parser_for_path(non_code))

    def test_brace_count_extractor_is_removed(self) -> None:
        self.assertFalse(hasattr(code_fingerprint, "_extract_brace_symbol"))


class CTreeSitterParserTests(unittest.TestCase):
    """Falsifiable unit tests for C tree-sitter component extraction."""

    def setUp(self) -> None:
        self.parser = CTreeSitterParser()

    def test_extracts_all_c_component_categories(self) -> None:
        src = (
            "/* comment with { unbalanced } and struct Fake { int x; }; */\n"
            "#define MAX_LEN 256\n"
            "#define ADD(a, b) \\\n"
            "    ((a) + (b))\n"
            "#define EMPTY_FLAG\n"
            "\n"
            "struct ForwardOnly;\n"
            "static int helper(int x);\n"
            "int (*g_callback)(int) = 0;\n"
            "\n"
            "struct Point {\n"
            "    int x;\n"
            "    int y;\n"
            "};\n"
            "\n"
            "typedef struct Node {\n"
            "    int val;\n"
            "    struct Node *next;\n"
            "} Node_t;\n"
            "\n"
            "typedef struct {\n"
            "    int a;\n"
            "} AnonStruct_t;\n"
            "\n"
            "union Value {\n"
            "    int i;\n"
            "    float f;\n"
            "};\n"
            "\n"
            "enum Color {\n"
            "    COLOR_RED = 0,\n"
            "    COLOR_GREEN = 1\n"
            "};\n"
            "\n"
            "typedef unsigned long ulong_t;\n"
            "typedef int (*cb_fn_t)(int, void *);\n"
            "typedef char buf_t[64];\n"
            "typedef int int_alias_t, *int_ptr_alias_t;\n"
            "\n"
            "#ifdef USE_FAST\n"
            "int fast_fn(int x) {\n"
            '    const char *s = "brace { inside } string";\n'
            "    char ch = '{';\n"
            "    return (s[0] == ch) ? x + 2 : x + 1;\n"
            "}\n"
            "#else\n"
            "int slow_fn(int x) {\n"
            "    return x;\n"
            "}\n"
            "#endif\n"
            "\n"
            "int api_proto_only(int flags);\n"
            "\n"
            "static int helper(int x) {\n"
            "    struct Point pt = { .x = x, .y = 2 };\n"
            "    return pt.x + pt.y;\n"
            "}\n"
            "\n"
            "int *alloc_ints(int *restrict count) {\n"
            "    return count;\n"
            "}\n"
        )
        items = self.parser.parse(src, rel_path="src/codec.c")
        by_sym = {c.symbol: c for c in items}

        expected_kinds = {
            "MAX_LEN": "define",
            "ADD": "define",
            "EMPTY_FLAG": "define",
            "Point": "struct",
            "Node": "struct",
            "Node_t": "typedef",
            "AnonStruct_t": "typedef",
            "Value": "union",
            "Color": "enum",
            "ulong_t": "typedef",
            "cb_fn_t": "typedef",
            "buf_t": "typedef",
            "int_alias_t": "typedef",
            "int_ptr_alias_t": "typedef",
            "fast_fn": "function",
            "slow_fn": "function",
            "api_proto_only": "function",
            "helper": "function",
            "alloc_ints": "function",
        }
        for sym, kind in expected_kinds.items():
            self.assertIn(sym, by_sym, f"Missing C symbol {sym}")
            comp = by_sym[sym]
            self.assertEqual(comp.kind, kind, f"Wrong kind for {sym}")
            self.assertEqual(comp.language, "c")
            self.assertRegex(comp.sha256, SHA256_RE)

        # Forward declaration, comments, and function-pointer var excluded
        self.assertNotIn("ForwardOnly", by_sym)
        self.assertNotIn("Fake", by_sym)
        self.assertNotIn("g_callback", by_sym)

        # Prototype + definition deduplicated to definition only
        helper_matches = [c for c in items if c.symbol == "helper"]
        self.assertEqual(len(helper_matches), 1)
        self.assertIn("return pt.x + pt.y;", helper_matches[0].canonical_source)

        # #define end_line must not include the trailing newline line
        self.assertEqual(by_sym["MAX_LEN"].start_line, 2)
        self.assertEqual(by_sym["MAX_LEN"].end_line, 2)
        self.assertEqual(
            by_sym["MAX_LEN"].canonical_source, "#define MAX_LEN 256"
        )
        self.assertEqual(by_sym["ADD"].start_line, 3)
        self.assertEqual(by_sym["ADD"].end_line, 4)

        # Multi-declarator typedef produces distinct per-symbol SHA-256 hashes
        self.assertNotEqual(
            by_sym["int_alias_t"].sha256, by_sym["int_ptr_alias_t"].sha256
        )

    def test_editing_one_c_component_preserves_other_fingerprints(self) -> None:
        base_src = (
            "#define LIMIT 64\n"
            "\n"
            "typedef unsigned int u32_t;\n"
            "\n"
            "struct Packet {\n"
            "    u32_t len;\n"
            "};\n"
            "\n"
            "int encode_pkt(const struct Packet *p) {\n"
            "    return (int)p->len;\n"
            "}\n"
            "\n"
            "int decode_pkt(const struct Packet *p) {\n"
            "    return (int)p->len + LIMIT;\n"
            "}\n"
        )
        edited_src = (
            "/* Added multi-line header comment\n"
            " * with { fake braces } and #define NOPE 1\n"
            " */\n"
            "#define EXTRA_TOP 1\n"
            "\n"
            "#define LIMIT 64\n"
            "\n"
            "typedef unsigned int u32_t;\n"
            "\n"
            "struct Packet {\n"
            "    u32_t len;\n"
            "};\n"
            "\n"
            "int encode_pkt(const struct Packet *p) {\n"
            "    /* Modified implementation */\n"
            "    return (int)(p->len * 2U);\n"
            "}\n"
            "\n"
            "/* Shifted below edited function */\n"
            "int decode_pkt(const struct Packet *p) {\n"
            "    return (int)p->len + LIMIT;\n"
            "}\n"
        )

        for unchanged in ("LIMIT", "u32_t", "Packet", "decode_pkt"):
            c1 = self.parser.resolve(base_src, unchanged, rel_path="src/pkt.c")
            c2 = self.parser.resolve(
                edited_src, unchanged, rel_path="src/pkt.c"
            )
            self.assertGreater(c2.start_line, c1.start_line)
            self.assertEqual(
                c1.sha256,
                c2.sha256,
                f"Unchanged C component {unchanged} hash shifted",
            )

        enc1 = self.parser.resolve(base_src, "encode_pkt", rel_path="src/pkt.c")
        enc2 = self.parser.resolve(
            edited_src, "encode_pkt", rel_path="src/pkt.c"
        )
        self.assertNotEqual(enc1.sha256, enc2.sha256)

    def test_c_bom_crlf_and_ifdef_inside_struct_enum_and_function(self) -> None:
        src_lf = (
            "\ufeff"
            "enum Flags {\n"
            "    FLAG_A = 1,\n"
            "#ifdef ENABLE_B\n"
            "    FLAG_B = 2,\n"
            "#endif\n"
            "    FLAG_C = 4\n"
            "};\n"
            "int run(int x) {\n"
            "#if defined(DOUBLE_IT)\n"
            "    return x * 2;\n"
            "#elif defined(TRIPLE_IT)\n"
            "    return x * 3;\n"
            "#else\n"
            "    return x + 1;\n"
            "#endif\n"
            "}\n"
        )
        src_crlf = src_lf.replace("\n", "\r\n")
        for sym in ("Flags", "run"):
            c_lf = self.parser.resolve(src_lf, sym, rel_path="src/f.c")
            c_crlf = self.parser.resolve(src_crlf, sym, rel_path="src/f.c")
            self.assertEqual(c_lf.sha256, c_crlf.sha256)


class CppTreeSitterParserTests(unittest.TestCase):
    """Falsifiable unit tests for C++ tree-sitter component extraction."""

    def setUp(self) -> None:
        self.parser = CppTreeSitterParser()

    def test_extracts_all_cpp_component_categories_and_extern_c_guards(
        self,
    ) -> None:
        src = (
            "#ifndef ENGINE_HPP\n"
            "#define ENGINE_HPP\n"
            "\n"
            "// Fake comment class Ghost { void boo() {} };\n"
            "#define ENGINE_VER 3\n"
            "#define CLAMP(v, lo, hi) \\\n"
            "    ((v) < (lo) ? (lo) : ((v) > (hi) ? (hi) : (v)))\n"
            "\n"
            "#ifdef __cplusplus\n"
            'extern "C" {\n'
            "#endif\n"
            "int c_api_bridge(int flags);\n"
            "#ifdef __cplusplus\n"
            "}\n"
            "#endif\n"
            "\n"
            'extern "C" int c_single_def(void) { return 7; }\n'
            "\n"
            "namespace app::core {\n"
            "\n"
            "using Size = unsigned long;\n"
            "using std::string;\n"
            "using namespace std;\n"
            "\n"
            "template <typename T>\n"
            "T max_val(T a, T b);\n"
            "\n"
            "template <typename T>\n"
            "T max_val(T a, T b) {\n"
            "    return a > b ? a : b;\n"
            "}\n"
            "\n"
            "template <typename T>\n"
            "using PairVec = std::vector<T>;\n"
            "\n"
            "template <typename T>\n"
            "constexpr T kPi = T(3.14159);\n"
            "\n"
            "template <typename T>\n"
            "concept Integral = std::is_integral_v<T>;\n"
            "\n"
            "enum class Mode : int {\n"
            "    Fast = 0,\n"
            "    Safe = 1\n"
            "};\n"
            "\n"
            "class Engine {\n"
            "public:\n"
            "    using Tick = long;\n"
            "    typedef int Status;\n"
            "    Engine() = default;\n"
            "    Engine(const Engine&) = delete;\n"
            "    ~Engine();\n"
            "\n"
            "#ifdef ENABLE_DEBUG\n"
            "    void dump() const {}\n"
            "#endif\n"
            "\n"
            "    int step(int x) const noexcept {\n"
            '        const char* raw = R"air(\n'
            "            class FakeClass { void fake() {} };\n"
            '        )air";\n'
            "        char ch = '{';\n"
            "        return x + (raw[0] == ch ? 1 : 0);\n"
            "    }\n"
            "\n"
            "    template <typename U>\n"
            "    U convert(U v) {\n"
            "        return v;\n"
            "    }\n"
            "\n"
            "    template <typename U>\n"
            "    struct Rebind {\n"
            "        using type = U;\n"
            "    };\n"
            "\n"
            "    bool operator==(const Engine&) const { return true; }\n"
            "    int operator()(int x) const { return x; }\n"
            "    int operator[](int i) const { return i; }\n"
            "    Engine* operator->() { return this; }\n"
            "    explicit operator bool() const { return true; }\n"
            "    virtual void reset() = 0;\n"
            "    friend int inspect(const Engine&) { return 1; }\n"
            "\n"
            "    struct Config {\n"
            "        int threads;\n"
            "    };\n"
            "};\n"
            "\n"
            "Engine::~Engine() {}\n"
            "\n"
            "template <typename T>\n"
            "class Box {\n"
            "public:\n"
            "    T value;\n"
            "    T get() const { return value; }\n"
            "    void set(T v);\n"
            "};\n"
            "\n"
            "template <typename T>\n"
            "void Box<T>::set(T v) {\n"
            "    value = v;\n"
            "}\n"
            "\n"
            "template <typename T>\n"
            "template <typename U>\n"
            "U Box<T>::cast_to(U v) {\n"
            "    return v;\n"
            "}\n"
            "\n"
            "template <>\n"
            "class Box<int> {\n"
            "public:\n"
            "    int value;\n"
            "};\n"
            "\n"
            "namespace {\n"
            "int hidden_helper() { return 42; }\n"
            "}\n"
            "\n"
            "inline namespace v1 {\n"
            "union Payload {\n"
            "    int i;\n"
            "    float f;\n"
            "};\n"
            "}\n"
            "\n"
            "} // namespace app::core\n"
            "\n"
            "void EventLoop::step() {\n"
            "    return;\n"
            "}\n"
            "#endif // ENGINE_HPP\n"
        )
        items = self.parser.parse(src, rel_path="include/engine.hpp")
        by_sym: dict[str, list[Any]] = {}
        for comp in items:
            by_sym.setdefault(comp.symbol, []).append(comp)

        expected = {
            "ENGINE_HPP": "define",
            "ENGINE_VER": "define",
            "CLAMP": "define",
            "c_api_bridge": "function",
            "c_single_def": "function",
            "app::core": "namespace",
            "app::core::Size": "using",
            "app::core::std::string": "using",
            "app::core::namespace std": "using",
            "app::core::max_val": "template",
            "app::core::PairVec": "template",
            "app::core::kPi": "template",
            "app::core::Integral": "template",
            "app::core::Mode": "enum",
            "app::core::Engine": "class",
            "app::core::Engine::Tick": "using",
            "app::core::Engine::Status": "typedef",
            "app::core::Engine::dump": "method",
            "app::core::Engine::step": "method",
            "app::core::Engine::convert": "template",
            "app::core::Engine::Rebind": "template",
            "app::core::Engine::Rebind::type": "using",
            "app::core::Engine::operator==": "method",
            "app::core::Engine::operator()": "method",
            "app::core::Engine::operator[]": "method",
            "app::core::Engine::operator->": "method",
            "app::core::Engine::operator bool": "method",
            "app::core::Engine::reset": "method",
            "app::core::Engine::inspect": "method",
            "app::core::Engine::Config": "struct",
            "app::core::Engine::~Engine": "method",
            "app::core::Box": "template",
            "app::core::Box::get": "method",
            "app::core::Box::set": "method",
            "app::core::Box<T>::set": "template",
            "app::core::Box<T>::cast_to": "template",
            "app::core::Box<int>": "template",
            "app::core::hidden_helper": "function",
            "app::core::v1": "namespace",
            "app::core::v1::Payload": "union",
            "EventLoop::step": "method",
        }
        for sym, kind in expected.items():
            self.assertIn(sym, by_sym, f"Missing C++ symbol {sym}")
            self.assertEqual(
                len(by_sym[sym]), 1, f"Unexpected duplicates for {sym}"
            )
            comp = by_sym[sym][0]
            self.assertEqual(comp.kind, kind, f"Wrong kind for {sym}")
            self.assertEqual(comp.language, "cpp")
            self.assertRegex(comp.sha256, SHA256_RE)

        # Raw string and comments must NOT create phantom symbols
        self.assertNotIn("Ghost", by_sym)
        self.assertNotIn("FakeClass", by_sym)
        self.assertNotIn("app::core::Engine::FakeClass", by_sym)

        # Overloaded constructors Engine() and Engine(const Engine&) both parsed
        self.assertEqual(len(by_sym["app::core::Engine::Engine"]), 2)

        # Nested template<T> template<U> includes outermost template line
        cast_comp = by_sym["app::core::Box<T>::cast_to"][0]
        self.assertTrue(
            cast_comp.canonical_source.startswith(
                "template <typename T>\ntemplate <typename U>\n"
            )
        )

    def test_editing_one_cpp_component_keeps_unchanged_fingerprints(
        self,
    ) -> None:
        base_src = (
            "#define SCALE 2\n"
            "\n"
            "namespace net {\n"
            "using Port = unsigned short;\n"
            "typedef int SocketFd;\n"
            "\n"
            "enum class State { Idle, Active };\n"
            "\n"
            "struct Header {\n"
            "    Port port;\n"
            "};\n"
            "\n"
            "template <typename T>\n"
            "T clamp_pos(T v) {\n"
            "    return v < 0 ? 0 : v;\n"
            "}\n"
            "\n"
            "class Router {\n"
            "public:\n"
            "    int route(int id) const {\n"
            "        return id * SCALE;\n"
            "    }\n"
            "\n"
            "    int drop(int id) const {\n"
            "        return id;\n"
            "    }\n"
            "};\n"
            "} // namespace net\n"
        )
        edited_src = (
            "// Added copyright and notes\n"
            "// with { fake braces } and class Bogus {};\n"
            "#define ADDED_MACRO 99\n"
            "\n"
            "#define SCALE 2\n"
            "\n"
            "namespace net {\n"
            "using Port = unsigned short;\n"
            "typedef int SocketFd;\n"
            "\n"
            "enum class State { Idle, Active };\n"
            "\n"
            "struct Header {\n"
            "    Port port;\n"
            "};\n"
            "\n"
            "template <typename T>\n"
            "T clamp_pos(T v) {\n"
            "    return v < 0 ? 0 : v;\n"
            "}\n"
            "\n"
            "class Router {\n"
            "public:\n"
            "    int added_above() const { return 0; }\n"
            "\n"
            "    int route(int id) const {\n"
            "        return (id + 1) * SCALE;\n"
            "    }\n"
            "\n"
            "    int drop(int id) const {\n"
            "        return id;\n"
            "    }\n"
            "};\n"
            "} // namespace net\n"
        )

        stable_symbols = (
            "SCALE",
            "net::Port",
            "net::SocketFd",
            "net::State",
            "net::Header",
            "net::clamp_pos",
            "net::Router::drop",
        )
        for sym in stable_symbols:
            c1 = self.parser.resolve(base_src, sym, rel_path="src/router.cpp")
            c2 = self.parser.resolve(edited_src, sym, rel_path="src/router.cpp")
            self.assertGreater(c2.start_line, c1.start_line)
            self.assertEqual(
                c1.sha256,
                c2.sha256,
                f"Unchanged C++ component {sym} fingerprint changed",
            )

        # Edited method and its enclosing class and namespace MUST change
        for changed in ("net::Router::route", "net::Router", "net"):
            c1 = self.parser.resolve(
                base_src, changed, rel_path="src/router.cpp"
            )
            c2 = self.parser.resolve(
                edited_src, changed, rel_path="src/router.cpp"
            )
            self.assertNotEqual(c1.sha256, c2.sha256)

    def test_template_parameter_change_invalidates_template_fingerprint(
        self,
    ) -> None:
        v1 = "template <typename T>\nT id_fn(T x) { return x; }\n"
        v2 = "template <class T>\nT id_fn(T x) { return x; }\n"
        c1 = self.parser.resolve(v1, "id_fn", component_kind="template")
        c2 = self.parser.resolve(v2, "id_fn", component_kind="template")
        self.assertNotEqual(c1.sha256, c2.sha256)

    def test_ambiguous_missing_kind_mismatch_and_syntax_errors(self) -> None:
        # Overloaded functions trigger AmbiguousComponentError
        overload_src = (
            "int add(int a, int b) { return a + b; }\n"
            "double add(double a, double b) { return a + b; }\n"
        )
        with self.assertRaises(AmbiguousComponentError) as ctx:
            self.parser.resolve(overload_src, "add", rel_path="src/math.cpp")
        self.assertEqual(len(ctx.exception.matches), 2)

        # Same-name C typedef struct: ambiguous without kind, disambiguated with
        typedef_struct_src = "typedef struct Point { int x; int y; } Point;\n"
        c_parser = CTreeSitterParser()
        with self.assertRaises(AmbiguousComponentError):
            c_parser.resolve(typedef_struct_src, "Point", rel_path="src/pt.c")
        st = c_parser.resolve(
            typedef_struct_src,
            "Point",
            component_kind="struct",
            rel_path="src/pt.c",
        )
        td = c_parser.resolve(
            typedef_struct_src,
            "Point",
            component_kind="typedef",
            rel_path="src/pt.c",
        )
        self.assertEqual(st.kind, "struct")
        self.assertEqual(td.kind, "typedef")
        self.assertNotEqual(st.sha256, td.sha256)

        # Unqualified method and kind mismatch fail cleanly
        cls_src = "class Loop {\npublic:\n    void step() {}\n};\n"
        with self.assertRaises(ComponentNotFoundError):
            self.parser.resolve(cls_src, "step", rel_path="src/loop.hpp")
        with self.assertRaises(ComponentNotFoundError):
            self.parser.resolve(
                cls_src,
                "Loop::step",
                component_kind="function",
                rel_path="src/loop.hpp",
            )
        self.assertEqual(
            self.parser.resolve(
                cls_src,
                "Loop::step",
                component_kind="method",
                rel_path="src/loop.hpp",
            ).kind,
            "method",
        )

        # Genuine syntax errors raise ComponentSyntaxError with path & lineno
        for bad_src in (
            "int broken( {\n    return 1;\n",
            "void unclosed() {\n    int x = 1;\n",
            "@@@ $$$ ??? {{{\n",
            '#ifdef __cplusplus\nextern "C" {\n#endif\nint x() { return 0; }\n',
        ):
            with self.assertRaises(ComponentSyntaxError) as sctx:
                self.parser.parse(bad_src, rel_path="src/bad.cpp")
            self.assertEqual(sctx.exception.path, "src/bad.cpp")
            self.assertIsNotNone(sctx.exception.lineno)
            assert sctx.exception.lineno is not None
            self.assertGreaterEqual(sctx.exception.lineno, 1)

    def test_code_fingerprint_helpers_and_no_silent_line_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            cpp_file = repo / "src" / "calc.cpp"
            cpp_file.parent.mkdir(parents=True)
            cpp_file.write_text(
                "#define BASE 10\n\n"
                "int calc(int x) {\n"
                "    return x + BASE;\n"
                "}\n",
                encoding="utf-8",
            )

            comps = parse_source_components(repo, "src/calc.cpp")
            self.assertIsNotNone(comps)
            assert comps is not None
            self.assertEqual([c.symbol for c in comps], ["BASE", "calc"])

            comp = resolve_source_component(
                repo, "src/calc.cpp", "calc", component_kind="function"
            )
            self.assertIsNotNone(comp)
            assert comp is not None
            fp = compute_source_fingerprint(
                repo,
                "src/calc.cpp",
                lines="3-5",
                symbol="calc",
                component_kind="function",
            )
            self.assertEqual(fp, comp.sha256)

            # Missing C++ symbol must NOT silently fall back to lines="1-5"
            self.assertIsNone(
                compute_source_fingerprint(
                    repo,
                    "src/calc.cpp",
                    lines="1-5",
                    symbol="renamed_calc",
                )
            )
            with self.assertRaises(ComponentNotFoundError):
                compute_source_fingerprint(
                    repo,
                    "src/calc.cpp",
                    lines="1-5",
                    symbol="renamed_calc",
                    strict_components=True,
                )

    def test_c_only_dot_h_header_fallback_and_syntax_error(self) -> None:
        c_header = (
            "#ifndef C_API_H\n"
            "#define C_API_H\n"
            "struct Handle {\n"
            "    int class;\n"
            "    void *private;\n"
            "};\n"
            "void copy_buf(int *restrict dst, const int *restrict src);\n"
            "int sum4(int buf[static 4]);\n"
            "int new(int private);\n"
            "#endif\n"
        )
        items = self.parser.parse(c_header, rel_path="include/c_api.h")
        by_sym = {c.symbol: c for c in items}
        self.assertEqual(by_sym["C_API_H"].kind, "define")
        self.assertEqual(by_sym["Handle"].kind, "struct")
        self.assertEqual(by_sym["copy_buf"].kind, "function")
        self.assertEqual(by_sym["sum4"].kind, "function")
        self.assertEqual(by_sym["new"].kind, "function")
        for sym in ("Handle", "copy_buf", "sum4", "new"):
            self.assertEqual(by_sym[sym].language, "cpp")
            self.assertRegex(by_sym[sym].sha256, SHA256_RE)

        # Adding a C-only declaration keeps unchanged .h hashes stable
        plain_h = (
            "struct Handle {\n    int count;\n};\nint init_api(int flags);\n"
        )
        extended_h = (
            "struct Handle {\n    int count;\n};\n"
            "int init_api(int flags);\n"
            "int new(int private);\n"
        )
        h1 = self.parser.resolve(plain_h, "init_api", rel_path="include/a.h")
        h2 = self.parser.resolve(extended_h, "init_api", rel_path="include/a.h")
        self.assertEqual(h1.sha256, h2.sha256)

        # Malformed .h file still raises ComponentSyntaxError
        with self.assertRaises(ComponentSyntaxError) as sctx:
            self.parser.parse(
                "int broken_hdr( {\n    return 1;\n",
                rel_path="include/broken.h",
            )
        self.assertEqual(sctx.exception.path, "include/broken.h")
        self.assertGreaterEqual(sctx.exception.lineno or 0, 1)

    def test_inline_comments_in_declarators_and_using(self) -> None:
        src = (
            "namespace ns {\n"
            "using /* import */ std::string;\n"
            "using /* ns */ namespace std;\n"
            "typedef int (/* cmt */ *cb_t)(int);\n"
            "int (/* cmt */ *g_cb)(int) = 0;\n"
            "int g_val = 0;\n"
            "int & /* cmt */ get_ref() { return g_val; }\n"
            "int & /* cmt */ proto_ref();\n"
            "}\n"
        )
        items = self.parser.parse(src, rel_path="src/inline_cmt.cpp")
        by_sym = {c.symbol: c for c in items}
        self.assertEqual(by_sym["ns::std::string"].kind, "using")
        self.assertEqual(by_sym["ns::namespace std"].kind, "using")
        self.assertEqual(by_sym["ns::cb_t"].kind, "typedef")
        self.assertEqual(by_sym["ns::get_ref"].kind, "function")
        self.assertEqual(by_sym["ns::proto_ref"].kind, "function")
        self.assertNotIn("ns::g_cb", by_sym)
        self.assertNotIn("ns::/* import */", by_sym)
        self.assertNotIn("ns::/* ns */", by_sym)

    def test_deep_nested_and_inline_namespaces(self) -> None:
        src = (
            "namespace org::app::core {\n"
            "int run() { return 1; }\n"
            "class Worker {\n"
            "public:\n"
            "    int tick() const { return 2; }\n"
            "};\n"
            "}\n"
            "namespace org::inline v1::detail::net {\n"
            "struct Frame { int len; };\n"
            "}\n"
        )
        items = self.parser.parse(src, rel_path="src/deep_ns.cpp")
        by_sym = {c.symbol: c for c in items}
        self.assertEqual(by_sym["org::app::core"].kind, "namespace")
        self.assertEqual(by_sym["org::app::core::run"].kind, "function")
        self.assertEqual(by_sym["org::app::core::Worker"].kind, "class")
        self.assertEqual(by_sym["org::app::core::Worker::tick"].kind, "method")
        self.assertEqual(by_sym["org::v1::detail::net"].kind, "namespace")
        self.assertEqual(by_sym["org::v1::detail::net::Frame"].kind, "struct")
        self.assertNotIn("org", by_sym)
        self.assertNotIn("org::run", by_sym)


class CCppApprovalRetentionTests(unittest.TestCase):
    """Git hook tests verifying C/C++ approvals stay active on line shifts."""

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
        path: str,
        symbol: str,
        component_kind: str,
        lines: str,
    ) -> dict[str, Any]:
        dec = copy.deepcopy(template)
        dec["id"] = dec_id
        dec["title"] = f"Decision for {symbol}"
        dec["relationships"]["depends_on"] = []
        dec["relationships"]["impacts"] = []
        dec["relationships"]["related_decisions"] = []
        dec["relationships"]["related_components"] = [path]
        dec["evidence"] = [
            {
                "path": path,
                "symbol": symbol,
                "component_kind": component_kind,
                "lines": lines,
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

    def test_c_and_cpp_line_shifts_keep_approvals_and_edit_invalidates_only_one(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, alice_key = _setup_signed_repo(Path(tmp))
            install_hooks(repo)

            src_dir = repo / "src"
            src_dir.mkdir(parents=True)
            c_file = src_dir / "codec.c"
            cpp_file = src_dir / "engine.cpp"

            c_file.write_text(
                "#define MAX_FRAME 128\n"
                "\n"
                "struct Frame {\n"
                "    int len;\n"
                "};\n"
                "\n"
                "int encode_frame(const struct Frame *f) {\n"
                "    return f->len;\n"
                "}\n"
                "\n"
                "int decode_frame(const struct Frame *f) {\n"
                "    return f->len + MAX_FRAME;\n"
                "}\n",
                encoding="utf-8",
            )
            cpp_file.write_text(
                "namespace app {\n"
                "\n"
                "template <typename T>\n"
                "T clamp_zero(T v) {\n"
                "    return v < 0 ? 0 : v;\n"
                "}\n"
                "\n"
                "class Engine {\n"
                "public:\n"
                "    int step(int x) const {\n"
                "        return x + 1;\n"
                "    }\n"
                "\n"
                "    int idle() const {\n"
                "        return 0;\n"
                "    }\n"
                "};\n"
                "\n"
                "} // namespace app\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/codec.c", "src/engine.cpp")
            self.assertEqual(
                _git(repo, "commit", "-m", "chore: add C and C++").returncode,
                0,
            )

            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            rev = _load_sample()
            tmpl = rev["decisions"][0]
            rev["review"]["reviewer"] = {
                "name": "Alice Reviewer",
                "email": "alice@example.com",
            }
            rev["decisions"] = [
                self._make_decision(
                    tmpl, "TECH-001", "src/codec.c", "MAX_FRAME", "define", "1"
                ),
                self._make_decision(
                    tmpl,
                    "TECH-002",
                    "src/codec.c",
                    "decode_frame",
                    "function",
                    "11-13",
                ),
                self._make_decision(
                    tmpl,
                    "TECH-003",
                    "src/engine.cpp",
                    "app::clamp_zero",
                    "template",
                    "3-6",
                ),
                self._make_decision(
                    tmpl,
                    "TECH-004",
                    "src/engine.cpp",
                    "app::Engine::step",
                    "method",
                    "10-12",
                ),
                self._make_decision(
                    tmpl,
                    "TECH-005",
                    "src/engine.cpp",
                    "app::Engine::idle",
                    "method",
                    "14-16",
                ),
            ]
            rev["uncertainty_register"] = []
            rev["review_evolution"]["expansion_requests"] = []
            rev["review_evolution"]["status"] = "completed"
            rev["code_walkthroughs"] = []
            rev["review"]["status"] = "approved"
            rev["review"]["approvals"] = [
                {
                    "reviewer": {
                        "name": "Alice Reviewer",
                        "email": "alice@example.com",
                    },
                    "approved_at": "2026-12-16T10:05:00Z",
                    "approved_version": "1.0",
                }
            ]
            rev["refactoring_handover"]["ready_for_handover"] = True
            stamp_review_hashes(rev, repo)
            rev["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(rev)
            )
            self.assertEqual(validate_review_data(rev), [])

            ypath = air_dir / "air-review-v1.0.yaml"
            ypath.write_text(
                yaml.safe_dump(rev, sort_keys=False), encoding="utf-8"
            )
            _git(repo, "add", str(ypath.relative_to(repo)))
            _git(repo, "config", "user.signingkey", str(alice_key))
            c_sign = _git(repo, "commit", "-S", "-m", "docs: signed C/C++ AIR")
            self.assertEqual(c_sign.returncode, 0, c_sign.stderr)

            # Step 1: Shift lines and edit unapproved C/C++ components -> ALL 5
            # approvals stay active and pre-commit MUST succeed!
            c_file.write_text(
                "/* Header comment shifting all line numbers down */\n"
                "#define UNRELATED_FLAG 1\n"
                "\n"
                "#define MAX_FRAME 128\n"
                "\n"
                "struct Frame {\n"
                "    int len;\n"
                "};\n"
                "\n"
                "int encode_frame(const struct Frame *f) {\n"
                "    /* Changed unapproved C function */\n"
                "    return f->len * 2;\n"
                "}\n"
                "\n"
                "int decode_frame(const struct Frame *f) {\n"
                "    return f->len + MAX_FRAME;\n"
                "}\n",
                encoding="utf-8",
            )
            cpp_file.write_text(
                "// Added comment with { fake braces }\n"
                "#ifdef FEATURE_LOG\n"
                "void log_init() {}\n"
                "#endif\n"
                "\n"
                "namespace app {\n"
                "\n"
                "template <typename T>\n"
                "T clamp_zero(T v) {\n"
                "    return v < 0 ? 0 : v;\n"
                "}\n"
                "\n"
                "class Engine {\n"
                "public:\n"
                "    int warmup() const { return 42; }\n"
                "\n"
                "    int step(int x) const {\n"
                "        return x + 1;\n"
                "    }\n"
                "\n"
                "    int idle() const {\n"
                "        return 0;\n"
                "    }\n"
                "};\n"
                "\n"
                "} // namespace app\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/codec.c", "src/engine.cpp")
            c_shift = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "feat: edit unapproved C/C++ components and shift lines",
            )
            self.assertEqual(c_shift.returncode, 0, c_shift.stderr)

            # Step 2: Edit ONLY approved app::Engine::step -> pre-commit MUST
            # block, and fix MUST invalidate ONLY TECH-004 while keeping
            # TECH-001, TECH-002, TECH-003, and TECH-005 approved!
            cpp_file.write_text(
                cpp_file.read_text(encoding="utf-8").replace(
                    "return x + 1;", "return x + 99;"
                ),
                encoding="utf-8",
            )
            _git(repo, "add", "src/engine.cpp")
            c_blk = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "fix: change approved Engine::step",
            )
            self.assertNotEqual(c_blk.returncode, 0)
            self.assertIn("STALE AIR APPROVAL", c_blk.stderr)
            self.assertIn("TECH-004", c_blk.stderr)
            self.assertNotIn("TECH-005", c_blk.stderr)
            self.assertNotIn("TECH-003", c_blk.stderr)
            self.assertNotIn("TECH-001", c_blk.stderr)
            self.assertNotIn("TECH-002", c_blk.stderr)

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(verify_main(["fix", "--repo", str(repo)]), 0)
            fixed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
            self.assertEqual(validate_review_data(fixed), [])
            by_id = {d["id"]: d for d in fixed["decisions"]}

            self.assertEqual(
                by_id["TECH-004"]["lifecycle"]["approval_status"],
                "pending",
            )
            self.assertEqual(
                by_id["TECH-004"]["human_decision"]["approvals"], []
            )
            for kept_id in (
                "TECH-001",
                "TECH-002",
                "TECH-003",
                "TECH-005",
            ):
                self.assertEqual(
                    by_id[kept_id]["lifecycle"]["approval_status"],
                    "approved",
                    f"Expected {kept_id} to remain approved",
                )
                self.assertEqual(
                    len(by_id[kept_id]["human_decision"]["approvals"]), 1
                )

            _git(repo, "add", str(ypath.relative_to(repo)))
            c_after = _git(
                repo,
                "commit",
                "--no-gpg-sign",
                "-m",
                "fix: change Engine::step and invalidate stale approval",
            )
            self.assertEqual(c_after.returncode, 0, c_after.stderr)
