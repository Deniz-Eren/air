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
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from generate_app import generate_app
from generate_app import main as generate_app_main
from validate_review import compute_content_sha256, validate_review_data

APP_TPL_DIR = ROOT / "assets" / "templates" / "app"
SAMPLE_YAML = ROOT / "assets" / "examples" / "sample-review.yaml"
STARTER_YAML = ROOT / "assets" / "templates" / "questionnaire-starter.yaml"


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
            "showSaveFilePicker",
            "data-drilldown-ev",
            "openDrillDownModal",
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

        index_html = (APP_TPL_DIR / "index.html").read_text(encoding="utf-8")
        for tab in (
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

            // Invalid line range must be rejected.
            let badLinesErr = "";
            try {
              AirState.createDrillDownRequest(
                model,
                {
                  title: "Bad lines",
                  description: "Should fail",
                  drill_down_mode: "line_by_line",
                  code_targets: [{ path: "src/a.cpp", lines: "abc" }],
                },
                alice,
                "2026-12-14T09:00:00Z"
              );
            } catch (e) {
              badLinesErr = e.message;
            }

            // Record valid drill_down_code request.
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
              badLinesErr, req, frozenErrors, metrics, manifest, exported
            }));
            """,
            {"model": model},
        )

        self.assertIn("Invalid line range", res["badLinesErr"])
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
        self.assertEqual(res["stackInvis"].count("marker-end="), 0)
        self.assertNotIn("direction", res["stackInvis"])
        self.assertNotIn("linkStyle", res["stackInvis"])
        self.assertIn("Top", res["stackInvis"])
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


if __name__ == "__main__":
    unittest.main()
