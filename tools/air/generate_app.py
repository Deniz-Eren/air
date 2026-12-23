#!/usr/bin/env python3
##
# @file     generate_app.py
# @brief    Generate the disposable offline AIR HTML review app in build/air/
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Generate a disposable offline HTML5 review application from AIR YAML."""

# need:: COMP_APP_0001
# need:: ARC_APP_0001
# need:: ICD_APP_0001

from __future__ import annotations

import argparse
import datetime
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_APP_DIR = REPO_ROOT / "assets" / "templates" / "app"
VALIDATION_INDEX_TEMPLATE = (
    REPO_ROOT / "assets" / "templates" / "validation-air-index.md"
)
APP_TEMPLATE_VERSION = "1.0.0"
TARGET_YAML_DIR = "docs/70-validation/air"
SERVE_HOST = "127.0.0.1"
SAVE_ENDPOINT = "/api/save"
MAX_SAVE_BYTES = 20 * 1024 * 1024
SAFE_YAML_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml$")
MERMAID_SUPPORTED_HEADERS = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "stateDiagram",
    "stateDiagram-v2",
)
MERMAID_SUPPORTED_HEADER_RE = re.compile(
    r"^(?:"
    r"(?:flowchart|graph)(?:\s+(?:LR|RL|TD|TB|AUTO))?"
    r"|sequenceDiagram"
    r"|stateDiagram(?:-v2)?"
    r")(?:\s*(?:%%.*)?$)",
    re.IGNORECASE,
)
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".yaml": "text/yaml; charset=utf-8",
    ".yml": "text/yaml; charset=utf-8",
}
STATIC_ASSETS = (
    "styles.css",
    "yaml-codec.js",
    "mermaid-offline.js",
    "state.js",
    "external-links.js",
    "app.js",
)
DEFAULT_SPHINX_HTML_BASE = "../docs/html"
DEFAULT_DOXYGEN_HTML_BASE = "../docs/doxygen"


def check_browser_yaml_compatibility(yaml_text: str) -> list[str]:
    """Scan YAML tokens and reject syntax unsupported by yaml-codec.js."""
    errors: list[str] = []
    doc_starts = 0
    saw_content = False
    saw_doc_end = False
    multi_doc_reported = False
    expect_key = False

    for token in yaml.scan(yaml_text):
        line = token.start_mark.line + 1

        if isinstance(token, yaml.StreamStartToken):
            continue
        if isinstance(token, yaml.StreamEndToken):
            break

        if isinstance(token, yaml.DirectiveToken):
            errors.append(
                f"Line {line}: YAML directive ('%{token.name}') is not "
                "supported by the browser YAML codec."
            )
            if (saw_content or saw_doc_end) and not multi_doc_reported:
                errors.append(
                    f"Line {line}: Multi-document YAML files are not "
                    "supported by the browser YAML codec."
                )
                multi_doc_reported = True
            expect_key = False
            continue

        if isinstance(token, yaml.DocumentStartToken):
            doc_starts += 1
            if (
                doc_starts > 1 or saw_content or saw_doc_end
            ) and not multi_doc_reported:
                errors.append(
                    f"Line {line}: Multi-document YAML files are not "
                    "supported by the browser YAML codec."
                )
                multi_doc_reported = True
            expect_key = False
            continue

        if isinstance(token, yaml.DocumentEndToken):
            if saw_doc_end and not multi_doc_reported:
                errors.append(
                    f"Line {line}: Multi-document YAML files are not "
                    "supported by the browser YAML codec."
                )
                multi_doc_reported = True
            saw_doc_end = True
            expect_key = False
            continue

        if saw_doc_end and not multi_doc_reported:
            errors.append(
                f"Line {line}: Multi-document YAML files are not supported "
                "by the browser YAML codec."
            )
            multi_doc_reported = True

        saw_content = True

        if isinstance(token, yaml.AnchorToken):
            errors.append(
                f"Line {line}: YAML anchor '&{token.value}' is not supported "
                "by the browser YAML codec."
            )
            continue

        if isinstance(token, yaml.AliasToken):
            errors.append(
                f"Line {line}: YAML alias '*{token.value}' is not supported "
                "by the browser YAML codec."
            )
            expect_key = False
            continue

        if isinstance(token, yaml.TagToken):
            handle, suffix = token.value
            tag_name = f"{handle or ''}{suffix or ''}"
            errors.append(
                f"Line {line}: YAML tag '{tag_name}' is not supported by the "
                "browser YAML codec."
            )
            continue

        if isinstance(token, yaml.KeyToken):
            expect_key = True
            continue

        if (
            expect_key
            and isinstance(token, yaml.ScalarToken)
            and token.value == "<<"
            and token.style is None
        ):
            errors.append(
                f"Line {line}: YAML merge key '<<' is not supported by the "
                "browser YAML codec."
            )
            expect_key = False
            continue

        expect_key = False

    return errors


def _check_mermaid_source(
    source: Any, location: str, diag_id: str | None, notices: list[str]
) -> None:
    if not isinstance(source, str):
        return
    raw = source.strip()
    header = raw.replace("\r\n", "\n").split("\n", 1)[0].strip() if raw else ""
    if header and MERMAID_SUPPORTED_HEADER_RE.match(header):
        return
    label = f"{location} ({diag_id})" if diag_id else location
    shown = header if header else "<empty>"
    supported = ", ".join(MERMAID_SUPPORTED_HEADERS)
    notices.append(
        f"{label}: Mermaid diagram header '{shown}' is not in the included "
        f"mermaid-offline.js set ({supported}); offline HTML will show a "
        "source-preview SVG fallback."
    )


def _load_lint_diagrams():
    air_dir = str(Path(__file__).resolve().parent)
    if air_dir not in sys.path:
        sys.path.insert(0, air_dir)
    import lint_diagrams

    return lint_diagrams


def find_unsupported_mermaid_diagrams(yaml_data: dict[str, Any]) -> list[str]:
    """Return notices for Mermaid headers outside mermaid-offline.js support."""
    notices: list[str] = []
    lint_mod = _load_lint_diagrams()
    for ref in lint_mod.iter_review_diagrams(yaml_data):
        _check_mermaid_source(
            ref.source,
            ref.location,
            ref.diagram_id,
            notices,
        )
    return notices


def _load_validator():
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import validate_review

    return validate_review


def _load_raaml_integration():
    air_dir = str(Path(__file__).resolve().parent)
    if air_dir not in sys.path:
        sys.path.insert(0, air_dir)
    import raaml_integration

    return raaml_integration


def _join_url_base(base_url: str, relative_url: str) -> str:
    """Join a relative URL to a base while preserving absolute URLs."""
    if not isinstance(relative_url, str) or not relative_url:
        return relative_url
    if relative_url.startswith(("http://", "https://", "file://", "data:")):
        return relative_url
    base = (base_url or "").strip()
    if not base or base == ".":
        return relative_url
    return base.rstrip("/") + "/" + relative_url.lstrip("/")


def _join_base_path(base_url: str, relative_path: str) -> str:
    """Join a relative documentation path to a base URL."""
    clean = (base_url or "").strip()
    rel = relative_path.lstrip("/")
    if not clean or clean == ".":
        return rel
    return clean.rstrip("/") + "/" + rel


def _build_needs_map(needs_json: Path, base_url: str) -> dict[str, str]:
    """Build a need-ID to Sphinx-Needs HTML URL map from needs.json."""
    data = json.loads(needs_json.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("needs.json root must be an object.")
    versions = data.get("versions") or {}
    if not isinstance(versions, dict):
        versions = {}
    version = data.get("current_version", "")
    version_data = versions.get(version) if isinstance(version, str) else None
    if not isinstance(version_data, dict):
        version_data = next(
            (item for item in versions.values() if isinstance(item, dict)),
            {},
        )
    needs = version_data.get("needs") or {}
    if not isinstance(needs, dict):
        needs = {}
    out: dict[str, str] = {}
    for need_id, need in needs.items():
        if not isinstance(need_id, str) or not isinstance(need, dict):
            continue
        if need.get("is_external") and need.get("external_url"):
            out[need_id] = str(need["external_url"])
            continue
        docname = need.get("docname")
        if isinstance(docname, str) and docname.strip():
            rel = f"{docname.strip()}.html#{need_id}"
            out[need_id] = _join_base_path(base_url, rel)
    return dict(sorted(out.items()))


def _prefix_doxygen_data(data: Any, base_url: str) -> dict[str, Any]:
    """Normalize a Doxygen link map and prefix its relative URLs."""
    if not isinstance(data, dict):
        raise TypeError("Doxygen link map root must be an object.")
    files: dict[str, dict[str, str]] = {}
    raw_files = data.get("files") or {}
    if isinstance(raw_files, dict):
        for path, entry in raw_files.items():
            if not isinstance(path, str) or not path:
                continue
            mapped: dict[str, str] = {}
            if isinstance(entry, str) and entry:
                mapped["url"] = _join_url_base(base_url, entry)
            elif isinstance(entry, dict):
                if isinstance(entry.get("url"), str) and entry["url"]:
                    mapped["url"] = _join_url_base(base_url, entry["url"])
                if isinstance(entry.get("source"), str) and entry["source"]:
                    mapped["source"] = _join_url_base(base_url, entry["source"])
            if mapped:
                files[path] = mapped
    symbols: dict[str, str] = {}
    raw_symbols = data.get("symbols") or {}
    if isinstance(raw_symbols, dict):
        for name, url in raw_symbols.items():
            if isinstance(name, str) and isinstance(url, str) and url:
                symbols[name] = _join_url_base(base_url, url)
    raw_file_symbols = data.get("file_symbols")
    if raw_file_symbols is None:
        raw_file_symbols = data.get("fileSymbols")
    file_symbols: dict[str, str] = {}
    if isinstance(raw_file_symbols, dict):
        for key, url in raw_file_symbols.items():
            if isinstance(key, str) and isinstance(url, str) and url:
                file_symbols[key] = _join_url_base(base_url, url)
    return {
        "files": dict(sorted(files.items())),
        "symbols": dict(sorted(symbols.items())),
        "fileSymbols": dict(sorted(file_symbols.items())),
    }


def _member_url(anchorfile: str, anchor: str, html_prefix: str) -> str:
    base = f"{html_prefix}/{anchorfile}" if anchorfile else ""
    if anchor:
        return f"{base}#{anchor}" if base else f"#{anchor}"
    return base


def _normalize_tagfile_path(raw_path: str, name: str, root: Path) -> str:
    """Return a repository-relative POSIX path for a tagfile file entry."""
    raw = raw_path.strip()
    joined = Path(raw) / name if raw else Path(name)
    text = joined.as_posix()
    root_text = root.as_posix().rstrip("/") + "/"
    if text.startswith(root_text):
        return text[len(root_text) :].lstrip("/")
    try:
        return joined.relative_to(root).as_posix()
    except ValueError:
        pass
    if "/workspace/" in text:
        return text.split("/workspace/", 1)[1].lstrip("/")
    return text.lstrip("/")


def _build_doxygen_tagfile_data(
    tagfile: Path, root: Path, html_prefix: str = "html"
) -> dict[str, Any]:
    """Parse a Doxygen tagfile into files, symbols, and file symbols."""
    try:
        tree = ET.parse(tagfile)
    except ET.ParseError as exc:
        raise ValueError(
            f"Invalid Doxygen tagfile {tagfile.name}: {exc}"
        ) from exc
    root_el = tree.getroot()
    files: dict[str, dict[str, str]] = {}
    file_symbols: dict[str, str] = {}
    symbol_candidates: dict[str, dict[str, int]] = {}
    type_candidates: dict[str, set[str]] = {}

    def source_score(rel_path: str) -> int:
        suffix = Path(rel_path).suffix.lower()
        if suffix in {".c", ".cc", ".cpp", ".cxx", ".s", ".py"}:
            return 2
        if suffix in {".h", ".hh", ".hpp", ".hxx"}:
            return 1
        return 0

    def add_candidate(
        table: dict[str, dict[str, int]],
        name: str,
        url: str,
        score: int,
    ) -> None:
        if not name or not url:
            return
        bucket = table.setdefault(name, {})
        previous = bucket.get(url, -1)
        if score > previous:
            bucket[url] = score

    def add_type_candidate(name: str, url: str) -> None:
        if name and url:
            type_candidates.setdefault(name, set()).add(url)

    for compound in root_el.findall("compound"):
        kind = compound.get("kind", "")
        name = (compound.findtext("name") or "").strip()
        filename = (compound.findtext("filename") or "").strip()
        if kind == "file":
            raw_path = compound.findtext("path") or ""
            rel_path = _normalize_tagfile_path(raw_path, name, root)
            if not filename:
                continue
            entry: dict[str, str] = {
                "url": f"{html_prefix}/{filename}",
            }
            if filename.endswith(".html"):
                source_name = filename[:-5] + "_source.html"
                entry["source"] = f"{html_prefix}/{source_name}"
            files[rel_path] = entry
            for member in compound.findall("member"):
                member_name = (member.findtext("name") or "").strip()
                anchorfile = (member.findtext("anchorfile") or filename).strip()
                anchor = (member.findtext("anchor") or "").strip()
                url = _member_url(anchorfile, anchor, html_prefix)
                if not member_name or not url:
                    continue
                file_symbols[f"{rel_path}::{member_name}"] = url
                add_candidate(
                    symbol_candidates,
                    member_name,
                    url,
                    source_score(rel_path),
                )
            continue
        if kind in ("struct", "class", "union", "namespace", "interface"):
            if not name or not filename:
                continue
            compound_url = f"{html_prefix}/{filename}"
            add_type_candidate(name, compound_url)
            for member in compound.findall("member"):
                member_name = (member.findtext("name") or "").strip()
                anchorfile = (member.findtext("anchorfile") or filename).strip()
                anchor = (member.findtext("anchor") or "").strip()
                url = _member_url(anchorfile, anchor, html_prefix)
                if not member_name or not url:
                    continue
                add_candidate(symbol_candidates, member_name, url, 0)

    symbols: dict[str, str] = {}
    for name, bucket in sorted(symbol_candidates.items()):
        if not bucket:
            continue
        best_score = max(bucket.values())
        best_urls = sorted(
            url for url, score in bucket.items() if score == best_score
        )
        if len(best_urls) == 1:
            symbols[name] = best_urls[0]
    unique_types = {
        key: next(iter(urls))
        for key, urls in sorted(type_candidates.items())
        if len(urls) == 1
    }
    for key, url in unique_types.items():
        if key not in symbols:
            symbols[key] = url
    return {
        "version": 1,
        "files": dict(sorted(files.items())),
        "symbols": dict(sorted(symbols.items())),
        "file_symbols": dict(sorted(file_symbols.items())),
    }


def _load_json_object(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid {label} JSON in {path.name}: {exc}") from exc


def _normalize_external_manifest(path: Path) -> dict[str, Any]:
    """Normalize a generic external link manifest into AIR link maps."""
    data = _load_json_object(path, "external links")
    if isinstance(data, list):
        entries = data
        data = {}
    elif isinstance(data, dict):
        entries = data.get("links")
        if entries is None:
            entries = data.get("entries")
    else:
        raise TypeError("External links manifest root must be an object.")
    out: dict[str, dict[str, Any]] = {
        "needs": {},
        "files": {},
        "symbols": {},
        "fileSymbols": {},
    }
    raw_needs = data.get("needs")
    if isinstance(raw_needs, dict):
        for key, value in raw_needs.items():
            if isinstance(value, dict):
                value = value.get("url")
            if (
                isinstance(key, str)
                and key
                and isinstance(value, str)
                and value
            ):
                out["needs"][key] = value
    raw_files = data.get("files")
    if isinstance(raw_files, dict):
        for file_path, entry in raw_files.items():
            if not isinstance(file_path, str) or not file_path:
                continue
            if isinstance(entry, str) and entry:
                out["files"][file_path] = {"url": entry}
            elif isinstance(entry, dict):
                mapped: dict[str, str] = {}
                for field in ("url", "source"):
                    value = entry.get(field)
                    if isinstance(value, str) and value:
                        mapped[field] = value
                if mapped:
                    out["files"][file_path] = mapped
    raw_symbols = data.get("symbols")
    if isinstance(raw_symbols, dict):
        for name, value in raw_symbols.items():
            if isinstance(value, dict):
                value = value.get("url")
            if (
                isinstance(name, str)
                and name
                and isinstance(value, str)
                and value
            ):
                out["symbols"][name] = value
    raw_file_symbols = data.get("file_symbols")
    if raw_file_symbols is None:
        raw_file_symbols = data.get("fileSymbols")
    if isinstance(raw_file_symbols, dict):
        for key, value in raw_file_symbols.items():
            if isinstance(value, dict):
                value = value.get("url")
            if (
                isinstance(key, str)
                and key
                and isinstance(value, str)
                and value
            ):
                out["fileSymbols"][key] = value
    if isinstance(entries, list):
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise TypeError(f"External link entry {idx} must be an object.")
            kind = str(entry.get("kind") or entry.get("type") or "").lower()
            url = entry.get("url")
            if not isinstance(url, str) or not url:
                raise ValueError(
                    f"External link entry {idx} requires a string 'url'."
                )
            if kind in ("need", "needs"):
                key = entry.get("id") or entry.get("need_id")
                if not isinstance(key, str) or not key:
                    raise ValueError(
                        f"External link entry {idx} requires an 'id'."
                    )
                out["needs"][key] = url
            elif kind in ("file", "source", "component"):
                file_path = entry.get("path") or entry.get("id")
                if not isinstance(file_path, str) or not file_path:
                    raise ValueError(
                        f"External link entry {idx} requires a 'path'."
                    )
                mapped = out["files"].setdefault(file_path, {})
                mapped["url"] = url
                source = entry.get("source")
                if isinstance(source, str) and source:
                    mapped["source"] = source
            elif kind in ("symbol", "file_symbol", "file-symbol"):
                name = entry.get("symbol") or entry.get("name")
                if not isinstance(name, str) or not name:
                    raise ValueError(
                        f"External link entry {idx} requires a 'symbol'."
                    )
                file_path = entry.get("path")
                if kind == "symbol" and not file_path:
                    out["symbols"][name] = url
                else:
                    if not isinstance(file_path, str) or not file_path:
                        raise ValueError(
                            f"External link entry {idx} requires a 'path'."
                        )
                    out["fileSymbols"][f"{file_path}::{name}"] = url
            else:
                raise ValueError(
                    f"Unsupported external link kind '{kind}' in entry {idx}."
                )
    return {key: dict(sorted(value.items())) for key, value in out.items()}


def _find_build_file(
    target_repo: Path, filename: str, preferred_parts: tuple[str, ...]
) -> Path | None:
    """Find a generated map nested under <target>/build/."""
    build_dir = target_repo / "build"
    if not build_dir.is_dir():
        return None
    try:
        candidates = [
            path for path in build_dir.rglob(filename) if path.is_file()
        ]
    except OSError:
        return None
    if not candidates:
        return None

    def score(path: Path) -> int:
        try:
            rel_parts = path.relative_to(build_dir).parts[:-1]
        except ValueError:
            rel_parts = path.parts[:-1]
        value = 0
        if (
            preferred_parts
            and rel_parts
            and (rel_parts[-1] == preferred_parts[-1])
        ):
            value += 100
        for part in preferred_parts:
            if part in rel_parts:
                value += 20
        if "docs" in rel_parts:
            value += 10
        if "formal" in rel_parts:
            value -= 5
        return value

    candidates.sort(key=lambda path: (-score(path), path.as_posix()))
    return candidates[0]


def _build_external_links_data(
    target_repo: Path,
    *,
    needs_json: Path | None,
    sphinx_html_base: str | None,
    doxygen_tagfile: Path | None,
    doxygen_links_json: Path | None,
    doxygen_html_base: str | None,
    external_links: Path | None,
) -> dict[str, Any]:
    """Build the external link maps written to air-link-data.js."""
    if doxygen_tagfile is not None and doxygen_links_json is not None:
        raise ValueError(
            "Use either --doxygen-tagfile or --doxygen-links-json, not both."
        )
    needs_path = needs_json
    if needs_path is None:
        needs_path = _find_build_file(
            target_repo, "needs.json", ("docs", "needs")
        )
    elif not needs_path.is_file():
        display = format_display_path(needs_path, base=target_repo)
        raise FileNotFoundError(f"needs.json not found: {display}")
    if doxygen_tagfile is not None and not doxygen_tagfile.is_file():
        display = format_display_path(doxygen_tagfile, base=target_repo)
        raise FileNotFoundError(f"Doxygen tagfile not found: {display}")
    if doxygen_links_json is not None and not doxygen_links_json.is_file():
        display = format_display_path(doxygen_links_json, base=target_repo)
        raise FileNotFoundError(f"Doxygen links JSON not found: {display}")
    links_path = doxygen_links_json
    if doxygen_tagfile is None and links_path is None:
        links_path = _find_build_file(
            target_repo, "links.json", ("docs", "doxygen")
        )
    if external_links is not None and not external_links.is_file():
        display = format_display_path(external_links, base=target_repo)
        raise FileNotFoundError(f"External links manifest not found: {display}")

    sphinx_base = (
        sphinx_html_base
        if sphinx_html_base is not None
        else DEFAULT_SPHINX_HTML_BASE
    )
    doxygen_base = (
        doxygen_html_base
        if doxygen_html_base is not None
        else DEFAULT_DOXYGEN_HTML_BASE
    )
    data: dict[str, Any] = {
        "needs": {},
        "files": {},
        "symbols": {},
        "fileSymbols": {},
    }
    if needs_path is not None:
        data["needs"] = _build_needs_map(needs_path, sphinx_base)
    if doxygen_tagfile is not None:
        raw = _build_doxygen_tagfile_data(doxygen_tagfile, target_repo)
        data.update(_prefix_doxygen_data(raw, doxygen_base))
    elif links_path is not None:
        raw = _load_json_object(links_path, "Doxygen links")
        data.update(_prefix_doxygen_data(raw, doxygen_base))
    if external_links is not None:
        manifest = _normalize_external_manifest(external_links)
        data["needs"].update(manifest["needs"])
        for file_path, entry in manifest["files"].items():
            existing = data["files"].get(file_path, {})
            existing.update(entry)
            data["files"][file_path] = existing
        data["symbols"].update(manifest["symbols"])
        data["fileSymbols"].update(manifest["fileSymbols"])
    return {key: dict(sorted(value.items())) for key, value in data.items()}


def _write_external_link_data_js(out_dir: Path, data: dict[str, Any]) -> None:
    text = (
        "// Generated disposable AIR external link data — do not commit.\n"
        f"window.AIR_EXTERNAL_LINKS = {_safe_js_json(data)};\n"
    )
    (out_dir / "air-link-data.js").write_text(text, encoding="utf-8")


def _sanitize_home_path(text: str) -> str:
    home_expanded = os.path.expanduser("~")
    if os.path.isabs(home_expanded):
        home_raw = os.path.abspath(home_expanded)
        home_resolved = str(Path(home_raw).resolve(strict=False))
        for candidate in (home_resolved, home_raw):
            if candidate and candidate != os.sep and candidate in text:
                text = text.replace(candidate, "~")
    return text


def _serialize_raaml_render_results(
    results: list[Any],
) -> dict[str, dict[str, Any]]:
    payload: dict[str, dict[str, Any]] = {}
    for res in results:
        payload[res.analysis_id] = {
            "analysis_id": res.analysis_id,
            "analysis_type": res.analysis_type,
            "yaml_path": res.yaml_path,
            "standalone_rel_path": res.standalone_rel_path,
            "embedded_style": res.embedded_style,
            "embedded_diagram_html": res.embedded_diagram_html,
            "embedded_legend_html": res.embedded_legend_html,
            "embedded_info_html": res.embedded_info_html,
            "metadata": dict(res.metadata or {}),
            "transfer_standalone_paths": dict(
                res.transfer_standalone_paths or {}
            ),
        }
    return payload


def _git_config_value(repo: Path, key: str) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}
    }
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "config", "--get", key],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
    except OSError:
        return ""
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def resolve_git_reviewer(
    repo: Path,
    yaml_data: dict[str, Any],
    *,
    name_override: str | None = None,
    email_override: str | None = None,
) -> dict[str, str]:
    """Resolve reviewer {name, email} from CLI, Git config, or YAML."""
    rev = yaml_data.get("review") or {}
    yaml_actor = rev.get("reviewer") if isinstance(rev, dict) else None
    yaml_name = (
        yaml_actor.get("name", "").strip()
        if isinstance(yaml_actor, dict)
        and isinstance(yaml_actor.get("name"), str)
        else ""
    )
    yaml_email = (
        yaml_actor.get("email", "").strip()
        if isinstance(yaml_actor, dict)
        and isinstance(yaml_actor.get("email"), str)
        else ""
    )

    name = (
        name_override.strip()
        if isinstance(name_override, str) and name_override.strip()
        else (_git_config_value(repo, "user.name") or yaml_name)
    )
    email = (
        email_override.strip()
        if isinstance(email_override, str) and email_override.strip()
        else (_git_config_value(repo, "user.email") or yaml_email)
    )
    return {"name": name, "email": email}


def infer_repo_root(review_yaml: Path) -> Path:
    """Infer target repository root from `<target>/docs/70-validation/air/`."""
    resolved = review_yaml.resolve()
    parts = resolved.parts
    for idx in range(len(parts) - 3):
        if parts[idx : idx + 3] == ("docs", "70-validation", "air"):
            return Path(*parts[:idx])
    return resolved.parent


def format_display_path(path: Path | str, base: Path | None = None) -> str:
    """Format a path relative to base or ~ without paths below $HOME."""
    p = path if isinstance(path, Path) else Path(path)
    if not p.is_absolute():
        return p.as_posix()

    raw = Path(os.path.abspath(str(p)))
    resolved = raw.resolve(strict=False)

    if base is not None:
        base_raw = Path(os.path.abspath(str(base)))
        base_resolved = base_raw.resolve(strict=False)
        for cand, root in (
            (raw, base_raw),
            (raw, base_resolved),
            (resolved, base_resolved),
        ):
            try:
                rel = cand.relative_to(root)
                return "." if rel == Path(".") else rel.as_posix()
            except ValueError:
                pass

    home_expanded = os.path.expanduser("~")
    if os.path.isabs(home_expanded):
        home_raw = Path(os.path.abspath(home_expanded))
        home_resolved = home_raw.resolve(strict=False)
        if home_raw != Path(home_raw.anchor):
            for cand, root in (
                (raw, home_raw),
                (raw, home_resolved),
                (resolved, home_resolved),
            ):
                try:
                    rel = cand.relative_to(root)
                    return "~" if rel == Path(".") else f"~/{rel.as_posix()}"
                except ValueError:
                    pass

    return raw.as_posix()


def ensure_validation_dir(repo: Path) -> Path:
    """Ensure `<target>/docs/70-validation/air/index.md` exists."""
    val_dir = repo / "docs" / "70-validation" / "air"
    val_dir.mkdir(parents=True, exist_ok=True)
    idx_file = val_dir / "index.md"
    if not idx_file.exists() and VALIDATION_INDEX_TEMPLATE.is_file():
        shutil.copyfile(VALIDATION_INDEX_TEMPLATE, idx_file)
    return val_dir


def check_validation_index_stale(repo: Path) -> str | None:
    """Return a stale-index notice when the existing index differs."""
    idx_file = repo / "docs" / "70-validation" / "air" / "index.md"
    if not idx_file.is_file() or not VALIDATION_INDEX_TEMPLATE.is_file():
        return None
    if idx_file.read_bytes() == VALIDATION_INDEX_TEMPLATE.read_bytes():
        return None
    return (
        "Stale validation index: docs/70-validation/air/index.md differs "
        "from assets/templates/validation-air-index.md; review and sync it "
        "manually."
    )


def _safe_js_json(payload: Any) -> str:
    raw = json.dumps(payload, indent=2, ensure_ascii=True)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e")


def _write_review_data_js(out_dir: Path, bootstrap: dict[str, Any]) -> None:
    data_js = (
        "// Generated disposable AIR review payload — do not commit.\n"
        f"window.AIR_BOOTSTRAP = {_safe_js_json(bootstrap)};\n"
    )
    (out_dir / "review-data.js").write_text(data_js, encoding="utf-8")


def validate_save_filename(filename: str) -> str:
    """Validate one canonical YAML filename for docs/70-validation/air/."""
    if not isinstance(filename, str):
        raise TypeError("Filename must be a string.")
    name = filename.strip()
    if (
        not name
        or "/" in name
        or "\\" in name
        or ".." in name
        or not SAFE_YAML_FILENAME_RE.match(name)
    ):
        raise ValueError(
            "Filename must be a plain .yaml or .yml name without path parts."
        )
    return name


def resolve_save_target(validation_dir: Path, filename: str) -> Path:
    """Resolve and verify target path strictly inside docs/70-validation/air."""
    safe_name = validate_save_filename(filename)
    validation_dir.mkdir(parents=True, exist_ok=True)
    val_root = validation_dir.resolve()
    candidate = val_root / safe_name
    if candidate.is_symlink():
        raise ValueError("Refusing to write through a symbolic link.")
    resolved = candidate.resolve(strict=False)
    if resolved.parent != val_root:
        raise ValueError("Target YAML path escapes docs/70-validation/air/.")
    return resolved


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".air-save-", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _sync_bundled_review_data(
    app_dir: Path, filename: str, yaml_text: str
) -> None:
    """Keep offline review-data.js aligned with the latest saved YAML."""
    data_path = app_dir / "review-data.js"
    if not data_path.is_file():
        return
    raw = data_path.read_text(encoding="utf-8")
    match = re.search(
        r"window\.AIR_BOOTSTRAP\s*=\s*(\{.*\});", raw, flags=re.DOTALL
    )
    if not match:
        return
    try:
        bootstrap = json.loads(match.group(1))
    except json.JSONDecodeError:
        return
    if not isinstance(bootstrap, dict):
        return
    bootstrap.pop("saveEndpoint", None)
    bootstrap.pop("saveToken", None)
    bootstrap["sourceFilename"] = filename
    bootstrap["reviewYaml"] = yaml_text
    _write_review_data_js(app_dir, bootstrap)


def create_review_server(
    app_dir: Path,
    validation_dir: Path,
    *,
    port: int = 0,
    repo: Path | None = None,
    skip_validate: bool = False,
    strict_app: bool = False,
    token: str | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    """Create a loopback-only (127.0.0.1) HTTP server for direct YAML saves."""
    if not isinstance(port, int) or port < 0 or port > 65535:
        raise ValueError("Port must be an integer between 0 and 65535.")

    app_root = app_dir.resolve()
    val_root = validation_dir.resolve()
    val_root.mkdir(parents=True, exist_ok=True)
    session_token = token if token is not None else secrets.token_hex(16)
    write_lock = threading.Lock()

    class _AirReviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = (json.dumps(payload, ensure_ascii=True) + "\n").encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(
            self, status: int, content_type: str, body: bytes
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _host_allowed(self) -> bool:
            host_hdr = (self.headers.get("Host") or "").strip()
            if not host_hdr:
                return True
            host_only = host_hdr.split(":", 1)[0]
            return host_only == SERVE_HOST

        def do_GET(self) -> None:
            if not self._host_allowed():
                self._send_json(
                    403, {"ok": False, "error": "Host header not allowed."}
                )
                return

            req_path = urllib.parse.urlsplit(self.path).path
            if req_path in ("", "/"):
                req_path = "/index.html"

            if req_path == "/review-data.js":
                data_file = app_root / "review-data.js"
                if not data_file.is_file():
                    self._send_json(
                        404, {"ok": False, "error": "review-data.js not found."}
                    )
                    return
                with write_lock:
                    base_js = data_file.read_text(encoding="utf-8")
                injected = (
                    f"{base_js}"
                    f"window.AIR_BOOTSTRAP.saveEndpoint = "
                    f"{json.dumps(SAVE_ENDPOINT)};\n"
                    f"window.AIR_BOOTSTRAP.saveToken = "
                    f"{json.dumps(session_token)};\n"
                ).encode()
                self._send_bytes(
                    200, "application/javascript; charset=utf-8", injected
                )
                return

            rel = urllib.parse.unquote(req_path.lstrip("/"))
            if not rel or ".." in Path(rel).parts:
                self._send_json(404, {"ok": False, "error": "Not found."})
                return
            candidate = app_root / rel
            if candidate.is_symlink():
                self._send_json(404, {"ok": False, "error": "Not found."})
                return
            try:
                resolved = candidate.resolve(strict=True)
                resolved.relative_to(app_root)
            except (FileNotFoundError, ValueError):
                self._send_json(404, {"ok": False, "error": "Not found."})
                return
            if not resolved.is_file():
                self._send_json(404, {"ok": False, "error": "Not found."})
                return
            ctype = MIME_TYPES.get(
                resolved.suffix.lower(), "application/octet-stream"
            )
            self._send_bytes(200, ctype, resolved.read_bytes())

        def do_POST(self) -> None:
            if not self._host_allowed():
                self._send_json(
                    403, {"ok": False, "error": "Host header not allowed."}
                )
                return

            req_path = urllib.parse.urlsplit(self.path).path
            if req_path != SAVE_ENDPOINT:
                self._send_json(404, {"ok": False, "error": "Not found."})
                return

            provided = (self.headers.get("X-AIR-Token") or "").strip()
            if not hmac.compare_digest(provided, session_token):
                self._send_json(
                    403, {"ok": False, "error": "Invalid save token."}
                )
                return

            raw_len = self.headers.get("Content-Length")
            try:
                length = int(raw_len) if raw_len is not None else -1
            except ValueError:
                length = -1
            if length <= 0:
                self._send_json(
                    400, {"ok": False, "error": "Missing request body."}
                )
                return
            if length > MAX_SAVE_BYTES:
                self._send_json(
                    413, {"ok": False, "error": "YAML payload is too large."}
                )
                return

            raw_body = self.rfile.read(length)
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(
                    400, {"ok": False, "error": f"Invalid JSON body: {exc}"}
                )
                return
            if not isinstance(payload, dict):
                self._send_json(
                    400, {"ok": False, "error": "JSON body must be an object."}
                )
                return

            yaml_text = payload.get("yaml")
            if not isinstance(yaml_text, str) or not yaml_text.strip():
                self._send_json(
                    400, {"ok": False, "error": "Field 'yaml' is required."}
                )
                return

            try:
                target = resolve_save_target(
                    val_root, payload.get("filename", "")
                )
            except (TypeError, ValueError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return

            try:
                compat_errors = check_browser_yaml_compatibility(yaml_text)
            except yaml.YAMLError as exc:
                self._send_json(
                    400, {"ok": False, "error": f"Malformed YAML: {exc}"}
                )
                return
            if compat_errors:
                self._send_json(
                    400,
                    {
                        "ok": False,
                        "error": (
                            "Browser-incompatible YAML: "
                            + "; ".join(compat_errors)
                        ),
                    },
                )
                return

            try:
                parsed = yaml.safe_load(yaml_text)
            except yaml.YAMLError as exc:
                self._send_json(
                    400, {"ok": False, "error": f"Malformed YAML: {exc}"}
                )
                return
            if not isinstance(parsed, dict):
                self._send_json(
                    400,
                    {"ok": False, "error": "Review YAML root must be a map."},
                )
                return

            save_warnings: list[str] = []
            if not skip_validate:
                if repo is not None and not Path(repo).resolve().is_dir():
                    display_repo = format_display_path(repo)
                    self._send_json(
                        400,
                        {
                            "ok": False,
                            "error": (
                                f"Repository directory not found: "
                                f"{display_repo}"
                            ),
                        },
                    )
                    return
                validator = _load_validator()
                try:
                    findings = validator.validate_review_data(parsed, repo=repo)
                except OSError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return
                validation_errors = [
                    f for f in findings if f.severity == "error"
                ]
                for finding in findings:
                    if finding.severity == "error":
                        continue
                    warning = (
                        f"{finding.location}: [{finding.code}] "
                        f"{finding.message}"
                    )
                    save_warnings.append(warning)
                    print(f"notice: {warning}", file=sys.stderr)
                if validation_errors:
                    details = "; ".join(
                        f"{f.location} [{f.code}]: {f.message}"
                        for f in validation_errors
                    )
                    err_msg = f"Review YAML validation failed: {details}"
                    self._send_json(400, {"ok": False, "error": err_msg})
                    return

            if strict_app:
                mermaid_notices = find_unsupported_mermaid_diagrams(parsed)
                if mermaid_notices:
                    self._send_json(
                        400,
                        {
                            "ok": False,
                            "error": (
                                "Unsupported Mermaid diagram headers "
                                "(--strict-app): " + "; ".join(mermaid_notices)
                            ),
                        },
                    )
                    return
                lint_mod = _load_lint_diagrams()
                try:
                    lint_findings = lint_mod.lint_review_diagrams(parsed)
                except RuntimeError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return
                lint_errors = [
                    f for f in lint_findings if f.severity == "error"
                ]
                if lint_errors:
                    details = "; ".join(
                        f"{f.location}: [{f.code}] {f.message}"
                        for f in lint_errors
                    )
                    self._send_json(
                        400,
                        {
                            "ok": False,
                            "error": (
                                "Mermaid diagram lint failed (--strict-app): "
                                + details
                            ),
                        },
                    )
                    return
                for finding in lint_findings:
                    if finding.severity == "error":
                        continue
                    warning = (
                        f"{finding.location}: [{finding.code}] "
                        f"{finding.message}"
                    )
                    save_warnings.append(warning)
                    print(f"notice: {warning}", file=sys.stderr)

            with write_lock:
                _atomic_write_text(target, yaml_text)
                _sync_bundled_review_data(app_root, target.name, yaml_text)

            response_payload: dict[str, Any] = {
                "ok": True,
                "filename": target.name,
                "path": f"{TARGET_YAML_DIR}/{target.name}",
            }
            if save_warnings:
                response_payload["warnings"] = save_warnings
            self._send_json(200, response_payload)

    server = ThreadingHTTPServer((SERVE_HOST, port), _AirReviewHandler)
    return server, session_token


def serve_app(
    app_dir: Path,
    validation_dir: Path,
    *,
    port: int = 0,
    repo: Path | None = None,
    skip_validate: bool = False,
    strict_app: bool = False,
) -> int:
    """Serve the generated AIR review app on 127.0.0.1 until interrupted."""
    server, _token = create_review_server(
        app_dir,
        validation_dir,
        port=port,
        repo=repo,
        skip_validate=skip_validate,
        strict_app=strict_app,
    )
    bound_host, bound_port = server.server_address[:2]
    print(f"Serving AIR review app at http://{bound_host}:{bound_port}/")
    print(f"Direct YAML saves write into: {TARGET_YAML_DIR}/")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def generate_app(
    review_yaml: Path,
    *,
    repo: Path | None = None,
    output_dir: Path | None = None,
    reviewer_name: str | None = None,
    reviewer_email: str | None = None,
    skip_validate: bool = False,
    ensure_val_dir: bool = False,
    strict_app: bool = False,
    notices: list[str] | None = None,
    raaml_bin: Path | str | None = None,
    raaml_backend: Any | None = None,
    needs_json: Path | None = None,
    sphinx_html_base: str | None = None,
    doxygen_tagfile: Path | None = None,
    doxygen_links_json: Path | None = None,
    doxygen_html_base: str | None = None,
    external_links: Path | None = None,
) -> Path:
    """Generate offline HTML review app into `<target>/build/air/`."""
    yaml_path = review_yaml.resolve()
    target_repo = (
        repo.resolve() if repo is not None else infer_repo_root(yaml_path)
    )
    display_yaml = format_display_path(yaml_path, base=target_repo)
    if not yaml_path.is_file():
        raise FileNotFoundError(f"Review YAML not found: {display_yaml}")

    yaml_text = yaml_path.read_text(encoding="utf-8")
    try:
        compat_errors = check_browser_yaml_compatibility(yaml_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Malformed YAML in {display_yaml}: {exc}") from exc
    if compat_errors:
        raise ValueError(
            "Browser-incompatible YAML in "
            f"{display_yaml}: {'; '.join(compat_errors)}"
        )

    try:
        yaml_data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Malformed YAML in {display_yaml}: {exc}") from exc
    if not isinstance(yaml_data, dict):
        raise TypeError("Review YAML root must be a mapping.")

    if not skip_validate:
        if repo is not None and not Path(repo).resolve().is_dir():
            display_repo = format_display_path(repo)
            raise FileNotFoundError(
                f"Repository directory not found: {display_repo}"
            )
        validator = _load_validator()
        findings = validator.validate_review_data(yaml_data, repo=repo)
        for finding in findings:
            if finding.severity == "error":
                continue
            note = (
                "Review YAML validation warning: "
                f"{finding.location}: [{finding.code}] {finding.message}"
            )
            if notices is not None:
                notices.append(note)
            print(f"notice: {note}", file=sys.stderr)
        validation_errors = [f for f in findings if f.severity == "error"]
        if validation_errors:
            details = "; ".join(
                f"{f.location} [{f.code}]: {f.message}"
                for f in validation_errors
            )
            raise ValueError(f"Review YAML validation failed: {details}")

    mermaid_notices = find_unsupported_mermaid_diagrams(yaml_data)
    if mermaid_notices:
        if strict_app:
            raise ValueError(
                "Unsupported Mermaid diagram headers (--strict-app): "
                + "; ".join(mermaid_notices)
            )
        if notices is not None:
            notices.extend(mermaid_notices)
        for note in mermaid_notices:
            print(f"notice: {note}", file=sys.stderr)

    if strict_app:
        lint_mod = _load_lint_diagrams()
        lint_findings = lint_mod.lint_review_diagrams(yaml_data)
        lint_errors = [f for f in lint_findings if f.severity == "error"]
        if lint_errors:
            details = "; ".join(
                f"{f.location}: [{f.code}] {f.message}" for f in lint_errors
            )
            raise ValueError(
                "Mermaid diagram lint failed (--strict-app): " + details
            )
        for finding in lint_findings:
            if finding.severity == "error":
                continue
            note = (
                "Mermaid diagram lint warning: "
                f"{finding.location}: [{finding.code}] {finding.message}"
            )
            if notices is not None:
                notices.append(note)
            print(f"notice: {note}", file=sys.stderr)

    external_link_data = _build_external_links_data(
        target_repo,
        needs_json=needs_json,
        sphinx_html_base=sphinx_html_base,
        doxygen_tagfile=doxygen_tagfile,
        doxygen_links_json=doxygen_links_json,
        doxygen_html_base=doxygen_html_base,
        external_links=external_links,
    )

    out_dir = (
        output_dir.resolve()
        if output_dir is not None
        else (target_repo / "build" / "air")
    )

    raaml_entries = list(yaml_data.get("raaml_analyses") or [])
    raaml_render_results: list[Any] = []
    raaml_mod = None
    if raaml_entries:
        raaml_mod = _load_raaml_integration()
        raaml_render_results = raaml_mod.render_review_raaml_analyses(
            yaml_data,
            target_repo,
            out_dir=None,
            backend=raaml_backend,
            raaml_bin=raaml_bin,
            ensure_validation_dir=ensure_val_dir,
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    raaml_out_dir = out_dir / "raaml"
    if (
        raaml_out_dir.exists()
        and not raaml_out_dir.is_symlink()
        and raaml_out_dir.is_dir()
    ):
        shutil.rmtree(raaml_out_dir)

    if raaml_render_results and raaml_mod is not None:
        raaml_mod.write_raaml_standalone_html(raaml_render_results, out_dir)

    if ensure_val_dir:
        ensure_validation_dir(target_repo)
        stale_notice = check_validation_index_stale(target_repo)
        if stale_notice:
            if notices is not None:
                notices.append(stale_notice)
            print(f"notice: {stale_notice}", file=sys.stderr)

    git_reviewer = resolve_git_reviewer(
        target_repo,
        yaml_data,
        name_override=reviewer_name,
        email_override=reviewer_email,
    )

    for fname in STATIC_ASSETS:
        src = TEMPLATE_APP_DIR / fname
        if not src.is_file():
            display_src = format_display_path(src, base=REPO_ROOT)
            raise FileNotFoundError(f"Missing template asset: {display_src}")
        shutil.copyfile(src, out_dir / fname)

    vendor_tags: list[str] = []
    vendor_src = TEMPLATE_APP_DIR / "vendor"
    if vendor_src.is_dir():
        vendor_dst = out_dir / "vendor"
        vendor_dst.mkdir(parents=True, exist_ok=True)
        for vfile in sorted(vendor_src.glob("*.js")):
            shutil.copyfile(vfile, vendor_dst / vfile.name)
            vendor_tags.append(f'  <script src="vendor/{vfile.name}"></script>')

    index_tpl = (TEMPLATE_APP_DIR / "index.html").read_text(encoding="utf-8")
    vendor_block = "\n".join(vendor_tags)
    index_rendered = index_tpl.replace(
        "  <!-- AIR_VENDOR_SCRIPTS -->", vendor_block
    )
    (out_dir / "index.html").write_text(index_rendered, encoding="utf-8")

    generated_at = (
        datetime.datetime.now(datetime.UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    bootstrap = {
        "appTemplateVersion": APP_TEMPLATE_VERSION,
        "generatedAt": generated_at,
        "targetYamlDir": TARGET_YAML_DIR,
        "sourceFilename": yaml_path.name,
        "gitReviewer": git_reviewer,
        "reviewYaml": yaml_text,
        "raamlAnalyses": _serialize_raaml_render_results(raaml_render_results),
    }
    _write_review_data_js(out_dir, bootstrap)
    _write_external_link_data_js(out_dir, external_link_data)

    return out_dir / "index.html"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for generating the offline AIR HTML review app."""
    parser = argparse.ArgumentParser(
        description=(
            "Generate the disposable offline AIR HTML5 review app into "
            "<target>/build/air/ from a canonical AIR Review YAML file."
        )
    )
    parser.add_argument(
        "review_yaml",
        type=Path,
        help="Path to the canonical AIR Review YAML file.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Target repository root (inferred from docs/70-validation/air/).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output directory override (defaults to <repo>/build/air/).",
    )
    parser.add_argument(
        "--reviewer-name",
        default=None,
        help="Override pre-filled reviewer name from Git config.",
    )
    parser.add_argument(
        "--reviewer-email",
        default=None,
        help="Override pre-filled reviewer email from Git config.",
    )
    parser.add_argument(
        "--ensure-validation-dir",
        action="store_true",
        help="Create <repo>/docs/70-validation/air/index.md if missing.",
    )
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Skip schema validation before generating HTML.",
    )
    parser.add_argument(
        "--strict-app",
        action="store_true",
        help=(
            "Stop on unsupported Mermaid diagram headers and Mermaid "
            "content lint errors; content checks require Node.js."
        ),
    )
    parser.add_argument(
        "--raaml-bin",
        type=Path,
        default=None,
        help="Optional path to the raaml executable for RAAML HTML generation.",
    )
    parser.add_argument(
        "--needs-json",
        type=Path,
        default=None,
        help=(
            "Optional Sphinx-Needs needs.json path. When omitted, the "
            "generator searches under <repo>/build/."
        ),
    )
    parser.add_argument(
        "--sphinx-html-base",
        default=None,
        help=(
            "Relative URL base from build/air/ to Sphinx HTML pages "
            f"(default: {DEFAULT_SPHINX_HTML_BASE})."
        ),
    )
    doxygen_group = parser.add_mutually_exclusive_group()
    doxygen_group.add_argument(
        "--doxygen-tagfile",
        type=Path,
        default=None,
        help=(
            "Optional Doxygen tagfile path. When omitted, the generator "
            "searches for build/**/links.json."
        ),
    )
    doxygen_group.add_argument(
        "--doxygen-links-json",
        type=Path,
        default=None,
        help="Optional Doxygen links.json path from doxygen_links.py.",
    )
    parser.add_argument(
        "--doxygen-html-base",
        default=None,
        help=(
            "Relative URL base from build/air/ to Doxygen HTML pages "
            f"(default: {DEFAULT_DOXYGEN_HTML_BASE})."
        ),
    )
    parser.add_argument(
        "--external-links",
        type=Path,
        default=None,
        help="Optional generic external link manifest JSON path.",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help=(
            "Serve build/air/ on 127.0.0.1 and save exported YAML directly "
            "into docs/70-validation/air/ without a file dialog."
        ),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="TCP port for --serve on 127.0.0.1 (0 selects a free port).",
    )
    args = parser.parse_args(argv)

    try:
        index_path = generate_app(
            args.review_yaml,
            repo=args.repo,
            output_dir=args.output,
            reviewer_name=args.reviewer_name,
            reviewer_email=args.reviewer_email,
            skip_validate=args.skip_validate,
            ensure_val_dir=args.ensure_validation_dir or args.serve,
            strict_app=args.strict_app,
            raaml_bin=args.raaml_bin,
            needs_json=args.needs_json,
            sphinx_html_base=args.sphinx_html_base,
            doxygen_tagfile=args.doxygen_tagfile,
            doxygen_links_json=args.doxygen_links_json,
            doxygen_html_base=args.doxygen_html_base,
            external_links=args.external_links,
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"error: {_sanitize_home_path(str(exc))}", file=sys.stderr)
        return 1

    yaml_path = args.review_yaml.resolve()
    target_repo = (
        args.repo.resolve()
        if args.repo is not None
        else infer_repo_root(yaml_path)
    )
    display_index = format_display_path(index_path, base=target_repo)
    print(f"Generated offline AIR review app: {display_index}")
    print(f"Target YAML directory: {TARGET_YAML_DIR}/")

    if args.serve:
        val_dir = ensure_validation_dir(target_repo)
        try:
            return serve_app(
                index_path.parent,
                val_dir,
                port=args.port,
                repo=args.repo,
                skip_validate=args.skip_validate,
                strict_app=args.strict_app,
            )
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
