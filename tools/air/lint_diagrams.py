#!/usr/bin/env python3
##
# @file     lint_diagrams.py
# @brief    Lint AIR review Mermaid diagrams with the offline renderer
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Extract and lint Mermaid diagrams in an AIR Review YAML file."""

# need:: COMP_APP_0001

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
MERMAID_JS = REPO_ROOT / "assets" / "templates" / "app" / "mermaid-offline.js"
NODE_TIMEOUT_SECONDS = 60
MISSING_NODE_MESSAGE = (
    "Node.js is required for Mermaid diagram linting (--strict-app). "
    "Install Node.js and retry."
)


@dataclass(frozen=True)
class DiagramRef:
    """One Mermaid diagram source extracted from a review document."""

    location: str
    diagram_id: str | None
    source: str


@dataclass(frozen=True)
class LintFinding:
    """One Mermaid lint diagnostic reported for a diagram location."""

    location: str
    diagram_id: str | None
    code: str
    severity: str
    message: str
    line: int | None


def iter_review_diagrams(yaml_data: dict[str, Any]) -> list[DiagramRef]:
    """Return all Mermaid diagrams in review location order."""
    refs: list[DiagramRef] = []

    project = yaml_data.get("project")
    if isinstance(project, dict):
        diagrams = project.get("diagrams")
        if isinstance(diagrams, list):
            for idx, diag in enumerate(diagrams):
                if isinstance(diag, dict) and isinstance(
                    diag.get("mermaid"), str
                ):
                    diagram_id = diag.get("id")
                    refs.append(
                        DiagramRef(
                            f"project.diagrams[{idx}].mermaid",
                            diagram_id if isinstance(diagram_id, str) else None,
                            diag["mermaid"],
                        )
                    )

    decisions = yaml_data.get("decisions")
    if isinstance(decisions, list):
        for didx, dec in enumerate(decisions):
            if not isinstance(dec, dict):
                continue
            diagrams = dec.get("diagrams")
            if isinstance(diagrams, list):
                for gidx, diag in enumerate(diagrams):
                    if isinstance(diag, dict) and isinstance(
                        diag.get("mermaid"), str
                    ):
                        diagram_id = diag.get("id")
                        refs.append(
                            DiagramRef(
                                f"decisions[{didx}].diagrams[{gidx}].mermaid",
                                diagram_id
                                if isinstance(diagram_id, str)
                                else None,
                                diag["mermaid"],
                            )
                        )
            comp = dec.get("architecture_comparison")
            if isinstance(comp, dict):
                for key in ("existing", "recommended", "alternative"):
                    profile = comp.get(key)
                    if isinstance(profile, dict) and isinstance(
                        profile.get("diagram_mermaid"), str
                    ):
                        refs.append(
                            DiagramRef(
                                f"decisions[{didx}].architecture_comparison."
                                f"{key}.diagram_mermaid",
                                None,
                                profile["diagram_mermaid"],
                            )
                        )

    walkthroughs = yaml_data.get("code_walkthroughs")
    if isinstance(walkthroughs, list):
        for widx, cw in enumerate(walkthroughs):
            if not isinstance(cw, dict):
                continue
            diagrams = cw.get("diagrams")
            if isinstance(diagrams, list):
                for gidx, diag in enumerate(diagrams):
                    if isinstance(diag, dict) and isinstance(
                        diag.get("mermaid"), str
                    ):
                        diagram_id = diag.get("id")
                        refs.append(
                            DiagramRef(
                                f"code_walkthroughs[{widx}].diagrams[{gidx}]"
                                ".mermaid",
                                diagram_id
                                if isinstance(diagram_id, str)
                                else None,
                                diag["mermaid"],
                            )
                        )

    return refs


def lint_mermaid_sources(
    sources: list[tuple[str, str]],
) -> dict[str, dict[str, Any]]:
    """Run the Node.js offline Mermaid linter for location/source pairs."""
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError(MISSING_NODE_MESSAGE)
    payload = {
        "sources": [
            {"id": location, "source": source} for location, source in sources
        ]
    }
    try:
        proc = subprocess.run(
            [node_bin, str(MERMAID_JS)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=NODE_TIMEOUT_SECONDS,
            check=False,
        )
    except (FileNotFoundError, PermissionError, OSError) as exc:
        raise RuntimeError(MISSING_NODE_MESSAGE) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "Mermaid diagram linter failed: timed out after "
            f"{NODE_TIMEOUT_SECONDS} seconds."
        ) from exc

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        if not detail:
            detail = f"exit status {proc.returncode}"
        raise RuntimeError(f"Mermaid diagram linter failed: {detail}")
    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Mermaid diagram linter failed: invalid JSON output ({exc})."
        ) from exc
    if not isinstance(parsed, dict) or not isinstance(
        parsed.get("results"), dict
    ):
        raise RuntimeError(  # noqa: TRY004
            "Mermaid diagram linter failed: missing results object."
        )
    return parsed["results"]


def lint_review_diagrams(yaml_data: dict[str, Any]) -> list[LintFinding]:
    """Lint every Mermaid diagram in a parsed AIR Review document."""
    refs = iter_review_diagrams(yaml_data)
    results = lint_mermaid_sources([(ref.location, ref.source) for ref in refs])
    findings: list[LintFinding] = []
    for ref in refs:
        result = results.get(ref.location) or {}
        diagnostics = result.get("diagnostics") or []
        for diag in diagnostics:
            if not isinstance(diag, dict):
                continue
            line = diag.get("line")
            findings.append(
                LintFinding(
                    location=ref.location,
                    diagram_id=ref.diagram_id,
                    code=str(diag.get("code", "")),
                    severity=str(diag.get("severity", "error")),
                    message=str(diag.get("message", "")),
                    line=line if isinstance(line, int) else None,
                )
            )
    return findings


def _format_finding(finding: LintFinding) -> str:
    prefix = finding.location
    if finding.diagram_id:
        prefix += f" ({finding.diagram_id})"
    suffix = f" (line {finding.line})" if finding.line is not None else ""
    return (
        f"{prefix}: [{finding.code}] ({finding.severity}) "
        f"{finding.message}{suffix}"
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning 0 (ok), 1 (error finding), or 2 (error)."""
    parser = argparse.ArgumentParser(
        description="Lint Mermaid diagrams in an AIR Review YAML file."
    )
    parser.add_argument("review_yaml", type=Path, help="Path to review YAML.")
    args = parser.parse_args(argv)

    try:
        data = yaml.safe_load(args.review_yaml.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError("Review YAML root must be a mapping.")
        findings = lint_review_diagrams(data)
    except (
        OSError,
        yaml.YAMLError,
        ValueError,
        TypeError,
        RuntimeError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    for finding in findings:
        print(_format_finding(finding))
    if not findings:
        print(f"OK: {args.review_yaml}")
    return 1 if any(f.severity == "error" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
