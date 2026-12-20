#!/usr/bin/env python3
##
# @file     evolve_review.py
# @brief    Freeze, export handover packages, diff, and regenerate AIR reviews
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""CLI tool for AIR review freeze, handover packages, and regeneration."""

# need:: COMP_EVOLUTION_0001
# need:: ARC_EVOLUTION_0001
# need:: ICD_EVOLUTION_0001

from __future__ import annotations

import argparse
import copy
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "tools" / "air") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools" / "air"))

from generate_app import TARGET_YAML_DIR, generate_app
from raaml_integration import (
    RAAML_YAML_DIR,
    RaamlBackend,
    RaamlIntegrationError,
    _sanitize_home_path,
    validate_review_raaml_analyses,
)
from validate_review import (
    ACTIVE_EXPANSION_STATUSES,
    DEFAULT_SCHEMA_PATH,
    _parse_version_tuple,
    compute_content_sha256,
    validate_review_data,
)
from yaml_format import dump_yaml, write_yaml

VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+(\.[0-9]+)?$")
ALLOWED_PATCH_KEYS = frozenset(
    {
        "next_version",
        "summary",
        "commit_ref",
        "add_domains",
        "add_sections",
        "add_project_diagrams",
        "add_decisions",
        "modify_decisions",
        "supersede_decisions",
        "add_walkthroughs",
        "modify_walkthroughs",
        "add_raaml_analyses",
        "modify_raaml_analyses",
        "add_uncertainties",
        "update_uncertainties",
        "resolve_expansions",
        "new_issues_discovered",
    }
)
ALLOWED_DECISION_SPEC_KEYS = frozenset(
    {
        "domain",
        "section",
        "title",
        "question",
        "context",
        "why_it_matters",
        "current_implementation",
        "evidence",
        "documented_intention",
        "inferred_rationale",
        "confidence",
        "options",
        "recommendation",
        "consequences",
        "diagrams",
        "architecture_comparison",
        "relationships",
        "artifact_scope",
        "extensions",
    }
)
FORBIDDEN_DECISION_PATCH_KEYS = frozenset(
    {"human_decision", "lifecycle", "introduced_in_version"}
)
ALLOWED_WALKTHROUGH_SPEC_KEYS = frozenset(
    {
        "title",
        "mode",
        "summary",
        "targets",
        "related_decisions",
        "diagrams",
        "annotations",
        "options",
    }
)
FORBIDDEN_WALKTHROUGH_PATCH_KEYS = frozenset(
    {"expansion_request_id", "approvals", "comments", "lifecycle"}
)
ALLOWED_RAAML_SPEC_KEYS = frozenset(
    {
        "title",
        "analysis_type",
        "yaml_path",
        "yaml_sha256",
        "transfer_yaml_paths",
        "summary",
        "unwanted_event",
        "component_name",
        "controls_assessed",
        "targets",
        "related_decisions",
        "element_links",
    }
)
FORBIDDEN_RAAML_PATCH_KEYS = frozenset(
    {"expansion_request_id", "approvals", "comments", "lifecycle"}
)
RAAML_EXPANSION_TYPES = frozenset({"raaml_fta", "raaml_fmea"})
VALID_EXPANSION_STATUSES = frozenset(
    {"pending", "in_progress", "resolved", "deferred", "rejected"}
)
ALLOWED_RESOLVE_EXPANSION_KEYS = frozenset(
    {"id", "status", "agent_response", "type", "kind"}
)


def _utc_now_iso(override: str | None = None) -> str:
    if isinstance(override, str) and override.strip():
        return override.strip()
    return (
        datetime.datetime.now(datetime.UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _format_findings(findings: list[Any]) -> str:
    return "; ".join(f"{f.location} [{f.code}]: {f.message}" for f in findings)


def increment_review_version(version: str) -> str:
    """Increment the minor component of a review version (`1.0` -> `1.1`)."""
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise ValueError(f"Invalid review version format: '{version}'.")
    parts = [int(p) for p in version.split(".")]
    if len(parts) == 2:
        return f"{parts[0]}.{parts[1] + 1}"
    return f"{parts[0]}.{parts[1] + 1}.0"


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


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    write_yaml(path, data)


def _active_expansions(data: dict[str, Any]) -> list[dict[str, Any]]:
    evo = data.get("review_evolution") or {}
    return [
        req
        for req in evo.get("expansion_requests", [])
        if req.get("processing", {}).get("status") in ACTIVE_EXPANSION_STATUSES
    ]


def freeze_review_document(
    data: dict[str, Any],
    *,
    timestamp: str | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Freeze a validated AIR review and seal its content_sha256 digest."""
    pre_findings = validate_review_data(data, schema_path)
    pre_errors = [f for f in pre_findings if f.severity == "error"]
    if pre_errors:
        raise ValueError(
            f"Review YAML failed validation before freeze: "
            f"{_format_findings(pre_errors)}"
        )

    frozen = copy.deepcopy(data)
    commit_ref = frozen.get("project", {}).get("commit_ref")
    if not (isinstance(commit_ref, str) and commit_ref.strip()):
        raise ValueError(
            "project.commit_ref must be non-empty before freezing the review."
        )

    active = _active_expansions(frozen)
    if not active:
        raise ValueError(
            "At least one pending or in_progress expansion request is required "
            "before freezing the review."
        )

    ts = _utc_now_iso(timestamp)
    frozen["review"]["status"] = "frozen"
    frozen["review"]["approvals"] = []
    frozen["review"]["updated_at"] = ts
    frozen["review_evolution"]["status"] = "frozen"
    frozen["review_evolution"]["frozen_at"] = ts

    handover = frozen.get("refactoring_handover")
    if isinstance(handover, dict):
        handover["ready_for_handover"] = False
        handover["approved_at"] = None

    integrity = frozen["review"].setdefault(
        "integrity", {"content_sha256": None, "generator_mode": "single_agent"}
    )
    integrity["content_sha256"] = compute_content_sha256(frozen)

    post_findings = validate_review_data(frozen, schema_path)
    post_errors = [f for f in post_findings if f.severity == "error"]
    if post_errors:
        raise ValueError(
            f"Frozen review failed validation: {_format_findings(post_errors)}"
        )
    return frozen


