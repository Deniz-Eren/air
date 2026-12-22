##
# @file     test_html_app.py
# @brief    Unit and Node.js integration tests for the offline AIR HTML app
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for tools/air/generate_app.py and assets/templates/app/*.js."""

# need:: VER_APP_0005
# need:: VER_APP_0006

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

import generate_app as generate_app_mod
import lint_diagrams
from generate_app import (
    check_browser_yaml_compatibility,
    create_review_server,
    find_unsupported_mermaid_diagrams,
    format_display_path,
    generate_app,
)
from generate_app import main as generate_app_main
from validate_review import compute_content_sha256, validate_review_data

APP_TPL_DIR = ROOT / "assets" / "templates" / "app"
SAMPLE_YAML = ROOT / "assets" / "examples" / "sample-review.yaml"
STARTER_YAML = ROOT / "assets" / "templates" / "questionnaire-starter.yaml"
NODE_AVAILABLE = shutil.which("node") is not None


def _run_node(script: str, payload: dict | None = None) -> dict:
    node_bin = shutil.which("node")
    if not node_bin:
        raise unittest.SkipTest("node is not installed in PATH")
    proc = subprocess.run(
        [node_bin, "-e", script],
        input=json.dumps(payload or {}),
        text=True,
        capture_output=True,
        check=False,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node script failed ({proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _sample_with_walkthrough() -> dict:
    data = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
    data["review_evolution"]["expansion_requests"].append(
        {
            "id": "AIR-EXP-002",
            "type": "drill_down_code",
            "kind": "investigation",
            "priority": "high",
            "target": {
                "domain": "system_architecture",
                "section": "core_topology",
                "question_id": "ARCH-001",
                "code_targets": [
                    {
                        "path": "src/runtime/event_loop.cpp",
                        "symbol": "EventLoop::step",
                        "lines": "84-119",
                        "kind": "method",
                    }
                ],
            },
            "request": {
                "title": "Walk through EventLoop::step",
                "description": "Explain blocking flush path line by line.",
                "drill_down_mode": "line_by_line",
            },
            "requested_actions": ["generate_code_walkthrough"],
            "created_at": "2026-12-13T10:35:00Z",
            "processing": {
                "status": "resolved",
                "agent_response": "Added AIR-CW-001.",
                "resolved_in_version": "1.0",
            },
            "review_impact": {
                "questionnaire_update_required": True,
                "existing_answers_must_be_preserved": True,
                "new_questions_require_approval": True,
            },
        }
    )
    data["code_walkthroughs"] = [
        {
            "id": "AIR-CW-001",
            "title": "EventLoop::step blocking flush walkthrough",
            "mode": "line_by_line",
            "expansion_request_id": "AIR-EXP-002",
            "summary": "Walks through UDP read and inline SQLite commit.",
            "targets": [
                {
                    "path": "src/runtime/event_loop.cpp",
                    "symbol": "EventLoop::step",
                    "lines": "84-119",
                    "kind": "method",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "diagrams": [
                {
                    "id": "DIAG-CW-001",
                    "title": "Inline flush call flow",
                    "type": "sequence",
                    "mermaid": (
                        "sequenceDiagram\n"
                        "  participant Loop as EventLoop\n"
                        "  participant Store as SqliteStore\n"
                        "  Loop->>Store: flush(batch)\n"
                        "  Store-->>Loop: commit ok\n"
                    ),
                }
            ],
            "annotations": [
                {
                    "id": "ANN-001",
                    "path": "src/runtime/event_loop.cpp",
                    "symbol": "EventLoop::step",
                    "lines": "95-102",
                    "code": "store_.flush(batch_);",
                    "explanation": "Blocks UDP reader thread until fsync.",
                    "observations": ["No bounded queue between stages."],
                    "alternatives": ["Push batch to bounded ring buffer."],
                    "related_decision_id": "ARCH-001",
                    "approval_status": "pending",
                    "approvals": [],
                    "comments": [],
                }
            ],
            "options": [
                {
                    "id": "opt_ring_queue",
                    "label": "Bounded ring queue",
                    "summary": "Move flush to dedicated writer thread.",
                    "advantages": ["Zero socket stall on disk flush."],
                    "disadvantages": ["Adds thread shutdown coordination."],
                    "consequences": "Requires CONC-001 synchronization.",
                }
            ],
            "lifecycle": {
                "review_status": "unreviewed",
                "approval_status": "pending",
                "approved_in_version": None,
            },
            "approvals": [],
            "comments": [],
        }
    ]
    return data


@contextlib.contextmanager
def _isolated_git_env(*, no_global: bool = False):
    """Strip inherited git hook/CLI config env vars during temp-repo tests."""
    saved = dict(os.environ)
    for key in list(os.environ):
        if key in {
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "GIT_CONFIG_PARAMETERS",
            "GIT_CONFIG_COUNT",
        } or key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            os.environ.pop(key, None)
    if no_global:
        os.environ["GIT_CONFIG_GLOBAL"] = "/dev/null"
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _parse_html_elements(html_text: str) -> dict[str, dict]:
    """Parse HTML elements with id attributes and direct children metadata."""

    class _Collector(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.by_id: dict[str, dict] = {}
            self.stack: list[dict] = []

        def handle_starttag(
            self, tag: str, attrs: list[tuple[str, str | None]]
        ) -> None:
            attr_map = {k: v for k, v in attrs}
            classes = [c for c in (attr_map.get("class") or "").split() if c]
            node = {
                "tag": tag.lower(),
                "id": attr_map.get("id") or "",
                "classes": classes,
                "hidden": "hidden" in attr_map,
                "child_tags": [],
                "direct_text": [],
            }
            if self.stack:
                self.stack[-1]["child_tags"].append(tag.lower())
            if node["id"]:
                self.by_id[node["id"]] = node
            if tag.lower() not in {
                "area",
                "base",
                "br",
                "col",
                "embed",
                "hr",
                "img",
                "input",
                "link",
                "meta",
                "param",
                "source",
                "track",
                "wbr",
            }:
                self.stack.append(node)

        def handle_endtag(self, tag: str) -> None:
            for idx in range(len(self.stack) - 1, -1, -1):
                if self.stack[idx]["tag"] == tag.lower():
                    del self.stack[idx:]
                    break

        def handle_data(self, data: str) -> None:
            if self.stack and data.strip():
                self.stack[-1]["direct_text"].append(data.strip())

    parser = _Collector()
    parser.feed(html_text)
    return parser.by_id


def _parse_top_level_css_rules(css_text: str) -> list[dict]:
    """Parse top-level CSS rules (excluding @media) for cascade resolution."""
    cleaned = re.sub(r"/\*.*?\*/", "", css_text, flags=re.DOTALL)
    rules: list[dict] = []
    idx = 0
    order = 0
    length = len(cleaned)
    while idx < length:
        while idx < length and cleaned[idx].isspace():
            idx += 1
        if idx >= length:
            break
        brace = cleaned.find("{", idx)
        if brace == -1:
            break
        header = cleaned[idx:brace].strip()
        depth = 1
        pos = brace + 1
        while pos < length and depth > 0:
            if cleaned[pos] == "{":
                depth += 1
            elif cleaned[pos] == "}":
                depth -= 1
            pos += 1
        body = cleaned[brace + 1 : pos - 1]
        idx = pos
        if header.startswith("@"):
            continue
        decls: list[tuple[str, str, bool]] = []
        for raw_decl in body.split(";"):
            raw_decl = raw_decl.strip()
            if ":" not in raw_decl:
                continue
            prop, val = raw_decl.split(":", 1)
            prop = prop.strip().lower()
            val = val.strip()
            important = bool(re.search(r"!important\s*$", val, re.IGNORECASE))
            if important:
                val = re.sub(
                    r"\s*!important\s*$", "", val, flags=re.IGNORECASE
                ).strip()
            decls.append((prop, val, important))
        for sel in header.split(","):
            sel = sel.strip()
            if sel:
                rules.append({"selector": sel, "decls": decls, "order": order})
                order += 1
    return rules


def _match_simple_selector(
    selector: str,
    *,
    tag: str,
    elem_id: str,
    classes: list[str],
    hidden: bool,
) -> tuple[int, int, int] | None:
    """Match a simple compound selector and return CSS specificity."""
    if any(ch in selector for ch in (" ", ">", "+", "~", ":")):
        return None
    if selector == "*":
        return (0, 0, 0)
    tokens = re.findall(
        r"#[a-zA-Z0-9_-]+|\.[a-zA-Z0-9_-]+|\[[^\]]+\]|[a-zA-Z][a-zA-Z0-9_-]*",
        selector,
    )
    if "".join(tokens) != selector:
        return None
    ids = 0
    cls_attr = 0
    tags = 0
    for tok in tokens:
        if tok.startswith("#"):
            if tok[1:] != elem_id:
                return None
            ids += 1
        elif tok.startswith("."):
            if tok[1:] not in classes:
                return None
            cls_attr += 1
        elif tok.startswith("["):
            inner = tok[1:-1].strip()
            if inner == "hidden":
                if not hidden:
                    return None
                cls_attr += 1
            else:
                return None
        else:
            if tok.lower() != tag.lower():
                return None
            tags += 1
    return (ids, cls_attr, tags)


def _resolve_css_properties(
    rules: list[dict],
    *,
    tag: str,
    elem_id: str = "",
    classes: list[str] | None = None,
    hidden: bool = False,
) -> dict[str, str]:
    """Compute cascaded CSS properties for a single element."""
    cls_list = classes or []
    winners: dict[str, tuple[tuple[int, int, int, int, int], str]] = {}
    for rule in rules:
        spec = _match_simple_selector(
            rule["selector"],
            tag=tag,
            elem_id=elem_id,
            classes=cls_list,
            hidden=hidden,
        )
        if spec is None:
            continue
        for prop, val, important in rule["decls"]:
            rank = (1 if important else 0, *spec, rule["order"])
            prev = winners.get(prop)
            if prev is None or rank >= prev[0]:
                winners[prop] = (rank, val)
    return {k: v for k, (_, v) in winners.items()}


def _vertical_padding_px(padding_val: str) -> float:
    """Return top + bottom padding in pixels from a CSS shorthand value."""
    parts = [float(p[:-2]) for p in padding_val.split() if p.endswith("px")]
    if len(parts) == 1:
        return parts[0] * 2.0
    if len(parts) == 2:
        return parts[0] * 2.0
    if len(parts) in (3, 4):
        return parts[0] + parts[2]
    raise AssertionError(f"Unexpected padding value: {padding_val!r}")


