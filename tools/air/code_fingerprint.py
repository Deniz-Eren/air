##
# @file     code_fingerprint.py
# @brief    Deterministic YAML and source-code symbol/line/file SHA-256 hashing
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Compute deterministic fingerprints for AIR items and cited source code."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from component_parser import (
    DEFAULT_PARSER_REGISTRY,
    AmbiguousComponentError,
    ComponentNotFoundError,
    ComponentParseError,
    ComponentParser,
    ComponentSyntaxError,
    ParsedComponent,
    ParserRegistry,
    compute_component_sha256,
    get_parser_for_path,
    register_parser,
)
from python_ast_parser import PythonAstParser

register_parser(PythonAstParser())

__all__ = [
    "DEFAULT_PARSER_REGISTRY",
    "AmbiguousComponentError",
    "ComponentNotFoundError",
    "ComponentParseError",
    "ComponentParser",
    "ComponentSyntaxError",
    "ParsedComponent",
    "ParserRegistry",
    "PythonAstParser",
    "compute_annotation_sha256",
    "compute_component_sha256",
    "compute_decision_sha256",
    "compute_review_body_sha256",
    "compute_source_fingerprint",
    "compute_walkthrough_sha256",
    "get_git_user_identity",
    "get_parser_for_path",
    "parse_source_components",
    "read_git_blob",
    "register_parser",
    "resolve_source_component",
    "stamp_review_hashes",
]


