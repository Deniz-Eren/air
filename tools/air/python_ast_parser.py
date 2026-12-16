##
# @file     python_ast_parser.py
# @brief    Full Python AST parser for component SHA-256 fingerprints
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Extract Python components with full symbol names using Python's ast."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import ast
import sys
import textwrap
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from component_parser import (
    ComponentParser,
    ComponentSyntaxError,
    ParsedComponent,
    compute_component_sha256,
)

_TYPE_ALIAS_NODE = getattr(ast, "TypeAlias", None)
_TRY_STAR_NODE = getattr(ast, "TryStar", None)
_MATCH_NODE = getattr(ast, "Match", None)


def _normalize_newlines(source_text: str) -> str:
    return (
        source_text.removeprefix("\ufeff")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _extract_utf8_span(
    line_bytes: list[bytes],
    start_line: int,
    start_col: int,
    end_line: int,
    end_col: int,
) -> str:
    """Slice UTF-8 byte-offset span and dedent when only indent precedes it."""
    if start_line == end_line:
        raw = line_bytes[start_line - 1][start_col:end_col]
        return raw.decode("utf-8")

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
        return textwrap.dedent(raw_text)
    return raw_text


def _decorated_start(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    line_bytes: list[bytes],
) -> tuple[int, int]:
    """Return (start_line, start_col) covering any leading @decorator lines."""
    if not node.decorator_list:
        return node.lineno, node.col_offset
    first_dec = min(
        node.decorator_list, key=lambda dec: (dec.lineno, dec.col_offset)
    )
    prefix = line_bytes[first_dec.lineno - 1][: first_dec.col_offset]
    at_pos = prefix.rfind(b"@")
    if at_pos >= 0:
        return first_dec.lineno, at_pos
    for idx in range(first_dec.lineno - 2, -1, -1):
        line = line_bytes[idx]
        stripped = line.lstrip()
        if stripped.startswith(b"@"):
            return idx + 1, len(line) - len(stripped)
    return first_dec.lineno, min(node.col_offset, first_dec.col_offset)


def _decorator_texts(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    norm_text: str,
) -> tuple[str, ...]:
    """Return normalized decorator expressions attached to node."""
    out: list[str] = []
    for dec in node.decorator_list:
        seg = ast.get_source_segment(norm_text, dec)
        out.append(seg if seg is not None else ast.unparse(dec))
    return tuple(out)


def _iter_assigned_names(target: ast.expr) -> list[str]:
    """Collect bound variable identifiers from an assignment target."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for elt in target.elts:
            names.extend(_iter_assigned_names(elt))
        return names
    if isinstance(target, ast.Starred):
        return _iter_assigned_names(target.value)
    return []


def _is_main_guard(node: ast.If) -> bool:
    """Return True for `if __name__ == '__main__':` script entry guards."""
    test = node.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq) or len(test.comparators) != 1:
        return False
    left = test.left
    right = test.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(right, ast.Constant)
        and right.value == "__main__"
    ) or (
        isinstance(right, ast.Name)
        and right.id == "__name__"
        and isinstance(left, ast.Constant)
        and left.value == "__main__"
    )


def _child_statement_lists(stmt: ast.stmt) -> list[list[ast.stmt]]:
    """Return nested statement lists inside control-flow statements."""
    lists: list[list[ast.stmt]] = []
    if isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While)):
        lists.append(stmt.body)
        if stmt.orelse:
            lists.append(stmt.orelse)
    elif isinstance(stmt, (ast.With, ast.AsyncWith)):
        lists.append(stmt.body)
    elif isinstance(stmt, ast.Try) or (
        _TRY_STAR_NODE is not None and isinstance(stmt, _TRY_STAR_NODE)
    ):
        lists.append(stmt.body)
        for handler in stmt.handlers:
            lists.append(handler.body)
        if stmt.orelse:
            lists.append(stmt.orelse)
        if stmt.finalbody:
            lists.append(stmt.finalbody)
    elif _MATCH_NODE is not None and isinstance(stmt, _MATCH_NODE):
        for case in stmt.cases:
            lists.append(case.body)
    return lists


class PythonAstParser(ComponentParser):
    """Full Python AST component parser using the Python standard library."""

    language = "python"
    extensions = (".py", ".pyi", ".pyw")

    def parse(
        self, source_text: str, *, rel_path: str = "<string>"
    ) -> list[ParsedComponent]:
        """Parse Python source into components with full symbol names."""
        norm_text = _normalize_newlines(source_text)
        try:
            tree = ast.parse(norm_text, filename=rel_path)
        except SyntaxError as exc:
            line_info = f" at line {exc.lineno}" if exc.lineno else ""
            raise ComponentSyntaxError(
                f"{rel_path}: Python syntax error{line_info}: {exc.msg}",
                path=rel_path,
                lineno=exc.lineno,
            ) from exc

        line_bytes = [line.encode("utf-8") for line in norm_text.split("\n")]
        components: list[ParsedComponent] = []

        def _make_component(
            *,
            symbol: str,
            kind: str,
            start_line: int,
            start_col: int,
            end_line: int,
            end_col: int,
            decorators: tuple[str, ...] = (),
        ) -> ParsedComponent:
            canonical = _extract_utf8_span(
                line_bytes, start_line, start_col, end_line, end_col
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
                decorators=decorators,
            )

        def _walk_body(
            body: list[ast.stmt],
            scope: tuple[str, ...],
            enclosing_kind: str | None,
            *,
            in_main_guard: bool = False,
        ) -> None:
            for stmt in body:
                if isinstance(stmt, ast.ClassDef):
                    symbol = ".".join((*scope, stmt.name))
                    start_line, start_col = _decorated_start(stmt, line_bytes)
                    end_line = stmt.end_lineno or stmt.lineno
                    end_col = (
                        stmt.end_col_offset
                        if stmt.end_col_offset is not None
                        else len(line_bytes[end_line - 1])
                    )
                    components.append(
                        _make_component(
                            symbol=symbol,
                            kind="class",
                            start_line=start_line,
                            start_col=start_col,
                            end_line=end_line,
                            end_col=end_col,
                            decorators=_decorator_texts(stmt, norm_text),
                        )
                    )
                    _walk_body(
                        stmt.body,
                        (*scope, stmt.name),
                        "class",
                        in_main_guard=in_main_guard,
                    )
                elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbol = ".".join((*scope, stmt.name))
                    kind = "method" if enclosing_kind == "class" else "function"
                    start_line, start_col = _decorated_start(stmt, line_bytes)
                    end_line = stmt.end_lineno or stmt.lineno
                    end_col = (
                        stmt.end_col_offset
                        if stmt.end_col_offset is not None
                        else len(line_bytes[end_line - 1])
                    )
                    components.append(
                        _make_component(
                            symbol=symbol,
                            kind=kind,
                            start_line=start_line,
                            start_col=start_col,
                            end_line=end_line,
                            end_col=end_col,
                            decorators=_decorator_texts(stmt, norm_text),
                        )
                    )
                    _walk_body(
                        stmt.body,
                        (*scope, stmt.name),
                        "function",
                        in_main_guard=in_main_guard,
                    )
                elif (
                    scope == ()
                    and not in_main_guard
                    and isinstance(stmt, ast.Assign)
                ):
                    end_line = stmt.end_lineno or stmt.lineno
                    end_col = (
                        stmt.end_col_offset
                        if stmt.end_col_offset is not None
                        else len(line_bytes[end_line - 1])
                    )
                    for target in stmt.targets:
                        for name in _iter_assigned_names(target):
                            components.append(
                                _make_component(
                                    symbol=name,
                                    kind="constant",
                                    start_line=stmt.lineno,
                                    start_col=stmt.col_offset,
                                    end_line=end_line,
                                    end_col=end_col,
                                )
                            )
                elif (
                    scope == ()
                    and not in_main_guard
                    and isinstance(stmt, ast.AnnAssign)
                    and isinstance(stmt.target, ast.Name)
                ):
                    end_line = stmt.end_lineno or stmt.lineno
                    end_col = (
                        stmt.end_col_offset
                        if stmt.end_col_offset is not None
                        else len(line_bytes[end_line - 1])
                    )
                    components.append(
                        _make_component(
                            symbol=stmt.target.id,
                            kind="constant",
                            start_line=stmt.lineno,
                            start_col=stmt.col_offset,
                            end_line=end_line,
                            end_col=end_col,
                        )
                    )
                elif (
                    scope == ()
                    and not in_main_guard
                    and _TYPE_ALIAS_NODE is not None
                    and isinstance(stmt, _TYPE_ALIAS_NODE)
                    and isinstance(stmt.name, ast.Name)
                ):
                    end_line = stmt.end_lineno or stmt.lineno
                    end_col = (
                        stmt.end_col_offset
                        if stmt.end_col_offset is not None
                        else len(line_bytes[end_line - 1])
                    )
                    components.append(
                        _make_component(
                            symbol=stmt.name.id,
                            kind="typedef",
                            start_line=stmt.lineno,
                            start_col=stmt.col_offset,
                            end_line=end_line,
                            end_col=end_col,
                        )
                    )
                elif (
                    isinstance(stmt, ast.If)
                    and scope == ()
                    and _is_main_guard(stmt)
                ):
                    _walk_body(
                        stmt.body, scope, enclosing_kind, in_main_guard=True
                    )
                    if stmt.orelse:
                        _walk_body(
                            stmt.orelse,
                            scope,
                            enclosing_kind,
                            in_main_guard=in_main_guard,
                        )
                else:
                    for nested in _child_statement_lists(stmt):
                        _walk_body(
                            nested,
                            scope,
                            enclosing_kind,
                            in_main_guard=in_main_guard,
                        )

        _walk_body(tree.body, (), None)
        return components
