##
# @file     component_parser.py
# @brief    Abstract parser interface and registry for component fingerprints
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Parser interface, data model, and registry for source component hashing."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import abc
import dataclasses
import hashlib
import json
from pathlib import Path

COMPONENT_KINDS: frozenset[str] = frozenset(
    {
        "file",
        "module",
        "namespace",
        "class",
        "struct",
        "union",
        "enum",
        "function",
        "method",
        "template",
        "typedef",
        "using",
        "define",
        "constant",
        "block",
        "other",
    }
)


class ComponentParseError(ValueError):
    """Base error for source component parsing and symbol resolution."""

    def __init__(
        self,
        message: str,
        *,
        path: str = "<string>",
        symbol: str | None = None,
        component_kind: str | None = None,
    ) -> None:
        super().__init__(message)
        self.path = path
        self.symbol = symbol
        self.component_kind = component_kind


class ComponentSyntaxError(ComponentParseError):
    """Raised when a source file cannot be parsed due to syntax errors."""

    def __init__(
        self,
        message: str,
        *,
        path: str = "<string>",
        lineno: int | None = None,
    ) -> None:
        super().__init__(message, path=path)
        self.lineno = lineno


class ComponentNotFoundError(ComponentParseError):
    """Raised when a requested symbol does not match any parsed component."""


class AmbiguousComponentError(ComponentParseError):
    """Raised when a requested symbol matches two or more parsed components."""

    def __init__(
        self,
        message: str,
        *,
        path: str = "<string>",
        symbol: str | None = None,
        component_kind: str | None = None,
        matches: tuple[ParsedComponent, ...] = (),
    ) -> None:
        super().__init__(
            message,
            path=path,
            symbol=symbol,
            component_kind=component_kind,
        )
        self.matches = matches


@dataclasses.dataclass(frozen=True)
class ParsedComponent:
    """One parsed source component with its canonical SHA-256 fingerprint."""

    symbol: str
    kind: str
    language: str
    start_line: int
    end_line: int
    canonical_source: str
    sha256: str
    decorators: tuple[str, ...] = ()


def compute_component_sha256(
    *,
    language: str,
    kind: str,
    symbol: str,
    canonical_source: str,
) -> str:
    """Return a deterministic SHA-256 hex digest for one parsed component."""
    norm = canonical_source.replace("\r\n", "\n").replace("\r", "\n")
    payload = {
        "language": language,
        "kind": kind,
        "symbol": symbol,
        "source": norm,
    }
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class ComponentParser(abc.ABC):
    """Abstract interface for language-specific source component parsers."""

    language: str
    extensions: tuple[str, ...]

    def supports_path(self, rel_path: str) -> bool:
        """Return True when this parser handles rel_path by file extension."""
        suffix = Path(rel_path).suffix.lower()
        return suffix in self.extensions

    @abc.abstractmethod
    def parse(
        self, source_text: str, *, rel_path: str = "<string>"
    ) -> list[ParsedComponent]:
        """Parse source_text and return extracted components in source order."""

    def resolve(
        self,
        source_text: str,
        symbol: str,
        *,
        component_kind: str | None = None,
        rel_path: str = "<string>",
    ) -> ParsedComponent:
        """Resolve one component by full symbol name and optional kind."""
        norm_symbol = symbol.strip()
        if not norm_symbol:
            raise ComponentNotFoundError(
                f"{rel_path}: component symbol must not be empty",
                path=rel_path,
                symbol=symbol,
                component_kind=component_kind,
            )
        if component_kind is not None and component_kind not in COMPONENT_KINDS:
            raise ComponentParseError(
                f"{rel_path}: unknown component_kind '{component_kind}'",
                path=rel_path,
                symbol=norm_symbol,
                component_kind=component_kind,
            )

        components = self.parse(source_text, rel_path=rel_path)
        matches = [c for c in components if c.symbol == norm_symbol]
        if component_kind is not None:
            matches = [c for c in matches if c.kind == component_kind]

        if not matches:
            kind_desc = f" ({component_kind})" if component_kind else ""
            raise ComponentNotFoundError(
                f"{rel_path}: component '{norm_symbol}'{kind_desc} not found",
                path=rel_path,
                symbol=norm_symbol,
                component_kind=component_kind,
            )
        if len(matches) > 1:
            locs = ", ".join(
                f"{m.kind}@L{m.start_line}-L{m.end_line}" for m in matches
            )
            raise AmbiguousComponentError(
                f"{rel_path}: component '{norm_symbol}' is ambiguous "
                f"({len(matches)} matches: {locs})",
                path=rel_path,
                symbol=norm_symbol,
                component_kind=component_kind,
                matches=tuple(matches),
            )
        return matches[0]


class ParserRegistry:
    """Registry mapping file paths and languages to ComponentParser objects."""

    def __init__(self) -> None:
        self._parsers: list[ComponentParser] = []

    def register(self, parser: ComponentParser) -> None:
        """Register parser, replacing any previous entry for its language."""
        self._parsers = [
            existing
            for existing in self._parsers
            if existing.language != parser.language
        ]
        self._parsers.append(parser)

    def get_for_path(self, rel_path: str) -> ComponentParser | None:
        """Return the registered parser supporting rel_path, or None."""
        for parser in self._parsers:
            if parser.supports_path(rel_path):
                return parser
        return None

    def get_by_language(self, language: str) -> ComponentParser | None:
        """Return the registered parser for language, or None."""
        for parser in self._parsers:
            if parser.language == language:
                return parser
        return None

    def supported_extensions(self) -> tuple[str, ...]:
        """Return all file extensions supported by registered parsers."""
        exts: list[str] = []
        for parser in self._parsers:
            for ext in parser.extensions:
                if ext not in exts:
                    exts.append(ext)
        return tuple(exts)


DEFAULT_PARSER_REGISTRY = ParserRegistry()


def register_parser(parser: ComponentParser) -> None:
    """Register parser on the module-level default parser registry."""
    DEFAULT_PARSER_REGISTRY.register(parser)


def get_parser_for_path(rel_path: str) -> ComponentParser | None:
    """Return the default registered parser for rel_path, or None."""
    return DEFAULT_PARSER_REGISTRY.get_for_path(rel_path)