def build_handover_manifest(
    data: dict[str, Any],
    *,
    yaml_filename: str | None = None,
    target_dir: str = TARGET_YAML_DIR,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Build a self-contained regeneration handover manifest for frozen YAML."""
    findings = validate_review_data(data, schema_path)
    errors = [f for f in findings if f.severity == "error"]
    if errors:
        raise ValueError(
            f"Frozen review failed validation: {_format_findings(errors)}"
        )
    if (
        data["review"]["status"] != "frozen"
        or data["review_evolution"]["status"] != "frozen"
    ):
        raise ValueError(
            "Handover manifest requires review.status == 'frozen' and "
            "review_evolution.status == 'frozen'."
        )

    sha = data["review"].get("integrity", {}).get("content_sha256")
    if not sha:
        raise ValueError(
            "Frozen review requires review.integrity.content_sha256."
        )

    ver = data["review"]["version"]
    fname = yaml_filename or f"air-review-v{ver}-frozen.yaml"
    clean_dir = target_dir.rstrip("/")
    target_yaml_path = f"{clean_dir}/{fname}"
    active = _active_expansions(data)

    pending_entries: list[dict[str, Any]] = []
    has_raaml_expansion = False
    for req in active:
        req_body = req["request"]
        target = req["target"]
        entry: dict[str, Any] = {
            "id": req["id"],
            "type": req["type"],
            "kind": req.get("kind", "expansion"),
            "priority": req["priority"],
            "title": req_body["title"],
            "description": req_body["description"],
            "target": copy.deepcopy(target),
            "requested_actions": list(req.get("requested_actions", [])),
        }
        if req_body.get("drill_down_mode") is not None:
            entry["drill_down_mode"] = req_body["drill_down_mode"]
        if req_body.get("raaml_request") is not None:
            entry["raaml_request"] = copy.deepcopy(req_body["raaml_request"])
        if req["type"] in RAAML_EXPANSION_TYPES:
            has_raaml_expansion = True
            is_fta = req["type"] == "raaml_fta"
            entry["raaml_format"] = "fta-1.0" if is_fta else "fmea-1.0"
            raaml_req = req_body.get("raaml_request") or {}
            subdir = (
                raaml_req.get("subdir") if isinstance(raaml_req, dict) else None
            )
            default_sub = "fta/<topic>" if is_fta else "fmea/<topic>"
            entry["raaml_target_dir"] = (
                f"{RAAML_YAML_DIR}/{subdir}"
                if isinstance(subdir, str) and subdir.strip()
                else f"{RAAML_YAML_DIR}/{default_sub}"
            )
        if req_body.get("required_coverage"):
            entry["required_coverage"] = list(req_body["required_coverage"])
        if req_body.get("expected_outputs"):
            entry["expected_outputs"] = list(req_body["expected_outputs"])
        pending_entries.append(entry)

    next_ver = increment_review_version(ver)
    instructions = [
        f"Validate {target_yaml_path} with scripts/validate_review.py.",
        (
            "Examine every entry in pending_expansions against the target "
            "repository in read-only mode without relying on chat history."
        ),
        (
            "Keep every existing decision ID and human_decision intact; "
            "supersede an ID with superseded_by only if its underlying "
            "meaning changes materially."
        ),
        (
            "For drill_down_code requests, add code_walkthroughs (AIR-CW-*) "
            "linked via expansion_request_id with the requested "
            "drill_down_mode."
        ),
    ]
    if has_raaml_expansion:
        instructions.extend(
            [
                (
                    "For raaml_fta and raaml_fmea requests, use the raaml "
                    "skill (based on OMG RAAML 1.1) to write closed fta-1.0 "
                    "and fmea-1.0 YAML files in clear directories in "
                    "docs/70-validation/raaml/ (for example fta/<event>/ or "
                    "fmea/<component>/) and ensure "
                    "docs/70-validation/raaml/index.md exists."
                ),
                (
                    "Validate every RAAML YAML file and any TransferIn or "
                    "TransferOut subtrees with raaml validate or "
                    "tools/air/raaml_integration.py validate --repo <target> "
                    "without adding custom keys to the closed RAAML YAML."
                ),
                (
                    "Record each analysis in raaml_analyses[] (AIR-RAAML-*) "
                    "with add_raaml_analyses linked via expansion_request_id, "
                    "attach diagram traceability in element_links[], and run "
                    "evolve_review.py regenerate with --repo <target>."
                ),
            ]
        )
    instructions.extend(
        [
            (
                f"Regenerate to v{next_ver} with tools/air/evolve_review.py "
                "regenerate to record the change_report and validate "
                "transitions with --previous."
            ),
            (
                "Regenerate the disposable offline HTML app in build/air/ with "
                "tools/air/generate_app.py for continued human review."
            ),
        ]
    )

    return {
        "handover_type": "air_review_evolution",
        "review_id": data["review"]["id"],
        "review_version": ver,
        "suggested_next_version": next_ver,
        "schema_version": data["schema_version"],
        "skill_version": data["skill_version"],
        "project_name": data["project"]["name"],
        "repository_path": data["project"]["repository_path"],
        "commit_ref": data["project"]["commit_ref"],
        "status": data["review"]["status"],
        "frozen_at": data["review_evolution"].get("frozen_at"),
        "content_sha256": sha,
        "target_yaml_path": target_yaml_path,
        "pending_expansion_ids": [req["id"] for req in active],
        "pending_expansions": pending_entries,
        "regeneration_instructions": instructions,
    }


def export_handover_package(
    frozen_yaml: Path,
    *,
    output_dir: Path,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    manifest_format: str = "yaml",
    target_dir: str = TARGET_YAML_DIR,
) -> tuple[Path, Path, dict[str, Any]]:
    """Validate frozen YAML and emit sealed YAML plus handover manifest."""
    data = _load_yaml_mapping(frozen_yaml, "Frozen review YAML")
    raw_rev = data.get("review")
    ver = (
        raw_rev.get("version", "1.0")
        if isinstance(raw_rev, dict) and isinstance(raw_rev.get("version"), str)
        else "1.0"
    )
    yaml_name = f"air-review-v{ver}-frozen.yaml"
    manifest = build_handover_manifest(
        data,
        yaml_filename=yaml_name,
        target_dir=target_dir,
        schema_path=schema_path,
    )

    out_dir = output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frozen_dest = out_dir / yaml_name
    if frozen_yaml.resolve() != frozen_dest:
        _write_yaml(frozen_dest, data)

    ext = "json" if manifest_format == "json" else "yaml"
    manifest_dest = out_dir / f"air-review-v{ver}-handover-manifest.{ext}"
    if manifest_format == "json":
        manifest_dest.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
    else:
        _write_yaml(manifest_dest, manifest)

    return frozen_dest, manifest_dest, manifest


def _decision_spec_snapshot(dec: dict[str, Any]) -> dict[str, Any]:
    return {
        k: v for k, v in dec.items() if k not in {"human_decision", "lifecycle"}
    }


def _raaml_spec_snapshot(ra: dict[str, Any]) -> dict[str, Any]:
    return {
        k: v
        for k, v in ra.items()
        if k not in {"approvals", "comments", "lifecycle"}
    }


def _collect_diagrams(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for diag in data.get("project", {}).get("diagrams", []):
        out[diag["id"]] = diag
    for dec in data.get("decisions", []):
        for diag in dec.get("diagrams", []):
            out[diag["id"]] = diag
    for cw in data.get("code_walkthroughs", []):
        for diag in cw.get("diagrams", []):
            out[diag["id"]] = diag
    return out


def _evidence_key(
    owner_id: str, path: str, lines: str | None, symbol: str | None
) -> str:
    loc = f"{path}:{lines}" if lines else path
    if symbol:
        return f"{owner_id}:{loc} ({symbol})"
    return f"{owner_id}:{loc}"


def _collect_evidence_keys(data: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    for dec in data.get("decisions", []):
        did = dec["id"]
        for ev in dec.get("evidence", []):
            key = _evidence_key(
                did, ev["path"], ev.get("lines"), ev.get("symbol")
            )
            if key not in seen:
                seen.add(key)
                keys.append(key)
    for cw in data.get("code_walkthroughs", []):
        cwid = cw["id"]
        for target in cw.get("targets", []):
            key = _evidence_key(
                cwid, target["path"], target.get("lines"), target.get("symbol")
            )
            if key not in seen:
                seen.add(key)
                keys.append(key)
    for ra in data.get("raaml_analyses", []):
        rid = ra["id"]
        ykey = _evidence_key(rid, ra["yaml_path"], None, None)
        if ykey not in seen:
            seen.add(ykey)
            keys.append(ykey)
        for tpath in ra.get("transfer_yaml_paths", []):
            tkey = _evidence_key(rid, tpath, None, None)
            if tkey not in seen:
                seen.add(tkey)
                keys.append(tkey)
        for target in ra.get("targets", []):
            key = _evidence_key(
                rid, target["path"], target.get("lines"), target.get("symbol")
            )
            if key not in seen:
                seen.add(key)
                keys.append(key)
        for elink in ra.get("element_links", []):
            ct = elink.get("code_target")
            if elink.get("target_kind") == "component" and isinstance(ct, dict):
                ckey = _evidence_key(
                    rid, ct["path"], ct.get("lines"), ct.get("symbol")
                )
                if ckey not in seen:
                    seen.add(ckey)
                    keys.append(ckey)
    return keys


def _has_human_input(dec: dict[str, Any]) -> bool:
    hd = dec["human_decision"]
    return bool(
        hd.get("disposition") != "pending"
        or hd.get("selected_option_id") is not None
        or hd.get("custom_solution") is not None
        or hd.get("additional_requirements")
        or hd.get("approvals")
        or hd.get("comments")
    )


def _walkthrough_has_human_input(cw: dict[str, Any]) -> bool:
    if cw.get("approvals") or cw.get("comments"):
        return True
    return any(
        ann.get("approvals") or ann.get("comments")
        for ann in cw.get("annotations", [])
    )


def _raaml_has_human_input(ra: dict[str, Any]) -> bool:
    return bool(ra.get("approvals") or ra.get("comments"))


def _annotation_label(cwid: str, ann: dict[str, Any]) -> str:
    aid = ann.get("id")
    if isinstance(aid, str) and aid.strip():
        return aid
    return f"{ann['path']}:{ann['lines']}"


def _validate_issues_list(issues: Any, label: str) -> list[str]:
    if issues is None:
        return []
    if not isinstance(issues, list) or not all(
        isinstance(item, str) for item in issues
    ):
        raise TypeError(f"{label} must be a list of strings.")
    return issues


def compute_change_report(
    previous: dict[str, Any],
    current: dict[str, Any],
    *,
    extra_issues: list[str] | None = None,
) -> dict[str, list[str]]:
    """Compute a complete 10-field AIR regeneration change_report."""
    if not isinstance(previous, dict) or not isinstance(current, dict):
        raise TypeError("Review documents must be YAML mappings.")
    validated_issues = _validate_issues_list(extra_issues, "extra_issues")
    try:
        return _compute_change_report_impl(
            previous, current, extra_issues=validated_issues
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(
            f"Incomplete review YAML while computing change report: {exc}"
        ) from exc


def _compute_change_report_impl(
    previous: dict[str, Any],
    current: dict[str, Any],
    *,
    extra_issues: list[str] | None = None,
) -> dict[str, list[str]]:
    prev_decs = {d["id"]: d for d in previous.get("decisions", [])}
    curr_decs = {d["id"]: d for d in current.get("decisions", [])}

    questions_added: list[str] = [
        d["id"]
        for d in current.get("decisions", [])
        if d["id"] not in prev_decs
    ]
    questions_removed: list[str] = [
        d["id"]
        for d in previous.get("decisions", [])
        if d["id"] not in curr_decs
    ]
    questions_superseded: list[str] = []
    questions_modified: list[str] = []
    answers_preserved: list[str] = []
    decisions_requiring_reapproval: list[str] = []

    for prev_dec in previous.get("decisions", []):
        did = prev_dec["id"]
        if did not in curr_decs:
            continue
        curr_dec = curr_decs[did]
        prev_lc = prev_dec["lifecycle"]
        curr_lc = curr_dec["lifecycle"]

        was_sup = prev_lc.get("review_status") == "superseded"
        now_sup = curr_lc.get("review_status") == "superseded"
        if not was_sup and now_sup:
            questions_superseded.append(did)
        elif _decision_spec_snapshot(prev_dec) != _decision_spec_snapshot(
            curr_dec
        ):
            questions_modified.append(did)

        if (
            prev_lc.get("approval_status") == "approved"
            and curr_lc.get("review_status") == "needs_reapproval"
        ):
            decisions_requiring_reapproval.append(did)

        if _has_human_input(prev_dec):
            prev_hd = prev_dec["human_decision"]
            curr_hd = curr_dec["human_decision"]
            core_same = all(
                curr_hd.get(k) == prev_hd.get(k)
                for k in (
                    "disposition",
                    "selected_option_id",
                    "custom_solution",
                    "additional_requirements",
                    "comments",
                )
            )
            if core_same and (
                curr_hd.get("approvals") == prev_hd.get("approvals")
                or did in decisions_requiring_reapproval
            ):
                answers_preserved.append(did)

    curr_cws = {cw["id"]: cw for cw in current.get("code_walkthroughs", [])}
    for prev_cw in previous.get("code_walkthroughs", []):
        cwid = prev_cw["id"]
        if cwid not in curr_cws:
            continue
        curr_cw = curr_cws[cwid]
        prev_cw_lc = prev_cw.get("lifecycle") or {}
        curr_cw_lc = curr_cw.get("lifecycle") or {}
        if (
            prev_cw_lc.get("approval_status") == "approved"
            and curr_cw_lc.get("review_status") == "needs_reapproval"
            and cwid not in decisions_requiring_reapproval
        ):
            decisions_requiring_reapproval.append(cwid)

        curr_anns_by_id = {
            a["id"]: a for a in curr_cw.get("annotations", []) if a.get("id")
        }
        curr_anns_by_loc = {
            (a["path"], a["lines"]): a for a in curr_cw.get("annotations", [])
        }
        anns_preserved = True
        for prev_ann in prev_cw.get("annotations", []):
            prev_aid = prev_ann.get("id")
            curr_ann = (
                curr_anns_by_id.get(prev_aid) if prev_aid else None
            ) or curr_anns_by_loc.get((prev_ann["path"], prev_ann["lines"]))
            label = _annotation_label(cwid, prev_ann)
            prev_ann_has_input = bool(
                prev_ann.get("approvals") or prev_ann.get("comments")
            )
            if curr_ann is None:
                if prev_ann_has_input:
                    anns_preserved = False
                continue
            if (
                prev_ann.get("approval_status") == "approved"
                and curr_ann.get("approval_status") == "needs_reapproval"
                and label not in decisions_requiring_reapproval
            ):
                decisions_requiring_reapproval.append(label)
            if prev_ann_has_input:
                ann_comments_ok = (curr_ann.get("comments") or []) == (
                    prev_ann.get("comments") or []
                )
                ann_reapproved = (
                    cwid in decisions_requiring_reapproval
                    or label in decisions_requiring_reapproval
                )
                ann_approvals_ok = (
                    (curr_ann.get("approvals") or [])
                    == (prev_ann.get("approvals") or [])
                ) or ann_reapproved
                if not (ann_comments_ok and ann_approvals_ok):
                    anns_preserved = False

        if _walkthrough_has_human_input(prev_cw):
            cw_comments_ok = (curr_cw.get("comments") or []) == (
                prev_cw.get("comments") or []
            )
            cw_approvals_ok = (
                (curr_cw.get("approvals") or [])
                == (prev_cw.get("approvals") or [])
            ) or (cwid in decisions_requiring_reapproval)
            if cw_comments_ok and cw_approvals_ok and anns_preserved:
                answers_preserved.append(cwid)

    prev_raaml = {ra["id"]: ra for ra in previous.get("raaml_analyses", [])}
    curr_raaml = {ra["id"]: ra for ra in current.get("raaml_analyses", [])}
    for prev_ra in previous.get("raaml_analyses", []):
        rid = prev_ra["id"]
        if rid not in curr_raaml:
            continue
        curr_ra = curr_raaml[rid]
        prev_ra_lc = prev_ra.get("lifecycle") or {}
        curr_ra_lc = curr_ra.get("lifecycle") or {}
        if (
            prev_ra_lc.get("approval_status") == "approved"
            and curr_ra_lc.get("review_status") == "needs_reapproval"
            and rid not in decisions_requiring_reapproval
        ):
            decisions_requiring_reapproval.append(rid)

        if _raaml_has_human_input(prev_ra):
            ra_comments_ok = (curr_ra.get("comments") or []) == (
                prev_ra.get("comments") or []
            )
            ra_approvals_ok = (
                (curr_ra.get("approvals") or [])
                == (prev_ra.get("approvals") or [])
            ) or (rid in decisions_requiring_reapproval)
            if ra_comments_ok and ra_approvals_ok:
                answers_preserved.append(rid)

    prev_diags = _collect_diagrams(previous)
    curr_diags = _collect_diagrams(current)
    diagrams_changed = [
        gid
        for gid, diag in curr_diags.items()
        if gid not in prev_diags or prev_diags[gid] != diag
    ]
    for curr_ra in current.get("raaml_analyses", []):
        rid = curr_ra["id"]
        if (
            rid not in prev_raaml
            or _raaml_spec_snapshot(prev_raaml[rid])
            != _raaml_spec_snapshot(curr_ra)
        ) and rid not in diagrams_changed:
            diagrams_changed.append(rid)

    prev_ev_set = set(_collect_evidence_keys(previous))
    evidence_added = [
        key for key in _collect_evidence_keys(current) if key not in prev_ev_set
    ]

    outstanding_expansion_requests = [
        req["id"] for req in _active_expansions(current)
    ]

    prev_unc_ids = {u["id"] for u in previous.get("uncertainty_register", [])}
    new_issues_discovered: list[str] = [
        u["id"]
        for u in current.get("uncertainty_register", [])
        if u["id"] not in prev_unc_ids
    ]
    for issue in extra_issues or []:
        text = str(issue).strip()
        if text and text not in new_issues_discovered:
            new_issues_discovered.append(text)

    return {
        "questions_added": questions_added,
        "questions_modified": questions_modified,
        "questions_superseded": questions_superseded,
        "questions_removed": questions_removed,
        "diagrams_changed": diagrams_changed,
        "evidence_added": evidence_added,
        "answers_preserved": answers_preserved,
        "decisions_requiring_reapproval": decisions_requiring_reapproval,
        "outstanding_expansion_requests": outstanding_expansion_requests,
        "new_issues_discovered": new_issues_discovered,
    }


def _downgrade_approvals_list(approvals: list[dict[str, Any]]) -> None:
    for app in approvals:
        if app.get("status") == "approved":
            app["status"] = "pending"
            app["approved_in_version"] = None
            app.pop("item_sha256", None)


def _stamp_new_decision_versions(dec: dict[str, Any], next_ver: str) -> None:
    did = dec.get("id", "<unknown>")
    hd = dec.get("human_decision")
    if isinstance(hd, dict):
        if hd.get("disposition", "pending") != "pending":
            raise ValueError(
                f"New decision '{did}' must start with disposition 'pending'; "
                "regeneration cannot fabricate human decisions."
            )
        if hd.get("selected_option_id") is not None:
            raise ValueError(
                f"New decision '{did}' cannot pre-fill selected_option_id."
            )
        if hd.get("custom_solution") is not None:
            raise ValueError(
                f"New decision '{did}' cannot pre-fill custom_solution."
            )
        if hd.get("additional_requirements"):
            raise ValueError(
                f"New decision '{did}' cannot pre-fill additional_requirements."
            )
        if hd.get("approvals"):
            raise ValueError(
                f"New decision '{did}' cannot contain pre-filled approvals."
            )
        if hd.get("comments"):
            raise ValueError(
                f"New decision '{did}' cannot contain pre-filled comments."
            )
    raw_lc = dec.get("lifecycle")
    if raw_lc is None:
        lc: dict[str, Any] = {}
        dec["lifecycle"] = lc
    elif not isinstance(raw_lc, dict):
        raise TypeError("Decision 'lifecycle' must be a mapping.")
    else:
        lc = raw_lc
    if lc.get("approval_status", "pending") != "pending":
        raise ValueError(
            f"New decision '{did}' must start with approval_status 'pending'."
        )
    if lc.get("approved_in_version") is not None:
        raise ValueError(
            f"New decision '{did}' cannot set approved_in_version."
        )
    lc.setdefault("review_status", "unreviewed")
    lc.setdefault("approval_status", "pending")
    lc.setdefault("approved_in_version", None)
    lc["introduced_in_version"] = next_ver
    lc["last_modified_in_version"] = next_ver


def _validate_new_annotation_unapproved(cwid: str, ann: dict[str, Any]) -> None:
    if ann.get("approval_status", "pending") != "pending":
        raise ValueError(
            f"New annotation in walkthrough '{cwid}' must start with "
            "approval_status 'pending'."
        )
    if ann.get("approvals"):
        raise ValueError(
            f"New annotation in walkthrough '{cwid}' cannot contain "
            "pre-filled approvals."
        )
    if ann.get("comments"):
        raise ValueError(
            f"New annotation in walkthrough '{cwid}' cannot contain "
            "pre-filled comments."
        )


def _validate_walkthrough_annotations_patch(
    cwid: str,
    existing_anns: list[dict[str, Any]],
    incoming_anns: list[Any],
) -> None:
    """Validate 1-to-1 annotation preservation and block fabricated entries."""
    unmatched_by_id: dict[str, dict[str, Any]] = {}
    unmatched_no_id_by_loc: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for ann in existing_anns:
        if not isinstance(ann, dict):
            continue
        aid = ann.get("id")
        if isinstance(aid, str) and aid:
            unmatched_by_id[aid] = ann
        else:
            loc = (ann.get("path"), ann.get("lines"))
            unmatched_no_id_by_loc.setdefault(loc, []).append(ann)

    def _same_human_fields(
        prev_ann: dict[str, Any], curr_ann: dict[str, Any]
    ) -> bool:
        return (
            curr_ann.get("approval_status", "pending")
            == prev_ann.get("approval_status", "pending")
            and (curr_ann.get("approvals") or [])
            == (prev_ann.get("approvals") or [])
            and (curr_ann.get("comments") or [])
            == (prev_ann.get("comments") or [])
        )

    matched_incoming: set[int] = set()
    for i, ann in enumerate(incoming_anns):
        if not isinstance(ann, dict):
            continue
        aid = ann.get("id")
        if isinstance(aid, str) and aid in unmatched_by_id:
            prev_ann = unmatched_by_id.pop(aid)
            if not _same_human_fields(prev_ann, ann):
                raise ValueError(
                    f"Annotation '{aid}' in walkthrough '{cwid}' cannot alter "
                    "existing approvals, comments, or approval_status."
                )
            matched_incoming.add(i)

    for i, ann in enumerate(incoming_anns):
        if i in matched_incoming or not isinstance(ann, dict):
            continue
        aid = ann.get("id")
        if not (isinstance(aid, str) and aid):
            loc = (ann.get("path"), ann.get("lines"))
            pool = unmatched_no_id_by_loc.get(loc) or []
            match_idx = next(
                (
                    idx
                    for idx, prev_ann in enumerate(pool)
                    if _same_human_fields(prev_ann, ann)
                ),
                None,
            )
            if match_idx is not None:
                pool.pop(match_idx)
                matched_incoming.add(i)
                continue
        _validate_new_annotation_unapproved(cwid, ann)


def _validate_new_walkthrough_unapproved(cw: dict[str, Any]) -> None:
    cwid = cw.get("id", "<unknown>")
    if cw.get("approvals"):
        raise ValueError(
            f"New walkthrough '{cwid}' cannot contain pre-filled approvals."
        )
    if cw.get("comments"):
        raise ValueError(
            f"New walkthrough '{cwid}' cannot contain pre-filled comments."
        )
    cw_lc = cw.get("lifecycle")
    if isinstance(cw_lc, dict):
        if cw_lc.get("approval_status", "pending") != "pending":
            raise ValueError(
                f"New walkthrough '{cwid}' must start with approval_status "
                "'pending'."
            )
        if cw_lc.get("approved_in_version") is not None:
            raise ValueError(
                f"New walkthrough '{cwid}' cannot set approved_in_version."
            )
    for ann in cw.get("annotations") or []:
        if isinstance(ann, dict):
            _validate_new_annotation_unapproved(cwid, ann)


def _validate_new_raaml_unapproved(ra: dict[str, Any]) -> None:
    rid = ra.get("id", "<unknown>")
    if ra.get("approvals"):
        raise ValueError(
            f"New RAAML analysis '{rid}' cannot contain pre-filled approvals."
        )
    if ra.get("comments"):
        raise ValueError(
            f"New RAAML analysis '{rid}' cannot contain pre-filled comments."
        )
    ra_lc = ra.get("lifecycle")
    if ra_lc is not None and not isinstance(ra_lc, dict):
        raise TypeError(
            f"New RAAML analysis '{rid}' lifecycle must be a mapping."
        )
    if isinstance(ra_lc, dict):
        if ra_lc.get("review_status", "unreviewed") != "unreviewed":
            raise ValueError(
                f"New RAAML analysis '{rid}' must start with review_status "
                "'unreviewed'."
            )
        if ra_lc.get("approval_status", "pending") != "pending":
            raise ValueError(
                f"New RAAML analysis '{rid}' must start with approval_status "
                "'pending'."
            )
        if ra_lc.get("approved_in_version") is not None:
            raise ValueError(
                f"New RAAML analysis '{rid}' cannot set approved_in_version."
            )


def regenerate_review_document(
    previous: dict[str, Any],
    patch: dict[str, Any],
    *,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    timestamp: str | None = None,
    repo: Path | None = None,
    raaml_bin: Path | str | None = None,
    raaml_backend: RaamlBackend | None = None,
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Apply an answer-preserving evolution patch and compute change_report."""
    if not isinstance(patch, dict):
        raise TypeError("Evolution patch must be a YAML mapping.")
    unknown_keys = sorted(set(patch.keys()) - ALLOWED_PATCH_KEYS)
    if unknown_keys:
        raise ValueError(
            f"Unknown evolution patch keys: {', '.join(unknown_keys)}."
        )

    prev_findings = validate_review_data(previous, schema_path)
    prev_errors = [f for f in prev_findings if f.severity == "error"]
    if prev_errors:
        raise ValueError(
            f"Previous review YAML failed validation: "
            f"{_format_findings(prev_errors)}"
        )

    prev_ver = previous["review"]["version"]
    raw_next_ver = patch.get("next_version")
    next_ver = (
        str(raw_next_ver).strip()
        if raw_next_ver is not None
        else increment_review_version(prev_ver)
    )
    if not VERSION_RE.fullmatch(next_ver):
        raise ValueError(f"Invalid next_version '{next_ver}'.")
    if _parse_version_tuple(next_ver) <= _parse_version_tuple(prev_ver):
        raise ValueError(
            f"next_version '{next_ver}' must be greater than '{prev_ver}'."
        )

    ts = _utc_now_iso(timestamp)
    reg = copy.deepcopy(previous)

    if patch.get("commit_ref") is not None:
        reg["project"]["commit_ref"] = patch["commit_ref"]

    # 1. Add domains and sections
    dom_by_id = {d["id"]: d for d in reg["domains"]}
    for new_dom in patch.get("add_domains") or []:
        if not isinstance(new_dom, dict) or not isinstance(
            new_dom.get("id"), str
        ):
            raise TypeError("Each add_domains entry must be a domain mapping.")
        if new_dom["id"] in dom_by_id:
            raise ValueError(f"Domain '{new_dom['id']}' already exists.")
        copied_dom = copy.deepcopy(new_dom)
        reg["domains"].append(copied_dom)
        dom_by_id[copied_dom["id"]] = copied_dom

    for sec_spec in patch.get("add_sections") or []:
        if not isinstance(sec_spec, dict):
            raise TypeError("Each add_sections entry must be a mapping.")
        dom_id = sec_spec.get("domain")
        sec = sec_spec.get("section")
        if dom_id not in dom_by_id or not isinstance(sec, dict):
            raise ValueError(
                f"add_sections references unknown domain '{dom_id}' or invalid "
                "section."
            )
        existing_secs = {s["id"] for s in dom_by_id[dom_id].get("sections", [])}
        if sec.get("id") in existing_secs:
            raise ValueError(
                f"Section '{sec.get('id')}' already exists in '{dom_id}'."
            )
        dom_by_id[dom_id].setdefault("sections", []).append(copy.deepcopy(sec))

    # 2. Add project-level diagrams
    if patch.get("add_project_diagrams"):
        proj_diags = reg["project"].setdefault("diagrams", [])
        for diag in patch["add_project_diagrams"]:
            proj_diags.append(copy.deepcopy(diag))

    # 3. Add new decisions
    dec_by_id = {d["id"]: d for d in reg["decisions"]}
    for new_dec in patch.get("add_decisions") or []:
        if not isinstance(new_dec, dict) or not isinstance(
            new_dec.get("id"), str
        ):
            raise TypeError(
                "Each add_decisions entry must be a decision mapping."
            )
        did = new_dec["id"]
        if did in dec_by_id:
            raise ValueError(f"Decision '{did}' already exists.")
        copied_dec = copy.deepcopy(new_dec)
        _stamp_new_decision_versions(copied_dec, next_ver)
        reg["decisions"].append(copied_dec)
        dec_by_id[did] = copied_dec

    # 4. Modify existing decisions (answer-preserving)
    for mod in patch.get("modify_decisions") or []:
        if not isinstance(mod, dict) or not isinstance(mod.get("id"), str):
            raise TypeError(
                "Each modify_decisions entry must be a mapping with 'id'."
            )
        did = mod["id"]
        if did not in dec_by_id:
            raise ValueError(
                f"modify_decisions references unknown decision '{did}'."
            )
        bad_forbidden = sorted(set(mod.keys()) & FORBIDDEN_DECISION_PATCH_KEYS)
        if bad_forbidden:
            raise ValueError(
                f"modify_decisions for '{did}' cannot alter protected fields: "
                f"{', '.join(bad_forbidden)}."
            )
        allowed_mod_keys = ALLOWED_DECISION_SPEC_KEYS | {
            "id",
            "require_reapproval",
            "append_evidence",
            "append_diagrams",
            "append_options",
        }
        bad_unknown = sorted(set(mod.keys()) - allowed_mod_keys)
        if bad_unknown:
            raise ValueError(
                f"Unknown keys in modify_decisions for '{did}': "
                f"{', '.join(bad_unknown)}."
            )

        target_dec = dec_by_id[did]
        if target_dec["lifecycle"]["review_status"] == "superseded":
            raise ValueError(
                f"Cannot modify already superseded decision '{did}'."
            )

        for key in ALLOWED_DECISION_SPEC_KEYS:
            if key in mod:
                target_dec[key] = copy.deepcopy(mod[key])
        if mod.get("append_evidence"):
            target_dec.setdefault("evidence", []).extend(
                copy.deepcopy(mod["append_evidence"])
            )
        if mod.get("append_diagrams"):
            target_dec.setdefault("diagrams", []).extend(
                copy.deepcopy(mod["append_diagrams"])
            )
        if mod.get("append_options"):
            target_dec.setdefault("options", []).extend(
                copy.deepcopy(mod["append_options"])
            )

        target_dec["lifecycle"]["last_modified_in_version"] = next_ver
        if (
            mod.get("require_reapproval")
            and target_dec["lifecycle"]["approval_status"] == "approved"
        ):
            target_dec["lifecycle"]["review_status"] = "needs_reapproval"
            target_dec["lifecycle"]["approval_status"] = "pending"
            target_dec["lifecycle"]["approved_in_version"] = None
            _downgrade_approvals_list(
                target_dec["human_decision"].get("approvals", [])
            )

    # 5. Supersede decisions whose meaning changed materially
    for sup in patch.get("supersede_decisions") or []:
        if not isinstance(sup, dict):
            raise TypeError("Each supersede_decisions entry must be a mapping.")
        old_id = sup.get("old_id")
        new_dec = sup.get("new_decision")
        if not isinstance(old_id, str) or old_id not in dec_by_id:
            raise ValueError(
                f"supersede_decisions references unknown old_id '{old_id}'."
            )
        if not isinstance(new_dec, dict) or not isinstance(
            new_dec.get("id"), str
        ):
            raise TypeError(
                f"supersede_decisions for '{old_id}' requires new_decision."
            )
        new_id = new_dec["id"]
        if new_id == old_id or new_id in dec_by_id:
            raise ValueError(
                f"Replacement decision ID '{new_id}' must be new and unique."
            )
        old_dec = dec_by_id[old_id]
        if old_dec["lifecycle"]["review_status"] == "superseded":
            raise ValueError(f"Decision '{old_id}' is already superseded.")

        copied_new = copy.deepcopy(new_dec)
        _stamp_new_decision_versions(copied_new, next_ver)
        reg["decisions"].append(copied_new)
        dec_by_id[new_id] = copied_new

        old_dec["lifecycle"]["review_status"] = "superseded"
        old_dec["lifecycle"]["approval_status"] = "superseded"
        old_dec["lifecycle"]["approved_in_version"] = None
        old_dec["lifecycle"]["superseded_by"] = new_id
        old_dec["lifecycle"]["last_modified_in_version"] = next_ver

    # 6. Add and modify code_walkthroughs
    if patch.get("add_walkthroughs") or patch.get("modify_walkthroughs"):
        cws = reg.setdefault("code_walkthroughs", [])
        cw_by_id = {cw["id"]: cw for cw in cws}
        for new_cw in patch.get("add_walkthroughs") or []:
            if not isinstance(new_cw, dict) or not isinstance(
                new_cw.get("id"), str
            ):
                raise TypeError(
                    "Each add_walkthroughs entry must be a walkthrough mapping."
                )
            cwid = new_cw["id"]
            if cwid in cw_by_id:
                raise ValueError(f"Code walkthrough '{cwid}' already exists.")
            copied_cw = copy.deepcopy(new_cw)
            _validate_new_walkthrough_unapproved(copied_cw)
            cws.append(copied_cw)
            cw_by_id[cwid] = copied_cw

        for mod_cw in patch.get("modify_walkthroughs") or []:
            if not isinstance(mod_cw, dict) or not isinstance(
                mod_cw.get("id"), str
            ):
                raise TypeError(
                    "Each modify_walkthroughs item must be a mapping with 'id'."
                )
            cwid = mod_cw["id"]
            if cwid not in cw_by_id:
                raise ValueError(
                    f"modify_walkthroughs references unknown '{cwid}'."
                )
            bad_cw = sorted(
                set(mod_cw.keys()) & FORBIDDEN_WALKTHROUGH_PATCH_KEYS
            )
            if bad_cw:
                raise ValueError(
                    f"modify_walkthroughs for '{cwid}' cannot alter protected "
                    f"fields: {', '.join(bad_cw)}."
                )
            allowed_cw_keys = ALLOWED_WALKTHROUGH_SPEC_KEYS | {
                "id",
                "require_reapproval",
                "append_annotations",
                "append_diagrams",
                "append_options",
            }
            bad_cw_unk = sorted(set(mod_cw.keys()) - allowed_cw_keys)
            if bad_cw_unk:
                raise ValueError(
                    f"Unknown keys in modify_walkthroughs for '{cwid}': "
                    f"{', '.join(bad_cw_unk)}."
                )
            target_cw = cw_by_id[cwid]
            cw_lc = target_cw.get("lifecycle")
            if isinstance(cw_lc, dict) and (
                cw_lc.get("review_status") == "superseded"
                or cw_lc.get("approval_status") == "superseded"
            ):
                raise ValueError(
                    f"Cannot modify already superseded walkthrough '{cwid}'."
                )
            if "annotations" in mod_cw and isinstance(
                mod_cw["annotations"], list
            ):
                _validate_walkthrough_annotations_patch(
                    cwid,
                    target_cw.get("annotations", []),
                    mod_cw["annotations"],
                )
            for key in ALLOWED_WALKTHROUGH_SPEC_KEYS:
                if key in mod_cw:
                    target_cw[key] = copy.deepcopy(mod_cw[key])
            if mod_cw.get("append_annotations"):
                for ann in mod_cw["append_annotations"]:
                    if isinstance(ann, dict):
                        _validate_new_annotation_unapproved(cwid, ann)
                target_cw.setdefault("annotations", []).extend(
                    copy.deepcopy(mod_cw["append_annotations"])
                )
            if mod_cw.get("append_diagrams"):
                target_cw.setdefault("diagrams", []).extend(
                    copy.deepcopy(mod_cw["append_diagrams"])
                )
            if mod_cw.get("append_options"):
                target_cw.setdefault("options", []).extend(
                    copy.deepcopy(mod_cw["append_options"])
                )
            cw_lc = target_cw.get("lifecycle")
            if mod_cw.get("require_reapproval"):
                if (
                    isinstance(cw_lc, dict)
                    and cw_lc.get("approval_status") == "approved"
                ):
                    cw_lc["review_status"] = "needs_reapproval"
                    cw_lc["approval_status"] = "pending"
                    cw_lc["approved_in_version"] = None
                    _downgrade_approvals_list(target_cw.get("approvals", []))
                for ann in target_cw.get("annotations", []):
                    if (
                        isinstance(ann, dict)
                        and ann.get("approval_status") == "approved"
                    ):
                        ann["approval_status"] = "needs_reapproval"
                        _downgrade_approvals_list(ann.get("approvals", []))

    # 6b. Add and modify raaml_analyses
    raw_add_raaml = patch.get("add_raaml_analyses")
    raw_mod_raaml = patch.get("modify_raaml_analyses")
    if raw_add_raaml is not None and not isinstance(raw_add_raaml, list):
        raise TypeError("add_raaml_analyses must be a list.")
    if raw_mod_raaml is not None and not isinstance(raw_mod_raaml, list):
        raise TypeError("modify_raaml_analyses must be a list.")
    if raw_add_raaml or raw_mod_raaml:
        ras = reg.setdefault("raaml_analyses", [])
        ra_by_id = {ra["id"]: ra for ra in ras}
        for new_ra in raw_add_raaml or []:
            if not isinstance(new_ra, dict) or not isinstance(
                new_ra.get("id"), str
            ):
                raise TypeError(
                    "Each add_raaml_analyses entry must be a RAAML analysis "
                    "mapping."
                )
            rid = new_ra["id"]
            if rid in ra_by_id:
                raise ValueError(f"RAAML analysis '{rid}' already exists.")
            copied_ra = copy.deepcopy(new_ra)
            _validate_new_raaml_unapproved(copied_ra)
            ras.append(copied_ra)
            ra_by_id[rid] = copied_ra

        append_raaml_fields = (
            ("append_targets", "targets"),
            ("append_related_decisions", "related_decisions"),
            ("append_element_links", "element_links"),
            ("append_controls_assessed", "controls_assessed"),
            ("append_transfer_yaml_paths", "transfer_yaml_paths"),
        )
        allowed_ra_keys = ALLOWED_RAAML_SPEC_KEYS | {
            "id",
            "require_reapproval",
            *(k for k, _ in append_raaml_fields),
        }
        for mod_ra in raw_mod_raaml or []:
            if not isinstance(mod_ra, dict) or not isinstance(
                mod_ra.get("id"), str
            ):
                raise TypeError(
                    "Each modify_raaml_analyses item must be a mapping with "
                    "'id'."
                )
            rid = mod_ra["id"]
            if rid not in ra_by_id:
                raise ValueError(
                    f"modify_raaml_analyses references unknown '{rid}'."
                )
            bad_ra = sorted(set(mod_ra.keys()) & FORBIDDEN_RAAML_PATCH_KEYS)
            if bad_ra:
                raise ValueError(
                    f"modify_raaml_analyses for '{rid}' cannot alter "
                    f"protected fields: {', '.join(bad_ra)}."
                )
            bad_ra_unk = sorted(set(mod_ra.keys()) - allowed_ra_keys)
            if bad_ra_unk:
                raise ValueError(
                    f"Unknown keys in modify_raaml_analyses for '{rid}': "
                    f"{', '.join(bad_ra_unk)}."
                )
            target_ra = ra_by_id[rid]
            ra_lc = target_ra.get("lifecycle")
            if isinstance(ra_lc, dict) and (
                ra_lc.get("review_status") == "superseded"
                or ra_lc.get("approval_status") == "superseded"
            ):
                raise ValueError(
                    f"Cannot modify already superseded RAAML analysis '{rid}'."
                )
            for key in ALLOWED_RAAML_SPEC_KEYS:
                if key in mod_ra:
                    target_ra[key] = copy.deepcopy(mod_ra[key])
            for patch_key, target_key in append_raaml_fields:
                if patch_key in mod_ra and mod_ra[patch_key] is not None:
                    if not isinstance(mod_ra[patch_key], list):
                        raise TypeError(
                            f"{patch_key} for '{rid}' must be a list."
                        )
                    target_ra.setdefault(target_key, []).extend(
                        copy.deepcopy(mod_ra[patch_key])
                    )
            if (
                mod_ra.get("require_reapproval")
                and isinstance(ra_lc, dict)
                and ra_lc.get("approval_status") == "approved"
            ):
                ra_lc["review_status"] = "needs_reapproval"
                ra_lc["approval_status"] = "pending"
                ra_lc["approved_in_version"] = None
                _downgrade_approvals_list(target_ra.get("approvals", []))

    # 7. Uncertainties
    unc_by_id = {u["id"]: u for u in reg.get("uncertainty_register", [])}
    for new_unc in patch.get("add_uncertainties") or []:
        if not isinstance(new_unc, dict) or not isinstance(
            new_unc.get("id"), str
        ):
            raise TypeError(
                "Each add_uncertainties entry must be a mapping with 'id'."
            )
        uid = new_unc["id"]
        if uid in unc_by_id:
            raise ValueError(f"Uncertainty '{uid}' already exists.")
        copied_unc = copy.deepcopy(new_unc)
        reg.setdefault("uncertainty_register", []).append(copied_unc)
        unc_by_id[uid] = copied_unc

    for upd_unc in patch.get("update_uncertainties") or []:
        if not isinstance(upd_unc, dict) or not isinstance(
            upd_unc.get("id"), str
        ):
            raise TypeError(
                "Each update_uncertainties entry must be a mapping with 'id'."
            )
        uid = upd_unc["id"]
        if uid not in unc_by_id:
            raise ValueError(
                f"update_uncertainties references unknown '{uid}'."
            )
        for key, val in upd_unc.items():
            if key != "id":
                unc_by_id[uid][key] = copy.deepcopy(val)

    # 8. Resolve expansion requests
    exp_by_id = {
        req["id"]: req
        for req in reg["review_evolution"].get("expansion_requests", [])
    }
    resolved_ids: list[str] = []
    for res in patch.get("resolve_expansions") or []:
        if not isinstance(res, dict) or not isinstance(res.get("id"), str):
            raise TypeError(
                "Each resolve_expansions entry must be a mapping with 'id'."
            )
        bad_res_keys = sorted(set(res.keys()) - ALLOWED_RESOLVE_EXPANSION_KEYS)
        if bad_res_keys:
            raise ValueError(
                f"Unknown keys in resolve_expansions for '{res['id']}': "
                f"{', '.join(bad_res_keys)}."
            )
        eid = res["id"]
        if eid not in exp_by_id:
            raise ValueError(
                f"resolve_expansions references unknown request '{eid}'."
            )
        status = res.get("status", "resolved")
        if status not in VALID_EXPANSION_STATUSES:
            raise ValueError(
                f"Invalid expansion processing status '{status}' for '{eid}'."
            )
        req_entry = exp_by_id[eid]
        if "type" in res:
            req_entry["type"] = res["type"]
        if "kind" in res:
            req_entry["kind"] = res["kind"]
        proc = req_entry["processing"]
        proc["status"] = status
        if "agent_response" in res:
            proc["agent_response"] = res["agent_response"]
        if status == "resolved":
            proc["resolved_in_version"] = next_ver
            resolved_ids.append(eid)
        else:
            proc["resolved_in_version"] = None

    # 9. Update review and evolution lifecycle state
    remaining_active = _active_expansions(reg)
    reg["review"]["version"] = next_ver
    reg["review"]["updated_at"] = ts
    reg["review"]["approvals"] = []
    if remaining_active:
        reg["review"]["status"] = "expansion_requested"
        reg["review_evolution"]["status"] = "expansion_requested"
    else:
        reg["review"]["status"] = "in_progress"
        reg["review_evolution"]["status"] = "completed"
    reg["review_evolution"]["evolution_version"] = next_ver
    reg["review_evolution"]["frozen_at"] = None

    integrity = reg["review"].setdefault(
        "integrity", {"content_sha256": None, "generator_mode": "single_agent"}
    )
    integrity["content_sha256"] = None

    handover = reg.get("refactoring_handover")
    if isinstance(handover, dict):
        handover["ready_for_handover"] = False
        handover["approved_at"] = None

    # 10. Compute change_report and append version_history
    extra_issues = _validate_issues_list(
        patch.get("new_issues_discovered"), "new_issues_discovered"
    )
    change_report = compute_change_report(
        previous, reg, extra_issues=extra_issues
    )
    summary = patch.get("summary")
    if not (isinstance(summary, str) and summary.strip()):
        if resolved_ids:
            summary = (
                f"Regenerated review v{next_ver} resolving "
                f"{', '.join(resolved_ids)}."
            )
        else:
            summary = f"Regenerated review from v{prev_ver} to v{next_ver}."

    reg.setdefault("version_history", []).append(
        {
            "version": next_ver,
            "timestamp": ts,
            "summary": summary.strip(),
            "change_report": change_report,
        }
    )

    # 11. Strict schema, semantic, repo, RAAML, and transition validation
    findings = validate_review_data(
        reg, schema_path, previous_data=previous, repo=repo
    )
    errors = [f for f in findings if f.severity == "error"]
    if errors:
        raise ValueError(
            f"Regenerated review failed validation: {_format_findings(errors)}"
        )

    if repo is not None and reg.get("raaml_analyses"):
        try:
            validate_review_raaml_analyses(
                reg,
                repo,
                backend=raaml_backend,
                raaml_bin=raaml_bin,
            )
        except RaamlIntegrationError as exc:
            raise ValueError(
                f"Connected RAAML validation failed: "
                f"{_sanitize_home_path(str(exc))}"
            ) from exc

    return reg, change_report


def _cmd_freeze(args: argparse.Namespace) -> int:
    data = _load_yaml_mapping(args.review_yaml, "Review YAML")
    frozen = freeze_review_document(
        data, timestamp=args.timestamp, schema_path=args.schema
    )
    ver = frozen["review"]["version"]
    out_path = (
        args.output
        if args.output is not None
        else args.review_yaml.parent / f"air-review-v{ver}-frozen.yaml"
    )
    _write_yaml(out_path, frozen)

    manifest = build_handover_manifest(
        frozen,
        yaml_filename=out_path.name,
        target_dir=args.target_dir,
        schema_path=args.schema,
    )
    if args.manifest is not None:
        if args.manifest.suffix.lower() == ".json":
            args.manifest.parent.mkdir(parents=True, exist_ok=True)
            args.manifest.write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
            )
        else:
            _write_yaml(args.manifest, manifest)

    if args.as_json:
        print(
            json.dumps(
                {
                    "status": "frozen",
                    "output": str(out_path),
                    "manifest": str(args.manifest) if args.manifest else None,
                    "content_sha256": manifest["content_sha256"],
                    "pending_expansion_ids": manifest["pending_expansion_ids"],
                },
                indent=2,
            )
        )
    else:
        print(f"FROZEN: {out_path}")
        print(f"SHA-256: {manifest['content_sha256']}")
        print(
            "Pending expansions: "
            + ", ".join(manifest["pending_expansion_ids"])
        )
    return 0


