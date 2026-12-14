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

import ast
import copy
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any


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
    payload = {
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


def _extract_python_symbol(text: str, symbol: str) -> str | None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    parts = [p for p in re.split(r"::|\.", symbol.strip()) if p]
    if not parts:
        return None

    lines = text.replace("\r\n", "\n").splitlines()

    def _find_in_body(
        body: list[ast.stmt], target_parts: list[str]
    ) -> ast.AST | None:
        head, *tail = target_parts
        for node in body:
            if (
                isinstance(
                    node,
                    (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                )
                and node.name == head
            ):
                if not tail:
                    return node
                if isinstance(node, ast.ClassDef):
                    found = _find_in_body(node.body, tail)
                    if found is not None:
                        return found
        return None

    node = _find_in_body(tree.body, parts)
    if node is None and len(parts) == 1:
        # Fallback: search methods inside top-level classes
        for top in tree.body:
            if isinstance(top, ast.ClassDef):
                node = _find_in_body(top.body, parts)
                if node is not None:
                    break
    if node is None:
        return None
    node_start = getattr(node, "lineno", None)
    end = getattr(node, "end_lineno", None)
    if node_start is None or end is None:
        return None
    deco_lines = [
        d.lineno
        for d in getattr(node, "decorator_list", [])
        if getattr(d, "lineno", None) is not None
    ]
    start = min([node_start, *deco_lines])
    return "\n".join(lines[start - 1 : end])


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
    source_text: str | None = None,
) -> str | None:
    """Hash exact symbol, line range, or whole file for a cited source path."""
    if source_text is None:
        full_path = repo_root / rel_path
        if not full_path.is_file():
            return None
        source_text = full_path.read_text(encoding="utf-8", errors="replace")

    if symbol and symbol.strip():
        snippet: str | None = None
        if rel_path.endswith(".py"):
            snippet = _extract_python_symbol(source_text, symbol)
        else:
            snippet = _extract_brace_symbol(source_text, symbol)
        if snippet is not None:
            return _sha256_text(snippet)

    if lines and lines.strip():
        sliced = _extract_line_slice(source_text, lines)
        if sliced is not None:
            return _sha256_text(sliced)

    return _sha256_text(source_text)


def stamp_review_hashes(
    data: dict[str, Any], repo_root: Path, *, use_index: bool = False
) -> None:
    """Populate source content_sha256 and approval item_sha256 in place."""

    def _source_hash(
        rel_path: str, lines: str | None, symbol: str | None
    ) -> str | None:
        text = read_git_blob(repo_root, f":{rel_path}") if use_index else None
        return compute_source_fingerprint(
            repo_root,
            rel_path,
            lines=lines,
            symbol=symbol,
            source_text=text,
        )

    for dec in data.get("decisions", []):
        for ev in dec.get("evidence", []):
            digest = _source_hash(ev["path"], ev.get("lines"), ev.get("symbol"))
            if digest is not None:
                ev["content_sha256"] = digest
        dec_hash = compute_decision_sha256(dec)
        for app in dec["human_decision"].get("approvals", []):
            if app.get("status") == "approved":
                app["item_sha256"] = dec_hash

    for cw in data.get("code_walkthroughs", []):
        for target in cw.get("targets", []):
            digest = _source_hash(
                target["path"], target.get("lines"), target.get("symbol")
            )
            if digest is not None:
                target["content_sha256"] = digest
        for ann in cw.get("annotations", []):
            digest = _source_hash(
                ann["path"], ann.get("lines"), ann.get("symbol")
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
