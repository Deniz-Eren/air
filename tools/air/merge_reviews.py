##
# @file     merge_reviews.py
# @brief    Merge multiple reviewer AIR Review YAML files while preserving IDs
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""CLI tool to merge multiple multi-reviewer AIR YAML files into one."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import argparse
import copy
import json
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
    compute_annotation_sha256,
    compute_decision_sha256,
    compute_raaml_analysis_sha256,
    compute_review_body_sha256,
    compute_walkthrough_sha256,
)
from validate_review import (
    DEFAULT_SCHEMA_PATH,
    _parse_version_tuple,
    compute_content_sha256,
    validate_review_data,
)
from yaml_format import write_yaml


def _unique_id(base_id: str, used: set[str]) -> str:
    if base_id not in used:
        used.add(base_id)
        return base_id
    suffix = 2
    while f"{base_id}-{suffix}" in used:
        suffix += 1
    candidate = f"{base_id}-{suffix}"
    used.add(candidate)
    return candidate


def _merge_comments(
    base: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen_sigs: set[tuple[str, str, str]] = set()
    used_ids: set[str] = set()
    for cmt in [*base, *incoming]:
        sig = (
            cmt["author"]["email"].strip().lower(),
            cmt["created_at"],
            cmt["text"].strip(),
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        entry = copy.deepcopy(cmt)
        entry["id"] = _unique_id(entry["id"], used_ids)
        merged.append(entry)
    return merged


def _merge_decision_approvals(
    base: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen_sigs: set[tuple[str, str, str, str | None, str | None, str]] = set()
    used_ids: set[str] = set()
    for app in [*base, *incoming]:
        sig = (
            app["reviewer"]["email"].strip().lower(),
            app["decided_at"],
            app["disposition"],
            app.get("selected_option_id"),
            app.get("custom_solution"),
            app["status"],
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        entry = copy.deepcopy(app)
        entry["id"] = _unique_id(entry["id"], used_ids)
        merged.append(entry)
    return merged


def _merge_walkthrough_approvals(
    base: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen_sigs: set[tuple[str, str, str, str | None]] = set()
    used_ids: set[str] = set()
    for app in [*base, *incoming]:
        sig = (
            app["reviewer"]["email"].strip().lower(),
            app["decided_at"],
            app["status"],
            app.get("selected_option_id"),
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        entry = copy.deepcopy(app)
        entry["id"] = _unique_id(entry["id"], used_ids)
        merged.append(entry)
    return merged


def _merge_raaml_approvals(
    base: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen_sigs: set[tuple[str, str, str]] = set()
    used_ids: set[str] = set()
    for app in [*base, *incoming]:
        sig = (
            app["reviewer"]["email"].strip().lower(),
            app["decided_at"],
            app["status"],
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        entry = copy.deepcopy(app)
        entry["id"] = _unique_id(entry["id"], used_ids)
        merged.append(entry)
    return merged


def _merge_review_approvals(
    docs: list[dict[str, Any]],
    doc_body_hashes: list[str],
    target_version: str,
    merged_body_hash: str,
) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for doc, body_hash in zip(docs, doc_body_hashes, strict=True):
        if (
            doc["review"].get("status") != "approved"
            or body_hash != merged_body_hash
        ):
            continue
        for app in doc["review"].get("approvals", []):
            if app["approved_version"] != target_version:
                continue
            key = (
                app["reviewer"]["email"].strip().lower(),
                app["approved_version"],
            )
            prev = by_key.get(key)
            if prev is None or app["approved_at"] > prev["approved_at"]:
                by_key[key] = copy.deepcopy(app)
    return list(by_key.values())


def _merge_ordered_strings(lists: list[list[str]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for items in lists:
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
    return out


def _merge_single_decision(
    base_dec: dict[str, Any],
    inc_dec: dict[str, Any],
    *,
    allow_conflicts: bool,
    conflicts: list[str],
    conflicted_decisions: set[str],
) -> None:
    did = base_dec["id"]
    b_hd = base_dec["human_decision"]
    i_hd = inc_dec["human_decision"]

    base_has_approved = any(
        a.get("status") == "approved" for a in b_hd.get("approvals", [])
    )
    inc_has_approved = any(
        a.get("status") == "approved" for a in i_hd.get("approvals", [])
    )
    base_pre_hash = compute_decision_sha256(base_dec)
    inc_pre_hash = compute_decision_sha256(inc_dec)
    base_disp = b_hd["disposition"]
    inc_disp = i_hd["disposition"]
    base_lc_app = base_dec["lifecycle"].get("approval_status")
    inc_lc_app = inc_dec["lifecycle"].get("approval_status")
    base_outcome = (
        base_disp,
        b_hd.get("selected_option_id"),
        (b_hd.get("custom_solution") or "").strip() or None,
    )
    inc_outcome = (
        inc_disp,
        i_hd.get("selected_option_id"),
        (i_hd.get("custom_solution") or "").strip() or None,
    )

    b_hd["comments"] = _merge_comments(
        b_hd.get("comments", []), i_hd.get("comments", [])
    )
    b_hd["approvals"] = _merge_decision_approvals(
        b_hd.get("approvals", []), i_hd.get("approvals", [])
    )
    b_hd["additional_requirements"] = _merge_ordered_strings(
        [
            b_hd.get("additional_requirements", []),
            i_hd.get("additional_requirements", []),
        ]
    )

    if base_dec["lifecycle"].get("review_status") == "superseded":
        return
    if inc_dec["lifecycle"].get("review_status") == "superseded":
        base_dec["lifecycle"] = copy.deepcopy(inc_dec["lifecycle"])
        return

    approved_entries = [
        app for app in b_hd["approvals"] if app["status"] == "approved"
    ]
    rejected_entries = [
        app for app in b_hd["approvals"] if app["status"] == "rejected"
    ]
    deferred_entries = [
        app for app in b_hd["approvals"] if app["status"] == "deferred"
    ]
    already_conflicted = did in conflicted_decisions
    disp_conflict = (
        base_disp != "pending"
        and inc_disp != "pending"
        and base_outcome != inc_outcome
    )
    choices = {
        (
            app["disposition"],
            app.get("selected_option_id"),
            (app.get("custom_solution") or "").strip() or None,
        )
        for app in approved_entries
    }
    has_status_conflict = bool(
        approved_entries
        and (
            rejected_entries
            or deferred_entries
            or base_lc_app in {"rejected", "deferred"}
            or inc_lc_app in {"rejected", "deferred"}
        )
    )

    if not approved_entries and not disp_conflict and not already_conflicted:
        # Prefer non-pending disposition over pending if one reviewer acted
        if base_disp == "pending" and inc_disp != "pending":
            b_hd["disposition"] = inc_disp
            b_hd["selected_option_id"] = i_hd.get("selected_option_id")
            b_hd["custom_solution"] = i_hd.get("custom_solution")
            base_dec["lifecycle"] = copy.deepcopy(inc_dec["lifecycle"])
        return

    content_conflict = False
    if (
        len(choices) == 1
        and not has_status_conflict
        and not disp_conflict
        and not already_conflicted
    ):
        agreed_disp, agreed_opt, agreed_custom = next(iter(choices))
        b_hd["disposition"] = agreed_disp
        b_hd["selected_option_id"] = agreed_opt
        b_hd["custom_solution"] = agreed_custom
        merged_hash = compute_decision_sha256(base_dec)
        if (base_has_approved and merged_hash != base_pre_hash) or (
            inc_has_approved and merged_hash != inc_pre_hash
        ):
            content_conflict = True

    if (
        already_conflicted
        or disp_conflict
        or len(choices) > 1
        or has_status_conflict
        or content_conflict
    ):
        conflicted_decisions.add(did)
        if has_status_conflict:
            conflicts.append(
                f"Decision '{did}' has conflicting approved and "
                "rejected/deferred entries across reviewers."
            )
        if len(choices) > 1:
            conflicts.append(
                f"Decision '{did}' has conflicting approved dispositions "
                f"across reviewers: {sorted(str(c) for c in choices)}."
            )
        elif disp_conflict and not already_conflicted:
            conflicts.append(
                f"Decision '{did}' has conflicting dispositions across "
                f"reviewers: {base_outcome} vs {inc_outcome}."
            )
        if content_conflict:
            conflicts.append(
                f"Decision '{did}' has differing specifications, evidence "
                "hashes, or additional_requirements across approved inputs."
            )
        if allow_conflicts:
            for app in b_hd["approvals"]:
                if app["status"] == "approved":
                    app["status"] = "pending"
                    app["approved_in_version"] = None
                    app.pop("item_sha256", None)
            b_hd["disposition"] = "requires_investigation"
            b_hd["selected_option_id"] = None
            b_hd["custom_solution"] = None
            base_dec["lifecycle"]["review_status"] = "needs_reapproval"
            base_dec["lifecycle"]["approval_status"] = "pending"
            base_dec["lifecycle"]["approved_in_version"] = None
        return

    max_ver = max(
        (app["approved_in_version"] for app in approved_entries),
        key=_parse_version_tuple,
    )
    base_dec["lifecycle"]["review_status"] = "reviewed"
    base_dec["lifecycle"]["approval_status"] = "approved"
    base_dec["lifecycle"]["approved_in_version"] = max_ver


def _merge_walkthroughs(
    base: dict[str, Any],
    inc: dict[str, Any],
    *,
    allow_conflicts: bool,
    conflicts: list[str],
    conflicted_walkthroughs: set[str],
    conflicted_annotations: set[tuple[str, str]],
) -> None:
    base_cws = base.setdefault("code_walkthroughs", [])
    by_id = {cw["id"]: cw for cw in base_cws}
    for inc_cw in inc.get("code_walkthroughs", []):
        cwid = inc_cw["id"]
        if cwid not in by_id:
            copied = copy.deepcopy(inc_cw)
            base_cws.append(copied)
            by_id[cwid] = copied
            continue
        b_cw = by_id[cwid]
        b_cw_has_app = any(
            a.get("status") == "approved" for a in b_cw.get("approvals", [])
        )
        i_cw_has_app = any(
            a.get("status") == "approved" for a in inc_cw.get("approvals", [])
        )
        b_cw_pre_hash = compute_walkthrough_sha256(b_cw)
        i_cw_pre_hash = compute_walkthrough_sha256(inc_cw)

        b_cw["comments"] = _merge_comments(
            b_cw.get("comments", []), inc_cw.get("comments", [])
        )
        b_cw["approvals"] = _merge_walkthrough_approvals(
            b_cw.get("approvals", []), inc_cw.get("approvals", [])
        )

        b_anns_by_id = {
            a["id"]: a for a in b_cw.get("annotations", []) if a.get("id")
        }
        b_anns_by_loc = {
            (a["path"], a["lines"]): a for a in b_cw.get("annotations", [])
        }
        for i_ann in inc_cw.get("annotations", []):
            i_aid = i_ann.get("id")
            loc_key = (i_ann["path"], i_ann["lines"])
            b_ann = (
                b_anns_by_id.get(i_aid) if i_aid else None
            ) or b_anns_by_loc.get(loc_key)
            if b_ann is None:
                copied_ann = copy.deepcopy(i_ann)
                b_cw.setdefault("annotations", []).append(copied_ann)
                if i_aid:
                    b_anns_by_id[i_aid] = copied_ann
                b_anns_by_loc[loc_key] = copied_ann
                continue
            b_ann_has_app = any(
                a.get("status") == "approved"
                for a in b_ann.get("approvals", [])
            )
            i_ann_has_app = any(
                a.get("status") == "approved"
                for a in i_ann.get("approvals", [])
            )
            b_ann_hash = compute_annotation_sha256(b_ann)
            i_ann_hash = compute_annotation_sha256(i_ann)

            b_ann["comments"] = _merge_comments(
                b_ann.get("comments", []), i_ann.get("comments", [])
            )
            b_ann["approvals"] = _merge_walkthrough_approvals(
                b_ann.get("approvals", []), i_ann.get("approvals", [])
            )
            ann_approved = [
                a for a in b_ann["approvals"] if a["status"] == "approved"
            ]
            ann_rejected = [
                a for a in b_ann["approvals"] if a["status"] == "rejected"
            ]
            ann_opts = {a.get("selected_option_id") for a in ann_approved}
            ann_label = (
                b_ann.get("id") or i_aid or f"{b_ann['path']}:{b_ann['lines']}"
            )
            ann_key = (cwid, ann_label)
            ann_already_conf = ann_key in conflicted_annotations
            ann_content_conflict = (b_ann_has_app or i_ann_has_app) and (
                b_ann_hash != i_ann_hash
            )
            if ann_already_conf or (
                ann_approved
                and (ann_rejected or len(ann_opts) > 1 or ann_content_conflict)
            ):
                conflicted_annotations.add(ann_key)
                if not ann_already_conf:
                    conflicts.append(
                        f"Annotation '{ann_label}' in walkthrough '{cwid}' has "
                        "conflicting reviewer approvals, content, or "
                        "rejections."
                    )
                if allow_conflicts:
                    for a in b_ann["approvals"]:
                        if a["status"] == "approved":
                            a["status"] = "pending"
                            a["approved_in_version"] = None
                            a.pop("item_sha256", None)
                    b_ann["approval_status"] = "needs_reapproval"
            elif ann_approved:
                b_ann["approval_status"] = "approved"

        cw_approved = [
            a for a in b_cw["approvals"] if a["status"] == "approved"
        ]
        cw_rejected = [
            a for a in b_cw["approvals"] if a["status"] == "rejected"
        ]
        cw_opts = {a.get("selected_option_id") for a in cw_approved}
        merged_cw_hash = compute_walkthrough_sha256(b_cw)
        cw_content_conflict = (
            b_cw_has_app and merged_cw_hash != b_cw_pre_hash
        ) or (i_cw_has_app and merged_cw_hash != i_cw_pre_hash)
        cw_already_conf = cwid in conflicted_walkthroughs

        b_cw_lc = b_cw.get("lifecycle") or {}
        i_cw_lc = inc_cw.get("lifecycle") or {}
        b_cw_sup = (
            b_cw_lc.get("review_status") == "superseded"
            or b_cw_lc.get("approval_status") == "superseded"
        )
        i_cw_sup = (
            i_cw_lc.get("review_status") == "superseded"
            or i_cw_lc.get("approval_status") == "superseded"
        )
        if b_cw_sup:
            pass
        elif i_cw_sup:
            b_cw["lifecycle"] = copy.deepcopy(inc_cw["lifecycle"])
        elif cw_already_conf or (
            cw_approved
            and (
                cw_rejected
                or b_cw_lc.get("approval_status") == "rejected"
                or i_cw_lc.get("approval_status") == "rejected"
                or len(cw_opts) > 1
                or cw_content_conflict
            )
        ):
            conflicted_walkthroughs.add(cwid)
            if not cw_already_conf:
                opts_str = sorted(str(o) for o in cw_opts)
                conflicts.append(
                    f"Walkthrough '{cwid}' has conflicting reviewer approvals, "
                    f"content, or rejections ({opts_str})."
                )
            if allow_conflicts:
                for a in b_cw["approvals"]:
                    if a["status"] == "approved":
                        a["status"] = "pending"
                        a["approved_in_version"] = None
                        a.pop("item_sha256", None)
                b_cw["lifecycle"] = {
                    "review_status": "needs_reapproval",
                    "approval_status": "pending",
                    "approved_in_version": None,
                }
        elif cw_approved:
            max_ver = max(
                (a["approved_in_version"] for a in cw_approved),
                key=_parse_version_tuple,
            )
            b_cw["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": max_ver,
            }
    if not base_cws:
        base.pop("code_walkthroughs", None)


def _merge_raaml_analyses(
    base: dict[str, Any],
    inc: dict[str, Any],
    *,
    allow_conflicts: bool,
    conflicts: list[str],
    conflicted_raaml: set[str],
) -> None:
    base_ras = base.setdefault("raaml_analyses", [])
    by_id = {ra["id"]: ra for ra in base_ras}
    for inc_ra in inc.get("raaml_analyses", []):
        rid = inc_ra["id"]
        if rid not in by_id:
            copied = copy.deepcopy(inc_ra)
            base_ras.append(copied)
            by_id[rid] = copied
            continue
        b_ra = by_id[rid]
        b_ra_has_app = any(
            a.get("status") == "approved" for a in b_ra.get("approvals", [])
        )
        i_ra_has_app = any(
            a.get("status") == "approved" for a in inc_ra.get("approvals", [])
        )
        b_ra_pre_hash = compute_raaml_analysis_sha256(b_ra)
        i_ra_pre_hash = compute_raaml_analysis_sha256(inc_ra)

        b_sha = b_ra.get("yaml_sha256")
        i_sha = inc_ra.get("yaml_sha256")
        sha_mismatch = (
            b_sha is not None and i_sha is not None and b_sha != i_sha
        )
        ra_identity_conflict = (
            b_ra.get("analysis_type") != inc_ra.get("analysis_type")
            or b_ra.get("yaml_path") != inc_ra.get("yaml_path")
            or b_ra.get("expansion_request_id")
            != inc_ra.get("expansion_request_id")
            or sha_mismatch
        )

        b_ra["comments"] = _merge_comments(
            b_ra.get("comments", []), inc_ra.get("comments", [])
        )
        b_ra["approvals"] = _merge_raaml_approvals(
            b_ra.get("approvals", []), inc_ra.get("approvals", [])
        )

        ra_approved = [
            a for a in b_ra["approvals"] if a["status"] == "approved"
        ]
        ra_rejected = [
            a for a in b_ra["approvals"] if a["status"] == "rejected"
        ]
        ra_needs_reapproval = [
            a for a in b_ra["approvals"] if a["status"] == "needs_reapproval"
        ]
        merged_ra_hash = compute_raaml_analysis_sha256(b_ra)
        ra_content_conflict = (
            b_ra_has_app and merged_ra_hash != b_ra_pre_hash
        ) or (i_ra_has_app and merged_ra_hash != i_ra_pre_hash)
        ra_already_conf = rid in conflicted_raaml

        b_ra_lc = b_ra.get("lifecycle") or {}
        i_ra_lc = inc_ra.get("lifecycle") or {}
        b_ra_sup = (
            b_ra_lc.get("review_status") == "superseded"
            or b_ra_lc.get("approval_status") == "superseded"
        )
        i_ra_sup = (
            i_ra_lc.get("review_status") == "superseded"
            or i_ra_lc.get("approval_status") == "superseded"
        )
        ra_status_conflict = bool(
            ra_approved
            and (
                ra_rejected
                or ra_needs_reapproval
                or b_ra_lc.get("approval_status") == "rejected"
                or i_ra_lc.get("approval_status") == "rejected"
                or b_ra_lc.get("review_status") == "needs_reapproval"
                or i_ra_lc.get("review_status") == "needs_reapproval"
            )
        )

        if b_ra_sup:
            pass
        elif i_ra_sup:
            b_ra["lifecycle"] = copy.deepcopy(inc_ra["lifecycle"])
        elif (
            ra_already_conf
            or ra_identity_conflict
            or ra_status_conflict
            or (ra_approved and ra_content_conflict)
        ):
            conflicted_raaml.add(rid)
            if not ra_already_conf:
                reasons: list[str] = []
                if ra_identity_conflict:
                    reasons.append(
                        "incompatible analysis_type, yaml_path, yaml_sha256, "
                        "or expansion_request_id"
                    )
                if ra_status_conflict:
                    reasons.append(
                        "conflicting approved and rejected/needs_reapproval "
                        "statuses"
                    )
                if ra_approved and ra_content_conflict:
                    reasons.append(
                        "differing RAAML specifications or links across "
                        "approved inputs"
                    )
                detail = "; ".join(reasons) or "incompatible reviewer values"
                conflicts.append(
                    f"RAAML analysis '{rid}' has incompatible values across "
                    f"reviewers: {detail}."
                )
            if allow_conflicts:
                for a in b_ra["approvals"]:
                    if a["status"] == "approved":
                        a["status"] = "pending"
                        a["approved_in_version"] = None
                        a.pop("item_sha256", None)
                b_ra["lifecycle"] = {
                    "review_status": "needs_reapproval",
                    "approval_status": "pending",
                    "approved_in_version": None,
                }
        elif ra_approved:
            max_ver = max(
                (a["approved_in_version"] for a in ra_approved),
                key=_parse_version_tuple,
            )
            b_ra["lifecycle"] = {
                "review_status": "reviewed",
                "approval_status": "approved",
                "approved_in_version": max_ver,
            }
        elif b_ra_lc.get("approval_status", "pending") == "pending" and (
            i_ra_lc.get("approval_status") == "rejected"
            or (
                b_ra_lc.get("review_status", "unreviewed") == "unreviewed"
                and i_ra_lc.get("review_status") == "needs_reapproval"
            )
        ):
            b_ra["lifecycle"] = copy.deepcopy(inc_ra["lifecycle"])
    if not base_ras:
        base.pop("raaml_analyses", None)


def merge_review_documents(
    docs: list[dict[str, Any]],
    *,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    allow_conflicts: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Merge 2+ validated AIR review YAML mappings into one document."""
    if len(docs) < 2:
        raise ValueError("Provide at least two AIR review documents to merge.")

    for idx, doc in enumerate(docs):
        findings = validate_review_data(doc, schema_path)
        errors = [f for f in findings if f.severity == "error"]
        if errors:
            details = "; ".join(f"[{f.code}] {f.message}" for f in errors)
            raise ValueError(
                f"Input document #{idx + 1} failed validation: {details}"
            )

    review_ids = {doc["review"]["id"] for doc in docs}
    if len(review_ids) != 1:
        raise ValueError(
            f"Cannot merge reviews with different review.id values: "
            f"{sorted(review_ids)}."
        )

    ordered = sorted(
        docs,
        key=lambda d: (
            _parse_version_tuple(d["review"]["version"]),
            d["review"]["updated_at"],
        ),
        reverse=True,
    )
    doc_body_hashes = [compute_review_body_sha256(doc) for doc in ordered]
    merged = copy.deepcopy(ordered[0])
    conflicts: list[str] = []
    conflicted_decisions: set[str] = set()
    conflicted_walkthroughs: set[str] = set()
    conflicted_annotations: set[tuple[str, str]] = set()
    conflicted_raaml: set[str] = set()

    dom_by_id = {d["id"]: d for d in merged["domains"]}
    dec_by_id = {d["id"]: d for d in merged["decisions"]}
    unc_ids = {u["id"] for u in merged.get("uncertainty_register", [])}
    exp_ids = {
        r["id"]
        for r in merged["review_evolution"].get("expansion_requests", [])
    }
    ver_by_num = {v["version"]: v for v in merged.get("version_history", [])}

    for inc in ordered[1:]:
        merged["review"]["updated_at"] = max(
            merged["review"]["updated_at"], inc["review"]["updated_at"]
        )
        merged["review"]["created_at"] = min(
            merged["review"]["created_at"], inc["review"]["created_at"]
        )

        for dom in inc["domains"]:
            if dom["id"] not in dom_by_id:
                copied = copy.deepcopy(dom)
                merged["domains"].append(copied)
                dom_by_id[dom["id"]] = copied
            else:
                b_dom = dom_by_id[dom["id"]]
                b_secs = {s["id"] for s in b_dom.get("sections", [])}
                for sec in dom.get("sections", []):
                    if sec["id"] not in b_secs:
                        b_dom.setdefault("sections", []).append(
                            copy.deepcopy(sec)
                        )
                        b_secs.add(sec["id"])

        for dec in inc["decisions"]:
            if dec["id"] not in dec_by_id:
                copied = copy.deepcopy(dec)
                merged["decisions"].append(copied)
                dec_by_id[dec["id"]] = copied
            else:
                _merge_single_decision(
                    dec_by_id[dec["id"]],
                    dec,
                    allow_conflicts=allow_conflicts,
                    conflicts=conflicts,
                    conflicted_decisions=conflicted_decisions,
                )

        for unc in inc.get("uncertainty_register", []):
            if unc["id"] not in unc_ids:
                merged["uncertainty_register"].append(copy.deepcopy(unc))
                unc_ids.add(unc["id"])

        for req in inc["review_evolution"].get("expansion_requests", []):
            if req["id"] not in exp_ids:
                merged["review_evolution"]["expansion_requests"].append(
                    copy.deepcopy(req)
                )
                exp_ids.add(req["id"])

        for ventry in inc.get("version_history", []):
            if ventry["version"] not in ver_by_num:
                ver_by_num[ventry["version"]] = copy.deepcopy(ventry)

        _merge_walkthroughs(
            merged,
            inc,
            allow_conflicts=allow_conflicts,
            conflicts=conflicts,
            conflicted_walkthroughs=conflicted_walkthroughs,
            conflicted_annotations=conflicted_annotations,
        )
        _merge_raaml_analyses(
            merged,
            inc,
            allow_conflicts=allow_conflicts,
            conflicts=conflicts,
            conflicted_raaml=conflicted_raaml,
        )

    merged["version_history"] = sorted(
        ver_by_num.values(),
        key=lambda v: _parse_version_tuple(v["version"]),
    )

    if conflicts and not allow_conflicts:
        return merged, conflicts

    if conflicts:
        if merged["review"]["status"] == "approved":
            merged["review"]["status"] = "in_progress"
        merged["review"]["approvals"] = []
        if isinstance(merged.get("refactoring_handover"), dict):
            merged["refactoring_handover"]["ready_for_handover"] = False
    elif merged["review"]["status"] == "approved":
        merged_body_hash = compute_review_body_sha256(merged)
        kept = _merge_review_approvals(
            ordered,
            doc_body_hashes,
            merged["review"]["version"],
            merged_body_hash,
        )
        if kept:
            merged["review"]["approvals"] = kept
        else:
            merged["review"]["status"] = "in_progress"
            merged["review"]["approvals"] = []
            if isinstance(merged.get("refactoring_handover"), dict):
                merged["refactoring_handover"]["ready_for_handover"] = False
    else:
        merged["review"]["approvals"] = []

    integrity = merged["review"].setdefault(
        "integrity", {"content_sha256": None, "generator_mode": "single_agent"}
    )
    if merged["review"]["status"] in {"frozen", "approved"}:
        integrity["content_sha256"] = compute_content_sha256(merged)
    else:
        integrity["content_sha256"] = None

    post_findings = validate_review_data(merged, schema_path)
    post_errors = [f for f in post_findings if f.severity == "error"]
    if post_errors:
        details = "; ".join(f"[{f.code}] {f.message}" for f in post_errors)
        raise ValueError(f"Merged document failed validation: {details}")

    return merged, conflicts


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 (merged), 1 (conflicts), or 2 (error)."""
    parser = argparse.ArgumentParser(
        description="Merge multiple AIR Review YAML files into one."
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="Two or more AIR Review YAML files to merge.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Destination path for merged AIR Review YAML.",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="JSON Schema path.",
    )
    parser.add_argument(
        "--allow-conflicts",
        action="store_true",
        help="Downgrade conflicting approvals to needs_reapproval and write.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON merge report on stdout.",
    )
    args = parser.parse_args(argv)

    try:
        docs = [
            yaml.safe_load(p.read_text(encoding="utf-8")) for p in args.inputs
        ]
        merged, conflicts = merge_review_documents(
            docs,
            schema_path=args.schema,
            allow_conflicts=args.allow_conflicts,
        )
    except (OSError, yaml.YAMLError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if conflicts and not args.allow_conflicts:
        if args.json:
            print(json.dumps({"merged": False, "conflicts": conflicts}))
        else:
            for msg in conflicts:
                print(f"CONFLICT: {msg}")
        return 1

    write_yaml(args.output, merged)
    if args.json:
        print(
            json.dumps(
                {
                    "merged": True,
                    "output": str(args.output),
                    "conflicts": conflicts,
                }
            )
        )
    else:
        print(f"MERGED: {args.output} ({len(args.inputs)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
