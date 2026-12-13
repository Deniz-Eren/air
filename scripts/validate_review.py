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
import hashlib
import json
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


@dataclass(frozen=True)
class ValidationFinding:
    """Single validation finding with location, code, and message."""

    location: str
    code: str
    message: str


def _parse_version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def compute_content_sha256(review_data: dict[str, Any]) -> str:
    """Compute canonical SHA-256 digest ignoring `review.integrity` hash."""
    clone = json.loads(json.dumps(review_data, sort_keys=True))
    review_block = clone.get("review")
    if isinstance(review_block, dict):
        integrity = review_block.get("integrity")
        if isinstance(integrity, dict):
            integrity["content_sha256"] = None
    encoded = json.dumps(clone, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _validate_json_schema(
    data: Any, schema_path: Path
) -> list[ValidationFinding]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    findings: list[ValidationFinding] = []

    try:
        import jsonschema_rs

        validator = jsonschema_rs.Draft202012Validator(schema)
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

        validator = jsonschema.Draft202012Validator(schema)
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


def _check_domains(
    data: dict[str, Any], findings: list[ValidationFinding]
) -> tuple[dict[str, set[str]], set[str]]:
    domain_sections: dict[str, set[str]] = {}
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

        if not dom.get("applicable", True) and not dom.get(
            "not_applicable_reason"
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
    return domain_sections, kc_ids


def _check_decisions(
    data: dict[str, Any],
    domain_sections: dict[str, set[str]],
    findings: list[ValidationFinding],
) -> dict[str, dict[str, Any]]:
    decisions_by_id: dict[str, dict[str, Any]] = {}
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
        elif sec_id not in domain_sections[dom_id]:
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

        curr_opt = dec["current_implementation"].get("option_id")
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

        if dec["confidence"] in {"verified", "documented"} and not dec.get(
            "evidence"
        ):
            findings.append(
                ValidationFinding(
                    f"{loc}.evidence",
                    "missing_evidence",
                    (
                        f"Decision '{did}' has confidence '{dec['confidence']}'"
                        " but provides no evidence records."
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

        _check_human_decision(dec, loc, opt_ids, findings)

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
        if is_sup and not sup_by:
            findings.append(
                ValidationFinding(
                    f"{loc}.lifecycle.superseded_by",
                    "missing_successor",
                    f"Superseded decision '{did}' must specify superseded_by.",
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

    return decisions_by_id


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
        if curr_opt is not None and sel != curr_opt:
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

    if disp == "change_to_option" and not sel:
        findings.append(
            ValidationFinding(
                f"{loc}.human_decision.selected_option_id",
                "missing_selected_option",
                (
                    f"Decision '{did}' has disposition 'change_to_option' "
                    "without selected_option_id."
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

    if disp == "pending" and approval == "approved":
        findings.append(
            ValidationFinding(
                f"{loc}.lifecycle.approval_status",
                "unanswered_approved",
                (
                    f"Decision '{did}' cannot be approved while disposition "
                    "is 'pending'."
                ),
            )
        )

    if approval == "approved" and disp not in APPROVABLE_DISPOSITIONS:
        findings.append(
            ValidationFinding(
                f"{loc}.lifecycle.approval_status",
                "invalid_approval_disposition",
                (
                    f"Decision '{did}' cannot be approved with disposition "
                    f"'{disp}'."
                ),
            )
        )


def _check_uncertainties_and_evolution(
    data: dict[str, Any],
    domain_sections: dict[str, set[str]],
    decisions_by_id: dict[str, dict[str, Any]],
    findings: list[ValidationFinding],
) -> None:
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

    evo = data["review_evolution"]
    exp_ids: set[str] = set()
    active_expansions = 0
    for idx, req in enumerate(evo.get("expansion_requests", [])):
        eid = req["id"]
        loc = f"review_evolution.expansion_requests[{idx}]"
        if eid in exp_ids:
            findings.append(
                ValidationFinding(
                    loc,
                    "duplicate_expansion_id",
                    f"Duplicate expansion request ID '{eid}'.",
                )
            )
        exp_ids.add(eid)

        if req["processing"]["status"] in ACTIVE_EXPANSION_STATUSES:
            active_expansions += 1

        target = req["target"]
        t_dom = target.get("domain")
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
        if t_q is not None and t_q not in decisions_by_id:
            findings.append(
                ValidationFinding(
                    f"{loc}.target.question_id",
                    "unknown_decision_ref",
                    f"Expansion '{eid}' targets unknown question '{t_q}'.",
                )
            )

    rev_status = data["review"]["status"]
    evo_status = evo["status"]
    if rev_status == "frozen":
        if evo_status != "frozen":
            findings.append(
                ValidationFinding(
                    "review_evolution.status",
                    "freeze_state_mismatch",
                    "Frozen review requires review_evolution.status == "
                    "'frozen'.",
                )
            )
        if active_expansions == 0:
            findings.append(
                ValidationFinding(
                    "review_evolution.expansion_requests",
                    "frozen_without_expansion",
                    "Frozen review requires at least one pending or "
                    "in_progress expansion request.",
                )
            )

    handover = data.get("refactoring_handover", {})
    ready = bool(handover.get("ready_for_handover", False))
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
        if not decisions_by_id:
            findings.append(
                ValidationFinding(
                    "decisions",
                    "empty_approved_review",
                    "Approved or handover-ready review must contain decisions.",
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

    if rev_status == "approved":
        approval = data["review"].get("approval") or {}
        app_ver = approval.get("approved_version")
        if app_ver != data["review"]["version"]:
            findings.append(
                ValidationFinding(
                    "review.approval.approved_version",
                    "approved_version_mismatch",
                    (
                        f"Approved version '{app_ver}' must match current "
                        f"review version '{data['review']['version']}'."
                    ),
                )
            )

    imp = data.get("implementation_verification", {})
    for idx, rec in enumerate(imp.get("conformance_records", [])):
        ref_id = rec["decision_id"]
        if ref_id not in decisions_by_id:
            findings.append(
                ValidationFinding(
                    f"implementation_verification.conformance_records[{idx}]",
                    "unknown_decision_ref",
                    f"Conformance record references unknown decision "
                    f"'{ref_id}'.",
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
    prev_tuple: tuple[int, ...] | None = None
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


def validate_transition(
    previous: dict[str, Any], current: dict[str, Any]
) -> list[ValidationFinding]:
    """Validate version increment, ID stability, and answer preservation."""
    findings: list[ValidationFinding] = []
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
        if prev_hd["disposition"] == "pending":
            continue

        curr_hd = curr_decisions[did]["human_decision"]
        preserved_keys = (
            "disposition",
            "selected_option_id",
            "custom_solution",
            "free_text",
            "additional_requirements",
        )
        for key in preserved_keys:
            if curr_hd.get(key) != prev_hd.get(key):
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

    return findings


def validate_review_data(
    data: Any,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    *,
    previous_data: dict[str, Any] | None = None,
    strict_completion: bool = False,
) -> list[ValidationFinding]:
    """Run JSON Schema, semantic, and optional transition checks."""
    findings = _validate_json_schema(data, schema_path)
    if findings or not isinstance(data, dict):
        return findings

    domain_sections, _ = _check_domains(data, findings)
    decisions_by_id = _check_decisions(data, domain_sections, findings)
    _check_uncertainties_and_evolution(
        data, domain_sections, decisions_by_id, findings
    )
    _check_integrity_and_history(data, findings)

    if strict_completion:
        for did, dec in decisions_by_id.items():
            disp = dec["human_decision"]["disposition"]
            if disp in {"pending", "requires_investigation"}:
                findings.append(
                    ValidationFinding(
                        f"decisions.{did}.human_decision.disposition",
                        "incomplete_decision",
                        f"Decision '{did}' is still '{disp}'.",
                    )
                )

    if previous_data is not None:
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
        "--strict-completion",
        action="store_true",
        help="Fail if any decision is pending or requires_investigation.",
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
        )
    except (OSError, yaml.YAMLError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        payload = {
            "valid": len(findings) == 0,
            "file": str(args.review_yaml),
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"{f.location}: [{f.code}] {f.message}")
        if not findings:
            print(f"VALID: {args.review_yaml}")

    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