def _cmd_handover(args: argparse.Namespace) -> int:
    out_dir = (
        args.output_dir
        if args.output_dir is not None
        else args.frozen_yaml.parent
    )
    frozen_dest, manifest_dest, manifest = export_handover_package(
        args.frozen_yaml,
        output_dir=out_dir,
        schema_path=args.schema,
        manifest_format=args.format,
        target_dir=args.target_dir,
    )
    if args.as_json:
        print(
            json.dumps(
                {
                    "frozen_yaml": str(frozen_dest),
                    "manifest_path": str(manifest_dest),
                    "manifest": manifest,
                },
                indent=2,
            )
        )
    else:
        print(f"HANDOVER YAML: {frozen_dest}")
        print(f"HANDOVER MANIFEST: {manifest_dest}")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    prev = _load_yaml_mapping(args.previous_yaml, "Previous review YAML")
    curr = _load_yaml_mapping(args.current_yaml, "Current review YAML")
    report = compute_change_report(prev, curr, extra_issues=args.issue)
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(dump_yaml(report), end="")
    return 0


def _cmd_regenerate(args: argparse.Namespace) -> int:
    prev = _load_yaml_mapping(args.previous_yaml, "Previous review YAML")
    patch = _load_yaml_mapping(args.patch_yaml, "Evolution patch YAML")
    if args.next_version:
        patch["next_version"] = args.next_version
    if args.summary:
        patch["summary"] = args.summary

    reg, report = regenerate_review_document(
        prev,
        patch,
        schema_path=args.schema,
        timestamp=args.timestamp,
        repo=args.repo,
        raaml_bin=args.raaml_bin,
    )
    next_ver = reg["review"]["version"]
    out_path = (
        args.output
        if args.output is not None
        else args.previous_yaml.parent / f"air-review-v{next_ver}.yaml"
    )
    _write_yaml(out_path, reg)

    app_index: Path | None = None
    if args.generate_app:
        app_index = generate_app(
            out_path,
            repo=args.repo,
            output_dir=args.app_output,
        )

    if args.as_json:
        print(
            json.dumps(
                {
                    "status": "regenerated",
                    "previous_version": prev["review"]["version"],
                    "version": next_ver,
                    "output": str(out_path),
                    "app_index": str(app_index) if app_index else None,
                    "change_report": report,
                },
                indent=2,
            )
        )
    else:
        print(
            f"REGENERATED: {out_path} "
            f"(v{prev['review']['version']} -> v{next_ver})"
        )
        if app_index is not None:
            print(f"APP: {app_index}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for evolve_review.py."""
    parser = argparse.ArgumentParser(
        description=(
            "Freeze AIR reviews, export handover packages, compute change "
            "reports, and run answer-preserving regeneration."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_freeze = sub.add_parser(
        "freeze",
        help="Freeze a review, seal SHA-256, and emit an optional manifest.",
    )
    p_freeze.add_argument("review_yaml", type=Path, help="Input review YAML.")
    p_freeze.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output frozen YAML (default: air-review-v<ver>-frozen.yaml).",
    )
    p_freeze.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional output path for the handover manifest (.yaml or .json).",
    )
    p_freeze.add_argument(
        "--target-dir",
        default=TARGET_YAML_DIR,
        help="Target validation YAML directory for manifest paths.",
    )
    p_freeze.add_argument(
        "--timestamp",
        default=None,
        help="Optional UTC ISO-8601 timestamp override.",
    )
    p_freeze.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="JSON Schema path.",
    )
    p_freeze.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON summary on stdout.",
    )

    p_handover = sub.add_parser(
        "handover",
        help="Validate frozen YAML and export a handover package.",
    )
    p_handover.add_argument(
        "frozen_yaml", type=Path, help="Frozen AIR Review YAML."
    )
    p_handover.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for handover package files (default: input directory).",
    )
    p_handover.add_argument(
        "--format",
        choices=("yaml", "json"),
        default="yaml",
        help="Manifest serialization format (default: yaml).",
    )
    p_handover.add_argument(
        "--target-dir",
        default=TARGET_YAML_DIR,
        help="Target validation YAML directory for manifest paths.",
    )
    p_handover.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="JSON Schema path.",
    )
    p_handover.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON summary on stdout.",
    )

    p_diff = sub.add_parser(
        "diff",
        help="Compute a 10-field regeneration change_report between versions.",
    )
    p_diff.add_argument(
        "previous_yaml", type=Path, help="Previous AIR Review YAML."
    )
    p_diff.add_argument(
        "current_yaml", type=Path, help="Regenerated AIR Review YAML."
    )
    p_diff.add_argument(
        "--issue",
        action="append",
        default=[],
        help="Extra issue note to include in new_issues_discovered.",
    )
    p_diff.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON change report on stdout.",
    )

    p_reg = sub.add_parser(
        "regenerate",
        help="Apply an answer-preserving evolution patch and validate.",
    )
    p_reg.add_argument(
        "previous_yaml", type=Path, help="Previous (or frozen) AIR Review YAML."
    )
    p_reg.add_argument(
        "patch_yaml", type=Path, help="Structured evolution patch YAML."
    )
    p_reg.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output YAML path (default: air-review-v<next>.yaml).",
    )
    p_reg.add_argument(
        "--next-version",
        default=None,
        help="Override target review.version (default: minor increment).",
    )
    p_reg.add_argument(
        "--summary",
        default=None,
        help="Override version_history summary text.",
    )
    p_reg.add_argument(
        "--timestamp",
        default=None,
        help="Optional UTC ISO-8601 timestamp override.",
    )
    p_reg.add_argument(
        "--generate-app",
        action="store_true",
        help="Also regenerate the disposable HTML review app in build/air/.",
    )
    p_reg.add_argument(
        "--repo",
        type=Path,
        default=None,
        help=(
            "Target repository root for evidence and RAAML validation and "
            "--generate-app."
        ),
    )
    p_reg.add_argument(
        "--raaml-bin",
        type=Path,
        default=None,
        help="Optional path to the raaml executable for RAAML validation.",
    )
    p_reg.add_argument(
        "--app-output",
        type=Path,
        default=None,
        help="Output directory override for --generate-app.",
    )
    p_reg.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="JSON Schema path.",
    )
    p_reg.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON summary on stdout.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 (ok) or 1 (validation/usage error)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            return _cmd_freeze(args)
        if args.command == "handover":
            return _cmd_handover(args)
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "regenerate":
            return _cmd_regenerate(args)
    except (FileNotFoundError, OSError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
