##
# @file     code_fingerprint.py
# @brief    Deterministic YAML and source-code component/file SHA-256 hashing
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
import subprocess
import sys
from pathlib import Path
from typing import Any

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from c_cpp_treesitter_parser import CppTreeSitterParser, CTreeSitterParser
from component_parser import (
    COMPONENT_KINDS,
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
register_parser(CTreeSitterParser())
register_parser(CppTreeSitterParser())

__all__ = [
    "DEFAULT_PARSER_REGISTRY",
    "AmbiguousComponentError",
    "CTreeSitterParser",
    "ComponentNotFoundError",
    "ComponentParseError",
    "ComponentParser",
    "ComponentSyntaxError",
    "CppTreeSitterParser",
    "ParsedComponent",
    "ParserRegistry",
    "PythonAstParser",
    "compute_annotation_sha256",
    "compute_component_sha256",
    "compute_decision_sha256",
    "compute_raaml_analysis_sha256",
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


def compute_raaml_analysis_sha256(analysis: dict[str, Any]) -> str:
    """Hash the reviewed technical content of one RAAML analysis record."""
    norm_links: list[dict[str, Any]] = []
    for elink in analysis.get("element_links", []):
        if not isinstance(elink, dict):
            continue
        item = copy.deepcopy(elink)
        if isinstance(item.get("code_target"), dict):
            item["code_target"]["content_sha256"] = elink["code_target"].get(
                "content_sha256"
            )
        norm_links.append(item)
    payload = {
        "id": analysis.get("id"),
        "title": analysis.get("title"),
        "analysis_type": analysis.get("analysis_type"),
        "yaml_path": analysis.get("yaml_path"),
        "yaml_sha256": analysis.get("yaml_sha256"),
        "transfer_yaml_paths": analysis.get("transfer_yaml_paths", []),
        "expansion_request_id": analysis.get("expansion_request_id"),
        "summary": analysis.get("summary"),
        "unwanted_event": analysis.get("unwanted_event"),
        "component_name": analysis.get("component_name"),
        "controls_assessed": analysis.get("controls_assessed", []),
        "targets": _norm_source_entries(analysis.get("targets", [])),
        "related_decisions": analysis.get("related_decisions", []),
        "element_links": norm_links,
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
        "raaml_analyses": [
            {
                "id": ra.get("id"),
                "hash": compute_raaml_analysis_sha256(ra),
                "approval_status": (ra.get("lifecycle") or {}).get(
                    "approval_status"
                ),
            }
            for ra in data.get("raaml_analyses", [])
            if isinstance(ra, dict)
        ],
        "uncertainty_register": data.get("uncertainty_register", []),
        "review_evolution": data.get("review_evolution"),
        "version_history": data.get("version_history", []),
        "refactoring_handover": data.get("refactoring_handover"),
        "extensions": data.get("extensions"),
    }
    return _sha256_json(payload)


_FULL_FILE_KINDS: frozenset[str] = frozenset({"file", "module"})


def _with_item_context(
    exc: ComponentParseError, item_label: str
) -> ComponentParseError:
    msg = f"{item_label}: {exc}"
    if isinstance(exc, AmbiguousComponentError):
        return AmbiguousComponentError(
            msg,
            path=exc.path,
            symbol=exc.symbol,
            component_kind=exc.component_kind,
            matches=exc.matches,
        )
    if isinstance(exc, ComponentNotFoundError):
        return ComponentNotFoundError(
            msg,
            path=exc.path,
            symbol=exc.symbol,
            component_kind=exc.component_kind,
        )
    if isinstance(exc, ComponentSyntaxError):
        return ComponentSyntaxError(
            msg,
            path=exc.path,
            lineno=exc.lineno,
        )
    return ComponentParseError(
        msg,
        path=exc.path,
        symbol=exc.symbol,
        component_kind=exc.component_kind,
    )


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
    """Hash a parsed Python/C/C++ component or full file for a source path."""
    del lines  # lines is a 1-based display range only (ADR_0011).
    text = _read_source_text(repo_root, rel_path, source_text)
    if text is None:
        return None

    parser = get_parser_for_path(rel_path)
    if parser is not None:
        if component_kind is not None and component_kind not in COMPONENT_KINDS:
            err = ComponentParseError(
                f"{rel_path}: unknown component_kind '{component_kind}'",
                path=rel_path,
                symbol=symbol,
                component_kind=component_kind,
            )
            if strict_components:
                raise err
            return None
        if component_kind in _FULL_FILE_KINDS:
            return _sha256_text(text)
        if symbol is not None:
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
        if component_kind is not None:
            err = ComponentNotFoundError(
                f"{rel_path}: component symbol is missing for "
                f"component_kind '{component_kind}'",
                path=rel_path,
                symbol=symbol,
                component_kind=component_kind,
            )
            if strict_components:
                raise err
            return None

    return _sha256_text(text)


def stamp_review_hashes(
    data: dict[str, Any],
    repo_root: Path,
    *,
    use_index: bool = False,
    strict_components: bool = True,
) -> None:
    """Populate source content_sha256 and approval item_sha256 in place."""

    def _source_hash(
        rel_path: str,
        lines: str | None,
        symbol: str | None,
        component_kind: str | None = None,
        *,
        item_label: str = "",
    ) -> str | None:
        text = read_git_blob(repo_root, f":{rel_path}") if use_index else None
        try:
            return compute_source_fingerprint(
                repo_root,
                rel_path,
                lines=lines,
                symbol=symbol,
                component_kind=component_kind,
                source_text=text,
                strict_components=strict_components,
            )
        except ComponentParseError as exc:
            if item_label:
                raise _with_item_context(exc, item_label) from exc
            raise

    for dec in data.get("decisions", []):
        if (dec.get("lifecycle") or {}).get("review_status") == "superseded":
            continue
        did = dec.get("id", "<decision>")
        for idx, ev in enumerate(dec.get("evidence", [])):
            digest = _source_hash(
                ev["path"],
                ev.get("lines"),
                ev.get("symbol"),
                ev.get("component_kind"),
                item_label=f"{did} evidence[{idx}]",
            )
            if digest is not None:
                ev["content_sha256"] = digest
        dec_hash = compute_decision_sha256(dec)
        for app in dec["human_decision"].get("approvals", []):
            if app.get("status") == "approved":
                app["item_sha256"] = dec_hash

    for cw in data.get("code_walkthroughs", []):
        cw_lc = cw.get("lifecycle") or {}
        if (
            cw_lc.get("review_status") == "superseded"
            or cw_lc.get("approval_status") == "superseded"
        ):
            continue
        cwid = cw.get("id", "<walkthrough>")
        for idx, target in enumerate(cw.get("targets", [])):
            digest = _source_hash(
                target["path"],
                target.get("lines"),
                target.get("symbol"),
                target.get("kind"),
                item_label=f"{cwid} targets[{idx}]",
            )
            if digest is not None:
                target["content_sha256"] = digest
        for idx, ann in enumerate(cw.get("annotations", [])):
            aid = ann.get("id") or f"annotations[{idx}]"
            digest = _source_hash(
                ann["path"],
                ann.get("lines"),
                ann.get("symbol"),
                ann.get("component_kind"),
                item_label=f"{cwid} {aid}",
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
