#!/usr/bin/env python3
##
# @file     validate_review.py
# @brief    Validate AIR Review YAML files against JSON Schema and model rules
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Validate AIR Review YAML schema, referential integrity, and transitions."""

# need:: COMP_SCHEMA_0001

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_PATH = (
    REPO_ROOT / "assets" / "schemas" / "air-review.schema.json"
)

APPROVABLE_DISPOSITIONS = frozenset(
    {
        "accept_existing",
        "change_to_option",
        "custom_solution",
        "not_applicable",
    }
)
ACTIVE_EXPANSION_STATUSES = frozenset({"pending", "in_progress"})
ISO_DATETIME_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$"
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LINE_RANGE_RE = re.compile(r"^[1-9][0-9]*(-[1-9][0-9]*)?$")
SYMBOL_NAME_RE = re.compile(r"^\S(?:[^\r\n]*\S)?$")
RAAML_YAML_DIR = "docs/70-validation/raaml"
RAAML_EXPANSION_TYPE_MAP = {"fta": "raaml_fta", "fmea": "raaml_fmea"}


@dataclass(frozen=True)
class ValidationFinding:
    """Single validation finding with location, code, message, and severity."""

    location: str
    code: str
    message: str
    severity: str = "error"


def _parse_version_tuple(version: str) -> tuple[int, int, int]:
    parts = [int(part) for part in version.split(".")]
    return (parts[0], parts[1], parts[2] if len(parts) > 2 else 0)


def _is_valid_iso_datetime(value: Any) -> bool:
    if not isinstance(value, str) or not ISO_DATETIME_RE.fullmatch(value):
        return False
    norm = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        datetime.datetime.fromisoformat(norm)
    except ValueError:
        return False
    return True


def _check_datetime_field(
    value: Any, location: str, findings: list[ValidationFinding]
) -> None:
    if value is not None and not _is_valid_iso_datetime(value):
        findings.append(
            ValidationFinding(
                location,
                "invalid_datetime",
                f"Invalid ISO-8601 date-time string '{value}'.",
            )
        )


def _parse_valid_line_range(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, str) or not LINE_RANGE_RE.fullmatch(value):
        return None
    parts = value.split("-")
    start = int(parts[0])
    end = int(parts[1]) if len(parts) == 2 else start
    if end < start:
        return None
    return (start, end)


def _check_line_range(
    value: Any, location: str, findings: list[ValidationFinding]
) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not LINE_RANGE_RE.fullmatch(value):
        findings.append(
            ValidationFinding(
                location,
                "invalid_line_range",
                (
                    f"Invalid line range '{value}'; use one 1-based range "
                    "'N' or 'N-M'."
                ),
            )
        )
        return
    parts = value.split("-")
    start = int(parts[0])
    end = int(parts[1]) if len(parts) == 2 else start
    if end < start:
        findings.append(
            ValidationFinding(
                location,
                "invalid_line_range",
                (
                    f"Line range '{value}' has start ({start}) > end ({end}); "
                    "start must be <= end."
                ),
            )
        )


def _check_repo_target(
    entry: dict[str, Any],
    loc: str,
    repo_root: Path,
    line_cache: dict[Path, int],
    findings: list[ValidationFinding],
    *,
    check_blank: bool = True,
) -> None:
    raw_path = entry.get("path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        if check_blank:
            findings.append(
                ValidationFinding(
                    f"{loc}.path",
                    "blank_evidence_path",
                    "Repository path must not be blank.",
                )
            )
        return

    rel_path = Path(raw_path)
    if rel_path.is_absolute():
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "path_outside_repo",
                f"Path '{raw_path}' must be relative to the target repository.",
            )
        )
        return

    try:
        resolved = (repo_root / rel_path).resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "invalid_repo_path",
                f"Path '{raw_path}' cannot be resolved in repository: {exc}.",
            )
        )
        return

    if not resolved.is_relative_to(repo_root):
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "path_outside_repo",
                f"Path '{raw_path}' escapes target repository root.",
            )
        )
        return

    try:
        resolved = (repo_root / rel_path).resolve(strict=True)
    except FileNotFoundError:
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "missing_repo_path",
                f"Path '{raw_path}' does not exist in target repository.",
            )
        )
        return
    except (OSError, ValueError, RuntimeError) as exc:
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "invalid_repo_path",
                f"Path '{raw_path}' cannot be resolved in repository: {exc}.",
            )
        )
        return

    if not resolved.is_relative_to(repo_root):
        findings.append(
            ValidationFinding(
                f"{loc}.path",
                "path_outside_repo",
                f"Path '{raw_path}' escapes target repository root.",
            )
        )
        return

    lines_val = entry.get("lines")
    parsed_range = _parse_valid_line_range(lines_val)
    if parsed_range is None:
        return

    if not resolved.is_file():
        findings.append(
            ValidationFinding(
                f"{loc}.lines",
                "line_range_on_directory",
                (
                    f"Line range '{lines_val}' cannot apply to non-file path "
                    f"'{raw_path}'."
                ),
            )
        )
        return

    if resolved not in line_cache:
        try:
            text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            findings.append(
                ValidationFinding(
                    f"{loc}.path",
                    "invalid_repo_path",
                    f"Path '{raw_path}' cannot be read in repository: {exc}.",
                )
            )
            return
        line_cache[resolved] = len(text.splitlines())
    line_count = line_cache[resolved]
    _start, end = parsed_range
    if end > line_count:
        findings.append(
            ValidationFinding(
                f"{loc}.lines",
                "line_range_out_of_bounds",
                (
                    f"Line range '{lines_val}' exceeds line limit of "
                    f"'{raw_path}' ({line_count} lines)."
                ),
            )
        )


def _check_repo_evidence(
    data: dict[str, Any],
    repo_root: Path,
    findings: list[ValidationFinding],
) -> None:
    line_cache: dict[Path, int] = {}

    for didx, dom in enumerate(data.get("domains", [])):
        for kidx, kc in enumerate(dom.get("knowledge_checks", [])):
            for eidx, ev in enumerate(kc.get("evidence", [])):
                _check_repo_target(
                    ev,
                    f"domains[{didx}].knowledge_checks[{kidx}]"
                    f".evidence[{eidx}]",
                    repo_root,
                    line_cache,
                    findings,
                )

    for didx, dec in enumerate(data.get("decisions", [])):
        for eidx, ev in enumerate(dec.get("evidence", [])):
            _check_repo_target(
                ev,
                f"decisions[{didx}].evidence[{eidx}]",
                repo_root,
                line_cache,
                findings,
            )

    for uidx, unc in enumerate(data.get("uncertainty_register", [])):
        for eidx, ev in enumerate(unc.get("evidence_examined", [])):
            _check_repo_target(
                ev,
                f"uncertainty_register[{uidx}].evidence_examined[{eidx}]",
                repo_root,
                line_cache,
                findings,
            )

    evo = data.get("review_evolution")
    if isinstance(evo, dict):
        for ridx, req in enumerate(evo.get("expansion_requests", [])):
            target = req.get("target")
            if isinstance(target, dict):
                for cidx, ctarget in enumerate(target.get("code_targets", [])):
                    _check_repo_target(
                        ctarget,
                        f"review_evolution.expansion_requests[{ridx}]"
                        f".target.code_targets[{cidx}]",
                        repo_root,
                        line_cache,
                        findings,
                        check_blank=False,
                    )

    for widx, cw in enumerate(data.get("code_walkthroughs", [])):
        for tidx, ctarget in enumerate(cw.get("targets", [])):
            _check_repo_target(
                ctarget,
                f"code_walkthroughs[{widx}].targets[{tidx}]",
                repo_root,
                line_cache,
                findings,
                check_blank=False,
            )
        for aidx, ann in enumerate(cw.get("annotations", [])):
            _check_repo_target(
                ann,
                f"code_walkthroughs[{widx}].annotations[{aidx}]",
                repo_root,
                line_cache,
                findings,
                check_blank=False,
            )

    for ridx, ra in enumerate(data.get("raaml_analyses", [])):
        _check_raaml_repo_file(
            ra.get("yaml_path"),
            f"raaml_analyses[{ridx}].yaml_path",
            repo_root,
            findings,
        )
        for tidx, tpath in enumerate(ra.get("transfer_yaml_paths", [])):
            _check_raaml_repo_file(
                tpath,
                f"raaml_analyses[{ridx}].transfer_yaml_paths[{tidx}]",
                repo_root,
                findings,
            )
        for tidx, ctarget in enumerate(ra.get("targets", [])):
            _check_repo_target(
                ctarget,
                f"raaml_analyses[{ridx}].targets[{tidx}]",
                repo_root,
                line_cache,
                findings,
                check_blank=False,
            )
        for lidx, elink in enumerate(ra.get("element_links", [])):
            if elink.get("target_kind") == "component" and isinstance(
                elink.get("code_target"), dict
            ):
                _check_repo_target(
                    elink["code_target"],
                    f"raaml_analyses[{ridx}].element_links[{lidx}].code_target",
                    repo_root,
                    line_cache,
                    findings,
                    check_blank=False,
                )

    imp = data.get("implementation_verification")
    if isinstance(imp, dict):
        for ridx, rec in enumerate(imp.get("conformance_records", [])):
            for eidx, ev in enumerate(rec.get("evidence", [])):
                _check_repo_target(
                    ev,
                    f"implementation_verification.conformance_records[{ridx}]"
                    f".evidence[{eidx}]",
                    repo_root,
                    line_cache,
                    findings,
                )


def _check_related_components(
    data: dict[str, Any],
    repo_root: Path,
    findings: list[ValidationFinding],
) -> None:
    for didx, dec in enumerate(data.get("decisions", [])):
        if not isinstance(dec, dict):
            continue
        rel = dec.get("relationships")
        if not isinstance(rel, dict):
            continue
        comps = rel.get("related_components", [])
        if not isinstance(comps, list):
            continue
        for jidx, raw_path in enumerate(comps):
            loc = f"decisions[{didx}].relationships.related_components[{jidx}]"
            if not isinstance(raw_path, str) or not raw_path.strip():
                findings.append(
                    ValidationFinding(
                        loc,
                        "blank_related_component_path",
                        "Related component path must not be blank.",
                    )
                )
                continue
            rel_path = Path(raw_path)
            if rel_path.is_absolute():
                findings.append(
                    ValidationFinding(
                        loc,
                        "path_outside_repo",
                        (
                            f"Related component path '{raw_path}' must be "
                            "relative to the target repository."
                        ),
                    )
                )
                continue
            try:
                resolved_soft = (repo_root / rel_path).resolve(strict=False)
            except (OSError, ValueError, RuntimeError) as exc:
                findings.append(
                    ValidationFinding(
                        loc,
                        "invalid_repo_path",
                        (
                            f"Related component path '{raw_path}' cannot be "
                            f"resolved in repository: {exc}."
                        ),
                    )
                )
                continue
            if not resolved_soft.is_relative_to(repo_root):
                findings.append(
                    ValidationFinding(
                        loc,
                        "path_outside_repo",
                        (
                            f"Related component path '{raw_path}' escapes "
                            "target repository root."
                        ),
                    )
                )
                continue
            try:
                resolved = (repo_root / rel_path).resolve(strict=True)
            except FileNotFoundError:
                findings.append(
                    ValidationFinding(
                        loc,
                        "missing_related_component_path",
                        (
                            f"Related component path '{raw_path}' does not "
                            "exist in target repository."
                        ),
                    )
                )
                continue
            except (OSError, ValueError, RuntimeError) as exc:
                findings.append(
                    ValidationFinding(
                        loc,
                        "invalid_repo_path",
                        (
                            f"Related component path '{raw_path}' cannot be "
                            f"resolved in repository: {exc}."
                        ),
                    )
                )
                continue
            if not resolved.is_relative_to(repo_root):
                findings.append(
                    ValidationFinding(
                        loc,
                        "path_outside_repo",
                        (
                            f"Related component path '{raw_path}' resolves "
                            "outside target repository root."
                        ),
                    )
                )


def _iter_repo_evidence_entries(
    data: dict[str, Any],
) -> list[tuple[dict[str, Any], str]]:
    entries: list[tuple[dict[str, Any], str]] = []

    for didx, dom in enumerate(data.get("domains", [])):
        if not isinstance(dom, dict):
            continue
        for kidx, kc in enumerate(dom.get("knowledge_checks", [])):
            if not isinstance(kc, dict):
                continue
            for eidx, ev in enumerate(kc.get("evidence", [])):
                if isinstance(ev, dict):
                    entries.append(
                        (
                            ev,
                            (
                                f"domains[{didx}].knowledge_checks[{kidx}]"
                                f".evidence[{eidx}]"
                            ),
                        )
                    )

    for didx, dec in enumerate(data.get("decisions", [])):
        if not isinstance(dec, dict):
            continue
        for eidx, ev in enumerate(dec.get("evidence", [])):
            if isinstance(ev, dict):
                entries.append((ev, f"decisions[{didx}].evidence[{eidx}]"))

    for uidx, unc in enumerate(data.get("uncertainty_register", [])):
        if not isinstance(unc, dict):
            continue
        for eidx, ev in enumerate(unc.get("evidence_examined", [])):
            if isinstance(ev, dict):
                entries.append(
                    (
                        ev,
                        (
                            f"uncertainty_register[{uidx}]"
                            f".evidence_examined[{eidx}]"
                        ),
                    )
                )

    evo = data.get("review_evolution")
    if isinstance(evo, dict):
        for ridx, req in enumerate(evo.get("expansion_requests", [])):
            if not isinstance(req, dict):
                continue
            target = req.get("target")
            if isinstance(target, dict):
                for cidx, ctarget in enumerate(target.get("code_targets", [])):
                    if isinstance(ctarget, dict):
                        entries.append(
                            (
                                ctarget,
                                (
                                    f"review_evolution.expansion_requests"
                                    f"[{ridx}].target.code_targets[{cidx}]"
                                ),
                            )
                        )

    for widx, cw in enumerate(data.get("code_walkthroughs", [])):
        if not isinstance(cw, dict):
            continue
        for tidx, ctarget in enumerate(cw.get("targets", [])):
            if isinstance(ctarget, dict):
                entries.append(
                    (
                        ctarget,
                        f"code_walkthroughs[{widx}].targets[{tidx}]",
                    )
                )
        for aidx, ann in enumerate(cw.get("annotations", [])):
            if isinstance(ann, dict):
                entries.append(
                    (
                        ann,
                        f"code_walkthroughs[{widx}].annotations[{aidx}]",
                    )
                )

    for ridx, ra in enumerate(data.get("raaml_analyses", [])):
        if not isinstance(ra, dict):
            continue
        for tidx, ctarget in enumerate(ra.get("targets", [])):
            if isinstance(ctarget, dict):
                entries.append(
                    (ctarget, f"raaml_analyses[{ridx}].targets[{tidx}]")
                )
        for lidx, elink in enumerate(ra.get("element_links", [])):
            if (
                isinstance(elink, dict)
                and elink.get("target_kind") == "component"
                and isinstance(elink.get("code_target"), dict)
            ):
                entries.append(
                    (
                        elink["code_target"],
                        (
                            f"raaml_analyses[{ridx}].element_links[{lidx}]"
                            ".code_target"
                        ),
                    )
                )

    imp = data.get("implementation_verification")
    if isinstance(imp, dict):
        for ridx, rec in enumerate(imp.get("conformance_records", [])):
            if not isinstance(rec, dict):
                continue
            for eidx, ev in enumerate(rec.get("evidence", [])):
                if isinstance(ev, dict):
                    entries.append(
                        (
                            ev,
                            (
                                "implementation_verification."
                                f"conformance_records[{ridx}]"
                                f".evidence[{eidx}]"
                            ),
                        )
                    )

    return entries


def _definition_like_line(line: str, symbol: str, final_id: str) -> bool:
    ids = [value for value in (symbol, final_id) if value]
    if not any(value in line for value in ids):
        return False
    if re.search(
        r"\b(?:def|class|struct|enum|union|namespace|template|typedef|"
        r"using|interface|function|fn|func|type)\b",
        line,
    ):
        return True
    for value in ids:
        escaped = re.escape(value)
        if re.search(rf"\b{escaped}\s*\(", line):
            return True
        if re.search(rf"\b{escaped}\s*=", line):
            return True
    return False


def _python_block_range(lines: list[str], idx: int) -> tuple[int, int]:
    def_line = lines[idx]
    base_indent = len(def_line) - len(def_line.lstrip())
    end = idx
    j = idx + 1
    while j < len(lines):
        line = lines[j]
        if not line.strip():
            end = j
            j += 1
            continue
        indent = len(line) - len(line.lstrip())
        if indent > base_indent:
            end = j
            j += 1
        else:
            break
    return idx + 1, end + 1


def _brace_block_range(lines: list[str], idx: int) -> tuple[int, int]:
    brace_idx: int | None = None
    limit = min(len(lines), idx + 20)
    for j in range(idx, limit):
        if "{" in lines[j]:
            brace_idx = j
            break
    if brace_idx is None:
        return idx + 1, idx + 1
    balance = 0
    end = brace_idx
    for j in range(brace_idx, len(lines)):
        line = lines[j]
        balance += line.count("{") - line.count("}")
        end = j
        if balance <= 0:
            break
    return idx + 1, end + 1


def _symbol_in_enclosing_definition(
    lines: list[str],
    symbol: str,
    final_id: str,
    start: int,
    end: int,
) -> bool:
    for idx, line in enumerate(lines):
        if not _definition_like_line(line, symbol, final_id):
            continue
        if re.search(r"\b(?:def|class)\b", line):
            b_start, b_end = _python_block_range(lines, idx)
        else:
            b_start, b_end = _brace_block_range(lines, idx)
        if start >= b_start and end <= b_end:
            return True
    return False


def _check_evidence_symbols(
    data: dict[str, Any],
    repo_root: Path,
    findings: list[ValidationFinding],
) -> None:
    file_cache: dict[Path, list[str]] = {}
    for entry, eloc in _iter_repo_evidence_entries(data):
        symbol = entry.get("symbol")
        if not isinstance(symbol, str) or not symbol.strip():
            continue
        lines_val = entry.get("lines")
        parsed = _parse_valid_line_range(lines_val)
        if parsed is None:
            continue
        raw_path = entry.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            continue
        rel_path = Path(raw_path)
        if rel_path.is_absolute():
            continue
        try:
            resolved = (repo_root / rel_path).resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            continue
        if not resolved.is_relative_to(repo_root) or not resolved.is_file():
            continue
        if resolved not in file_cache:
            try:
                file_cache[resolved] = resolved.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                continue
        file_lines = file_cache[resolved]
        parts = [
            part.strip() for part in re.split(r"::|\.", symbol) if part.strip()
        ]
        final_id = parts[-1] if parts else symbol
        start, end = parsed
        cited = file_lines[start - 1 : end] if start >= 1 else []
        if any(symbol in line or final_id in line for line in cited):
            continue
        if _symbol_in_enclosing_definition(
            file_lines, symbol, final_id, start, end
        ):
            continue
        findings.append(
            ValidationFinding(
                f"{eloc}.symbol",
                "symbol_not_in_evidence",
                (
                    f"Symbol '{symbol}' was not found in lines {lines_val} "
                    f"or an enclosing definition of '{raw_path}'."
                ),
                severity="warning",
            )
        )


def _check_raaml_yaml_path(
    raw_path: Any, loc: str, findings: list[ValidationFinding]
) -> bool:
    """Validate that a RAAML YAML path lives inside a RAAML_YAML_DIR subdir."""
    if not isinstance(raw_path, str) or raw_path != raw_path.strip():
        findings.append(
            ValidationFinding(
                loc,
                "invalid_raaml_yaml_path",
                f"RAAML YAML path '{raw_path}' must not have outer spaces.",
            )
        )
        return False
    prefix = f"{RAAML_YAML_DIR}/"
    if (
        "\\" in raw_path
        or not raw_path.startswith(prefix)
        or not raw_path.endswith((".yaml", ".yml"))
    ):
        findings.append(
            ValidationFinding(
                loc,
                "invalid_raaml_yaml_path",
                (
                    f"RAAML YAML path '{raw_path}' must be a POSIX .yaml/.yml "
                    f"path inside a subdirectory of '{RAAML_YAML_DIR}/'."
                ),
            )
        )
        return False
    rel_parts = raw_path[len(prefix) :].split("/")
    if len(rel_parts) < 2 or any(
        not part or part in {".", ".."} or part != part.strip()
        for part in rel_parts
    ):
        findings.append(
            ValidationFinding(
                loc,
                "invalid_raaml_yaml_path",
                (
                    f"RAAML YAML path '{raw_path}' must sit inside a clear "
                    f"subdirectory of '{RAAML_YAML_DIR}/' with no '.' or '..' "
                    "segments."
                ),
            )
        )
        return False
    return True


def _check_raaml_repo_file(
    raw_path: Any,
    loc: str,
    repo_root: Path,
    findings: list[ValidationFinding],
) -> None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return
    rel_path = Path(raw_path)
    if rel_path.is_absolute():
        findings.append(
            ValidationFinding(
                loc,
                "path_outside_raaml_dir",
                f"RAAML YAML path '{raw_path}' must be relative.",
            )
        )
        return
    try:
        raaml_root = (repo_root / RAAML_YAML_DIR).resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        findings.append(
            ValidationFinding(
                loc,
                "invalid_repo_path",
                (
                    f"RAAML directory '{RAAML_YAML_DIR}/' cannot be resolved: "
                    f"{exc}."
                ),
            )
        )
        return
    if not raaml_root.is_relative_to(repo_root):
        findings.append(
            ValidationFinding(
                loc,
                "path_outside_raaml_dir",
                (
                    f"RAAML directory '{RAAML_YAML_DIR}/' resolves outside "
                    "target repository root."
                ),
            )
        )
        return
    try:
        resolved_soft = (repo_root / rel_path).resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        findings.append(
            ValidationFinding(
                loc,
                "invalid_repo_path",
                f"RAAML YAML path '{raw_path}' cannot be resolved: {exc}.",
            )
        )
        return
    if not resolved_soft.is_relative_to(
        repo_root
    ) or not resolved_soft.is_relative_to(raaml_root):
        findings.append(
            ValidationFinding(
                loc,
                "path_outside_raaml_dir",
                (f"RAAML YAML path '{raw_path}' escapes '{RAAML_YAML_DIR}/'."),
            )
        )
        return
    try:
        resolved = (repo_root / rel_path).resolve(strict=True)
    except FileNotFoundError:
        findings.append(
            ValidationFinding(
                loc,
                "missing_repo_path",
                f"RAAML YAML path '{raw_path}' does not exist in repository.",
            )
        )
        return
    except (OSError, ValueError, RuntimeError) as exc:
        findings.append(
            ValidationFinding(
                loc,
                "invalid_repo_path",
                f"RAAML YAML path '{raw_path}' cannot be resolved: {exc}.",
            )
        )
        return
    if not resolved.is_relative_to(repo_root) or not resolved.is_relative_to(
        raaml_root
    ):
        findings.append(
            ValidationFinding(
                loc,
                "path_outside_raaml_dir",
                (
                    f"RAAML YAML path '{raw_path}' resolves outside "
                    f"'{RAAML_YAML_DIR}/'."
                ),
            )
        )
        return
    if not resolved.is_file():
        findings.append(
            ValidationFinding(
                loc,
                "invalid_raaml_yaml_path",
                f"RAAML YAML path '{raw_path}' must be a regular file.",
            )
        )
        return
    if len(resolved.relative_to(raaml_root).parts) < 2:
        findings.append(
            ValidationFinding(
                loc,
                "invalid_raaml_yaml_path",
                (
                    f"RAAML YAML path '{raw_path}' must resolve inside a "
                    f"directory in '{RAAML_YAML_DIR}/'."
                ),
            )
        )


def _check_symbol_field(
    value: Any, location: str, findings: list[ValidationFinding]
) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not SYMBOL_NAME_RE.fullmatch(value):
        findings.append(
            ValidationFinding(
                location,
                "invalid_symbol",
                (
                    f"Symbol '{value}' must be non-blank single-line text "
                    "without leading or trailing whitespace."
                ),
            )
        )


def _check_evidence_list(
    entries: list[dict[str, Any]],
    loc: str,
    findings: list[ValidationFinding],
) -> None:
    for eidx, ev in enumerate(entries):
        eloc = f"{loc}[{eidx}]"
        _check_line_range(ev.get("lines"), f"{eloc}.lines", findings)
        _check_symbol_field(ev.get("symbol"), f"{eloc}.symbol", findings)


def _check_actor(
    actor: Any, location: str, findings: list[ValidationFinding]
) -> None:
    if not isinstance(actor, dict):
        return
    name = actor.get("name")
    email = actor.get("email")
    if not (isinstance(name, str) and name.strip()):
        findings.append(
            ValidationFinding(
                f"{location}.name",
                "blank_actor_name",
                "Reviewer or author name must not be blank.",
            )
        )
    if not (isinstance(email, str) and EMAIL_RE.fullmatch(email.strip())):
        findings.append(
            ValidationFinding(
                f"{location}.email",
                "invalid_email",
                f"Invalid email address '{email}'.",
            )
        )


def _check_comments_list(
    comments: list[dict[str, Any]],
    loc: str,
    findings: list[ValidationFinding],
) -> None:
    seen_ids: set[str] = set()
    for cidx, cmt in enumerate(comments):
        cid = cmt["id"]
        cloc = f"{loc}[{cidx}]"
        if not isinstance(cid, str) or not cid.strip():
            findings.append(
                ValidationFinding(
                    f"{cloc}.id",
                    "blank_comment_id",
                    "Comment ID must not be blank.",
                )
            )
        if cid in seen_ids:
            findings.append(
                ValidationFinding(
                    cloc,
                    "duplicate_comment_id",
                    f"Duplicate comment ID '{cid}'.",
                )
            )
        seen_ids.add(cid)
        _check_actor(cmt.get("author"), f"{cloc}.author", findings)
        text = cmt.get("text")
        if not (isinstance(text, str) and text.strip()):
            findings.append(
                ValidationFinding(
                    f"{cloc}.text",
                    "blank_comment_text",
                    f"Comment '{cid}' text must not be blank.",
                )
            )


def _has_non_json_types(obj: Any, path: str = "$") -> str | None:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return None
    if isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad = _has_non_json_types(item, f"{path}[{idx}]")
            if bad is not None:
                return bad
        return None
    if isinstance(obj, dict):
        for key, val in obj.items():
            if not isinstance(key, str):
                return f"{path}.{key!r}"
            bad = _has_non_json_types(val, f"{path}.{key}")
            if bad is not None:
                return bad
        return None
    return f"{path} ({type(obj).__name__})"


def compute_content_sha256(review_data: dict[str, Any]) -> str:
    """Compute canonical SHA-256 digest ignoring `content_sha256` field."""
    bad = _has_non_json_types(review_data)
    if bad is not None:
        raise ValueError(
            f"Non-JSON-serializable YAML value at {bad}; quote timestamps."
        )
    clone = json.loads(json.dumps(review_data, sort_keys=True))
    review_block = clone.get("review")
    if isinstance(review_block, dict):
        integrity = review_block.get("integrity")
        if isinstance(integrity, dict):
            integrity.pop("content_sha256", None)
            if not integrity:
                review_block.pop("integrity", None)
    encoded = json.dumps(clone, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _validate_json_schema(
    data: Any, schema_path: Path
) -> list[ValidationFinding]:
    bad = _has_non_json_types(data)
    if bad is not None:
        return [
            ValidationFinding(
                location=bad.split(" ", 1)[0],
                code="schema_error",
                message=(
                    f"Non-JSON-serializable YAML value at {bad}; "
                    "quote ISO-8601 timestamps as strings."
                ),
            )
        ]

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    findings: list[ValidationFinding] = []

    try:
        import jsonschema_rs

        validator = jsonschema_rs.Draft202012Validator(
            schema, validate_formats=True
        )
        for err in validator.iter_errors(data):
            loc = ".".join(str(p) for p in err.instance_path) or "$"
            findings.append(
                ValidationFinding(
                    location=loc,
                    code="schema_error",
                    message=err.message,
                )
            )
        return findings
    except ImportError:
        pass

    try:
        import jsonschema

        validator = jsonschema.Draft202012Validator(
            schema,
            format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
        )
        for err in validator.iter_errors(data):
            loc = ".".join(str(p) for p in err.absolute_path) or "$"
            findings.append(
                ValidationFinding(
                    location=loc,
                    code="schema_error",
                    message=err.message,
                )
            )
        return findings
    except ImportError as exc:
        raise RuntimeError(
            "Install 'jsonschema-rs' or 'jsonschema' to validate AIR schemas."
        ) from exc


def _check_all_datetimes(
    data: dict[str, Any], findings: list[ValidationFinding]
) -> None:
    rev = data["review"]
    _check_datetime_field(rev.get("created_at"), "review.created_at", findings)
    _check_datetime_field(rev.get("updated_at"), "review.updated_at", findings)
    if isinstance(rev.get("author"), dict):
        _check_actor(rev["author"], "review.author", findings)
    if isinstance(rev.get("reviewer"), dict):
        _check_actor(rev["reviewer"], "review.reviewer", findings)
    for idx, app in enumerate(rev.get("approvals", [])):
        _check_datetime_field(
            app.get("approved_at"),
            f"review.approvals[{idx}].approved_at",
            findings,
        )
    for idx, dec in enumerate(data.get("decisions", [])):
        hd = dec["human_decision"]
        for aidx, app in enumerate(hd.get("approvals", [])):
            _check_datetime_field(
                app.get("decided_at"),
                f"decisions[{idx}].human_decision.approvals[{aidx}].decided_at",
                findings,
            )
        for cidx, cmt in enumerate(hd.get("comments", [])):
            _check_datetime_field(
                cmt.get("created_at"),
                f"decisions[{idx}].human_decision.comments[{cidx}].created_at",
                findings,
            )
    for idx, cw in enumerate(data.get("code_walkthroughs", [])):
        for aidx, app in enumerate(cw.get("approvals", [])):
            _check_datetime_field(
                app.get("decided_at"),
                f"code_walkthroughs[{idx}].approvals[{aidx}].decided_at",
                findings,
            )
        for cidx, cmt in enumerate(cw.get("comments", [])):
            _check_datetime_field(
                cmt.get("created_at"),
                f"code_walkthroughs[{idx}].comments[{cidx}].created_at",
                findings,
            )
        for nidx, ann in enumerate(cw.get("annotations", [])):
            for aidx, app in enumerate(ann.get("approvals", [])):
                _check_datetime_field(
                    app.get("decided_at"),
                    f"code_walkthroughs[{idx}].annotations[{nidx}]"
                    f".approvals[{aidx}].decided_at",
                    findings,
                )
            for cidx, cmt in enumerate(ann.get("comments", [])):
                _check_datetime_field(
                    cmt.get("created_at"),
                    f"code_walkthroughs[{idx}].annotations[{nidx}]"
                    f".comments[{cidx}].created_at",
                    findings,
                )
    for idx, ra in enumerate(data.get("raaml_analyses", [])):
        for aidx, app in enumerate(ra.get("approvals", [])):
            _check_datetime_field(
                app.get("decided_at"),
                f"raaml_analyses[{idx}].approvals[{aidx}].decided_at",
                findings,
            )
        for cidx, cmt in enumerate(ra.get("comments", [])):
            _check_datetime_field(
                cmt.get("created_at"),
                f"raaml_analyses[{idx}].comments[{cidx}].created_at",
                findings,
            )
    evo = data["review_evolution"]
    _check_datetime_field(
        evo.get("frozen_at"), "review_evolution.frozen_at", findings
    )
    for idx, req in enumerate(evo.get("expansion_requests", [])):
        _check_datetime_field(
            req.get("created_at"),
            f"review_evolution.expansion_requests[{idx}].created_at",
            findings,
        )
        if isinstance(req.get("author"), dict):
            _check_actor(
                req["author"],
                f"review_evolution.expansion_requests[{idx}].author",
                findings,
            )
    for idx, ver in enumerate(data.get("version_history", [])):
        _check_datetime_field(
            ver.get("timestamp"),
            f"version_history[{idx}].timestamp",
            findings,
        )
    handover = data.get("refactoring_handover")
    if isinstance(handover, dict):
        _check_datetime_field(
            handover.get("approved_at"),
            "refactoring_handover.approved_at",
            findings,
        )
    imp = data.get("implementation_verification")
    if isinstance(imp, dict):
        _check_datetime_field(
            imp.get("verified_at"),
            "implementation_verification.verified_at",
            findings,
        )


def _check_domains(
    data: dict[str, Any], findings: list[ValidationFinding]
) -> tuple[dict[str, set[str]], dict[str, bool], set[str]]:
    domain_sections: dict[str, set[str]] = {}
    domain_applicable: dict[str, bool] = {}
    kc_ids: set[str] = set()
    for idx, dom in enumerate(data.get("domains", [])):
        did = dom["id"]
        loc = f"domains[{idx}]"
        if did in domain_sections:
            findings.append(
                ValidationFinding(
                    loc, "duplicate_domain_id", f"Duplicate domain ID '{did}'."
                )
            )
        sec_ids: set[str] = set()
        for sidx, sec in enumerate(dom.get("sections", [])):
            sid = sec["id"]
            if sid in sec_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.sections[{sidx}]",
                        "duplicate_section_id",
                        f"Duplicate section ID '{sid}' in domain '{did}'.",
                    )
                )
            sec_ids.add(sid)
        domain_sections[did] = sec_ids
        domain_applicable[did] = bool(dom.get("applicable", True))

        if not domain_applicable[did] and not (
            isinstance(dom.get("not_applicable_reason"), str)
            and dom["not_applicable_reason"].strip()
        ):
            findings.append(
                ValidationFinding(
                    loc,
                    "missing_not_applicable_reason",
                    f"Domain '{did}' is not applicable without a reason.",
                )
            )

        for kidx, kc in enumerate(dom.get("knowledge_checks", [])):
            kid = kc["id"]
            if kid in kc_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.knowledge_checks[{kidx}]",
                        "duplicate_knowledge_check_id",
                        f"Duplicate knowledge check ID '{kid}'.",
                    )
                )
            kc_ids.add(kid)
            _check_evidence_list(
                kc.get("evidence", []),
                f"{loc}.knowledge_checks[{kidx}].evidence",
                findings,
            )
    return domain_sections, domain_applicable, kc_ids


def _check_decisions(
    data: dict[str, Any],
    domain_sections: dict[str, set[str]],
    domain_applicable: dict[str, bool],
    findings: list[ValidationFinding],
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    decisions_by_id: dict[str, dict[str, Any]] = {}
    diagram_ids: set[str] = set()

    for pidx, diag in enumerate(data.get("project", {}).get("diagrams", [])):
        gid = diag["id"]
        if gid in diagram_ids:
            findings.append(
                ValidationFinding(
                    f"project.diagrams[{pidx}]",
                    "duplicate_diagram_id",
                    f"Duplicate diagram ID '{gid}'.",
                )
            )
        diagram_ids.add(gid)

    for idx, dec in enumerate(data.get("decisions", [])):
        did = dec["id"]
        loc = f"decisions[{idx}]"
        if did in decisions_by_id:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_decision_id",
                    f"Duplicate decision ID '{did}'.",
                )
            )
        decisions_by_id[did] = dec

        for gidx, diag in enumerate(dec.get("diagrams", [])):
            gid = diag["id"]
            if gid in diagram_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.diagrams[{gidx}]",
                        "duplicate_diagram_id",
                        f"Duplicate diagram ID '{gid}'.",
                    )
                )
            diagram_ids.add(gid)

        dom_id = dec["domain"]
        sec_id = dec["section"]
        if dom_id not in domain_sections:
            findings.append(
                ValidationFinding(
                    f"{loc}.domain",
                    "unknown_domain",
                    f"Decision '{did}' references unknown domain '{dom_id}'.",
                )
            )
        else:
            if not domain_applicable.get(dom_id, True):
                findings.append(
                    ValidationFinding(
                        f"{loc}.domain",
                        "inapplicable_domain",
                        (
                            f"Decision '{did}' targets domain '{dom_id}' "
                            "which is marked applicable: false."
                        ),
                    )
                )
            if sec_id not in domain_sections[dom_id]:
                findings.append(
                    ValidationFinding(
                        f"{loc}.section",
                        "unknown_section",
                        (
                            f"Decision '{did}' references unknown section "
                            f"'{sec_id}' in domain '{dom_id}'."
                        ),
                    )
                )

        opt_ids: set[str] = set()
        for oidx, opt in enumerate(dec.get("options", [])):
            oid = opt["id"]
            if oid in opt_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.options[{oidx}]",
                        "duplicate_option_id",
                        f"Duplicate option ID '{oid}' in decision '{did}'.",
                    )
                )
            opt_ids.add(oid)

        curr_impl = dec["current_implementation"]
        curr_opt = curr_impl.get("option_id")
        if curr_opt is not None and curr_opt not in opt_ids:
            findings.append(
                ValidationFinding(
                    f"{loc}.current_implementation.option_id",
                    "unknown_option",
                    (
                        f"Current option '{curr_opt}' does not exist in "
                        f"decision '{did}'."
                    ),
                )
            )
        if curr_opt is not None and dec["confidence"] == "unknown":
            findings.append(
                ValidationFinding(
                    f"{loc}.confidence",
                    "fabricated_preselection",
                    (
                        f"Decision '{did}' cannot preselect '{curr_opt}' when "
                        "confidence is 'unknown'."
                    ),
                )
            )
        if curr_opt is not None and curr_impl.get("spans_multiple", False):
            findings.append(
                ValidationFinding(
                    f"{loc}.current_implementation.option_id",
                    "spans_multiple_preselection",
                    (
                        f"Decision '{did}' cannot preselect '{curr_opt}' when "
                        "spans_multiple is true."
                    ),
                )
            )

        rec_opt = dec["recommendation"].get("option_id")
        if rec_opt is not None and rec_opt not in opt_ids:
            findings.append(
                ValidationFinding(
                    f"{loc}.recommendation.option_id",
                    "unknown_option",
                    (
                        f"Recommended option '{rec_opt}' does not exist in "
                        f"decision '{did}'."
                    ),
                )
            )

        _check_evidence_list(
            dec.get("evidence", []), f"{loc}.evidence", findings
        )
        _check_human_decision(dec, loc, opt_ids, findings)
        _check_artifact_scope(dec, loc, findings)

    for idx, dec in enumerate(data.get("decisions", [])):
        did = dec["id"]
        loc = f"decisions[{idx}]"
        rel = dec["relationships"]
        for rel_key in ("depends_on", "impacts", "related_decisions"):
            for target_id in rel.get(rel_key, []):
                if target_id == did:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.relationships.{rel_key}",
                            "self_reference",
                            f"Decision '{did}' cannot reference itself.",
                        )
                    )
                elif target_id not in decisions_by_id:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.relationships.{rel_key}",
                            "unknown_decision_ref",
                            (
                                f"Decision '{did}' {rel_key} references "
                                f"unknown decision '{target_id}'."
                            ),
                        )
                    )

        lc = dec["lifecycle"]
        sup_by = lc.get("superseded_by")
        is_sup = (
            lc["review_status"] == "superseded"
            or lc["approval_status"] == "superseded"
        )
        if sup_by is not None and not is_sup:
            findings.append(
                ValidationFinding(
                    f"{loc}.lifecycle.superseded_by",
                    "unexpected_successor",
                    (
                        f"Decision '{did}' sets superseded_by without "
                        "superseded lifecycle status."
                    ),
                )
            )
        if sup_by is not None:
            if sup_by == did:
                findings.append(
                    ValidationFinding(
                        f"{loc}.lifecycle.superseded_by",
                        "self_reference",
                        f"Decision '{did}' cannot supersede itself.",
                    )
                )
            elif sup_by not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        f"{loc}.lifecycle.superseded_by",
                        "unknown_decision_ref",
                        (
                            f"Decision '{did}' superseded_by targets unknown "
                            f"decision '{sup_by}'."
                        ),
                    )
                )

    return decisions_by_id, diagram_ids


def _check_human_decision(
    dec: dict[str, Any],
    loc: str,
    opt_ids: set[str],
    findings: list[ValidationFinding],
) -> None:
    did = dec["id"]
    hd = dec["human_decision"]
    lc = dec["lifecycle"]
    disp = hd["disposition"]
    sel = hd.get("selected_option_id")
    custom = hd.get("custom_solution")
    approval = lc["approval_status"]
    approved_ver = lc.get("approved_in_version")

    if sel is not None and sel not in opt_ids:
        findings.append(
            ValidationFinding(
                f"{loc}.human_decision.selected_option_id",
                "unknown_option",
                f"Selected option '{sel}' does not exist in decision '{did}'.",
            )
        )

    if disp == "accept_existing":
        curr_opt = dec["current_implementation"].get("option_id")
        if sel != curr_opt:
            findings.append(
                ValidationFinding(
                    f"{loc}.human_decision.selected_option_id",
                    "accept_existing_option_mismatch",
                    (
                        f"Decision '{did}' accepts existing option "
                        f"'{curr_opt}' but selected '{sel}'."
                    ),
                )
            )

    if disp == "custom_solution" and not (
        isinstance(custom, str) and custom.strip()
    ):
        findings.append(
            ValidationFinding(
                f"{loc}.human_decision.custom_solution",
                "missing_custom_solution",
                (
                    f"Decision '{did}' has disposition 'custom_solution' "
                    "without custom_solution text."
                ),
            )
        )

    if lc["review_status"] != "superseded" and disp in {
        "pending",
        "requires_investigation",
    }:
        if lc["review_status"] == "reviewed":
            code = (
                "pending_marked_reviewed"
                if disp == "pending"
                else "unresolved_marked_reviewed"
            )
            findings.append(
                ValidationFinding(
                    f"{loc}.lifecycle.review_status",
                    code,
                    (
                        f"Decision '{did}' with disposition '{disp}' cannot "
                        "have review_status 'reviewed'."
                    ),
                )
            )
        if approval in {"deferred", "rejected"}:
            code = (
                "pending_approval_conflict"
                if disp == "pending"
                else "unresolved_approval_conflict"
            )
            findings.append(
                ValidationFinding(
                    f"{loc}.lifecycle.approval_status",
                    code,
                    (
                        f"Decision '{did}' with disposition '{disp}' cannot "
                        f"have approval_status '{approval}'."
                    ),
                )
            )

    _check_comments_list(
        hd.get("comments", []), f"{loc}.human_decision.comments", findings
    )

    seen_app_ids: set[str] = set()
    approved_entries = 0
    for aidx, app in enumerate(hd.get("approvals", [])):
        aid = app["id"]
        aloc = f"{loc}.human_decision.approvals[{aidx}]"
        if not isinstance(aid, str) or not aid.strip():
            findings.append(
                ValidationFinding(
                    f"{aloc}.id",
                    "blank_approval_id",
                    f"Approval ID in decision '{did}' must not be blank.",
                )
            )
        if aid in seen_app_ids:
            findings.append(
                ValidationFinding(
                    aloc,
                    "duplicate_approval_id",
                    f"Duplicate approval ID '{aid}' in decision '{did}'.",
                )
            )
        seen_app_ids.add(aid)
        _check_actor(app.get("reviewer"), f"{aloc}.reviewer", findings)

        app_sel = app.get("selected_option_id")
        if app_sel is not None and app_sel not in opt_ids:
            findings.append(
                ValidationFinding(
                    f"{aloc}.selected_option_id",
                    "unknown_option",
                    f"Approval '{aid}' references unknown option '{app_sel}'.",
                )
            )
        app_disp = app["disposition"]
        app_custom = app.get("custom_solution")
        if app_disp == "custom_solution" and not (
            isinstance(app_custom, str) and app_custom.strip()
        ):
            findings.append(
                ValidationFinding(
                    f"{aloc}.custom_solution",
                    "missing_custom_solution",
                    f"Approval '{aid}' requires non-blank custom_solution.",
                )
            )
        if app["status"] == "approved":
            approved_entries += 1
            if app_disp not in APPROVABLE_DISPOSITIONS:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.disposition",
                        "unapprovable_disposition",
                        (
                            f"Approved entry '{aid}' cannot use disposition "
                            f"'{app_disp}'."
                        ),
                    )
                )
            curr_opt = dec["current_implementation"].get("option_id")
            if app_disp == "accept_existing" and app_sel != curr_opt:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.selected_option_id",
                        "accept_existing_option_mismatch",
                        (
                            f"Approval '{aid}' accepts existing option "
                            f"'{curr_opt}' but selected '{app_sel}'."
                        ),
                    )
                )
            norm_custom = (
                custom.strip()
                if isinstance(custom, str) and custom.strip()
                else None
            )
            norm_app_custom = (
                app_custom.strip()
                if isinstance(app_custom, str) and app_custom.strip()
                else None
            )
            if (
                app_disp != disp
                or app_sel != sel
                or norm_app_custom != norm_custom
            ):
                findings.append(
                    ValidationFinding(
                        aloc,
                        "approval_disposition_mismatch",
                        (
                            f"Approved entry '{aid}' outcome does not match "
                            f"human_decision on decision '{did}'."
                        ),
                    )
                )
        elif app.get("approved_in_version") is not None:
            findings.append(
                ValidationFinding(
                    f"{aloc}.approved_in_version",
                    "unexpected_approved_in_version",
                    (
                        f"Approval '{aid}' with status '{app['status']}' must "
                        "not set approved_in_version."
                    ),
                )
            )

    if approval == "approved":
        if disp not in APPROVABLE_DISPOSITIONS:
            findings.append(
                ValidationFinding(
                    f"{loc}.human_decision.disposition",
                    "unapprovable_disposition",
                    (
                        f"Approved decision '{did}' cannot use disposition "
                        f"'{disp}'."
                    ),
                )
            )
        if approved_entries == 0:
            findings.append(
                ValidationFinding(
                    f"{loc}.human_decision.approvals",
                    "missing_decision_approval",
                    (
                        f"Approved decision '{did}' requires at least one "
                        "approval entry with status 'approved'."
                    ),
                )
            )
    else:
        if approved_ver is not None:
            findings.append(
                ValidationFinding(
                    f"{loc}.lifecycle.approved_in_version",
                    "unexpected_approved_in_version",
                    (
                        f"Decision '{did}' is '{approval}' and must not set "
                        "approved_in_version."
                    ),
                )
            )
        if approval != "superseded" and approved_entries > 0:
            findings.append(
                ValidationFinding(
                    f"{loc}.human_decision.approvals",
                    "unexpected_decision_approval",
                    (
                        f"Decision '{did}' with approval_status '{approval}' "
                        "cannot contain entries with status 'approved'."
                    ),
                )
            )


def _check_artifact_scope(
    dec: dict[str, Any],
    loc: str,
    findings: list[ValidationFinding],
) -> None:
    scope = dec.get("artifact_scope")
    if not isinstance(scope, dict):
        return
    did = dec["id"]
    ownership = scope.get("ownership")
    modifiable = scope.get("modifiable_locally")

    if ownership == "project_local" and modifiable is not True:
        findings.append(
            ValidationFinding(
                f"{loc}.artifact_scope.modifiable_locally",
                "artifact_scope_mismatch",
                (
                    f"Decision '{did}' with ownership 'project_local' must "
                    "set modifiable_locally to true."
                ),
            )
        )
    if (
        ownership in {"system_skill", "external_readonly"}
        and modifiable is not False
    ):
        findings.append(
            ValidationFinding(
                f"{loc}.artifact_scope.modifiable_locally",
                "artifact_scope_mismatch",
                (
                    f"Decision '{did}' with ownership '{ownership}' must "
                    "set modifiable_locally to false."
                ),
            )
        )

    for key in (
        "skill_name",
        "skill_version",
        "installed_path",
        "upstream_producer",
        "upstream_communication_note",
    ):
        val = scope.get(key)
        if isinstance(val, str) and not val.strip():
            findings.append(
                ValidationFinding(
                    f"{loc}.artifact_scope.{key}",
                    "blank_artifact_scope_field",
                    (
                        f"Decision '{did}' artifact_scope.{key} must not be "
                        "blank or whitespace-only."
                    ),
                )
            )


def _check_uncertainties_and_evolution(
    data: dict[str, Any],
    domain_sections: dict[str, set[str]],
    decisions_by_id: dict[str, dict[str, Any]],
    findings: list[ValidationFinding],
) -> dict[str, str]:
    unc_ids: set[str] = set()
    for idx, unc in enumerate(data.get("uncertainty_register", [])):
        uid = unc["id"]
        loc = f"uncertainty_register[{idx}]"
        if uid in unc_ids:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_uncertainty_id",
                    f"Duplicate uncertainty ID '{uid}'.",
                )
            )
        unc_ids.add(uid)
        if unc["domain"] not in domain_sections:
            findings.append(
                ValidationFinding(
                    f"{loc}.domain",
                    "unknown_domain",
                    f"Uncertainty '{uid}' targets unknown domain "
                    f"'{unc['domain']}'.",
                )
            )
        for rel_id in unc.get("related_decisions", []):
            if rel_id not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        f"{loc}.related_decisions",
                        "unknown_decision_ref",
                        f"Uncertainty '{uid}' references unknown decision "
                        f"'{rel_id}'.",
                    )
                )
        _check_evidence_list(
            unc.get("evidence_examined", []),
            f"{loc}.evidence_examined",
            findings,
        )

    evo = data["review_evolution"]
    exp_types_by_id: dict[str, str] = {}
    active_expansions = 0
    for idx, req in enumerate(evo.get("expansion_requests", [])):
        eid = req["id"]
        loc = f"review_evolution.expansion_requests[{idx}]"
        if eid in exp_types_by_id:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_expansion_id",
                    f"Duplicate expansion request ID '{eid}'.",
                )
            )
        exp_types_by_id[eid] = req["type"]

        if req["processing"]["status"] in ACTIVE_EXPANSION_STATUSES:
            active_expansions += 1

        target = req["target"]
        t_dom = target.get("domain")
        t_sec = target.get("section")
        t_q = target.get("question_id")
        if (
            t_dom is not None
            and req["type"] != "add_domain"
            and t_dom not in domain_sections
        ):
            findings.append(
                ValidationFinding(
                    f"{loc}.target.domain",
                    "unknown_domain",
                    f"Expansion '{eid}' targets unknown domain '{t_dom}'.",
                )
            )
        elif t_sec is not None and t_dom is None:
            findings.append(
                ValidationFinding(
                    f"{loc}.target.section",
                    "section_without_domain",
                    (
                        f"Expansion '{eid}' specifies section '{t_sec}' "
                        "without a target domain."
                    ),
                )
            )
        elif (
            t_dom is not None
            and t_sec is not None
            and req["type"] not in {"add_domain", "add_section"}
            and t_dom in domain_sections
            and t_sec not in domain_sections[t_dom]
        ):
            findings.append(
                ValidationFinding(
                    f"{loc}.target.section",
                    "unknown_section",
                    (
                        f"Expansion '{eid}' targets unknown section '{t_sec}' "
                        f"in domain '{t_dom}'."
                    ),
                )
            )
        if t_q is not None and t_q not in decisions_by_id:
            findings.append(
                ValidationFinding(
                    f"{loc}.target.question_id",
                    "unknown_decision_ref",
                    f"Expansion '{eid}' targets unknown question '{t_q}'.",
                )
            )
        for cidx, ctarget in enumerate(target.get("code_targets", [])):
            ctloc = f"{loc}.target.code_targets[{cidx}]"
            if not ctarget["path"].strip():
                findings.append(
                    ValidationFinding(
                        f"{ctloc}.path",
                        "blank_code_target_path",
                        f"Expansion '{eid}' code target path is blank.",
                    )
                )
            _check_line_range(ctarget.get("lines"), f"{ctloc}.lines", findings)
            _check_symbol_field(
                ctarget.get("symbol"), f"{ctloc}.symbol", findings
            )

        raaml_req = req["request"].get("raaml_request")
        req_type = req["type"]
        if req_type not in {"raaml_fta", "raaml_fmea"}:
            if raaml_req is not None:
                findings.append(
                    ValidationFinding(
                        f"{loc}.request.raaml_request",
                        "unexpected_raaml_request",
                        (
                            f"Expansion '{eid}' of type '{req_type}' must not "
                            "set request.raaml_request."
                        ),
                    )
                )
        elif isinstance(raaml_req, dict):
            rloc = f"{loc}.request.raaml_request"
            for field in (
                "unwanted_event",
                "component_name",
                "rpn_scale_note",
            ):
                fval = raaml_req.get(field)
                if isinstance(fval, str) and not fval.strip():
                    findings.append(
                        ValidationFinding(
                            f"{rloc}.{field}",
                            "blank_raaml_field",
                            f"Expansion '{eid}' {field} must not be blank.",
                        )
                    )
            for cidx, ctrl in enumerate(
                raaml_req.get("controls_to_examine", [])
            ):
                if isinstance(ctrl, str) and not ctrl.strip():
                    findings.append(
                        ValidationFinding(
                            f"{rloc}.controls_to_examine[{cidx}]",
                            "blank_raaml_field",
                            (
                                f"Expansion '{eid}' control entry must not be "
                                "blank."
                            ),
                        )
                    )
            if req_type == "raaml_fta":
                if raaml_req.get("failure_modes"):
                    findings.append(
                        ValidationFinding(
                            f"{rloc}.failure_modes",
                            "unexpected_fmea_request_field",
                            (
                                f"FTA expansion '{eid}' must not set "
                                "FMEA-only field 'failure_modes'."
                            ),
                        )
                    )
                if raaml_req.get("rpn_scale_note") is not None:
                    findings.append(
                        ValidationFinding(
                            f"{rloc}.rpn_scale_note",
                            "unexpected_fmea_request_field",
                            (
                                f"FTA expansion '{eid}' must not set "
                                "FMEA-only field 'rpn_scale_note'."
                            ),
                        )
                    )
            elif (
                req_type == "raaml_fmea"
                and raaml_req.get("unwanted_event") is not None
            ):
                findings.append(
                    ValidationFinding(
                        f"{rloc}.unwanted_event",
                        "unexpected_fta_request_field",
                        (
                            f"FMEA expansion '{eid}' must not set "
                            "FTA-only field 'unwanted_event'."
                        ),
                    )
                )

    rev_status = data["review"]["status"]
    evo_status = evo["status"]
    if rev_status == "frozen":
        if active_expansions == 0:
            findings.append(
                ValidationFinding(
                    "review_evolution.expansion_requests",
                    "frozen_without_expansion",
                    "Frozen review requires at least one pending or "
                    "in_progress expansion request.",
                )
            )
        frz_commit_ref = data.get("project", {}).get("commit_ref")
        if not (isinstance(frz_commit_ref, str) and frz_commit_ref.strip()):
            findings.append(
                ValidationFinding(
                    "project.commit_ref",
                    "missing_commit_ref",
                    "Frozen review requires a non-empty project.commit_ref.",
                )
            )
    if evo_status == "frozen" and rev_status != "frozen":
        findings.append(
            ValidationFinding(
                "review.status",
                "freeze_state_mismatch",
                "review_evolution.status == 'frozen' requires "
                "review.status == 'frozen'.",
            )
        )

    handover = data.get("refactoring_handover", {})
    ready = bool(handover.get("ready_for_handover", False))
    if ready and rev_status != "approved":
        findings.append(
            ValidationFinding(
                "refactoring_handover.ready_for_handover",
                "unapproved_handover",
                "ready_for_handover requires review.status == 'approved'.",
            )
        )

    if rev_status == "approved" or ready:
        if active_expansions > 0:
            findings.append(
                ValidationFinding(
                    "review_evolution.expansion_requests",
                    "unresolved_expansions",
                    "Cannot approve or hand over review while expansion "
                    "requests remain open.",
                )
            )
        if evo_status == "frozen":
            findings.append(
                ValidationFinding(
                    "review_evolution.status",
                    "frozen_handover",
                    "Cannot approve or hand over a frozen review.",
                )
            )
        elif evo_status in {"expansion_requested", "regenerating"}:
            findings.append(
                ValidationFinding(
                    "review_evolution.status",
                    "incomplete_evolution_state",
                    (
                        f"Cannot approve or hand over review while "
                        f"review_evolution.status is '{evo_status}'."
                    ),
                )
            )
        if not decisions_by_id:
            findings.append(
                ValidationFinding(
                    "decisions",
                    "empty_approved_review",
                    "Approved or handover-ready review must contain decisions.",
                )
            )
        elif not any(
            dec["lifecycle"]["review_status"] != "superseded"
            and dec["lifecycle"]["approval_status"] == "approved"
            for dec in decisions_by_id.values()
        ):
            findings.append(
                ValidationFinding(
                    "decisions",
                    "no_approved_decisions",
                    "Approved or handover-ready review requires at least one "
                    "approved non-superseded decision.",
                )
            )
        commit_ref = data.get("project", {}).get("commit_ref")
        if not (isinstance(commit_ref, str) and commit_ref.strip()):
            findings.append(
                ValidationFinding(
                    "project.commit_ref",
                    "missing_commit_ref",
                    "Approved or handover-ready review requires a non-empty "
                    "project.commit_ref.",
                )
            )
        integrity_hash = (
            data.get("review", {}).get("integrity", {}).get("content_sha256")
        )
        if not integrity_hash:
            findings.append(
                ValidationFinding(
                    "review.integrity.content_sha256",
                    "missing_integrity_hash",
                    "Approved or handover-ready review requires a verified "
                    "content_sha256 digest.",
                )
            )

    rev_approvals = data["review"].get("approvals", [])
    if rev_status == "approved":
        if not rev_approvals:
            findings.append(
                ValidationFinding(
                    "review.approvals",
                    "missing_review_approval",
                    "Approved review requires at least one review approval.",
                )
            )
        for aidx, app in enumerate(rev_approvals):
            aloc = f"review.approvals[{aidx}]"
            _check_actor(app.get("reviewer"), f"{aloc}.reviewer", findings)
            app_ver = app.get("approved_version")
            if app_ver != data["review"]["version"]:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.approved_version",
                        "approved_version_mismatch",
                        (
                            f"Approved version '{app_ver}' must match current "
                            f"review version '{data['review']['version']}'."
                        ),
                    )
                )
    elif rev_approvals:
        findings.append(
            ValidationFinding(
                "review.approvals",
                "unexpected_review_approval",
                (
                    f"Review with status '{rev_status}' must not carry "
                    "review.approvals entries."
                ),
            )
        )

    imp = data.get("implementation_verification", {})
    if isinstance(imp, dict):
        imp_status = imp.get("status", "not_started")
        imp_records = imp.get("conformance_records", [])
        if (
            imp_status in {"verified", "verified_with_deviations", "failed"}
            or imp_records
        ) and rev_status != "approved":
            findings.append(
                ValidationFinding(
                    "implementation_verification.status",
                    "unapproved_verification",
                    (
                        "Implementation verification results require "
                        "review.status == 'approved'."
                    ),
                )
            )
        if (
            imp_status in {"verified", "verified_with_deviations"}
            and imp.get("verified_at") is None
        ):
            findings.append(
                ValidationFinding(
                    "implementation_verification.verified_at",
                    "missing_verified_at",
                    (
                        f"Verification status '{imp_status}' requires a "
                        "verified_at timestamp."
                    ),
                )
            )

        seen_conf_ids: set[str] = set()
        record_statuses: list[str] = []
        for idx, rec in enumerate(imp_records):
            ref_id = rec["decision_id"]
            rec_loc = f"implementation_verification.conformance_records[{idx}]"
            if ref_id in seen_conf_ids:
                findings.append(
                    ValidationFinding(
                        rec_loc,
                        "duplicate_conformance_record",
                        f"Duplicate conformance record for decision "
                        f"'{ref_id}'.",
                    )
                )
            seen_conf_ids.add(ref_id)
            if ref_id not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        rec_loc,
                        "unknown_decision_ref",
                        f"Conformance record references unknown decision "
                        f"'{ref_id}'.",
                    )
                )
            else:
                target_dec = decisions_by_id[ref_id]
                target_lc = target_dec["lifecycle"]
                target_hd = target_dec["human_decision"]
                target_scope = target_dec.get("artifact_scope") or {}
                if (
                    target_lc["review_status"] == "superseded"
                    or target_lc["approval_status"] != "approved"
                ):
                    findings.append(
                        ValidationFinding(
                            rec_loc,
                            "unapproved_conformance_target",
                            (
                                f"Conformance record targets decision "
                                f"'{ref_id}' which is not an active approved "
                                "decision."
                            ),
                        )
                    )
                elif (
                    target_hd["disposition"] == "not_applicable"
                    or target_scope.get("modifiable_locally", True) is False
                ):
                    findings.append(
                        ValidationFinding(
                            rec_loc,
                            "non_actionable_conformance_target",
                            (
                                f"Conformance record targets non-actionable "
                                f"decision '{ref_id}' (not_applicable or "
                                "read-only upstream artifact)."
                            ),
                        )
                    )
            if rec["status"] in {
                "implemented",
                "partially_implemented",
                "deviated",
            } and not rec.get("evidence"):
                findings.append(
                    ValidationFinding(
                        f"{rec_loc}.evidence",
                        "missing_conformance_evidence",
                        (
                            f"Conformance record for '{ref_id}' with status "
                            f"'{rec['status']}' requires at least one "
                            "evidence entry."
                        ),
                    )
                )
            if rec["status"] in {
                "deviated",
                "partially_implemented",
                "not_implemented",
            } and not (
                isinstance(rec.get("notes"), str) and rec["notes"].strip()
            ):
                findings.append(
                    ValidationFinding(
                        f"{rec_loc}.notes",
                        "missing_conformance_notes",
                        (
                            f"Conformance record for '{ref_id}' with status "
                            f"'{rec['status']}' requires non-empty notes."
                        ),
                    )
                )
            _check_evidence_list(
                rec.get("evidence", []), f"{rec_loc}.evidence", findings
            )
            record_statuses.append(rec["status"])

        actionable_local_ids = {
            did
            for did, dec in decisions_by_id.items()
            if dec["lifecycle"]["review_status"] != "superseded"
            and dec["lifecycle"]["approval_status"] == "approved"
            and dec["human_decision"]["disposition"] != "not_applicable"
            and (dec.get("artifact_scope") or {}).get(
                "modifiable_locally", True
            )
            is not False
        }
        if imp_status == "verified":
            if any(st != "implemented" for st in record_statuses):
                findings.append(
                    ValidationFinding(
                        "implementation_verification.status",
                        "conformance_status_conflict",
                        (
                            "Verification status 'verified' requires every "
                            "conformance record to have status 'implemented'."
                        ),
                    )
                )
            missing_ids = sorted(actionable_local_ids - seen_conf_ids)
            if missing_ids:
                findings.append(
                    ValidationFinding(
                        "implementation_verification.conformance_records",
                        "missing_conformance_records",
                        (
                            "Verification status 'verified' is missing "
                            "conformance records for approved decisions: "
                            f"{', '.join(missing_ids)}."
                        ),
                    )
                )
        elif imp_status == "verified_with_deviations":
            if any(st == "not_implemented" for st in record_statuses):
                findings.append(
                    ValidationFinding(
                        "implementation_verification.status",
                        "conformance_status_conflict",
                        (
                            "Verification status 'verified_with_deviations' "
                            "cannot contain 'not_implemented' records."
                        ),
                    )
                )
            if not any(
                st in {"deviated", "partially_implemented"}
                for st in record_statuses
            ):
                findings.append(
                    ValidationFinding(
                        "implementation_verification.status",
                        "conformance_status_conflict",
                        (
                            "Verification status 'verified_with_deviations' "
                            "requires at least one 'deviated' or "
                            "'partially_implemented' record."
                        ),
                    )
                )
            missing_ids = sorted(actionable_local_ids - seen_conf_ids)
            if missing_ids:
                findings.append(
                    ValidationFinding(
                        "implementation_verification.conformance_records",
                        "missing_conformance_records",
                        (
                            "Verification status 'verified_with_deviations' "
                            "is missing conformance records for approved "
                            f"decisions: {', '.join(missing_ids)}."
                        ),
                    )
                )
    return exp_types_by_id


def _check_code_walkthroughs(
    data: dict[str, Any],
    decisions_by_id: dict[str, dict[str, Any]],
    exp_types_by_id: dict[str, str],
    diagram_ids: set[str],
    findings: list[ValidationFinding],
) -> set[str]:
    cw_ids: set[str] = set()
    for idx, cw in enumerate(data.get("code_walkthroughs", [])):
        cwid = cw["id"]
        loc = f"code_walkthroughs[{idx}]"
        if cwid in cw_ids:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_walkthrough_id",
                    f"Duplicate code walkthrough ID '{cwid}'.",
                )
            )
        cw_ids.add(cwid)

        exp_ref = cw["expansion_request_id"]
        if exp_ref not in exp_types_by_id:
            findings.append(
                ValidationFinding(
                    f"{loc}.expansion_request_id",
                    "unknown_expansion_ref",
                    (
                        f"Walkthrough '{cwid}' references unknown expansion "
                        f"request '{exp_ref}'."
                    ),
                )
            )
        elif exp_types_by_id[exp_ref] != "drill_down_code":
            findings.append(
                ValidationFinding(
                    f"{loc}.expansion_request_id",
                    "invalid_walkthrough_expansion_type",
                    (
                        f"Walkthrough '{cwid}' references '{exp_ref}' with "
                        f"type '{exp_types_by_id[exp_ref]}', not "
                        "'drill_down_code'."
                    ),
                )
            )

        for tidx, ctarget in enumerate(cw.get("targets", [])):
            tloc = f"{loc}.targets[{tidx}]"
            if not ctarget["path"].strip():
                findings.append(
                    ValidationFinding(
                        f"{tloc}.path",
                        "blank_code_target_path",
                        f"Walkthrough '{cwid}' code target path is blank.",
                    )
                )
            _check_line_range(ctarget.get("lines"), f"{tloc}.lines", findings)
            _check_symbol_field(
                ctarget.get("symbol"), f"{tloc}.symbol", findings
            )

        for rel_id in cw.get("related_decisions", []):
            if rel_id not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        f"{loc}.related_decisions",
                        "unknown_decision_ref",
                        (
                            f"Walkthrough '{cwid}' references unknown "
                            f"decision '{rel_id}'."
                        ),
                    )
                )

        for gidx, diag in enumerate(cw.get("diagrams", [])):
            gid = diag["id"]
            if gid in diagram_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.diagrams[{gidx}]",
                        "duplicate_diagram_id",
                        f"Duplicate diagram ID '{gid}'.",
                    )
                )
            diagram_ids.add(gid)

        for aidx, ann in enumerate(cw.get("annotations", [])):
            aloc_ann = f"{loc}.annotations[{aidx}]"
            if not ann["path"].strip():
                findings.append(
                    ValidationFinding(
                        f"{aloc_ann}.path",
                        "blank_code_target_path",
                        f"Walkthrough '{cwid}' annotation path is blank.",
                    )
                )
            _check_line_range(ann.get("lines"), f"{aloc_ann}.lines", findings)
            _check_symbol_field(
                ann.get("symbol"), f"{aloc_ann}.symbol", findings
            )
            ann_dec = ann.get("related_decision_id")
            if ann_dec is not None and ann_dec not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        f"{loc}.annotations[{aidx}].related_decision_id",
                        "unknown_decision_ref",
                        (
                            f"Walkthrough '{cwid}' annotation references "
                            f"unknown decision '{ann_dec}'."
                        ),
                    )
                )

        cw_opt_ids: set[str] = set()
        for oidx, opt in enumerate(cw.get("options", [])):
            oid = opt["id"]
            if oid in cw_opt_ids:
                findings.append(
                    ValidationFinding(
                        f"{loc}.options[{oidx}]",
                        "duplicate_option_id",
                        f"Duplicate option ID '{oid}' in walkthrough '{cwid}'.",
                    )
                )
            cw_opt_ids.add(oid)

        _check_comments_list(
            cw.get("comments", []), f"{loc}.comments", findings
        )
        cw_app_ids: set[str] = set()
        cw_approved_entries = 0
        for aidx, app in enumerate(cw.get("approvals", [])):
            aid = app["id"]
            aloc = f"{loc}.approvals[{aidx}]"
            if not isinstance(aid, str) or not aid.strip():
                findings.append(
                    ValidationFinding(
                        f"{aloc}.id",
                        "blank_approval_id",
                        f"Approval ID in '{cwid}' must not be blank.",
                    )
                )
            if aid in cw_app_ids:
                findings.append(
                    ValidationFinding(
                        aloc,
                        "duplicate_approval_id",
                        f"Duplicate approval ID '{aid}' in '{cwid}'.",
                    )
                )
            cw_app_ids.add(aid)
            _check_actor(app.get("reviewer"), f"{aloc}.reviewer", findings)
            app_sel = app.get("selected_option_id")
            if app_sel is not None and app_sel not in cw_opt_ids:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.selected_option_id",
                        "unknown_option",
                        f"Walkthrough approval '{aid}' references unknown "
                        f"option '{app_sel}'.",
                    )
                )
            if app["status"] == "approved":
                cw_approved_entries += 1
            elif app.get("approved_in_version") is not None:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.approved_in_version",
                        "unexpected_approved_in_version",
                        f"Walkthrough approval '{aid}' must not set "
                        "approved_in_version when not approved.",
                    )
                )

        cw_lc = cw.get("lifecycle")
        if isinstance(cw_lc, dict):
            cw_app_st = cw_lc["approval_status"]
            if cw_app_st == "approved":
                if cw_approved_entries == 0:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.approvals",
                            "missing_walkthrough_approval",
                            f"Approved walkthrough '{cwid}' requires at least "
                            "one approval entry with status 'approved'.",
                        )
                    )
            else:
                if cw_lc.get("approved_in_version") is not None:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.lifecycle.approved_in_version",
                            "unexpected_approved_in_version",
                            f"Walkthrough '{cwid}' is '{cw_app_st}' and must "
                            "not set approved_in_version.",
                        )
                    )
                if cw_app_st != "superseded" and cw_approved_entries > 0:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.approvals",
                            "unexpected_walkthrough_approval",
                            f"Walkthrough '{cwid}' is '{cw_app_st}' and cannot "
                            "contain entries with status 'approved'.",
                        )
                    )
        elif cw_approved_entries > 0:
            findings.append(
                ValidationFinding(
                    f"{loc}.approvals",
                    "unexpected_walkthrough_approval",
                    f"Walkthrough '{cwid}' has no lifecycle block and cannot "
                    "contain entries with status 'approved'.",
                )
            )

        seen_ann_ids: set[str] = set()
        for aidx, ann in enumerate(cw.get("annotations", [])):
            anloc = f"{loc}.annotations[{aidx}]"
            if "id" in ann and ann["id"] is not None:
                raw_aid = ann["id"]
                if not isinstance(raw_aid, str) or not raw_aid.strip():
                    findings.append(
                        ValidationFinding(
                            f"{anloc}.id",
                            "blank_annotation_id",
                            f"Annotation ID in walkthrough '{cwid}' must not "
                            "be blank.",
                        )
                    )
                elif raw_aid in seen_ann_ids:
                    findings.append(
                        ValidationFinding(
                            f"{anloc}.id",
                            "duplicate_annotation_id",
                            f"Duplicate annotation ID '{raw_aid}' in "
                            f"walkthrough '{cwid}'.",
                        )
                    )
                else:
                    seen_ann_ids.add(raw_aid)
            _check_comments_list(
                ann.get("comments", []), f"{anloc}.comments", findings
            )
            ann_app_ids: set[str] = set()
            ann_approved = 0
            for pidx, app in enumerate(ann.get("approvals", [])):
                aid = app["id"]
                ploc = f"{anloc}.approvals[{pidx}]"
                if not isinstance(aid, str) or not aid.strip():
                    findings.append(
                        ValidationFinding(
                            f"{ploc}.id",
                            "blank_approval_id",
                            "Annotation approval ID must not be blank.",
                        )
                    )
                if aid in ann_app_ids:
                    findings.append(
                        ValidationFinding(
                            ploc,
                            "duplicate_approval_id",
                            f"Duplicate annotation approval ID '{aid}'.",
                        )
                    )
                ann_app_ids.add(aid)
                _check_actor(app.get("reviewer"), f"{ploc}.reviewer", findings)
                ann_sel = app.get("selected_option_id")
                if ann_sel is not None and ann_sel not in cw_opt_ids:
                    findings.append(
                        ValidationFinding(
                            f"{ploc}.selected_option_id",
                            "unknown_option",
                            f"Annotation approval '{aid}' references unknown "
                            f"option '{ann_sel}'.",
                        )
                    )
                if app["status"] == "approved":
                    ann_approved += 1
                elif app.get("approved_in_version") is not None:
                    findings.append(
                        ValidationFinding(
                            f"{ploc}.approved_in_version",
                            "unexpected_approved_in_version",
                            f"Annotation approval '{aid}' must not set "
                            "approved_in_version when not approved.",
                        )
                    )
            ann_st = ann.get("approval_status", "pending")
            if ann_st == "approved" and ann_approved == 0:
                findings.append(
                    ValidationFinding(
                        f"{anloc}.approvals",
                        "missing_annotation_approval",
                        "Approved annotation requires at least one approval "
                        "entry with status 'approved'.",
                    )
                )
            elif ann_st != "approved" and ann_approved > 0:
                findings.append(
                    ValidationFinding(
                        f"{anloc}.approvals",
                        "unexpected_annotation_approval",
                        f"Annotation with status '{ann_st}' cannot contain "
                        "entries with status 'approved'.",
                    )
                )
    return cw_ids


def _check_raaml_analyses(
    data: dict[str, Any],
    decisions_by_id: dict[str, dict[str, Any]],
    cw_ids: set[str],
    exp_types_by_id: dict[str, str],
    findings: list[ValidationFinding],
) -> None:
    raaml_list = data.get("raaml_analyses", [])
    raaml_ids: set[str] = set()
    for idx, ra in enumerate(raaml_list):
        rid = ra["id"]
        loc = f"raaml_analyses[{idx}]"
        if rid in raaml_ids:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_raaml_analysis_id",
                    f"Duplicate RAAML analysis ID '{rid}'.",
                )
            )
        raaml_ids.add(rid)

    for idx, ra in enumerate(raaml_list):
        rid = ra["id"]
        loc = f"raaml_analyses[{idx}]"
        atype = ra["analysis_type"]

        exp_ref = ra["expansion_request_id"]
        expected_exp_type = RAAML_EXPANSION_TYPE_MAP[atype]
        if exp_ref not in exp_types_by_id:
            findings.append(
                ValidationFinding(
                    f"{loc}.expansion_request_id",
                    "unknown_expansion_ref",
                    (
                        f"RAAML analysis '{rid}' references unknown expansion "
                        f"request '{exp_ref}'."
                    ),
                )
            )
        elif exp_types_by_id[exp_ref] != expected_exp_type:
            findings.append(
                ValidationFinding(
                    f"{loc}.expansion_request_id",
                    "invalid_raaml_expansion_type",
                    (
                        f"RAAML analysis '{rid}' ({atype}) references "
                        f"'{exp_ref}' with type '{exp_types_by_id[exp_ref]}', "
                        f"not '{expected_exp_type}'."
                    ),
                )
            )

        yaml_path = ra["yaml_path"]
        _check_raaml_yaml_path(yaml_path, f"{loc}.yaml_path", findings)

        transfer_paths = ra.get("transfer_yaml_paths", [])
        if atype == "fmea" and transfer_paths:
            findings.append(
                ValidationFinding(
                    f"{loc}.transfer_yaml_paths",
                    "unexpected_transfer_yaml_paths",
                    (
                        f"FMEA analysis '{rid}' must not set FTA-only "
                        "transfer_yaml_paths."
                    ),
                )
            )
        else:
            seen_transfers: set[str] = set()
            for tidx, tpath in enumerate(transfer_paths):
                tloc = f"{loc}.transfer_yaml_paths[{tidx}]"
                _check_raaml_yaml_path(tpath, tloc, findings)
                if tpath == yaml_path or tpath in seen_transfers:
                    findings.append(
                        ValidationFinding(
                            tloc,
                            "duplicate_transfer_yaml_path",
                            (
                                f"RAAML analysis '{rid}' repeats or "
                                f"self-references transfer YAML '{tpath}'."
                            ),
                        )
                    )
                seen_transfers.add(tpath)

        for tidx, ctarget in enumerate(ra.get("targets", [])):
            tloc = f"{loc}.targets[{tidx}]"
            if not ctarget["path"].strip():
                findings.append(
                    ValidationFinding(
                        f"{tloc}.path",
                        "blank_code_target_path",
                        f"RAAML analysis '{rid}' code target path is blank.",
                    )
                )
            _check_line_range(ctarget.get("lines"), f"{tloc}.lines", findings)
            _check_symbol_field(
                ctarget.get("symbol"), f"{tloc}.symbol", findings
            )

        for rel_id in ra.get("related_decisions", []):
            if rel_id not in decisions_by_id:
                findings.append(
                    ValidationFinding(
                        f"{loc}.related_decisions",
                        "unknown_decision_ref",
                        (
                            f"RAAML analysis '{rid}' references unknown "
                            f"decision '{rel_id}'."
                        ),
                    )
                )

        for lidx, elink in enumerate(ra.get("element_links", [])):
            lloc = f"{loc}.element_links[{lidx}]"
            if not elink["element_id"].strip():
                findings.append(
                    ValidationFinding(
                        f"{lloc}.element_id",
                        "blank_raaml_field",
                        f"RAAML element_id in '{rid}' must not be blank.",
                    )
                )
            if not elink["link_text"].strip():
                findings.append(
                    ValidationFinding(
                        f"{lloc}.link_text",
                        "blank_raaml_field",
                        f"RAAML link_text in '{rid}' must not be blank.",
                    )
                )
            tkind = elink["target_kind"]
            tid = elink.get("target_id")
            if tkind == "decision":
                if tid not in decisions_by_id:
                    findings.append(
                        ValidationFinding(
                            f"{lloc}.target_id",
                            "unknown_decision_ref",
                            (
                                f"RAAML element link in '{rid}' targets "
                                f"unknown decision '{tid}'."
                            ),
                        )
                    )
            elif tkind == "walkthrough":
                if tid not in cw_ids:
                    findings.append(
                        ValidationFinding(
                            f"{lloc}.target_id",
                            "unknown_walkthrough_ref",
                            (
                                f"RAAML element link in '{rid}' targets "
                                f"unknown walkthrough '{tid}'."
                            ),
                        )
                    )
            elif tkind == "raaml_analysis":
                if tid == rid:
                    findings.append(
                        ValidationFinding(
                            f"{lloc}.target_id",
                            "self_reference",
                            (
                                f"RAAML element link in '{rid}' cannot target "
                                "itself."
                            ),
                        )
                    )
                elif tid not in raaml_ids:
                    findings.append(
                        ValidationFinding(
                            f"{lloc}.target_id",
                            "unknown_raaml_ref",
                            (
                                f"RAAML element link in '{rid}' targets "
                                f"unknown RAAML analysis '{tid}'."
                            ),
                        )
                    )
            elif tkind == "component":
                ctarget = elink.get("code_target")
                if isinstance(ctarget, dict):
                    ctloc = f"{lloc}.code_target"
                    if not ctarget["path"].strip():
                        findings.append(
                            ValidationFinding(
                                f"{ctloc}.path",
                                "blank_code_target_path",
                                (
                                    f"RAAML element link component path in "
                                    f"'{rid}' is blank."
                                ),
                            )
                        )
                    _check_line_range(
                        ctarget.get("lines"), f"{ctloc}.lines", findings
                    )
                    _check_symbol_field(
                        ctarget.get("symbol"), f"{ctloc}.symbol", findings
                    )

        _check_comments_list(
            ra.get("comments", []), f"{loc}.comments", findings
        )
        ra_app_ids: set[str] = set()
        ra_approved_entries = 0
        for aidx, app in enumerate(ra.get("approvals", [])):
            aid = app["id"]
            aloc = f"{loc}.approvals[{aidx}]"
            if not isinstance(aid, str) or not aid.strip():
                findings.append(
                    ValidationFinding(
                        f"{aloc}.id",
                        "blank_approval_id",
                        f"Approval ID in '{rid}' must not be blank.",
                    )
                )
            if aid in ra_app_ids:
                findings.append(
                    ValidationFinding(
                        aloc,
                        "duplicate_approval_id",
                        f"Duplicate approval ID '{aid}' in '{rid}'.",
                    )
                )
            ra_app_ids.add(aid)
            _check_actor(app.get("reviewer"), f"{aloc}.reviewer", findings)
            if app["status"] == "approved":
                ra_approved_entries += 1
            elif app.get("approved_in_version") is not None:
                findings.append(
                    ValidationFinding(
                        f"{aloc}.approved_in_version",
                        "unexpected_approved_in_version",
                        (
                            f"RAAML approval '{aid}' must not set "
                            "approved_in_version when not approved."
                        ),
                    )
                )

        ra_lc = ra.get("lifecycle")
        if isinstance(ra_lc, dict):
            ra_app_st = ra_lc["approval_status"]
            if ra_app_st == "approved":
                if ra_approved_entries == 0:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.approvals",
                            "missing_raaml_approval",
                            (
                                f"Approved RAAML analysis '{rid}' requires at "
                                "least one approval entry with status "
                                "'approved'."
                            ),
                        )
                    )
            else:
                if ra_lc.get("approved_in_version") is not None:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.lifecycle.approved_in_version",
                            "unexpected_approved_in_version",
                            (
                                f"RAAML analysis '{rid}' is '{ra_app_st}' and "
                                "must not set approved_in_version."
                            ),
                        )
                    )
                if ra_app_st != "superseded" and ra_approved_entries > 0:
                    findings.append(
                        ValidationFinding(
                            f"{loc}.approvals",
                            "unexpected_raaml_approval",
                            (
                                f"RAAML analysis '{rid}' is '{ra_app_st}' and "
                                "cannot contain entries with status "
                                "'approved'."
                            ),
                        )
                    )
        elif ra_approved_entries > 0:
            findings.append(
                ValidationFinding(
                    f"{loc}.approvals",
                    "unexpected_raaml_approval",
                    (
                        f"RAAML analysis '{rid}' has no lifecycle block and "
                        "cannot contain entries with status 'approved'."
                    ),
                )
            )


def _check_integrity_and_history(
    data: dict[str, Any], findings: list[ValidationFinding]
) -> None:
    integrity = data["review"].get("integrity", {})
    declared = integrity.get("content_sha256")
    if declared is not None:
        actual = compute_content_sha256(data)
        if declared != actual:
            findings.append(
                ValidationFinding(
                    "review.integrity.content_sha256",
                    "integrity_hash_mismatch",
                    f"Declared SHA-256 '{declared}' does not match computed "
                    f"'{actual}'.",
                )
            )

    history = data.get("version_history", [])
    versions: list[str] = []
    seen_versions: set[str] = set()
    prev_tuple: tuple[int, int, int] | None = None
    for idx, entry in enumerate(history):
        ver = entry["version"]
        ver_tuple = _parse_version_tuple(ver)
        if ver in seen_versions:
            findings.append(
                ValidationFinding(
                    f"version_history[{idx}].version",
                    "duplicate_version_history",
                    f"Duplicate version '{ver}' in version_history.",
                )
            )
        elif prev_tuple is not None and ver_tuple <= prev_tuple:
            findings.append(
                ValidationFinding(
                    f"version_history[{idx}].version",
                    "unordered_version_history",
                    f"Version '{ver}' in version_history is not strictly "
                    "increasing.",
                )
            )
        seen_versions.add(ver)
        versions.append(ver)
        prev_tuple = ver_tuple

    current_ver = data["review"]["version"]
    if not versions or versions[-1] != current_ver:
        findings.append(
            ValidationFinding(
                "version_history",
                "missing_current_version",
                (
                    f"Latest version_history entry must match current review "
                    f"version '{current_ver}'."
                ),
            )
        )

    for idx, dec in enumerate(data.get("decisions", [])):
        did = dec["id"]
        lc = dec["lifecycle"]
        for field in (
            "introduced_in_version",
            "last_modified_in_version",
            "approved_in_version",
        ):
            val = lc.get(field)
            if val is not None and val not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"decisions[{idx}].lifecycle.{field}",
                        "unknown_version_ref",
                        (
                            f"Decision '{did}' {field} '{val}' is not in "
                            "version_history."
                        ),
                    )
                )
        intro_ver = lc.get("introduced_in_version")
        mod_ver = lc.get("last_modified_in_version")
        app_ver = lc.get("approved_in_version")
        if intro_ver in seen_versions:
            intro_t = _parse_version_tuple(intro_ver)
            if (
                mod_ver in seen_versions
                and _parse_version_tuple(mod_ver) < intro_t
            ):
                findings.append(
                    ValidationFinding(
                        f"decisions[{idx}].lifecycle.last_modified_in_version",
                        "invalid_version_order",
                        (
                            f"Decision '{did}' last_modified_in_version "
                            f"'{mod_ver}' precedes introduced_in_version "
                            f"'{intro_ver}'."
                        ),
                    )
                )
            if (
                app_ver is not None
                and app_ver in seen_versions
                and _parse_version_tuple(app_ver) < intro_t
            ):
                findings.append(
                    ValidationFinding(
                        f"decisions[{idx}].lifecycle.approved_in_version",
                        "invalid_version_order",
                        (
                            f"Decision '{did}' approved_in_version "
                            f"'{app_ver}' precedes introduced_in_version "
                            f"'{intro_ver}'."
                        ),
                    )
                )
        for aidx, app in enumerate(dec["human_decision"].get("approvals", [])):
            aver = app.get("approved_in_version")
            if aver is not None and aver not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"decisions[{idx}].human_decision.approvals[{aidx}]"
                        ".approved_in_version",
                        "unknown_version_ref",
                        f"Approval '{app['id']}' version '{aver}' is not in "
                        "version_history.",
                    )
                )
            elif (
                aver is not None
                and aver in seen_versions
                and intro_ver in seen_versions
                and _parse_version_tuple(aver) < intro_t
            ):
                findings.append(
                    ValidationFinding(
                        f"decisions[{idx}].human_decision.approvals[{aidx}]"
                        ".approved_in_version",
                        "invalid_version_order",
                        (
                            f"Approval '{app['id']}' approved_in_version "
                            f"'{aver}' precedes introduced_in_version "
                            f"'{intro_ver}'."
                        ),
                    )
                )

    for idx, cw in enumerate(data.get("code_walkthroughs", [])):
        cw_lc = cw.get("lifecycle")
        if isinstance(cw_lc, dict):
            cw_ver = cw_lc.get("approved_in_version")
            if cw_ver is not None and cw_ver not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"code_walkthroughs[{idx}].lifecycle"
                        ".approved_in_version",
                        "unknown_version_ref",
                        f"Walkthrough '{cw['id']}' approved_in_version "
                        f"'{cw_ver}' is not in version_history.",
                    )
                )
        for aidx, app in enumerate(cw.get("approvals", [])):
            aver = app.get("approved_in_version")
            if aver is not None and aver not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"code_walkthroughs[{idx}].approvals[{aidx}]"
                        ".approved_in_version",
                        "unknown_version_ref",
                        f"Walkthrough approval '{app['id']}' version '{aver}' "
                        "is not in version_history.",
                    )
                )
        for nidx, ann in enumerate(cw.get("annotations", [])):
            for aidx, app in enumerate(ann.get("approvals", [])):
                aver = app.get("approved_in_version")
                if aver is not None and aver not in seen_versions:
                    findings.append(
                        ValidationFinding(
                            f"code_walkthroughs[{idx}].annotations[{nidx}]"
                            f".approvals[{aidx}].approved_in_version",
                            "unknown_version_ref",
                            f"Annotation approval '{app['id']}' version "
                            f"'{aver}' is not in version_history.",
                        )
                    )

    for idx, ra in enumerate(data.get("raaml_analyses", [])):
        ra_lc = ra.get("lifecycle")
        if isinstance(ra_lc, dict):
            ra_ver = ra_lc.get("approved_in_version")
            if ra_ver is not None and ra_ver not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"raaml_analyses[{idx}].lifecycle.approved_in_version",
                        "unknown_version_ref",
                        (
                            f"RAAML analysis '{ra['id']}' approved_in_version "
                            f"'{ra_ver}' is not in version_history."
                        ),
                    )
                )
        for aidx, app in enumerate(ra.get("approvals", [])):
            aver = app.get("approved_in_version")
            if aver is not None and aver not in seen_versions:
                findings.append(
                    ValidationFinding(
                        f"raaml_analyses[{idx}].approvals[{aidx}]"
                        ".approved_in_version",
                        "unknown_version_ref",
                        (
                            f"RAAML approval '{app['id']}' version '{aver}' "
                            "is not in version_history."
                        ),
                    )
                )

    for idx, req in enumerate(
        data["review_evolution"].get("expansion_requests", [])
    ):
        eid = req["id"]
        res_ver = req["processing"].get("resolved_in_version")
        if res_ver is not None and res_ver not in seen_versions:
            findings.append(
                ValidationFinding(
                    f"review_evolution.expansion_requests[{idx}]"
                    ".processing.resolved_in_version",
                    "unknown_version_ref",
                    (
                        f"Expansion '{eid}' resolved_in_version '{res_ver}' "
                        "is not in version_history."
                    ),
                )
            )


def validate_transition(
    previous: dict[str, Any], current: dict[str, Any]
) -> list[ValidationFinding]:
    """Validate review ID, version increment, history, and answer retention."""
    findings: list[ValidationFinding] = []
    if previous["review"]["id"] != current["review"]["id"]:
        findings.append(
            ValidationFinding(
                "review.id",
                "review_id_changed",
                (
                    f"Review ID changed from '{previous['review']['id']}' to "
                    f"'{current['review']['id']}'."
                ),
            )
        )

    prev_ver = _parse_version_tuple(previous["review"]["version"])
    curr_ver = _parse_version_tuple(current["review"]["version"])
    if curr_ver <= prev_ver:
        findings.append(
            ValidationFinding(
                "review.version",
                "version_not_incremented",
                (
                    f"Regenerated version '{current['review']['version']}' "
                    f"must be greater than '{previous['review']['version']}'."
                ),
            )
        )

    curr_hist = {e["version"] for e in current.get("version_history", [])}
    for entry in previous.get("version_history", []):
        pver = entry["version"]
        if pver not in curr_hist:
            findings.append(
                ValidationFinding(
                    "version_history",
                    "dropped_version_history",
                    f"Prior version_history entry '{pver}' disappeared.",
                )
            )

    reapproval_ids: set[str] = set()
    for entry in current.get("version_history", []):
        if entry.get("version") == current["review"]["version"]:
            report = entry.get("change_report") or {}
            reapproval_ids.update(
                report.get("decisions_requiring_reapproval") or []
            )

    curr_decisions = {d["id"]: d for d in current.get("decisions", [])}
    for prev_dec in previous.get("decisions", []):
        did = prev_dec["id"]
        if did not in curr_decisions:
            findings.append(
                ValidationFinding(
                    f"decisions.{did}",
                    "dropped_decision_id",
                    (
                        f"Decision '{did}' from previous version disappeared; "
                        "preserve it or mark it superseded."
                    ),
                )
            )
            continue

        prev_hd = prev_dec["human_decision"]
        curr_dec = curr_decisions[did]
        curr_hd = curr_dec["human_decision"]
        prev_lc = prev_dec["lifecycle"]
        curr_lc = curr_dec["lifecycle"]

        if curr_lc.get("introduced_in_version") != prev_lc.get(
            "introduced_in_version"
        ):
            findings.append(
                ValidationFinding(
                    f"decisions.{did}.lifecycle.introduced_in_version",
                    "provenance_not_preserved",
                    (
                        f"Decision '{did}' changed introduced_in_version from "
                        f"'{prev_lc.get('introduced_in_version')}' to "
                        f"'{curr_lc.get('introduced_in_version')}'."
                    ),
                )
            )

        if prev_hd["disposition"] == "pending":
            for note_key in (
                "selected_option_id",
                "custom_solution",
                "additional_requirements",
                "approvals",
                "comments",
            ):
                if curr_hd.get(note_key) != prev_hd.get(note_key):
                    findings.append(
                        ValidationFinding(
                            f"decisions.{did}.human_decision.{note_key}",
                            "answer_not_preserved",
                            (
                                f"Human input '{note_key}' on pending "
                                f"decision '{did}' changed during regeneration."
                            ),
                        )
                    )
            if curr_hd["disposition"] != "pending":
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.human_decision.disposition",
                        "answer_not_preserved",
                        (
                            f"Pending decision '{did}' disposition changed "
                            f"to '{curr_hd['disposition']}' during "
                            "regeneration."
                        ),
                    )
                )
            if curr_lc["review_status"] != "superseded":
                for lc_key in ("approval_status", "approved_in_version"):
                    if curr_lc.get(lc_key) != prev_lc.get(lc_key):
                        findings.append(
                            ValidationFinding(
                                f"decisions.{did}.lifecycle.{lc_key}",
                                "approval_not_preserved",
                                (
                                    f"Pending decision '{did}' lifecycle field "
                                    f"'{lc_key}' changed during regeneration."
                                ),
                            )
                        )
            continue

        reapproval_ok = (
            prev_lc["approval_status"] == "approved"
            and curr_lc["review_status"] == "needs_reapproval"
            and did in reapproval_ids
            and curr_lc["approval_status"] == "pending"
            and curr_lc["approved_in_version"] is None
        )
        preserved_keys = (
            "disposition",
            "selected_option_id",
            "custom_solution",
            "additional_requirements",
            "approvals",
            "comments",
        )
        for key in preserved_keys:
            if curr_hd.get(key) != prev_hd.get(key):
                if key == "approvals" and reapproval_ok:
                    continue
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.human_decision.{key}",
                        "answer_not_preserved",
                        (
                            f"Existing human decision field '{key}' for "
                            f"'{did}' changed during regeneration."
                        ),
                    )
                )

        if curr_lc["review_status"] != "superseded" and not reapproval_ok:
            for lc_key in ("approval_status", "approved_in_version"):
                if curr_lc.get(lc_key) != prev_lc.get(lc_key):
                    findings.append(
                        ValidationFinding(
                            f"decisions.{did}.lifecycle.{lc_key}",
                            "approval_not_preserved",
                            (
                                f"Lifecycle field '{lc_key}' for '{did}' "
                                "changed without superseding or recorded "
                                "reapproval."
                            ),
                        )
                    )

    curr_exp_ids = {
        req["id"]
        for req in current["review_evolution"].get("expansion_requests", [])
    }
    for prev_req in previous["review_evolution"].get("expansion_requests", []):
        eid = prev_req["id"]
        if eid not in curr_exp_ids:
            findings.append(
                ValidationFinding(
                    f"review_evolution.expansion_requests.{eid}",
                    "dropped_expansion_request",
                    (
                        f"Prior expansion request '{eid}' disappeared; keep it "
                        "resolved, deferred, rejected, or open."
                    ),
                )
            )

    curr_cws = {cw["id"]: cw for cw in current.get("code_walkthroughs", [])}
    for prev_cw in previous.get("code_walkthroughs", []):
        cwid = prev_cw["id"]
        if cwid not in curr_cws:
            findings.append(
                ValidationFinding(
                    f"code_walkthroughs.{cwid}",
                    "dropped_walkthrough_id",
                    (
                        f"Prior code walkthrough '{cwid}' disappeared during "
                        "regeneration."
                    ),
                )
            )
            continue
        curr_cw = curr_cws[cwid]
        if curr_cw["expansion_request_id"] != prev_cw["expansion_request_id"]:
            findings.append(
                ValidationFinding(
                    f"code_walkthroughs.{cwid}.expansion_request_id",
                    "provenance_not_preserved",
                    (
                        f"Walkthrough '{cwid}' changed expansion_request_id "
                        f"from '{prev_cw['expansion_request_id']}' to "
                        f"'{curr_cw['expansion_request_id']}'."
                    ),
                )
            )

        prev_cw_lc = prev_cw.get("lifecycle") or {}
        curr_cw_lc = curr_cw.get("lifecycle") or {}
        cw_superseded = curr_cw_lc.get("review_status") == "superseded"
        cw_reapproval_ok = (
            prev_cw_lc.get("approval_status") == "approved"
            and curr_cw_lc.get("review_status") == "needs_reapproval"
            and cwid in reapproval_ids
            and curr_cw_lc.get("approval_status") == "pending"
            and curr_cw_lc.get("approved_in_version") is None
        )
        if not cw_superseded and (curr_cw.get("comments") or []) != (
            prev_cw.get("comments") or []
        ):
            findings.append(
                ValidationFinding(
                    f"code_walkthroughs.{cwid}.comments",
                    "walkthrough_answer_not_preserved",
                    (
                        f"Walkthrough '{cwid}' field 'comments' changed "
                        "during regeneration."
                    ),
                )
            )
        if not cw_superseded and not cw_reapproval_ok:
            if (curr_cw.get("approvals") or []) != (
                prev_cw.get("approvals") or []
            ):
                findings.append(
                    ValidationFinding(
                        f"code_walkthroughs.{cwid}.approvals",
                        "walkthrough_answer_not_preserved",
                        (
                            f"Walkthrough '{cwid}' field 'approvals' changed "
                            "during regeneration."
                        ),
                    )
                )
            for lc_key in ("approval_status", "approved_in_version"):
                if prev_cw_lc.get(lc_key) != curr_cw_lc.get(lc_key):
                    findings.append(
                        ValidationFinding(
                            f"code_walkthroughs.{cwid}.lifecycle.{lc_key}",
                            "walkthrough_approval_not_preserved",
                            (
                                f"Walkthrough '{cwid}' lifecycle '{lc_key}' "
                                "changed without superseding or recorded "
                                "reapproval."
                            ),
                        )
                    )

        curr_anns_by_id = {
            a["id"]: a for a in curr_cw.get("annotations", []) if a.get("id")
        }
        curr_anns_by_loc = {
            (a["path"], a["lines"]): a for a in curr_cw.get("annotations", [])
        }
        for prev_ann in prev_cw.get("annotations", []):
            prev_aid = prev_ann.get("id")
            loc_key = (prev_ann["path"], prev_ann["lines"])
            curr_ann = (
                curr_anns_by_id.get(prev_aid) if prev_aid else None
            ) or curr_anns_by_loc.get(loc_key)
            ann_label = prev_aid or f"{prev_ann['path']}:{prev_ann['lines']}"
            if curr_ann is None:
                if (
                    prev_ann.get("approval_status") == "approved"
                    or prev_ann.get("approvals")
                    or prev_ann.get("comments")
                ) and not cw_superseded:
                    findings.append(
                        ValidationFinding(
                            f"code_walkthroughs.{cwid}.annotations.{ann_label}",
                            "dropped_reviewed_annotation",
                            (
                                f"Reviewed annotation '{ann_label}' in "
                                f"walkthrough '{cwid}' disappeared during "
                                "regeneration."
                            ),
                        )
                    )
                continue
            ann_reapproval_ok = (
                prev_ann.get("approval_status") == "approved"
                and curr_ann.get("approval_status") == "needs_reapproval"
                and (
                    cw_reapproval_ok
                    or cwid in reapproval_ids
                    or ann_label in reapproval_ids
                )
            )
            if not cw_superseded and (curr_ann.get("comments") or []) != (
                prev_ann.get("comments") or []
            ):
                findings.append(
                    ValidationFinding(
                        f"code_walkthroughs.{cwid}.annotations."
                        f"{ann_label}.comments",
                        "annotation_answer_not_preserved",
                        (
                            f"Annotation '{ann_label}' field 'comments' "
                            f"in '{cwid}' changed during regeneration."
                        ),
                    )
                )
            if not cw_superseded and not ann_reapproval_ok:
                if curr_ann.get("approval_status", "pending") != prev_ann.get(
                    "approval_status", "pending"
                ):
                    findings.append(
                        ValidationFinding(
                            f"code_walkthroughs.{cwid}.annotations."
                            f"{ann_label}.approval_status",
                            "annotation_answer_not_preserved",
                            (
                                f"Annotation '{ann_label}' field "
                                f"'approval_status' in '{cwid}' changed "
                                "during regeneration."
                            ),
                        )
                    )
                if (curr_ann.get("approvals") or []) != (
                    prev_ann.get("approvals") or []
                ):
                    findings.append(
                        ValidationFinding(
                            f"code_walkthroughs.{cwid}.annotations."
                            f"{ann_label}.approvals",
                            "annotation_answer_not_preserved",
                            (
                                f"Annotation '{ann_label}' field 'approvals' "
                                f"in '{cwid}' changed during regeneration."
                            ),
                        )
                    )

    curr_raaml = {ra["id"]: ra for ra in current.get("raaml_analyses", [])}
    for prev_ra in previous.get("raaml_analyses", []):
        rid = prev_ra["id"]
        if rid not in curr_raaml:
            findings.append(
                ValidationFinding(
                    f"raaml_analyses.{rid}",
                    "dropped_raaml_analysis_id",
                    (
                        f"Prior RAAML analysis '{rid}' disappeared during "
                        "regeneration."
                    ),
                )
            )
            continue
        curr_ra = curr_raaml[rid]
        if curr_ra["expansion_request_id"] != prev_ra["expansion_request_id"]:
            findings.append(
                ValidationFinding(
                    f"raaml_analyses.{rid}.expansion_request_id",
                    "provenance_not_preserved",
                    (
                        f"RAAML analysis '{rid}' changed expansion_request_id "
                        f"from '{prev_ra['expansion_request_id']}' to "
                        f"'{curr_ra['expansion_request_id']}'."
                    ),
                )
            )
        prev_ra_lc = prev_ra.get("lifecycle") or {}
        curr_ra_lc = curr_ra.get("lifecycle") or {}
        ra_superseded = curr_ra_lc.get("review_status") == "superseded"
        ra_reapproval_ok = (
            prev_ra_lc.get("approval_status") == "approved"
            and curr_ra_lc.get("review_status") == "needs_reapproval"
            and rid in reapproval_ids
            and curr_ra_lc.get("approval_status") == "pending"
            and curr_ra_lc.get("approved_in_version") is None
        )
        if not ra_superseded and (curr_ra.get("comments") or []) != (
            prev_ra.get("comments") or []
        ):
            findings.append(
                ValidationFinding(
                    f"raaml_analyses.{rid}.comments",
                    "raaml_answer_not_preserved",
                    (
                        f"RAAML analysis '{rid}' field 'comments' changed "
                        "during regeneration."
                    ),
                )
            )
        if not ra_superseded and not ra_reapproval_ok:
            if (curr_ra.get("approvals") or []) != (
                prev_ra.get("approvals") or []
            ):
                findings.append(
                    ValidationFinding(
                        f"raaml_analyses.{rid}.approvals",
                        "raaml_answer_not_preserved",
                        (
                            f"RAAML analysis '{rid}' field 'approvals' "
                            "changed during regeneration."
                        ),
                    )
                )
            for lc_key in ("approval_status", "approved_in_version"):
                if prev_ra_lc.get(lc_key) != curr_ra_lc.get(lc_key):
                    findings.append(
                        ValidationFinding(
                            f"raaml_analyses.{rid}.lifecycle.{lc_key}",
                            "raaml_approval_not_preserved",
                            (
                                f"RAAML analysis '{rid}' lifecycle '{lc_key}' "
                                "changed without superseding or recorded "
                                "reapproval."
                            ),
                        )
                    )

    return findings


def validate_review_data(
    data: Any,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    *,
    previous_data: Any = None,
    strict_completion: bool = False,
    repo: Path | None = None,
    check_symbols: bool = False,
) -> list[ValidationFinding]:
    """Run JSON Schema, semantic, repo evidence, and transition checks."""
    repo_root: Path | None = None
    if repo is not None:
        repo_root = Path(repo).resolve()
        if not repo_root.is_dir():
            raise FileNotFoundError(f"Repository directory not found: {repo}")
    if check_symbols and repo_root is None:
        raise ValueError("--check-symbols requires --repo <target>.")

    findings = _validate_json_schema(data, schema_path)
    if findings or not isinstance(data, dict):
        return findings

    _check_all_datetimes(data, findings)
    domain_sections, domain_applicable, _ = _check_domains(data, findings)
    decisions_by_id, diagram_ids = _check_decisions(
        data, domain_sections, domain_applicable, findings
    )
    exp_types_by_id = _check_uncertainties_and_evolution(
        data, domain_sections, decisions_by_id, findings
    )
    cw_ids = _check_code_walkthroughs(
        data, decisions_by_id, exp_types_by_id, diagram_ids, findings
    )
    _check_raaml_analyses(
        data, decisions_by_id, cw_ids, exp_types_by_id, findings
    )
    _check_integrity_and_history(data, findings)
    if repo_root is not None:
        _check_repo_evidence(data, repo_root, findings)
        _check_related_components(data, repo_root, findings)
        if check_symbols:
            _check_evidence_symbols(data, repo_root, findings)

    if strict_completion:
        for did, dec in decisions_by_id.items():
            lc = dec["lifecycle"]
            rev_st = lc["review_status"]
            if rev_st == "superseded":
                continue
            disp = dec["human_decision"]["disposition"]
            app_st = lc["approval_status"]
            if disp in {"pending", "requires_investigation"}:
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.human_decision.disposition",
                        "incomplete_decision",
                        f"Decision '{did}' is still '{disp}'.",
                    )
                )
            elif rev_st in {
                "unreviewed",
                "needs_investigation",
                "needs_reapproval",
            }:
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.lifecycle.review_status",
                        "incomplete_decision",
                        f"Decision '{did}' review_status is '{rev_st}'.",
                    )
                )
            elif app_st == "pending":
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.lifecycle.approval_status",
                        "incomplete_decision",
                        f"Decision '{did}' approval_status is 'pending'.",
                    )
                )

    if previous_data is not None:
        prev_findings = validate_review_data(previous_data, schema_path)
        if prev_findings or not isinstance(previous_data, dict):
            findings.append(
                ValidationFinding(
                    "previous",
                    "invalid_previous_review",
                    "Previous review YAML failed validation.",
                )
            )
        else:
            findings.extend(validate_transition(previous_data, data))

    return findings


def _load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 (valid), 1 (findings), or 2 (error)."""
    parser = argparse.ArgumentParser(
        description="Validate an AIR Review YAML file."
    )
    parser.add_argument("review_yaml", type=Path, help="Path to review YAML.")
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="Path to AIR JSON Schema file.",
    )
    parser.add_argument(
        "--previous",
        type=Path,
        default=None,
        help="Optional previous review YAML to check answer preservation.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help=(
            "Target repository root to verify evidence, code_targets, "
            "annotations, raaml_analyses, and conformance paths and line "
            "limits."
        ),
    )
    parser.add_argument(
        "--strict-completion",
        action="store_true",
        help="Fail if any decision is pending or requires_investigation.",
    )
    parser.add_argument(
        "--check-symbols",
        action="store_true",
        help=(
            "Warn when a cited evidence symbol is absent from its line range "
            "and enclosing definition (requires --repo)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit validation report as JSON.",
    )
    parser.add_argument(
        "--print-sha256",
        action="store_true",
        help="Print canonical content_sha256 digest and exit.",
    )
    args = parser.parse_args(argv)
    if args.check_symbols and args.repo is None:
        print(
            "error: --check-symbols requires --repo <target>.", file=sys.stderr
        )
        return 2

    try:
        data = _load_yaml(args.review_yaml)
        if args.print_sha256:
            if not isinstance(data, dict):
                raise ValueError("Review YAML root must be a mapping.")
            print(compute_content_sha256(data))
            return 0
        prev_data = _load_yaml(args.previous) if args.previous else None
        findings = validate_review_data(
            data,
            args.schema,
            previous_data=prev_data,
            strict_completion=args.strict_completion,
            repo=args.repo,
            check_symbols=args.check_symbols,
        )
    except (
        OSError,
        yaml.YAMLError,
        ValueError,
        TypeError,
        RuntimeError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    error_findings = [f for f in findings if f.severity == "error"]
    if args.as_json:
        payload = {
            "valid": len(error_findings) == 0,
            "file": str(args.review_yaml),
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"{f.location}: [{f.code}] ({f.severity}) {f.message}")
        if not findings:
            print(f"VALID: {args.review_yaml}")

    return 1 if error_findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