class HtmlAppGeneratorTests(unittest.TestCase):
    """Verify generate_app.py output in build/air/, Git identity, and safety."""

    def test_generates_offline_app_in_build_air_with_git_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target-proj"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)

            with _isolated_git_env():
                subprocess.run(
                    ["git", "init", str(repo)],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo),
                        "config",
                        "user.name",
                        "Ada Lovelace",
                    ],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo),
                        "config",
                        "user.email",
                        "ada@example.org",
                    ],
                    check=True,
                    capture_output=True,
                )

                index_path = generate_app(yaml_path, ensure_val_dir=True)
            self.assertEqual(
                index_path, (repo / "build" / "air" / "index.html").resolve()
            )
            self.assertTrue((val_dir / "index.md").is_file())
            self.assertIn(
                "`air`", (val_dir / "index.md").read_text(encoding="utf-8")
            )

            out_dir = repo / "build" / "air"
            for fname in (
                "index.html",
                "styles.css",
                "yaml-codec.js",
                "mermaid-offline.js",
                "state.js",
                "app.js",
                "review-data.js",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"Missing {fname}")

            html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertNotRegex(html, r'(?:src|href)\s*=\s*["\']https?://')
            self.assertIn("docs/70-validation/air/", html)

            data_js = (out_dir / "review-data.js").read_text(encoding="utf-8")
            m = re.search(
                r"window\.AIR_BOOTSTRAP\s*=\s*(\{.*\});", data_js, re.DOTALL
            )
            self.assertIsNotNone(m)
            boot = json.loads(m.group(1))
            self.assertEqual(boot["targetYamlDir"], "docs/70-validation/air")
            self.assertEqual(boot["sourceFilename"], "air-review-v1.0.yaml")
            self.assertEqual(
                boot["gitReviewer"],
                {"name": "Ada Lovelace", "email": "ada@example.org"},
            )
            self.assertIn("pulse-telemetry", boot["reviewYaml"])

    def test_generator_rejects_invalid_yaml_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.yaml"
            bad.write_text("schema_version: '1.0.0'\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                generate_app(bad)
            rc = generate_app_main([str(bad)])
            self.assertEqual(rc, 1)

            malformed = Path(tmp) / "malformed.yaml"
            malformed.write_text("review: [unclosed\n", encoding="utf-8")
            rc_bad = generate_app_main([str(malformed)])
            self.assertEqual(rc_bad, 1)

            missing = Path(tmp) / "does-not-exist.yaml"
            with self.assertRaises(FileNotFoundError):
                generate_app(missing)
            self.assertEqual(generate_app_main([str(missing)]), 1)

            non_map = Path(tmp) / "list.yaml"
            non_map.write_text("- item1\n- item2\n", encoding="utf-8")
            with self.assertRaises(TypeError):
                generate_app(non_map)
            self.assertEqual(generate_app_main([str(non_map)]), 1)

    def test_generator_cli_options_and_yaml_reviewer_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "plain-repo"
            repo.mkdir()
            custom_out = Path(tmp) / "custom-out"
            bad = Path(tmp) / "minimal.yaml"
            bad.write_text(
                "review:\n"
                "  reviewer:\n"
                "    name: Fallback User\n"
                "    email: fallback@example.com\n",
                encoding="utf-8",
            )
            with _isolated_git_env(no_global=True):
                rc = generate_app_main(
                    [
                        str(bad),
                        "--repo",
                        str(repo),
                        "--output",
                        str(custom_out),
                        "--skip-validate",
                    ]
                )

            self.assertEqual(rc, 0)
            data_js = (custom_out / "review-data.js").read_text(
                encoding="utf-8"
            )
            m = re.search(
                r"window\.AIR_BOOTSTRAP\s*=\s*(\{.*\});", data_js, re.DOTALL
            )
            self.assertIsNotNone(m)
            boot = json.loads(m.group(1))
            self.assertEqual(
                boot["gitReviewer"],
                {"name": "Fallback User", "email": "fallback@example.com"},
            )

    def test_all_js_templates_pass_node_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            raise unittest.SkipTest("node is not installed in PATH")
        for js_file in sorted(APP_TPL_DIR.glob("*.js")):
            proc = subprocess.run(
                [node_bin, "--check", str(js_file)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"JS syntax error in {js_file.name}: {proc.stderr}",
            )

    def test_generator_escapes_script_tags_and_supports_cli_overrides(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "proj"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            data = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
            data["project"]["summary"] = "Check </script><script>alert(1)"
            yaml_path = val_dir / "air-review-v1.0.yaml"
            yaml_path.write_text(
                yaml.safe_dump(data, sort_keys=False), encoding="utf-8"
            )

            rc = generate_app_main(
                [
                    str(yaml_path),
                    "--reviewer-name",
                    "Grace Hopper",
                    "--reviewer-email",
                    "grace@example.org",
                ]
            )
            self.assertEqual(rc, 0)
            data_js = (repo / "build" / "air" / "review-data.js").read_text(
                encoding="utf-8"
            )
            self.assertNotIn("</script>", data_js)
            self.assertIn("\\u003c/script\\u003e", data_js)
            self.assertIn("Grace Hopper", data_js)
            self.assertIn("grace@example.org", data_js)

    def test_templates_enforce_80_column_limit_and_ui_hooks(self) -> None:
        for path in sorted(APP_TPL_DIR.iterdir()):
            if not path.is_file():
                continue
            for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                self.assertLessEqual(
                    len(line),
                    80,
                    f"{path.name}:{lineno} exceeds 80 columns ({len(line)})",
                )

        app_js = (APP_TPL_DIR / "app.js").read_text(encoding="utf-8")
        for token in (
            "localStorage",
            "indexedDB",
            "showSaveFilePicker",
            "showOpenFilePicker",
            "startIn",
            "btn-save",
            "saveEndpoint",
            "data-drilldown-ev",
            "data-raaml-fta-dec",
            "data-raaml-fmea-ev",
            "openDrillDownModal",
            "openRaamlFtaModal",
            "openRaamlFmeaModal",
            "btn-open-raaml-fta",
            "btn-open-raaml-fmea",
            "exp-raaml-fta-panel",
            "exp-raaml-fmea-panel",
            "code_walkthroughs",
            "freezeReview",
            "data-cat-filter",
            "aria-selected",
            "categoryProgress",
            "Review Category Separation",
            "getDecisionScope",
            "Upstream Feedback Only",
            "btn-export-manifest",
            "exp-kind",
            "exp-outputs",
            "Agent response:",
            "Change Report",
        ):
            self.assertIn(token, app_js)
        self.assertRegex(app_js, r'["\s]decision-ref["\s]')
        self.assertIn("decision-ref-approved", app_js)
        self.assertIn("data-air-target-id", app_js)

        index_html = (APP_TPL_DIR / "index.html").read_text(encoding="utf-8")
        for tab in (
            'id="btn-save"',
            'role="tab"',
            'aria-selected="true"',
            'aria-selected="false"',
            'data-cat-filter="all"',
            'data-cat-filter="project_content"',
            'data-cat-filter="project_integration"',
            'data-cat-filter="project_scaffolding"',
        ):
            self.assertIn(tab, index_html)

        styles_css = (APP_TPL_DIR / "styles.css").read_text(encoding="utf-8")
        defined_vars = set(re.findall(r"(--[a-z0-9-]+)\s*:", styles_css))
        used_vars = set(re.findall(r"var\((--[a-z0-9-]+)\)", styles_css))
        self.assertEqual(
            used_vars - defined_vars,
            set(),
            f"Undefined CSS vars in styles.css: {used_vars - defined_vars}",
        )
        defined_pills = set(re.findall(r"\.(pill-[a-z0-9-]+)\b", styles_css))
        used_pills = set(re.findall(r"\b(pill-[a-z0-9-]+)\b", app_js))
        self.assertEqual(
            used_pills - defined_pills,
            set(),
            f"Undefined pill classes in app.js: {used_pills - defined_pills}",
        )
        self.assertRegex(styles_css, r"(?m)^\.decision-ref \{$")
        self.assertRegex(
            styles_css,
            r"(?m)^\.decision-ref\.decision-ref-approved \{$",
        )
        self.assertRegex(styles_css, r"(?m)^\.warning-box-approved \{$")
        warning_rule = re.search(
            r"(?ms)^\.warning-box-approved \{\n(.*?)^\}", styles_css
        )
        self.assertIsNotNone(warning_rule)
        self.assertIn("background: var(--success-bg);", warning_rule.group(1))
        self.assertIn("border-color: var(--success);", warning_rule.group(1))
        self.assertIn("color: var(--success);", warning_rule.group(1))

    def test_hidden_banner_css_cascade_and_compact_freeze_banner(self) -> None:
        html_text = (APP_TPL_DIR / "index.html").read_text(encoding="utf-8")
        css_text = (APP_TPL_DIR / "styles.css").read_text(encoding="utf-8")
        elements = _parse_html_elements(html_text)
        rules = _parse_top_level_css_rules(css_text)

        # Verify banner markup starts hidden and has expected banner classes.
        freeze_el = elements["freeze-banner"]
        recovery_el = elements["recovery-banner"]
        self.assertTrue(freeze_el["hidden"])
        self.assertTrue(recovery_el["hidden"])
        self.assertIn("banner", freeze_el["classes"])
        self.assertIn("banner-frozen", freeze_el["classes"])
        self.assertIn("banner", recovery_el["classes"])
        self.assertIn("banner-info", recovery_el["classes"])

        # Generic [hidden] rule must hide any element, not only .banner.
        generic_hidden = _resolve_css_properties(rules, tag="div", hidden=True)
        self.assertEqual(generic_hidden.get("display"), "none")

        # [hidden] must override display: flex on .banner and .modal-backdrop.
        for el_id in ("freeze-banner", "recovery-banner", "modal-backdrop"):
            el = elements[el_id]
            hidden_props = _resolve_css_properties(
                rules,
                tag=el["tag"],
                elem_id=el["id"],
                classes=el["classes"],
                hidden=True,
            )
            shown_props = _resolve_css_properties(
                rules,
                tag=el["tag"],
                elem_id=el["id"],
                classes=el["classes"],
                hidden=False,
            )
            self.assertEqual(
                hidden_props.get("display"),
                "none",
                f"#{el_id}[hidden] must resolve to display: none",
            )
            self.assertEqual(
                shown_props.get("display"),
                "flex",
                f"#{el_id} without hidden must resolve to display: flex",
            )

        toast_el = elements["toast"]
        self.assertTrue(toast_el["hidden"])
        toast_hidden = _resolve_css_properties(
            rules,
            tag=toast_el["tag"],
            elem_id=toast_el["id"],
            classes=toast_el["classes"],
            hidden=True,
        )
        self.assertEqual(toast_hidden.get("display"), "none")

        # #freeze-banner must be smaller than a standard .banner when shown.
        body_props = _resolve_css_properties(rules, tag="body")
        banner_props = _resolve_css_properties(
            rules, tag="div", classes=["banner"], hidden=False
        )
        freeze_props = _resolve_css_properties(
            rules,
            tag=freeze_el["tag"],
            elem_id=freeze_el["id"],
            classes=freeze_el["classes"],
            hidden=False,
        )
        self.assertLess(
            _vertical_padding_px(freeze_props["padding"]),
            _vertical_padding_px(banner_props["padding"]),
        )
        self.assertLessEqual(_vertical_padding_px(freeze_props["padding"]), 12)
        self.assertLess(
            float(freeze_props["font-size"].removesuffix("px")),
            float(banner_props["font-size"].removesuffix("px")),
        )
        self.assertLess(
            float(freeze_props["line-height"]),
            float(body_props["line-height"]),
        )
        self.assertLessEqual(float(freeze_props["line-height"]), 1.35)
        self.assertEqual(freeze_props.get("justify-content"), "flex-start")
        # Inline content wrapped in a single element avoids flex-item splits.
        self.assertEqual(freeze_el["child_tags"], ["span"])
        self.assertEqual(freeze_el["direct_text"], [])

    def test_serve_mode_http_saves_to_validation_dir_and_keeps_offline(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target-proj"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)

            index_path = generate_app(yaml_path, ensure_val_dir=True)
            out_dir = index_path.parent

            # Offline bundle on disk must never contain server endpoints/tokens.
            disk_boot = (out_dir / "review-data.js").read_text(encoding="utf-8")
            self.assertNotIn("saveEndpoint", disk_boot)
            self.assertNotIn("saveToken", disk_boot)

            server, token = create_review_server(out_dir, val_dir, port=0)
            host, port = server.server_address[:2]
            self.assertEqual(host, "127.0.0.1")
            self.assertGreater(port, 0)
            base_url = f"http://{host}:{port}"

            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"{base_url}/") as resp:
                    self.assertEqual(resp.status, 200)
                    html = resp.read().decode("utf-8")
                    self.assertIn('id="btn-save"', html)

                with urllib.request.urlopen(
                    f"{base_url}/review-data.js"
                ) as resp:
                    self.assertEqual(resp.status, 200)
                    served_boot = resp.read().decode("utf-8")
                    self.assertIn(
                        'window.AIR_BOOTSTRAP.saveEndpoint = "/api/save";',
                        served_boot,
                    )
                    self.assertIn(
                        f'window.AIR_BOOTSTRAP.saveToken = "{token}";',
                        served_boot,
                    )

                # Valid POST /api/save writes directly into validation dir.
                updated_data = yaml.safe_load(
                    yaml_path.read_text(encoding="utf-8")
                )
                updated_data["project"]["summary"] = (
                    "Saved directly via 127.0.0.1 HTTP serve mode."
                )
                updated_yaml = yaml.safe_dump(updated_data, sort_keys=False)
                req = urllib.request.Request(
                    f"{base_url}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": updated_yaml,
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json; charset=utf-8",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    body = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(
                        body,
                        {
                            "ok": True,
                            "filename": "air-review-v1.0.yaml",
                            "path": (
                                "docs/70-validation/air/air-review-v1.0.yaml"
                            ),
                        },
                    )
                self.assertEqual(
                    yaml_path.read_text(encoding="utf-8"), updated_yaml
                )

                # Disk review-data.js refreshes YAML while staying offline-safe.
                refreshed_disk = (out_dir / "review-data.js").read_text(
                    encoding="utf-8"
                )
                self.assertIn(
                    "Saved directly via 127.0.0.1 HTTP serve mode.",
                    refreshed_disk,
                )
                self.assertNotIn("saveEndpoint", refreshed_disk)
                self.assertNotIn("saveToken", refreshed_disk)

                # Reject missing or invalid token with 403.
                bad_tok = urllib.request.Request(
                    f"{base_url}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": updated_yaml,
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": "wrong-token",
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_tok)
                self.assertEqual(ctx.exception.code, 403)

                # Reject non-127.0.0.1 Host header on GET and POST (DNS guard).
                bad_host = urllib.request.Request(
                    f"{base_url}/",
                    headers={"Host": "evil.example"},
                    method="GET",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_host)
                self.assertEqual(ctx.exception.code, 403)

                bad_post_host = urllib.request.Request(
                    f"{base_url}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": updated_yaml,
                        }
                    ).encode("utf-8"),
                    headers={
                        "Host": "evil.example",
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_post_host)
                self.assertEqual(ctx.exception.code, 403)

                # Reject oversized POST payload with 413.
                with mock.patch.object(generate_app_mod, "MAX_SAVE_BYTES", 64):
                    big_req = urllib.request.Request(
                        f"{base_url}/api/save",
                        data=b"x" * 128,
                        headers={
                            "Content-Type": "application/json",
                            "X-AIR-Token": token,
                        },
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(big_req)
                    self.assertEqual(ctx.exception.code, 413)

                # Reject path traversal and non-YAML filenames with 400.
                for bad_name in (
                    "../escape.yaml",
                    "nested/file.yaml",
                    "/tmp/abs.yaml",
                    "notes.txt",
                    "..yaml",
                ):
                    bad_req = urllib.request.Request(
                        f"{base_url}/api/save",
                        data=json.dumps(
                            {"filename": bad_name, "yaml": updated_yaml}
                        ).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "X-AIR-Token": token,
                        },
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(bad_req)
                    self.assertEqual(ctx.exception.code, 400)
                self.assertFalse((repo / "docs" / "escape.yaml").exists())

                # Reject writing through a symbolic link inside validation dir.
                outside = Path(tmp) / "outside.yaml"
                outside.write_text("original\n", encoding="utf-8")
                symlink_path = val_dir / "linked.yaml"
                symlink_path.symlink_to(outside)
                sym_req = urllib.request.Request(
                    f"{base_url}/api/save",
                    data=json.dumps(
                        {"filename": "linked.yaml", "yaml": updated_yaml}
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(sym_req)
                self.assertEqual(ctx.exception.code, 400)
                self.assertEqual(
                    outside.read_text(encoding="utf-8"), "original\n"
                )

                # Reject schema-invalid YAML when validation is enabled.
                inv_req = urllib.request.Request(
                    f"{base_url}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": "schema_version: '1.0.0'\n",
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(inv_req)
                self.assertEqual(ctx.exception.code, 400)

                # Reject empty body, invalid JSON, non-object JSON, blank yaml,
                # malformed YAML, and non-map YAML with 400.
                for raw_payload in (
                    b"",
                    b"{not-valid-json",
                    b"[]",
                    json.dumps(
                        {"filename": "air-review-v1.0.yaml", "yaml": "   "}
                    ).encode("utf-8"),
                    json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": "review: [unclosed\n",
                        }
                    ).encode("utf-8"),
                    json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": "- item1\n- item2\n",
                        }
                    ).encode("utf-8"),
                ):
                    bad_body_req = urllib.request.Request(
                        f"{base_url}/api/save",
                        data=raw_payload,
                        headers={
                            "Content-Type": "application/json",
                            "X-AIR-Token": token,
                        },
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(bad_body_req)
                    self.assertEqual(ctx.exception.code, 400)

                # Reject unknown POST endpoints, traversal, and GET symlinks.
                unknown_post = urllib.request.Request(
                    f"{base_url}/api/unknown",
                    data=b"{}",
                    headers={"X-AIR-Token": token},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(unknown_post)
                self.assertEqual(ctx.exception.code, 404)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base_url}/../index.md")
                self.assertEqual(ctx.exception.code, 404)

                secret_outside = Path(tmp) / "secret.txt"
                secret_outside.write_text("secret\n", encoding="utf-8")
                (out_dir / "leak.txt").symlink_to(secret_outside)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base_url}/leak.txt")
                self.assertEqual(ctx.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_serve_cli_flag_and_invalid_port_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "cli-serve"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)

            with mock.patch.object(
                generate_app_mod, "serve_app", return_value=0
            ) as mocked_serve:
                rc = generate_app_main([str(yaml_path), "--serve"])
            self.assertEqual(rc, 0)
            mocked_serve.assert_called_once_with(
                (repo / "build" / "air").resolve(),
                val_dir.resolve(),
                port=0,
                repo=None,
                skip_validate=False,
                strict_app=False,
            )
            self.assertTrue((val_dir / "index.md").is_file())

            rc_bad_port = generate_app_main(
                [str(yaml_path), "--serve", "--port", "70000"]
            )
            self.assertEqual(rc_bad_port, 1)

            # Verify --repo and --strict-app are forwarded to serve_app
            for rel, count in (
                ("CMakeLists.txt", 50),
                ("src/runtime/event_loop.cpp", 200),
                ("src/runtime/metrics.hpp", 100),
                ("src/parser/json_frame.cpp", 120),
                ("src/storage/sqlite_store.cpp", 140),
                ("docs/architecture.md", 60),
                ("docs/storage.md", 60),
            ):
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(
                    "\n".join(f"// line {i}" for i in range(1, count + 1))
                    + "\n",
                    encoding="utf-8",
                )
            with mock.patch.object(
                generate_app_mod, "serve_app", return_value=0
            ) as mocked_serve_strict:
                rc_strict = generate_app_main(
                    [
                        str(yaml_path),
                        "--repo",
                        str(repo),
                        "--strict-app",
                        "--serve",
                        "--port",
                        "8088",
                    ]
                )
            self.assertEqual(rc_strict, 0)
            mocked_serve_strict.assert_called_once_with(
                (repo / "build" / "air").resolve(),
                val_dir.resolve(),
                port=8088,
                repo=repo,
                skip_validate=False,
                strict_app=True,
            )

    def test_generator_auto_validates_repo_evidence_when_repo_set(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "evidence-repo"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)

            # Without cited files, --repo fails automatically when validating
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_missing = generate_app_main(
                    [str(yaml_path), "--repo", str(repo)]
                )
            self.assertEqual(rc_missing, 1)
            self.assertIn("missing_repo_path", err_buf.getvalue())
            self.assertFalse((repo / "build" / "air" / "index.html").exists())

            # With --skip-validate, --repo check is skipped
            rc_skip = generate_app_main(
                [str(yaml_path), "--repo", str(repo), "--skip-validate"]
            )
            self.assertEqual(rc_skip, 0)
            self.assertTrue((repo / "build" / "air" / "index.html").is_file())

            # Populate cited files with valid line counts -> passes
            cited_files = {
                "CMakeLists.txt": 50,
                "src/runtime/event_loop.cpp": 200,
                "src/runtime/metrics.hpp": 100,
                "src/parser/json_frame.cpp": 120,
                "src/storage/sqlite_store.cpp": 140,
                "docs/architecture.md": 60,
                "docs/storage.md": 60,
            }
            for rel, count in cited_files.items():
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(
                    "\n".join(f"// line {i}" for i in range(1, count + 1))
                    + "\n",
                    encoding="utf-8",
                )

            out_ok = Path(tmp) / "out-ok"
            rc_ok = generate_app_main(
                [
                    str(yaml_path),
                    "--repo",
                    str(repo),
                    "--output",
                    str(out_ok),
                ]
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue((out_ok / "index.html").is_file())

            # Shorten CMakeLists.txt below cited line range -> fails
            (repo / "CMakeLists.txt").write_text("line1\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                generate_app(yaml_path, repo=repo, output_dir=Path(tmp) / "bad")
            self.assertIn("line_range_out_of_bounds", str(ctx.exception))

            # Non-existent --repo directory fails with exit code 1
            missing_repo = Path(tmp) / "no-such-repo"
            err_missing_repo = io.StringIO()
            with contextlib.redirect_stderr(err_missing_repo):
                rc_missing_repo = generate_app_main(
                    [str(yaml_path), "--repo", str(missing_repo)]
                )
            self.assertEqual(rc_missing_repo, 1)
            self.assertIn(
                "Repository directory not found", err_missing_repo.getvalue()
            )

    def test_generator_rejects_browser_incompatible_yaml_tokens(self) -> None:
        # Allowed single-document YAML with ---/..., symbols inside strings
        allowed_cases = [
            '---\na: 1\nb: "use << & * ! in text"\n...\n',
            "mermaid: |\n  flowchart TD\n  A --- B\n  B --> C\n",
            'child:\n  "<<": "literal quoted key"\n',
        ]
        for raw in allowed_cases:
            self.assertEqual(check_browser_yaml_compatibility(raw), [])

        # Rejected YAML features: &, *, <<, !, %TAG, and multi-document files
        rejected_cases = [
            ("anchor", "base: &def_anchor\n  x: 1\n", "YAML anchor"),
            (
                "alias",
                "base: &def_anchor\n  x: 1\nref: *def_anchor\n",
                "YAML alias",
            ),
            ("merge_block", "child:\n  <<: {x: 1}\n", "YAML merge key"),
            ("merge_flow", "child: {<<: {x: 1}}\n", "YAML merge key"),
            ("tag_custom", "x: !custom 123\n", "YAML tag"),
            ("tag_builtin", "x: !!str 123\n", "YAML tag"),
            (
                "tag_directive",
                "%TAG !e! tag:example.com,2000:\n---\nx: !e!item 1\n",
                "YAML directive ('%TAG')",
            ),
            (
                "yaml_directive",
                "%YAML 1.2\n---\na: 1\n",
                "YAML directive ('%YAML')",
            ),
            ("multi_doc_sep", "a: 1\n---\nb: 2\n", "Multi-document YAML"),
            (
                "multi_doc_two_starts",
                "---\na: 1\n---\nb: 2\n",
                "Multi-document YAML",
            ),
            (
                "multi_doc_after_end",
                "a: 1\n...\nb: 2\n",
                "Multi-document YAML",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for label, raw_yaml, expected_msg in rejected_cases:
                errs = check_browser_yaml_compatibility(raw_yaml)
                self.assertTrue(
                    any(expected_msg in e for e in errs),
                    f"{label}: expected '{expected_msg}', got {errs}",
                )
                ypath = Path(tmp) / f"{label}.yaml"
                ypath.write_text(raw_yaml, encoding="utf-8")
                out_dir = Path(tmp) / f"out-{label}"
                with self.assertRaises(ValueError) as ctx:
                    generate_app(ypath, output_dir=out_dir, skip_validate=True)
                self.assertIn(expected_msg, str(ctx.exception))
                self.assertFalse((out_dir / "index.html").exists())

                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc = generate_app_main(
                        [
                            str(ypath),
                            "--output",
                            str(out_dir),
                            "--skip-validate",
                        ]
                    )
                self.assertEqual(rc, 1)
                self.assertIn(expected_msg, err_buf.getvalue())

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_generator_mermaid_header_notices_and_strict_app(self) -> None:
        base_data = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        # Sample review uses only supported headers -> zero notices
        self.assertEqual(find_unsupported_mermaid_diagrams(base_data), [])

        # All supported headers pass with --strict-app
        supported_data = copy.deepcopy(base_data)
        supported_data["project"]["diagrams"] = [
            {
                "id": "DIAG-FLOW",
                "title": "Flow",
                "type": "system_architecture",
                "mermaid": "flowchart TD\n  A --> B",
            },
            {
                "id": "DIAG-GRAPH",
                "title": "Graph",
                "type": "component",
                "mermaid": "graph LR\n  A --> B",
            },
            {
                "id": "DIAG-SEQ",
                "title": "Seq",
                "type": "sequence",
                "mermaid": "sequenceDiagram\n  A->>B: ping",
            },
            {
                "id": "DIAG-STATE",
                "title": "State",
                "type": "state_machine",
                "mermaid": "stateDiagram\n  [*] --> Idle",
            },
            {
                "id": "DIAG-STATE2",
                "title": "State v2",
                "type": "state_machine",
                "mermaid": "stateDiagram-v2\n  [*] --> Active",
            },
        ]
        self.assertEqual(find_unsupported_mermaid_diagrams(supported_data), [])

        with tempfile.TemporaryDirectory() as tmp:
            ok_yaml = Path(tmp) / "supported.yaml"
            ok_yaml.write_text(
                yaml.safe_dump(supported_data, sort_keys=False),
                encoding="utf-8",
            )
            ok_out = Path(tmp) / "ok-out"
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_ok = generate_app_main(
                    [str(ok_yaml), "--output", str(ok_out), "--strict-app"]
                )
            self.assertEqual(rc_ok, 0)
            self.assertIn("notice:", err_buf.getvalue())
            self.assertIn("flowchart_direction", err_buf.getvalue())
            self.assertTrue((ok_out / "index.html").is_file())

            # Inject unsupported headers at all 4 diagram locations
            bad_data = copy.deepcopy(base_data)
            bad_data["project"]["diagrams"][0]["mermaid"] = (
                "classDiagram\n  class Engine"
            )
            bad_data["decisions"][1]["diagrams"][0]["mermaid"] = (
                "erDiagram\n  ORDER ||--o{ LINE : has"
            )
            bad_data["decisions"][1]["architecture_comparison"]["existing"][
                "diagram_mermaid"
            ] = "gantt\n  title Plan"
            bad_data["review_evolution"]["expansion_requests"].append(
                {
                    "id": "AIR-EXP-099",
                    "type": "drill_down_code",
                    "kind": "expansion",
                    "priority": "low",
                    "target": {
                        "domain": bad_data["decisions"][0]["domain"],
                        "section": bad_data["decisions"][0]["section"],
                        "question_id": bad_data["decisions"][0]["id"],
                        "code_targets": [{"path": "CMakeLists.txt"}],
                    },
                    "request": {
                        "title": "Drill",
                        "description": "Check.",
                        "drill_down_mode": "architectural_structure",
                    },
                    "requested_actions": ["Inspect"],
                    "created_at": "2026-12-16T10:00:00Z",
                    "processing": {
                        "status": "resolved",
                        "agent_response": "Done.",
                        "resolved_in_version": "1.0",
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            )
            bad_data["code_walkthroughs"] = [
                {
                    "id": "AIR-CW-099",
                    "title": "Walkthrough",
                    "mode": "architectural_structure",
                    "expansion_request_id": "AIR-EXP-099",
                    "summary": "Summary.",
                    "targets": [{"path": "CMakeLists.txt"}],
                    "diagrams": [
                        {
                            "id": "DIAG-CW-099",
                            "title": "Unsupported",
                            "type": "other",
                            "mermaid": "stateDiagram-v3\n  [*] --> Done",
                        }
                    ],
                }
            ]

            notices = find_unsupported_mermaid_diagrams(bad_data)
            self.assertEqual(len(notices), 4)
            joined = "\n".join(notices)
            self.assertIn("project.diagrams[0].mermaid", joined)
            self.assertIn("classDiagram", joined)
            self.assertIn("decisions[1].diagrams[0].mermaid", joined)
            self.assertIn("erDiagram", joined)
            self.assertIn(
                "decisions[1].architecture_comparison.existing.diagram_mermaid",
                joined,
            )
            self.assertIn("gantt", joined)
            self.assertIn("code_walkthroughs[0].diagrams[0].mermaid", joined)
            self.assertIn("stateDiagram-v3", joined)

            bad_yaml = Path(tmp) / "unsupported.yaml"
            bad_yaml.write_text(
                yaml.safe_dump(bad_data, sort_keys=False), encoding="utf-8"
            )

            # Default mode: prints notices to stderr and still generates app
            notice_out = Path(tmp) / "notice-out"
            collected: list[str] = []
            stderr_default = io.StringIO()
            with contextlib.redirect_stderr(stderr_default):
                idx_path = generate_app(
                    bad_yaml, output_dir=notice_out, notices=collected
                )
            self.assertTrue(idx_path.is_file())
            self.assertEqual(len(collected), 4)
            self.assertIn("notice:", stderr_default.getvalue())
            self.assertIn("classDiagram", stderr_default.getvalue())

            cli_notice_out = Path(tmp) / "cli-notice-out"
            stderr_cli = io.StringIO()
            with contextlib.redirect_stderr(stderr_cli):
                rc_notice = generate_app_main(
                    [str(bad_yaml), "--output", str(cli_notice_out)]
                )
            self.assertEqual(rc_notice, 0)
            self.assertIn("notice:", stderr_cli.getvalue())
            self.assertTrue((cli_notice_out / "index.html").is_file())

            # --strict-app mode: stops with error and writes no output
            strict_out = Path(tmp) / "strict-out"
            with self.assertRaises(ValueError) as ctx:
                generate_app(bad_yaml, output_dir=strict_out, strict_app=True)
            self.assertIn("--strict-app", str(ctx.exception))
            self.assertFalse((strict_out / "index.html").exists())

            stderr_strict = io.StringIO()
            with contextlib.redirect_stderr(stderr_strict):
                rc_strict = generate_app_main(
                    [
                        str(bad_yaml),
                        "--output",
                        str(strict_out),
                        "--strict-app",
                    ]
                )
            self.assertEqual(rc_strict, 1)
            self.assertIn("error:", stderr_strict.getvalue())
            self.assertIn("--strict-app", stderr_strict.getvalue())
            self.assertFalse((strict_out / "index.html").exists())

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_generator_strict_content_error_and_warning_only(self) -> None:
        base = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        bad = copy.deepcopy(base)
        bad["project"]["diagrams"][0]["mermaid"] = (
            'flowchart TD\n  subgraph grp["G"]\n    A --> B\n  end'
        )
        warn = copy.deepcopy(base)
        warn["project"]["diagrams"] = [
            {
                "id": "WARN-1",
                "title": "Warn",
                "type": "system_architecture",
                "mermaid": "flowchart LR\n  A --> B",
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            bad_yaml = Path(tmp) / "bad-content.yaml"
            bad_yaml.write_text(
                yaml.safe_dump(bad, sort_keys=False), encoding="utf-8"
            )
            out_bad = Path(tmp) / "bad-out"
            with self.assertRaises(ValueError) as ctx:
                generate_app(bad_yaml, output_dir=out_bad, strict_app=True)
            self.assertIn(
                "Mermaid diagram lint failed (--strict-app)", str(ctx.exception)
            )
            self.assertIn("unsupported_subgraph", str(ctx.exception))
            self.assertFalse((out_bad / "index.html").exists())

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                rc = generate_app_main(
                    [str(bad_yaml), "--output", str(out_bad), "--strict-app"]
                )
            self.assertEqual(rc, 1)
            self.assertIn("Mermaid diagram lint failed", stderr.getvalue())
            self.assertFalse((out_bad / "index.html").exists())

            warn_yaml = Path(tmp) / "warn.yaml"
            warn_yaml.write_text(
                yaml.safe_dump(warn, sort_keys=False), encoding="utf-8"
            )
            out_warn = Path(tmp) / "warn-out"
            notices: list[str] = []
            stderr2 = io.StringIO()
            with contextlib.redirect_stderr(stderr2):
                generate_app(
                    warn_yaml,
                    output_dir=out_warn,
                    strict_app=True,
                    notices=notices,
                )
            self.assertTrue((out_warn / "index.html").is_file())
            self.assertTrue(
                any("Mermaid diagram lint warning" in n for n in notices)
            )
            self.assertIn("notice:", stderr2.getvalue())
            self.assertIn("flowchart_direction", stderr2.getvalue())

    def test_missing_node_strict_app_and_serve_errors(self) -> None:
        base = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = Path(tmp) / "review.yaml"
            yaml_path.write_text(
                yaml.safe_dump(base, sort_keys=False), encoding="utf-8"
            )
            out = Path(tmp) / "out"
            with (
                mock.patch.object(
                    lint_diagrams.shutil, "which", return_value=None
                ),
                self.assertRaises(RuntimeError) as ctx,
            ):
                generate_app(yaml_path, output_dir=out, strict_app=True)
            self.assertEqual(
                str(ctx.exception),
                "Node.js is required for Mermaid diagram linting "
                "(--strict-app). Install Node.js and retry.",
            )
            self.assertFalse((out / "index.html").exists())

            with mock.patch.object(
                lint_diagrams.shutil, "which", return_value=None
            ):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    rc = generate_app_main(
                        [str(yaml_path), "--output", str(out), "--strict-app"]
                    )
            self.assertEqual(rc, 1)
            self.assertIn(
                "Node.js is required for Mermaid diagram linting",
                stderr.getvalue(),
            )

            repo = Path(tmp) / "repo"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            app_dir = generate_app(
                yaml_path, output_dir=Path(tmp) / "app"
            ).parent
            server, token = create_review_server(
                app_dir, val_dir, port=0, repo=None, strict_app=True
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with mock.patch.object(
                    lint_diagrams.shutil, "which", return_value=None
                ):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/save",
                        data=json.dumps(
                            {
                                "filename": "review.yaml",
                                "yaml": yaml.safe_dump(base, sort_keys=False),
                            }
                        ).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "X-AIR-Token": token,
                        },
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as http:
                        urllib.request.urlopen(req)
                self.assertEqual(http.exception.code, 400)
                body = json.loads(http.exception.read().decode("utf-8"))
                self.assertEqual(
                    body["error"],
                    "Node.js is required for Mermaid diagram linting "
                    "(--strict-app). Install Node.js and retry.",
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_stale_validation_index_notice_once_and_no_overwrite(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            idx = val_dir / "index.md"
            idx.write_text("stale content\n", encoding="utf-8")
            yaml_path = val_dir / "review.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)
            notices: list[str] = []
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                generate_app(
                    yaml_path,
                    repo=repo,
                    output_dir=Path(tmp) / "out",
                    ensure_val_dir=True,
                    notices=notices,
                    skip_validate=True,
                )
            stale = (
                "Stale validation index: docs/70-validation/air/index.md "
                "differs from assets/templates/validation-air-index.md; "
                "review and sync it manually."
            )
            self.assertEqual(notices.count(stale), 1)
            self.assertEqual(stderr.getvalue().count(stale), 1)
            self.assertEqual(idx.read_text(encoding="utf-8"), "stale content\n")

    def test_app_template_uses_vendored_mermaid_box_and_scroll_css(
        self,
    ) -> None:
        app_js = (APP_TPL_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("function renderMermaidBox(source, id)", app_js)
        self.assertIn("renderMermaidBox(diag.mermaid, diag.id)", app_js)
        self.assertIn(
            'renderMermaidBox(prof.diagram_mermaid, "comparison-" + key)',
            app_js,
        )
        self.assertNotIn(
            "const svg = AirMermaid.renderSvgSync(diag.mermaid)", app_js
        )
        self.assertNotIn(
            "AirMermaid.renderSvgSync(prof.diagram_mermaid)", app_js
        )
        css = (APP_TPL_DIR / "styles.css").read_text(encoding="utf-8")
        self.assertIn("max-width: none;", css)
        self.assertIn("overflow-x: auto;", css)
        self.assertRegex(
            css,
            r"\.air-mermaid-svg\s*\{[^}]*max-width:\s*none;[^}]*\}",
        )

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_serve_post_rejects_incompatible_yaml_and_strict_mermaid(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "srv-strict"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            for rel, count in (
                ("CMakeLists.txt", 50),
                ("src/runtime/event_loop.cpp", 200),
                ("src/runtime/metrics.hpp", 100),
                ("src/parser/json_frame.cpp", 120),
                ("src/storage/sqlite_store.cpp", 140),
                ("docs/architecture.md", 60),
                ("docs/storage.md", 60),
            ):
                fp = repo / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(
                    "\n".join(f"// line {i}" for i in range(1, count + 1))
                    + "\n",
                    encoding="utf-8",
                )
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)
            app_dir = generate_app(yaml_path, repo=repo).parent

            server, token = create_review_server(
                app_dir, val_dir, port=0, repo=repo, strict_app=True
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # Browser-incompatible YAML anchor rejected with 400
                req_anchor = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": "base: &a\n  x: 1\nref: *a\n",
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_anchor)
                self.assertEqual(ctx.exception.code, 400)
                body = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertIn("Browser-incompatible YAML", body["error"])

                # Missing repository evidence path rejected with 400
                missing_ev = yaml.safe_load(
                    SAMPLE_YAML.read_text(encoding="utf-8")
                )
                missing_ev["decisions"][0]["evidence"][0]["path"] = (
                    "src/missing_in_serve.cpp"
                )
                req_missing = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": yaml.safe_dump(missing_ev, sort_keys=False),
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_miss:
                    urllib.request.urlopen(req_missing)
                self.assertEqual(ctx_miss.exception.code, 400)
                body_miss = json.loads(
                    ctx_miss.exception.read().decode("utf-8")
                )
                self.assertIn("missing_repo_path", body_miss["error"])

                # Out-of-bounds line range rejected with 400
                oob_ev = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
                oob_ev["decisions"][0]["evidence"][0]["lines"] = "1-99"
                req_oob = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": yaml.safe_dump(oob_ev, sort_keys=False),
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_oob:
                    urllib.request.urlopen(req_oob)
                self.assertEqual(ctx_oob.exception.code, 400)
                body_oob = json.loads(ctx_oob.exception.read().decode("utf-8"))
                self.assertIn("line_range_out_of_bounds", body_oob["error"])

                # Unsupported Mermaid diagram rejected when strict_app=True
                bad_mermaid = yaml.safe_load(
                    SAMPLE_YAML.read_text(encoding="utf-8")
                )
                bad_mermaid["project"]["diagrams"][0]["mermaid"] = (
                    "classDiagram\n  class Foo"
                )
                req_mmd = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": yaml.safe_dump(
                                bad_mermaid, sort_keys=False
                            ),
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    urllib.request.urlopen(req_mmd)
                self.assertEqual(ctx2.exception.code, 400)
                body2 = json.loads(ctx2.exception.read().decode("utf-8"))
                self.assertIn("--strict-app", body2["error"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

            # Missing repo directory triggers OSError -> HTTP 400
            srv_bad, tok_bad = create_review_server(
                app_dir,
                val_dir,
                port=0,
                repo=Path(tmp) / "deleted-repo",
            )
            port_bad = srv_bad.server_address[1]
            t_bad = threading.Thread(target=srv_bad.serve_forever, daemon=True)
            t_bad.start()
            try:
                req_os = urllib.request.Request(
                    f"http://127.0.0.1:{port_bad}/api/save",
                    data=json.dumps(
                        {
                            "filename": "air-review-v1.0.yaml",
                            "yaml": SAMPLE_YAML.read_text(encoding="utf-8"),
                        }
                    ).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": tok_bad,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_os:
                    urllib.request.urlopen(req_os)
                self.assertEqual(ctx_os.exception.code, 400)
                body_os = json.loads(ctx_os.exception.read().decode("utf-8"))
                self.assertIn(
                    "Repository directory not found", body_os["error"]
                )
            finally:
                srv_bad.shutdown()
                srv_bad.server_close()
                t_bad.join(timeout=5)

    def test_generator_cli_prints_relative_paths_without_home_prefix(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home" / "alice"
            repo = fake_home / "projects" / "demo"
            val_dir = repo / "docs" / "70-validation" / "air"
            val_dir.mkdir(parents=True)
            yaml_path = val_dir / "air-review-v1.0.yaml"
            shutil.copyfile(SAMPLE_YAML, yaml_path)
            home_out = fake_home / "shared-out"
            outside_out = root / "external-out"

            with mock.patch.dict(os.environ, {"HOME": str(fake_home)}):
                fake_home_str = str(fake_home)
                fake_home_res = str(fake_home.resolve())

                # 1) Default output inside <target>: relative to <target>
                out_default = io.StringIO()
                with (
                    _isolated_git_env(no_global=True),
                    contextlib.redirect_stdout(out_default),
                ):
                    rc = generate_app_main([str(yaml_path)])
                self.assertEqual(rc, 0)
                text_default = out_default.getvalue()
                self.assertIn(
                    "Generated offline AIR review app: build/air/index.html",
                    text_default,
                )
                self.assertIn(
                    "Target YAML directory: docs/70-validation/air/",
                    text_default,
                )
                self.assertNotIn(fake_home_str, text_default)
                self.assertNotIn(fake_home_res, text_default)

                # 2) Custom --output inside <target>: relative to <target>
                in_repo_out = repo / "preview" / "out"
                out_in_repo = io.StringIO()
                with (
                    _isolated_git_env(no_global=True),
                    contextlib.redirect_stdout(out_in_repo),
                ):
                    rc_in = generate_app_main(
                        [str(yaml_path), "--output", str(in_repo_out)]
                    )
                self.assertEqual(rc_in, 0)
                text_in_repo = out_in_repo.getvalue()
                self.assertIn(
                    "Generated offline AIR review app: preview/out/index.html",
                    text_in_repo,
                )
                self.assertNotIn(fake_home_str, text_in_repo)
                self.assertNotIn(fake_home_res, text_in_repo)

                # 3) Custom --output outside <target>, inside $HOME: ~/...
                out_home = io.StringIO()
                with (
                    _isolated_git_env(no_global=True),
                    contextlib.redirect_stdout(out_home),
                ):
                    rc_home = generate_app_main(
                        [str(yaml_path), "--output", str(home_out)]
                    )
                self.assertEqual(rc_home, 0)
                text_home = out_home.getvalue()
                self.assertIn(
                    "Generated offline AIR review app: ~/shared-out/index.html",
                    text_home,
                )
                self.assertNotIn(fake_home_str, text_home)
                self.assertNotIn(fake_home_res, text_home)

                # 4) Custom --output outside both <target> and $HOME
                out_ext = io.StringIO()
                with (
                    _isolated_git_env(no_global=True),
                    contextlib.redirect_stdout(out_ext),
                ):
                    rc_ext = generate_app_main(
                        [str(yaml_path), "--output", str(outside_out)]
                    )
                self.assertEqual(rc_ext, 0)
                text_ext = out_ext.getvalue()
                self.assertIn(
                    f"Generated offline AIR review app: "
                    f"{(outside_out / 'index.html').resolve().as_posix()}",
                    text_ext,
                )
                self.assertNotIn(fake_home_str, text_ext)
                self.assertNotIn(fake_home_res, text_ext)

                # 5) Error paths under $HOME do not leak absolute $HOME prefix
                missing_yaml = val_dir / "missing.yaml"
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc_err = generate_app_main([str(missing_yaml)])
                self.assertEqual(rc_err, 1)
                err_text = err_buf.getvalue()
                self.assertIn("docs/70-validation/air/missing.yaml", err_text)
                self.assertNotIn(fake_home_str, err_text)
                self.assertNotIn(fake_home_res, err_text)

                missing_repo = fake_home / "projects" / "missing-repo"
                err_repo = io.StringIO()
                with contextlib.redirect_stderr(err_repo):
                    rc_repo = generate_app_main(
                        [str(yaml_path), "--repo", str(missing_repo)]
                    )
                self.assertEqual(rc_repo, 1)
                repo_err_text = err_repo.getvalue()
                self.assertIn(
                    "Repository directory not found: ~/projects/missing-repo",
                    repo_err_text,
                )
                self.assertNotIn(fake_home_str, repo_err_text)
                self.assertNotIn(fake_home_res, repo_err_text)

                # --serve HTTP 400 with missing --repo under $HOME uses ~
                srv_missing, tok_missing = create_review_server(
                    repo / "build" / "air",
                    val_dir,
                    port=0,
                    repo=missing_repo,
                )
                t_missing = threading.Thread(
                    target=srv_missing.serve_forever, daemon=True
                )
                t_missing.start()
                try:
                    port_m = srv_missing.server_address[1]
                    req_m = urllib.request.Request(
                        f"http://127.0.0.1:{port_m}/api/save",
                        data=json.dumps(
                            {
                                "filename": "air-review-v1.0.yaml",
                                "yaml": SAMPLE_YAML.read_text(encoding="utf-8"),
                            }
                        ).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "X-AIR-Token": tok_missing,
                        },
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_m:
                        urllib.request.urlopen(req_m)
                    self.assertEqual(ctx_m.exception.code, 400)
                    body_m = json.loads(ctx_m.exception.read().decode("utf-8"))
                    self.assertIn(
                        "Repository directory not found: "
                        "~/projects/missing-repo",
                        body_m["error"],
                    )
                    self.assertNotIn(fake_home_str, body_m["error"])
                    self.assertNotIn(fake_home_res, body_m["error"])
                finally:
                    srv_missing.shutdown()
                    srv_missing.server_close()
                    t_missing.join(timeout=5)

                # 6) Helper edge cases: relative input, exact base, exact home
                self.assertEqual(
                    format_display_path("build/air/index.html", base=repo),
                    "build/air/index.html",
                )
                self.assertEqual(format_display_path(repo, base=repo), ".")
                self.assertEqual(format_display_path(fake_home, base=repo), "~")


class ClientJsRuntimeTests(unittest.TestCase):
    """Execute yaml-codec.js, mermaid-offline.js, and state.js in Node.js."""

    def test_yaml_codec_roundtrip_and_sha256_parity(self) -> None:
        for sample_path in (SAMPLE_YAML, STARTER_YAML):
            raw = sample_path.read_text(encoding="utf-8")
            py_data = yaml.safe_load(raw)
            py_sha = compute_content_sha256(py_data)

            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const input = JSON.parse(fs.readFileSync(0, "utf8"));
                const parsed = AirYaml.parse(input.raw);
                const dumped = AirYaml.dump(parsed);
                const reparsed = AirYaml.parse(dumped);
                const sha = AirState.computeContentSha256(parsed);
                console.log(JSON.stringify({ parsed, dumped, reparsed, sha }));
                """,
                {"raw": raw},
            )
            self.assertEqual(res["parsed"], py_data)
            self.assertEqual(res["reparsed"], py_data)
            self.assertEqual(res["sha"], py_sha)
            py_from_js = yaml.safe_load(res["dumped"])
            self.assertEqual(py_from_js, py_data)
            self.assertEqual(validate_review_data(py_from_js), [])

    def test_yaml_codec_handles_pyyaml_safe_dump_and_block_edges(self) -> None:
        model = _sample_with_walkthrough()
        # Include leading-space code, multi-trailing-newline, and long text.
        model["code_walkthroughs"][0]["annotations"][0]["code"] = (
            "    if (busy) {\n      retry();\n    }"
        )
        model["project"]["summary"] = (
            "Long wrapped summary written by merge_reviews.py via "
            "yaml.safe_dump that exceeds eighty columns across lines.\n\n"
        )
        model["extensions"] = {
            "on": "enabled",
            "true": "yes-val",
            "null": "empty-val",
        }
        py_dumped = yaml.safe_dump(model, sort_keys=False)
        res = _run_node(
            """
            const fs = require("fs");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const parsed = AirYaml.parse(input.pyDumped);
            const jsDumped = AirYaml.dump(parsed);
            const reparsed = AirYaml.parse(jsDumped);
            const hdrTest = AirYaml.parse(
              'a: |2-\\n    lead\\n  two\\n' +
              'b: |2+\\n    keep\\n\\n' +
              'c: "quoted multi\\n  line value"\\n'
            );
            const eofKeep = { k: "a\\n\\n" };
            const eofKeepDump = AirYaml.dump(eofKeep);
            const eofKeepParsed = AirYaml.parse(eofKeepDump);
            const eofFoldParsed = AirYaml.parse("k: >+\\n  a\\n\\n");
            const nlOnly = { n1: "\\n", n2: "\\n\\n" };
            const nlOnlyDump = AirYaml.dump(nlOnly);
            const nlOnlyParsed = AirYaml.parse(nlOnlyDump);
            const wsLines = {
              w1: "  if (ok) {\\n    \\n  }",
              w2: "a\\n   ",
              w3: " \\n ",
            };
            const wsLinesDump = AirYaml.dump(wsLines);
            const wsLinesParsed = AirYaml.parse(wsLinesDump);
            const wsBlockParsed = AirYaml.parse(
              "k: |2-\\n    if (ok) {\\n      \\n    }\\n"
            );
            const commentQuoted = AirYaml.parse(
              'c: "hello # inside\\n  world" # trailing comment\\n'
            );

            function cap(fn) {
              try { fn(); return "NO_ERROR"; } catch (e) { return e.message; }
            }
            const errNonStr = cap(() => AirYaml.parse(123));
            const errUnterm = cap(() => AirYaml.parse('a: "unterminated\\n'));
            const errBadEsc = cap(() => AirYaml.parse('a: "\\\\q"\\n'));
            const errBadMap = cap(() => AirYaml.parse("a: 1\\nbadline\\n"));
            const errBadFlow = cap(() => AirYaml.parse("a: {badentry}\\n"));

            const sha = AirState.computeContentSha256(parsed);
            console.log(JSON.stringify({
              parsed, jsDumped, reparsed, hdrTest, sha,
              eofKeepDump, eofKeepParsed, eofFoldParsed,
              nlOnlyDump, nlOnlyParsed, wsLinesDump, wsLinesParsed,
              wsBlockParsed, commentQuoted,
              errNonStr, errUnterm, errBadEsc, errBadMap, errBadFlow
            }));
            """,
            {"pyDumped": py_dumped},
        )
        self.assertEqual(res["parsed"], model)
        self.assertEqual(res["reparsed"], model)
        self.assertEqual(res["sha"], compute_content_sha256(model))
        py_reloaded = yaml.safe_load(res["jsDumped"])
        self.assertEqual(py_reloaded, model)
        self.assertEqual(validate_review_data(py_reloaded), [])
        self.assertEqual(res["hdrTest"]["a"], "  lead\ntwo")
        self.assertEqual(res["hdrTest"]["b"], "  keep\n\n")
        self.assertEqual(res["hdrTest"]["c"], "quoted multi line value")
        self.assertEqual(res["eofKeepParsed"], {"k": "a\n\n"})
        self.assertEqual(yaml.safe_load(res["eofKeepDump"]), {"k": "a\n\n"})
        self.assertEqual(res["eofFoldParsed"], {"k": "a\n\n"})
        self.assertEqual(res["nlOnlyParsed"], {"n1": "\n", "n2": "\n\n"})
        self.assertEqual(
            yaml.safe_load(res["nlOnlyDump"]), {"n1": "\n", "n2": "\n\n"}
        )
        expected_ws = {
            "w1": "  if (ok) {\n    \n  }",
            "w2": "a\n   ",
            "w3": " \n ",
        }
        self.assertEqual(res["wsLinesParsed"], expected_ws)
        self.assertEqual(yaml.safe_load(res["wsLinesDump"]), expected_ws)
        self.assertEqual(res["wsBlockParsed"], {"k": "  if (ok) {\n    \n  }"})
        self.assertEqual(res["commentQuoted"], {"c": "hello # inside world"})
        self.assertIn("string", res["errNonStr"])
        self.assertIn("unterminated", res["errUnterm"])
        self.assertIn("invalid double-quoted escape", res["errBadEsc"])
        self.assertIn("mapping", res["errBadMap"])
        self.assertIn("flow mapping", res["errBadFlow"])

    def test_preselection_rules_separate_from_recommendation(self) -> None:
        res = _run_node(
            """
            const AirState = require("./assets/templates/app/state.js");
            const makeDec = (overrides) => Object.assign({
              confidence: "verified",
              current_implementation: {
                summary: "Uses A",
                option_id: "opt_a",
                spans_multiple: false,
              },
              recommendation: { option_id: "opt_b", rationale: "B is better" },
              human_decision: {
                disposition: "pending",
                selected_option_id: null,
              },
            }, overrides);

            const pre = AirState.getEffectiveSelection(makeDec({}));
            const unk = AirState.getEffectiveSelection(
              makeDec({ confidence: "unknown" })
            );
            const multi = AirState.getEffectiveSelection(
              makeDec({
                current_implementation: {
                  summary: "Mixed",
                  option_id: "opt_a",
                  spans_multiple: true,
                },
              })
            );
            console.log(JSON.stringify({ pre, unk, multi }));
            """
        )
        self.assertEqual(res["pre"]["optionId"], "opt_a")
        self.assertTrue(res["pre"]["isPreselected"])
        self.assertEqual(res["pre"]["currentOptionId"], "opt_a")
        self.assertEqual(res["pre"]["recommendedOptionId"], "opt_b")
        self.assertIsNone(res["unk"]["optionId"])
        self.assertFalse(res["unk"]["isPreselected"])
        self.assertIsNone(res["multi"]["optionId"])
        self.assertFalse(res["multi"]["isPreselected"])

    def test_multi_reviewer_approvals_comments_and_validation(self) -> None:
        sample = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = input.model;
            const bob = { name: "Bob Reviewer", email: "bob@example.com" };

            // Bob co-approves TECH-001 without overwriting Project Owner.
            AirState.updateDecision(
              model,
              "TECH-001",
              {
                disposition: "accept_existing",
                additional_requirements: [
                  "Keep out-of-source builds under build/.",
                ],
                approve: true,
              },
              bob,
              "2026-12-14T08:00:00Z"
            );
            AirState.addDecisionComment(
              model,
              "TECH-001",
              "Verified CMakePresets compatibility on Linux.",
              ["Document Ninja preset."],
              bob,
              "2026-12-14T08:01:00Z"
            );

            // Bob co-approves ERR-001 (folded custom_solution with trailing
            // newline) without invalidating Project Owner's approval.
            const errDec = model.decisions.find((d) => d.id === "ERR-001");
            AirState.updateDecision(
              model,
              "ERR-001",
              {
                disposition: "custom_solution",
                custom_solution: errDec.human_decision.custom_solution.trim(),
                additional_requirements:
                  errDec.human_decision.additional_requirements,
                approve: true,
              },
              bob,
              "2026-12-14T08:01:30Z"
            );

            // Invalid blank custom_solution must throw.
            let blankCustomErr = "";
            try {
              AirState.updateDecision(
                model,
                "CONC-001",
                { disposition: "custom_solution", custom_solution: "   " },
                bob,
                "2026-12-14T08:02:00Z"
              );
            } catch (e) {
              blankCustomErr = e.message;
            }

            // Changing approved ARCH-001 without approving downgrades prior
            // mismatched approvals so exported YAML stays schema-valid.
            AirState.updateDecision(
              model,
              "ARCH-001",
              {
                disposition: "accept_existing",
                approve: false,
              },
              bob,
              "2026-12-14T08:03:00Z"
            );

            const exported = AirState.exportYaml(model);
            console.log(JSON.stringify({ model, exported, blankCustomErr }));
            """,
            {"model": sample},
        )

        self.assertIn("custom_solution", res["blankCustomErr"])
        exported_data = yaml.safe_load(res["exported"])
        self.assertEqual(validate_review_data(exported_data), [])

        tech = next(
            d for d in exported_data["decisions"] if d["id"] == "TECH-001"
        )
        emails = [
            a["reviewer"]["email"] for a in tech["human_decision"]["approvals"]
        ]
        self.assertEqual(emails, ["owner@example.com", "bob@example.com"])
        cmt_emails = [
            c["author"]["email"] for c in tech["human_decision"]["comments"]
        ]
        self.assertEqual(cmt_emails, ["owner@example.com", "bob@example.com"])

        arch = next(
            d for d in exported_data["decisions"] if d["id"] == "ARCH-001"
        )
        self.assertEqual(arch["lifecycle"]["review_status"], "needs_reapproval")
        self.assertEqual(arch["lifecycle"]["approval_status"], "pending")

        err_dec = next(
            d for d in exported_data["decisions"] if d["id"] == "ERR-001"
        )
        err_apps = err_dec["human_decision"]["approvals"]
        self.assertEqual(
            [(a["reviewer"]["email"], a["status"]) for a in err_apps],
            [
                ("owner@example.com", "approved"),
                ("bob@example.com", "approved"),
            ],
        )

    def test_drill_down_walkthrough_and_freeze_edit_locking(self) -> None:
        model = _sample_with_walkthrough()
        self.assertEqual(validate_review_data(model), [])

        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = input.model;
            const alice = { name: "Alice Lead", email: "alice@example.com" };

            // Invalid line ranges (format, zero, multi-range, start > end)
            // must be rejected.
            const badLinesErrs = [];
            for (const badLines of ["abc", "0", 0, "1-5,10-15", "45-10"]) {
              try {
                AirState.createDrillDownRequest(
                  model,
                  {
                    title: "Bad lines",
                    description: "Should fail",
                    drill_down_mode: "line_by_line",
                    code_targets: [{ path: "src/a.cpp", lines: badLines }],
                  },
                  alice,
                  "2026-12-14T09:00:00Z"
                );
                badLinesErrs.push("DID_NOT_THROW:" + String(badLines));
              } catch (e) {
                badLinesErrs.push(e.message);
              }
            }

            // Record valid drill_down_code request with C++ struct/method kind
            // and whitespace-only lines normalized to null.
            const req = AirState.createDrillDownRequest(
              model,
              {
                domain: "detailed_design",
                section: "error_handling",
                question_id: "ERR-001",
                title: "Inspect SqliteStore::flush retries",
                description: "Explain SQLITE_BUSY handling line by line.",
                drill_down_mode: "line_by_line",
                priority: "high",
                code_targets: [
                  {
                    path: "src/storage/sqlite_store.cpp",
                    symbol: "SqliteStore::flush",
                    lines: "91-110",
                    kind: "method",
                  },
                  {
                    path: "src/storage/sqlite_store.hpp",
                    symbol: "storage::RetryPolicy",
                    lines: "   ",
                    kind: "struct",
                  },
                ],
              },
              alice,
              "2026-12-14T09:01:00Z"
            );

            // Approve walkthrough + annotation and add comments.
            AirState.approveWalkthrough(
              model, "AIR-CW-001", "approved", "opt_ring_queue",
              alice, "2026-12-14T09:02:00Z"
            );
            AirState.addWalkthroughComment(
              model, "AIR-CW-001", "Clear explanation of fsync stall.",
              alice, "2026-12-14T09:02:30Z"
            );
            AirState.approveAnnotation(
              model, "AIR-CW-001", 0, "approved",
              alice, "2026-12-14T09:03:00Z"
            );
            AirState.addAnnotationComment(
              model, "AIR-CW-001", 0, "Confirmed line 95 blocks reader.",
              alice, "2026-12-14T09:03:30Z"
            );

            // Freeze review and verify edit lock rejects mutations.
            AirState.freezeReview(model, "2026-12-14T09:05:00Z");
            const frozenErrors = [];
            for (const fn of [
              () => AirState.updateDecision(
                model, "TECH-001", { disposition: "defer" }, alice
              ),
              () => AirState.addDecisionComment(
                model, "TECH-001", "blocked", [], alice
              ),
              () => AirState.createDrillDownRequest(
                model,
                {
                  title: "Blocked",
                  description: "Blocked",
                  drill_down_mode: "function_overview",
                  code_targets: [{ path: "src/x.cpp" }],
                },
                alice
              ),
              () => AirState.approveWalkthrough(
                model, "AIR-CW-001", "approved", null, alice
              ),
            ]) {
              try {
                fn();
                frozenErrors.push("DID_NOT_THROW");
              } catch (e) {
                frozenErrors.push(e.message);
              }
            }

            const metrics = AirState.computeDashboardMetrics(model);
            const manifest = AirState.buildHandoverManifest(model);
            const exported = AirState.exportYaml(model);
            console.log(JSON.stringify({
              badLinesErrs, req, frozenErrors, metrics, manifest, exported
            }));
            """,
            {"model": model},
        )

        self.assertEqual(len(res["badLinesErrs"]), 5)
        for msg in res["badLinesErrs"]:
            self.assertIn("Invalid line range", msg)
        self.assertEqual(
            res["req"]["target"]["code_targets"][1]["kind"], "struct"
        )
        self.assertIsNone(res["req"]["target"]["code_targets"][1]["lines"])
        self.assertEqual(res["req"]["id"], "AIR-EXP-003")
        self.assertEqual(res["req"]["type"], "drill_down_code")
        self.assertEqual(
            res["req"]["request"]["drill_down_mode"], "line_by_line"
        )
        self.assertEqual(len(res["frozenErrors"]), 4)
        for msg in res["frozenErrors"]:
            self.assertNotEqual(msg, "DID_NOT_THROW")
            self.assertIn("frozen", msg.lower())

        self.assertTrue(
            res["manifest"]["target_yaml_path"].startswith(
                "docs/70-validation/air/"
            )
        )
        self.assertIn("AIR-EXP-003", res["manifest"]["pending_expansion_ids"])
        self.assertEqual(
            res["manifest"]["handover_type"], "air_review_evolution"
        )
        self.assertEqual(res["manifest"]["suggested_next_version"], "1.1")
        self.assertEqual(
            res["manifest"]["repository_path"], "~/projects/pulse-telemetry"
        )
        self.assertEqual(res["manifest"]["frozen_at"], "2026-12-14T09:05:00Z")
        self.assertTrue(res["manifest"]["commit_ref"])
        self.assertIsInstance(
            res["manifest"]["regeneration_instructions"], list
        )
        self.assertGreaterEqual(
            len(res["manifest"]["regeneration_instructions"]), 5
        )
        exp3 = next(
            p
            for p in res["manifest"]["pending_expansions"]
            if p["id"] == "AIR-EXP-003"
        )
        self.assertEqual(exp3["drill_down_mode"], "line_by_line")
        self.assertTrue(exp3["description"])
        self.assertIsInstance(exp3["requested_actions"], list)
        self.assertGreaterEqual(len(exp3["requested_actions"]), 1)
        self.assertEqual(res["metrics"]["reviewedCount"], 4)
        self.assertEqual(res["metrics"]["approvedCount"], 3)
        self.assertEqual(res["metrics"]["implementedCount"], 0)
        self.assertGreaterEqual(len(res["metrics"]["impactWarnings"]), 1)

        frozen_yaml = yaml.safe_load(res["exported"])
        self.assertEqual(validate_review_data(frozen_yaml), [])
        self.assertEqual(
            frozen_yaml["review"]["integrity"]["content_sha256"],
            compute_content_sha256(frozen_yaml),
        )

    def test_freeze_rejects_missing_commit_ref(self) -> None:
        model = copy.deepcopy(
            yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        )
        model["project"]["commit_ref"] = None
        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            let err = "";
            try {
              AirState.freezeReview(input.model, "2026-12-14T09:10:00Z");
            } catch (e) {
              err = e.message;
            }
            console.log(JSON.stringify({ err }));
            """,
            {"model": model},
        )
        self.assertIn("commit_ref", res["err"])

    def test_state_guards_and_error_paths(self) -> None:
        model = _sample_with_walkthrough()
        # Make an approved copy with resolved expansion requests.
        approved_model = copy.deepcopy(model)
        for req in approved_model["review_evolution"]["expansion_requests"]:
            req["processing"]["status"] = "resolved"
            req["processing"]["agent_response"] = "Done."
            req["processing"]["resolved_in_version"] = "1.0"
        approved_model["review"]["status"] = "approved"
        approved_model["review"]["approvals"] = [
            {
                "reviewer": {
                    "name": "Project Owner",
                    "email": "owner@example.com",
                },
                "approved_at": "2026-12-13T11:00:00Z",
                "approved_version": "1.0",
            }
        ]
        approved_model["refactoring_handover"]["ready_for_handover"] = True
        approved_model["refactoring_handover"]["approved_at"] = (
            "2026-12-13T11:00:00Z"
        )

        # Mark DATA-001 superseded by TECH-001 in a separate copy.
        sup_model = copy.deepcopy(model)
        sup_dec = next(
            d for d in sup_model["decisions"] if d["id"] == "DATA-001"
        )
        sup_dec["lifecycle"]["review_status"] = "superseded"
        sup_dec["lifecycle"]["approval_status"] = "superseded"
        sup_dec["lifecycle"]["superseded_by"] = "TECH-001"

        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const alice = { name: "Alice", email: "alice@example.com" };
            const bob = { name: "Bob", email: "bob@example.com" };

            function capture(fn) {
              try {
                fn();
                return "NO_ERROR";
              } catch (e) {
                return e.message;
              }
            }

            // 1. Freezing with zero active expansion requests must fail.
            const noExpErr = capture(() =>
              AirState.freezeReview(
                JSON.parse(JSON.stringify(input.approved)),
                "2026-12-14T10:00:00Z"
              )
            );

            // 2. Editing or commenting on superseded items must fail.
            const supErr = capture(() =>
              AirState.updateDecision(
                input.sup, "DATA-001", { disposition: "defer" }, alice
              )
            );
            const supCmtErr = capture(() =>
              AirState.addDecisionComment(
                input.sup, "DATA-001", "note", [], alice
              )
            );
            const supCwModel = JSON.parse(JSON.stringify(input.base));
            supCwModel.code_walkthroughs[0].lifecycle = {
              review_status: "superseded",
              approval_status: "superseded",
              approved_in_version: null,
            };
            const supCwCmtErr = capture(() =>
              AirState.addWalkthroughComment(
                supCwModel, "AIR-CW-001", "note", alice
              )
            );
            const supAnnCmtErr = capture(() =>
              AirState.addAnnotationComment(
                supCwModel, "AIR-CW-001", 0, "note", alice
              )
            );

            // 3. Mismatched option for accept_existing must fail.
            const mismatchErr = capture(() =>
              AirState.updateDecision(
                input.base,
                "TECH-001",
                {
                  disposition: "accept_existing",
                  selected_option_id: "opt_meson",
                },
                alice
              )
            );

            // 4. Invalid actor, blank comment, bad mode, empty targets.
            const badActorErr = capture(() =>
              AirState.addDecisionComment(
                input.base, "TECH-001", "hi", [], { name: "", email: "bad" }
              )
            );
            const blankCmtErr = capture(() =>
              AirState.addDecisionComment(
                input.base, "TECH-001", "   ", [], alice
              )
            );
            const badModeErr = capture(() =>
              AirState.createDrillDownRequest(
                input.base,
                {
                  title: "x",
                  description: "y",
                  drill_down_mode: "bogus",
                  code_targets: [{ path: "a.py" }],
                },
                alice
              )
            );
            const emptyTargetErr = capture(() =>
              AirState.createDrillDownRequest(
                input.base,
                {
                  title: "x",
                  description: "y",
                  drill_down_mode: "line_by_line",
                  code_targets: [],
                },
                alice
              )
            );
            const badCwOptErr = capture(() =>
              AirState.approveWalkthrough(
                input.base, "AIR-CW-001", "approved", "no_such_opt", alice
              )
            );
            const badCwStatusErr = capture(() =>
              AirState.approveWalkthrough(
                input.base, "AIR-CW-001", "needs_reapproval", null, alice
              )
            );
            const badAnnStatusErr = capture(() =>
              AirState.approveAnnotation(
                input.base, "AIR-CW-001", 0, "rejected", alice
              )
            );
            const badDispErr = capture(() =>
              AirState.updateDecision(
                input.base, "TECH-001", { disposition: "bogus" }, alice
              )
            );
            const unknownDecErr = capture(() =>
              AirState.updateDecision(
                input.base, "NO-SUCH-001", { disposition: "defer" }, alice
              )
            );
            const changeNullOptErr = capture(() =>
              AirState.updateDecision(
                input.base,
                "TECH-001",
                { disposition: "change_to_option", selected_option_id: null },
                alice
              )
            );
            const changeBadOptErr = capture(() =>
              AirState.updateDecision(
                input.base,
                "TECH-001",
                {
                  disposition: "change_to_option",
                  selected_option_id: "opt_missing",
                },
                alice
              )
            );
            const badAnnIdxErr = capture(() =>
              AirState.approveAnnotation(
                input.base, "AIR-CW-001", 99, "approved", alice
              )
            );

            // 5. Walkthrough & annotation rejection downgrades prior approval.
            AirState.approveWalkthrough(
              input.base, "AIR-CW-001", "approved", "opt_ring_queue",
              alice, "2026-12-14T10:01:00Z"
            );
            AirState.approveWalkthrough(
              input.base, "AIR-CW-001", "rejected", null,
              bob, "2026-12-14T10:02:00Z"
            );
            AirState.approveAnnotation(
              input.base, "AIR-CW-001", 0, "approved",
              alice, "2026-12-14T10:03:00Z"
            );
            AirState.approveAnnotation(
              input.base, "AIR-CW-001", 0, "pending",
              bob, "2026-12-14T10:04:00Z"
            );
            // Pre-existing content_sha256 on non-frozen review must clear.
            input.base.review.status = "in_progress";
            input.base.review.integrity.content_sha256 = "b".repeat(64);
            const baseExport = AirState.exportYaml(input.base);

            // 6. Editing knowledge check on approved review leaves approved.
            const kcApp = JSON.parse(JSON.stringify(input.approved));
            AirState.updateKnowledgeCheckResponse(
              kcApp,
              "system_architecture",
              "KC-ARCH-001",
              "Updated understanding",
              "2026-12-14T10:04:30Z"
            );
            const kcAppExport = AirState.exportYaml(kcApp);

            // 6b. Commenting on approved review leaves approved status.
            const decCmtApp = JSON.parse(JSON.stringify(input.approved));
            AirState.addDecisionComment(
              decCmtApp, "TECH-001", "Follow-up note", [],
              alice, "2026-12-14T10:04:40Z"
            );
            const decCmtAppExport = AirState.exportYaml(decCmtApp);

            const cwCmtApp = JSON.parse(JSON.stringify(input.approved));
            AirState.addWalkthroughComment(
              cwCmtApp, "AIR-CW-001", "Walkthrough note",
              alice, "2026-12-14T10:04:45Z"
            );
            const cwCmtAppExport = AirState.exportYaml(cwCmtApp);

            const annCmtApp = JSON.parse(JSON.stringify(input.approved));
            AirState.addAnnotationComment(
              annCmtApp, "AIR-CW-001", 0, "Annotation note",
              alice, "2026-12-14T10:04:50Z"
            );
            const annCmtAppExport = AirState.exportYaml(annCmtApp);

            // 7. Adding expansion request to approved review clears approval.
            AirState.createExpansionRequest(
              input.approved,
              {
                type: "investigate",
                priority: "high",
                title: "Check timeout edge",
                description: "Re-verify UDP socket timeout.",
              },
              alice,
              "2026-12-14T10:05:00Z"
            );
            const appExport = AirState.exportYaml(input.approved);

            console.log(JSON.stringify({
              noExpErr, supErr, supCmtErr, supCwCmtErr, supAnnCmtErr,
              mismatchErr, badActorErr, blankCmtErr,
              badModeErr, emptyTargetErr, badCwOptErr, badCwStatusErr,
              badAnnStatusErr, badDispErr, unknownDecErr, changeNullOptErr,
              changeBadOptErr, badAnnIdxErr, baseExport, kcAppExport,
              decCmtAppExport, cwCmtAppExport, annCmtAppExport, appExport
            }));
            """,
            {"base": model, "approved": approved_model, "sup": sup_model},
        )

        self.assertIn("expansion request", res["noExpErr"])
        self.assertIn("Superseded", res["supErr"])
        self.assertIn("Superseded", res["supCmtErr"])
        self.assertIn("Superseded", res["supCwCmtErr"])
        self.assertIn("Superseded", res["supAnnCmtErr"])
        self.assertIn("does not match", res["mismatchErr"])
        self.assertIn("Reviewer name", res["badActorErr"])
        self.assertIn("blank", res["blankCmtErr"])
        self.assertIn("drill_down_mode", res["badModeErr"])
        self.assertIn("code target", res["emptyTargetErr"])
        self.assertIn("Unknown walkthrough option", res["badCwOptErr"])
        self.assertIn("Invalid walkthrough approval", res["badCwStatusErr"])
        self.assertIn("Invalid annotation approval", res["badAnnStatusErr"])
        self.assertIn("Invalid disposition", res["badDispErr"])
        self.assertIn("Unknown decision ID", res["unknownDecErr"])
        self.assertIn("valid option", res["changeNullOptErr"])
        self.assertIn("valid option", res["changeBadOptErr"])
        self.assertIn("Invalid annotation index", res["badAnnIdxErr"])

        base_data = yaml.safe_load(res["baseExport"])
        self.assertIsNone(base_data["review"]["integrity"]["content_sha256"])
        self.assertEqual(validate_review_data(base_data), [])
        kc_data = yaml.safe_load(res["kcAppExport"])
        self.assertEqual(kc_data["review"]["status"], "in_progress")
        self.assertEqual(kc_data["review"]["approvals"], [])
        self.assertFalse(kc_data["refactoring_handover"]["ready_for_handover"])
        self.assertEqual(validate_review_data(kc_data), [])
        for cmt_key in (
            "decCmtAppExport",
            "cwCmtAppExport",
            "annCmtAppExport",
        ):
            cmt_data = yaml.safe_load(res[cmt_key])
            self.assertEqual(cmt_data["review"]["status"], "in_progress")
            self.assertEqual(cmt_data["review"]["approvals"], [])
            self.assertIsNone(cmt_data["review"]["integrity"]["content_sha256"])
            self.assertFalse(
                cmt_data["refactoring_handover"]["ready_for_handover"]
            )
            self.assertEqual(validate_review_data(cmt_data), [])
        app_data = yaml.safe_load(res["appExport"])
        self.assertEqual(app_data["review"]["status"], "expansion_requested")
        self.assertEqual(app_data["review"]["approvals"], [])
        self.assertFalse(app_data["refactoring_handover"]["ready_for_handover"])
        self.assertEqual(validate_review_data(app_data), [])

    def test_atomic_approval_errors_req_invalidation_and_dispositions(
        self,
    ) -> None:
        sample = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        # Stamp fake item_sha256 on TECH-001 approval to verify removal.
        tech = next(d for d in sample["decisions"] if d["id"] == "TECH-001")
        tech["human_decision"]["approvals"][0]["item_sha256"] = "a" * 64

        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const alice = { name: "Alice", email: "alice@example.com" };

            // (a) Failed approve must not partially mutate approved TECH-001.
            const atomicModel = JSON.parse(JSON.stringify(input.model));
            const before = JSON.stringify(atomicModel);
            let badActorApproveErr = "";
            try {
              AirState.updateDecision(
                atomicModel,
                "TECH-001",
                { disposition: "defer", approve: true },
                { name: "", email: "invalid" }
              );
            } catch (e) {
              badActorApproveErr = e.message;
            }
            let unapprovableErr = "";
            try {
              AirState.updateDecision(
                atomicModel,
                "TECH-001",
                { disposition: "defer", approve: true },
                alice
              );
            } catch (e) {
              unapprovableErr = e.message;
            }
            const after = JSON.stringify(atomicModel);
            const atomicExport = AirState.exportYaml(atomicModel);

            // (b) Editing additional_requirements invalidates prior approval
            //     and removes stale item_sha256.
            const reqModel = JSON.parse(JSON.stringify(input.model));
            AirState.updateDecision(
              reqModel,
              "TECH-001",
              {
                disposition: "accept_existing",
                additional_requirements: ["New mandatory CI cache rule."],
                approve: false,
              },
              alice,
              "2026-12-14T11:00:00Z"
            );
            const reqTech = reqModel.decisions.find((d) => d.id === "TECH-001");
            const reqExport = AirState.exportYaml(reqModel);

            // (c) Happy-path dispositions: change_to_option, custom_solution,
            //     defer, not_applicable, requires_investigation.
            const dispModel = JSON.parse(JSON.stringify(input.model));
            AirState.updateDecision(
              dispModel,
              "TECH-001",
              {
                disposition: "change_to_option",
                selected_option_id: "opt_meson",
                approve: true,
              },
              alice,
              "2026-12-14T11:01:00Z"
            );
            AirState.updateDecision(
              dispModel,
              "ARCH-001",
              {
                disposition: "custom_solution",
                selected_option_id: "opt_monolithic_loop",
                custom_solution: "Use lock-free SPSC ring buffer.",
                additional_requirements: ["Expose ring watermark metric."],
                approve: true,
              },
              alice,
              "2026-12-14T11:02:00Z"
            );
            // Also verify is_other option is preserved for custom_solution.
            const otherModel = JSON.parse(JSON.stringify(input.model));
            AirState.updateDecision(
              otherModel,
              "TECH-001",
              {
                disposition: "custom_solution",
                selected_option_id: "opt_other",
                custom_solution: "Use Bazel.",
                approve: true,
              },
              alice,
              "2026-12-14T11:02:30Z"
            );
            const otherOptId = otherModel.decisions.find(
              (d) => d.id === "TECH-001"
            ).human_decision.selected_option_id;
            AirState.updateDecision(
              dispModel,
              "CONC-001",
              { disposition: "defer", approve: false },
              alice,
              "2026-12-14T11:03:00Z"
            );
            AirState.updateDecision(
              dispModel,
              "DATA-001",
              { disposition: "not_applicable", approve: true },
              alice,
              "2026-12-14T11:04:00Z"
            );
            AirState.updateDecision(
              dispModel,
              "ERR-001",
              { disposition: "requires_investigation", approve: false },
              alice,
              "2026-12-14T11:05:00Z"
            );
            const dispExport = AirState.exportYaml(dispModel);

            console.log(JSON.stringify({
              badActorApproveErr, unapprovableErr,
              unchanged: before === after,
              atomicExport, reqTech, reqExport, dispExport, otherOptId
            }));
            """,
            {"model": sample},
        )

        self.assertIn("Reviewer name", res["badActorApproveErr"])
        self.assertIn("cannot be approved", res["unapprovableErr"])
        self.assertTrue(res["unchanged"])
        self.assertEqual(
            validate_review_data(yaml.safe_load(res["atomicExport"])), []
        )

        self.assertEqual(
            res["reqTech"]["lifecycle"]["review_status"], "needs_reapproval"
        )
        self.assertEqual(
            res["reqTech"]["lifecycle"]["approval_status"], "pending"
        )
        self.assertEqual(
            res["reqTech"]["human_decision"]["approvals"][0]["status"],
            "pending",
        )
        self.assertNotIn(
            "item_sha256", res["reqTech"]["human_decision"]["approvals"][0]
        )
        self.assertEqual(
            validate_review_data(yaml.safe_load(res["reqExport"])), []
        )

        disp_data = yaml.safe_load(res["dispExport"])
        self.assertEqual(validate_review_data(disp_data), [])
        by_id = {d["id"]: d for d in disp_data["decisions"]}
        self.assertEqual(
            by_id["TECH-001"]["human_decision"]["selected_option_id"],
            "opt_meson",
        )
        self.assertEqual(
            by_id["ARCH-001"]["human_decision"]["disposition"],
            "custom_solution",
        )
        self.assertIsNone(
            by_id["ARCH-001"]["human_decision"]["selected_option_id"]
        )
        self.assertEqual(res["otherOptId"], "opt_other")
        self.assertEqual(
            by_id["CONC-001"]["lifecycle"]["approval_status"], "deferred"
        )
        self.assertEqual(
            by_id["DATA-001"]["human_decision"]["disposition"],
            "not_applicable",
        )
        self.assertEqual(
            by_id["DATA-001"]["lifecycle"]["approval_status"], "approved"
        )
        self.assertEqual(
            by_id["ERR-001"]["lifecycle"]["review_status"],
            "needs_investigation",
        )

    def test_offline_mermaid_renderer_outputs_svg(self) -> None:
        res = _run_node(
            """
            const AirMermaid = require(
              "./assets/templates/app/mermaid-offline.js"
            );
            (async () => {
              const flow = AirMermaid.renderSvgSync(
                'flowchart LR\\n  UDP["UDP Reader"] -->|frames| DB["SQLite"]'
              );
              const dashed = AirMermaid.renderSvgSync(
                'flowchart LR\\n  A["Parser"] -.-> B["Fallback"]\\n' +
                '  B -. retry .-> C["Store"]'
              );
              const quotedDash = AirMermaid.renderSvgSync(
                'flowchart LR\\n  CLI["generate_app --repo"] --> App["build"]'
              );
              const autoNarrow = AirMermaid.renderSvgSync(
                'flowchart AUTO\\n  A["Step 1<br/>Init"] --> B["Step 2"]\\n' +
                '  B --> C["Step 3"]\\n  C --> D["Step 4"]'
              );
              const autoWide = AirMermaid.renderSvgSync(
                'flowchart\\n  Hub["Hub"] --> W1["W1"]\\n  Hub --> W2["W2"]' +
                '\\n  Hub --> W3["W3"]\\n  Hub --> W4["W4"]'
              );
              const stackInvis = AirMermaid.renderSvgSync(
                'flowchart TD\\n  subgraph grp["Group"]\\n' +
                '    direction TB\\n    S1["Top"] ~~~ S2["Bottom"]\\n' +
                '    linkStyle 0 stroke:none\\n  end'
              );
              const dirs = {
                narrowDeep: AirMermaid.chooseFlowchartDirection(2, 4),
                max3Parallel: AirMermaid.chooseFlowchartDirection(3, 2),
                wideShallow: AirMermaid.chooseFlowchartDirection(4, 2),
                wideDeep: AirMermaid.chooseFlowchartDirection(4, 4),
              };
              const seq = AirMermaid.renderSvgSync(
                "sequenceDiagram\\n  participant A as Reader\\n  A->>DB: write"
              );
              const st = AirMermaid.renderSvgSync(
                "stateDiagram-v2\\n  [*] --> Active\\n  Active --> [*]"
              );
              const fallback = AirMermaid.renderSvgSync(
                "erDiagram\\n  USER ||--o{ ORDER : places"
              );
              globalThis.mermaid = {
                render: async (id) => ({ svg: "<svg>VENDOR:" + id + "</svg>" }),
              };
              const vendorOk = await AirMermaid.renderDiagram(
                "flowchart LR\\n  A --> B", "d1"
              );
              globalThis.mermaid = {
                render: async () => { throw new Error("vendor crash"); },
              };
              const vendorFallback = await AirMermaid.renderDiagram(
                'flowchart LR\\n  X["Safe"] --> Y["End"]', "d2"
              );
              delete globalThis.mermaid;
              console.log(JSON.stringify({
                flow, dashed, quotedDash, autoNarrow, autoWide, stackInvis,
                dirs, seq, st, fallback, vendorOk, vendorFallback
              }));
            })();
            """
        )
        for key in ("flow", "seq", "st", "fallback"):
            svg_text = res[key]
            vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg_text)
            self.assertIsNotNone(vb, key)
            self.assertIn(f'width="{vb.group(1)}"', svg_text, key)
            self.assertIn(f'height="{vb.group(2)}"', svg_text, key)
        for key, expected_text in (
            ("flow", "UDP Reader"),
            ("dashed", "Fallback"),
            ("quotedDash", "generate_app --repo"),
            ("autoNarrow", "Init"),
            ("autoWide", "W4"),
            ("stackInvis", "Bottom"),
            ("seq", "Reader"),
            ("st", "Active"),
            ("fallback", "erDiagram"),
            ("vendorFallback", "Safe"),
        ):
            svg = res[key]
            self.assertTrue(svg.startswith("<svg "), f"{key} missing <svg")
            self.assertTrue(svg.endswith("</svg>"), f"{key} missing </svg>")
            self.assertIn(expected_text, svg)
        self.assertIn('stroke-dasharray="5,4"', res["dashed"])
        self.assertIn("retry", res["dashed"])
        self.assertEqual(res["quotedDash"].count("marker-end="), 1)
        self.assertIn("Mermaid source preview", res["stackInvis"])
        self.assertEqual(res["stackInvis"].count("marker-end="), 0)
        self.assertIn("Top", res["stackInvis"])
        self.assertIn("Bottom", res["stackInvis"])
        self.assertEqual(
            res["dirs"],
            {
                "narrowDeep": "TD",
                "max3Parallel": "TD",
                "wideShallow": "LR",
                "wideDeep": "TD",
            },
        )
        # autoNarrow (breadth 1, depth 4) picks TD -> taller than wide.
        narrow_vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', res["autoNarrow"])
        self.assertIsNotNone(narrow_vb)
        self.assertGreater(int(narrow_vb.group(2)), int(narrow_vb.group(1)))
        # autoWide (breadth 4, depth 2) picks LR -> taller than 4-wide TD box.
        wide_vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', res["autoWide"])
        self.assertIsNotNone(wide_vb)
        self.assertLess(int(wide_vb.group(1)), 500)
        self.assertEqual(res["vendorOk"], "<svg>VENDOR:d1</svg>")

    def test_unfreeze_knowledge_check_general_expansion_and_paths(self) -> None:
        sample = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = input.model;
            const rev = { name: "Dana Ops", email: "dana@example.com" };

            AirState.updateKnowledgeCheckResponse(
              model,
              "system_architecture",
              "KC-ARCH-001",
              "UDP drops occur while SQLite flushes synchronously.",
              "2026-12-14T09:12:00Z"
            );
            const exp = AirState.createExpansionRequest(
              model,
              {
                type: "correct_finding",
                kind: "correction",
                priority: "high",
                title: "Fix metrics finding",
                description: "Examine structured logging and metrics export.",
                required_coverage: ["JSON log format"],
                expected_outputs: ["Corrected finding note", "Metrics diagram"],
              },
              rev,
              "2026-12-14T09:13:00Z"
            );
            AirState.freezeReview(model, "2026-12-14T09:14:00Z");
            const frozenManifest = AirState.buildHandoverManifest(model);
            AirState.unfreezeReview(model, "2026-12-14T09:15:00Z");

            const key = AirState.storageKey(model);
            const revFname = AirState.defaultExportFilename(
              model, rev, "reviewer"
            );
            const targetPath = AirState.targetOutputPath(revFname);
            const exported = AirState.exportYaml(model);
            console.log(JSON.stringify({
              exp, frozenManifest, key, revFname, targetPath, exported,
              status: model.review.status,
              frozenAt: model.review_evolution.frozen_at,
            }));
            """,
            {"model": sample},
        )
        self.assertEqual(res["exp"]["type"], "correct_finding")
        self.assertEqual(res["exp"]["kind"], "correction")
        self.assertEqual(
            res["exp"]["request"]["expected_outputs"],
            ["Corrected finding note", "Metrics diagram"],
        )
        mf_exp = next(
            p
            for p in res["frozenManifest"]["pending_expansions"]
            if p["id"] == res["exp"]["id"]
        )
        self.assertEqual(mf_exp["kind"], "correction")
        self.assertEqual(mf_exp["required_coverage"], ["JSON log format"])
        self.assertEqual(
            mf_exp["expected_outputs"],
            ["Corrected finding note", "Metrics diagram"],
        )
        self.assertEqual(res["status"], "expansion_requested")
        self.assertIsNone(res["frozenAt"])
        self.assertEqual(res["key"], "air_review_autosave::AIR-REV-001::1.0")
        self.assertEqual(res["revFname"], "air-review-v1.0-dana.yaml")
        self.assertEqual(
            res["targetPath"],
            "docs/70-validation/air/air-review-v1.0-dana.yaml",
        )
        exported_data = yaml.safe_load(res["exported"])
        self.assertEqual(validate_review_data(exported_data), [])

    def test_project_scaffolding_category_segregation_metrics(self) -> None:
        model = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        # Leave system_architecture without category (must default to
        # project_content) and set explicit category on technology_stack.
        model["domains"][1]["category"] = "project_content"
        # Add an integration domain (build/test wiring & structural glue).
        model["domains"].append(
            {
                "id": "build_and_project_integration",
                "category": "project_integration",
                "title": "Build, Test Wiring, and Structural Consistency",
                "description": "Modular CMakeLists, CTest wiring, file style.",
                "applicable": True,
                "sections": [
                    {
                        "id": "build_system_structure",
                        "title": "Build System Modularity",
                        "description": "Per-folder CMakeLists vs. monolith.",
                    }
                ],
            }
        )
        # Add two scaffolding domains: one applicable, one inapplicable.
        model["domains"].append(
            {
                "id": "project_scaffolding",
                "category": "project_scaffolding",
                "title": "Project Scaffolding and Agent Governance",
                "description": "AGENTS.md, skills, scripts, and Git hooks.",
                "applicable": True,
                "sections": [
                    {
                        "id": "agent_governance",
                        "title": "Agent Governance",
                        "description": "AGENTS.md and Git hooks.",
                    },
                    {
                        "id": "skills",
                        "title": "Embedded Project Skills and System Skills",
                        "description": "Local and .agents/skills/ review.",
                    },
                ],
            }
        )
        model["domains"].append(
            {
                "id": "dev_infrastructure",
                "category": "project_scaffolding",
                "title": "Development Infrastructure",
                "description": "Local dev containers and CI workflows.",
                "applicable": False,
                "not_applicable_reason": "No devcontainer or CI defined.",
                "sections": [],
            }
        )
        empty_rels = {
            "depends_on": [],
            "impacts": [],
            "related_decisions": [],
            "related_requirements": [],
            "related_components": [],
            "reconsideration_required": False,
        }
        # Add one approved system skill, one deferred local skill, one pending
        # system skill, and one superseded system skill (excluded from counts).
        scaf_approved = copy.deepcopy(model["decisions"][0])
        scaf_approved["id"] = "SCAF-001"
        scaf_approved["domain"] = "project_scaffolding"
        scaf_approved["section"] = "skills"
        scaf_approved["relationships"] = copy.deepcopy(empty_rels)
        scaf_approved["artifact_scope"] = {
            "ownership": "system_skill",
            "modifiable_locally": False,
            "skill_name": "agent-scaffolding",
            "skill_version": "0.4.0",
            "installed_path": ".agents/skills/agent-scaffolding/SKILL.md",
            "upstream_producer": "https://example.org/agent-scaffolding",
        }
        scaf_deferred = copy.deepcopy(model["decisions"][2])
        scaf_deferred["id"] = "SCAF-004"
        scaf_deferred["domain"] = "project_scaffolding"
        scaf_deferred["section"] = "skills"
        scaf_deferred["relationships"] = copy.deepcopy(empty_rels)
        scaf_deferred["artifact_scope"] = {
            "ownership": "project_local",
            "modifiable_locally": True,
            "skill_name": "git",
            "installed_path": "docs/skills/git/SKILL.md",
        }
        scaf_deferred["human_decision"]["disposition"] = "defer"
        scaf_deferred["human_decision"]["selected_option_id"] = None
        scaf_deferred["lifecycle"]["review_status"] = "reviewed"
        scaf_deferred["lifecycle"]["approval_status"] = "deferred"
        scaf_pending = copy.deepcopy(model["decisions"][2])
        scaf_pending["id"] = "SCAF-002"
        scaf_pending["domain"] = "project_scaffolding"
        scaf_pending["section"] = "skills"
        scaf_pending["relationships"] = copy.deepcopy(empty_rels)
        scaf_pending["artifact_scope"] = {
            "ownership": "system_skill",
            "modifiable_locally": False,
            "skill_name": "ste-writing-skill",
            "installed_path": ".agents/skills/ste-writing-skill/SKILL.md",
            "upstream_producer": "https://example.org/ste-writing-skill",
        }
        scaf_sup = copy.deepcopy(scaf_pending)
        scaf_sup["id"] = "SCAF-003"
        scaf_sup["lifecycle"] = {
            "review_status": "superseded",
            "approval_status": "superseded",
            "approved_in_version": None,
            "introduced_in_version": "1.0",
            "last_modified_in_version": "1.0",
            "superseded_by": "SCAF-001",
        }
        intg_approved = copy.deepcopy(model["decisions"][0])
        intg_approved["id"] = "INTG-001"
        intg_approved["domain"] = "build_and_project_integration"
        intg_approved["section"] = "build_system_structure"
        intg_approved["relationships"] = copy.deepcopy(empty_rels)
        model["decisions"].extend(
            [
                intg_approved,
                scaf_approved,
                scaf_deferred,
                scaf_pending,
                scaf_sup,
            ]
        )
        self.assertEqual(validate_review_data(model), [])

        res = _run_node(
            """
            const fs = require("fs");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = input.model;
            const m = AirState.computeDashboardMetrics(model);
            const cats = {
              explicitScaf: AirState.getDomainCategory({
                category: "project_scaffolding",
              }),
              explicitIntg: AirState.getDomainCategory({
                category: "project_integration",
              }),
              explicitContent: AirState.getDomainCategory({
                category: "project_content",
              }),
              omitted: AirState.getDomainCategory({ id: "legacy" }),
              empty: AirState.getDomainCategory(null),
            };
            const scopes = {
              sys: AirState.getDecisionScope(
                model.decisions.find((d) => d.id === "SCAF-001")
              ),
              local: AirState.getDecisionScope(
                model.decisions.find((d) => d.id === "SCAF-004")
              ),
              ext: AirState.getDecisionScope({
                artifact_scope: {
                  ownership: "external_readonly",
                  modifiable_locally: false,
                  upstream_producer: "platform-team",
                },
              }),
              omitted: AirState.getDecisionScope(model.decisions[0]),
            };
            // Record upstream modification choice & comment on read-only skill
            const rev = { name: "Reviewer", email: "rev@example.com" };
            AirState.updateDecision(
              model,
              "SCAF-002",
              {
                disposition: "custom_solution",
                custom_solution: "Request producer to add CLI flag for JSON.",
                approve: true,
              },
              rev,
              "2026-12-14T10:00:00Z"
            );
            AirState.addDecisionComment(
              model,
              "SCAF-002",
              "Forward this feedback to ste-writing-skill maintainers.",
              ["Keep backward-compatible default output."],
              rev,
              "2026-12-14T10:01:00Z"
            );
            const mAfter = AirState.computeDashboardMetrics(model);
            const exported = AirState.exportYaml(model);
            console.log(JSON.stringify({ m, mAfter, cats, scopes, exported }));
            """,
            {"model": model},
        )

        self.assertEqual(
            res["cats"],
            {
                "explicitScaf": "project_scaffolding",
                "explicitIntg": "project_integration",
                "explicitContent": "project_content",
                "omitted": "project_content",
                "empty": "project_content",
            },
        )
        self.assertTrue(res["scopes"]["sys"]["isUpstreamFeedbackOnly"])
        self.assertFalse(res["scopes"]["sys"]["modifiableLocally"])
        self.assertEqual(
            res["scopes"]["sys"]["installedPath"],
            ".agents/skills/agent-scaffolding/SKILL.md",
        )
        self.assertFalse(res["scopes"]["local"]["isUpstreamFeedbackOnly"])
        self.assertTrue(res["scopes"]["local"]["modifiableLocally"])
        self.assertEqual(res["scopes"]["ext"]["ownership"], "external_readonly")
        self.assertFalse(res["scopes"]["ext"]["modifiableLocally"])
        self.assertTrue(res["scopes"]["ext"]["isUpstreamFeedbackOnly"])
        self.assertEqual(
            res["scopes"]["ext"]["upstreamProducer"], "platform-team"
        )
        self.assertFalse(res["scopes"]["omitted"]["isUpstreamFeedbackOnly"])
        self.assertEqual(res["scopes"]["omitted"]["ownership"], "project_local")

        m = res["m"]
        cp = m["categoryProgress"]
        content = cp["project_content"]
        intg = cp["project_integration"]
        scaf = cp["project_scaffolding"]
        self.assertEqual(content["domains"], 4)
        self.assertEqual(content["applicableDomains"], 3)
        self.assertEqual(content["total"], 5)
        self.assertEqual(content["approved"], 3)
        self.assertEqual(content["deferred"], 1)
        self.assertEqual(content["pending"], 1)
        self.assertEqual(content["upstreamFeedback"], 0)

        self.assertEqual(intg["domains"], 1)
        self.assertEqual(intg["applicableDomains"], 1)
        self.assertEqual(intg["total"], 1)
        self.assertEqual(intg["reviewed"], 1)
        self.assertEqual(intg["approved"], 1)
        self.assertEqual(intg["deferred"], 0)
        self.assertEqual(intg["pending"], 0)
        self.assertEqual(intg["progressPct"], 100)

        self.assertEqual(scaf["domains"], 2)
        self.assertEqual(scaf["applicableDomains"], 1)
        self.assertEqual(scaf["total"], 3)
        self.assertEqual(scaf["reviewed"], 2)
        self.assertEqual(scaf["approved"], 1)
        self.assertEqual(scaf["deferred"], 1)
        self.assertEqual(scaf["pending"], 1)
        self.assertEqual(scaf["upstreamFeedback"], 2)
        self.assertEqual(scaf["upstreamFeedbackApproved"], 1)
        self.assertEqual(scaf["progressPct"], 67)
        self.assertEqual(m["upstreamFeedbackCount"], 2)
        self.assertEqual(m["upstreamFeedbackApproved"], 1)
        self.assertEqual(res["mAfter"]["upstreamFeedbackApproved"], 2)
        self.assertEqual(
            content["pending"] + intg["pending"] + scaf["pending"],
            m["pendingCount"],
        )
        self.assertEqual(
            content["deferred"] + intg["deferred"] + scaf["deferred"],
            m["deferredCount"],
        )
        self.assertEqual(
            content["total"] + intg["total"] + scaf["total"],
            m["activeDecisions"],
        )

        exported_data = yaml.safe_load(res["exported"])
        self.assertEqual(validate_review_data(exported_data), [])
        scaf2 = next(
            d for d in exported_data["decisions"] if d["id"] == "SCAF-002"
        )
        self.assertEqual(scaf2["artifact_scope"]["ownership"], "system_skill")
        self.assertFalse(scaf2["artifact_scope"]["modifiable_locally"])
        self.assertEqual(
            scaf2["artifact_scope"]["upstream_producer"],
            "https://example.org/ste-writing-skill",
        )
        self.assertIn(
            "Forward this feedback",
            scaf2["human_decision"]["comments"][-1]["text"],
        )

    def test_dom_banner_visibility_in_active_and_frozen_states(self) -> None:
        active_yaml = SAMPLE_YAML.read_text(encoding="utf-8")
        frozen_model = copy.deepcopy(yaml.safe_load(active_yaml))
        frozen_model["review"]["status"] = "frozen"
        frozen_model["review_evolution"]["frozen_at"] = "2026-12-16T08:00:00Z"
        frozen_yaml = yaml.safe_dump(frozen_model, sort_keys=False)

        res = _run_node(
            """
            const fs = require("fs");
            const vm = require("vm");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirMermaid = require(
              "./assets/templates/app/mermaid-offline.js"
            );
            const AirState = require("./assets/templates/app/state.js");
            const indexHtml = fs.readFileSync(
              "./assets/templates/app/index.html",
              "utf8"
            );
            const stylesCss = fs.readFileSync(
              "./assets/templates/app/styles.css",
              "utf8"
            );
            const appJs = fs.readFileSync(
              "./assets/templates/app/app.js",
              "utf8"
            );
            const input = JSON.parse(fs.readFileSync(0, "utf8"));

            function parseCssRules(css) {
              const clean = css.replace(/\\/\\*[\\s\\S]*?\\*\\//g, "");
              const rules = [];
              let i = 0;
              let order = 0;
              while (i < clean.length) {
                while (i < clean.length && /\\s/.test(clean[i])) i++;
                if (i >= clean.length) break;
                const open = clean.indexOf("{", i);
                if (open === -1) break;
                const hdr = clean.slice(i, open).trim();
                let depth = 1;
                let pos = open + 1;
                while (pos < clean.length && depth > 0) {
                  if (clean[pos] === "{") depth++;
                  else if (clean[pos] === "}") depth--;
                  pos++;
                }
                const body = clean.slice(open + 1, pos - 1);
                i = pos;
                if (hdr.startsWith("@")) continue;
                const decls = [];
                for (const raw of body.split(";")) {
                  const idx = raw.indexOf(":");
                  if (idx === -1) continue;
                  const prop = raw.slice(0, idx).trim().toLowerCase();
                  let val = raw.slice(idx + 1).trim();
                  const imp = /!important\\s*$/i.test(val);
                  if (imp) val = val.replace(/\\s*!important\\s*$/i, "").trim();
                  decls.push([prop, val, imp]);
                }
                for (const sel of hdr.split(",")) {
                  const s = sel.trim();
                  if (s) rules.push({ selector: s, decls, order: order++ });
                }
              }
              return rules;
            }

            const cssRules = parseCssRules(stylesCss);

            function matchSimple(sel, el) {
              if (/[ >+~:]/.test(sel)) return null;
              if (sel === "*") return [0, 0, 0];
              const tokRe = new RegExp(
                "#[a-zA-Z0-9_-]+|\\\\.[a-zA-Z0-9_-]+|" +
                  "\\\\[[^\\\\]]+\\\\]|[a-zA-Z][a-zA-Z0-9_-]*",
                "g"
              );
              const toks = sel.match(tokRe);
              if (!toks || toks.join("") !== sel) return null;
              const cls = (el.className || "").split(/\\s+/).filter(Boolean);
              let ids = 0, ca = 0, tags = 0;
              for (const t of toks) {
                if (t[0] === "#") {
                  if (t.slice(1) !== el.id) return null;
                  ids++;
                } else if (t[0] === ".") {
                  if (!cls.includes(t.slice(1))) return null;
                  ca++;
                } else if (t[0] === "[") {
                  if (t.slice(1, -1).trim() !== "hidden" || !el.hidden) {
                    return null;
                  }
                  ca++;
                } else {
                  if (t.toLowerCase() !== el.tagName.toLowerCase()) return null;
                  tags++;
                }
              }
              return [ids, ca, tags];
            }

            function computedDisplay(el) {
              let best = null;
              let val = "block";
              for (const r of cssRules) {
                const sp = matchSimple(r.selector, el);
                if (!sp) continue;
                for (const [prop, v, imp] of r.decls) {
                  if (prop !== "display") continue;
                  const rank = [imp ? 1 : 0, sp[0], sp[1], sp[2], r.order];
                  if (!best || compareRank(rank, best) >= 0) {
                    best = rank;
                    val = v;
                  }
                }
              }
              return val;
            }

            function compareRank(a, b) {
              for (let k = 0; k < a.length; k++) {
                if (a[k] !== b[k]) return a[k] - b[k];
              }
              return 0;
            }

            function parseTags(html) {
              const out = [];
              const re = /<([a-zA-Z][a-zA-Z0-9-]*)([^>]*)>/g;
              let m;
              while ((m = re.exec(html)) !== null) {
                const tag = m[1].toLowerCase();
                const rawAttrs = m[2];
                const attrs = {};
                const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
                let am;
                while ((am = attrRe.exec(rawAttrs)) !== null) {
                  attrs[am[1]] = am[2] !== undefined ? am[2] : "";
                }
                out.push({ tag, attrs });
              }
              return out;
            }

            function makeElement(tag, attrs, onInnerHtml) {
              const listeners = {};
              const dataset = {};
              for (const [k, v] of Object.entries(attrs || {})) {
                if (k.startsWith("data-")) {
                  const camel = k
                    .slice(5)
                    .replace(/-([a-z])/g, (_, c) => c.toUpperCase());
                  dataset[camel] = v;
                }
              }
              const classes = new Set(
                ((attrs && attrs.class) || "").split(/\\s+/).filter(Boolean)
              );
              let innerHtmlVal = "";
              const el = {
                tagName: tag.toUpperCase(),
                id: (attrs && attrs.id) || "",
                hidden: Boolean(attrs && Object.hasOwn(attrs, "hidden")),
                textContent: "",
                value: (attrs && attrs.value) || "",
                dataset,
                attrs: Object.assign({}, attrs),
                get className() {
                  return Array.from(classes).join(" ");
                },
                set className(v) {
                  classes.clear();
                  for (const c of String(v || "").split(/\\s+/)) {
                    if (c) classes.add(c);
                  }
                },
                classList: {
                  toggle(c, force) {
                    if (force === undefined) {
                      if (classes.has(c)) classes.delete(c);
                      else classes.add(c);
                    } else if (force) {
                      classes.add(c);
                    } else {
                      classes.delete(c);
                    }
                  },
                  contains(c) {
                    return classes.has(c);
                  },
                },
                get innerHTML() {
                  return innerHtmlVal;
                },
                set innerHTML(v) {
                  innerHtmlVal = String(v || "");
                  if (onInnerHtml) onInnerHtml(el, innerHtmlVal);
                },
                setAttribute(k, v) {
                  el.attrs[k] = String(v);
                },
                addEventListener(type, fn) {
                  if (!listeners[type]) listeners[type] = [];
                  listeners[type].push(fn);
                },
                dispatchEvent(type, ev) {
                  for (const fn of listeners[type] || []) {
                    fn(ev || { target: el, preventDefault() {} });
                  }
                },
                click() {
                  for (const fn of listeners.click || []) {
                    fn({ target: el, preventDefault() {} });
                  }
                },
                querySelectorAll() {
                  return [];
                },
                querySelector() {
                  return null;
                },
              };
              return el;
            }

            function bootApp(reviewYaml, initialStorage) {
              const staticEls = [];
              const byId = new Map();
              const dynamicById = new Map();

              function indexDynamic(container, html) {
                if (container.id !== "main-content") return;
                dynamicById.clear();
                for (const item of parseTags(html)) {
                  if (item.attrs.id) {
                    dynamicById.set(
                      item.attrs.id,
                      makeElement(item.tag, item.attrs)
                    );
                  }
                }
              }

              for (const item of parseTags(indexHtml)) {
                const el = makeElement(item.tag, item.attrs, indexDynamic);
                staticEls.push(el);
                if (el.id) byId.set(el.id, el);
              }

              const storage = new Map(Object.entries(initialStorage || {}));
              const localStorage = {
                getItem(k) {
                  return storage.has(k) ? storage.get(k) : null;
                },
                setItem(k, v) {
                  storage.set(k, String(v));
                },
                removeItem(k) {
                  storage.delete(k);
                },
              };

              const doc = {
                readyState: "complete",
                getElementById(id) {
                  return dynamicById.get(id) || byId.get(id) || null;
                },
                querySelectorAll(sel) {
                  if (sel === ".nav-item") {
                    return staticEls.filter((e) =>
                      e.classList.contains("nav-item")
                    );
                  }
                  if (sel === "[data-cat-filter]") {
                    return staticEls.filter(
                      (e) => e.dataset.catFilter !== undefined
                    );
                  }
                  return [];
                },
                addEventListener() {},
              };

              const sandbox = {
                console,
                Date,
                JSON,
                Math,
                Number,
                Object,
                Array,
                String,
                Boolean,
                Error,
                encodeURIComponent,
                decodeURIComponent,
                document: doc,
              };
              sandbox.window = {
                AirYaml,
                AirMermaid,
                AirState,
                AIR_BOOTSTRAP: {
                  reviewYaml,
                  sourceFilename: "air-review-v1.0.yaml",
                  targetYamlDir: "docs/70-validation/air",
                  gitReviewer: {
                    name: "Ada Lovelace",
                    email: "ada@example.org",
                  },
                },
                localStorage,
                addEventListener() {},
                setTimeout() {
                  return 1;
                },
                clearTimeout() {},
              };

              vm.runInNewContext(appJs, sandbox);
              return { doc };
            }

            function snapshot(doc) {
              const freeze = doc.getElementById("freeze-banner");
              const rec = doc.getElementById("recovery-banner");
              return {
                freezeHidden: freeze.hidden,
                freezeDisplay: computedDisplay(freeze),
                recoveryHidden: rec.hidden,
                recoveryDisplay: computedDisplay(rec),
              };
            }

            // 1. Active review without autosaved draft.
            const sActive = bootApp(input.activeYaml, {});
            const activeSnap = snapshot(sActive.doc);

            // 2. Active review with autosaved draft, then discard draft.
            const key = "air_review_autosave::AIR-REV-001::1.0";
            const sDraft = bootApp(input.activeYaml, {
              [key]: JSON.stringify({
                savedAt: "2026-12-16T08:05:00Z",
                yaml: input.activeYaml,
              }),
            });
            const draftShown = snapshot(sDraft.doc);
            sDraft.doc.getElementById("btn-discard-draft").click();
            const draftDiscarded = snapshot(sDraft.doc);

            // 3. Frozen review loaded directly.
            const sFrozen = bootApp(input.frozenYaml, {});
            const frozenSnap = snapshot(sFrozen.doc);

            // 4. Interactive freeze -> unfreeze via Evolution view buttons.
            const evoNav = sActive.doc
              .querySelectorAll(".nav-item")
              .find((b) => b.dataset.view === "evolution");
            evoNav.click();
            sActive.doc.getElementById("btn-freeze").click();
            const afterFreeze = snapshot(sActive.doc);
            sActive.doc.getElementById("btn-unfreeze").click();
            const afterUnfreeze = snapshot(sActive.doc);

            console.log(
              JSON.stringify({
                activeSnap,
                draftShown,
                draftDiscarded,
                frozenSnap,
                afterFreeze,
                afterUnfreeze,
              })
            );
            """,
            {"activeYaml": active_yaml, "frozenYaml": frozen_yaml},
        )

        self.assertEqual(
            res["activeSnap"],
            {
                "freezeHidden": True,
                "freezeDisplay": "none",
                "recoveryHidden": True,
                "recoveryDisplay": "none",
            },
        )
        self.assertEqual(
            res["draftShown"],
            {
                "freezeHidden": True,
                "freezeDisplay": "none",
                "recoveryHidden": False,
                "recoveryDisplay": "flex",
            },
        )
        self.assertEqual(
            res["draftDiscarded"],
            {
                "freezeHidden": True,
                "freezeDisplay": "none",
                "recoveryHidden": True,
                "recoveryDisplay": "none",
            },
        )
        self.assertEqual(
            res["frozenSnap"],
            {
                "freezeHidden": False,
                "freezeDisplay": "flex",
                "recoveryHidden": True,
                "recoveryDisplay": "none",
            },
        )
        self.assertEqual(
            res["afterFreeze"],
            {
                "freezeHidden": False,
                "freezeDisplay": "flex",
                "recoveryHidden": True,
                "recoveryDisplay": "none",
            },
        )
        self.assertEqual(
            res["afterUnfreeze"],
            {
                "freezeHidden": True,
                "freezeDisplay": "none",
                "recoveryHidden": True,
                "recoveryDisplay": "none",
            },
        )

    def test_app_js_persistent_file_handle_save_ctrl_s_idb_and_http(
        self,
    ) -> None:
        sample_yaml = SAMPLE_YAML.read_text(encoding="utf-8")
        imported_data = yaml.safe_load(sample_yaml)
        imported_data["project"]["summary"] = (
            "Opened via showOpenFilePicker handle."
        )
        imported_yaml = yaml.safe_dump(imported_data, sort_keys=False)

        res = _run_node(
            """
            const fs = require("fs");
            const vm = require("vm");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirMermaid = require(
              "./assets/templates/app/mermaid-offline.js"
            );
            const AirState = require("./assets/templates/app/state.js");

            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const indexHtml = fs.readFileSync(
              "./assets/templates/app/index.html",
              "utf8"
            );
            const appJs = fs.readFileSync(
              "./assets/templates/app/app.js",
              "utf8"
            );

            function parseTags(html) {
              const out = [];
              const re = /<([a-zA-Z][a-zA-Z0-9-]*)([^>]*)>/g;
              let m;
              while ((m = re.exec(html)) !== null) {
                const tag = m[1].toLowerCase();
                const rawAttrs = m[2];
                const attrs = {};
                const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
                let am;
                while ((am = attrRe.exec(rawAttrs)) !== null) {
                  attrs[am[1]] = am[2] !== undefined ? am[2] : "";
                }
                out.push({ tag, attrs });
              }
              return out;
            }

            function makeElement(tag, attrs, onInnerHtml) {
              const listeners = {};
              const dataset = {};
              for (const [k, v] of Object.entries(attrs || {})) {
                if (k.startsWith("data-")) {
                  const camel = k
                    .slice(5)
                    .replace(/-([a-z])/g, (_, c) => c.toUpperCase());
                  dataset[camel] = v;
                }
              }
              const classes = new Set(
                ((attrs && attrs.class) || "").split(/\\s+/).filter(Boolean)
              );
              let innerHtmlVal = "";
              const el = {
                tagName: tag.toUpperCase(),
                id: (attrs && attrs.id) || "",
                hidden: Boolean(attrs && Object.hasOwn(attrs, "hidden")),
                textContent: "",
                title: (attrs && attrs.title) || "",
                value: (attrs && attrs.value) || "",
                onclick: null,
                dataset,
                attrs: Object.assign({}, attrs),
                get className() {
                  return Array.from(classes).join(" ");
                },
                set className(v) {
                  classes.clear();
                  for (const c of String(v || "").split(/\\s+/)) {
                    if (c) classes.add(c);
                  }
                },
                classList: {
                  toggle(c, force) {
                    if (force === undefined) {
                      if (classes.has(c)) classes.delete(c);
                      else classes.add(c);
                    } else if (force) {
                      classes.add(c);
                    } else {
                      classes.delete(c);
                    }
                  },
                  contains(c) {
                    return classes.has(c);
                  },
                },
                get innerHTML() {
                  return innerHtmlVal;
                },
                set innerHTML(v) {
                  innerHtmlVal = String(v || "");
                  if (onInnerHtml) onInnerHtml(el, innerHtmlVal);
                },
                setAttribute(k, v) {
                  el.attrs[k] = String(v);
                },
                addEventListener(type, fn) {
                  if (!listeners[type]) listeners[type] = [];
                  listeners[type].push(fn);
                },
                dispatchEvent(type, ev) {
                  for (const fn of listeners[type] || []) {
                    fn(ev || { target: el, preventDefault() {} });
                  }
                },
                click() {
                  if (typeof el.onclick === "function") {
                    el.onclick({ target: el, preventDefault() {} });
                  }
                  for (const fn of listeners.click || []) {
                    fn({ target: el, preventDefault() {} });
                  }
                },
                querySelectorAll() {
                  return [];
                },
                querySelector() {
                  return null;
                },
              };
              return el;
            }

            function makeMockIndexedDb(backingStores, shouldThrow) {
              return {
                open(dbName) {
                  if (shouldThrow) {
                    const err = new Error("IndexedDB blocked");
                    err.name = "SecurityError";
                    throw err;
                  }
                  const req = {
                    result: null,
                    onupgradeneeded: null,
                    onsuccess: null,
                    onerror: null,
                    onblocked: null,
                  };
                  if (!backingStores[dbName]) {
                    backingStores[dbName] = {};
                  }
                  const stores = backingStores[dbName];
                  const db = {
                    objectStoreNames: {
                      contains(name) {
                        return Object.hasOwn(stores, name);
                      },
                    },
                    createObjectStore(name) {
                      if (!Object.hasOwn(stores, name)) {
                        stores[name] = new Map();
                      }
                      return stores[name];
                    },
                    transaction(storeName) {
                      const tx = {
                        oncomplete: null,
                        onerror: null,
                        onabort: null,
                        objectStore(name) {
                          const map = stores[name] || new Map();
                          stores[name] = map;
                          return {
                            put(val, key) {
                              map.set(key, val);
                              queueMicrotask(() => {
                                if (tx.oncomplete) tx.oncomplete();
                              });
                            },
                            get(key) {
                              const getReq = {
                                result: undefined,
                                onsuccess: null,
                                onerror: null,
                              };
                              queueMicrotask(() => {
                                getReq.result = map.get(key);
                                if (getReq.onsuccess) getReq.onsuccess();
                              });
                              return getReq;
                            },
                          };
                        },
                      };
                      return tx;
                    },
                    close() {},
                  };
                  queueMicrotask(() => {
                    req.result = db;
                    if (req.onupgradeneeded) req.onupgradeneeded();
                    if (req.onsuccess) req.onsuccess();
                  });
                  return req;
                },
              };
            }

            function makeHandle(name, opts) {
              const writes = [];
              let permState = (opts && opts.initialPerm) || "granted";
              const requestPermResult =
                (opts && opts.requestPermResult) || "granted";
              const permCalls = [];
              let createWritableCalls = 0;
              return {
                name,
                writes,
                permCalls,
                get createWritableCalls() {
                  return createWritableCalls;
                },
                async queryPermission(p) {
                  permCalls.push(["query", p && p.mode]);
                  return permState;
                },
                async requestPermission(p) {
                  permCalls.push(["request", p && p.mode]);
                  permState = requestPermResult;
                  return permState;
                },
                async getFile() {
                  return {
                    name,
                    async text() {
                      return (opts && opts.fileText) || "";
                    },
                  };
                },
                async createWritable() {
                  createWritableCalls += 1;
                  let buf = "";
                  return {
                    async write(chunk) {
                      buf += String(chunk);
                    },
                    async close() {
                      writes.push(buf);
                    },
                  };
                },
              };
            }

            async function flush() {
              for (let i = 0; i < 12; i += 1) {
                await new Promise((r) => setImmediate(r));
              }
            }

            function boot(cfg) {
              const staticEls = [];
              const byId = new Map();
              const mainById = new Map();
              const modalById = new Map();

              function indexDynamic(container, html) {
                const targetMap =
                  container.id === "main-content"
                    ? mainById
                    : container.id === "modal-body"
                      ? modalById
                      : null;
                if (!targetMap) return;
                targetMap.clear();
                for (const item of parseTags(html)) {
                  if (item.attrs.id) {
                    targetMap.set(
                      item.attrs.id,
                      makeElement(item.tag, item.attrs)
                    );
                  }
                }
              }

              for (const item of parseTags(indexHtml)) {
                const el = makeElement(item.tag, item.attrs, indexDynamic);
                staticEls.push(el);
                if (el.id) byId.set(el.id, el);
              }

              const storage = new Map();
              const localStorage = {
                getItem: (k) => (storage.has(k) ? storage.get(k) : null),
                setItem: (k, v) => storage.set(k, String(v)),
                removeItem: (k) => storage.delete(k),
              };
              const winListeners = {};
              const doc = {
                readyState: "complete",
                getElementById(id) {
                  return (
                    modalById.get(id) ||
                    mainById.get(id) ||
                    byId.get(id) ||
                    null
                  );
                },
                querySelectorAll(sel) {
                  if (sel === ".nav-item") {
                    return staticEls.filter((e) =>
                      e.classList.contains("nav-item")
                    );
                  }
                  if (sel === "[data-cat-filter]") {
                    return staticEls.filter(
                      (e) => e.dataset.catFilter !== undefined
                    );
                  }
                  return [];
                },
                addEventListener() {},
              };

              const win = {
                AirYaml,
                AirMermaid,
                AirState,
                AIR_BOOTSTRAP: Object.assign(
                  {
                    reviewYaml: cfg.reviewYaml,
                    sourceFilename:
                      cfg.sourceFilename || "air-review-v1.0.yaml",
                    targetYamlDir: "docs/70-validation/air",
                    gitReviewer: {
                      name: "Ada Lovelace",
                      email: "ada@example.org",
                    },
                  },
                  cfg.bootExtra || {}
                ),
                location: cfg.location || { protocol: "file:" },
                localStorage,
                indexedDB: cfg.indexedDB,
                showSaveFilePicker: cfg.showSaveFilePicker,
                showOpenFilePicker: cfg.showOpenFilePicker,
                fetch: cfg.fetch,
                addEventListener(type, fn) {
                  if (!winListeners[type]) winListeners[type] = [];
                  winListeners[type].push(fn);
                },
                dispatchWindowEvent(type, ev) {
                  for (const fn of winListeners[type] || []) {
                    fn(ev);
                  }
                },
                setTimeout: () => 1,
                clearTimeout: () => {},
              };

              const sandbox = {
                console,
                Date,
                JSON,
                Math,
                Number,
                Object,
                Array,
                String,
                Boolean,
                Error,
                Promise,
                FileReader: cfg.FileReader,
                encodeURIComponent,
                decodeURIComponent,
                document: doc,
                window: win,
              };
              vm.runInNewContext(appJs, sandbox);
              return { doc, win };
            }

            (async () => {
              // 1. Save picker parameters, handle reuse on Save & Ctrl+S, IDB.
              const idbBacking = {};
              const handle1 = makeHandle("air-review-v1.0.yaml");
              const handle2 = makeHandle("air-review-v1.0-copy.yaml");
              const savePickerCalls = [];
              let pickIdx = 0;
              const s1 = boot({
                reviewYaml: input.sampleYaml,
                indexedDB: makeMockIndexedDb(idbBacking, false),
                async showSaveFilePicker(opts) {
                  savePickerCalls.push(opts);
                  pickIdx += 1;
                  return pickIdx === 1 ? handle1 : handle2;
                },
              });
              await flush();

              s1.doc.getElementById("btn-export").click();
              s1.doc.getElementById("btn-fs-save").click();
              await flush();

              // Top-bar Save writes directly to kept handle1 without picker.
              s1.doc.getElementById("btn-save").click();
              await flush();

              // Ctrl+S writes directly to kept handle1 and prevents default.
              let ctrlSPrevented = false;
              s1.win.dispatchWindowEvent("keydown", {
                ctrlKey: true,
                metaKey: false,
                altKey: false,
                shiftKey: false,
                key: "s",
                preventDefault() {
                  ctrlSPrevented = true;
                },
              });
              await flush();

              // Subsequent Save As passes id and startIn: handle1.
              s1.doc.getElementById("btn-export").click();
              s1.doc.getElementById("btn-fs-save").click();
              await flush();

              const idbMap = idbBacking.air_review_handles.file_handles;
              const idbKey = "air_file_handle::AIR-REV-001::1.0";
              const storedHandleName =
                idbMap.get(idbKey) && idbMap.get(idbKey).name;

              // 2. showOpenFilePicker keeps handle and persists to IndexedDB.
              const idbOpen = {};
              const openedHandle = makeHandle("air-review-v1.0-alice.yaml", {
                fileText: input.importedYaml,
              });
              const openPickerCalls = [];
              let openSavePickerCount = 0;
              const s2 = boot({
                reviewYaml: input.sampleYaml,
                indexedDB: makeMockIndexedDb(idbOpen, false),
                async showOpenFilePicker(opts) {
                  openPickerCalls.push(opts);
                  return [openedHandle];
                },
                async showSaveFilePicker() {
                  openSavePickerCount += 1;
                  return openedHandle;
                },
              });
              await flush();
              s2.doc.getElementById("btn-import").click();
              await flush();
              s2.doc.getElementById("btn-save").click();
              await flush();

              // 3. Reload restores handle from IndexedDB & requests permission.
              const restoredHandle = makeHandle(
                "air-review-v1.0-restored.yaml",
                {
                  initialPerm: "prompt",
                }
              );
              const idbRestore = {
                air_review_handles: {
                  file_handles: new Map([[idbKey, restoredHandle]]),
                },
              };
              let restoreSavePickerCount = 0;
              const s3 = boot({
                reviewYaml: input.sampleYaml,
                indexedDB: makeMockIndexedDb(idbRestore, false),
                async showSaveFilePicker() {
                  restoreSavePickerCount += 1;
                  return restoredHandle;
                },
              });
              await flush();
              s3.doc.getElementById("btn-save").click();
              await flush();

              // 4. Blocked IndexedDB (file://) still keeps handle in memory.
              const memHandle = makeHandle("air-review-v1.0.yaml");
              let memPickerCount = 0;
              const s4 = boot({
                reviewYaml: input.sampleYaml,
                indexedDB: makeMockIndexedDb({}, true),
                async showSaveFilePicker() {
                  memPickerCount += 1;
                  return memHandle;
                },
              });
              await flush();
              s4.doc.getElementById("btn-save").click();
              await flush();
              s4.doc.getElementById("btn-save").click();
              await flush();

              // 5. Local --serve HTTP mode writes directly without file picker,
              //    and stale ui.fileHandle never shadows #btn-server-save name.
              const fetchCalls = [];
              let httpPickerCount = 0;
              let failNextFetch = false;
              const serverOpenedHandle = makeHandle("imported-stale.yaml", {
                fileText: input.importedYaml,
              });
              const s5 = boot({
                reviewYaml: input.sampleYaml,
                location: { protocol: "http:", hostname: "127.0.0.1" },
                bootExtra: {
                  saveEndpoint: "/api/save",
                  saveToken: "tok-abc",
                },
                async showOpenFilePicker() {
                  return [serverOpenedHandle];
                },
                async showSaveFilePicker() {
                  httpPickerCount += 1;
                  return makeHandle("unused.yaml");
                },
                async fetch(url, opts) {
                  const parsedBody = JSON.parse(opts.body);
                  fetchCalls.push({
                    url,
                    method: opts.method,
                    token: opts.headers["X-AIR-Token"],
                    filename: parsedBody.filename,
                    hasYaml: parsedBody.yaml.includes("pulse-telemetry"),
                  });
                  if (failNextFetch) {
                    failNextFetch = false;
                    return {
                      ok: false,
                      status: 400,
                      async json() {
                        return { ok: false, error: "Bad filename" };
                      },
                    };
                  }
                  return {
                    ok: true,
                    status: 200,
                    async json() {
                      return {
                        ok: true,
                        filename: parsedBody.filename,
                        path: "docs/70-validation/air/" + parsedBody.filename,
                      };
                    },
                  };
                },
              });
              await flush();
              s5.doc.getElementById("btn-save").click();
              await flush();
              s5.win.dispatchWindowEvent("keydown", {
                ctrlKey: true,
                metaKey: false,
                altKey: false,
                shiftKey: false,
                key: "s",
                preventDefault() {},
              });
              await flush();
              // Import via showOpenFilePicker, then save custom name to server.
              s5.doc.getElementById("btn-import").click();
              await flush();
              s5.doc.getElementById("btn-export").click();
              s5.doc.getElementById("export-fname").value =
                "air-review-v1.0-custom.yaml";
              s5.doc.getElementById("btn-server-save").click();
              await flush();
              s5.doc.getElementById("btn-save").click();
              await flush();
              failNextFetch = true;
              s5.doc.getElementById("btn-save").click();
              await flush();
              const httpErrorToast = s5.doc.getElementById("toast").textContent;

              // 6. Offline file:// ignores saveEndpoint and uses file picker.
              let offlineFetchCount = 0;
              let offlinePickerCount = 0;
              const s6 = boot({
                reviewYaml: input.sampleYaml,
                location: { protocol: "file:" },
                bootExtra: { saveEndpoint: "/api/save", saveToken: "x" },
                async fetch() {
                  offlineFetchCount += 1;
                  return { ok: true, status: 200, async json() { return {}; } };
                },
                async showSaveFilePicker() {
                  offlinePickerCount += 1;
                  return makeHandle("offline.yaml");
                },
              });
              await flush();
              s6.doc.getElementById("btn-save").click();
              await flush();

              // 7. Permission denied skips createWritable and reports toast.
              const deniedHandle = makeHandle("denied.yaml", {
                initialPerm: "prompt",
                requestPermResult: "denied",
              });
              const s7 = boot({
                reviewYaml: input.sampleYaml,
                indexedDB: makeMockIndexedDb(
                  {
                    air_review_handles: {
                      file_handles: new Map([[idbKey, deniedHandle]]),
                    },
                  },
                  false
                ),
              });
              await flush();
              s7.doc.getElementById("btn-save").click();
              await flush();
              const deniedToast = s7.doc.getElementById("toast").textContent;

              // 8. Without File System Access API, Save opens export modal.
              const s8 = boot({
                reviewYaml: input.sampleYaml,
                location: { protocol: "file:" },
              });
              await flush();
              s8.doc.getElementById("btn-save").click();
              await flush();
              const noFsModalHidden =
                s8.doc.getElementById("modal-backdrop").hidden;
              const noFsHasDownloadBtn = Boolean(
                s8.doc.getElementById("btn-dl-yaml")
              );

              // 9. showOpenFilePicker AbortError cancels; SecurityError falls
              //    back to #file-import.click().
              let openErrMode = "abort";
              const s9 = boot({
                reviewYaml: input.sampleYaml,
                async showOpenFilePicker() {
                  const err = new Error("open failed");
                  err.name =
                    openErrMode === "abort" ? "AbortError" : "SecurityError";
                  throw err;
                },
              });
              await flush();
              let fileInputClicks = 0;
              const origFileClick = s9.doc.getElementById("file-import").click;
              s9.doc.getElementById("file-import").click = function () {
                fileInputClicks += 1;
                return origFileClick.call(this);
              };
              s9.doc.getElementById("btn-import").click();
              await flush();
              const clicksAfterAbort = fileInputClicks;
              openErrMode = "security";
              s9.doc.getElementById("btn-import").click();
              await flush();
              const clicksAfterSecurity = fileInputClicks;

              // 10. Import after save resets #autosave-status to Linked; failed
              //     fallback #file-import preserves active ui.fileHandle.
              const prevHandle = makeHandle("first.yaml");
              const nextHandle = makeHandle("second.yaml", {
                fileText: input.importedYaml,
              });
              class MockFileReader {
                readAsText(file) {
                  this.result = file._content;
                  if (typeof this.onload === "function") {
                    this.onload();
                  }
                }
              }
              const s10 = boot({
                reviewYaml: input.sampleYaml,
                FileReader: MockFileReader,
                async showSaveFilePicker() {
                  return prevHandle;
                },
                async showOpenFilePicker() {
                  return [nextHandle];
                },
              });
              await flush();
              s10.doc.getElementById("btn-save").click();
              await flush();
              // Now import nextHandle via showOpenFilePicker.
              s10.doc.getElementById("btn-import").click();
              await flush();
              const statusAfterImport =
                s10.doc.getElementById("autosave-status").textContent;
              // Trigger malformed fallback #file-import: must keep nextHandle.
              s10.doc.getElementById("file-import").dispatchEvent("change", {
                target: {
                  files: [{ name: "broken.yaml", _content: "bad: [yaml" }],
                  value: "broken.yaml",
                },
              });
              await flush();
              s10.doc.getElementById("btn-save").click();
              await flush();
              const writesAfterBadFallbackImport = nextHandle.writes.length;

              // 11. Held Ctrl+S (repeat: true) calls preventDefault without
              //     saving, and overlapping Save clicks wait for in-flight.
              let resolvePendingFetch = null;
              let inflightFetchCount = 0;
              const s11 = boot({
                reviewYaml: input.sampleYaml,
                location: { protocol: "http:", hostname: "127.0.0.1" },
                bootExtra: {
                  saveEndpoint: "/api/save",
                  saveToken: "tok-guard",
                },
                fetch() {
                  inflightFetchCount += 1;
                  return new Promise((resolve) => {
                    resolvePendingFetch = () =>
                      resolve({
                        ok: true,
                        status: 200,
                        async json() {
                          return {
                            ok: true,
                            filename: "air-review-v1.0.yaml",
                            path: "docs/70-validation/air/air-review-v1.0.yaml",
                          };
                        },
                      });
                  });
                },
              });
              await flush();
              let repeatPrevented = false;
              s11.win.dispatchWindowEvent("keydown", {
                ctrlKey: true,
                metaKey: false,
                altKey: false,
                shiftKey: false,
                repeat: true,
                key: "s",
                preventDefault() {
                  repeatPrevented = true;
                },
              });
              await flush();
              const fetchCountAfterRepeat = inflightFetchCount;
              // Trigger two concurrent saves before first fetch resolves.
              s11.doc.getElementById("btn-save").click();
              s11.doc.getElementById("btn-save").click();
              await flush();
              const fetchCountWhileInflight = inflightFetchCount;
              resolvePendingFetch();
              await flush();
              // After completion, a new Save is allowed again.
              s11.doc.getElementById("btn-save").click();
              await flush();
              const fetchCountAfterRelease = inflightFetchCount;
              resolvePendingFetch();
              await flush();

              console.log(
                JSON.stringify({
                  firstPickerId: savePickerCalls[0].id,
                  firstPickerSuggested: savePickerCalls[0].suggestedName,
                  firstPickerHasStartIn: Object.hasOwn(
                    savePickerCalls[0],
                    "startIn"
                  ),
                  secondPickerId: savePickerCalls[1].id,
                  secondPickerStartInMatchesHandle1:
                    savePickerCalls[1].startIn === handle1,
                  savePickerCount: savePickerCalls.length,
                  handle1Writes: handle1.writes.length,
                  handle2Writes: handle2.writes.length,
                  ctrlSPrevented,
                  storedHandleName,
                  openPickerId: openPickerCalls[0].id,
                  openSavePickerCount,
                  openedWrites: openedHandle.writes.length,
                  openedWriteHasSummary:
                    openedHandle.writes[0] &&
                    openedHandle.writes[0].includes(
                      "Opened via showOpenFilePicker handle."
                    ),
                  restoreSavePickerCount,
                  restoredWrites: restoredHandle.writes.length,
                  restoredPermCalls: restoredHandle.permCalls,
                  memPickerCount,
                  memWrites: memHandle.writes.length,
                  httpPickerCount,
                  fetchCalls,
                  httpErrorToast,
                  offlineFetchCount,
                  offlinePickerCount,
                  deniedCreateWritableCalls: deniedHandle.createWritableCalls,
                  deniedToast,
                  noFsModalHidden,
                  noFsHasDownloadBtn,
                  clicksAfterAbort,
                  clicksAfterSecurity,
                  statusAfterImport,
                  writesAfterBadFallbackImport,
                  repeatPrevented,
                  fetchCountAfterRepeat,
                  fetchCountWhileInflight,
                  fetchCountAfterRelease,
                })
              );
            })();
            """,
            {"sampleYaml": sample_yaml, "importedYaml": imported_yaml},
        )

        self.assertEqual(res["firstPickerId"], "air-review-yaml")
        self.assertEqual(res["firstPickerSuggested"], "air-review-v1.0.yaml")
        self.assertFalse(res["firstPickerHasStartIn"])
        self.assertEqual(res["secondPickerId"], "air-review-yaml")
        self.assertTrue(res["secondPickerStartInMatchesHandle1"])
        self.assertEqual(res["savePickerCount"], 2)
        self.assertEqual(res["handle1Writes"], 3)
        self.assertEqual(res["handle2Writes"], 1)
        self.assertTrue(res["ctrlSPrevented"])
        self.assertEqual(res["storedHandleName"], "air-review-v1.0-copy.yaml")
        self.assertEqual(res["openPickerId"], "air-review-yaml")
        self.assertEqual(res["openSavePickerCount"], 0)
        self.assertEqual(res["openedWrites"], 1)
        self.assertTrue(res["openedWriteHasSummary"])
        self.assertEqual(res["restoreSavePickerCount"], 0)
        self.assertEqual(res["restoredWrites"], 1)
        self.assertEqual(
            res["restoredPermCalls"],
            [["query", "readwrite"], ["request", "readwrite"]],
        )
        self.assertEqual(res["memPickerCount"], 1)
        self.assertEqual(res["memWrites"], 2)
        self.assertEqual(res["httpPickerCount"], 0)
        self.assertEqual(
            res["fetchCalls"],
            [
                {
                    "url": "/api/save",
                    "method": "POST",
                    "token": "tok-abc",
                    "filename": "air-review-v1.0.yaml",
                    "hasYaml": True,
                },
                {
                    "url": "/api/save",
                    "method": "POST",
                    "token": "tok-abc",
                    "filename": "air-review-v1.0.yaml",
                    "hasYaml": True,
                },
                {
                    "url": "/api/save",
                    "method": "POST",
                    "token": "tok-abc",
                    "filename": "air-review-v1.0-custom.yaml",
                    "hasYaml": True,
                },
                {
                    "url": "/api/save",
                    "method": "POST",
                    "token": "tok-abc",
                    "filename": "air-review-v1.0-custom.yaml",
                    "hasYaml": True,
                },
                {
                    "url": "/api/save",
                    "method": "POST",
                    "token": "tok-abc",
                    "filename": "air-review-v1.0-custom.yaml",
                    "hasYaml": True,
                },
            ],
        )
        self.assertEqual(res["httpErrorToast"], "Save failed: Bad filename")
        self.assertEqual(res["offlineFetchCount"], 0)
        self.assertEqual(res["offlinePickerCount"], 1)
        self.assertEqual(res["deniedCreateWritableCalls"], 0)
        self.assertEqual(
            res["deniedToast"],
            "Save failed: Write permission denied for selected file.",
        )
        self.assertFalse(res["noFsModalHidden"])
        self.assertTrue(res["noFsHasDownloadBtn"])
        self.assertEqual(res["clicksAfterAbort"], 0)
        self.assertEqual(res["clicksAfterSecurity"], 1)
        self.assertEqual(res["statusAfterImport"], "Linked: second.yaml")
        self.assertEqual(res["writesAfterBadFallbackImport"], 1)
        self.assertTrue(res["repeatPrevented"])
        self.assertEqual(res["fetchCountAfterRepeat"], 0)
        self.assertEqual(res["fetchCountWhileInflight"], 1)
        self.assertEqual(res["fetchCountAfterRelease"], 2)

    def test_app_js_evidence_component_kind_pill_and_drilldown_modal(
        self,
    ) -> None:
        model = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        dec0 = model["decisions"][0]
        dec0["evidence"] = [
            {
                "path": "src/net/packet.hpp",
                "lines": "10-25",
                "symbol": "net::Packet",
                "component_kind": "struct",
                "kind": "source",
                "summary": "Packet header layout.",
            },
            {
                "path": "src/core/event_loop.cpp",
                "lines": "84-119",
                "symbol": "EventLoop::step",
                "kind": "source",
                "summary": "Single-threaded event step.",
            },
            {
                "path": "CMakeLists.txt",
                "lines": "1-48",
                "symbol": None,
                "kind": "build",
                "summary": "Top-level CMake definition.",
            },
        ]
        review_yaml = yaml.safe_dump(model, sort_keys=False)

        res = _run_node(
            """
            const fs = require("fs");
            const vm = require("vm");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirMermaid = require(
              "./assets/templates/app/mermaid-offline.js"
            );
            const AirState = require("./assets/templates/app/state.js");
            const indexHtml = fs.readFileSync(
              "./assets/templates/app/index.html",
              "utf8"
            );
            const appJs = fs.readFileSync(
              "./assets/templates/app/app.js",
              "utf8"
            );
            const input = JSON.parse(fs.readFileSync(0, "utf8"));

            function parseTags(html) {
              const out = [];
              const re = /<([a-zA-Z][a-zA-Z0-9-]*)([^>]*)>/g;
              let m;
              while ((m = re.exec(html)) !== null) {
                const tag = m[1].toLowerCase();
                const rawAttrs = m[2];
                const attrs = {};
                const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
                let am;
                while ((am = attrRe.exec(rawAttrs)) !== null) {
                  attrs[am[1]] = am[2] !== undefined ? am[2] : "";
                }
                out.push({ tag, attrs });
              }
              return out;
            }

            function makeEl(tag, attrs) {
              const listeners = {};
              const dataset = {};
              for (const [k, v] of Object.entries(attrs || {})) {
                if (k.startsWith("data-")) {
                  const camel = k
                    .slice(5)
                    .replace(/-([a-z])/g, (_, c) => c.toUpperCase());
                  dataset[camel] = v;
                }
              }
              let innerHtmlVal = "";
              let parsedChildren = [];
              const el = {
                tagName: tag.toUpperCase(),
                id: (attrs && attrs.id) || "",
                hidden: Boolean(attrs && Object.hasOwn(attrs, "hidden")),
                textContent: "",
                value: (attrs && attrs.value) || "",
                dataset,
                attrs: Object.assign({}, attrs),
                className: (attrs && attrs.class) || "",
                classList: {
                  toggle() {},
                  contains() { return false; },
                },
                get innerHTML() {
                  return innerHtmlVal;
                },
                set innerHTML(v) {
                  innerHtmlVal = String(v || "");
                  parsedChildren = parseTags(innerHtmlVal).map((t) => {
                    const child = makeEl(t.tag, t.attrs);
                    if (child.id) {
                      elements[child.id] = child;
                    }
                    return child;
                  });
                },
                setAttribute(k, v) {
                  el.attrs[k] = String(v);
                },
                addEventListener(type, fn) {
                  if (!listeners[type]) listeners[type] = [];
                  listeners[type].push(fn);
                },
                click() {
                  for (const fn of listeners.click || []) {
                    fn({ target: el, preventDefault() {} });
                  }
                },
                querySelectorAll(sel) {
                  const m = /^\\[data-([a-z0-9-]+)\\]$/.exec(sel);
                  if (m) {
                    const key = "data-" + m[1];
                    return parsedChildren.filter((c) =>
                      Object.hasOwn(c.attrs, key)
                    );
                  }
                  return [];
                },
                querySelector() {
                  return null;
                },
                insertAdjacentHTML() {},
              };
              return el;
            }

            const elements = {};
            for (const t of parseTags(indexHtml)) {
              if (t.attrs.id) {
                elements[t.attrs.id] = makeEl(t.tag, t.attrs);
              }
            }
            const docListeners = {};
            const doc = {
              title: "",
              getElementById(id) {
                return elements[id] || null;
              },
              querySelectorAll() { return []; },
              addEventListener(type, fn) {
                if (!docListeners[type]) docListeners[type] = [];
                docListeners[type].push(fn);
              },
              createElement(tag) { return makeEl(tag, {}); },
            };
            const store = new Map();
            const ctx = {
              window: null,
              document: doc,
              addEventListener() {},
              scrollTo() {},
              localStorage: {
                getItem(k) { return store.has(k) ? store.get(k) : null; },
                setItem(k, v) { store.set(k, String(v)); },
                removeItem(k) { store.delete(k); },
              },
              location: { protocol: "file:", href: "file:///build/air/" },
              AirYaml,
              AirMermaid,
              AirState,
              AIR_BOOTSTRAP: {
                reviewYaml: input.reviewYaml,
                sourceFilename: "review.yaml",
                defaultReviewer: {
                  name: "Alice",
                  email: "alice@example.com",
                },
              },
              console,
              setTimeout() { return 1; },
              clearTimeout() {},
              encodeURIComponent,
              decodeURIComponent,
              JSON,
              Date,
              Array,
              Object,
              Map,
              Set,
              String,
              Number,
              Boolean,
              Math,
              RegExp,
              Error,
              Promise,
            };
            ctx.window = ctx;
            ctx.globalThis = ctx;
            vm.runInNewContext(appJs, ctx);
            for (const fn of docListeners.DOMContentLoaded || []) fn();

            // Click first decision button to render its evidence items.
            const decBtns = elements["domain-tree"].querySelectorAll(
              "[data-decision-id]"
            );
            const decBtn = decBtns.find(
              (b) => b.dataset.decisionId === input.decisionId
            );
            decBtn.click();

            const mainHtml = elements["main-content"].innerHTML;
            const evBtns = elements["main-content"].querySelectorAll(
              "[data-drilldown-ev]"
            );
            const payloads = evBtns.map((b) =>
              JSON.parse(decodeURIComponent(b.dataset.drilldownEv))
            );

            function inspectModalForBtn(btn) {
              btn.click();
              const mHtml = elements["modal-body"].innerHTML;
              const selMatch =
                /<select class="ct-kind">([\\s\\S]*?)<\\/select>/.exec(mHtml);
              const optsHtml = selMatch ? selMatch[1] : "";
              const optRe = /<option value="([^"]*)"([^>]*)>/g;
              const values = [];
              let selected = null;
              let om;
              while ((om = optRe.exec(optsHtml)) !== null) {
                values.push(om[1]);
                if (/\\bselected\\b/.test(om[2])) {
                  selected = om[1];
                }
              }
              return { values, selected };
            }

            const modals = evBtns.slice(0, 3).map(inspectModalForBtn);
            console.log(
              JSON.stringify({
                mainHtml,
                payloads: payloads.slice(0, 3),
                modals,
              })
            );
            """,
            {"reviewYaml": review_yaml, "decisionId": dec0["id"]},
        )

        self.assertIn(
            '<span class="pill pill-muted">struct</span>', res["mainHtml"]
        )
        self.assertEqual(res["mainHtml"].count('pill-muted">struct<'), 1)
        self.assertEqual(res["payloads"][0]["component_kind"], "struct")
        self.assertEqual(res["payloads"][1]["component_kind"], "")
        self.assertEqual(res["payloads"][2]["component_kind"], "")

        expected_kinds = [
            "",
            "file",
            "module",
            "namespace",
            "class",
            "struct",
            "union",
            "enum",
            "function",
            "method",
            "template",
            "typedef",
            "using",
            "define",
            "constant",
            "block",
            "other",
        ]
        self.assertEqual(res["modals"][0]["values"], expected_kinds)
        self.assertEqual(res["modals"][0]["selected"], "struct")
        self.assertEqual(res["modals"][1]["selected"], "function")
        self.assertEqual(res["modals"][2]["selected"], "file")

    def test_app_js_decision_reference_links_and_colours(self) -> None:
        model = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        by_id = {d["id"]: d for d in model["decisions"]}
        base = copy.deepcopy(by_id["ERR-001"])
        for new_id in ("PROJ-001", "SEC-002", "PEND-001", "APROJ-0012"):
            clone = copy.deepcopy(base)
            clone["id"] = new_id
            clone["title"] = "Decision " + new_id
            model["decisions"].append(clone)
        by_id = {d["id"]: d for d in model["decisions"]}
        proj = by_id["PROJ-001"]
        proj["human_decision"]["disposition"] = "change_to_option"
        proj["relationships"]["impacts"] = ["SEC-002", "APROJ-0012"]
        proj["lifecycle"]["approval_status"] = "pending"
        by_id["SEC-002"]["lifecycle"]["approval_status"] = "approved"
        pend = by_id["PEND-001"]
        pend["lifecycle"]["approval_status"] = "pending"
        pend["human_decision"]["disposition"] = "pending"
        pend["relationships"]["reconsideration_required"] = True
        by_id["APROJ-0012"]["lifecycle"]["approval_status"] = "pending"
        arch = by_id["ARCH-001"]
        arch["human_decision"]["disposition"] = "change_to_option"
        arch["relationships"]["depends_on"] = ["PEND-001"]
        arch["relationships"]["impacts"] = ["SEC-002"]
        arch["relationships"]["related_decisions"] = [
            "SEC-002",
            "PEND-001",
            "MISSING-999",
        ]
        arch["relationships"]["related_requirements"] = ["SYS_APP_0001"]
        arch["relationships"]["related_components"] = ["CMakeLists.txt"]
        review_yaml = yaml.safe_dump(model, sort_keys=False)

        res = _run_node(
            """
            const fs = require("fs");
            const vm = require("vm");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirMermaid = require(
              "./assets/templates/app/mermaid-offline.js"
            );
            const AirState = require("./assets/templates/app/state.js");
            const indexHtml = fs.readFileSync(
              "./assets/templates/app/index.html",
              "utf8"
            );
            const appJs = fs.readFileSync(
              "./assets/templates/app/app.js",
              "utf8"
            );
            const input = JSON.parse(fs.readFileSync(0, "utf8"));

            function parseTags(html) {
              const out = [];
              const re = /<([a-zA-Z][a-zA-Z0-9-]*)([^>]*)>/g;
              let m;
              while ((m = re.exec(html)) !== null) {
                const tag = m[1].toLowerCase();
                const rawAttrs = m[2];
                const attrs = {};
                const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
                let am;
                while ((am = attrRe.exec(rawAttrs)) !== null) {
                  attrs[am[1]] = am[2] !== undefined ? am[2] : "";
                }
                out.push({ tag, attrs });
              }
              return out;
            }

            function makeEl(tag, attrs) {
              const listeners = {};
              const dataset = {};
              for (const [k, v] of Object.entries(attrs || {})) {
                if (k.startsWith("data-")) {
                  const camel = k
                    .slice(5)
                    .replace(/-([a-z])/g, (_, c) => c.toUpperCase());
                  dataset[camel] = v;
                }
              }
              let innerHtmlVal = "";
              let parsedChildren = [];
              const el = {
                tagName: tag.toUpperCase(),
                id: (attrs && attrs.id) || "",
                hidden: Boolean(attrs && Object.hasOwn(attrs, "hidden")),
                textContent: "",
                value: (attrs && attrs.value) || "",
                dataset,
                attrs: Object.assign({}, attrs),
                className: (attrs && attrs.class) || "",
                classList: {
                  toggle() {},
                  contains() { return false; },
                },
                get innerHTML() {
                  return innerHtmlVal;
                },
                set innerHTML(v) {
                  innerHtmlVal = String(v || "");
                  parsedChildren = parseTags(innerHtmlVal).map((t) => {
                    const child = makeEl(t.tag, t.attrs);
                    if (child.id) {
                      elements[child.id] = child;
                    }
                    return child;
                  });
                },
                setAttribute(k, v) {
                  el.attrs[k] = String(v);
                },
                addEventListener(type, fn) {
                  if (!listeners[type]) listeners[type] = [];
                  listeners[type].push(fn);
                },
                click() {
                  for (const fn of listeners.click || []) {
                    fn({ target: el, preventDefault() {} });
                  }
                },
                querySelectorAll(sel) {
                  const m =
                    /^([a-z0-9]+)?\\[data-([a-z0-9-]+)\\]$/.exec(sel);
                  if (!m) return [];
                  const tag = m[1] || null;
                  const key = "data-" + m[2];
                  return parsedChildren.filter(
                    (c) =>
                      Object.hasOwn(c.attrs, key) &&
                      (!tag || c.tagName.toLowerCase() === tag)
                  );
                },
                querySelector() {
                  return null;
                },
                insertAdjacentHTML() {},
              };
              return el;
            }

            const elements = {};
            for (const t of parseTags(indexHtml)) {
              if (t.attrs.id) {
                elements[t.attrs.id] = makeEl(t.tag, t.attrs);
              }
            }
            const docListeners = {};
            const doc = {
              title: "",
              getElementById(id) {
                return elements[id] || null;
              },
              querySelectorAll() { return []; },
              addEventListener(type, fn) {
                if (!docListeners[type]) docListeners[type] = [];
                docListeners[type].push(fn);
              },
              createElement(tag) { return makeEl(tag, {}); },
            };
            const store = new Map();
            const ctx = {
              window: null,
              document: doc,
              addEventListener() {},
              scrollTo() {},
              localStorage: {
                getItem(k) { return store.has(k) ? store.get(k) : null; },
                setItem(k, v) { store.set(k, String(v)); },
                removeItem(k) { store.delete(k); },
              },
              location: { protocol: "file:", href: "file:///build/air/" },
              AirYaml,
              AirMermaid,
              AirState,
              AIR_BOOTSTRAP: {
                reviewYaml: input.reviewYaml,
                sourceFilename: "review.yaml",
                defaultReviewer: {
                  name: "Alice",
                  email: "alice@example.com",
                },
              },
              console,
              setTimeout() { return 1; },
              clearTimeout() {},
              encodeURIComponent,
              decodeURIComponent,
              JSON,
              Date,
              Array,
              Object,
              Map,
              Set,
              String,
              Number,
              Boolean,
              Math,
              RegExp,
              Error,
              Promise,
            };
            ctx.window = ctx;
            ctx.globalThis = ctx;
            vm.runInNewContext(appJs, ctx);
            for (const fn of docListeners.DOMContentLoaded || []) fn();

            const dashboardHtml = elements["main-content"].innerHTML;
            const main = elements["main-content"];
            const inspect = main
              .querySelectorAll("a[data-air-link-kind]")
              .find(
                (a) =>
                  a.dataset.airTargetId === "SEC-002" &&
                  String(a.attrs.class || "").includes("chip-btn")
              );
            inspect.click();
            const clickedHtml = elements["main-content"].innerHTML;
            const decBtns = elements["domain-tree"].querySelectorAll(
              "[data-decision-id]"
            );
            const archBtn = decBtns.find(
              (b) => b.dataset.decisionId === "ARCH-001"
            );
            archBtn.click();
            const archHtml = elements["main-content"].innerHTML;
            const pendBtn = decBtns.find(
              (b) => b.dataset.decisionId === "PEND-001"
            );
            pendBtn.click();
            const pendHtml = elements["main-content"].innerHTML;
            console.log(JSON.stringify({
              dashboardHtml,
              clickedHtml,
              archHtml,
              pendHtml,
            }));
            """,
            {"reviewYaml": review_yaml},
        )

        def anchors(html: str) -> list[dict[str, str]]:
            out = []
            for m in re.finditer(r"<a\b([^>]*)>([\s\S]*?)</a>", html):
                attrs: dict[str, str] = {}
                for am in re.finditer(
                    r'([a-zA-Z0-9_-]+)="([^"]*)"', m.group(1)
                ):
                    attrs[am.group(1)] = am.group(2)
                attrs["_text"] = m.group(2)
                out.append(attrs)
            return out

        def by_target(html: str, target: str) -> list[dict[str, str]]:
            return [
                a
                for a in anchors(html)
                if a.get("data-air-target-id") == target
            ]

        def group_html(html: str, label: str) -> str:
            m = re.search(
                r"<strong>"
                + re.escape(label)
                + r":</strong> <span class=\"inline-list\">"
                + r"([\s\S]*?)</span></div>",
                html,
            )
            return m.group(1) if m else ""

        def warning_boxes(html: str) -> list[tuple[str, str]]:
            return re.findall(
                r'<div class="(warning-box[^"]*)">([\s\S]*?)</div>',
                html,
            )

        dash = res["dashboardHtml"]
        dash_anchors = anchors(dash)
        proj_anchors = by_target(dash, "PROJ-001")
        self.assertTrue(proj_anchors)
        for anchor in proj_anchors:
            self.assertEqual(anchor["data-air-link-kind"], "decision")
            self.assertEqual(anchor["href"], "#decision/PROJ-001")
            self.assertNotIn("decision-ref-approved", anchor["class"])
        sec_anchors = by_target(dash, "SEC-002")
        self.assertTrue(sec_anchors)
        for anchor in sec_anchors:
            self.assertIn("decision-ref-approved", anchor["class"])
        inspect_anchors = [a for a in sec_anchors if "chip-btn" in a["class"]]
        self.assertTrue(inspect_anchors)
        self.assertEqual(inspect_anchors[0]["_text"], "Inspect SEC-002")
        self.assertEqual(inspect_anchors[0]["href"], "#decision/SEC-002")
        self.assertIn("decision-ref-approved", inspect_anchors[0]["class"])
        apro_anchors = by_target(dash, "APROJ-0012")
        self.assertTrue(apro_anchors)
        self.assertTrue(any(a["_text"] == "APROJ-0012" for a in apro_anchors))
        self.assertTrue(all("<a" not in a["_text"] for a in dash_anchors))
        stripped = re.sub(r"<a\b[^>]*>[\s\S]*?</a>", "", dash)
        self.assertNotIn("PROJ-001", stripped)
        self.assertNotIn("SEC-002", stripped)
        self.assertIn(
            "Marked as requiring reconsideration due to related changes.",
            stripped,
        )
        pend_anchors = by_target(dash, "PEND-001")
        self.assertTrue(pend_anchors)
        self.assertTrue(
            any(
                "chip-btn" in a["class"] and a["_text"] == "Inspect PEND-001"
                for a in pend_anchors
            )
        )

        dash_boxes = warning_boxes(dash)
        sec_boxes = [
            cls
            for cls, body in dash_boxes
            if 'data-air-target-id="PROJ-001"' in body
            and 'data-air-target-id="SEC-002"' in body
        ]
        self.assertTrue(sec_boxes)
        self.assertEqual(sec_boxes[0], "warning-box warning-box-approved")
        apro_boxes = [
            cls
            for cls, body in dash_boxes
            if 'data-air-target-id="APROJ-0012"' in body
        ]
        self.assertTrue(apro_boxes)
        self.assertEqual(apro_boxes[0], "warning-box")
        pend_boxes = [
            cls for cls, body in dash_boxes if "Inspect PEND-001" in body
        ]
        self.assertTrue(pend_boxes)
        self.assertEqual(pend_boxes[0], "warning-box")

        arch = res["archHtml"]
        self.assertIn('href="#decision/ARCH-001"', arch)
        self.assertIn('href="#decision/SEC-002"', arch)
        depends = group_html(arch, "Depends on")
        self.assertTrue(by_target(depends, "PEND-001"))
        self.assertNotIn("decision-ref-approved", depends)
        impacts = group_html(arch, "Impacts")
        impact_sec = by_target(impacts, "SEC-002")
        self.assertTrue(impact_sec)
        self.assertIn("decision-ref-approved", impact_sec[0]["class"])
        related = group_html(arch, "Related decisions")
        rel_sec = by_target(related, "SEC-002")
        rel_pend = by_target(related, "PEND-001")
        self.assertTrue(rel_sec)
        self.assertTrue(rel_pend)
        self.assertIn("decision-ref-approved", rel_sec[0]["class"])
        self.assertNotIn("decision-ref-approved", rel_pend[0]["class"])
        self.assertIn('<span class="pill">MISSING-999</span>', related)
        self.assertNotIn('data-air-target-id="MISSING-999"', arch)
        reqs = group_html(arch, "Related requirements")
        self.assertIn("SYS_APP_0001", reqs)
        self.assertNotIn("data-air-link-kind", reqs)
        comps = group_html(arch, "Related components")
        self.assertIn("CMakeLists.txt", comps)
        self.assertNotIn("data-air-link-kind", comps)
        self.assertIn("SEC-002 — Decision SEC-002", res["clickedHtml"])
        arch_boxes = warning_boxes(arch)
        arch_sec_boxes = [
            cls
            for cls, body in arch_boxes
            if 'data-air-target-id="ARCH-001"' in body
            and 'data-air-target-id="SEC-002"' in body
        ]
        self.assertTrue(arch_sec_boxes)
        self.assertEqual(arch_sec_boxes[0], "warning-box warning-box-approved")
        self.assertIn('<div class="warning-box">', res["pendHtml"])
        self.assertNotIn("warning-box-approved", res["pendHtml"])


if __name__ == "__main__":
    unittest.main()
