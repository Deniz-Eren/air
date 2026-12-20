#!/usr/bin/env python3
##
# @file     handover_review.py
# @brief    Completion checks, approval sealing, handover preflight, conformance
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""CLI tool for AIR completion checks, handover preflight, and conformance."""

# need:: COMP_HANDOVER_0001
# need:: ARC_HANDOVER_0001
# need:: ICD_HANDOVER_0001

from __future__ import annotations

import argparse
import copy
import datetime
import html
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "tools" / "air") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools" / "air"))

from code_fingerprint import (
    RAAML_YAML_DIR,
    ComponentParseError,
    compute_review_body_sha256,
    compute_source_fingerprint,
    get_git_user_identity,
    inspect_raaml_yaml_tree,
    read_raaml_disk_text,
    stamp_review_hashes,
)
from raaml_integration import (
    RaamlValidationError,
    standalone_rel_path_for_yaml,
)
from validate_review import (
    ACTIVE_EXPANSION_STATUSES,
    DEFAULT_SCHEMA_PATH,
    EMAIL_RE,
    compute_content_sha256,
    validate_review_data,
)
from verify_approvals import find_stale_approvals_in_doc
from yaml_format import write_yaml

VALID_CONFORMANCE_STATUSES = frozenset(
    {"implemented", "partially_implemented", "not_implemented", "deviated"}
)
VALID_EVIDENCE_KINDS = frozenset(
    {"source", "config", "build", "test", "doc", "requirement", "other"}
)
CATEGORIES = ("project_content", "project_integration", "project_scaffolding")
CONFORMANCE_DIMENSIONS = (
    "Requirements traceability",
    "Architecture conformance",
    "Interface and contract conformance",
    "Build and dependency validation",
    "Automated unit and integration tests",
    "Security and reliability checks",
    "Documentation updates",
    "Outstanding deviations",
)
MAX_MARKDOWN_LINE_LENGTH = 80
MYST_ORPHAN_HEADER: tuple[str, ...] = ("---", "orphan: true", "---", "")


def _wrap_greedy(
    text: str,
    *,
    first_prefix: str = "",
    cont_prefix: str = "",
    width: int = MAX_MARKDOWN_LINE_LENGTH,
) -> list[str]:
    """Pack words greedily into lines of at most `width` columns."""
    words = text.split()
    if not words:
        return [first_prefix.rstrip()] if first_prefix.strip() else [""]
    out: list[str] = []
    cur = first_prefix
    for word in words:
        if cur == first_prefix:
            cur = first_prefix + word
        elif len(cur) + 1 + len(word) <= width:
            cur = f"{cur} {word}"
        else:
            out.append(cur)
            cur = cont_prefix + word
    out.append(cur)
    return out


def _wrap_bullet(
    text: str, *, width: int = MAX_MARKDOWN_LINE_LENGTH
) -> list[str]:
    """Format a Markdown bullet item wrapped greedily to `width` columns."""
    return _wrap_greedy(text, first_prefix="- ", cont_prefix="  ", width=width)


def _wrap_blockquote(
    text: str, *, width: int = MAX_MARKDOWN_LINE_LENGTH
) -> list[str]:
    """Format a Markdown blockquote wrapped greedily to `width` columns."""
    return _wrap_greedy(text, first_prefix="> ", cont_prefix="> ", width=width)


def _wrap_paragraphs(
    text: str, *, width: int = MAX_MARKDOWN_LINE_LENGTH
) -> list[str]:
    """Format one or more Markdown prose paragraphs to `width` columns."""
    stripped = text.strip()
    if not stripped:
        return [""]
    out: list[str] = []
    for idx, block in enumerate(re.split(r"\n\s*\n", stripped)):
        if idx > 0:
            out.append("")
        out.extend(_wrap_greedy(block, width=width))
    return out


def _utc_now_iso(override: str | None = None) -> str:
    if isinstance(override, str) and override.strip():
        return override.strip()
    return (
        datetime.datetime.now(datetime.UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _load_yaml_mapping(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"{label} not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Malformed YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"{label} root must be a YAML mapping: {path}")
    return data


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _load_conformance_records_file(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Conformance records file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Malformed YAML in {path}: {exc}") from exc
    if isinstance(raw, list):
        records = raw
    elif isinstance(raw, dict):
        imp_block = _as_dict(raw.get("implementation_verification"))
        if isinstance(raw.get("conformance_records"), list):
            records = raw["conformance_records"]
        elif isinstance(imp_block.get("conformance_records"), list):
            records = imp_block["conformance_records"]
        else:
            raise TypeError(
                "Conformance records file must be a list or mapping with "
                "'conformance_records'."
            )
    else:
        raise TypeError(
            "Conformance records file must be a YAML list or mapping."
        )
    return records


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    write_yaml(path, data)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git_head_ref(repo_root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    ref = proc.stdout.strip()
    return ref or None


def _domain_category_map(data: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for dom in data.get("domains", []):
        if isinstance(dom, dict) and isinstance(dom.get("id"), str):
            out[dom["id"]] = str(dom.get("category") or "project_content")
    return out


def _is_active_decision(dec: dict[str, Any]) -> bool:
    lc = dec.get("lifecycle") or {}
    return lc.get("review_status") != "superseded"


def _is_active_raaml_analysis(ra: dict[str, Any]) -> bool:
    lc = _as_dict(ra.get("lifecycle"))
    return (
        lc.get("review_status") != "superseded"
        and lc.get("approval_status") != "superseded"
    )


def _is_raaml_unresolved(ra: dict[str, Any]) -> bool:
    if not _is_active_raaml_analysis(ra):
        return False
    lc = _as_dict(ra.get("lifecycle"))
    if not lc:
        return True
    if lc.get("review_status") in {"unreviewed", "needs_reapproval"}:
        return True
    return lc.get("approval_status") == "pending"


def _raaml_html_rel_path(yaml_path: str) -> str:
    try:
        rel = standalone_rel_path_for_yaml(yaml_path)
    except RaamlValidationError:
        prefix = f"{RAAML_YAML_DIR}/"
        inner = yaml_path.removeprefix(prefix)
        rel = f"raaml/{Path(inner).with_suffix('.html').as_posix()}"
    return f"build/air/{rel}"


def _infer_repo_root_from_review_path(review_yaml: Path) -> Path | None:
    resolved = review_yaml.resolve(strict=False)
    parent = resolved.parent
    if (
        parent.name == "air"
        and parent.parent.name == "70-validation"
        and parent.parent.parent.name == "docs"
    ):
        cand = parent.parent.parent.parent
        if (cand / RAAML_YAML_DIR).is_dir():
            return cand
    return None


def _read_raaml_yaml_summary(
    repo_root: Path | None,
    yaml_path: str,
    transfer_yaml_paths: list[str],
) -> dict[str, Any]:
    """Read optional FTA/FMEA metadata directly from closed RAAML YAML."""
    if repo_root is None or not isinstance(yaml_path, str):
        return {}
    _, connected_paths, err = inspect_raaml_yaml_tree(
        repo_root,
        yaml_path,
        transfer_yaml_paths=transfer_yaml_paths,
    )
    discovered_transfers = [p for p in connected_paths if p != yaml_path]
    if err is not None:
        return {
            "discovered_transfers": discovered_transfers,
            "yaml_error": err,
        }
    text, disk_err = read_raaml_disk_text(repo_root, yaml_path, RAAML_YAML_DIR)
    if disk_err is not None or text is None:
        return {
            "discovered_transfers": discovered_transfers,
            "yaml_error": disk_err or err,
        }
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        return {"discovered_transfers": discovered_transfers, "yaml_error": err}
    if not isinstance(loaded, dict):
        return {"discovered_transfers": discovered_transfers, "yaml_error": err}

    fmt = loaded.get("format")
    if fmt == "fta-1.0":
        tree = _as_dict(loaded.get("tree"))
        events = _as_dict(loaded.get("events"))
        gates = _as_dict(loaded.get("gates"))
        top_name = tree.get("topEvent")
        top_ev = (
            _as_dict(events.get(top_name)) if isinstance(top_name, str) else {}
        )
        inhibit_gates: list[dict[str, Any]] = []
        for gname, gate in gates.items():
            if not isinstance(gate, dict) or gate.get("kind") != "INHIBIT":
                continue
            conds = [
                str(c) for c in (gate.get("condition") or []) if c is not None
            ]
            inps = [
                (
                    f"tree:{inp['tree']}"
                    if isinstance(inp, dict) and "tree" in inp
                    else str(inp)
                )
                for inp in (gate.get("inputs") or [])
            ]
            inhibit_gates.append(
                {
                    "name": str(gname),
                    "description": gate.get("description"),
                    "inputs": inps,
                    "condition": conds,
                    "output": gate.get("output"),
                }
            )
        return {
            "raaml_format": fmt,
            "tree_name": tree.get("name"),
            "top_event": top_name,
            "top_event_description": top_ev.get("description"),
            "event_count": len(events),
            "gate_count": len(gates),
            "inhibit_gates": inhibit_gates,
            "discovered_transfers": discovered_transfers,
        }

    if fmt == "fmea-1.0":
        item = _as_dict(loaded.get("item"))
        fm = _as_dict(loaded.get("failureMode"))
        causes = _as_dict(loaded.get("causes"))
        effects = _as_dict(loaded.get("effects"))
        rpn = _as_dict(loaded.get("rpn"))
        severities = [
            eff["severity"]
            for eff in effects.values()
            if isinstance(eff, dict)
            and isinstance(eff.get("severity"), (int, float))
        ]
        occurrences = [
            c["occurrence"]
            for c in causes.values()
            if isinstance(c, dict)
            and isinstance(c.get("occurrence"), (int, float))
        ]
        return {
            "raaml_format": fmt,
            "item_name": item.get("name"),
            "item_id": item.get("id"),
            "failure_mode_kind": fm.get("kind"),
            "failure_mode_description": fm.get("description"),
            "detectability": fm.get("detectability"),
            "premitigation_detectabilities": list(
                fm.get("premitigationDetectabilities") or []
            ),
            "cause_count": len(causes),
            "effect_count": len(effects),
            "max_severity": max(severities) if severities else None,
            "max_occurrence": max(occurrences) if occurrences else None,
            "rpn": rpn.get("RPN"),
            "previous_rpn_values": list(rpn.get("previousRPNValues") or []),
            "discovered_transfers": [],
        }

    return {"discovered_transfers": discovered_transfers}


def _collect_raaml_component_links(ra: dict[str, Any]) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for target in ra.get("targets", []):
        if not isinstance(target, dict) or not isinstance(
            target.get("path"), str
        ):
            continue
        links.append(
            {
                "source": "target",
                "element_id": None,
                "link_text": None,
                "path": target["path"],
                "symbol": target.get("symbol"),
                "lines": target.get("lines"),
                "kind": target.get("kind"),
                "content_sha256": target.get("content_sha256"),
            }
        )
    for elink in ra.get("element_links", []):
        if (
            not isinstance(elink, dict)
            or elink.get("target_kind") != "component"
        ):
            continue
        ct = elink.get("code_target")
        if not isinstance(ct, dict) or not isinstance(ct.get("path"), str):
            continue
        links.append(
            {
                "source": "element_link",
                "element_id": elink.get("element_id"),
                "link_text": elink.get("link_text"),
                "path": ct["path"],
                "symbol": ct.get("symbol"),
                "lines": ct.get("lines"),
                "kind": ct.get("kind"),
                "content_sha256": ct.get("content_sha256"),
            }
        )
    return links


def _build_raaml_report_entries(
    data: dict[str, Any], *, repo_root: Path | None = None
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for ra in data.get("raaml_analyses", []):
        if not isinstance(ra, dict) or not _is_active_raaml_analysis(ra):
            continue
        lc = _as_dict(ra.get("lifecycle"))
        yaml_path = str(ra.get("yaml_path", ""))
        declared_transfers = [
            p
            for p in (ra.get("transfer_yaml_paths") or [])
            if isinstance(p, str)
        ]
        meta = _read_raaml_yaml_summary(
            repo_root, yaml_path, declared_transfers
        )
        all_transfers = list(
            dict.fromkeys(
                declared_transfers
                + list(meta.get("discovered_transfers") or [])
            )
        )
        component_links = _collect_raaml_component_links(ra)
        entries.append(
            {
                "id": ra["id"],
                "title": ra["title"],
                "analysis_type": ra["analysis_type"],
                "expansion_request_id": ra["expansion_request_id"],
                "summary": ra["summary"],
                "yaml_path": yaml_path,
                "yaml_sha256": ra.get("yaml_sha256"),
                "transfer_yaml_paths": all_transfers,
                "html_path": _raaml_html_rel_path(yaml_path),
                "transfer_html_paths": [
                    _raaml_html_rel_path(tp) for tp in all_transfers
                ],
                "review_status": lc.get("review_status", "unreviewed"),
                "approval_status": lc.get("approval_status", "pending"),
                "approved_in_version": lc.get("approved_in_version"),
                "unwanted_event": (
                    ra.get("unwanted_event") or meta.get("top_event")
                ),
                "top_event": meta.get("top_event"),
                "top_event_description": meta.get("top_event_description"),
                "component_name": (
                    ra.get("component_name") or meta.get("item_name")
                ),
                "item_id": meta.get("item_id"),
                "controls_assessed": list(ra.get("controls_assessed") or []),
                "inhibit_gates": list(meta.get("inhibit_gates") or []),
                "event_count": meta.get("event_count"),
                "gate_count": meta.get("gate_count"),
                "failure_mode_kind": meta.get("failure_mode_kind"),
                "failure_mode_description": meta.get(
                    "failure_mode_description"
                ),
                "detectability": meta.get("detectability"),
                "cause_count": meta.get("cause_count"),
                "effect_count": meta.get("effect_count"),
                "max_severity": meta.get("max_severity"),
                "max_occurrence": meta.get("max_occurrence"),
                "rpn": meta.get("rpn"),
                "previous_rpn_values": list(
                    meta.get("previous_rpn_values") or []
                ),
                "related_decisions": list(ra.get("related_decisions") or []),
                "targets": [
                    copy.deepcopy(t)
                    for t in ra.get("targets", [])
                    if isinstance(t, dict)
                ],
                "element_links": [
                    copy.deepcopy(el)
                    for el in ra.get("element_links", [])
                    if isinstance(el, dict)
                ],
                "component_links": component_links,
            }
        )
    return entries


def _clean_table_cell(value: Any) -> str:
    text = " ".join(str(value).split()) if value is not None else "N/A"
    return (text or "N/A").replace("|", "\\|")


def _format_table_row(
    cells: list[str],
    *,
    flex_indices: tuple[int, ...] = (1,),
    width: int = MAX_MARKDOWN_LINE_LENGTH,
) -> str:
    cleaned = [_clean_table_cell(c) for c in cells]

    def _render(items: list[str]) -> str:
        return "| " + " | ".join(items) + " |"

    row = _render(cleaned)
    while len(row) > width:
        overflow = len(row) - width
        cands = [i for i in flex_indices if 0 <= i < len(cleaned)]
        if not cands:
            cands = list(range(len(cleaned)))
        widest = max(cands, key=lambda idx: len(cleaned[idx]))
        if len(cleaned[widest]) <= 6:
            break
        keep = max(3, len(cleaned[widest]) - overflow - 3)
        cleaned[widest] = cleaned[widest][:keep].rstrip() + "..."
        row = _render(cleaned)
    return row


def _html_link(label: str, rel_path: str) -> str:
    """Render an inline HTML link safe for Sphinx -W without xref warnings."""
    safe_href = html.escape(rel_path, quote=True)
    safe_label = html.escape(label, quote=False)
    return f'<a href="{safe_href}" >{safe_label}</a>'


def _format_component_ref(entry: dict[str, Any]) -> str:
    parts = [f"`{entry['path']}`"]
    if entry.get("symbol"):
        parts.append(f"symbol `{entry['symbol']}`")
    if entry.get("kind"):
        parts.append(f"({entry['kind']})")
    if entry.get("lines"):
        parts.append(f"L{entry['lines']}")
    return " ".join(parts)


def _is_locally_modifiable(dec: dict[str, Any]) -> bool:
    scope = dec.get("artifact_scope")
    return not (
        isinstance(scope, dict) and scope.get("modifiable_locally") is False
    )


def _is_decision_unresolved(dec: dict[str, Any]) -> bool:
    if not _is_active_decision(dec):
        return False
    hd = dec.get("human_decision") or {}
    lc = dec.get("lifecycle") or {}
    if hd.get("disposition") in {"pending", "requires_investigation"}:
        return True
    if lc.get("review_status") in {
        "unreviewed",
        "needs_investigation",
        "needs_reapproval",
    }:
        return True
    return lc.get("approval_status") == "pending"


def _is_actionable_local_approved(dec: dict[str, Any]) -> bool:
    if not _is_active_decision(dec):
        return False
    lc = dec.get("lifecycle") or {}
    hd = dec.get("human_decision") or {}
    return (
        lc.get("approval_status") == "approved"
        and hd.get("disposition") != "not_applicable"
        and _is_locally_modifiable(dec)
    )


def _upstream_feedback_entry(
    dec: dict[str, Any], cat_map: dict[str, str]
) -> dict[str, Any]:
    scope = dec.get("artifact_scope") or {}
    hd = dec.get("human_decision") or {}
    lc = dec.get("lifecycle") or {}
    return {
        "decision_id": dec["id"],
        "title": dec["title"],
        "domain": dec["domain"],
        "category": cat_map.get(dec["domain"], "project_content"),
        "ownership": scope.get("ownership", "external_readonly"),
        "modifiable_locally": False,
        "skill_name": scope.get("skill_name"),
        "skill_version": scope.get("skill_version"),
        "installed_path": scope.get("installed_path"),
        "upstream_producer": scope.get("upstream_producer"),
        "upstream_communication_note": scope.get("upstream_communication_note"),
        "disposition": hd.get("disposition"),
        "selected_option_id": hd.get("selected_option_id"),
        "custom_solution": hd.get("custom_solution"),
        "approval_status": lc.get("approval_status"),
        "comments": [
            {
                "author": c.get("author"),
                "text": c.get("text"),
            }
            for c in hd.get("comments", [])
            if isinstance(c, dict)
        ],
    }


def _find_dependency_cycles(
    decisions: list[dict[str, Any]],
) -> list[list[str]]:
    active_ids = [d["id"] for d in decisions if _is_active_decision(d)]
    active_set = set(active_ids)
    deps: dict[str, list[str]] = {}
    for dec in decisions:
        if dec["id"] in active_set:
            rel = dec.get("relationships") or {}
            deps[dec["id"]] = [
                t for t in rel.get("depends_on", []) if t in active_set
            ]

    state: dict[str, int] = {}
    stack: list[str] = []
    seen_cycles: set[tuple[str, ...]] = set()
    cycles: list[list[str]] = []

    def _dfs(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for nxt in deps.get(node, []):
            nxt_st = state.get(nxt, 0)
            if nxt_st == 1:
                idx = stack.index(nxt)
                cyc = stack[idx:]
                min_i = min(range(len(cyc)), key=lambda i: cyc[i])
                norm = tuple(cyc[min_i:] + cyc[:min_i])
                if norm not in seen_cycles:
                    seen_cycles.add(norm)
                    cycles.append([*norm, norm[0]])
            elif nxt_st == 0:
                _dfs(nxt)
        stack.pop()
        state[node] = 2

    for nid in active_ids:
        if state.get(nid, 0) == 0:
            _dfs(nid)
    return cycles


def _topological_phases(
    decision_ids: list[str], deps_by_id: dict[str, list[str]]
) -> list[list[str]]:
    remaining = list(dict.fromkeys(decision_ids))
    rem_set = set(remaining)
    filtered_deps = {
        did: [d for d in deps_by_id.get(did, []) if d in rem_set]
        for did in remaining
    }
    placed: set[str] = set()
    phases: list[list[str]] = []
    while len(placed) < len(remaining):
        ready = [
            did
            for did in remaining
            if did not in placed
            and all(dep in placed for dep in filtered_deps[did])
        ]
        if not ready:
            leftover = [did for did in remaining if did not in placed]
            phases.append(leftover)
            break
        phases.append(ready)
        placed.update(ready)
    return phases


def _check_decision_immutability(
    baseline: dict[str, Any], candidate: dict[str, Any]
) -> list[str]:
    """Verify approved human decisions and review approvals did not change."""
    violations: list[str] = []
    if compute_review_body_sha256(baseline) != compute_review_body_sha256(
        candidate
    ):
        violations.append(
            "Review body hash changed; approved specification content or "
            "decisions were altered."
        )

    b_rev = _as_dict(baseline.get("review"))
    c_rev = _as_dict(candidate.get("review"))
    for field in ("id", "version", "status", "approvals"):
        if b_rev.get(field) != c_rev.get(field):
            violations.append(
                f"review.{field} changed during conformance verification."
            )

    b_decs = {
        d["id"]: d
        for d in baseline.get("decisions", [])
        if isinstance(d, dict) and isinstance(d.get("id"), str)
    }
    c_decs = {
        d["id"]: d
        for d in candidate.get("decisions", [])
        if isinstance(d, dict) and isinstance(d.get("id"), str)
    }
    if set(b_decs.keys()) != set(c_decs.keys()):
        violations.append("Decision ID set changed from approved baseline.")
    for did, b_dec in b_decs.items():
        c_dec = c_decs.get(did)
        if c_dec is None:
            continue
        if b_dec.get("human_decision") != c_dec.get("human_decision"):
            violations.append(
                f"Decision '{did}' human_decision changed from approved "
                "baseline."
            )
        if b_dec.get("lifecycle") != c_dec.get("lifecycle"):
            violations.append(
                f"Decision '{did}' lifecycle changed from approved baseline."
            )

    b_cws = {
        cw["id"]: cw
        for cw in baseline.get("code_walkthroughs", [])
        if isinstance(cw, dict) and isinstance(cw.get("id"), str)
    }
    c_cws = {
        cw["id"]: cw
        for cw in candidate.get("code_walkthroughs", [])
        if isinstance(cw, dict) and isinstance(cw.get("id"), str)
    }
    if set(b_cws.keys()) != set(c_cws.keys()):
        violations.append(
            "Code walkthrough ID set changed from approved baseline."
        )
    for cwid, b_cw in b_cws.items():
        c_cw = c_cws.get(cwid)
        if c_cw is None:
            continue
        for field in ("lifecycle", "approvals", "comments", "annotations"):
            if b_cw.get(field) != c_cw.get(field):
                violations.append(
                    f"Walkthrough '{cwid}' {field} changed from approved "
                    "baseline."
                )

    b_ras = {
        ra["id"]: ra
        for ra in baseline.get("raaml_analyses", [])
        if isinstance(ra, dict) and isinstance(ra.get("id"), str)
    }
    c_ras = {
        ra["id"]: ra
        for ra in candidate.get("raaml_analyses", [])
        if isinstance(ra, dict) and isinstance(ra.get("id"), str)
    }
    if set(b_ras.keys()) != set(c_ras.keys()):
        violations.append(
            "RAAML analysis ID set changed from approved baseline."
        )
    for rid, b_ra in b_ras.items():
        c_ra = c_ras.get(rid)
        if c_ra is None:
            continue
        for field in (
            "lifecycle",
            "approvals",
            "comments",
            "yaml_path",
            "yaml_sha256",
            "transfer_yaml_paths",
            "targets",
            "element_links",
            "controls_assessed",
        ):
            if b_ra.get(field) != c_ra.get(field):
                violations.append(
                    f"RAAML analysis '{rid}' {field} changed from approved "
                    "baseline."
                )

    return violations


def check_handover_readiness(
    data: dict[str, Any],
    *,
    strict_completion: bool = False,
    repo_root: Path | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Analyze completion, dependencies, coverage, and handover readiness."""
    findings = validate_review_data(
        data, schema_path, strict_completion=strict_completion
    )
    finding_dicts = [
        {
            "location": f.location,
            "code": f.code,
            "message": f.message,
            "severity": f.severity,
        }
        for f in findings
    ]
    error_dicts = [
        d for d in finding_dicts if d.get("severity", "error") == "error"
    ]
    warning_dicts = [
        d for d in finding_dicts if d.get("severity", "error") != "error"
    ]
    if findings and any(f.code == "schema_error" for f in findings):
        raw_rev = _as_dict(data.get("review"))
        return {
            "review_id": raw_rev.get("id"),
            "review_version": raw_rev.get("version"),
            "review_status": raw_rev.get("status"),
            "ready_for_approval": False,
            "ready_for_handover": False,
            "commit_ref_present": False,
            "integrity_hash_present": False,
            "approved_decisions": [],
            "local_actionable_decisions": [],
            "deferred_decisions": [],
            "rejected_decisions": [],
            "unresolved_decisions": [],
            "superseded_decisions": [],
            "approved_raaml_analyses": [],
            "rejected_raaml_analyses": [],
            "unresolved_raaml_analyses": [],
            "superseded_raaml_analyses": [],
            "upstream_feedback_decisions": [],
            "open_expansions": [],
            "open_uncertainties": [],
            "dependency_conflicts": [],
            "impact_warnings": [],
            "evidence_gaps": [],
            "stale_approvals": [],
            "coverage": {
                "by_domain": {},
                "by_category": {},
                "raaml": {
                    "total": 0,
                    "fta": 0,
                    "fmea": 0,
                    "approved": 0,
                    "rejected": 0,
                    "unresolved": 0,
                    "superseded": 0,
                },
            },
            "validation_findings": finding_dicts,
            "blockers": [
                f"Schema validation failed: {f['location']}: {f['message']}"
                for f in error_dicts
            ],
            "warnings": [
                f"Validation [{f['code']}] at {f['location']}: {f['message']}"
                for f in warning_dicts
            ],
        }

    cat_map = _domain_category_map(data)
    decisions = data.get("decisions", [])
    dec_by_id = {d["id"]: d for d in decisions}

    approved_ids: list[str] = []
    deferred_ids: list[str] = []
    rejected_ids: list[str] = []
    unresolved_ids: list[str] = []
    superseded_ids: list[str] = []
    local_actionable_ids: list[str] = []
    upstream_feedback: list[dict[str, Any]] = []
    evidence_gaps: list[dict[str, Any]] = []

    for dec in decisions:
        did = dec["id"]
        lc = dec["lifecycle"]
        hd = dec["human_decision"]
        if not _is_active_decision(dec):
            superseded_ids.append(did)
            continue
        if _is_decision_unresolved(dec):
            unresolved_ids.append(did)
        elif lc["approval_status"] == "approved":
            approved_ids.append(did)
        elif lc["approval_status"] == "deferred":
            deferred_ids.append(did)
        elif lc["approval_status"] == "rejected":
            rejected_ids.append(did)

        if _is_actionable_local_approved(dec):
            local_actionable_ids.append(did)
        if not _is_locally_modifiable(dec):
            upstream_feedback.append(_upstream_feedback_entry(dec, cat_map))
        if dec.get("confidence") == "unknown" or not dec.get("evidence"):
            evidence_gaps.append(
                {
                    "decision_id": did,
                    "confidence": dec.get("confidence"),
                    "evidence_count": len(dec.get("evidence", [])),
                }
            )

    open_expansions = [
        req["id"]
        for req in data.get("review_evolution", {}).get(
            "expansion_requests", []
        )
        if req.get("processing", {}).get("status") in ACTIVE_EXPANSION_STATUSES
    ]
    open_uncertainties = [
        u["id"]
        for u in data.get("uncertainty_register", [])
        if u.get("resolution_status") == "open"
    ]

    approved_raaml_ids: list[str] = []
    rejected_raaml_ids: list[str] = []
    unresolved_raaml_ids: list[str] = []
    superseded_raaml_ids: list[str] = []
    raaml_fta_count = 0
    raaml_fmea_count = 0
    for ra in data.get("raaml_analyses", []):
        if not isinstance(ra, dict) or not isinstance(ra.get("id"), str):
            continue
        rid = ra["id"]
        if not _is_active_raaml_analysis(ra):
            superseded_raaml_ids.append(rid)
            continue
        if ra.get("analysis_type") == "fta":
            raaml_fta_count += 1
        elif ra.get("analysis_type") == "fmea":
            raaml_fmea_count += 1
        ra_lc = _as_dict(ra.get("lifecycle"))
        if _is_raaml_unresolved(ra):
            unresolved_raaml_ids.append(rid)
        elif ra_lc.get("approval_status") == "approved":
            approved_raaml_ids.append(rid)
        elif ra_lc.get("approval_status") == "rejected":
            rejected_raaml_ids.append(rid)

    dependency_conflicts: list[dict[str, Any]] = []
    impact_warnings: list[dict[str, Any]] = []
    for dec in decisions:
        if not _is_active_decision(dec):
            continue
        did = dec["id"]
        lc = dec["lifecycle"]
        hd = dec["human_decision"]
        rel = dec.get("relationships") or {}
        if lc["approval_status"] == "approved":
            for dep_id in rel.get("depends_on", []):
                dep = dec_by_id.get(dep_id)
                if dep is None:
                    continue
                dep_lc = dep["lifecycle"]
                if not _is_active_decision(dep):
                    dependency_conflicts.append(
                        {
                            "decision_id": did,
                            "depends_on": dep_id,
                            "reason": (
                                f"Approved decision '{did}' depends on "
                                f"superseded decision '{dep_id}' "
                                f"(superseded_by: "
                                f"{dep_lc.get('superseded_by')})."
                            ),
                        }
                    )
                elif dep_lc["approval_status"] != "approved":
                    dependency_conflicts.append(
                        {
                            "decision_id": did,
                            "depends_on": dep_id,
                            "reason": (
                                f"Approved decision '{did}' depends on "
                                f"non-approved decision '{dep_id}' "
                                f"(approval_status: "
                                f"'{dep_lc['approval_status']}', "
                                f"disposition: "
                                f"'{dep['human_decision']['disposition']}')."
                            ),
                        }
                    )
            if hd["disposition"] in {"change_to_option", "custom_solution"}:
                for imp_id in rel.get("impacts", []):
                    imp_dec = dec_by_id.get(imp_id)
                    if imp_dec is None or not _is_active_decision(imp_dec):
                        continue
                    impact_warnings.append(
                        {
                            "source_decision": did,
                            "impacted_decision": imp_id,
                            "impacted_status": imp_dec["lifecycle"][
                                "approval_status"
                            ],
                            "reconsideration_required": bool(
                                (imp_dec.get("relationships") or {}).get(
                                    "reconsideration_required", False
                                )
                            ),
                        }
                    )

    cycles = _find_dependency_cycles(decisions)
    for cyc in cycles:
        dependency_conflicts.append(
            {
                "decision_id": cyc[0],
                "depends_on": cyc[1],
                "reason": (
                    f"Circular decision dependency detected: "
                    f"{' -> '.join(cyc)}."
                ),
            }
        )

    by_domain: dict[str, dict[str, Any]] = {}
    by_category: dict[str, dict[str, int]] = {
        cat: {
            "domains": 0,
            "active_decisions": 0,
            "approved": 0,
            "deferred": 0,
            "rejected": 0,
            "unresolved": 0,
            "superseded": 0,
        }
        for cat in CATEGORIES
    }
    for dom in data.get("domains", []):
        dom_id = dom["id"]
        cat = cat_map.get(dom_id, "project_content")
        by_category.setdefault(
            cat,
            {
                "domains": 0,
                "active_decisions": 0,
                "approved": 0,
                "deferred": 0,
                "rejected": 0,
                "unresolved": 0,
                "superseded": 0,
            },
        )["domains"] += 1
        by_domain[dom_id] = {
            "title": dom["title"],
            "category": cat,
            "applicable": bool(dom.get("applicable", True)),
            "active_decisions": 0,
            "approved": 0,
            "deferred": 0,
            "rejected": 0,
            "unresolved": 0,
            "superseded": 0,
        }

    for dec in decisions:
        dom_id = dec["domain"]
        cat = cat_map.get(dom_id, "project_content")
        dom_stats = by_domain.get(dom_id)
        cat_stats = by_category.get(cat)
        if not _is_active_decision(dec):
            if dom_stats is not None:
                dom_stats["superseded"] += 1
            if cat_stats is not None:
                cat_stats["superseded"] += 1
            continue
        if dom_stats is not None:
            dom_stats["active_decisions"] += 1
        if cat_stats is not None:
            cat_stats["active_decisions"] += 1
        if _is_decision_unresolved(dec):
            if dom_stats is not None:
                dom_stats["unresolved"] += 1
            if cat_stats is not None:
                cat_stats["unresolved"] += 1
        elif dec["lifecycle"]["approval_status"] == "approved":
            if dom_stats is not None:
                dom_stats["approved"] += 1
            if cat_stats is not None:
                cat_stats["approved"] += 1
        elif dec["lifecycle"]["approval_status"] == "deferred":
            if dom_stats is not None:
                dom_stats["deferred"] += 1
            if cat_stats is not None:
                cat_stats["deferred"] += 1
        elif dec["lifecycle"]["approval_status"] == "rejected":
            if dom_stats is not None:
                dom_stats["rejected"] += 1
            if cat_stats is not None:
                cat_stats["rejected"] += 1

    commit_ref = data.get("project", {}).get("commit_ref")
    commit_ref_present = bool(
        isinstance(commit_ref, str) and commit_ref.strip()
    )
    integrity_hash = (
        data.get("review", {}).get("integrity", {}).get("content_sha256")
    )
    integrity_hash_present = bool(integrity_hash)

    stale_approvals: list[str] = []
    stale_raaml_ids: set[str] = set()
    raaml_repo_errors: list[str] = []
    if repo_root is not None:
        stale = find_stale_approvals_in_doc(
            repo_root,
            "<review>",
            data,
            None,
            staged=False,
            changed_files=set(),
        )
        stale_approvals = [
            f"{s.item_kind} {s.item_id}: {s.reason}" for s in stale
        ]
        stale_raaml_ids = {
            s.item_id for s in stale if s.item_kind == "raaml_analysis"
        }
        for ra in data.get("raaml_analyses", []):
            if not isinstance(ra, dict) or not _is_active_raaml_analysis(ra):
                continue
            rid = ra.get("id", "<raaml>")
            if rid in stale_raaml_ids:
                continue
            ypath = ra.get("yaml_path")
            if not isinstance(ypath, str):
                continue
            _, _, ra_err = inspect_raaml_yaml_tree(
                repo_root,
                ypath,
                transfer_yaml_paths=ra.get("transfer_yaml_paths"),
            )
            if ra_err is not None:
                raaml_repo_errors.append(f"RAAML analysis '{rid}': {ra_err}.")

    blockers: list[str] = []
    warnings: list[str] = []

    for f in finding_dicts:
        msg = f"Validation [{f['code']}] at {f['location']}: {f['message']}"
        if f.get("severity", "error") == "error":
            blockers.append(msg)
        else:
            warnings.append(msg)
    if open_expansions:
        blockers.append(
            f"Open expansion requests remain: {', '.join(open_expansions)}."
        )
    if not commit_ref_present:
        blockers.append("project.commit_ref is empty.")
    if not approved_ids:
        blockers.append(
            "No active approved decisions exist; at least one approved "
            "decision is required."
        )
    for conf in dependency_conflicts:
        blockers.append(conf["reason"])
    for stale_msg in stale_approvals:
        blockers.append(f"Stale approval: {stale_msg}")
    blockers.extend(raaml_repo_errors)
    if strict_completion and unresolved_raaml_ids:
        blockers.append(
            "Unresolved RAAML analyses remain: "
            f"{', '.join(unresolved_raaml_ids)}."
        )

    if unresolved_ids and not strict_completion:
        warnings.append(
            "Unresolved decisions remain explicitly pending/investigating: "
            f"{', '.join(unresolved_ids)}."
        )
    if unresolved_raaml_ids and not strict_completion:
        warnings.append(
            "Unresolved RAAML analyses remain explicitly pending: "
            f"{', '.join(unresolved_raaml_ids)}."
        )
    if rejected_raaml_ids:
        warnings.append(
            "Rejected RAAML analyses remain explicitly unapproved: "
            f"{', '.join(rejected_raaml_ids)}."
        )
    if deferred_ids:
        warnings.append(
            f"Deferred decisions remain explicitly unapproved: "
            f"{', '.join(deferred_ids)}."
        )
    if open_uncertainties:
        warnings.append(
            f"Open uncertainties in register: {', '.join(open_uncertainties)}."
        )
    if evidence_gaps:
        warnings.append(
            "Decisions with unknown confidence or empty evidence: "
            f"{', '.join(g['decision_id'] for g in evidence_gaps)}."
        )
    if not integrity_hash_present:
        warnings.append("review.integrity.content_sha256 is not sealed yet.")

    rev_status = data["review"]["status"]
    handover_ready_flag = bool(
        (data.get("refactoring_handover") or {}).get(
            "ready_for_handover", False
        )
    )
    ready_for_approval = len(blockers) == 0
    ready_for_handover = (
        ready_for_approval
        and rev_status == "approved"
        and handover_ready_flag
        and integrity_hash_present
    )

    return {
        "review_id": data["review"]["id"],
        "review_version": data["review"]["version"],
        "review_status": rev_status,
        "ready_for_approval": ready_for_approval,
        "ready_for_handover": ready_for_handover,
        "commit_ref_present": commit_ref_present,
        "integrity_hash_present": integrity_hash_present,
        "approved_decisions": approved_ids,
        "local_actionable_decisions": local_actionable_ids,
        "deferred_decisions": deferred_ids,
        "rejected_decisions": rejected_ids,
        "unresolved_decisions": unresolved_ids,
        "superseded_decisions": superseded_ids,
        "approved_raaml_analyses": approved_raaml_ids,
        "rejected_raaml_analyses": rejected_raaml_ids,
        "unresolved_raaml_analyses": unresolved_raaml_ids,
        "superseded_raaml_analyses": superseded_raaml_ids,
        "upstream_feedback_decisions": upstream_feedback,
        "open_expansions": open_expansions,
        "open_uncertainties": open_uncertainties,
        "dependency_conflicts": dependency_conflicts,
        "impact_warnings": impact_warnings,
        "evidence_gaps": evidence_gaps,
        "stale_approvals": stale_approvals,
        "coverage": {
            "by_domain": by_domain,
            "by_category": by_category,
            "raaml": {
                "total": raaml_fta_count + raaml_fmea_count,
                "fta": raaml_fta_count,
                "fmea": raaml_fmea_count,
                "approved": len(approved_raaml_ids),
                "rejected": len(rejected_raaml_ids),
                "unresolved": len(unresolved_raaml_ids),
                "superseded": len(superseded_raaml_ids),
            },
        },
        "validation_findings": finding_dicts,
        "blockers": blockers,
        "warnings": warnings,
    }


