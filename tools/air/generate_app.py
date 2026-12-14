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
import json
import os
import shutil
import subprocess
import sys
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
STATIC_ASSETS = (
    "styles.css",
    "yaml-codec.js",
    "mermaid-offline.js",
    "state.js",
    "app.js",
)


def _load_validator():
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import validate_review

    return validate_review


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


def ensure_validation_dir(repo: Path) -> Path:
    """Ensure `<target>/docs/70-validation/air/index.md` exists."""
    val_dir = repo / "docs" / "70-validation" / "air"
    val_dir.mkdir(parents=True, exist_ok=True)
    idx_file = val_dir / "index.md"
    if not idx_file.exists() and VALIDATION_INDEX_TEMPLATE.is_file():
        shutil.copyfile(VALIDATION_INDEX_TEMPLATE, idx_file)
    return val_dir


def _safe_js_json(payload: Any) -> str:
    raw = json.dumps(payload, indent=2, ensure_ascii=True)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e")


def generate_app(
    review_yaml: Path,
    *,
    repo: Path | None = None,
    output_dir: Path | None = None,
    reviewer_name: str | None = None,
    reviewer_email: str | None = None,
    skip_validate: bool = False,
    ensure_val_dir: bool = False,
) -> Path:
    """Generate offline HTML review app into `<target>/build/air/`."""
    yaml_path = review_yaml.resolve()
    if not yaml_path.is_file():
        raise FileNotFoundError(f"Review YAML not found: {yaml_path}")

    yaml_text = yaml_path.read_text(encoding="utf-8")
    try:
        yaml_data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Malformed YAML in {yaml_path}: {exc}") from exc
    if not isinstance(yaml_data, dict):
        raise TypeError("Review YAML root must be a mapping.")

    if not skip_validate:
        validator = _load_validator()
        findings = validator.validate_review_data(yaml_data)
        if findings:
            details = "; ".join(
                f"{f.location} [{f.code}]: {f.message}" for f in findings
            )
            raise ValueError(f"Review YAML validation failed: {details}")

    target_repo = (
        repo.resolve() if repo is not None else infer_repo_root(yaml_path)
    )
    out_dir = (
        output_dir.resolve()
        if output_dir is not None
        else (target_repo / "build" / "air")
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    if ensure_val_dir:
        ensure_validation_dir(target_repo)

    git_reviewer = resolve_git_reviewer(
        target_repo,
        yaml_data,
        name_override=reviewer_name,
        email_override=reviewer_email,
    )

    for fname in STATIC_ASSETS:
        src = TEMPLATE_APP_DIR / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing template asset: {src}")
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
    }
    data_js = (
        "// Generated disposable AIR review payload — do not commit.\n"
        f"window.AIR_BOOTSTRAP = {_safe_js_json(bootstrap)};\n"
    )
    (out_dir / "review-data.js").write_text(data_js, encoding="utf-8")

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
    args = parser.parse_args(argv)

    try:
        index_path = generate_app(
            args.review_yaml,
            repo=args.repo,
            output_dir=args.output,
            reviewer_name=args.reviewer_name,
            reviewer_email=args.reviewer_email,
            skip_validate=args.skip_validate,
            ensure_val_dir=args.ensure_validation_dir,
        )
    except (FileNotFoundError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Generated offline AIR review app: {index_path}")
    print(f"Target YAML directory: {TARGET_YAML_DIR}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