def get_git_user_identity(repo_root: Path) -> dict[str, str] | None:
    """Return current Git user name and email for pre-filling AIR reviews."""
    try:
        name = subprocess.check_output(
            ["git", "-C", str(repo_root), "config", "user.name"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        email = subprocess.check_output(
            ["git", "-C", str(repo_root), "config", "user.email"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    if not name or not email:
        return None
    return {"name": name, "email": email}


def _sha256_json(payload: Any) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _sha256_text(text: str) -> str:
    norm = text.replace("\r\n", "\n")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _norm_source_entries(
    entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        item = copy.deepcopy(entry)
        item["content_sha256"] = entry.get("content_sha256")
        normalized.append(item)
    return normalized


def compute_decision_sha256(decision: dict[str, Any]) -> str:
    """Hash the reviewed technical specification and outcome of one decision."""
    hd = decision.get("human_decision") or {}
    raw_custom = hd.get("custom_solution")
    norm_custom = (
        raw_custom.strip()
        if isinstance(raw_custom, str) and raw_custom.strip()
        else None
    )
    payload = {
        "id": decision.get("id"),
        "domain": decision.get("domain"),
        "section": decision.get("section"),
        "title": decision.get("title"),
        "question": decision.get("question"),
        "context": decision.get("context"),
        "why_it_matters": decision.get("why_it_matters"),
        "current_implementation": decision.get("current_implementation"),
        "evidence": _norm_source_entries(decision.get("evidence", [])),
        "documented_intention": decision.get("documented_intention"),
        "inferred_rationale": decision.get("inferred_rationale"),
        "confidence": decision.get("confidence"),
        "options": decision.get("options", []),
        "recommendation": decision.get("recommendation"),
        "consequences": decision.get("consequences"),
        "diagrams": decision.get("diagrams", []),
        "architecture_comparison": decision.get("architecture_comparison"),
        "relationships": decision.get("relationships"),
        "artifact_scope": decision.get("artifact_scope"),
        "extensions": decision.get("extensions"),
        "human_decision": {
            "disposition": hd.get("disposition"),
            "selected_option_id": hd.get("selected_option_id"),
            "custom_solution": norm_custom,
            "additional_requirements": hd.get("additional_requirements", []),
        },
    }
    return _sha256_json(payload)


def compute_annotation_sha256(annotation: dict[str, Any]) -> str:
    """Hash the reviewed technical content of one code annotation."""
    payload: dict[str, Any] = {
        "path": annotation.get("path"),
        "symbol": annotation.get("symbol"),
        "lines": annotation.get("lines"),
        "code": annotation.get("code"),
        "explanation": annotation.get("explanation"),
        "observations": annotation.get("observations", []),
        "alternatives": annotation.get("alternatives", []),
        "related_decision_id": annotation.get("related_decision_id"),
        "content_sha256": annotation.get("content_sha256"),
    }
    if annotation.get("component_kind") is not None:
        payload["component_kind"] = annotation["component_kind"]
    return _sha256_json(payload)


def compute_walkthrough_sha256(walkthrough: dict[str, Any]) -> str:
    """Hash the reviewed technical content of one code walkthrough."""
    payload = {
        "id": walkthrough.get("id"),
        "title": walkthrough.get("title"),
        "mode": walkthrough.get("mode"),
        "expansion_request_id": walkthrough.get("expansion_request_id"),
        "summary": walkthrough.get("summary"),
        "targets": _norm_source_entries(walkthrough.get("targets", [])),
        "related_decisions": walkthrough.get("related_decisions", []),
        "diagrams": walkthrough.get("diagrams", []),
        "options": walkthrough.get("options", []),
        "annotations": [
            compute_annotation_sha256(ann)
            for ann in walkthrough.get("annotations", [])
        ],
    }
    return _sha256_json(payload)


def compute_review_body_sha256(data: dict[str, Any]) -> str:
    """Hash review-level non-approval content for approved-review checks."""
    rev = data.get("review") or {}
    payload = {
        "schema_version": data.get("schema_version"),
        "review_id": rev.get("id"),
        "review_version": rev.get("version"),
        "project": data.get("project"),
        "domains": data.get("domains", []),
        "decisions": [
            {
                "id": d.get("id"),
                "hash": compute_decision_sha256(d),
                "approval_status": (d.get("lifecycle") or {}).get(
                    "approval_status"
                ),
            }
            for d in data.get("decisions", [])
            if isinstance(d, dict)
        ],
        "code_walkthroughs": [
            {
                "id": cw.get("id"),
                "hash": compute_walkthrough_sha256(cw),
                "approval_status": (cw.get("lifecycle") or {}).get(
                    "approval_status"
                ),
            }
            for cw in data.get("code_walkthroughs", [])
            if isinstance(cw, dict)
        ],
        "uncertainty_register": data.get("uncertainty_register", []),
        "review_evolution": data.get("review_evolution"),
        "version_history": data.get("version_history", []),
        "refactoring_handover": data.get("refactoring_handover"),
        "extensions": data.get("extensions"),
    }
    return _sha256_json(payload)


def _extract_line_slice(text: str, lines_spec: str) -> str | None:
    parts = lines_spec.strip().split("-")
    try:
        start = int(parts[0])
        end = int(parts[1]) if len(parts) == 2 else start
    except ValueError:
        return None
    if start < 1 or end < start:
        return None
    all_lines = text.replace("\r\n", "\n").splitlines()
    if start > len(all_lines):
        return None
    return "\n".join(all_lines[start - 1 : min(end, len(all_lines))])


def _read_source_text(
    repo_root: Path, rel_path: str, source_text: str | None
) -> str | None:
    if source_text is not None:
        return source_text
    full_path = repo_root / rel_path
    if not full_path.is_file():
        return None
    return full_path.read_text(encoding="utf-8", errors="replace")


def parse_source_components(
    repo_root: Path,
    rel_path: str,
    *,
    source_text: str | None = None,
) -> list[ParsedComponent] | None:
    """Parse all components in rel_path with its registered parser, if any."""
    parser = get_parser_for_path(rel_path)
    if parser is None:
        return None
    text = _read_source_text(repo_root, rel_path, source_text)
    if text is None:
        return None
    return parser.parse(text, rel_path=rel_path)


def resolve_source_component(
    repo_root: Path,
    rel_path: str,
    symbol: str,
    *,
    component_kind: str | None = None,
    source_text: str | None = None,
) -> ParsedComponent | None:
    """Resolve one component with the registered parser for rel_path."""
    parser = get_parser_for_path(rel_path)
    if parser is None:
        return None
    text = _read_source_text(repo_root, rel_path, source_text)
    if text is None:
        return None
    return parser.resolve(
        text, symbol, component_kind=component_kind, rel_path=rel_path
    )


def _extract_brace_symbol(text: str, symbol: str) -> str | None:
    """Locate a C/C++/JS/Rust/Go/Java symbol block by matching braces."""
    lines = text.replace("\r\n", "\n").splitlines()
    norm = symbol.strip()
    leaf = re.split(r"::|\.", norm)[-1]
    if not leaf:
        return None
    esc_full = re.escape(norm)
    esc_leaf = re.escape(leaf)
    patterns = [
        re.compile(rf"(?:^|[\s:*&]){esc_full}\s*(?:\([^;]*\)|[:{{])"),
    ]
    if esc_leaf != esc_full:
        patterns.append(
            re.compile(rf"(?:^|[\s:*&]){esc_leaf}\s*(?:\([^;]*\)|[:{{])")
        )
    start_idx: int | None = None
    for def_re in patterns:
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith(("//", "#", "/*", "*")):
                continue
            if def_re.search(line) and not stripped.endswith(";"):
                start_idx = idx
                break
        if start_idx is not None:
            break
    if start_idx is None:
        return None

    depth = 0
    seen_open = False
    end_idx = start_idx
    for idx in range(start_idx, len(lines)):
        for ch in lines[idx]:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
        end_idx = idx
        if seen_open and depth <= 0:
            break
    if not seen_open:
        return None
    return "\n".join(lines[start_idx : end_idx + 1])


def read_git_blob(repo_root: Path, spec: str) -> str | None:
    """Read a UTF-8 file from Git (for example ':path' or 'HEAD:path')."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", spec],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def compute_source_fingerprint(
    repo_root: Path,
    rel_path: str,
    *,
    lines: str | None = None,
    symbol: str | None = None,
    component_kind: str | None = None,
    source_text: str | None = None,
    strict_components: bool = False,
) -> str | None:
    """Hash parsed component, symbol, line range, or file for a source path."""
    text = _read_source_text(repo_root, rel_path, source_text)
    if text is None:
        return None

    if symbol and symbol.strip():
        parser = get_parser_for_path(rel_path)
        if parser is not None:
            try:
                component = parser.resolve(
                    text,
                    symbol,
                    component_kind=component_kind,
                    rel_path=rel_path,
                )
            except ComponentParseError:
                if strict_components:
                    raise
                return None
            return component.sha256

        snippet = _extract_brace_symbol(text, symbol)
        if snippet is not None:
            return _sha256_text(snippet)

    if lines and lines.strip():
        sliced = _extract_line_slice(text, lines)
        if sliced is not None:
            return _sha256_text(sliced)

    return _sha256_text(text)


def stamp_review_hashes(
    data: dict[str, Any], repo_root: Path, *, use_index: bool = False
) -> None:
    """Populate source content_sha256 and approval item_sha256 in place."""

    def _source_hash(
        rel_path: str,
        lines: str | None,
        symbol: str | None,
        component_kind: str | None = None,
    ) -> str | None:
        text = read_git_blob(repo_root, f":{rel_path}") if use_index else None
        return compute_source_fingerprint(
            repo_root,
            rel_path,
            lines=lines,
            symbol=symbol,
            component_kind=component_kind,
            source_text=text,
        )

    for dec in data.get("decisions", []):
        for ev in dec.get("evidence", []):
            digest = _source_hash(
                ev["path"],
                ev.get("lines"),
                ev.get("symbol"),
                ev.get("component_kind"),
            )
            if digest is not None:
                ev["content_sha256"] = digest
        dec_hash = compute_decision_sha256(dec)
        for app in dec["human_decision"].get("approvals", []):
            if app.get("status") == "approved":
                app["item_sha256"] = dec_hash

    for cw in data.get("code_walkthroughs", []):
        for target in cw.get("targets", []):
            digest = _source_hash(
                target["path"],
                target.get("lines"),
                target.get("symbol"),
                target.get("kind"),
            )
            if digest is not None:
                target["content_sha256"] = digest
        for ann in cw.get("annotations", []):
            digest = _source_hash(
                ann["path"],
                ann.get("lines"),
                ann.get("symbol"),
                ann.get("component_kind"),
            )
            if digest is not None:
                ann["content_sha256"] = digest
            ann_hash = compute_annotation_sha256(ann)
            for app in ann.get("approvals", []):
                if app.get("status") == "approved":
                    app["item_sha256"] = ann_hash
        cw_hash = compute_walkthrough_sha256(cw)
        for app in cw.get("approvals", []):
            if app.get("status") == "approved":
                app["item_sha256"] = cw_hash