def _dedupe_append(target: list[str], additions: list[str] | None) -> list[str]:
    out = [
        str(item) for item in target if isinstance(item, str) and item.strip()
    ]
    seen = set(out)
    for item in additions or []:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def approve_review_document(
    data: dict[str, Any],
    *,
    reviewer_name: str | None = None,
    reviewer_email: str | None = None,
    approval_note: str | None = None,
    commit_ref: str | None = None,
    repo_root: Path | None = None,
    stamp_hashes: bool = False,
    allow_unresolved: bool = False,
    priorities: list[str] | None = None,
    known_risks: list[str] | None = None,
    technical_debt: list[str] | None = None,
    open_deviations: list[str] | None = None,
    timestamp: str | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Finalize and seal an approved AIR review for refactoring handover."""
    pre_findings = validate_review_data(data, schema_path)
    pre_errors = [f for f in pre_findings if f.severity == "error"]
    if pre_errors:
        joined = "; ".join(
            f"{f.location} [{f.code}]: {f.message}" for f in pre_errors
        )
        raise ValueError(
            f"Review YAML failed validation before approval: {joined}"
        )

    approved = copy.deepcopy(data)

    resolved_ref = (
        commit_ref.strip()
        if isinstance(commit_ref, str) and commit_ref.strip()
        else None
    )
    if not resolved_ref:
        existing_ref = approved.get("project", {}).get("commit_ref")
        if isinstance(existing_ref, str) and existing_ref.strip():
            resolved_ref = existing_ref.strip()
    if not resolved_ref and repo_root is not None:
        resolved_ref = _git_head_ref(repo_root)
    if not resolved_ref:
        raise ValueError(
            "project.commit_ref is required before approving the review."
        )
    if approved["project"].get("commit_ref") != resolved_ref:
        approved["project"]["commit_ref"] = resolved_ref
        pre_int = approved.get("review", {}).get("integrity")
        if isinstance(pre_int, dict) and pre_int.get("content_sha256"):
            pre_int["content_sha256"] = compute_content_sha256(approved)

    readiness = check_handover_readiness(
        approved,
        strict_completion=not allow_unresolved,
        repo_root=repo_root,
        schema_path=schema_path,
    )
    if not readiness["ready_for_approval"]:
        raise ValueError(
            "Review is not ready for approval: "
            + "; ".join(readiness["blockers"])
        )

    actor: dict[str, str] | None = None
    if reviewer_name and reviewer_email:
        actor = {"name": reviewer_name.strip(), "email": reviewer_email.strip()}
    elif reviewer_name or reviewer_email:
        raise ValueError(
            "Provide both --reviewer-name and --reviewer-email together."
        )
    elif repo_root is not None:
        actor = get_git_user_identity(repo_root)

    existing_approvals = list(approved["review"].get("approvals") or [])
    if actor is None and not existing_approvals:
        rev_actor = approved["review"].get("reviewer")
        if (
            isinstance(rev_actor, dict)
            and isinstance(rev_actor.get("name"), str)
            and rev_actor["name"].strip()
            and isinstance(rev_actor.get("email"), str)
            and EMAIL_RE.fullmatch(rev_actor["email"].strip())
        ):
            actor = {
                "name": rev_actor["name"].strip(),
                "email": rev_actor["email"].strip(),
            }
    if actor is not None:
        if not actor["name"] or not EMAIL_RE.fullmatch(actor["email"]):
            raise ValueError(
                f"Invalid reviewer identity: name='{actor['name']}', "
                f"email='{actor['email']}'."
            )
    elif not existing_approvals:
        raise ValueError(
            "Reviewer identity { name, email } is required for review approval."
        )

    ts = _utc_now_iso(timestamp)
    ver = approved["review"]["version"]

    approved["review"]["status"] = "approved"
    approved["review"]["updated_at"] = ts

    if actor is not None:
        email_norm = actor["email"].lower()
        new_entry: dict[str, Any] = {
            "reviewer": actor,
            "approved_at": ts,
            "approved_version": ver,
        }
        if approval_note is not None:
            new_entry["approval_note"] = approval_note
        updated_existing = False
        for idx, entry in enumerate(existing_approvals):
            ent_email = (
                (entry.get("reviewer") or {}).get("email", "").strip().lower()
            )
            if ent_email == email_norm and entry.get("approved_version") == ver:
                existing_approvals[idx] = new_entry
                updated_existing = True
                break
        if not updated_existing:
            existing_approvals.append(new_entry)
    approved["review"]["approvals"] = existing_approvals

    evo = approved["review_evolution"]
    if evo.get("expansion_requests"):
        evo["status"] = "completed"
    else:
        evo["status"] = "idle"
    evo["frozen_at"] = None

    handover = approved.setdefault(
        "refactoring_handover", {"ready_for_handover": False}
    )
    handover["ready_for_handover"] = True
    handover["approved_at"] = ts
    handover["priorities"] = _dedupe_append(
        handover.get("priorities") or [], priorities
    )
    handover["known_risks"] = _dedupe_append(
        handover.get("known_risks") or [], known_risks
    )
    handover["technical_debt"] = _dedupe_append(
        handover.get("technical_debt") or [], technical_debt
    )
    handover["open_deviations"] = _dedupe_append(
        handover.get("open_deviations") or [], open_deviations
    )

    if stamp_hashes:
        if repo_root is None:
            raise ValueError("--stamp-hashes requires --repo <target>.")
        stamp_review_hashes(approved, repo_root, strict_components=True)

    integrity = approved["review"].setdefault(
        "integrity", {"content_sha256": None, "generator_mode": "single_agent"}
    )
    integrity["content_sha256"] = compute_content_sha256(approved)

    post_findings = validate_review_data(
        approved, schema_path, strict_completion=not allow_unresolved
    )
    post_errors = [f for f in post_findings if f.severity == "error"]
    if post_errors:
        joined = "; ".join(
            f"{f.location} [{f.code}]: {f.message}" for f in post_errors
        )
        raise ValueError(f"Approved review failed validation: {joined}")
    return approved


def build_final_report(
    data: dict[str, Any],
    *,
    repo_root: Path | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Build the 15-section Final AIR Review Report data structure."""
    pre_findings = validate_review_data(data, schema_path)
    if any(f.code == "schema_error" for f in pre_findings):
        joined = "; ".join(
            f"{f.location} [{f.code}]: {f.message}" for f in pre_findings
        )
        raise ValueError(f"Review YAML failed schema validation: {joined}")
    readiness = check_handover_readiness(
        data, repo_root=repo_root, schema_path=schema_path
    )
    cat_map = _domain_category_map(data)
    proj = data.get("project", {})
    rev = data.get("review", {})
    decisions = data.get("decisions", [])
    handover = data.get("refactoring_handover") or {}

    key_decisions: list[dict[str, Any]] = []
    approved_list: list[dict[str, Any]] = []
    deferred_list: list[dict[str, Any]] = []
    rejected_existing: list[dict[str, Any]] = []
    recommended_changes: list[dict[str, Any]] = []
    req_ver_gaps: list[str] = []

    for dec in decisions:
        if not _is_active_decision(dec):
            continue
        did = dec["id"]
        curr = dec["current_implementation"]
        rec = dec["recommendation"]
        hd = dec["human_decision"]
        lc = dec["lifecycle"]
        rel = dec.get("relationships") or {}
        cat = cat_map.get(dec["domain"], "project_content")
        locally_mod = _is_locally_modifiable(dec)

        summary_row = {
            "id": did,
            "title": dec["title"],
            "domain": dec["domain"],
            "category": cat,
            "modifiable_locally": locally_mod,
            "confidence": dec["confidence"],
            "current_implementation": curr["summary"],
            "current_option_id": curr.get("option_id"),
            "agent_recommendation": rec.get("option_id"),
            "recommendation_rationale": rec.get("rationale"),
            "human_disposition": hd["disposition"],
            "selected_option_id": hd.get("selected_option_id"),
            "custom_solution": hd.get("custom_solution"),
            "additional_requirements": list(
                hd.get("additional_requirements") or []
            ),
            "review_status": lc["review_status"],
            "approval_status": lc["approval_status"],
            "approved_in_version": lc.get("approved_in_version"),
        }
        key_decisions.append(summary_row)

        if lc["approval_status"] == "approved":
            approved_list.append(summary_row)
            if hd["disposition"] in {"change_to_option", "custom_solution"}:
                rejected_existing.append(
                    {
                        "id": did,
                        "title": dec["title"],
                        "current_implementation": curr["summary"],
                        "approved_replacement": (
                            hd.get("selected_option_id")
                            or hd.get("custom_solution")
                        ),
                        "disposition": hd["disposition"],
                    }
                )
        elif lc["approval_status"] == "deferred":
            deferred_list.append(summary_row)
        elif lc["approval_status"] == "rejected":
            rejected_existing.append(
                {
                    "id": did,
                    "title": dec["title"],
                    "current_implementation": curr["summary"],
                    "approved_replacement": None,
                    "disposition": "rejected",
                }
            )

        if rec.get("option_id") is not None and rec.get(
            "option_id"
        ) != curr.get("option_id"):
            recommended_changes.append(
                {
                    "id": did,
                    "title": dec["title"],
                    "current_option_id": curr.get("option_id"),
                    "recommended_option_id": rec.get("option_id"),
                    "rationale": rec.get("rationale"),
                    "human_approval_status": lc["approval_status"],
                    "human_disposition": hd["disposition"],
                }
            )

        if not rel.get("related_requirements"):
            req_ver_gaps.append(
                f"{did} ({dec['title']}): no linked related_requirements."
            )
        if dec["confidence"] == "unknown" or not dec.get("evidence"):
            req_ver_gaps.append(
                f"{did} ({dec['title']}): confidence is '{dec['confidence']}' "
                f"with {len(dec.get('evidence', []))} evidence item(s)."
            )

    for unc in data.get("uncertainty_register", []):
        if unc.get("resolution_status") == "open":
            req_ver_gaps.append(
                f"Open uncertainty {unc['id']}: {unc['description']}"
            )

    arch_risks = list(handover.get("known_risks") or [])
    for conf in readiness["dependency_conflicts"]:
        if conf["reason"] not in arch_risks:
            arch_risks.append(conf["reason"])
    for dec in decisions:
        if not _is_active_decision(dec):
            continue
        if dec["lifecycle"]["approval_status"] == "approved" and dec[
            "human_decision"
        ]["disposition"] in {"change_to_option", "custom_solution"}:
            chg = (dec.get("consequences") or {}).get("change")
            if isinstance(chg, str) and chg.strip():
                note = f"{dec['id']}: {chg.strip()}"
                if note not in arch_risks:
                    arch_risks.append(note)

    outstanding_issues: list[str] = []
    for uid in readiness["unresolved_decisions"]:
        outstanding_issues.append(
            f"Unresolved decision {uid} (NOT approved; requires human action)."
        )
    for rid in readiness["unresolved_raaml_analyses"]:
        outstanding_issues.append(
            f"Unresolved RAAML analysis {rid} "
            "(NOT approved; requires human action)."
        )
    for eid in readiness["open_expansions"]:
        outstanding_issues.append(f"Open expansion request {eid}.")
    for dev in handover.get("open_deviations") or []:
        outstanding_issues.append(f"Open deviation: {dev}")
    for up in readiness["upstream_feedback_decisions"]:
        up_name = up.get("skill_name") or up.get("installed_path") or "external"
        outstanding_issues.append(
            f"Read-only upstream artifact {up['decision_id']} ({up_name})"
            f" -> communicate feedback to {up.get('upstream_producer')}."
        )

    raaml_entries = _build_raaml_report_entries(data, repo_root=repo_root)
    fta_summary = [
        {
            "id": e["id"],
            "top_event": e["top_event"] or e["unwanted_event"] or e["title"],
            "controls_assessed": e["controls_assessed"],
            "inhibit_gate_count": len(e["inhibit_gates"]),
            "approval_status": e["approval_status"],
            "yaml_path": e["yaml_path"],
            "html_path": e["html_path"],
        }
        for e in raaml_entries
        if e["analysis_type"] == "fta"
    ]
    fmea_summary = [
        {
            "id": e["id"],
            "component_name": e["component_name"] or e["title"],
            "failure_mode_kind": e["failure_mode_kind"],
            "rpn": e["rpn"],
            "previous_rpn_values": e["previous_rpn_values"],
            "approval_status": e["approval_status"],
            "yaml_path": e["yaml_path"],
            "html_path": e["html_path"],
        }
        for e in raaml_entries
        if e["analysis_type"] == "fmea"
    ]

    return {
        "review_id": rev["id"],
        "review_version": rev["version"],
        "review_status": rev["status"],
        "schema_version": data["schema_version"],
        "skill_version": data["skill_version"],
        "ready_for_handover": readiness["ready_for_handover"],
        "project_overview": {
            "name": proj.get("name"),
            "type": proj.get("type"),
            "description": proj.get("description"),
            "repository_path": proj.get("repository_path"),
            "commit_ref": proj.get("commit_ref"),
            "languages": list(proj.get("languages") or []),
            "summary": proj.get("summary"),
        },
        "discovered_architecture": {
            "summary": proj.get("summary") or proj.get("description"),
            "diagrams": [
                {"id": d["id"], "title": d["title"], "type": d["type"]}
                for d in proj.get("diagrams", [])
            ],
            "applicable_domains": [
                {
                    "id": dom["id"],
                    "title": dom["title"],
                    "category": cat_map.get(dom["id"], "project_content"),
                }
                for dom in data.get("domains", [])
                if dom.get("applicable", True)
            ],
            "not_applicable_domains": [
                {
                    "id": dom["id"],
                    "title": dom["title"],
                    "reason": dom.get("not_applicable_reason"),
                }
                for dom in data.get("domains", [])
                if not dom.get("applicable", True)
            ],
        },
        "key_design_decisions": key_decisions,
        "approved_decisions": approved_list,
        "deferred_decisions": deferred_list,
        "rejected_existing_decisions": rejected_existing,
        "major_recommended_changes": recommended_changes,
        "uncertainty_register": list(data.get("uncertainty_register") or []),
        "technical_debt": list(handover.get("technical_debt") or []),
        "architectural_risks": arch_risks,
        "requirements_and_verification_gaps": req_ver_gaps,
        "review_coverage": readiness["coverage"],
        "outstanding_issues": outstanding_issues,
        "refactoring_priorities": list(handover.get("priorities") or []),
        "upstream_feedback": readiness["upstream_feedback_decisions"],
        "raaml_analyses": {
            "total": len(raaml_entries),
            "fta_count": len(fta_summary),
            "fmea_count": len(fmea_summary),
            "approved_count": sum(
                1 for e in raaml_entries if e["approval_status"] == "approved"
            ),
            "fta_summary": fta_summary,
            "fmea_summary": fmea_summary,
            "entries": raaml_entries,
        },
    }


def render_final_report_markdown(
    report: dict[str, Any], *, orphan: bool = False
) -> str:
    """Render the 15-section Final AIR Review Report as 80-col Markdown."""
    po = report["project_overview"]
    arch = report["discovered_architecture"]
    rev_id = report["review_id"]
    rev_ver = report["review_version"]
    lines: list[str] = list(MYST_ORPHAN_HEADER) if orphan else []
    proj_name = " ".join(str(po["name"]).split())
    heading = f"# Final AIR Review Report — {proj_name}"
    if len(heading) > MAX_MARKDOWN_LINE_LENGTH:
        heading = "# Final AIR Review Report"
    lines.extend([heading, ""])
    lines.extend(_wrap_bullet(f"**Review ID:** `{rev_id}` (v{rev_ver})"))
    lines.extend(
        _wrap_bullet(f"**Review Status:** `{report['review_status']}`")
    )
    lines.extend(
        _wrap_bullet(
            f"**Ready for Handover:** `{report['ready_for_handover']}`"
        )
    )
    lines.extend(
        _wrap_bullet(
            f"**Schema / Skill Version:** `{report['schema_version']}` / "
            f"`{report['skill_version']}`"
        )
    )
    lines.append("")
    lines.extend(
        _wrap_blockquote(
            "Findings and agent recommendations are strictly separated from "
            "human-approved decisions. Unresolved and deferred decisions are "
            "explicitly NOT approved."
        )
    )
    lines.extend(["", "## 1. Project Overview", ""])
    lines.extend(_wrap_bullet(f"**Name:** {po['name']} (`{po['type']}`)"))
    lines.extend(
        _wrap_bullet(
            f"**Repository:** `{po['repository_path']}` "
            f"(commit: `{po['commit_ref']}`)"
        )
    )
    lines.extend(
        _wrap_bullet(
            f"**Languages:** {', '.join(po['languages']) or 'None recorded'}"
        )
    )
    lines.extend(_wrap_bullet(f"**Description:** {po['description']}"))
    if po.get("summary"):
        lines.extend(_wrap_bullet(f"**Summary:** {po['summary']}"))

    lines.extend(["", "## 2. Discovered Architecture", ""])
    lines.extend(_wrap_paragraphs(str(arch["summary"])))
    if arch["applicable_domains"]:
        lines.append("")
        lines.append("Applicable domains:")
        for dom in arch["applicable_domains"]:
            lines.extend(
                _wrap_bullet(
                    f"`{dom['id']}` ({dom['title']}) — "
                    f"category `{dom['category']}`"
                )
            )
    if arch["not_applicable_domains"]:
        lines.append("")
        lines.append("Not-applicable domains:")
        for dom in arch["not_applicable_domains"]:
            lines.extend(
                _wrap_bullet(f"`{dom['id']}` ({dom['title']}): {dom['reason']}")
            )
    if arch["diagrams"]:
        lines.append("")
        lines.append("Architecture diagrams:")
        for diag in arch["diagrams"]:
            lines.extend(
                _wrap_bullet(
                    f"`{diag['id']}`: {diag['title']} (`{diag['type']}`)"
                )
            )

    lines.extend(["", "## 3. Key Design Decisions", ""])
    if report["key_design_decisions"]:
        for dec in report["key_design_decisions"]:
            scope_note = (
                "local" if dec["modifiable_locally"] else "read-only upstream"
            )
            lines.extend(
                _wrap_bullet(
                    f"**`{dec['id']}` — {dec['title']}** (`{dec['category']}`, "
                    f"{scope_note}): current=`{dec['current_option_id']}`, "
                    f"recommended=`{dec['agent_recommendation']}`, "
                    f"human=`{dec['human_disposition']}` "
                    f"(approval: `{dec['approval_status']}`)."
                )
            )
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 4. Approved Decisions", ""])
    if report["approved_decisions"]:
        for dec in report["approved_decisions"]:
            target = (
                dec["selected_option_id"]
                or dec["custom_solution"]
                or dec["human_disposition"]
            )
            lines.extend(
                _wrap_bullet(
                    f"**`{dec['id']}`** ({dec['title']}): "
                    f"`{dec['human_disposition']}` -> {target} "
                    f"(approved in v{dec['approved_in_version']})."
                )
            )
    else:
        lines.append("- No decisions approved.")

    lines.extend(["", "## 5. Deferred Decisions", ""])
    if report["deferred_decisions"]:
        for dec in report["deferred_decisions"]:
            lines.extend(
                _wrap_bullet(
                    f"**`{dec['id']}`** ({dec['title']}): explicitly deferred "
                    "(NOT approved)."
                )
            )
    else:
        lines.append("- No deferred decisions.")

    lines.extend(["", "## 6. Rejected Existing Decisions", ""])
    if report["rejected_existing_decisions"]:
        for item in report["rejected_existing_decisions"]:
            if item["approved_replacement"] is None:
                lines.extend(
                    _wrap_bullet(
                        f"**`{item['id']}`** ({item['title']}): rejected "
                        "current approach without an approved replacement "
                        "(NOT approved)."
                    )
                )
            else:
                lines.extend(
                    _wrap_bullet(
                        f"**`{item['id']}`** ({item['title']}): replaced "
                        f"current approach with "
                        f"`{item['approved_replacement']}` "
                        f"(`{item['disposition']}`)."
                    )
                )
    else:
        lines.append("- None.")

    lines.extend(["", "## 7. Major Recommended Changes", ""])
    if report["major_recommended_changes"]:
        for item in report["major_recommended_changes"]:
            lines.extend(
                _wrap_bullet(
                    f"**`{item['id']}`** ({item['title']}): agent recommends "
                    f"`{item['recommended_option_id']}` over "
                    f"`{item['current_option_id']}` "
                    f"(human status: `{item['human_approval_status']}` / "
                    f"`{item['human_disposition']}`)."
                )
            )
    else:
        lines.append("- No changes recommended beyond current implementation.")

    lines.extend(["", "## 8. Uncertainty Register", ""])
    if report["uncertainty_register"]:
        for unc in report["uncertainty_register"]:
            lines.extend(
                _wrap_bullet(
                    f"**`{unc['id']}`** (`{unc['resolution_status']}`, "
                    f"domain `{unc['domain']}`): {unc['description']}"
                )
            )
    else:
        lines.append("- No recorded uncertainties.")

    lines.extend(["", "## 9. Technical Debt", ""])
    if report["technical_debt"]:
        for item in report["technical_debt"]:
            lines.extend(_wrap_bullet(str(item)))
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 10. Architectural Risks", ""])
    if report["architectural_risks"]:
        for item in report["architectural_risks"]:
            lines.extend(_wrap_bullet(str(item)))
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 11. Requirements and Verification Gaps", ""])
    if report["requirements_and_verification_gaps"]:
        for item in report["requirements_and_verification_gaps"]:
            lines.extend(_wrap_bullet(str(item)))
    else:
        lines.append("- None detected.")

    lines.extend(["", "## 12. Review Coverage", ""])
    for cat, stats in report["review_coverage"]["by_category"].items():
        lines.extend(
            _wrap_bullet(
                f"Category `{cat}`: {stats['domains']} domain(s), "
                f"{stats['active_decisions']} active, "
                f"{stats['approved']} approved, {stats['deferred']} deferred, "
                f"{stats['rejected']} rejected, "
                f"{stats['unresolved']} unresolved, "
                f"{stats['superseded']} superseded."
            )
        )

    lines.extend(["", "## 13. Outstanding Issues", ""])
    if report["outstanding_issues"]:
        for item in report["outstanding_issues"]:
            lines.extend(_wrap_bullet(str(item)))
    else:
        lines.append("- None.")

    lines.extend(["", "## 14. Refactoring Priorities", ""])
    if report["refactoring_priorities"]:
        for item in report["refactoring_priorities"]:
            lines.extend(_wrap_bullet(str(item)))
    else:
        lines.append("- None specified.")

    lines.extend(["", "## 15. RAAML Analyses (FTA and FMEA)", ""])
    raaml_sec = _as_dict(report.get("raaml_analyses"))
    raaml_entries = list(raaml_sec.get("entries") or [])
    if not raaml_entries:
        lines.append("- None recorded.")
    else:
        lines.extend(
            _wrap_paragraphs(
                "RAAML Fault Tree Analysis (FTA) and Failure Mode and Effects "
                "Analysis (FMEA) records below use the `raaml` skill (based "
                "on OMG RAAML 1.1)."
            )
        )
        fta_rows = list(raaml_sec.get("fta_summary") or [])
        if fta_rows:
            lines.extend(["", "### FTA Summary", ""])
            lines.append("| ID | Top Event | Controls | Status |")
            lines.append("| --- | --- | --- | --- |")
            for row in fta_rows:
                ctrl_n = len(row.get("controls_assessed") or [])
                inh_n = int(row.get("inhibit_gate_count") or 0)
                ctrl_label = (
                    f"{ctrl_n} ({inh_n} INHIBIT)" if inh_n else str(ctrl_n)
                )
                lines.append(
                    _format_table_row(
                        [
                            row["id"],
                            row["top_event"],
                            ctrl_label,
                            row["approval_status"],
                        ],
                        flex_indices=(1,),
                    )
                )

        fmea_rows = list(raaml_sec.get("fmea_summary") or [])
        if fmea_rows:
            lines.extend(["", "### FMEA Summary", ""])
            lines.append(
                "| ID | Component | Failure Mode | RPN | Prev RPN | Status |"
            )
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for row in fmea_rows:
                prev_vals = row.get("previous_rpn_values") or []
                prev_str = (
                    ", ".join(str(v) for v in prev_vals) if prev_vals else "N/A"
                )
                rpn_str = (
                    str(row["rpn"]) if row.get("rpn") is not None else "N/A"
                )
                lines.append(
                    _format_table_row(
                        [
                            row["id"],
                            row["component_name"],
                            row.get("failure_mode_kind") or "N/A",
                            rpn_str,
                            prev_str,
                            row["approval_status"],
                        ],
                        flex_indices=(1, 2, 4),
                    )
                )

        lines.extend(["", "### RAAML Analysis Details", ""])
        for entry in raaml_entries:
            sub_h = f"#### {entry['id']} — {entry['title']}"
            if len(sub_h) > MAX_MARKDOWN_LINE_LENGTH:
                sub_h = f"#### {entry['id']}"
            lines.extend([sub_h, ""])
            ver_suffix = (
                f", approved in v{entry['approved_in_version']}"
                if entry.get("approved_in_version")
                else ""
            )
            lines.extend(
                _wrap_bullet(
                    f"**Title & Type:** {entry['title']} "
                    f"(`{entry['analysis_type']}`, status: "
                    f"`{entry['approval_status']}` / "
                    f"`{entry['review_status']}`{ver_suffix}, "
                    f"expansion: `{entry['expansion_request_id']}`)."
                )
            )
            lines.extend(_wrap_bullet(f"**Summary:** {entry['summary']}"))
            sha_note = (
                f" (sha256: `{entry['yaml_sha256'][:12]}...`)"
                if entry.get("yaml_sha256")
                else ""
            )
            lines.extend(
                _wrap_bullet(
                    f"**RAAML YAML:** `{entry['yaml_path']}`{sha_note}."
                )
            )
            if entry.get("transfer_yaml_paths"):
                t_list = ", ".join(
                    f"`{tp}`" for tp in entry["transfer_yaml_paths"]
                )
                lines.extend(
                    _wrap_bullet(f"**TransferIn Subtrees:** {t_list}.")
                )
            html_link = _html_link("HTML", entry["html_path"])
            lines.extend(
                _wrap_bullet(
                    f"**Offline HTML Diagram:** {html_link} "
                    f"(`{entry['html_path']}`)."
                )
            )
            if entry.get("transfer_html_paths"):
                th_links = ", ".join(
                    _html_link("HTML", hp)
                    for hp in entry["transfer_html_paths"]
                )
                lines.extend(
                    _wrap_bullet(f"**Subtree HTML Diagrams:** {th_links}.")
                )

            if entry["analysis_type"] == "fta":
                top_txt = entry.get("unwanted_event") or "Not specified"
                if entry.get("top_event_description"):
                    top_txt = f"{top_txt} — {entry['top_event_description']}"
                lines.extend(_wrap_bullet(f"**Unwanted Top Event:** {top_txt}"))
                if entry.get("controls_assessed"):
                    ctrl_str = "; ".join(entry["controls_assessed"])
                    lines.extend(
                        _wrap_bullet(f"**Controls Assessed:** {ctrl_str}.")
                    )
                if entry.get("inhibit_gates"):
                    gate_parts = []
                    for gate in entry["inhibit_gates"]:
                        conds = ", ".join(gate.get("condition") or []) or "none"
                        desc = (
                            f" ({gate['description']})"
                            if gate.get("description")
                            else ""
                        )
                        gate_parts.append(
                            f"`{gate['name']}` condition=[{conds}]{desc}"
                        )
                    lines.extend(
                        _wrap_bullet(
                            f"**INHIBIT Control Gates:** "
                            f"{'; '.join(gate_parts)}."
                        )
                    )
                elif not entry.get("controls_assessed"):
                    lines.extend(
                        _wrap_bullet("**Control Results:** None recorded.")
                    )
            else:
                comp_txt = entry.get("component_name") or "Not specified"
                if entry.get("item_id"):
                    comp_txt = f"{comp_txt} (`{entry['item_id']}`)"
                lines.extend(_wrap_bullet(f"**Target Component:** {comp_txt}."))
                if entry.get("failure_mode_kind"):
                    fm_desc = (
                        f" — {entry['failure_mode_description']}"
                        if entry.get("failure_mode_description")
                        else ""
                    )
                    lines.extend(
                        _wrap_bullet(
                            f"**Failure Mode:** `{entry['failure_mode_kind']}`"
                            f"{fm_desc}."
                        )
                    )
                rpn_val = (
                    str(entry["rpn"]) if entry.get("rpn") is not None else "N/A"
                )
                prev_rpn = (
                    ", ".join(str(v) for v in entry["previous_rpn_values"])
                    if entry.get("previous_rpn_values")
                    else "none"
                )
                det_part = (
                    f", detectability={entry['detectability']}"
                    if entry.get("detectability") is not None
                    else ""
                )
                lines.extend(
                    _wrap_bullet(
                        f"**RPN Values:** current={rpn_val}, "
                        f"previous=[{prev_rpn}]{det_part}."
                    )
                )

            if entry.get("related_decisions"):
                rel_decs = ", ".join(
                    f"`{did}`" for did in entry["related_decisions"]
                )
                lines.extend(
                    _wrap_bullet(f"**Related Decisions:** {rel_decs}.")
                )

            if entry.get("component_links"):
                cl_parts: list[str] = []
                for cl in entry["component_links"]:
                    ref = _format_component_ref(cl)
                    if cl.get("element_id"):
                        cl_parts.append(
                            f"element `{cl['element_id']}` -> {ref}"
                        )
                    else:
                        cl_parts.append(ref)
                lines.extend(
                    _wrap_bullet(
                        f"**Component Traceability Links:** "
                        f"{'; '.join(cl_parts)}."
                    )
                )
            else:
                lines.extend(
                    _wrap_bullet(
                        "**Component Traceability Links:** None recorded."
                    )
                )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def run_handover_preflight(
    data: dict[str, Any],
    *,
    repo_root: Path | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Run Phase 7 pre-implementation handover gate for a refactoring agent."""
    readiness = check_handover_readiness(
        data,
        strict_completion=False,
        repo_root=repo_root,
        schema_path=schema_path,
    )
    blockers = list(readiness["blockers"])
    raw_rev = _as_dict(data.get("review"))
    if raw_rev.get("status") != "approved":
        blockers.append(
            "Handover requires review.status == 'approved' "
            f"(found '{raw_rev.get('status')}')."
        )
    handover = _as_dict(data.get("refactoring_handover"))
    if not handover.get("ready_for_handover"):
        blockers.append(
            "Handover requires refactoring_handover.ready_for_handover == true."
        )
    if not readiness.get("integrity_hash_present"):
        blockers.append(
            "Handover requires a verified review.integrity.content_sha256."
        )

    if any(
        f["code"] == "schema_error"
        for f in readiness.get("validation_findings", [])
    ):
        raw_proj = _as_dict(data.get("project"))
        raw_int = _as_dict(raw_rev.get("integrity"))
        return {
            "handover_type": "air_refactoring_handover",
            "review_id": readiness.get("review_id"),
            "review_version": readiness.get("review_version"),
            "schema_version": data.get("schema_version"),
            "commit_ref": raw_proj.get("commit_ref"),
            "content_sha256": raw_int.get("content_sha256"),
            "preflight_passed": False,
            "human_plan_approval_required": True,
            "ready_for_implementation": False,
            "blockers": list(dict.fromkeys(blockers)),
            "warnings": list(readiness.get("warnings", [])),
            "dependency_conflicts": [],
            "impact_warnings": [],
            "actionable_decisions": [],
            "changes_required": [],
            "preserve_existing": [],
            "phased_plan_outline": [],
            "affected_requirements": [],
            "affected_components": [],
            "interface_and_contract_impacts": [],
            "test_and_verification_impacts": [],
            "migration_and_compatibility_risks": [],
            "technical_debt": [],
            "priorities": [],
            "deferred_and_unresolved_exclusions": [],
            "upstream_feedback": [],
            "raaml_analyses": [],
        }

    cat_map = _domain_category_map(data)
    decisions = data.get("decisions", [])

    actionable_entries: list[dict[str, Any]] = []
    changes_required: list[str] = []
    preserve_existing: list[str] = []
    affected_requirements: set[str] = set()
    affected_components: set[str] = set()
    interface_impacts: list[str] = []
    test_impacts: list[str] = []
    migration_risks: list[str] = list(handover.get("known_risks") or [])
    deps_by_id: dict[str, list[str]] = {}
    deferred_or_unresolved: list[dict[str, Any]] = []

    for dec in decisions:
        if not _is_active_decision(dec):
            continue
        did = dec["id"]
        lc = dec["lifecycle"]
        hd = dec["human_decision"]
        rel = dec.get("relationships") or {}
        cat = cat_map.get(dec["domain"], "project_content")

        if lc["approval_status"] != "approved":
            deferred_or_unresolved.append(
                {
                    "decision_id": did,
                    "title": dec["title"],
                    "disposition": hd["disposition"],
                    "approval_status": lc["approval_status"],
                }
            )
            continue

        if not _is_locally_modifiable(dec):
            continue
        if hd["disposition"] == "not_applicable":
            continue

        deps_by_id[did] = list(rel.get("depends_on") or [])
        action_kind = (
            "change"
            if hd["disposition"] in {"change_to_option", "custom_solution"}
            else "preserve"
        )
        if action_kind == "change":
            changes_required.append(did)
            chg_note = (dec.get("consequences") or {}).get("change")
            if isinstance(chg_note, str) and chg_note.strip():
                risk_entry = f"{did}: {chg_note.strip()}"
                if risk_entry not in migration_risks:
                    migration_risks.append(risk_entry)
        else:
            preserve_existing.append(did)

        reqs = list(rel.get("related_requirements") or [])
        comps = list(rel.get("related_components") or [])
        affected_requirements.update(reqs)
        affected_components.update(comps)
        for ev in dec.get("evidence", []):
            if ev.get("kind") == "test":
                test_impacts.append(f"{did}: {ev['path']}")
            if ev.get("path"):
                affected_components.add(ev["path"])

        if dec["domain"] in {
            "system_architecture",
            "detailed_design",
            "data_architecture",
        } or rel.get("impacts"):
            interface_impacts.append(
                f"{did} ({dec['title']}): disposition='{hd['disposition']}', "
                f"impacts={rel.get('impacts') or []}"
            )
        if dec["domain"] in {
            "testing_verification",
            "build_and_project_integration",
        }:
            test_impacts.append(f"{did} ({dec['title']})")

        actionable_entries.append(
            {
                "decision_id": did,
                "title": dec["title"],
                "domain": dec["domain"],
                "category": cat,
                "action_kind": action_kind,
                "disposition": hd["disposition"],
                "selected_option_id": hd.get("selected_option_id"),
                "custom_solution": hd.get("custom_solution"),
                "additional_requirements": list(
                    hd.get("additional_requirements") or []
                ),
                "depends_on": deps_by_id[did],
                "impacts": list(rel.get("impacts") or []),
                "related_requirements": reqs,
                "related_components": comps,
            }
        )

    raaml_preflight_entries = _build_raaml_report_entries(
        data, repo_root=repo_root
    )
    for ra_entry in raaml_preflight_entries:
        if ra_entry["approval_status"] == "approved":
            for cl in ra_entry["component_links"]:
                if cl.get("path"):
                    affected_components.add(cl["path"])

    ordered_ids = [e["decision_id"] for e in actionable_entries]
    phase_layers = _topological_phases(ordered_ids, deps_by_id)
    phased_plan_outline = [
        {
            "phase": idx + 1,
            "decision_ids": layer,
        }
        for idx, layer in enumerate(phase_layers)
    ]

    unique_blockers = list(dict.fromkeys(blockers))
    return {
        "handover_type": "air_refactoring_handover",
        "review_id": data["review"]["id"],
        "review_version": data["review"]["version"],
        "schema_version": data["schema_version"],
        "commit_ref": data["project"].get("commit_ref"),
        "content_sha256": (data["review"].get("integrity") or {}).get(
            "content_sha256"
        ),
        "preflight_passed": len(unique_blockers) == 0,
        "human_plan_approval_required": True,
        "ready_for_implementation": False,
        "blockers": unique_blockers,
        "warnings": readiness["warnings"],
        "dependency_conflicts": readiness["dependency_conflicts"],
        "impact_warnings": readiness["impact_warnings"],
        "actionable_decisions": actionable_entries,
        "changes_required": changes_required,
        "preserve_existing": preserve_existing,
        "phased_plan_outline": phased_plan_outline,
        "affected_requirements": sorted(affected_requirements),
        "affected_components": sorted(affected_components),
        "interface_and_contract_impacts": list(
            dict.fromkeys(interface_impacts)
        ),
        "test_and_verification_impacts": list(dict.fromkeys(test_impacts)),
        "migration_and_compatibility_risks": migration_risks,
        "technical_debt": list(handover.get("technical_debt") or []),
        "priorities": list(handover.get("priorities") or []),
        "deferred_and_unresolved_exclusions": deferred_or_unresolved,
        "upstream_feedback": readiness["upstream_feedback_decisions"],
        "raaml_analyses": raaml_preflight_entries,
    }


def render_preflight_markdown(
    preflight: dict[str, Any], *, orphan: bool = False
) -> str:
    """Render Phase 7 handover preflight and plan outline as 80-col Markdown."""
    rev_id = preflight["review_id"]
    rev_ver = preflight["review_version"]
    req_ok = preflight["human_plan_approval_required"]
    lines: list[str] = list(MYST_ORPHAN_HEADER) if orphan else []
    lines.extend(["# AIR Refactoring Handover Preflight", ""])
    lines.extend(_wrap_bullet(f"**Review ID:** `{rev_id}` (v{rev_ver})"))
    lines.extend(_wrap_bullet(f"**Commit Ref:** `{preflight['commit_ref']}`"))
    lines.extend(
        _wrap_bullet(f"**Content SHA-256:** `{preflight['content_sha256']}`")
    )
    lines.extend(
        _wrap_bullet(f"**Preflight Passed:** `{preflight['preflight_passed']}`")
    )
    lines.extend(_wrap_bullet(f"**Human Plan Approval Required:** `{req_ok}`"))
    lines.append("")
    lines.extend(
        _wrap_blockquote(
            "Do not modify target source code until the human reviewer "
            "approves the phased refactoring plan. Never modify read-only "
            "system skills (`modifiable_locally: false`) locally."
        )
    )

    lines.extend(["", "## Blockers", ""])
    if preflight["blockers"]:
        for b in preflight["blockers"]:
            lines.extend(_wrap_bullet(str(b)))
    else:
        lines.append("- None.")

    lines.extend(["", "## Warnings and Impact Alerts", ""])
    if preflight["warnings"] or preflight["impact_warnings"]:
        for w in preflight["warnings"]:
            lines.extend(_wrap_bullet(str(w)))
        for imp_w in preflight["impact_warnings"]:
            lines.extend(
                _wrap_bullet(
                    f"Impact: `{imp_w['source_decision']}` impacts "
                    f"`{imp_w['impacted_decision']}` "
                    f"(status: `{imp_w['impacted_status']}`, "
                    "reconsideration_required: "
                    f"`{imp_w['reconsideration_required']}`)."
                )
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## Phased Refactoring Plan Outline", ""])
    if preflight["phased_plan_outline"]:
        for ph in preflight["phased_plan_outline"]:
            lines.extend(
                _wrap_bullet(
                    f"**Phase {ph['phase']}:** {', '.join(ph['decision_ids'])}"
                )
            )
    else:
        lines.append("- No locally actionable approved decisions.")

    lines.extend(["", "## Local Actionable Decisions", ""])
    for item in preflight["actionable_decisions"]:
        target = (
            item["selected_option_id"]
            or item["custom_solution"]
            or item["disposition"]
        )
        lines.extend(
            _wrap_bullet(
                f"**`{item['decision_id']}`** ({item['title']}, "
                f"`{item['category']}`, `{item['action_kind']}`): "
                f"`{item['disposition']}` -> {target}"
            )
        )

    lines.extend(["", "## Affected Requirements and Components", ""])
    lines.extend(
        _wrap_bullet(
            "**Requirements:** "
            + (", ".join(preflight["affected_requirements"]) or "None linked")
        )
    )
    lines.extend(
        _wrap_bullet(
            "**Components:** "
            + (", ".join(preflight["affected_components"]) or "None linked")
        )
    )

    lines.extend(["", "## Interface and Contract Impacts", ""])
    if preflight["interface_and_contract_impacts"]:
        for imp_item in preflight["interface_and_contract_impacts"]:
            lines.extend(_wrap_bullet(str(imp_item)))
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Test and Verification Impacts", ""])
    if preflight["test_and_verification_impacts"]:
        for test_item in preflight["test_and_verification_impacts"]:
            lines.extend(_wrap_bullet(str(test_item)))
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Migration and Compatibility Risks", ""])
    if preflight["migration_and_compatibility_risks"]:
        for risk in preflight["migration_and_compatibility_risks"]:
            lines.extend(_wrap_bullet(str(risk)))
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Deferred and Unresolved Exclusions", ""])
    if preflight["deferred_and_unresolved_exclusions"]:
        for exc in preflight["deferred_and_unresolved_exclusions"]:
            lines.extend(
                _wrap_bullet(
                    f"**`{exc['decision_id']}`** ({exc['title']}): "
                    f"`{exc['disposition']}` / `{exc['approval_status']}` "
                    "(do not implement without explicit approval)."
                )
            )
    else:
        lines.append("- None.")

    lines.extend(
        ["", "## Read-Only Upstream Skill Feedback (Excluded Locally)", ""]
    )
    if preflight["upstream_feedback"]:
        for up in preflight["upstream_feedback"]:
            lines.extend(
                _wrap_bullet(
                    f"**`{up['decision_id']}`** ({up['title']}): "
                    f"path=`{up.get('installed_path')}`, "
                    f"producer=`{up.get('upstream_producer')}`, "
                    f"disposition=`{up.get('disposition')}`."
                )
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## RAAML Analyses (FTA and FMEA)", ""])
    if preflight.get("raaml_analyses"):
        for ra_entry in preflight["raaml_analyses"]:
            rel_str = ", ".join(ra_entry["related_decisions"]) or "None"
            lines.extend(
                _wrap_bullet(
                    f"**`{ra_entry['id']}`** ({ra_entry['title']}, "
                    f"`{ra_entry['analysis_type']}`, "
                    f"`{ra_entry['approval_status']}`): "
                    f"YAML `{ra_entry['yaml_path']}`, "
                    f"{_html_link('HTML', ra_entry['html_path'])}, "
                    f"decisions: {rel_str}."
                )
            )
    else:
        lines.append("- None recorded.")

    return "\n".join(lines) + "\n"


def _validate_record_shape(
    idx: int, rec: Any, errors: list[str]
) -> dict[str, Any] | None:
    if not isinstance(rec, dict):
        errors.append(f"conformance_records[{idx}] must be a YAML mapping.")
        return None
    did = rec.get("decision_id")
    st = rec.get("status")
    ev = rec.get("evidence")
    notes = rec.get("notes")
    if not (isinstance(did, str) and did.strip()):
        errors.append(
            f"conformance_records[{idx}].decision_id must be non-empty."
        )
        return None
    if st not in VALID_CONFORMANCE_STATUSES:
        errors.append(
            f"conformance_records[{idx}].status '{st}' is invalid; expected "
            f"one of {sorted(VALID_CONFORMANCE_STATUSES)}."
        )
        return None
    if not isinstance(ev, list):
        errors.append(f"conformance_records[{idx}].evidence must be a list.")
        return None
    for eidx, entry in enumerate(ev):
        if not isinstance(entry, dict):
            errors.append(
                f"conformance_records[{idx}].evidence[{eidx}] must be a dict."
            )
            return None
        if not (isinstance(entry.get("path"), str) and entry["path"].strip()):
            errors.append(
                f"conformance_records[{idx}].evidence[{eidx}].path is required."
            )
            return None
        if entry.get("kind") not in VALID_EVIDENCE_KINDS:
            errors.append(
                f"conformance_records[{idx}].evidence[{eidx}].kind "
                f"'{entry.get('kind')}' is invalid."
            )
            return None
        if not (
            isinstance(entry.get("summary"), str) and entry["summary"].strip()
        ):
            errors.append(
                f"conformance_records[{idx}].evidence[{eidx}].summary is "
                "required."
            )
            return None
        for opt_field in (
            "symbol",
            "component_kind",
            "lines",
            "content_sha256",
        ):
            opt_val = entry.get(opt_field)
            if opt_val is not None and not isinstance(opt_val, str):
                errors.append(
                    f"conformance_records[{idx}].evidence[{eidx}].{opt_field} "
                    "must be a string or null."
                )
                return None
    if not isinstance(notes, str):
        errors.append(f"conformance_records[{idx}].notes must be a string.")
        return None
    return copy.deepcopy(rec)


def verify_implementation_conformance(
    data: dict[str, Any],
    *,
    conformance_records: list[dict[str, Any]] | None = None,
    baseline_data: dict[str, Any] | None = None,
    repo_root: Path | None = None,
    timestamp: str | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify refactored implementation against an approved AIR spec."""
    errors: list[str] = []
    if not isinstance(data, dict):
        raise TypeError("Review YAML root must be a mapping.")

    pre_findings = validate_review_data(data, schema_path)
    if any(f.code == "schema_error" for f in pre_findings):
        joined = "; ".join(
            f"{f.location} [{f.code}]: {f.message}" for f in pre_findings
        )
        raise ValueError(f"Review YAML failed schema validation: {joined}")
    input_integrity_ok = True
    for f in pre_findings:
        if f.code in {"integrity_hash_mismatch", "missing_integrity_hash"}:
            input_integrity_ok = False
            errors.append(
                f"Input integrity check failed [{f.code}]: {f.message}"
            )

    baseline_ref = data
    baseline_valid = True
    if baseline_data is not None:
        base_findings = validate_review_data(baseline_data, schema_path)
        base_errors = [f for f in base_findings if f.severity == "error"]
        baseline_schema_ok = not any(
            f.code == "schema_error" for f in base_findings
        )
        if base_errors:
            baseline_valid = False
            errors.append(
                "Baseline approved review failed validation: "
                + "; ".join(f"{f.location}: {f.message}" for f in base_errors)
            )
        if baseline_schema_ok:
            baseline_ref = baseline_data
            imm_violations = _check_decision_immutability(baseline_data, data)
            for v in imm_violations:
                errors.append(f"Immutability violation: {v}")

    if data.get("review", {}).get("status") != "approved":
        errors.append(
            "Conformance verification requires review.status == 'approved'."
        )
    if not (data.get("refactoring_handover") or {}).get("ready_for_handover"):
        errors.append(
            "Conformance verification requires "
            "refactoring_handover.ready_for_handover == true."
        )

    updated = copy.deepcopy(data)
    imp = updated.setdefault(
        "implementation_verification",
        {
            "status": "not_started",
            "verified_at": None,
            "conformance_records": [],
        },
    )
    raw_records = (
        conformance_records
        if conformance_records is not None
        else list(imp.get("conformance_records") or [])
    )

    cat_map = _domain_category_map(updated)
    decisions = updated.get("decisions", [])
    dec_by_id = {d["id"]: d for d in decisions}

    clean_records: list[dict[str, Any]] = []
    records_by_id: dict[str, dict[str, Any]] = {}
    for idx, raw_rec in enumerate(raw_records):
        rec = _validate_record_shape(idx, raw_rec, errors)
        if rec is None:
            continue
        did = rec["decision_id"]
        if did in records_by_id:
            errors.append(f"Duplicate conformance record for decision '{did}'.")
            continue
        if did not in dec_by_id:
            errors.append(
                f"Conformance record references unknown decision '{did}'."
            )
            continue
        target_dec = dec_by_id[did]
        if (
            not _is_active_decision(target_dec)
            or target_dec["lifecycle"]["approval_status"] != "approved"
        ):
            errors.append(
                f"Conformance record targets decision '{did}' which is not an "
                "active approved decision."
            )
            continue
        if not _is_actionable_local_approved(target_dec):
            errors.append(
                f"Conformance record targets non-actionable decision '{did}' "
                "(not_applicable or read-only upstream artifact)."
            )
            continue
        if rec["status"] in {
            "implemented",
            "partially_implemented",
            "deviated",
        } and not rec.get("evidence"):
            errors.append(
                f"Conformance record for '{did}' ({rec['status']}) requires at "
                "least one evidence entry."
            )
        if (
            rec["status"]
            in {
                "deviated",
                "partially_implemented",
                "not_implemented",
            }
            and not rec.get("notes", "").strip()
        ):
            errors.append(
                f"Conformance record for '{did}' ({rec['status']}) requires "
                "non-empty explanatory notes."
            )
        if repo_root is not None:
            resolved_repo = repo_root.resolve()
            for ev in rec.get("evidence", []):
                raw_ev = Path(ev["path"])
                if raw_ev.is_absolute():
                    errors.append(
                        f"Evidence path '{ev['path']}' for '{did}' must be "
                        "relative to the repository root."
                    )
                    continue
                ev_path = (resolved_repo / raw_ev).resolve()
                if not ev_path.is_relative_to(resolved_repo):
                    errors.append(
                        f"Evidence path '{ev['path']}' for '{did}' escapes "
                        f"repository root {resolved_repo}."
                    )
                elif not ev_path.is_file():
                    errors.append(
                        f"Evidence path '{ev['path']}' for '{did}' does not "
                        f"refer to an existing file in {resolved_repo}."
                    )
                else:
                    try:
                        digest = compute_source_fingerprint(
                            resolved_repo,
                            ev["path"],
                            lines=ev.get("lines"),
                            symbol=ev.get("symbol"),
                            component_kind=ev.get("component_kind"),
                            strict_components=True,
                        )
                    except ComponentParseError as exc:
                        errors.append(
                            f"Evidence component error for '{did}': {exc}"
                        )
                    else:
                        rec_sha = ev.get("content_sha256")
                        if rec_sha is not None and digest != rec_sha:
                            errors.append(
                                f"Evidence fingerprint mismatch for '{did}' "
                                f"at '{ev['path']}': recorded content_sha256 "
                                "does not match current source."
                            )
        records_by_id[did] = rec
        clean_records.append(rec)

    implemented_ids: list[str] = []
    partially_implemented_ids: list[str] = []
    not_implemented_ids: list[str] = []
    deviated_ids: list[str] = []
    unverified_ids: list[str] = []
    not_applicable_ids: list[str] = []
    deferred_ids: list[str] = []
    unresolved_ids: list[str] = []
    upstream_feedback: list[dict[str, Any]] = []
    mapped_records: list[dict[str, Any]] = []

    for dec in decisions:
        if not _is_active_decision(dec):
            continue
        did = dec["id"]
        lc = dec["lifecycle"]
        hd = dec["human_decision"]

        if not _is_locally_modifiable(dec):
            upstream_feedback.append(_upstream_feedback_entry(dec, cat_map))
            continue

        if lc["approval_status"] == "deferred":
            deferred_ids.append(did)
            continue
        if lc["approval_status"] != "approved":
            unresolved_ids.append(did)
            continue
        if hd["disposition"] == "not_applicable":
            not_applicable_ids.append(did)
            continue

        rec = records_by_id.get(did)
        if rec is None:
            unverified_ids.append(did)
            mapped_records.append(
                {
                    "decision_id": did,
                    "title": dec["title"],
                    "category": cat_map.get(dec["domain"], "project_content"),
                    "disposition": hd["disposition"],
                    "status": "unverified",
                    "evidence": [],
                    "notes": (
                        "Missing conformance record for approved decision."
                    ),
                }
            )
            continue

        st = rec["status"]
        if st == "implemented":
            implemented_ids.append(did)
        elif st == "partially_implemented":
            partially_implemented_ids.append(did)
        elif st == "not_implemented":
            not_implemented_ids.append(did)
        elif st == "deviated":
            deviated_ids.append(did)

        mapped_records.append(
            {
                "decision_id": did,
                "title": dec["title"],
                "category": cat_map.get(dec["domain"], "project_content"),
                "disposition": hd["disposition"],
                "status": st,
                "evidence": list(rec.get("evidence") or []),
                "notes": rec.get("notes", ""),
            }
        )

    if unverified_ids:
        errors.append(
            "Approved local decisions missing conformance records: "
            f"{', '.join(unverified_ids)}."
        )

    raaml_entries = _build_raaml_report_entries(updated, repo_root=repo_root)
    record_status_by_dec = {
        rec["decision_id"]: rec["status"] for rec in mapped_records
    }
    raaml_conformance_entries: list[dict[str, Any]] = []
    for ra_entry in raaml_entries:
        rid = ra_entry["id"]
        if repo_root is not None:
            _, _, ra_err = inspect_raaml_yaml_tree(
                repo_root,
                ra_entry["yaml_path"],
                transfer_yaml_paths=ra_entry["transfer_yaml_paths"],
            )
            if ra_err is not None:
                errors.append(f"RAAML analysis '{rid}': {ra_err}.")
        raaml_conformance_entries.append(
            {
                "id": rid,
                "title": ra_entry["title"],
                "analysis_type": ra_entry["analysis_type"],
                "approval_status": ra_entry["approval_status"],
                "yaml_path": ra_entry["yaml_path"],
                "html_path": ra_entry["html_path"],
                "controls_assessed": ra_entry["controls_assessed"],
                "rpn": ra_entry["rpn"],
                "previous_rpn_values": ra_entry["previous_rpn_values"],
                "related_decisions": [
                    {
                        "decision_id": did,
                        "conformance_status": record_status_by_dec.get(
                            did, "not_in_local_scope"
                        ),
                    }
                    for did in ra_entry["related_decisions"]
                ],
                "component_links": ra_entry["component_links"],
            }
        )

    if errors or not_implemented_ids or unverified_ids:
        computed_status = "failed"
    elif deviated_ids or partially_implemented_ids:
        computed_status = "verified_with_deviations"
    else:
        computed_status = "verified"

    ts = _utc_now_iso(timestamp)
    imp["conformance_records"] = clean_records
    imp["status"] = computed_status
    imp["verified_at"] = ts

    post_imm = _check_decision_immutability(baseline_ref, updated)
    for v in post_imm:
        msg = f"Post-update immutability violation: {v}"
        if msg not in errors:
            errors.append(msg)
        computed_status = "failed"
        imp["status"] = "failed"

    immutability_ok = (
        input_integrity_ok
        and baseline_valid
        and len(post_imm) == 0
        and not any("Immutability violation" in e for e in errors)
    )

    integrity = _as_dict(updated.get("review")).get("integrity")
    if isinstance(integrity, dict) and immutability_ok:
        integrity["content_sha256"] = compute_content_sha256(updated)

    post_findings = validate_review_data(updated, schema_path)
    post_errors = [f for f in post_findings if f.severity == "error"]
    schema_valid = not any(f.code == "schema_error" for f in post_findings)
    validation_passed = len(post_errors) == 0
    if post_errors:
        for f in post_errors:
            msg = (
                f"Post-verification validation [{f.code}] at {f.location}: "
                f"{f.message}"
            )
            if msg not in errors:
                errors.append(msg)
        computed_status = "failed"
        imp["status"] = "failed"
        if isinstance(integrity, dict) and immutability_ok:
            integrity["content_sha256"] = compute_content_sha256(updated)

    report = {
        "report_type": "air_implementation_conformance",
        "review_id": updated["review"]["id"],
        "review_version": updated["review"]["version"],
        "schema_version": updated["schema_version"],
        "verified_at": ts,
        "status": computed_status,
        "schema_valid": schema_valid,
        "validation_passed": validation_passed,
        "immutability_verified": immutability_ok,
        "verification_dimensions": list(CONFORMANCE_DIMENSIONS),
        "summary": {
            "actionable_local_approved": len(mapped_records),
            "implemented": len(implemented_ids),
            "partially_implemented": len(partially_implemented_ids),
            "not_implemented": len(not_implemented_ids),
            "deviated": len(deviated_ids),
            "unverified": len(unverified_ids),
            "not_applicable": len(not_applicable_ids),
            "deferred_unapproved": len(deferred_ids),
            "unresolved_unapproved": len(unresolved_ids),
            "upstream_readonly_excluded": len(upstream_feedback),
            "raaml_analyses_total": len(raaml_conformance_entries),
            "raaml_analyses_approved": sum(
                1
                for r in raaml_conformance_entries
                if r["approval_status"] == "approved"
            ),
        },
        "implemented": implemented_ids,
        "partially_implemented": partially_implemented_ids,
        "not_implemented": not_implemented_ids,
        "deviated": deviated_ids,
        "unverified": unverified_ids,
        "deferred_decisions": deferred_ids,
        "unresolved_decisions": unresolved_ids,
        "upstream_feedback": upstream_feedback,
        "raaml_analyses": raaml_conformance_entries,
        "records": mapped_records,
        "errors": errors,
    }
    return updated, report


def render_conformance_markdown(
    report: dict[str, Any], *, orphan: bool = False
) -> str:
    """Render Phase 8 Implementation Conformance Report as 80-col Markdown."""
    s = report["summary"]
    rev_id = report["review_id"]
    rev_ver = report["review_version"]
    imm_ok = report["immutability_verified"]
    local_n = s["actionable_local_approved"]
    up_n = s["upstream_readonly_excluded"]
    lines: list[str] = list(MYST_ORPHAN_HEADER) if orphan else []
    lines.extend(["# AIR Implementation Conformance Report", ""])
    lines.extend(_wrap_bullet(f"**Review ID:** `{rev_id}` (v{rev_ver})"))
    lines.extend(_wrap_bullet(f"**Verification Status:** `{report['status']}`"))
    lines.extend(_wrap_bullet(f"**Verified At:** `{report['verified_at']}`"))
    lines.extend(
        _wrap_bullet(
            f"**Approved Decisions Immutability Verified:** `{imm_ok}`"
        )
    )
    lines.extend(["", "## Summary", ""])
    lines.extend(
        _wrap_bullet(f"Actionable local approved decisions: {local_n}")
    )
    lines.extend(_wrap_bullet(f"Implemented: {s['implemented']}"))
    lines.extend(
        _wrap_bullet(f"Partially implemented: {s['partially_implemented']}")
    )
    lines.extend(_wrap_bullet(f"Deviated: {s['deviated']}"))
    lines.extend(_wrap_bullet(f"Not implemented: {s['not_implemented']}"))
    lines.extend(
        _wrap_bullet(f"Unverified (missing record): {s['unverified']}")
    )
    lines.extend(
        _wrap_bullet(
            f"Deferred (explicitly unapproved): {s['deferred_unapproved']}"
        )
    )
    lines.extend(
        _wrap_bullet(f"Read-only upstream skills excluded locally: {up_n}")
    )
    lines.extend(["", "## Verification Dimensions Checked", ""])
    for dim in report["verification_dimensions"]:
        lines.extend(_wrap_bullet(str(dim)))

    lines.extend(["", "## Conformance Mapping", ""])
    if report["records"]:
        for rec in report["records"]:
            ev_str = (
                ", ".join(
                    f"`{e['path']}` ({e['kind']})" for e in rec["evidence"]
                )
                or "None"
            )
            lines.extend(
                _wrap_bullet(
                    f"**`{rec['decision_id']}`** ({rec['title']}): "
                    f"`{rec['status']}` | evidence: {ev_str} | "
                    f"notes: {rec['notes']}"
                )
            )
    else:
        lines.append("- No actionable local approved decisions.")

    lines.extend(
        ["", "## Deferred and Unresolved Decisions (Not Approved)", ""]
    )
    if report["deferred_decisions"] or report["unresolved_decisions"]:
        for did in report["deferred_decisions"]:
            lines.extend(_wrap_bullet(f"`{did}`: deferred (not approved)."))
        for did in report["unresolved_decisions"]:
            lines.extend(_wrap_bullet(f"`{did}`: unresolved (not approved)."))
    else:
        lines.append("- None.")

    lines.extend(["", "## Read-Only Upstream Skill Feedback", ""])
    if report["upstream_feedback"]:
        for up in report["upstream_feedback"]:
            label = up.get("skill_name") or up["title"]
            lines.extend(
                _wrap_bullet(
                    f"`{up['decision_id']}` ({label}): "
                    f"producer=`{up.get('upstream_producer')}`, "
                    f"disposition=`{up.get('disposition')}`."
                )
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## RAAML Analyses", ""])
    if report.get("raaml_analyses"):
        for ra_entry in report["raaml_analyses"]:
            rel_txt = (
                ", ".join(
                    f"`{rd['decision_id']}`={rd['conformance_status']}"
                    for rd in ra_entry.get("related_decisions", [])
                )
                or "None"
            )
            lines.extend(
                _wrap_bullet(
                    f"**`{ra_entry['id']}`** ({ra_entry['title']}, "
                    f"`{ra_entry['analysis_type']}`, "
                    f"`{ra_entry['approval_status']}`): "
                    f"YAML `{ra_entry['yaml_path']}`, "
                    f"{_html_link('HTML', ra_entry['html_path'])}, "
                    f"decisions: {rel_txt}."
                )
            )
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Errors and Deviations", ""])
    if report["errors"]:
        for err in report["errors"]:
            lines.extend(_wrap_bullet(f"ERROR: {err}"))
    else:
        lines.append("- No validation or immutability errors.")

    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "AIR completion checks, approval sealing, refactoring handover "
            "preflight, and post-refactoring conformance verification."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check", help="Check review completion and handover readiness."
    )
    p_check.add_argument("review_yaml", type=Path)
    p_check.add_argument("--strict-completion", action="store_true")
    p_check.add_argument("--repo", type=Path, default=None)
    p_check.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_check.add_argument("--json", action="store_true", dest="as_json")

    p_app = sub.add_parser(
        "approve", help="Approve and seal a review for refactoring handover."
    )
    p_app.add_argument("review_yaml", type=Path)
    p_app.add_argument("-o", "--output", type=Path, required=True)
    p_app.add_argument("--reviewer-name", default=None)
    p_app.add_argument("--reviewer-email", default=None)
    p_app.add_argument("--approval-note", default=None)
    p_app.add_argument("--commit-ref", default=None)
    p_app.add_argument("--repo", type=Path, default=None)
    p_app.add_argument("--stamp-hashes", action="store_true")
    p_app.add_argument("--allow-unresolved", action="store_true")
    p_app.add_argument("--priority", action="append", dest="priorities")
    p_app.add_argument("--known-risk", action="append", dest="known_risks")
    p_app.add_argument(
        "--technical-debt", action="append", dest="technical_debt"
    )
    p_app.add_argument(
        "--open-deviation", action="append", dest="open_deviations"
    )
    p_app.add_argument("--timestamp", default=None)
    p_app.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_app.add_argument("--json", action="store_true", dest="as_json")

    p_rep = sub.add_parser(
        "report", help="Generate the 15-section Final AIR Review Report."
    )
    p_rep.add_argument("review_yaml", type=Path)
    p_rep.add_argument("--repo", type=Path, default=None)
    p_rep.add_argument("-o", "--output", type=Path, default=None)
    p_rep.add_argument(
        "--orphan",
        action="store_true",
        help="Prepend MyST orphan frontmatter (orphan: true) for Sphinx.",
    )
    p_rep.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_rep.add_argument("--json", action="store_true", dest="as_json")

    p_pre = sub.add_parser(
        "preflight",
        help="Run Phase 7 pre-implementation handover gate and plan outline.",
    )
    p_pre.add_argument("review_yaml", type=Path)
    p_pre.add_argument("--repo", type=Path, default=None)
    p_pre.add_argument("-o", "--output", type=Path, default=None)
    p_pre.add_argument(
        "--orphan",
        action="store_true",
        help="Prepend MyST orphan frontmatter (orphan: true) for Sphinx.",
    )
    p_pre.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_pre.add_argument("--json", action="store_true", dest="as_json")

    p_ver = sub.add_parser(
        "verify",
        help="Run Phase 8 implementation conformance verification and report.",
    )
    p_ver.add_argument("review_yaml", type=Path)
    p_ver.add_argument("--records", type=Path, default=None)
    p_ver.add_argument("--baseline", type=Path, default=None)
    p_ver.add_argument("--repo", type=Path, default=None)
    p_ver.add_argument("-o", "--output", type=Path, default=None)
    p_ver.add_argument("--report", type=Path, default=None)
    p_ver.add_argument(
        "--orphan",
        action="store_true",
        help="Prepend MyST orphan frontmatter (orphan: true) for Sphinx.",
    )
    p_ver.add_argument("--strict", action="store_true")
    p_ver.add_argument("--timestamp", default=None)
    p_ver.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_ver.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 (ok), 1 (failed gate), or 2 (CLI error)."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "check":
            data = _load_yaml_mapping(args.review_yaml, "Review YAML")
            res = check_handover_readiness(
                data,
                strict_completion=args.strict_completion,
                repo_root=args.repo,
                schema_path=args.schema,
            )
            if args.as_json:
                print(json.dumps(res, indent=2))
            else:
                state = "READY" if res["ready_for_approval"] else "BLOCKED"
                print(
                    f"CHECK {state}: {res.get('review_id')} "
                    f"v{res.get('review_version')} "
                    f"(handover_ready={res['ready_for_handover']})"
                )
                for b in res["blockers"]:
                    print(f"  BLOCKER: {b}")
                for w in res["warnings"]:
                    print(f"  WARNING: {w}")
            return 0 if res["ready_for_approval"] else 1

        if args.command == "approve":
            data = _load_yaml_mapping(args.review_yaml, "Review YAML")
            approved = approve_review_document(
                data,
                reviewer_name=args.reviewer_name,
                reviewer_email=args.reviewer_email,
                approval_note=args.approval_note,
                commit_ref=args.commit_ref,
                repo_root=args.repo,
                stamp_hashes=args.stamp_hashes,
                allow_unresolved=args.allow_unresolved,
                priorities=args.priorities,
                known_risks=args.known_risks,
                technical_debt=args.technical_debt,
                open_deviations=args.open_deviations,
                timestamp=args.timestamp,
                schema_path=args.schema,
            )
            _write_yaml(args.output, approved)
            payload = {
                "output": str(args.output),
                "review_id": approved["review"]["id"],
                "review_version": approved["review"]["version"],
                "status": approved["review"]["status"],
                "ready_for_handover": approved["refactoring_handover"][
                    "ready_for_handover"
                ],
                "content_sha256": approved["review"]["integrity"][
                    "content_sha256"
                ],
            }
            if args.as_json:
                print(json.dumps(payload, indent=2))
            else:
                print(
                    f"APPROVED: {args.output} "
                    f"(sha256={payload['content_sha256'][:12]}...)"
                )
            return 0

        if args.command == "report":
            data = _load_yaml_mapping(args.review_yaml, "Review YAML")
            rep_repo = (
                args.repo
                if args.repo is not None
                else _infer_repo_root_from_review_path(args.review_yaml)
            )
            rep = build_final_report(
                data, repo_root=rep_repo, schema_path=args.schema
            )
            rendered = (
                json.dumps(rep, indent=2) + "\n"
                if args.as_json
                else render_final_report_markdown(rep, orphan=args.orphan)
            )
            if args.output is not None:
                _write_text(args.output, rendered)
            else:
                print(rendered, end="")
            return 0

        if args.command == "preflight":
            data = _load_yaml_mapping(args.review_yaml, "Approved review YAML")
            pre = run_handover_preflight(
                data, repo_root=args.repo, schema_path=args.schema
            )
            rendered = (
                json.dumps(pre, indent=2) + "\n"
                if args.as_json
                else render_preflight_markdown(pre, orphan=args.orphan)
            )
            if args.output is not None:
                _write_text(args.output, rendered)
            else:
                print(rendered, end="")
            return 0 if pre["preflight_passed"] else 1

        if args.command == "verify":
            data = _load_yaml_mapping(args.review_yaml, "Approved review YAML")
            recs = (
                _load_conformance_records_file(args.records)
                if args.records is not None
                else None
            )
            base = (
                _load_yaml_mapping(args.baseline, "Baseline approved YAML")
                if args.baseline is not None
                else None
            )
            updated, rep = verify_implementation_conformance(
                data,
                conformance_records=recs,
                baseline_data=base,
                repo_root=args.repo,
                timestamp=args.timestamp,
                schema_path=args.schema,
            )
            if (
                args.output is not None
                and rep["immutability_verified"]
                and rep["validation_passed"]
                and not rep["errors"]
            ):
                _write_yaml(args.output, updated)
            rendered = (
                json.dumps(rep, indent=2) + "\n"
                if args.as_json
                else render_conformance_markdown(rep, orphan=args.orphan)
            )
            if args.report is not None:
                _write_text(args.report, rendered)
            else:
                print(rendered, end="")
            if rep["status"] == "failed":
                return 1
            if args.strict and rep["status"] != "verified":
                return 1
            return 0

    except (FileNotFoundError, TypeError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
