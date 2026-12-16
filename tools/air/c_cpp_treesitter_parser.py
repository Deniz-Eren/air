##
# @file     c_cpp_treesitter_parser.py
# @brief    Tree-sitter C and C++ parser for component SHA-256 fingerprints
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Extract C and C++ components with full symbol names via tree-sitter."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import re
import sys
import textwrap
from pathlib import Path

import tree_sitter
import tree_sitter_c
import tree_sitter_cpp

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from component_parser import (
    ComponentParser,
    ComponentSyntaxError,
    ParsedComponent,
    compute_component_sha256,
)

_C_LANGUAGE = tree_sitter.Language(tree_sitter_c.language())
_CPP_LANGUAGE = tree_sitter.Language(tree_sitter_cpp.language())

_TYPE_SPECIFIER_KINDS: dict[str, str] = {
    "class_specifier": "class",
    "struct_specifier": "struct",
    "union_specifier": "union",
    "enum_specifier": "enum",
}

_RECORD_KINDS: frozenset[str] = frozenset({"class", "struct", "union"})

_PREPROC_CONTAINERS: frozenset[str] = frozenset(
    {
        "preproc_ifdef",
        "preproc_if",
        "preproc_elif",
        "preproc_else",
    }
)

_EXTERN_C_OPEN_RE = re.compile(
    r"^[ \t]*#[ \t]*(?:ifdef[ \t]+__cplusplus"
    r"|if[ \t]+defined[ \t]*\(?[ \t]*__cplusplus[ \t]*\)?)[^\n]*\n"
    r'[ \t]*extern[ \t]+"C"[ \t]*\{[^\n]*\n'
    r"[ \t]*#[ \t]*endif[^\n]*",
    re.MULTILINE,
)
_EXTERN_C_CLOSE_RE = re.compile(
    r"^[ \t]*#[ \t]*(?:ifdef[ \t]+__cplusplus"
    r"|if[ \t]+defined[ \t]*\(?[ \t]*__cplusplus[ \t]*\)?)[^\n]*\n"
    r"[ \t]*\}[ \t]*;?[^\n]*\n"
    r"[ \t]*#[ \t]*endif[^\n]*",
    re.MULTILINE,
)
_WS_RE = re.compile(r"\s+")


def _mask_extern_c_guards(norm_text: str) -> str:
    """Replace balanced #ifdef __cplusplus extern 'C' guards with spaces.

    Preserves exact UTF-8 byte offsets and line breaks so syntax tree spans map
    1:1 back to the unmodified source bytes.
    """
    opens = list(_EXTERN_C_OPEN_RE.finditer(norm_text))
    closes = list(_EXTERN_C_CLOSE_RE.finditer(norm_text))
    if not opens or len(opens) != len(closes):
        return norm_text
    if not all(o.end() <= c.start() for o, c in zip(opens, closes)):
        return norm_text

    def _blank(match: re.Match[str]) -> str:
        return "".join(
            "\n" if ch == "\n" else " " * len(ch.encode("utf-8"))
            for ch in match.group(0)
        )

    masked = _EXTERN_C_OPEN_RE.sub(_blank, norm_text)
    return _EXTERN_C_CLOSE_RE.sub(_blank, masked)


