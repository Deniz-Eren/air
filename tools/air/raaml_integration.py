#!/usr/bin/env python3
##
# @file     raaml_integration.py
# @brief    Validate and render RAAML FTA and FMEA YAML with element links
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Connect AIR to the raaml skill for FTA/FMEA validation and HTML output."""

# need:: COMP_APP_0002
# need:: ARC_APP_0001
# need:: ICD_APP_0001

from __future__ import annotations

import argparse
import html
import importlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import urllib.parse
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
RAAML_INDEX_TEMPLATE = (
    REPO_ROOT / "assets" / "templates" / "validation-raaml-index.md"
)
RAAML_YAML_DIR = "docs/70-validation/raaml"
RAAML_HTML_SUBDIR = "raaml"
SUPPORTED_RAAML_FORMATS = {"fta": "fta-1.0", "fmea": "fmea-1.0"}

_SCRIPT_DIR = REPO_ROOT / "scripts"
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from validate_review import (
    ValidationFinding,
    _check_line_range,
    _check_raaml_repo_file,
    _check_raaml_yaml_path,
    _check_repo_target,
    _check_symbol_field,
)

_RAAML_LINK_CSS = (
    "  .air-raaml-link { color: #1d4ed8; text-decoration: underline;\n"
    "    text-underline-offset: 2px; }\n"
    "  .air-raaml-link:hover { color: #1e3a8a; }\n"
    "  .badge-link { background: #eff6ff; border-color: #93c5fd;\n"
    "    color: #1d4ed8; text-decoration: none; }\n"
    "  .badge-link:hover { background: #dbeafe; }\n"
    "  .air-standalone-nav { margin: 0 0 16px 0; padding: 8px 12px;\n"
    "    border: 1px solid #d1d5db; border-radius: 6px; background: #f9fafb;\n"
    "    font-size: 13px; display: flex; justify-content: space-between;\n"
    "    align-items: center; gap: 12px; flex-wrap: wrap; }\n"
    "  .air-raaml-note { margin: 16px 0 0 0; font-size: 12px;\n"
    "    color: #4b5563; }\n"
)

_STYLE_RE = re.compile(r"<style>(.*?)</style>", re.DOTALL)
_BODY_OPEN_RE = re.compile(r"<body\b[^>]*>")
_MARKER_ID_RE = re.compile(r"id=(['\"])arrowhead\1")
_MARKER_URL_RE = re.compile(r"url\(#arrowhead\)")
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")
_SOURCE_P_RE = re.compile(r"<p><strong>Source:</strong>\s*.*?</p>", re.DOTALL)
_LABEL_OPEN_RE = re.compile(
    r"<div class='(?P<cls>node-box(?: fmea-card)?|gate-label|transfer-label)'"
    r"\s+title='(?P<title>[^']*)'(?P<rest>[^>]*)>"
)
_DIV_TOKEN_RE = re.compile(r"<div\b[^>]*>|</div>")
_NODE_DESC_RE = re.compile(r"(<div class='node-desc'>)(.*?)(</div>)", re.DOTALL)
_NODE_TITLE_RE = re.compile(
    r"(<(?:div|span) class='node-title'>)(.*?)(</(?:div|span)>)", re.DOTALL
)
_NODE_BADGES_RE = re.compile(
    r"(<div class='node-badges'>)(.*?)(</div>)", re.DOTALL
)
_ANCHOR_SPLIT_RE = re.compile(r"(<a\b[^>]*>.*?</a>)", re.DOTALL)
_TAG_SPLIT_RE = re.compile(r"(<[^>]+>)")


class RaamlIntegrationError(RuntimeError):
    """Base error raised by RAAML validation, rendering, or link checks."""


class RaamlUnavailableError(RaamlIntegrationError):
    """Raised when the raaml skill package or CLI cannot be found."""


class RaamlValidationError(RaamlIntegrationError):
    """Raised when a RAAML YAML file or transfer subtree fails validation."""


class RaamlLinkError(RaamlIntegrationError):
    """Raised when an element_links[] entry points to a missing target."""


@dataclass(frozen=True)
class RaamlBackend:
    """Resolved raaml execution backend (in-process Python module or CLI)."""

    mode: str  # "python" or "cli"
    cli_path: Path | None = None
    validator_mod: Any = None
    diagram_mod: Any = None


@dataclass(frozen=True)
class RaamlValidationResult:
    """Summary returned after validating a RAAML YAML file and subtrees."""

    yaml_path: str
    raaml_format: str
    analysis_type: str
    element_ids: tuple[str, ...]
    transfer_in_paths: tuple[str, ...]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RaamlRenderResult:
    """Offline HTML fragments and standalone document for one RAAML record."""

    analysis_id: str
    analysis_type: str
    yaml_path: str
    standalone_rel_path: str
    standalone_html: str
    embedded_style: str
    embedded_diagram_html: str
    embedded_legend_html: str
    embedded_info_html: str
    metadata: dict[str, Any] = field(default_factory=dict)
    transfer_standalone_paths: dict[str, str] = field(default_factory=dict)
    transfer_standalone_html: dict[str, str] = field(default_factory=dict)


def _sanitize_home_path(text: str) -> str:
    """Replace any occurrence of the absolute $HOME path with '~'."""
    home_str = str(Path.home().resolve(strict=False))
    if home_str and home_str in text:
        return text.replace(home_str, "~")
    return text


def format_display_path(path: Path, repo_root: Path | None = None) -> str:
    """Format a path relative to repo_root or '~' without $HOME exposure."""
    resolved = path.resolve(strict=False)
    if repo_root is not None:
        base = repo_root.resolve(strict=False)
        try:
            rel = resolved.relative_to(base)
            return "." if not rel.parts else rel.as_posix()
        except ValueError:
            pass
    home = Path.home().resolve(strict=False)
    try:
        rel_home = resolved.relative_to(home)
        return "~" if not rel_home.parts else f"~/{rel_home.as_posix()}"
    except ValueError:
        return resolved.as_posix()


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def discover_raaml_backend(
    raaml_bin: Path | str | None = None,
    *,
    allow_python_import: bool = True,
    search_skill_dirs: bool = True,
) -> RaamlBackend:
    """Locate the raaml Python package or CLI without hardcoded $HOME paths."""
    if raaml_bin is not None:
        explicit = Path(raaml_bin).expanduser()
        if _is_executable_file(explicit):
            return RaamlBackend(mode="cli", cli_path=explicit)
        raise RaamlUnavailableError(
            f"Specified raaml executable is missing or not executable: "
            f"{format_display_path(explicit)}."
        )

    env_bin = os.environ.get("RAAML_BIN", "").strip()
    if env_bin:
        cand = Path(env_bin).expanduser()
        if _is_executable_file(cand):
            return RaamlBackend(mode="cli", cli_path=cand)
        raise RaamlUnavailableError(
            f"RAAML_BIN does not point to an executable file: "
            f"{format_display_path(cand)}."
        )

    if allow_python_import:
        try:
            val_mod = importlib.import_module("raaml.validator")
            diag_mod = importlib.import_module("raaml.diagram")
            if hasattr(val_mod, "validate_file") and hasattr(
                diag_mod, "render_analysis"
            ):
                return RaamlBackend(
                    mode="python",
                    validator_mod=val_mod,
                    diagram_mod=diag_mod,
                )
        except ImportError:
            pass

    path_hit = shutil.which("raaml")
    if path_hit:
        cand = Path(path_hit)
        if _is_executable_file(cand):
            return RaamlBackend(mode="cli", cli_path=cand)

    env_skill = os.environ.get("RAAML_SKILL", "").strip()
    if env_skill:
        skill_bin = Path(env_skill).expanduser() / ".venv" / "bin" / "raaml"
        if _is_executable_file(skill_bin):
            return RaamlBackend(mode="cli", cli_path=skill_bin)

    if search_skill_dirs:
        home = Path.home()
        candidates = (
            home / ".agents" / "skills" / "raaml" / ".venv" / "bin" / "raaml",
            home / ".gemini" / "skills" / "raaml" / ".venv" / "bin" / "raaml",
            REPO_ROOT.parent / "raaml" / ".venv" / "bin" / "raaml",
        )
        for cand in candidates:
            if _is_executable_file(cand):
                return RaamlBackend(mode="cli", cli_path=cand)

    raise RaamlUnavailableError(
        "The 'raaml' skill is not installed or not discoverable. Install "
        "raaml in the Python environment, put 'raaml' on PATH, or set "
        "RAAML_BIN or RAAML_SKILL."
    )


def ensure_raaml_validation_dir(repo_root: Path) -> Path:
    """Create <target>/docs/70-validation/raaml/ and index.md if absent."""
    try:
        root = repo_root.resolve(strict=True)
    except OSError as exc:
        raise FileNotFoundError(
            f"Target repository not found: {format_display_path(repo_root)}"
        ) from exc
    if not root.is_dir():
        raise FileNotFoundError(
            f"Target repository is not a directory: "
            f"{format_display_path(repo_root)}"
        )

    raaml_dir = root / RAAML_YAML_DIR
    try:
        resolved_dir = raaml_dir.resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        raise RaamlValidationError(
            f"Cannot resolve '{RAAML_YAML_DIR}/' in target repository: {exc}."
        ) from exc

    if not resolved_dir.is_relative_to(root):
        raise RaamlValidationError(
            f"Directory '{RAAML_YAML_DIR}/' resolves outside target repository."
        )
    if raaml_dir.exists() and not raaml_dir.is_dir():
        raise RaamlValidationError(
            f"Path '{RAAML_YAML_DIR}' exists and is not a directory."
        )

    raaml_dir.mkdir(parents=True, exist_ok=True)
    index_path = raaml_dir / "index.md"
    if index_path.is_symlink():
        raise RaamlValidationError(
            f"Path '{RAAML_YAML_DIR}/index.md' must not be a symbolic link."
        )
    try:
        resolved_index = index_path.resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        raise RaamlValidationError(
            f"Cannot resolve '{RAAML_YAML_DIR}/index.md': {exc}."
        ) from exc
    if not resolved_index.is_relative_to(resolved_dir):
        raise RaamlValidationError(
            f"Path '{RAAML_YAML_DIR}/index.md' resolves outside "
            f"'{RAAML_YAML_DIR}/'."
        )
    if not index_path.exists():
        if not RAAML_INDEX_TEMPLATE.is_file():
            raise FileNotFoundError(
                "Missing RAAML index template: "
                "assets/templates/validation-raaml-index.md"
            )
        shutil.copyfile(RAAML_INDEX_TEMPLATE, index_path)
    return raaml_dir


def _assert_valid_raaml_repo_path(yaml_rel_path: str, repo_root: Path) -> Path:
    findings: list[ValidationFinding] = []
    _check_raaml_yaml_path(yaml_rel_path, "yaml_path", findings)
    if not findings:
        _check_raaml_repo_file(yaml_rel_path, "yaml_path", repo_root, findings)
    if findings:
        msg = "; ".join(f"[{f.code}] {f.message}" for f in findings)
        raise RaamlValidationError(msg)
    return (repo_root / yaml_rel_path).resolve(strict=True)


def _run_raaml_validator(
    yaml_rel_path: str,
    repo_root: Path,
    backend: RaamlBackend,
) -> None:
    if backend.mode == "python" and backend.validator_mod is not None:
        abs_file = (repo_root / yaml_rel_path).resolve(strict=True)
        result = backend.validator_mod.validate_file(abs_file)
        if not getattr(result, "ok", False):
            raw_findings = getattr(result, "findings", None) or []
            details = (
                "; ".join(
                    f.render() if hasattr(f, "render") else str(f)
                    for f in raw_findings
                )
                or "validation failed"
            )
            raise RaamlValidationError(
                f"raaml validate failed for '{yaml_rel_path}': {details}"
            )
        return

    assert backend.cli_path is not None
    proc = subprocess.run(
        [str(backend.cli_path), "validate", yaml_rel_path],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or (
            f"exit code {proc.returncode}"
        )
        raise RaamlValidationError(
            f"raaml validate failed for '{yaml_rel_path}': {detail}"
        )


def _extract_raaml_metadata(
    data: dict[str, Any],
    yaml_rel_path: str,
) -> tuple[str, str, list[str], list[str], dict[str, Any]]:
    fmt = data.get("format")
    if fmt == "fta-1.0":
        tree = data.get("tree") or {}
        events = data.get("events") or {}
        gates = data.get("gates") or {}
        elem_ids: list[str] = list(events.keys()) + list(gates.keys())
        transfer_rel_paths: list[str] = []
        parent_posix = posixpath.dirname(yaml_rel_path)
        inhibit_gates: list[str] = []
        for gname, gate in gates.items():
            if not isinstance(gate, dict):
                continue
            if gate.get("kind") == "INHIBIT":
                inhibit_gates.append(gname)
            for inp in gate.get("inputs") or []:
                if isinstance(inp, dict) and isinstance(inp.get("tree"), str):
                    raw_ref = inp["tree"]
                    elem_ids.append(raw_ref)
                    joined = posixpath.normpath(
                        posixpath.join(parent_posix, raw_ref)
                    )
                    if joined not in transfer_rel_paths:
                        transfer_rel_paths.append(joined)
        if tree.get("transferOut") is True and isinstance(
            tree.get("name"), str
        ):
            elem_ids.append(tree["name"])
        top_name = tree.get("topEvent")
        top_desc = (
            (events.get(top_name) or {}).get("description")
            if isinstance(top_name, str)
            else None
        )
        meta: dict[str, Any] = {
            "name": tree.get("name"),
            "description": tree.get("description"),
            "top_event": top_name,
            "top_event_description": top_desc,
            "transfer_out": bool(tree.get("transferOut", False)),
            "event_count": len(events),
            "gate_count": len(gates),
            "inhibit_gates": inhibit_gates,
            "transfer_in_paths": list(transfer_rel_paths),
        }
        return fmt, "fta", elem_ids, transfer_rel_paths, meta

    if fmt == "fmea-1.0":
        item = data.get("item") or {}
        fm = data.get("failureMode") or {}
        causes = data.get("causes") or {}
        effects = data.get("effects") or {}
        rpn = data.get("rpn") or {}
        elem_ids = []
        if isinstance(item.get("name"), str):
            elem_ids.append(item["name"])
        elem_ids.append("failureMode")
        if isinstance(fm.get("kind"), str):
            elem_ids.append(fm["kind"])
        elem_ids.extend(causes.keys())
        elem_ids.extend(effects.keys())
        meta = {
            "item_name": item.get("name"),
            "item_id": item.get("id"),
            "description": item.get("description"),
            "failure_mode_kind": fm.get("kind"),
            "failure_mode_description": fm.get("description"),
            "detectability": fm.get("detectability"),
            "cause_count": len(causes),
            "effect_count": len(effects),
            "rpn": rpn.get("RPN"),
            "previous_rpn_values": list(rpn.get("previousRPNValues") or []),
        }
        return fmt, "fmea", elem_ids, [], meta

    raise RaamlValidationError(
        f"Unsupported RAAML format '{fmt}' in '{yaml_rel_path}'; expected "
        "'fta-1.0' or 'fmea-1.0'."
    )


def validate_raaml_file(
    yaml_rel_path: str,
    repo_root: Path,
    *,
    expected_type: str | None = None,
    backend: RaamlBackend | None = None,
    raaml_bin: Path | str | None = None,
    _visited: set[str] | None = None,
) -> RaamlValidationResult:
    """Validate a closed RAAML YAML file and all TransferIn subtrees."""
    root = repo_root.resolve(strict=True)
    resolved_file = _assert_valid_raaml_repo_path(yaml_rel_path, root)
    active_backend = backend or discover_raaml_backend(raaml_bin)

    visited = _visited if _visited is not None else set()
    if yaml_rel_path in visited:
        raise RaamlValidationError(
            f"Cyclic TransferIn reference detected at '{yaml_rel_path}'."
        )
    visited.add(yaml_rel_path)

    _run_raaml_validator(yaml_rel_path, root, active_backend)

    try:
        loaded = yaml.safe_load(resolved_file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RaamlValidationError(
            f"Failed to read RAAML YAML '{yaml_rel_path}': {exc}"
        ) from exc
    if not isinstance(loaded, dict):
        raise RaamlValidationError(
            f"RAAML YAML '{yaml_rel_path}' root must be a mapping."
        )

    fmt, atype, elem_ids, transfer_paths, meta = _extract_raaml_metadata(
        loaded, yaml_rel_path
    )
    if expected_type is not None:
        exp_fmt = SUPPORTED_RAAML_FORMATS.get(expected_type)
        if fmt != exp_fmt:
            raise RaamlValidationError(
                f"RAAML file '{yaml_rel_path}' has format '{fmt}', expected "
                f"'{exp_fmt}' for analysis_type '{expected_type}'."
            )

    all_transfers: list[str] = []
    for tpath in transfer_paths:
        if tpath not in all_transfers:
            all_transfers.append(tpath)
        sub_res = validate_raaml_file(
            tpath,
            root,
            expected_type="fta",
            backend=active_backend,
            _visited=visited,
        )
        if not sub_res.metadata.get("transfer_out"):
            raise RaamlValidationError(
                f"TransferIn target '{tpath}' must set tree.transferOut: true."
            )
        for nested in sub_res.transfer_in_paths:
            if nested not in all_transfers:
                all_transfers.append(nested)

    visited.remove(yaml_rel_path)
    return RaamlValidationResult(
        yaml_path=yaml_rel_path,
        raaml_format=fmt,
        analysis_type=atype,
        element_ids=tuple(dict.fromkeys(elem_ids)),
        transfer_in_paths=tuple(all_transfers),
        metadata=meta,
    )


def _run_raaml_diagram_html(
    yaml_rel_path: str,
    repo_root: Path,
    backend: RaamlBackend,
) -> str:
    if backend.mode == "python" and backend.diagram_mod is not None:
        abs_file = (repo_root / yaml_rel_path).resolve(strict=True)
        try:
            raw_html = str(
                backend.diagram_mod.render_analysis(
                    abs_file, output_format="html"
                )
            )
        except (ValueError, OSError) as exc:
            raise RaamlValidationError(
                f"raaml diagram failed for '{yaml_rel_path}': {exc}"
            ) from exc
    else:
        assert backend.cli_path is not None
        proc = subprocess.run(
            [
                str(backend.cli_path),
                "diagram",
                yaml_rel_path,
                "--format",
                "html",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or (
                f"exit code {proc.returncode}"
            )
            raise RaamlValidationError(
                f"raaml diagram failed for '{yaml_rel_path}': {detail}"
            )
        raw_html = proc.stdout

    safe_source = html.escape(yaml_rel_path, quote=True)
    return _SOURCE_P_RE.sub(
        f"<p><strong>Source:</strong> {safe_source}</p>",
        raw_html,
        count=1,
    )


def standalone_rel_path_for_yaml(yaml_rel_path: str) -> str:
    """Map docs/70-validation/raaml/<sub/file.yaml> to raaml/<sub/file.html>."""
    findings: list[ValidationFinding] = []
    _check_raaml_yaml_path(yaml_rel_path, "yaml_path", findings)
    if findings:
        msg = "; ".join(f"[{f.code}] {f.message}" for f in findings)
        raise RaamlValidationError(msg)
    prefix = f"{RAAML_YAML_DIR}/"
    rel = yaml_rel_path[len(prefix) :]
    stem_path = str(Path(rel).with_suffix(".html").as_posix())
    return f"{RAAML_HTML_SUBDIR}/{stem_path}"


def _scope_svg_marker_ids(diagram_html: str, analysis_id: str) -> str:
    """Scope SVG arrowhead marker IDs per analysis for multi-diagram pages."""
    safe_suffix = _SAFE_ID_RE.sub("-", analysis_id).strip("-") or "diagram"
    scoped_id = f"raaml-arrowhead-{safe_suffix}"
    scoped = _MARKER_ID_RE.sub(
        lambda m: f"id={m.group(1)}{scoped_id}{m.group(1)}", diagram_html
    )
    return _MARKER_URL_RE.sub(f"url(#{scoped_id})", scoped)


def _extract_balanced_div(html_text: str, start_idx: int) -> tuple[int, int]:
    """Return (start_idx, end_idx) for the balanced <div> starting at start."""
    depth = 0
    for match in _DIV_TOKEN_RE.finditer(html_text, start_idx):
        tok = match.group(0)
        if tok == "</div>":
            depth -= 1
            if depth == 0:
                return start_idx, match.end()
        else:
            depth += 1
    raise RaamlIntegrationError("Malformed HTML: unbalanced <div> block.")


def _extract_section_div(html_text: str, class_name: str) -> str:
    marker = f"<div class='{class_name}'>"
    idx = html_text.find(marker)
    if idx < 0:
        raise RaamlIntegrationError(
            f"Rendered RAAML HTML is missing expected '{marker}' section."
        )
    start, end = _extract_balanced_div(html_text, idx)
    return html_text[start:end]


def _scope_css_for_embed(raw_css: str) -> str:
    """Scope raaml standalone CSS under .raaml-embed without global leaks."""
    scoped_lines: list[str] = []
    combined = f"{raw_css}\n{_RAAML_LINK_CSS}"
    for block in combined.split("}"):
        if "{" not in block:
            continue
        sel_part, body = block.split("{", 1)
        body_clean = body.strip()
        if not body_clean:
            continue
        selectors: list[str] = []
        for raw_sel in sel_part.split(","):
            sel = raw_sel.strip()
            if not sel or sel in {"*", "body"}:
                continue
            selectors.append(f".raaml-embed {sel}")
        if selectors:
            scoped_lines.append(f"{', '.join(selectors)} {{ {body_clean} }}")
    return "\n".join(scoped_lines)


def _validate_element_links(
    element_links: list[dict[str, Any]],
    valid_element_ids: set[str],
    *,
    analysis_id: str | None = None,
    decisions_by_id: set[str] | None = None,
    walkthrough_ids: set[str] | None = None,
    raaml_ids: set[str] | None = None,
    repo_root: Path | None = None,
) -> None:
    for idx, elink in enumerate(element_links):
        eid = elink.get("element_id")
        if not isinstance(eid, str) or eid not in valid_element_ids:
            raise RaamlLinkError(
                f"element_links[{idx}].element_id '{eid}' does not match any "
                "element in the validated RAAML YAML file."
            )
        ltext = elink.get("link_text")
        if not isinstance(ltext, str) or not ltext.strip():
            raise RaamlLinkError(
                f"element_links[{idx}].link_text must be non-blank."
            )
        tkind = elink.get("target_kind")
        tid = elink.get("target_id")
        if tkind == "decision":
            if not isinstance(tid, str) or not tid.strip():
                raise RaamlLinkError(
                    f"element_links[{idx}] decision target_id is missing."
                )
            if decisions_by_id is not None and tid not in decisions_by_id:
                raise RaamlLinkError(
                    f"element_links[{idx}] targets unknown decision '{tid}'."
                )
        elif tkind == "walkthrough":
            if not isinstance(tid, str) or not tid.strip():
                raise RaamlLinkError(
                    f"element_links[{idx}] walkthrough target_id is missing."
                )
            if walkthrough_ids is not None and tid not in walkthrough_ids:
                raise RaamlLinkError(
                    f"element_links[{idx}] targets unknown walkthrough '{tid}'."
                )
        elif tkind == "raaml_analysis":
            if not isinstance(tid, str) or not tid.strip():
                raise RaamlLinkError(
                    f"element_links[{idx}] raaml_analysis target_id is missing."
                )
            if analysis_id is not None and tid == analysis_id:
                raise RaamlLinkError(
                    f"element_links[{idx}] cannot link analysis '{tid}' to "
                    "itself."
                )
            if raaml_ids is not None and tid not in raaml_ids:
                raise RaamlLinkError(
                    f"element_links[{idx}] targets unknown RAAML analysis "
                    f"'{tid}'."
                )
        elif tkind == "component":
            ct = elink.get("code_target")
            if not isinstance(ct, dict) or not (
                isinstance(ct.get("path"), str) and ct["path"].strip()
            ):
                raise RaamlLinkError(
                    f"element_links[{idx}] component requires code_target.path."
                )
            ct_findings: list[ValidationFinding] = []
            ct_loc = f"element_links[{idx}].code_target"
            _check_line_range(ct.get("lines"), f"{ct_loc}.lines", ct_findings)
            _check_symbol_field(
                ct.get("symbol"), f"{ct_loc}.symbol", ct_findings
            )
            if repo_root is not None:
                root = repo_root.resolve(strict=True)
                _check_repo_target(
                    ct,
                    ct_loc,
                    root,
                    {},
                    ct_findings,
                    check_blank=True,
                )
            if ct_findings:
                msg = "; ".join(f"[{f.code}] {f.message}" for f in ct_findings)
                raise RaamlLinkError(msg)
        else:
            raise RaamlLinkError(
                f"element_links[{idx}] has unsupported target_kind '{tkind}'."
            )


def _build_anchor_html(
    elink: dict[str, Any],
    *,
    mode: str,
    current_standalone_rel: str,
    raaml_html_by_id: dict[str, str],
    as_badge: bool = False,
) -> str:
    tkind = elink["target_kind"]
    ltext_esc = html.escape(elink["link_text"], quote=True)
    note = elink.get("note")
    index_prefix = (
        ""
        if mode == "embedded"
        else posixpath.relpath(
            "index.html", posixpath.dirname(current_standalone_rel)
        )
    )

    attrs: list[str] = [
        f"class='air-raaml-link{' badge badge-link' if as_badge else ''}'"
    ]
    attrs.append(f"data-air-link-kind='{html.escape(tkind, quote=True)}'")

    if tkind == "decision":
        tid = elink["target_id"]
        frag = f"#decision/{urllib.parse.quote(tid, safe='')}"
        href = f"{index_prefix}{frag}"
        attrs.append(f"href='{html.escape(href, quote=True)}'")
        attrs.append(f"data-air-target-id='{html.escape(tid, quote=True)}'")
        tip = note or f"Open AIR decision {tid}"
    elif tkind == "walkthrough":
        tid = elink["target_id"]
        frag = f"#walkthrough/{urllib.parse.quote(tid, safe='')}"
        href = f"{index_prefix}{frag}"
        attrs.append(f"href='{html.escape(href, quote=True)}'")
        attrs.append(f"data-air-target-id='{html.escape(tid, quote=True)}'")
        tip = note or f"Open code walkthrough {tid}"
    elif tkind == "raaml_analysis":
        tid = elink["target_id"]
        if mode == "standalone" and tid in raaml_html_by_id:
            href = posixpath.relpath(
                raaml_html_by_id[tid], posixpath.dirname(current_standalone_rel)
            )
        else:
            frag = f"#raaml/{urllib.parse.quote(tid, safe='')}"
            href = f"{index_prefix}{frag}"
        attrs.append(f"href='{html.escape(href, quote=True)}'")
        attrs.append(f"data-air-target-id='{html.escape(tid, quote=True)}'")
        tip = note or f"Open RAAML analysis {tid}"
    else:
        ct = elink["code_target"]
        cpath = ct["path"]
        frag = f"#component/{urllib.parse.quote(cpath, safe='')}"
        href = f"{index_prefix}{frag}"
        attrs.append(f"href='{html.escape(href, quote=True)}'")
        attrs.append(f"data-air-path='{html.escape(cpath, quote=True)}'")
        if ct.get("symbol"):
            attrs.append(
                f"data-air-symbol='{html.escape(ct['symbol'], quote=True)}'"
            )
        if ct.get("lines"):
            attrs.append(
                f"data-air-lines='{html.escape(ct['lines'], quote=True)}'"
            )
        if ct.get("kind"):
            attrs.append(
                f"data-air-component-kind="
                f"'{html.escape(ct['kind'], quote=True)}'"
            )
        desc_parts = [cpath]
        if ct.get("lines"):
            desc_parts.append(f"L{ct['lines']}")
        if ct.get("symbol"):
            desc_parts.append(f"({ct['symbol']})")
        tip = note or f"Inspect component {' '.join(desc_parts)}"

    attrs.append(f"title='{html.escape(tip, quote=True)}'")
    return f"<a {' '.join(attrs)}>{ltext_esc}</a>"


def _replace_text_outside_anchors(
    fragment: str, raw_needle: str, anchor_html: str
) -> tuple[str, bool]:
    """Replace first plain-text occurrence of raw_needle outside <a>/tags."""
    parts = _ANCHOR_SPLIT_RE.split(fragment)
    for pidx, part in enumerate(parts):
        if pidx % 2 == 1:
            continue
        subparts = _TAG_SPLIT_RE.split(part)
        for sidx, sub in enumerate(subparts):
            if sidx % 2 == 1:
                continue
            plain = html.unescape(sub)
            pos = plain.find(raw_needle)
            if pos >= 0:
                before = html.escape(plain[:pos], quote=True)
                after = html.escape(plain[pos + len(raw_needle) :], quote=True)
                subparts[sidx] = before + anchor_html + after
                parts[pidx] = "".join(subparts)
                return "".join(parts), True
    return fragment, False


def _inject_links_into_box(
    box_html: str,
    links: list[dict[str, Any]],
    *,
    cls: str,
    mode: str,
    current_standalone_rel: str,
    raaml_html_by_id: dict[str, str],
) -> str:
    updated = box_html
    badge_anchors: list[str] = []

    for elink in links:
        raw_needle = elink["link_text"]
        anchor = _build_anchor_html(
            elink,
            mode=mode,
            current_standalone_rel=current_standalone_rel,
            raaml_html_by_id=raaml_html_by_id,
            as_badge=False,
        )
        placed = False

        if cls == "transfer-label":
            gt = updated.find(">")
            close = updated.rfind("</div>")
            if gt >= 0 and close > gt:
                inner = updated[gt + 1 : close]
                new_inner, placed = _replace_text_outside_anchors(
                    inner, raw_needle, anchor
                )
                if placed:
                    updated = updated[: gt + 1] + new_inner + updated[close:]
        else:
            desc_m = _NODE_DESC_RE.search(updated)
            if desc_m is not None:
                new_desc, placed = _replace_text_outside_anchors(
                    desc_m.group(2), raw_needle, anchor
                )
                if placed:
                    updated = (
                        updated[: desc_m.start()]
                        + desc_m.group(1)
                        + new_desc
                        + desc_m.group(3)
                        + updated[desc_m.end() :]
                    )
            if not placed:
                title_m = _NODE_TITLE_RE.search(updated)
                if title_m is not None:
                    new_title, placed = _replace_text_outside_anchors(
                        title_m.group(2), raw_needle, anchor
                    )
                    if placed:
                        updated = (
                            updated[: title_m.start()]
                            + title_m.group(1)
                            + new_title
                            + title_m.group(3)
                            + updated[title_m.end() :]
                        )

        if not placed:
            badge_anchors.append(
                _build_anchor_html(
                    elink,
                    mode=mode,
                    current_standalone_rel=current_standalone_rel,
                    raaml_html_by_id=raaml_html_by_id,
                    as_badge=True,
                )
            )

    if badge_anchors:
        badges_markup = "".join(badge_anchors)
        bm = _NODE_BADGES_RE.search(updated)
        if bm is not None:
            updated = (
                updated[: bm.start()]
                + bm.group(1)
                + bm.group(2)
                + badges_markup
                + bm.group(3)
                + updated[bm.end() :]
            )
        else:
            close = updated.rfind("</div>")
            if close >= 0:
                updated = (
                    updated[:close]
                    + f"<div class='node-badges'>{badges_markup}</div>"
                    + updated[close:]
                )
    return updated


def inject_element_links(
    raw_html: str,
    element_links: list[dict[str, Any]],
    *,
    mode: str,
    current_standalone_rel: str,
    raaml_html_by_id: dict[str, str] | None = None,
    transfer_link_targets: dict[str, str] | None = None,
) -> str:
    """Inject HTML-safe links into <div class='diagram-labels'> boxes."""
    if mode not in {"embedded", "standalone"}:
        raise ValueError(f"Unsupported link mode '{mode}'.")

    html_by_id = raaml_html_by_id or {}
    transfer_targets = transfer_link_targets or {}

    links_by_elem: dict[str, list[dict[str, Any]]] = {}
    for elink in element_links:
        links_by_elem.setdefault(elink["element_id"], []).append(elink)

    labels_marker = "<div class='diagram-labels'>"
    lstart = raw_html.find(labels_marker)
    if lstart < 0:
        return raw_html
    _, lend = _extract_balanced_div(raw_html, lstart)
    labels_block = raw_html[lstart:lend]

    out_chunks: list[str] = []
    cursor = 0
    for m in _LABEL_OPEN_RE.finditer(labels_block):
        if m.start() < cursor:
            continue
        bstart, bend = _extract_balanced_div(labels_block, m.start())
        out_chunks.append(labels_block[cursor:bstart])
        box_html = labels_block[bstart:bend]
        cls = m.group("cls")
        title_lines = html.unescape(m.group("title")).splitlines()
        first_title_line = title_lines[0] if title_lines else ""
        kind_part, _, elem_id = first_title_line.partition(": ")
        elem_id = elem_id.strip()

        matched: list[dict[str, Any]] = []
        if elem_id in links_by_elem:
            matched.extend(links_by_elem[elem_id])
        if kind_part == "FailureMode" and "failureMode" in links_by_elem:
            matched.extend(links_by_elem["failureMode"])

        if matched:
            box_html = _inject_links_into_box(
                box_html,
                matched,
                cls=cls,
                mode=mode,
                current_standalone_rel=current_standalone_rel,
                raaml_html_by_id=html_by_id,
            )
        elif (
            cls == "transfer-label"
            and kind_part == "TransferIn"
            and posixpath.normpath(elem_id) in transfer_targets
        ):
            target_rel = transfer_targets[posixpath.normpath(elem_id)]
            rel_href = (
                target_rel
                if mode == "embedded"
                else posixpath.relpath(
                    target_rel, posixpath.dirname(current_standalone_rel)
                )
            )
            esc_text = html.escape(elem_id, quote=True)
            anchor = (
                f"<a class='air-raaml-link' "
                f"data-air-link-kind='raaml_transfer' "
                f"href='{html.escape(rel_href, quote=True)}' "
                f"title='Open TransferOut subtree {esc_text}'>{esc_text}</a>"
            )
            gt = box_html.find(">")
            close = box_html.rfind("</div>")
            if gt >= 0 and close > gt:
                box_html = box_html[: gt + 1] + anchor + box_html[close:]

        out_chunks.append(box_html)
        cursor = bend

    out_chunks.append(labels_block[cursor:])
    return raw_html[:lstart] + "".join(out_chunks) + raw_html[lend:]


def _decorate_standalone_html(
    html_text: str,
    *,
    analysis_id: str | None,
    current_standalone_rel: str,
) -> str:
    """Inject link CSS, offline AIR back-navigation, and OMG RAAML note."""
    styled = html_text.replace("</style>", f"{_RAAML_LINK_CSS}</style>", 1)
    rel_index = posixpath.relpath(
        "index.html", posixpath.dirname(current_standalone_rel)
    )
    frag = (
        f"#raaml/{urllib.parse.quote(analysis_id, safe='')}"
        if analysis_id
        else "#raaml"
    )
    back_href = html.escape(f"{rel_index}{frag}", quote=True)
    badge = (
        f"<span><strong>{html.escape(analysis_id, quote=True)}</strong></span>"
        if analysis_id
        else "<span><strong>RAAML TransferOut Subtree</strong></span>"
    )
    nav_bar = (
        "<div class='air-standalone-nav'>"
        f"<a class='air-raaml-link' href='{back_href}'>"
        "&larr; Back to AIR Review</a>"
        f"{badge}"
        "</div>\n"
    )
    note = (
        "<p class='air-raaml-note'>"
        "Generated offline with the <code>raaml</code> skill "
        "(based on OMG RAAML 1.1).</p>\n"
    )
    with_nav = _BODY_OPEN_RE.sub(
        lambda m: f"{m.group(0)}\n{nav_bar}", styled, count=1
    )
    return with_nav.replace("</body>", f"{note}</body>", 1)


def _validate_declared_transfers(
    analysis: dict[str, Any],
    val_res: RaamlValidationResult,
    root: Path,
    active_backend: RaamlBackend,
) -> list[str]:
    """Validate declared transfer_yaml_paths and return all transfer paths."""
    aid = analysis["id"]
    atype = analysis["analysis_type"]
    yaml_rel = analysis["yaml_path"]
    declared_transfers = list(analysis.get("transfer_yaml_paths") or [])
    if atype == "fmea" and declared_transfers:
        raise RaamlValidationError(
            f"FMEA analysis '{aid}' must not set FTA-only transfer_yaml_paths."
        )

    all_transfer_yamls: list[str] = list(val_res.transfer_in_paths)
    for declared_t in declared_transfers:
        if declared_t == yaml_rel:
            raise RaamlValidationError(
                f"RAAML analysis '{aid}' cannot list its own yaml_path "
                f"'{yaml_rel}' in transfer_yaml_paths."
            )
        if declared_t not in all_transfer_yamls:
            sub_res = validate_raaml_file(
                declared_t,
                root,
                expected_type="fta",
                backend=active_backend,
            )
            if not sub_res.metadata.get("transfer_out"):
                raise RaamlValidationError(
                    f"Transfer YAML '{declared_t}' must set "
                    "tree.transferOut: true."
                )
            all_transfer_yamls.append(declared_t)
            for nested_t in sub_res.transfer_in_paths:
                if nested_t == yaml_rel:
                    raise RaamlValidationError(
                        f"Cyclic TransferIn reference back to '{yaml_rel}'."
                    )
                if nested_t not in all_transfer_yamls:
                    all_transfer_yamls.append(nested_t)
    return all_transfer_yamls


def validate_review_raaml_analyses(
    review_data: dict[str, Any],
    repo_root: Path,
    *,
    backend: RaamlBackend | None = None,
    raaml_bin: Path | str | None = None,
) -> list[RaamlValidationResult]:
    """Validate all connected RAAML YAML files, subtrees, and element links."""
    analyses = list(review_data.get("raaml_analyses") or [])
    if not analyses:
        return []

    root = repo_root.resolve(strict=True)
    if not root.is_dir():
        raise FileNotFoundError(
            f"Target repository is not a directory: "
            f"{format_display_path(repo_root)}"
        )

    active_backend = backend or discover_raaml_backend(raaml_bin)
    decision_ids = {
        d["id"] for d in review_data.get("decisions", []) if "id" in d
    }
    walkthrough_ids = {
        cw["id"]
        for cw in review_data.get("code_walkthroughs", [])
        if "id" in cw
    }
    raaml_ids = {ra["id"] for ra in analyses if "id" in ra}

    results: list[RaamlValidationResult] = []
    for analysis in analyses:
        aid = analysis["id"]
        atype = analysis["analysis_type"]
        yaml_rel = analysis["yaml_path"]
        val_res = validate_raaml_file(
            yaml_rel,
            root,
            expected_type=atype,
            backend=active_backend,
        )
        _validate_element_links(
            list(analysis.get("element_links") or []),
            set(val_res.element_ids),
            analysis_id=aid,
            decisions_by_id=decision_ids,
            walkthrough_ids=walkthrough_ids,
            raaml_ids=raaml_ids,
            repo_root=root,
        )
        all_transfers = _validate_declared_transfers(
            analysis, val_res, root, active_backend
        )
        results.append(
            RaamlValidationResult(
                yaml_path=val_res.yaml_path,
                raaml_format=val_res.raaml_format,
                analysis_type=val_res.analysis_type,
                element_ids=val_res.element_ids,
                transfer_in_paths=tuple(all_transfers),
                metadata=val_res.metadata,
            )
        )
    return results


def render_raaml_analysis(
    analysis: dict[str, Any],
    repo_root: Path,
    *,
    backend: RaamlBackend | None = None,
    raaml_bin: Path | str | None = None,
    decisions_by_id: set[str] | None = None,
    walkthrough_ids: set[str] | None = None,
    raaml_ids: set[str] | None = None,
    raaml_html_by_id: dict[str, str] | None = None,
) -> RaamlRenderResult:
    """Validate and render one AIR raaml_analyses[] entry to offline HTML."""
    root = repo_root.resolve(strict=True)
    active_backend = backend or discover_raaml_backend(raaml_bin)

    aid = analysis["id"]
    atype = analysis["analysis_type"]
    yaml_rel = analysis["yaml_path"]
    val_res = validate_raaml_file(
        yaml_rel,
        root,
        expected_type=atype,
        backend=active_backend,
    )

    element_links = list(analysis.get("element_links") or [])
    _validate_element_links(
        element_links,
        set(val_res.element_ids),
        analysis_id=aid,
        decisions_by_id=decisions_by_id,
        walkthrough_ids=walkthrough_ids,
        raaml_ids=raaml_ids,
        repo_root=root,
    )

    standalone_rel = standalone_rel_path_for_yaml(yaml_rel)
    html_by_id = dict(raaml_html_by_id or {})
    html_by_id.setdefault(aid, standalone_rel)

    all_transfer_yamls = _validate_declared_transfers(
        analysis, val_res, root, active_backend
    )

    # Render discovered TransferIn subtrees so standalone links work.
    transfer_rel_map: dict[str, str] = {
        t_yaml: standalone_rel_path_for_yaml(t_yaml)
        for t_yaml in all_transfer_yamls
    }
    transfer_html_map: dict[str, str] = {}
    parent_posix = posixpath.dirname(yaml_rel)
    transfer_label_targets: dict[str, str] = {
        posixpath.relpath(t_yaml, parent_posix): t_html_rel
        for t_yaml, t_html_rel in transfer_rel_map.items()
    }
    for t_yaml, t_html_rel in transfer_rel_map.items():
        t_raw = _run_raaml_diagram_html(t_yaml, root, active_backend)
        t_dir = posixpath.dirname(t_yaml)
        nested_targets = {
            posixpath.relpath(other_y, t_dir): other_h
            for other_y, other_h in transfer_rel_map.items()
            if other_y != t_yaml
        }
        t_linked = inject_element_links(
            t_raw,
            [],
            mode="standalone",
            current_standalone_rel=t_html_rel,
            raaml_html_by_id=html_by_id,
            transfer_link_targets=nested_targets,
        )
        transfer_html_map[t_html_rel] = _decorate_standalone_html(
            t_linked,
            analysis_id=aid,
            current_standalone_rel=t_html_rel,
        )

    raw_html = _run_raaml_diagram_html(yaml_rel, root, active_backend)
    standalone_linked = inject_element_links(
        raw_html,
        element_links,
        mode="standalone",
        current_standalone_rel=standalone_rel,
        raaml_html_by_id=html_by_id,
        transfer_link_targets=transfer_label_targets,
    )
    standalone_doc = _decorate_standalone_html(
        standalone_linked,
        analysis_id=aid,
        current_standalone_rel=standalone_rel,
    )

    embedded_linked = inject_element_links(
        raw_html,
        element_links,
        mode="embedded",
        current_standalone_rel=standalone_rel,
        raaml_html_by_id=html_by_id,
        transfer_link_targets=transfer_label_targets,
    )
    style_m = _STYLE_RE.search(embedded_linked)
    embedded_style = _scope_css_for_embed(style_m.group(1) if style_m else "")
    diagram_div = _scope_svg_marker_ids(
        _extract_section_div(embedded_linked, "diagram"), aid
    )
    legend_div = _extract_section_div(embedded_linked, "legend")
    info_div = _extract_section_div(embedded_linked, "analysis-info")

    return RaamlRenderResult(
        analysis_id=aid,
        analysis_type=atype,
        yaml_path=yaml_rel,
        standalone_rel_path=standalone_rel,
        standalone_html=standalone_doc,
        embedded_style=embedded_style,
        embedded_diagram_html=diagram_div,
        embedded_legend_html=legend_div,
        embedded_info_html=info_div,
        metadata=val_res.metadata,
        transfer_standalone_paths=transfer_rel_map,
        transfer_standalone_html=transfer_html_map,
    )


def write_raaml_standalone_html(
    results: list[RaamlRenderResult],
    out_dir: Path,
) -> None:
    """Write standalone RAAML HTML files safely into <out_dir>/raaml/."""
    base_out = out_dir.resolve(strict=False)
    raw_raaml_dir = base_out / RAAML_HTML_SUBDIR
    if raw_raaml_dir.is_symlink():
        raise RaamlValidationError(
            f"Output directory '{RAAML_HTML_SUBDIR}/' must not be a symlink."
        )
    raaml_out_root = raw_raaml_dir.resolve(strict=False)
    if not raaml_out_root.is_relative_to(base_out):
        raise RaamlValidationError(
            f"Output directory '{RAAML_HTML_SUBDIR}/' escapes output root."
        )
    for res in results:
        files_to_write = {res.standalone_rel_path: res.standalone_html}
        files_to_write.update(res.transfer_standalone_html)
        for rel_html, content in files_to_write.items():
            raw_dest = base_out / rel_html
            if raw_dest.is_symlink():
                raise RaamlValidationError(
                    f"Output HTML path '{rel_html}' must not be a symlink."
                )
            dest = raw_dest.resolve(strict=False)
            if not dest.is_relative_to(base_out) or not dest.is_relative_to(
                raaml_out_root
            ):
                raise RaamlValidationError(
                    f"Output HTML path '{rel_html}' escapes "
                    f"'{RAAML_HTML_SUBDIR}/'."
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")


def render_review_raaml_analyses(
    review_data: dict[str, Any],
    repo_root: Path,
    *,
    out_dir: Path | None = None,
    backend: RaamlBackend | None = None,
    raaml_bin: Path | str | None = None,
    ensure_validation_dir: bool = False,
) -> list[RaamlRenderResult]:
    """Validate and render every raaml_analyses[] entry in an AIR review."""
    root = repo_root.resolve(strict=True)
    if ensure_validation_dir:
        ensure_raaml_validation_dir(root)

    analyses = list(review_data.get("raaml_analyses") or [])
    if not analyses:
        return []

    active_backend = backend or discover_raaml_backend(raaml_bin)
    decision_ids = {
        d["id"] for d in review_data.get("decisions", []) if "id" in d
    }
    walkthrough_ids = {
        cw["id"]
        for cw in review_data.get("code_walkthroughs", [])
        if "id" in cw
    }
    raaml_ids = {ra["id"] for ra in analyses if "id" in ra}
    raaml_html_by_id = {
        ra["id"]: standalone_rel_path_for_yaml(ra["yaml_path"])
        for ra in analyses
        if "id" in ra and "yaml_path" in ra
    }

    results: list[RaamlRenderResult] = []
    for analysis in analyses:
        res = render_raaml_analysis(
            analysis,
            root,
            backend=active_backend,
            decisions_by_id=decision_ids,
            walkthrough_ids=walkthrough_ids,
            raaml_ids=raaml_ids,
            raaml_html_by_id=raaml_html_by_id,
        )
        results.append(res)

    if out_dir is not None:
        write_raaml_standalone_html(results, out_dir)

    return results


def _load_yaml_file(
    path: Path, repo_root: Path | None = None
) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(
            f"YAML file not found: {format_display_path(path, repo_root)}"
        )
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(
            f"YAML root must be a mapping: "
            f"{format_display_path(path, repo_root)}"
        )
    return data


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for validating and rendering RAAML analyses."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate RAAML FTA/FMEA YAML files and render offline HTML "
            "diagrams with element traceability links."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser(
        "validate", help="Validate a RAAML YAML file in a target repository."
    )
    p_val.add_argument(
        "yaml_path",
        help="Repo-relative path under docs/70-validation/raaml/.",
    )
    p_val.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="Target repository root.",
    )
    p_val.add_argument(
        "--expected-type",
        choices=("fta", "fmea"),
        default=None,
        help="Optional expected analysis type (fta or fmea).",
    )
    p_val.add_argument(
        "--raaml-bin",
        type=Path,
        default=None,
        help="Optional path to the raaml executable.",
    )
    p_val.add_argument(
        "--ensure-validation-dir",
        action="store_true",
        help="Create docs/70-validation/raaml/ and index.md if absent.",
    )
    p_val.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit validation summary as JSON.",
    )

    p_ren = sub.add_parser(
        "render",
        help="Validate and render all raaml_analyses[] in an AIR review YAML.",
    )
    p_ren.add_argument(
        "review_yaml",
        type=Path,
        help="Path to canonical AIR review YAML.",
    )
    p_ren.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="Target repository root.",
    )
    p_ren.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output build/air/ directory (defaults to <repo>/build/air).",
    )
    p_ren.add_argument(
        "--raaml-bin",
        type=Path,
        default=None,
        help="Optional path to the raaml executable.",
    )
    p_ren.add_argument(
        "--ensure-validation-dir",
        action="store_true",
        help="Create docs/70-validation/raaml/ and index.md if absent.",
    )
    p_ren.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit render summary as JSON.",
    )

    args = parser.parse_args(argv)
    try:
        try:
            repo_root = args.repo.resolve(strict=True)
        except OSError as exc:
            raise FileNotFoundError(
                f"Target repository not found: {format_display_path(args.repo)}"
            ) from exc
        if not repo_root.is_dir():
            raise FileNotFoundError(
                f"Target repository is not a directory: "
                f"{format_display_path(args.repo)}"
            )
        if args.command == "validate":
            if args.ensure_validation_dir:
                ensure_raaml_validation_dir(repo_root)
            res = validate_raaml_file(
                args.yaml_path,
                repo_root,
                expected_type=args.expected_type,
                raaml_bin=args.raaml_bin,
            )
            if args.as_json:
                print(json.dumps(asdict(res), indent=2))
            else:
                print(
                    f"VALID RAAML ({res.raaml_format}): {res.yaml_path} "
                    f"[{len(res.element_ids)} elements, "
                    f"{len(res.transfer_in_paths)} transfers]"
                )
            return 0

        review_data = _load_yaml_file(args.review_yaml, repo_root)
        out_dir = args.out_dir or (repo_root / "build" / "air")
        results = render_review_raaml_analyses(
            review_data,
            repo_root,
            out_dir=out_dir,
            raaml_bin=args.raaml_bin,
            ensure_validation_dir=args.ensure_validation_dir,
        )
        summary = [
            {
                "analysis_id": r.analysis_id,
                "analysis_type": r.analysis_type,
                "yaml_path": r.yaml_path,
                "standalone_html": format_display_path(
                    out_dir / r.standalone_rel_path, repo_root
                ),
                "transfers": [
                    format_display_path(out_dir / rel, repo_root)
                    for rel in r.transfer_standalone_html
                ],
            }
            for r in results
        ]
        if args.as_json:
            print(json.dumps(summary, indent=2))
        else:
            print(
                f"RENDERED {len(results)} RAAML analysis file(s) into "
                f"{format_display_path(out_dir / RAAML_HTML_SUBDIR, repo_root)}"
            )
        return 0
    except RaamlUnavailableError as exc:
        print(f"error: {_sanitize_home_path(str(exc))}", file=sys.stderr)
        return 2
    except RaamlIntegrationError as exc:
        print(f"error: {_sanitize_home_path(str(exc))}", file=sys.stderr)
        return 1
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        print(f"error: {_sanitize_home_path(str(exc))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
