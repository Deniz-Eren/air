##
# @file     verify_approvals.py
# @brief    AIR target-repo approval signing gate and stale invalidation tool
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Verify signed AIR approvals and block or fix stale approved items."""

# need:: COMP_EVOLUTION_0001

from __future__ import annotations

import argparse
import copy
import dataclasses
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
    compute_annotation_sha256,
    compute_decision_sha256,
    compute_raaml_analysis_sha256,
    compute_raaml_yaml_fingerprint,
    compute_review_body_sha256,
    compute_source_fingerprint,
    compute_walkthrough_sha256,
    inspect_raaml_yaml_tree,
    read_git_blob,
    read_raaml_disk_text,
    stamp_review_hashes,
)
from validate_review import (
    DEFAULT_SCHEMA_PATH,
    compute_content_sha256,
    validate_review_data,
)
from yaml_format import write_yaml

DEFAULT_AIR_DIR = "docs/70-validation/air"
DEFAULT_RAAML_DIR = RAAML_YAML_DIR
EMAIL_ANGLE_RE = re.compile(r"<([^<>\s]+@[^<>\s]+)>")
EMAIL_PLAIN_RE = re.compile(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")
SHA256_HEX_RE = re.compile(r"^[a-f0-9]{64}$")
HANDOVER_MANIFEST_REQUIRED_KEYS = frozenset(
    {
        "handover_type",
        "review_id",
        "review_version",
        "schema_version",
        "content_sha256",
        "target_yaml_path",
        "pending_expansions",
    }
)
HANDOVER_MANIFEST_ALLOWED_KEYS = HANDOVER_MANIFEST_REQUIRED_KEYS | frozenset(
    {
        "suggested_next_version",
        "skill_version",
        "project_name",
        "repository_path",
        "commit_ref",
        "status",
        "frozen_at",
        "pending_expansion_ids",
        "regeneration_instructions",
    }
)


def _is_valid_handover_manifest_doc(doc: Any) -> bool:
    if not isinstance(doc, dict):
        return False
    if doc.get("handover_type") != "air_review_evolution":
        return False
    keys = set(doc.keys())
    if not HANDOVER_MANIFEST_REQUIRED_KEYS.issubset(keys):
        return False
    if not keys.issubset(HANDOVER_MANIFEST_ALLOWED_KEYS):
        return False
    for key in (
        "review_id",
        "review_version",
        "schema_version",
        "target_yaml_path",
    ):
        val = doc.get(key)
        if not (isinstance(val, str) and val.strip()):
            return False
    sha = doc.get("content_sha256")
    if not (isinstance(sha, str) and SHA256_HEX_RE.fullmatch(sha)):
        return False
    pending = doc.get("pending_expansions")
    return isinstance(pending, list) and all(
        isinstance(item, dict) for item in pending
    )


def _is_handover_manifest(
    rel: str, doc: dict[str, Any], head_doc: dict[str, Any] | None
) -> bool:
    if not rel.endswith(("-handover-manifest.yaml", "-handover-manifest.yml")):
        return False
    if not _is_valid_handover_manifest_doc(doc):
        return False
    return head_doc is None or _is_valid_handover_manifest_doc(head_doc)


@dataclasses.dataclass(frozen=True)
class NewApproval:
    """One newly added approved record in an AIR YAML file."""

    file_path: str
    item_id: str
    approval_id: str
    reviewer_name: str
    reviewer_email: str


@dataclasses.dataclass(frozen=True)
class StaleApproval:
    """One approved AIR item invalidated by YAML or source-code edits."""

    file_path: str
    item_kind: str
    item_id: str
    reason: str


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _has_head(repo_root: Path) -> bool:
    return _git(repo_root, "rev-parse", "--verify", "HEAD").returncode == 0


def _list_air_yaml_paths(
    repo_root: Path, air_dir: str, *, staged: bool
) -> list[str]:
    found: set[str] = set()
    if staged:
        proc = _git(repo_root, "ls-files", "--", air_dir)
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.endswith((".yaml", ".yml")):
                found.add(line)
        return sorted(found)

    dir_path = repo_root / air_dir
    if dir_path.is_dir():
        for ext in ("*.yaml", "*.yml"):
            for path in dir_path.rglob(ext):
                found.add(str(path.relative_to(repo_root)).replace("\\", "/"))
    return sorted(found)


def _parse_yaml_text(
    text: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    if text is None:
        return None, None
    if not text.strip():
        return None, "YAML file is empty"
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, f"YAML syntax error: {exc}"
    if not isinstance(data, dict):
        return None, "YAML root must be a mapping"
    return data, None


def _load_yaml_text(text: str | None) -> dict[str, Any] | None:
    data, _ = _parse_yaml_text(text)
    return data


def _annotation_key(cwid: str, ann: dict[str, Any]) -> str:
    aid = ann.get("id")
    if isinstance(aid, str) and aid.strip():
        return aid
    return f"{cwid}:{ann.get('path')}:{ann.get('lines')}"


def _actor_fields(actor: Any) -> tuple[str, str] | None:
    if not isinstance(actor, dict):
        return None
    name = actor.get("name")
    email = actor.get("email")
    if not isinstance(name, str) or not isinstance(email, str):
        return None
    return name, email


def _extract_approved_map(
    data: dict[str, Any] | None, file_path: str
) -> dict[tuple[Any, ...], NewApproval]:
    out: dict[tuple[Any, ...], NewApproval] = {}
    if not isinstance(data, dict):
        return out

    rev = data.get("review")
    if not isinstance(rev, dict):
        return out
    review_id = rev.get("id", "")
    proj = data.get("project")
    commit_ref = proj.get("commit_ref") if isinstance(proj, dict) else None
    if rev.get("status") == "approved" and isinstance(
        rev.get("approvals"), list
    ):
        review_body_hash = compute_review_body_sha256(data)
        for app in rev["approvals"]:
            if not isinstance(app, dict):
                continue
            actor = _actor_fields(app.get("reviewer"))
            if actor is None:
                continue
            name, raw_email = actor
            email = raw_email.strip().lower()
            app_at = app.get("approved_at")
            app_ver = app.get("approved_version")
            if not isinstance(app_at, str) or not isinstance(app_ver, str):
                continue
            key: tuple[Any, ...] = (
                "review",
                review_id,
                email,
                app_at,
                app_ver,
                commit_ref,
                app.get("approval_note"),
                review_body_hash,
            )
            out[key] = NewApproval(
                file_path=file_path,
                item_id="review",
                approval_id=f"review:{app_ver}",
                reviewer_name=name,
                reviewer_email=raw_email,
            )

    decs = data.get("decisions")
    if isinstance(decs, list):
        for dec in decs:
            if not isinstance(dec, dict):
                continue
            lc = dec.get("lifecycle")
            hd = dec.get("human_decision")
            if (
                not isinstance(lc, dict)
                or lc.get("approval_status") != "approved"
                or not isinstance(hd, dict)
            ):
                continue
            did = dec.get("id")
            apps = hd.get("approvals")
            if not isinstance(did, str) or not isinstance(apps, list):
                continue
            dec_hash = compute_decision_sha256(dec)
            for app in apps:
                if not isinstance(app, dict) or app.get("status") != "approved":
                    continue
                actor = _actor_fields(app.get("reviewer"))
                if actor is None:
                    continue
                name, raw_email = actor
                email = raw_email.strip().lower()
                raw_custom = app.get("custom_solution")
                norm_custom = (
                    raw_custom.strip()
                    if isinstance(raw_custom, str) and raw_custom.strip()
                    else None
                )
                key = (
                    "decision",
                    review_id,
                    did,
                    email,
                    app.get("decided_at"),
                    app.get("disposition"),
                    app.get("selected_option_id"),
                    norm_custom,
                    app.get("approved_in_version"),
                    app.get("item_sha256"),
                    dec_hash,
                )
                out[key] = NewApproval(
                    file_path=file_path,
                    item_id=did,
                    approval_id=str(app.get("id", "")),
                    reviewer_name=name,
                    reviewer_email=raw_email,
                )

    cws = data.get("code_walkthroughs")
    if isinstance(cws, list):
        for cw in cws:
            if not isinstance(cw, dict):
                continue
            cwid = cw.get("id")
            if not isinstance(cwid, str):
                continue
            cw_lc = cw.get("lifecycle")
            if (
                isinstance(cw_lc, dict)
                and cw_lc.get("approval_status") == "approved"
                and isinstance(cw.get("approvals"), list)
            ):
                cw_hash = compute_walkthrough_sha256(cw)
                for app in cw["approvals"]:
                    if (
                        not isinstance(app, dict)
                        or app.get("status") != "approved"
                    ):
                        continue
                    actor = _actor_fields(app.get("reviewer"))
                    if actor is None:
                        continue
                    name, raw_email = actor
                    email = raw_email.strip().lower()
                    key = (
                        "walkthrough",
                        review_id,
                        cwid,
                        email,
                        app.get("decided_at"),
                        app.get("selected_option_id"),
                        app.get("approved_in_version"),
                        app.get("item_sha256"),
                        cw_hash,
                    )
                    out[key] = NewApproval(
                        file_path=file_path,
                        item_id=cwid,
                        approval_id=str(app.get("id", "")),
                        reviewer_name=name,
                        reviewer_email=raw_email,
                    )
            anns = cw.get("annotations")
            if not isinstance(anns, list):
                continue
            for ann in anns:
                if (
                    not isinstance(ann, dict)
                    or ann.get("approval_status") != "approved"
                    or not isinstance(ann.get("approvals"), list)
                ):
                    continue
                aid = _annotation_key(cwid, ann)
                ann_hash = compute_annotation_sha256(ann)
                for app in ann["approvals"]:
                    if (
                        not isinstance(app, dict)
                        or app.get("status") != "approved"
                    ):
                        continue
                    actor = _actor_fields(app.get("reviewer"))
                    if actor is None:
                        continue
                    name, raw_email = actor
                    email = raw_email.strip().lower()
                    key = (
                        "annotation",
                        review_id,
                        cwid,
                        aid,
                        email,
                        app.get("decided_at"),
                        app.get("selected_option_id"),
                        app.get("approved_in_version"),
                        app.get("item_sha256"),
                        ann_hash,
                    )
                    out[key] = NewApproval(
                        file_path=file_path,
                        item_id=aid,
                        approval_id=str(app.get("id", "")),
                        reviewer_name=name,
                        reviewer_email=raw_email,
                    )

    ras = data.get("raaml_analyses")
    if isinstance(ras, list):
        for ra in ras:
            if not isinstance(ra, dict):
                continue
            rid = ra.get("id")
            if not isinstance(rid, str):
                continue
            ra_lc = ra.get("lifecycle")
            if (
                isinstance(ra_lc, dict)
                and ra_lc.get("approval_status") == "approved"
                and isinstance(ra.get("approvals"), list)
            ):
                ra_hash = compute_raaml_analysis_sha256(ra)
                for app in ra["approvals"]:
                    if (
                        not isinstance(app, dict)
                        or app.get("status") != "approved"
                    ):
                        continue
                    actor = _actor_fields(app.get("reviewer"))
                    if actor is None:
                        continue
                    name, raw_email = actor
                    email = raw_email.strip().lower()
                    key = (
                        "raaml_analysis",
                        review_id,
                        rid,
                        email,
                        app.get("decided_at"),
                        app.get("approved_in_version"),
                        app.get("item_sha256"),
                        ra_hash,
                    )
                    out[key] = NewApproval(
                        file_path=file_path,
                        item_id=rid,
                        approval_id=str(app.get("id", "")),
                        reviewer_name=name,
                        reviewer_email=raw_email,
                    )
    return out


def find_new_approvals(
    old_data: dict[str, Any] | None,
    new_data: dict[str, Any] | None,
    file_path: str,
) -> list[NewApproval]:
    """Return every approved entry present in new_data but absent in old."""
    old_map = _extract_approved_map(old_data, file_path)
    new_map = _extract_approved_map(new_data, file_path)
    return [val for key, val in new_map.items() if key not in old_map]


def _list_tree_air_yamls(
    repo_root: Path, tree_ref: str, air_dir: str
) -> list[str]:
    proc = _git(
        repo_root, "ls-tree", "-r", "--name-only", tree_ref, "--", air_dir
    )
    if proc.returncode != 0:
        return []
    return sorted(
        line.strip()
        for line in proc.stdout.splitlines()
        if line.strip().endswith((".yaml", ".yml"))
    )


def _approved_keys_in_tree(
    repo_root: Path, tree_ref: str, air_dir: str
) -> set[tuple[Any, ...]]:
    keys: set[tuple[Any, ...]] = set()
    for rel in _list_tree_air_yamls(repo_root, tree_ref, air_dir):
        doc = _load_yaml_text(read_git_blob(repo_root, f"{tree_ref}:{rel}"))
        keys.update(_extract_approved_map(doc, rel).keys())
    return keys


def _read_current_source(
    repo_root: Path,
    rel_path: str,
    *,
    staged: bool,
    changed_files: set[str],
) -> str | None:
    if staged:
        blob = read_git_blob(repo_root, f":{rel_path}")
        if blob is not None:
            return blob
        if rel_path in changed_files:
            return None
    full = repo_root / rel_path
    if full.is_file():
        return full.read_text(encoding="utf-8", errors="replace")
    return None


def _source_changed(
    repo_root: Path,
    rel_path: str,
    *,
    lines: str | None,
    symbol: str | None,
    component_kind: str | None = None,
    recorded_sha: str | None,
    staged: bool,
    changed_files: set[str],
) -> str | None:
    curr_text = _read_current_source(
        repo_root, rel_path, staged=staged, changed_files=changed_files
    )
    if curr_text is not None:
        try:
            curr_fp = compute_source_fingerprint(
                repo_root,
                rel_path,
                lines=lines,
                symbol=symbol,
                component_kind=component_kind,
                source_text=curr_text,
                strict_components=True,
            )
        except ComponentParseError as exc:
            return str(exc)
    else:
        curr_fp = None

    if recorded_sha is not None:
        if curr_fp is None:
            return f"cited source '{rel_path}' is missing"
        if curr_fp != recorded_sha:
            target = f"{rel_path}:{symbol or 'file'}"
            return f"cited source '{target}' changed"
        return None

    if rel_path not in changed_files or not _has_head(repo_root):
        return None
    head_text = read_git_blob(repo_root, f"HEAD:{rel_path}")
    if curr_fp is None and head_text is not None:
        return f"cited source '{rel_path}' is missing"
    if head_text is not None:
        try:
            head_fp = compute_source_fingerprint(
                repo_root,
                rel_path,
                lines=lines,
                symbol=symbol,
                component_kind=component_kind,
                source_text=head_text,
                strict_components=True,
            )
        except ComponentParseError:
            head_fp = None
    else:
        head_fp = None
    if curr_fp != head_fp:
        target = f"{rel_path}:{symbol or 'file'}"
        return f"cited source '{target}' changed since HEAD"
    return None


def _changed_files_set(repo_root: Path, *, staged: bool) -> set[str]:
    if staged:
        proc = _git(repo_root, "diff", "--cached", "--name-only")
        return {
            line.strip() for line in proc.stdout.splitlines() if line.strip()
        }
    if not _has_head(repo_root):
        return set()
    proc = _git(repo_root, "diff", "--name-only", "HEAD")
    return {line.strip() for line in proc.stdout.splitlines() if line.strip()}


def _is_git_index_symlink(repo_root: Path, rel_path: str) -> bool:
    proc = _git(repo_root, "ls-files", "--stage", "--", rel_path)
    if proc.returncode != 0:
        return False
    for line in proc.stdout.splitlines():
        parts = line.split()
        if parts and parts[0] == "120000":
            return True
    return False


def _raaml_yaml_changed(
    repo_root: Path,
    yaml_path: str,
    *,
    transfer_yaml_paths: list[str] | None,
    head_transfer_yaml_paths: list[str] | None,
    recorded_sha: str | None,
    staged: bool,
    changed_files: set[str],
    raaml_dir: str = DEFAULT_RAAML_DIR,
) -> str | None:
    reader_error: list[str] = []

    def _staged_reader(rel: str) -> str | None:
        if _is_git_index_symlink(repo_root, rel):
            reader_error.append(
                f"connected RAAML YAML '{rel}' must not be a symlink"
            )
            return None
        blob = read_git_blob(repo_root, f":{rel}")
        if blob is not None:
            return blob
        if rel in changed_files:
            return None
        text, disk_err = read_raaml_disk_text(repo_root, rel, raaml_dir)
        if disk_err is not None:
            reader_error.append(disk_err)
            return None
        return text

    curr_fp, curr_paths, curr_err = inspect_raaml_yaml_tree(
        repo_root,
        yaml_path,
        transfer_yaml_paths=transfer_yaml_paths,
        read_text=_staged_reader if staged else None,
        raaml_dir=raaml_dir,
    )
    if reader_error:
        curr_fp = None
        curr_err = reader_error[0]

    if recorded_sha is not None:
        if curr_err is not None or curr_fp is None:
            return curr_err or f"connected RAAML YAML '{yaml_path}' is missing"
        if curr_fp != recorded_sha:
            return f"connected RAAML YAML '{yaml_path}' changed"
        return None

    if not _has_head(repo_root):
        return None

    head_fp, head_paths, _ = inspect_raaml_yaml_tree(
        repo_root,
        yaml_path,
        transfer_yaml_paths=head_transfer_yaml_paths,
        read_text=lambda rel: read_git_blob(repo_root, f"HEAD:{rel}"),
        raaml_dir=raaml_dir,
    )
    all_paths = (
        set(curr_paths)
        | set(head_paths)
        | {yaml_path}
        | set(transfer_yaml_paths or [])
        | set(head_transfer_yaml_paths or [])
    )
    if not any(p in changed_files for p in all_paths):
        return None
    if curr_err is not None or (curr_fp is None and head_fp is not None):
        return curr_err or f"connected RAAML YAML '{yaml_path}' is missing"
    if curr_fp != head_fp:
        return f"connected RAAML YAML '{yaml_path}' changed since HEAD"
    return None


def find_stale_approvals_in_doc(
    repo_root: Path,
    file_path: str,
    data: dict[str, Any],
    head_data: dict[str, Any] | None,
    *,
    staged: bool,
    changed_files: set[str],
    raaml_dir: str = DEFAULT_RAAML_DIR,
) -> list[StaleApproval]:
    """Detect approved decisions, walkthroughs, annotations, or RAAML items."""
    stale: list[StaleApproval] = []
    if not isinstance(data, dict):
        return stale
    head_decs = (
        {
            d["id"]: d
            for d in head_data.get("decisions", [])
            if isinstance(d, dict) and isinstance(d.get("id"), str)
        }
        if isinstance(head_data, dict)
        and isinstance(head_data.get("decisions"), list)
        else {}
    )
    head_cws = (
        {
            c["id"]: c
            for c in head_data.get("code_walkthroughs", [])
            if isinstance(c, dict) and isinstance(c.get("id"), str)
        }
        if isinstance(head_data, dict)
        and isinstance(head_data.get("code_walkthroughs"), list)
        else {}
    )
    head_ras = (
        {
            r["id"]: r
            for r in head_data.get("raaml_analyses", [])
            if isinstance(r, dict) and isinstance(r.get("id"), str)
        }
        if isinstance(head_data, dict)
        and isinstance(head_data.get("raaml_analyses"), list)
        else {}
    )

    raw_decs = data.get("decisions")
    for dec in raw_decs if isinstance(raw_decs, list) else []:
        if not isinstance(dec, dict):
            continue
        lc = dec.get("lifecycle")
        hd = dec.get("human_decision")
        did = dec.get("id")
        if (
            not isinstance(did, str)
            or not isinstance(lc, dict)
            or lc.get("approval_status") != "approved"
            or not isinstance(hd, dict)
        ):
            continue
        curr_hash = compute_decision_sha256(dec)
        raw_apps = hd.get("approvals")
        app_list = raw_apps if isinstance(raw_apps, list) else []
        recorded_hashes = [
            app["item_sha256"]
            for app in app_list
            if isinstance(app, dict)
            and app.get("status") == "approved"
            and app.get("item_sha256")
        ]
        has_unstamped = any(
            isinstance(app, dict)
            and app.get("status") == "approved"
            and not app.get("item_sha256")
            for app in app_list
        )
        if recorded_hashes and any(h != curr_hash for h in recorded_hashes):
            stale.append(
                StaleApproval(
                    file_path,
                    "decision",
                    did,
                    "decision specification changed after approval",
                )
            )
            continue
        head_dec = head_decs.get(did)
        head_dec_lc = (
            head_dec.get("lifecycle") if isinstance(head_dec, dict) else None
        )
        if (
            has_unstamped
            and isinstance(head_dec, dict)
            and isinstance(head_dec_lc, dict)
            and head_dec_lc.get("approval_status") == "approved"
            and compute_decision_sha256(head_dec) != curr_hash
        ):
            stale.append(
                StaleApproval(
                    file_path,
                    "decision",
                    did,
                    "decision specification changed since HEAD",
                )
            )
            continue
        raw_evs = dec.get("evidence")
        for ev in raw_evs if isinstance(raw_evs, list) else []:
            if not isinstance(ev, dict) or not isinstance(ev.get("path"), str):
                continue
            reason = _source_changed(
                repo_root,
                ev["path"],
                lines=ev.get("lines"),
                symbol=ev.get("symbol"),
                component_kind=ev.get("component_kind"),
                recorded_sha=ev.get("content_sha256"),
                staged=staged,
                changed_files=changed_files,
            )
            if reason is not None:
                stale.append(StaleApproval(file_path, "decision", did, reason))
                break

    raw_cws = data.get("code_walkthroughs")
    for cw in raw_cws if isinstance(raw_cws, list) else []:
        if not isinstance(cw, dict) or not isinstance(cw.get("id"), str):
            continue
        cwid = cw["id"]
        cw_lc = cw.get("lifecycle")
        if (
            isinstance(cw_lc, dict)
            and cw_lc.get("approval_status") == "approved"
        ):
            curr_cw_hash = compute_walkthrough_sha256(cw)
            raw_cw_apps = cw.get("approvals")
            cw_app_list = raw_cw_apps if isinstance(raw_cw_apps, list) else []
            rec_cw_hashes = [
                app["item_sha256"]
                for app in cw_app_list
                if isinstance(app, dict)
                and app.get("status") == "approved"
                and app.get("item_sha256")
            ]
            has_unstamped_cw = any(
                isinstance(app, dict)
                and app.get("status") == "approved"
                and not app.get("item_sha256")
                for app in cw_app_list
            )
            cw_reason: str | None = None
            head_cw = head_cws.get(cwid)
            head_cw_lc = (
                head_cw.get("lifecycle") if isinstance(head_cw, dict) else None
            )
            if rec_cw_hashes and any(h != curr_cw_hash for h in rec_cw_hashes):
                cw_reason = "walkthrough content changed after approval"
            elif (
                has_unstamped_cw
                and isinstance(head_cw, dict)
                and isinstance(head_cw_lc, dict)
                and head_cw_lc.get("approval_status") == "approved"
                and compute_walkthrough_sha256(head_cw) != curr_cw_hash
            ):
                cw_reason = "walkthrough content changed since HEAD"
            if cw_reason is None:
                raw_targets = cw.get("targets")
                for target in (
                    raw_targets if isinstance(raw_targets, list) else []
                ):
                    if not isinstance(target, dict) or not isinstance(
                        target.get("path"), str
                    ):
                        continue
                    cw_reason = _source_changed(
                        repo_root,
                        target["path"],
                        lines=target.get("lines"),
                        symbol=target.get("symbol"),
                        component_kind=target.get("kind"),
                        recorded_sha=target.get("content_sha256"),
                        staged=staged,
                        changed_files=changed_files,
                    )
                    if cw_reason is not None:
                        break
            if cw_reason is None:
                raw_anns = cw.get("annotations")
                for ann in raw_anns if isinstance(raw_anns, list) else []:
                    if not isinstance(ann, dict) or not isinstance(
                        ann.get("path"), str
                    ):
                        continue
                    cw_reason = _source_changed(
                        repo_root,
                        ann["path"],
                        lines=ann.get("lines"),
                        symbol=ann.get("symbol"),
                        component_kind=ann.get("component_kind"),
                        recorded_sha=ann.get("content_sha256"),
                        staged=staged,
                        changed_files=changed_files,
                    )
                    if cw_reason is not None:
                        break
            if cw_reason is not None:
                stale.append(
                    StaleApproval(file_path, "walkthrough", cwid, cw_reason)
                )

        head_anns_by_id: dict[str, dict[str, Any]] = {}
        head_anns_by_loc: dict[tuple[str, str], dict[str, Any]] = {}
        if cwid in head_cws and isinstance(
            head_cws[cwid].get("annotations"), list
        ):
            for hann in head_cws[cwid]["annotations"]:
                if not isinstance(hann, dict):
                    continue
                if isinstance(hann.get("id"), str) and hann["id"]:
                    head_anns_by_id[hann["id"]] = hann
                if isinstance(hann.get("path"), str) and isinstance(
                    hann.get("lines"), str
                ):
                    head_anns_by_loc[(hann["path"], hann["lines"])] = hann

        raw_cw_anns = cw.get("annotations")
        for ann in raw_cw_anns if isinstance(raw_cw_anns, list) else []:
            if (
                not isinstance(ann, dict)
                or ann.get("approval_status") != "approved"
                or not isinstance(ann.get("path"), str)
            ):
                continue
            aid = _annotation_key(cwid, ann)
            curr_ann_hash = compute_annotation_sha256(ann)
            raw_ann_apps = ann.get("approvals")
            ann_app_list = (
                raw_ann_apps if isinstance(raw_ann_apps, list) else []
            )
            rec_ann_hashes = [
                app["item_sha256"]
                for app in ann_app_list
                if isinstance(app, dict)
                and app.get("status") == "approved"
                and app.get("item_sha256")
            ]
            has_unstamped_ann = any(
                isinstance(app, dict)
                and app.get("status") == "approved"
                and not app.get("item_sha256")
                for app in ann_app_list
            )
            ann_reason: str | None = None
            if rec_ann_hashes and any(
                h != curr_ann_hash for h in rec_ann_hashes
            ):
                ann_reason = "annotation content changed after approval"
            elif has_unstamped_ann and cwid in head_cws:
                ann_id = ann.get("id")
                head_ann = (
                    head_anns_by_id.get(ann_id)
                    if isinstance(ann_id, str) and ann_id
                    else None
                ) or head_anns_by_loc.get(
                    (ann["path"], str(ann.get("lines", "")))
                )
                if (
                    head_ann is not None
                    and head_ann.get("approval_status") == "approved"
                    and compute_annotation_sha256(head_ann) != curr_ann_hash
                ):
                    ann_reason = "annotation content changed since HEAD"
            if ann_reason is None:
                ann_reason = _source_changed(
                    repo_root,
                    ann["path"],
                    lines=ann.get("lines"),
                    symbol=ann.get("symbol"),
                    component_kind=ann.get("component_kind"),
                    recorded_sha=ann.get("content_sha256"),
                    staged=staged,
                    changed_files=changed_files,
                )
            if ann_reason is not None:
                stale.append(
                    StaleApproval(file_path, "annotation", aid, ann_reason)
                )

    raw_ras = data.get("raaml_analyses")
    for ra in raw_ras if isinstance(raw_ras, list) else []:
        if not isinstance(ra, dict) or not isinstance(ra.get("id"), str):
            continue
        rid = ra["id"]
        ra_lc = ra.get("lifecycle")
        if (
            not isinstance(ra_lc, dict)
            or ra_lc.get("approval_status") != "approved"
        ):
            continue
        curr_ra_hash = compute_raaml_analysis_sha256(ra)
        raw_ra_apps = ra.get("approvals")
        ra_app_list = raw_ra_apps if isinstance(raw_ra_apps, list) else []
        rec_ra_hashes = [
            app["item_sha256"]
            for app in ra_app_list
            if isinstance(app, dict)
            and app.get("status") == "approved"
            and app.get("item_sha256")
        ]
        has_unstamped_ra = any(
            isinstance(app, dict)
            and app.get("status") == "approved"
            and not app.get("item_sha256")
            for app in ra_app_list
        )
        ra_reason: str | None = None
        head_ra = head_ras.get(rid)
        head_ra_lc = (
            head_ra.get("lifecycle") if isinstance(head_ra, dict) else None
        )
        if rec_ra_hashes and any(h != curr_ra_hash for h in rec_ra_hashes):
            ra_reason = "RAAML analysis content changed after approval"
        elif (
            has_unstamped_ra
            and isinstance(head_ra, dict)
            and isinstance(head_ra_lc, dict)
            and head_ra_lc.get("approval_status") == "approved"
            and compute_raaml_analysis_sha256(head_ra) != curr_ra_hash
        ):
            ra_reason = "RAAML analysis content changed since HEAD"

        if ra_reason is None and isinstance(ra.get("yaml_path"), str):
            raw_transfers = ra.get("transfer_yaml_paths")
            tpaths = (
                [p for p in raw_transfers if isinstance(p, str)]
                if isinstance(raw_transfers, list)
                else []
            )
            raw_head_t = (
                head_ra.get("transfer_yaml_paths")
                if isinstance(head_ra, dict)
                else raw_transfers
            )
            head_tpaths = (
                [p for p in raw_head_t if isinstance(p, str)]
                if isinstance(raw_head_t, list)
                else []
            )
            ra_reason = _raaml_yaml_changed(
                repo_root,
                ra["yaml_path"],
                transfer_yaml_paths=tpaths,
                head_transfer_yaml_paths=head_tpaths,
                recorded_sha=ra.get("yaml_sha256"),
                staged=staged,
                changed_files=changed_files,
                raaml_dir=raaml_dir,
            )

        if ra_reason is None:
            raw_ra_targets = ra.get("targets")
            for target in (
                raw_ra_targets if isinstance(raw_ra_targets, list) else []
            ):
                if not isinstance(target, dict) or not isinstance(
                    target.get("path"), str
                ):
                    continue
                ra_reason = _source_changed(
                    repo_root,
                    target["path"],
                    lines=target.get("lines"),
                    symbol=target.get("symbol"),
                    component_kind=target.get("kind"),
                    recorded_sha=target.get("content_sha256"),
                    staged=staged,
                    changed_files=changed_files,
                )
                if ra_reason is not None:
                    break

        if ra_reason is None:
            raw_links = ra.get("element_links")
            for elink in raw_links if isinstance(raw_links, list) else []:
                if (
                    not isinstance(elink, dict)
                    or elink.get("target_kind") != "component"
                ):
                    continue
                ct = elink.get("code_target")
                if not isinstance(ct, dict) or not isinstance(
                    ct.get("path"), str
                ):
                    continue
                ra_reason = _source_changed(
                    repo_root,
                    ct["path"],
                    lines=ct.get("lines"),
                    symbol=ct.get("symbol"),
                    component_kind=ct.get("kind"),
                    recorded_sha=ct.get("content_sha256"),
                    staged=staged,
                    changed_files=changed_files,
                )
                if ra_reason is not None:
                    break

        if ra_reason is not None:
            stale.append(
                StaleApproval(file_path, "raaml_analysis", rid, ra_reason)
            )

    if (
        isinstance(head_data, dict)
        and isinstance(data.get("review"), dict)
        and isinstance(head_data.get("review"), dict)
        and data["review"].get("status") == "approved"
        and head_data["review"].get("status") == "approved"
        and compute_review_body_sha256(head_data)
        != compute_review_body_sha256(data)
    ):
        stale.append(
            StaleApproval(
                file_path,
                "review",
                "review",
                "approved review content changed since HEAD",
            )
        )

    return stale


def invalidate_stale_in_doc(
    repo_root: Path,
    file_path: str,
    data: dict[str, Any],
    stale_items: list[StaleApproval],
    *,
    use_index: bool = False,
    staged_paths: set[str] | None = None,
    raaml_dir: str = DEFAULT_RAAML_DIR,
) -> int:
    """Clear stale approvals and comments in place; return count updated."""
    stale_review = any(
        s.file_path == file_path and s.item_kind == "review"
        for s in stale_items
    )
    stale_decs = {
        s.item_id
        for s in stale_items
        if s.file_path == file_path and s.item_kind == "decision"
    }
    stale_cws = {
        s.item_id
        for s in stale_items
        if s.file_path == file_path and s.item_kind == "walkthrough"
    }
    stale_anns = {
        s.item_id
        for s in stale_items
        if s.file_path == file_path and s.item_kind == "annotation"
    }
    stale_ras = {
        s.item_id
        for s in stale_items
        if s.file_path == file_path and s.item_kind == "raaml_analysis"
    }
    count = 0

    def _refresh_source_sha(
        entry: dict[str, Any], *, is_target: bool = False
    ) -> None:
        rel_src = entry["path"]
        read_from_idx = use_index or (
            staged_paths is not None and rel_src in staged_paths
        )
        if read_from_idx:
            text = read_git_blob(repo_root, f":{rel_src}")
            if text is None:
                entry.pop("content_sha256", None)
                return
        else:
            text = None
        comp_kind = (
            entry.get("kind") if is_target else entry.get("component_kind")
        )
        digest = compute_source_fingerprint(
            repo_root,
            rel_src,
            lines=entry.get("lines"),
            symbol=entry.get("symbol"),
            component_kind=comp_kind,
            source_text=text,
        )
        if digest is not None:
            entry["content_sha256"] = digest
        else:
            entry.pop("content_sha256", None)

    if stale_review:
        count += 1

    for dec in data.get("decisions", []):
        if dec["id"] not in stale_decs:
            continue
        dec["lifecycle"]["review_status"] = "needs_reapproval"
        dec["lifecycle"]["approval_status"] = "pending"
        dec["lifecycle"]["approved_in_version"] = None
        hd = dec["human_decision"]
        hd["disposition"] = "pending"
        hd["selected_option_id"] = None
        hd["custom_solution"] = None
        hd["approvals"] = []
        hd["comments"] = []
        for ev in dec.get("evidence", []):
            _refresh_source_sha(ev)
        count += 1

    for cw in data.get("code_walkthroughs", []):
        cwid = cw["id"]
        if cwid in stale_cws:
            if isinstance(cw.get("lifecycle"), dict):
                cw["lifecycle"]["review_status"] = "needs_reapproval"
                cw["lifecycle"]["approval_status"] = "pending"
                cw["lifecycle"]["approved_in_version"] = None
            cw["approvals"] = []
            cw["comments"] = []
            for target in cw.get("targets", []):
                _refresh_source_sha(target, is_target=True)
            count += 1
        for ann in cw.get("annotations", []):
            aid = _annotation_key(cwid, ann)
            if aid in stale_anns or cwid in stale_cws:
                if ann.get("approval_status") == "approved":
                    ann["approval_status"] = "needs_reapproval"
                ann["approvals"] = []
                ann["comments"] = []
                _refresh_source_sha(ann)
                if aid in stale_anns:
                    count += 1

    def _raaml_fix_reader(rel_src: str) -> str | None:
        read_from_idx = use_index or (
            staged_paths is not None and rel_src in staged_paths
        )
        if read_from_idx:
            if _is_git_index_symlink(repo_root, rel_src):
                return None
            return read_git_blob(repo_root, f":{rel_src}")
        text, _ = read_raaml_disk_text(repo_root, rel_src, raaml_dir)
        return text

    for ra in data.get("raaml_analyses", []):
        rid = ra["id"]
        if rid not in stale_ras:
            continue
        if isinstance(ra.get("lifecycle"), dict):
            ra["lifecycle"]["review_status"] = "needs_reapproval"
            ra["lifecycle"]["approval_status"] = "pending"
            ra["lifecycle"]["approved_in_version"] = None
        ra["approvals"] = []
        ra["comments"] = []
        if isinstance(ra.get("yaml_path"), str):
            digest = compute_raaml_yaml_fingerprint(
                repo_root,
                ra["yaml_path"],
                transfer_yaml_paths=ra.get("transfer_yaml_paths"),
                read_text=_raaml_fix_reader,
                raaml_dir=raaml_dir,
            )
            if digest is not None:
                ra["yaml_sha256"] = digest
            else:
                ra.pop("yaml_sha256", None)
        for target in ra.get("targets", []):
            _refresh_source_sha(target, is_target=True)
        for elink in ra.get("element_links", []):
            if (
                isinstance(elink, dict)
                and elink.get("target_kind") == "component"
                and isinstance(elink.get("code_target"), dict)
            ):
                _refresh_source_sha(elink["code_target"], is_target=True)
        count += 1

    if count > 0:
        if data["review"]["status"] == "approved":
            data["review"]["status"] = "in_progress"
            data["review"]["approvals"] = []
            if isinstance(data.get("refactoring_handover"), dict):
                data["refactoring_handover"]["ready_for_handover"] = False
        integrity = data["review"].setdefault(
            "integrity",
            {"content_sha256": None, "generator_mode": "single_agent"},
        )
        if data["review"]["status"] == "frozen":
            integrity["content_sha256"] = compute_content_sha256(data)
        else:
            integrity["content_sha256"] = None

    return count


def _extract_signer_email(signer_str: str, verify_stderr: str) -> str | None:
    match = EMAIL_ANGLE_RE.search(signer_str)
    if match:
        return match.group(1).strip().lower()
    match = EMAIL_PLAIN_RE.search(signer_str)
    if match:
        return match.group(1).strip().lower()
    match = EMAIL_PLAIN_RE.search(verify_stderr)
    if match:
        return match.group(1).strip().lower()
    return None


def verify_commit_signature(
    repo_root: Path, commit_ref: str
) -> tuple[bool, str | None, str]:
    """Return (valid_sig, signer_email, status_code) for a Git commit."""
    log_proc = _git(
        repo_root,
        "log",
        "-1",
        "--format=%G?%x1f%GS",
        commit_ref,
    )
    if log_proc.returncode != 0:
        return False, None, "ERR"
    raw = log_proc.stdout.strip()
    parts = raw.split("\x1f")
    sig_code = parts[0] if parts else "N"
    signer = parts[1] if len(parts) > 1 else ""
    verify_proc = _git(repo_root, "verify-commit", commit_ref)
    signer_email = _extract_signer_email(signer, verify_proc.stderr)
    valid = sig_code in {"G", "U"} and verify_proc.returncode == 0
    return valid, signer_email, sig_code


def _verify_commit_new_approvals(
    repo_root: Path, commit_ref: str, air_dir: str
) -> list[str]:
    parents_proc = _git(
        repo_root, "rev-list", "--parents", "-n", "1", commit_ref
    )
    if parents_proc.returncode != 0:
        return [f"Cannot inspect parents of commit '{commit_ref}'."]
    tokens = parents_proc.stdout.strip().split()
    parents = tokens[1:] if len(tokens) > 1 else []

    parent_approved_keys: set[tuple[Any, ...]] = set()
    for parent_sha in parents:
        parent_approved_keys.update(
            _approved_keys_in_tree(repo_root, parent_sha, air_dir)
        )

    commit_yamls = _list_tree_air_yamls(repo_root, commit_ref, air_dir)
    new_by_key: dict[tuple[Any, ...], NewApproval] = {}
    for rel in commit_yamls:
        curr_doc = _load_yaml_text(
            read_git_blob(repo_root, f"{commit_ref}:{rel}")
        )
        for key, app in _extract_approved_map(curr_doc, rel).items():
            if key not in parent_approved_keys and key not in new_by_key:
                new_by_key[key] = app
    new_approvals = list(new_by_key.values())

    if not new_approvals:
        return []

    valid_sig, signer_email, sig_code = verify_commit_signature(
        repo_root, commit_ref
    )
    errors: list[str] = []
    if not valid_sig:
        errors.append(
            f"Commit {commit_ref[:12]} introduces {len(new_approvals)} newly "
            f"approved AIR item(s) without a valid signature (status="
            f"'{sig_code}'). Sign with 'git commit -S'."
        )
        return errors

    for app in new_approvals:
        expected = app.reviewer_email.strip().lower()
        if signer_email != expected:
            errors.append(
                f"Commit {commit_ref[:12]} signer '{signer_email}' does not "
                f"match reviewer email '{expected}' on {app.file_path} "
                f"{app.item_id} ({app.approval_id})."
            )
    return errors


def _cmd_pre_commit(
    repo_root: Path,
    air_dir: str,
    schema_path: Path,
    *,
    as_json: bool,
    raaml_dir: str = DEFAULT_RAAML_DIR,
) -> int:
    air_files = _list_air_yaml_paths(repo_root, air_dir, staged=True)
    raaml_files = _list_air_yaml_paths(repo_root, raaml_dir, staged=True)
    if not air_files and not raaml_files:
        return 0

    changed_files = _changed_files_set(repo_root, staged=True)
    head_approved_keys = (
        _approved_keys_in_tree(repo_root, "HEAD", air_dir)
        if _has_head(repo_root)
        else set()
    )
    stale_all: list[StaleApproval] = []
    new_by_key: dict[tuple[Any, ...], NewApproval] = {}
    val_errors: list[str] = []

    for rel in raaml_files:
        if rel not in changed_files and _has_head(repo_root):
            continue
        blob = read_git_blob(repo_root, f":{rel}")
        if blob is None:
            continue
        _, parse_err = _parse_yaml_text(blob)
        if parse_err is not None:
            val_errors.append(f"{rel}: [raaml_yaml_error] {parse_err}")

    for rel in air_files:
        blob = read_git_blob(repo_root, f":{rel}")
        if blob is None:
            continue
        curr_doc, parse_err = _parse_yaml_text(blob)
        if parse_err is not None:
            if rel in changed_files or not _has_head(repo_root):
                val_errors.append(f"{rel}: [yaml_error] {parse_err}")
            continue
        if curr_doc is None:
            continue
        head_doc = (
            _load_yaml_text(read_git_blob(repo_root, f"HEAD:{rel}"))
            if _has_head(repo_root)
            else None
        )
        if _is_handover_manifest(rel, curr_doc, head_doc):
            continue
        if rel in changed_files:
            findings = validate_review_data(curr_doc, schema_path)
            error_findings = [f for f in findings if f.severity == "error"]
            if error_findings:
                for f in error_findings:
                    val_errors.append(
                        f"{rel}: [{f.code}] {f.location}: {f.message}"
                    )
                if any(
                    f.code
                    not in {
                        "integrity_hash_mismatch",
                        "missing_integrity_hash",
                    }
                    for f in error_findings
                ):
                    continue
        stale_all.extend(
            find_stale_approvals_in_doc(
                repo_root,
                rel,
                curr_doc,
                head_doc,
                staged=True,
                changed_files=changed_files,
                raaml_dir=raaml_dir,
            )
        )
        if rel in changed_files or not _has_head(repo_root):
            for key, app in _extract_approved_map(curr_doc, rel).items():
                if key not in head_approved_keys and key not in new_by_key:
                    new_by_key[key] = app
    new_all = list(new_by_key.values())

    if val_errors or stale_all:
        if as_json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "validation_errors": val_errors,
                        "stale_approvals": [
                            dataclasses.asdict(s) for s in stale_all
                        ],
                    }
                )
            )
        else:
            for err in val_errors:
                print(f"AIR VALIDATION ERROR: {err}", file=sys.stderr)
            for s in stale_all:
                print(
                    f"STALE AIR APPROVAL: {s.file_path} {s.item_kind} "
                    f"{s.item_id}: {s.reason}",
                    file=sys.stderr,
                )
            if stale_all:
                fix_cmd = f"{sys.executable} {Path(__file__).resolve()} fix"
                print(
                    f"Commit blocked. Run '{fix_cmd} --repo .' to invalidate "
                    "stale approvals and clear stale comments, then stage the "
                    "updated YAML.",
                    file=sys.stderr,
                )
        return 1

    if new_all:
        gpg_cfg = _git(repo_root, "config", "--bool", "commit.gpgsign")
        if gpg_cfg.stdout.strip().lower() != "true" and not as_json:
            print(
                f"AIR NOTICE: {len(new_all)} newly approved item(s) staged. "
                "This commit must be signed (git commit -S); unsigned "
                "approval commits will be rejected by post-commit/pre-push."
            )
    if as_json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "new_approvals": [dataclasses.asdict(a) for a in new_all],
                }
            )
        )
    return 0


def _cmd_fix(
    repo_root: Path,
    air_dir: str,
    schema_path: Path,
    *,
    stamp_hashes: bool,
    raaml_dir: str = DEFAULT_RAAML_DIR,
) -> int:
    air_files = sorted(
        set(_list_air_yaml_paths(repo_root, air_dir, staged=False))
        | set(_list_air_yaml_paths(repo_root, air_dir, staged=True))
    )
    staged_changed = _changed_files_set(repo_root, staged=True)
    work_changed = _changed_files_set(repo_root, staged=False)
    total_invalidated = 0
    had_component_error = False
    for rel in air_files:
        full_path = repo_root / rel
        if not full_path.is_file():
            continue
        data, parse_err = _parse_yaml_text(
            full_path.read_text(encoding="utf-8")
        )
        if parse_err is not None or data is None:
            print(f"SKIPPED INVALID YAML: {rel}: {parse_err}", file=sys.stderr)
            continue
        head_doc = (
            _load_yaml_text(read_git_blob(repo_root, f"HEAD:{rel}"))
            if _has_head(repo_root)
            else None
        )
        if _is_handover_manifest(rel, data, head_doc):
            continue
        val_clone = copy.deepcopy(data)
        rev_clone = val_clone.get("review")
        if isinstance(rev_clone, dict) and rev_clone.get("status") in {
            "frozen",
            "approved",
        }:
            try:
                seal = compute_content_sha256(val_clone)
            except (TypeError, ValueError):
                seal = None
            if seal is not None:
                int_clone = rev_clone.get("integrity")
                if not isinstance(int_clone, dict):
                    rev_clone["integrity"] = {
                        "content_sha256": seal,
                        "generator_mode": "single_agent",
                    }
                elif not int_clone.get("content_sha256"):
                    int_clone["content_sha256"] = seal
        findings = validate_review_data(val_clone, schema_path)
        non_seal_findings = [
            f
            for f in findings
            if f.severity == "error"
            and f.code
            not in {"integrity_hash_mismatch", "missing_integrity_hash"}
        ]
        if non_seal_findings:
            print(
                f"SKIPPED INVALID AIR YAML: {rel} "
                f"({len(non_seal_findings)} finding(s))",
                file=sys.stderr,
            )
            continue
        stale_by_key: dict[tuple[str, str, str], StaleApproval] = {}
        for item in find_stale_approvals_in_doc(
            repo_root,
            rel,
            data,
            head_doc,
            staged=True,
            changed_files=staged_changed,
            raaml_dir=raaml_dir,
        ):
            stale_by_key[(item.file_path, item.item_kind, item.item_id)] = item
        for item in find_stale_approvals_in_doc(
            repo_root,
            rel,
            data,
            head_doc,
            staged=False,
            changed_files=work_changed,
            raaml_dir=raaml_dir,
        ):
            stale_by_key.setdefault(
                (item.file_path, item.item_kind, item.item_id), item
            )
        stale = list(stale_by_key.values())
        modified = False
        inv_count = 0
        if stale:
            inv_count = invalidate_stale_in_doc(
                repo_root,
                rel,
                data,
                stale,
                use_index=False,
                staged_paths=staged_changed,
                raaml_dir=raaml_dir,
            )
            modified = True
        if stamp_hashes:
            try:
                stamp_review_hashes(
                    data,
                    repo_root,
                    use_index=False,
                    strict_components=True,
                    raaml_dir=raaml_dir,
                )
            except ComponentParseError as exc:
                print(
                    f"AIR COMPONENT FINGERPRINT ERROR: {rel}: {exc}",
                    file=sys.stderr,
                )
                had_component_error = True
                continue
            existing_int = data["review"].get("integrity")
            has_seal = (
                isinstance(existing_int, dict)
                and existing_int.get("content_sha256") is not None
            )
            if data["review"]["status"] in {"frozen", "approved"} or has_seal:
                integrity = data["review"].setdefault(
                    "integrity",
                    {"content_sha256": None, "generator_mode": "single_agent"},
                )
                integrity["content_sha256"] = compute_content_sha256(data)
            modified = True
        if modified:
            write_yaml(full_path, data)
            total_invalidated += inv_count
            print(f"UPDATED: {rel}")

    print(f"INVALIDATED: {total_invalidated} stale approval(s)")
    return 1 if had_component_error else 0


def _in_git_operation(repo_root: Path) -> bool:
    git_dir_proc = _git(repo_root, "rev-parse", "--git-dir")
    if git_dir_proc.returncode != 0:
        return False
    git_dir = Path(git_dir_proc.stdout.strip())
    if not git_dir.is_absolute():
        git_dir = repo_root / git_dir
    for sentinel in (
        "REBASE_HEAD",
        "CHERRY_PICK_HEAD",
        "MERGE_HEAD",
        "rebase-merge",
        "rebase-apply",
    ):
        if (git_dir / sentinel).exists():
            return True
    return False


def _cmd_post_commit(repo_root: Path, air_dir: str, *, no_reset: bool) -> int:
    if _in_git_operation(repo_root) or not _has_head(repo_root):
        return 0
    errors = _verify_commit_new_approvals(repo_root, "HEAD", air_dir)
    if not errors:
        return 0

    for err in errors:
        print(f"AIR APPROVAL SIGNATURE ERROR: {err}", file=sys.stderr)

    if not no_reset:
        has_parent = (
            _git(repo_root, "rev-parse", "--verify", "HEAD~1").returncode == 0
        )
        if has_parent:
            _git(repo_root, "reset", "--soft", "HEAD~1")
            print(
                "Rolled back unsigned/mismatched approval commit with "
                "'git reset --soft HEAD~1'. Staged files remain intact; "
                "re-commit with 'git commit -S'.",
                file=sys.stderr,
            )
        else:
            print(
                "Root commit cannot soft-reset to HEAD~1; amend with "
                "'git commit --amend -S'.",
                file=sys.stderr,
            )
    return 1


def _cmd_verify_range(repo_root: Path, rev_range: str, air_dir: str) -> int:
    rev_proc = _git(repo_root, "rev-list", rev_range)
    if rev_proc.returncode != 0:
        print(
            f"error: git rev-list failed for '{rev_range}': "
            f"{rev_proc.stderr.strip()}",
            file=sys.stderr,
        )
        return 2
    commits = [c.strip() for c in rev_proc.stdout.splitlines() if c.strip()]
    all_errors: list[str] = []
    for sha in commits:
        all_errors.extend(_verify_commit_new_approvals(repo_root, sha, air_dir))
    if all_errors:
        for err in all_errors:
            print(f"AIR APPROVAL SIGNATURE ERROR: {err}", file=sys.stderr)
        return 1
    print(f"VERIFIED: {len(commits)} commit(s) checked")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for target-repo AIR approval hooks and CI."""
    parser = argparse.ArgumentParser(
        description="AIR signed-approval gate and stale-approval checker."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pre = sub.add_parser("pre-commit", help="Run staged pre-commit checks.")
    p_pre.add_argument("--repo", type=Path, default=Path("."))
    p_pre.add_argument("--air-dir", default=DEFAULT_AIR_DIR)
    p_pre.add_argument("--raaml-dir", default=DEFAULT_RAAML_DIR)
    p_pre.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_pre.add_argument("--json", action="store_true")

    p_fix = sub.add_parser(
        "fix", help="Invalidate stale approvals and clear stale comments."
    )
    p_fix.add_argument("--repo", type=Path, default=Path("."))
    p_fix.add_argument("--air-dir", default=DEFAULT_AIR_DIR)
    p_fix.add_argument("--raaml-dir", default=DEFAULT_RAAML_DIR)
    p_fix.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p_fix.add_argument(
        "--stamp-hashes",
        action="store_true",
        help="Stamp source and item SHA-256 hashes before signing approvals.",
    )

    p_post = sub.add_parser(
        "post-commit", help="Verify signature on newly approved HEAD commit."
    )
    p_post.add_argument("--repo", type=Path, default=Path("."))
    p_post.add_argument("--air-dir", default=DEFAULT_AIR_DIR)
    p_post.add_argument("--no-reset", action="store_true")

    p_rng = sub.add_parser(
        "verify-range", help="Verify commit range for pre-push or CI."
    )
    p_rng.add_argument(
        "rev_range", help="Git revision range (e.g. HEAD~3..HEAD)."
    )
    p_rng.add_argument("--repo", type=Path, default=Path("."))
    p_rng.add_argument("--air-dir", default=DEFAULT_AIR_DIR)

    args = parser.parse_args(argv)
    repo = args.repo.resolve()

    if args.command == "pre-commit":
        return _cmd_pre_commit(
            repo,
            args.air_dir,
            args.schema,
            as_json=args.json,
            raaml_dir=args.raaml_dir,
        )
    if args.command == "fix":
        return _cmd_fix(
            repo,
            args.air_dir,
            args.schema,
            stamp_hashes=args.stamp_hashes,
            raaml_dir=args.raaml_dir,
        )
    if args.command == "post-commit":
        return _cmd_post_commit(repo, args.air_dir, no_reset=args.no_reset)
    if args.command == "verify-range":
        return _cmd_verify_range(repo, args.rev_range, args.air_dir)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