def _normalize_newlines(source_text: str) -> str:
    return (
        source_text.removeprefix("\ufeff")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _node_text(node: tree_sitter.Node, source_bytes: bytes) -> str:
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8")


def _compact_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _normalize_template_name(text: str) -> str:
    compact = _compact_ws(text)
    compact = re.sub(r"\s*<\s*", "<", compact)
    compact = re.sub(r"\s*>\s*", ">", compact)
    compact = re.sub(r"\s*,\s*", ", ", compact)
    compact = re.sub(r"\s*::\s*", "::", compact)
    return compact


def _extract_utf8_span(
    source_bytes: bytes,
    line_bytes: list[bytes],
    start_byte: int,
    end_byte: int,
    *,
    trim_trailing_newline: bool = False,
) -> tuple[int, int, str]:
    """Return (start_line, end_line, dedented_source) for a UTF-8 byte span."""
    while trim_trailing_newline and end_byte > start_byte:
        last = source_bytes[end_byte - 1 : end_byte]
        if last in (b"\n", b"\r"):
            end_byte -= 1
        else:
            break

    start_line = source_bytes.count(b"\n", 0, start_byte) + 1
    line_start_idx = source_bytes.rfind(b"\n", 0, start_byte)
    start_col = start_byte - (line_start_idx + 1)

    end_line = source_bytes.count(b"\n", 0, end_byte) + 1
    end_line_start_idx = source_bytes.rfind(b"\n", 0, end_byte)
    end_col = end_byte - (end_line_start_idx + 1)
    if end_col == 0 and end_line > start_line:
        end_line -= 1
        end_col = len(line_bytes[end_line - 1])

    if start_line == end_line:
        raw = line_bytes[start_line - 1][start_col:end_col].decode("utf-8")
        return start_line, end_line, raw

    prefix = line_bytes[start_line - 1][:start_col]
    if prefix.strip() == b"":
        first_line = line_bytes[start_line - 1]
    else:
        first_line = line_bytes[start_line - 1][start_col:]

    chunks: list[bytes] = [first_line]
    chunks.extend(line_bytes[start_line : end_line - 1])
    chunks.append(line_bytes[end_line - 1][:end_col])
    raw_text = b"\n".join(chunks).decode("utf-8")
    if prefix.strip() == b"":
        return start_line, end_line, textwrap.dedent(raw_text)
    return start_line, end_line, raw_text


def _validate_syntax_tree(root: tree_sitter.Node, rel_path: str) -> None:
    """Raise ComponentSyntaxError for genuine C/C++ syntax errors."""
    if not root.has_error:
        return

    error_nodes: list[tree_sitter.Node] = []
    stack: list[tree_sitter.Node] = [root]
    while stack:
        cur = stack.pop()
        if cur.type == "ERROR" or cur.is_missing:
            error_nodes.append(cur)
        elif cur.has_error:
            stack.extend(reversed(cur.children))

    if not error_nodes:
        raise ComponentSyntaxError(
            f"{rel_path}: C/C++ syntax error",
            path=rel_path,
            lineno=1,
        )

    first = min(error_nodes, key=lambda n: (n.start_point.row, n.start_byte))
    lineno = first.start_point.row + 1
    if first.is_missing:
        detail = f"missing '{first.type}'"
    else:
        detail = "unexpected syntax"
    raise ComponentSyntaxError(
        f"{rel_path}: C/C++ syntax error at line {lineno}: {detail}",
        path=rel_path,
        lineno=lineno,
    )


def _extract_namespace_parts(
    name_node: tree_sitter.Node, source_bytes: bytes
) -> tuple[str, ...]:
    if name_node.type == "nested_namespace_specifier":
        parts: list[str] = []
        for ch in name_node.children:
            if ch.type == "nested_namespace_specifier":
                parts.extend(_extract_namespace_parts(ch, source_bytes))
            elif ch.type in ("namespace_identifier", "identifier"):
                text = _node_text(ch, source_bytes).strip()
                if text:
                    parts.append(text)
        return tuple(parts)
    raw = _node_text(name_node, source_bytes).strip()
    return tuple(p for p in raw.split("::") if p)


def _extract_qualified_parts(
    node: tree_sitter.Node, source_bytes: bytes
) -> tuple[tuple[str, ...], bool]:
    """Return (name_parts, has_non_global_qualifier) for a C/C++ name node."""
    ntype = node.type
    if ntype in (
        "identifier",
        "field_identifier",
        "type_identifier",
        "namespace_identifier",
    ):
        return ((_node_text(node, source_bytes).strip(),), False)
    if ntype == "destructor_name":
        return ((_compact_ws(_node_text(node, source_bytes)),), False)
    if ntype == "operator_name":
        raw = _compact_ws(_node_text(node, source_bytes))
        return ((raw,), False)
    if ntype == "operator_cast":
        type_node = node.child_by_field_name("type")
        if type_node is not None:
            tname = _normalize_template_name(
                _node_text(type_node, source_bytes)
            )
            return ((f"operator {tname}",), False)
        return ((_compact_ws(_node_text(node, source_bytes)),), False)
    if ntype in ("template_type", "template_function"):
        return (
            (_normalize_template_name(_node_text(node, source_bytes)),),
            False,
        )
    if ntype == "qualified_identifier":
        scope_node = node.child_by_field_name("scope")
        inner_node = node.child_by_field_name("name")
        scope_parts: tuple[str, ...] = ()
        if scope_node is not None:
            scope_parts, _ = _extract_qualified_parts(scope_node, source_bytes)
        inner_parts: tuple[str, ...] = ()
        if inner_node is not None:
            inner_parts, _ = _extract_qualified_parts(inner_node, source_bytes)
        return (scope_parts + inner_parts, bool(scope_parts))
    raw = _normalize_template_name(_node_text(node, source_bytes))
    parts = tuple(p for p in raw.split("::") if p)
    return (parts, len(parts) > 1)


def _extract_declarator_name(
    decl_node: tree_sitter.Node | None, source_bytes: bytes
) -> tuple[tuple[str, ...], bool]:
    """Unwrap C/C++ declarators to extract (name_parts, is_qualified)."""
    cur = decl_node
    while cur is not None:
        ntype = cur.type
        if ntype in (
            "identifier",
            "field_identifier",
            "type_identifier",
            "qualified_identifier",
            "destructor_name",
            "operator_name",
            "operator_cast",
            "template_type",
            "template_function",
        ):
            return _extract_qualified_parts(cur, source_bytes)
        if ntype in (
            "function_declarator",
            "pointer_declarator",
            "reference_declarator",
            "array_declarator",
            "attributed_declarator",
            "init_declarator",
        ):
            inner = cur.child_by_field_name("declarator")
            if inner is None:
                for ch in cur.named_children:
                    if ch.type not in (
                        "comment",
                        "type_qualifier",
                        "attribute_declaration",
                        "attribute_specifier",
                        "parameter_list",
                        "trailing_return_type",
                        "noexcept",
                        "throw_specifier",
                        "virtual_specifier",
                    ):
                        inner = ch
                        break
            cur = inner
            continue
        if ntype == "parenthesized_declarator":
            cur = next(
                (ch for ch in cur.named_children if ch.type != "comment"),
                None,
            )
            continue
        break
    return ((), False)


def _is_function_pointer_declarator(func_decl: tree_sitter.Node) -> bool:
    """Return True if func_decl declares a function pointer, not a function."""
    inner = func_decl.child_by_field_name("declarator")
    if inner is None or inner.type != "parenthesized_declarator":
        return False
    cur: tree_sitter.Node | None = next(
        (ch for ch in inner.named_children if ch.type != "comment"),
        None,
    )
    saw_pointer = False
    while cur is not None:
        if cur.type == "function_declarator":
            return False
        if cur.type in ("pointer_declarator", "reference_declarator"):
            saw_pointer = True
            next_child = cur.child_by_field_name("declarator")
            if next_child is None:
                for ch in cur.named_children:
                    if ch.type not in ("comment", "type_qualifier"):
                        next_child = ch
                        break
            cur = next_child
            continue
        if cur.type == "parenthesized_declarator":
            cur = next(
                (ch for ch in cur.named_children if ch.type != "comment"),
                None,
            )
            continue
        break
    return saw_pointer


def _find_function_prototype_declarator(
    decl_node: tree_sitter.Node | None,
) -> tree_sitter.Node | None:
    """Return the function declarator for a prototype declaration, or None."""
    cur = decl_node
    while cur is not None:
        ntype = cur.type
        if ntype == "operator_cast":
            return cur
        if ntype == "function_declarator":
            if _is_function_pointer_declarator(cur):
                return None
            return cur
        if ntype in (
            "pointer_declarator",
            "reference_declarator",
            "attributed_declarator",
        ):
            next_child = cur.child_by_field_name("declarator")
            if next_child is None:
                for ch in cur.named_children:
                    if ch.type not in (
                        "comment",
                        "type_qualifier",
                        "attribute_declaration",
                        "attribute_specifier",
                    ):
                        next_child = ch
                        break
            cur = next_child
            continue
        return None
    return None


def _iter_typedef_names(
    node: tree_sitter.Node, source_bytes: bytes
) -> list[str]:
    """Collect all typedef alias names declared by a type_definition node."""
    names: list[str] = []
    for idx, child in enumerate(node.children):
        if node.field_name_for_child(idx) == "declarator":
            parts, _ = _extract_declarator_name(child, source_bytes)
            if parts:
                names.append("::".join(parts))
    return names


def _unwrap_template(
    node: tree_sitter.Node,
) -> tree_sitter.Node | None:
    """Unwrap nested template_declaration nodes and return the inner node."""
    cur: tree_sitter.Node | None = node
    while cur is not None and cur.type == "template_declaration":
        next_node: tree_sitter.Node | None = None
        for ch in cur.named_children:
            if ch.type not in (
                "template_parameter_list",
                "requires_clause",
                "comment",
            ):
                next_node = ch
                break
        cur = next_node
    return cur


class _BaseCCppTreeSitterParser(ComponentParser):
    """Shared tree-sitter extraction engine for C and C++ source files."""

    _ts_language: tree_sitter.Language

    def _parse_tree(
        self,
        ts_lang: tree_sitter.Language,
        norm_text: str,
        source_bytes: bytes,
    ) -> tree_sitter.Tree:
        parser = tree_sitter.Parser(ts_lang)
        tree = parser.parse(source_bytes)
        if tree.root_node.has_error:
            masked_text = _mask_extern_c_guards(norm_text)
            if masked_text != norm_text:
                tree = parser.parse(masked_text.encode("utf-8"))
        return tree

    def parse(
        self, source_text: str, *, rel_path: str = "<string>"
    ) -> list[ParsedComponent]:
        """Parse C or C++ source into components with full symbol names."""
        norm_text = _normalize_newlines(source_text)
        source_bytes = norm_text.encode("utf-8")
        line_bytes = [line.encode("utf-8") for line in norm_text.split("\n")]

        tree = self._parse_tree(self._ts_language, norm_text, source_bytes)
        if (
            tree.root_node.has_error
            and self.language == "cpp"
            and Path(rel_path).suffix.lower() == ".h"
        ):
            c_tree = self._parse_tree(_C_LANGUAGE, norm_text, source_bytes)
            if not c_tree.root_node.has_error:
                tree = c_tree
        _validate_syntax_tree(tree.root_node, rel_path)

        definitions: list[tuple[int, int, ParsedComponent]] = []
        prototypes: list[tuple[int, int, ParsedComponent]] = []
        defined_symbols: set[str] = set()

        def _make_component(
            *,
            symbol: str,
            kind: str,
            span_node: tree_sitter.Node,
            trim_trailing_newline: bool = False,
        ) -> ParsedComponent:
            start_line, end_line, canonical = _extract_utf8_span(
                source_bytes,
                line_bytes,
                span_node.start_byte,
                span_node.end_byte,
                trim_trailing_newline=trim_trailing_newline,
            )
            digest = compute_component_sha256(
                language=self.language,
                kind=kind,
                symbol=symbol,
                canonical_source=canonical,
            )
            return ParsedComponent(
                symbol=symbol,
                kind=kind,
                language=self.language,
                start_line=start_line,
                end_line=end_line,
                canonical_source=canonical,
                sha256=digest,
            )

        def _add_def(
            span_node: tree_sitter.Node,
            symbol: str,
            kind: str,
            *,
            trim_trailing_newline: bool = False,
        ) -> None:
            comp = _make_component(
                symbol=symbol,
                kind=kind,
                span_node=span_node,
                trim_trailing_newline=trim_trailing_newline,
            )
            definitions.append((span_node.start_byte, len(definitions), comp))
            if kind in ("function", "method", "template"):
                defined_symbols.add(symbol)

        def _add_proto(
            span_node: tree_sitter.Node,
            symbol: str,
            kind: str,
        ) -> None:
            comp = _make_component(
                symbol=symbol,
                kind=kind,
                span_node=span_node,
            )
            prototypes.append((span_node.start_byte, len(prototypes), comp))

        def _handle_type_specifier(
            spec_node: tree_sitter.Node,
            scope: tuple[str, ...],
            *,
            span_node: tree_sitter.Node | None = None,
            kind_override: str | None = None,
        ) -> None:
            body = spec_node.child_by_field_name("body")
            if body is None:
                return
            name_node = spec_node.child_by_field_name("name")
            if name_node is None:
                return
            parts, _ = _extract_qualified_parts(name_node, source_bytes)
            if not parts:
                return
            full_scope = (*scope, *parts)
            symbol = "::".join(full_scope)
            base_kind = _TYPE_SPECIFIER_KINDS[spec_node.type]
            kind = kind_override or base_kind
            _add_def(span_node or spec_node, symbol, kind)
            if base_kind in _RECORD_KINDS:
                _walk_container(body, full_scope, base_kind)

        def _handle_function_def(
            fn_node: tree_sitter.Node,
            scope: tuple[str, ...],
            enclosing_kind: str | None,
            *,
            span_node: tree_sitter.Node | None = None,
            kind_override: str | None = None,
        ) -> None:
            decl = fn_node.child_by_field_name("declarator")
            parts, is_qualified = _extract_declarator_name(decl, source_bytes)
            if not parts:
                return
            symbol = "::".join((*scope, *parts))
            if kind_override is not None:
                kind = kind_override
            elif enclosing_kind in _RECORD_KINDS or is_qualified:
                kind = "method"
            else:
                kind = "function"
            _add_def(span_node or fn_node, symbol, kind)

        def _handle_declaration(
            decl_stmt: tree_sitter.Node,
            scope: tuple[str, ...],
            enclosing_kind: str | None,
            *,
            span_node: tree_sitter.Node | None = None,
            kind_override: str | None = None,
        ) -> None:
            type_node = decl_stmt.child_by_field_name("type")
            if (
                type_node is not None
                and type_node.type in _TYPE_SPECIFIER_KINDS
            ):
                _handle_type_specifier(
                    type_node,
                    scope,
                    span_node=span_node if kind_override else None,
                    kind_override=kind_override,
                )

            for idx, child in enumerate(decl_stmt.children):
                if decl_stmt.field_name_for_child(idx) != "declarator":
                    continue
                if kind_override == "template":
                    fn_decl = _find_function_prototype_declarator(child)
                    parts, _ = _extract_declarator_name(
                        fn_decl or child, source_bytes
                    )
                    if parts:
                        symbol = "::".join((*scope, *parts))
                        if fn_decl is not None:
                            _add_proto(
                                span_node or decl_stmt, symbol, "template"
                            )
                        else:
                            _add_def(span_node or decl_stmt, symbol, "template")
                    continue
                fn_decl = _find_function_prototype_declarator(child)
                if fn_decl is None:
                    continue
                parts, is_qualified = _extract_declarator_name(
                    fn_decl, source_bytes
                )
                if not parts:
                    continue
                symbol = "::".join((*scope, *parts))
                kind = (
                    "method"
                    if enclosing_kind in _RECORD_KINDS or is_qualified
                    else "function"
                )
                _add_proto(span_node or decl_stmt, symbol, kind)

        def _handle_template(
            tmpl_node: tree_sitter.Node,
            scope: tuple[str, ...],
            enclosing_kind: str | None,
        ) -> None:
            inner = _unwrap_template(tmpl_node)
            if inner is None:
                return
            if inner.type == "function_definition":
                _handle_function_def(
                    inner,
                    scope,
                    enclosing_kind,
                    span_node=tmpl_node,
                    kind_override="template",
                )
            elif inner.type in _TYPE_SPECIFIER_KINDS:
                _handle_type_specifier(
                    inner,
                    scope,
                    span_node=tmpl_node,
                    kind_override="template",
                )
            elif inner.type in ("alias_declaration", "concept_definition"):
                name_node = inner.child_by_field_name("name")
                if name_node is not None:
                    name = _node_text(name_node, source_bytes).strip()
                    if name:
                        _add_def(
                            tmpl_node,
                            "::".join((*scope, name)),
                            "template",
                        )
            elif inner.type in ("declaration", "field_declaration"):
                _handle_declaration(
                    inner,
                    scope,
                    enclosing_kind,
                    span_node=tmpl_node,
                    kind_override="template",
                )

        def _handle_node(
            node: tree_sitter.Node,
            scope: tuple[str, ...],
            enclosing_kind: str | None,
        ) -> None:
            ntype = node.type
            if ntype in ("preproc_def", "preproc_function_def"):
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    name = _node_text(name_node, source_bytes).strip()
                    if name:
                        _add_def(
                            node,
                            name,
                            "define",
                            trim_trailing_newline=True,
                        )
            elif ntype in _PREPROC_CONTAINERS:
                _walk_container(node, scope, enclosing_kind)
            elif ntype == "linkage_specification":
                body = node.child_by_field_name("body")
                if body is None:
                    return
                if body.type == "declaration_list":
                    _walk_container(body, scope, enclosing_kind)
                elif body.type == "function_definition":
                    _handle_function_def(
                        body, scope, enclosing_kind, span_node=node
                    )
                elif body.type == "declaration":
                    _handle_declaration(
                        body, scope, enclosing_kind, span_node=node
                    )
                else:
                    _handle_node(body, scope, enclosing_kind)
            elif ntype == "namespace_definition":
                body = node.child_by_field_name("body")
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    ns_parts = _extract_namespace_parts(name_node, source_bytes)
                    if ns_parts:
                        full_scope = (*scope, *ns_parts)
                        _add_def(node, "::".join(full_scope), "namespace")
                        if body is not None:
                            _walk_container(body, full_scope, "namespace")
                        return
                if body is not None:
                    _walk_container(body, scope, enclosing_kind)
            elif ntype in _TYPE_SPECIFIER_KINDS:
                _handle_type_specifier(node, scope)
            elif ntype == "function_definition":
                _handle_function_def(node, scope, enclosing_kind)
            elif ntype == "template_declaration":
                _handle_template(node, scope, enclosing_kind)
            elif ntype == "type_definition":
                type_node = node.child_by_field_name("type")
                if (
                    type_node is not None
                    and type_node.type in _TYPE_SPECIFIER_KINDS
                ):
                    _handle_type_specifier(type_node, scope)
                for alias in _iter_typedef_names(node, source_bytes):
                    _add_def(node, "::".join((*scope, alias)), "typedef")
            elif ntype == "alias_declaration":
                name_node = node.child_by_field_name("name")
                if name_node is not None:
                    name = _node_text(name_node, source_bytes).strip()
                    if name:
                        _add_def(node, "::".join((*scope, name)), "using")
            elif ntype == "using_declaration":
                is_ns_directive = any(
                    not ch.is_named and ch.type == "namespace"
                    for ch in node.children
                )
                for target in node.named_children:
                    if target.type == "comment":
                        continue
                    parts, _ = _extract_qualified_parts(target, source_bytes)
                    if parts:
                        raw_target = "::".join(parts)
                        leaf = (
                            f"namespace {raw_target}"
                            if is_ns_directive
                            else raw_target
                        )
                        _add_def(node, "::".join((*scope, leaf)), "using")
            elif ntype == "friend_declaration":
                for ch in node.named_children:
                    if ch.type == "function_definition":
                        _handle_function_def(
                            ch, scope, enclosing_kind, span_node=node
                        )
            elif ntype in ("declaration", "field_declaration"):
                _handle_declaration(node, scope, enclosing_kind)

        def _walk_container(
            container: tree_sitter.Node,
            scope: tuple[str, ...],
            enclosing_kind: str | None,
        ) -> None:
            for child in container.children:
                if child.is_named:
                    _handle_node(child, scope, enclosing_kind)

        _walk_container(tree.root_node, (), None)

        combined: list[tuple[int, int, ParsedComponent]] = list(definitions)
        offset = len(definitions)
        for start_byte, idx, comp in prototypes:
            if comp.symbol not in defined_symbols:
                combined.append((start_byte, offset + idx, comp))

        combined.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in combined]


class CTreeSitterParser(_BaseCCppTreeSitterParser):
    """Tree-sitter C component parser using tree-sitter-c."""

    language = "c"
    extensions = (".c",)
    _ts_language = _C_LANGUAGE


class CppTreeSitterParser(_BaseCCppTreeSitterParser):
    """Tree-sitter C++ (and C/C++ header) parser using tree-sitter-cpp."""

    language = "cpp"
    extensions = (
        ".cpp",
        ".cc",
        ".cxx",
        ".c++",
        ".hpp",
        ".hh",
        ".hxx",
        ".h++",
        ".h",
        ".ipp",
        ".tpp",
        ".inl",
    )
    _ts_language = _CPP_LANGUAGE
