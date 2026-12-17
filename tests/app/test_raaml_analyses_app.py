##
# @file     test_raaml_analyses_app.py
# @brief    Automated tests for the RAAML Analyses view and app generation
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for RAAML HTML generation, RAAML Analyses view, and link routing."""

# need:: VER_APP_0009

from __future__ import annotations

import copy
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))
sys.path.insert(0, str(ROOT / "tests" / "app"))

from generate_app import (
    create_review_server,
    generate_app,
)
from generate_app import main as generate_app_main
from raaml_integration import (
    RaamlLinkError,
    RaamlUnavailableError,
    RaamlValidationError,
    discover_raaml_backend,
)
from test_raaml_integration import (
    VALID_FMEA_YAML,
    VALID_FTA_YAML,
    VALID_SUBTREE_FTA_YAML,
    _build_mock_raaml_backend,
)
from validate_review import validate_review_data

SAMPLE_YAML = ROOT / "assets" / "examples" / "sample-review.yaml"


def _run_node(script: str, stdin_obj: Any = None) -> Any:
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        input=json.dumps(stdin_obj) if stdin_obj is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node script failed (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _create_raaml_fixture_repo(
    base_dir: Path,
    *,
    include_extra_unlinked_cw: bool = False,
) -> tuple[Path, Path, dict[str, Any]]:
    """Create a target repo with source files, RAAML YAMLs, and review YAML."""
    repo = base_dir / "target-repo"
    (repo / "src" / "mm").mkdir(parents=True)
    (repo / "src" / "runtime").mkdir(parents=True)
    (repo / "src" / "storage").mkdir(parents=True)
    (repo / "docs" / "70-validation" / "air").mkdir(parents=True)
    (repo / "docs" / "70-validation" / "raaml" / "fta" / "kernel-panic").mkdir(
        parents=True
    )
    (
        repo
        / "docs"
        / "70-validation"
        / "raaml"
        / "fta"
        / "kernel-panic"
        / "subtrees"
    ).mkdir(parents=True)
    (
        repo / "docs" / "70-validation" / "raaml" / "fmea" / "page-allocator"
    ).mkdir(parents=True)

    # Create cited source files with enough lines for all evidence/targets.
    src_lines = "\n".join(f"// line {i}" for i in range(1, 220)) + "\n"
    for rel in (
        "src/runtime/event_loop.cpp",
        "src/storage/sqlite_store.cpp",
        "src/mm/fault.c",
        "src/mm/alloc.c",
    ):
        (repo / rel).write_text(src_lines, encoding="utf-8")

    fta_rel = "docs/70-validation/raaml/fta/kernel-panic/panic.yaml"
    sub_rel = (
        "docs/70-validation/raaml/fta/kernel-panic/subtrees/allocator-oom.yaml"
    )
    fmea_rel = (
        "docs/70-validation/raaml/fmea/page-allocator/loss-of-function.yaml"
    )
    (repo / fta_rel).write_text(VALID_FTA_YAML, encoding="utf-8")
    (repo / sub_rel).write_text(VALID_SUBTREE_FTA_YAML, encoding="utf-8")
    (repo / fmea_rel).write_text(VALID_FMEA_YAML, encoding="utf-8")

    model = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
    for dec in model.get("decisions", []):
        for ev in dec.get("evidence", []):
            ev_path = repo / ev["path"]
            if not ev_path.exists():
                ev_path.parent.mkdir(parents=True, exist_ok=True)
                ev_path.write_text(src_lines, encoding="utf-8")

    exps = model["review_evolution"]["expansion_requests"]
    exps.extend(
        [
            {
                "id": "AIR-EXP-002",
                "type": "raaml_fta",
                "kind": "investigation",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "section": "core_topology",
                    "question_id": "ARCH-001",
                },
                "request": {
                    "title": "FTA for kernel panic during page fault",
                    "description": "Examine guard barrier and OOM subtree.",
                    "raaml_request": {
                        "unwanted_event": "Kernel panic during page fault",
                        "subdir": "fta/kernel-panic",
                        "controls_to_examine": ["Guard page barrier"],
                    },
                },
                "requested_actions": [
                    "investigate_existing_implementation",
                    "generate_raaml_fta",
                ],
                "created_at": "2026-12-17T10:00:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Generated FTA.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            },
            {
                "id": "AIR-EXP-003",
                "type": "raaml_fmea",
                "kind": "investigation",
                "priority": "medium",
                "target": {
                    "domain": "system_architecture",
                    "section": "core_topology",
                    "question_id": "ARCH-001",
                },
                "request": {
                    "title": "FMEA for page-allocator",
                    "description": "Analyze LossOfFunction and RPN history.",
                    "raaml_request": {
                        "component_name": "page-allocator",
                        "subdir": "fmea/page-allocator",
                        "failure_modes": ["LossOfFunction"],
                    },
                },
                "requested_actions": [
                    "investigate_existing_implementation",
                    "generate_raaml_fmea",
                ],
                "created_at": "2026-12-17T10:05:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Generated FMEA.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            },
            {
                "id": "AIR-EXP-004",
                "type": "drill_down_code",
                "kind": "investigation",
                "priority": "high",
                "target": {
                    "domain": "system_architecture",
                    "section": "core_topology",
                    "question_id": "ARCH-001",
                    "code_targets": [
                        {
                            "path": "src/mm/fault.c",
                            "symbol": "page_fault_handler",
                            "lines": "10-45",
                            "kind": "function",
                        }
                    ],
                },
                "request": {
                    "title": "Drill down into page_fault_handler",
                    "description": "Inspect guard checks.",
                    "drill_down_mode": "function_overview",
                },
                "requested_actions": [
                    "inspect_source_targets",
                    "generate_code_walkthrough",
                ],
                "created_at": "2026-12-17T10:08:00Z",
                "processing": {
                    "status": "resolved",
                    "agent_response": "Generated walkthrough.",
                    "resolved_in_version": "1.0",
                },
                "review_impact": {
                    "questionnaire_update_required": True,
                    "existing_answers_must_be_preserved": True,
                    "new_questions_require_approval": True,
                },
            },
        ]
    )

    walkthroughs = [
        {
            "id": "AIR-CW-001",
            "title": "Page fault handler walkthrough",
            "mode": "function_overview",
            "expansion_request_id": "AIR-EXP-004",
            "summary": "Walkthrough of page_fault_handler and guard checks.",
            "targets": [
                {
                    "path": "src/mm/fault.c",
                    "symbol": "page_fault_handler",
                    "lines": "10-45",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "lifecycle": {
                "review_status": "unreviewed",
                "approval_status": "pending",
                "approved_in_version": None,
            },
            "approvals": [],
            "comments": [],
        }
    ]
    if include_extra_unlinked_cw:
        walkthroughs.append(
            {
                "id": "AIR-CW-002",
                "title": "Unlinked storage walkthrough",
                "mode": "function_overview",
                "expansion_request_id": "AIR-EXP-004",
                "summary": "Storage helper not linked from RAAML.",
                "targets": [
                    {
                        "path": "src/storage/sqlite_store.cpp",
                        "symbol": "SqliteStore::flush",
                        "lines": "10-30",
                        "kind": "method",
                    }
                ],
                "related_decisions": [],
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                },
                "approvals": [],
                "comments": [],
            }
        )
    model["code_walkthroughs"] = walkthroughs

    model["raaml_analyses"] = [
        {
            "id": "AIR-RAAML-001",
            "title": "Kernel panic fault tree",
            "analysis_type": "fta",
            "yaml_path": fta_rel,
            "transfer_yaml_paths": [sub_rel],
            "expansion_request_id": "AIR-EXP-002",
            "summary": "Fault tree for panic paths and guard barriers.",
            "unwanted_event": "Kernel panic during page fault",
            "controls_assessed": [
                "Guard page barrier",
                "Allocator pressure cap",
            ],
            "targets": [
                {
                    "path": "src/mm/fault.c",
                    "symbol": "page_fault_handler",
                    "lines": "10-45",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "element_links": [
                {
                    "element_id": "kernel-panic",
                    "link_text": "page_fault_handler",
                    "target_kind": "walkthrough",
                    "target_id": "AIR-CW-001",
                    "code_target": None,
                },
                {
                    "element_id": "unhandled-fault",
                    "link_text": "guard-check",
                    "target_kind": "decision",
                    "target_id": "ARCH-001",
                    "code_target": None,
                },
                {
                    "element_id": "bad-pte",
                    "link_text": "mm_walk",
                    "target_kind": "component",
                    "target_id": None,
                    "code_target": {
                        "path": "src/mm/fault.c",
                        "symbol": "mm_walk",
                        "lines": "50-88",
                        "kind": "function",
                    },
                },
                {
                    "element_id": "guard-disabled",
                    "link_text": "Guard page protection",
                    "target_kind": "raaml_analysis",
                    "target_id": "AIR-RAAML-002",
                    "code_target": None,
                },
            ],
            "lifecycle": {
                "review_status": "unreviewed",
                "approval_status": "pending",
                "approved_in_version": None,
            },
            "approvals": [],
            "comments": [],
        },
        {
            "id": "AIR-RAAML-002",
            "title": "Page allocator LossOfFunction FMEA",
            "analysis_type": "fmea",
            "yaml_path": fmea_rel,
            "expansion_request_id": "AIR-EXP-003",
            "summary": "FMEA covering frame exhaustion and RPN reduction.",
            "component_name": "page-allocator",
            "controls_assessed": ["Slab watermark monitor"],
            "targets": [
                {
                    "path": "src/mm/alloc.c",
                    "symbol": "mm_alloc",
                    "lines": "12-64",
                    "kind": "function",
                }
            ],
            "related_decisions": ["ARCH-001"],
            "element_links": [
                {
                    "element_id": "page-allocator",
                    "link_text": "mm_alloc",
                    "target_kind": "component",
                    "target_id": None,
                    "code_target": {
                        "path": "src/mm/alloc.c",
                        "symbol": "mm_alloc",
                        "lines": "12-64",
                        "kind": "function",
                    },
                },
                {
                    "element_id": "panic-effect",
                    "link_text": "Kernel panics",
                    "target_kind": "raaml_analysis",
                    "target_id": "AIR-RAAML-001",
                    "code_target": None,
                },
            ],
            "lifecycle": {
                "review_status": "unreviewed",
                "approval_status": "pending",
                "approved_in_version": None,
            },
            "approvals": [],
            "comments": [],
        },
    ]

    review_path = repo / "docs" / "70-validation" / "air" / "review-v1.0.yaml"
    review_path.write_text(
        yaml.safe_dump(model, sort_keys=False), encoding="utf-8"
    )
    return repo, review_path, model


_MOCK_DOM_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const AirYaml = require("./assets/templates/app/yaml-codec.js");
const AirMermaid = require("./assets/templates/app/mermaid-offline.js");
const AirState = require("./assets/templates/app/state.js");

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const indexHtml = fs.readFileSync(input.indexHtmlPath, "utf8");
const reviewDataJs = fs.readFileSync(input.reviewDataJsPath, "utf8");
const appJs = fs.readFileSync("./assets/templates/app/app.js", "utf8");

function decodeEntities(s) {
  return String(s || "")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
}

function parseAttrs(raw) {
  const attrs = {};
  const re =
    /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
  let m;
  while ((m = re.exec(raw)) !== null) {
    const val =
      m[2] !== undefined
        ? m[2]
        : m[3] !== undefined
          ? m[3]
          : m[4] !== undefined
            ? m[4]
            : "";
    attrs[m[1]] = decodeEntities(val);
  }
  return attrs;
}

const VOID_TAGS = new Set([
  "area", "base", "br", "col", "embed", "hr", "img", "input",
  "link", "meta", "param", "source", "track", "wbr",
  "path", "rect", "circle", "line", "polygon", "polyline", "ellipse",
]);

function parseDomTree(html, elementsMap) {
  const root = { tagName: "ROOT", children: [] };
  const stack = [root];
  const tokenRe = new RegExp(
    "<!--[\\s\\S]*?-->|<\\/([a-zA-Z0-9_:-]+)\\s*>" +
      "|<([a-zA-Z0-9_:-]+)([^>]*)>|([^<]+)",
    "g"
  );
  let m;
  while ((m = tokenRe.exec(html)) !== null) {
    if (m[0].startsWith("<!--")) {
      continue;
    }
    if (m[1]) {
      const closeTag = m[1].toUpperCase();
      for (let i = stack.length - 1; i > 0; i -= 1) {
        if (stack[i].tagName === closeTag) {
          stack.length = i;
          break;
        }
      }
      continue;
    }
    if (m[4] !== undefined) {
      const parent = stack[stack.length - 1];
      if (parent && parent.tagName !== "ROOT") {
        parent.textContent += decodeEntities(m[4]);
        if (parent.tagName === "TEXTAREA") {
          parent.value += decodeEntities(m[4]);
        }
      }
      continue;
    }
    const tag = m[2].toLowerCase();
    const rawAttrs = m[3] || "";
    const selfClosing = rawAttrs.trim().endsWith("/") || VOID_TAGS.has(tag);
    const attrs = parseAttrs(rawAttrs.replace(/\/\s*$/, ""));
    const node = makeEl(tag, attrs, elementsMap);
    const parent = stack[stack.length - 1];
    node.parentElement = parent === root ? null : parent;
    parent.children.push(node);
    if (tag === "option" && parent.tagName === "SELECT") {
      if (Object.hasOwn(attrs, "selected") || !parent._hasOption) {
        parent.value = attrs.value || "";
        parent._hasOption = true;
      }
    }
    if (attrs.id) {
      elementsMap[attrs.id] = node;
    }
    if (!selfClosing) {
      stack.push(node);
    }
  }
  return root.children;
}

function collectDescendants(node, out) {
  for (const ch of node.children) {
    out.push(ch);
    collectDescendants(ch, out);
  }
}

function clearDescendantIds(node, elementsMap) {
  for (const ch of node.children) {
    if (ch.id && elementsMap[ch.id] === ch) {
      delete elementsMap[ch.id];
    }
    clearDescendantIds(ch, elementsMap);
  }
}

function matchesSelector(el, sel) {
  if (sel.startsWith("#")) {
    return el.id === sel.slice(1);
  }
  if (sel.startsWith(".")) {
    const cls = sel.slice(1);
    return el.className.split(/\s+/).includes(cls);
  }
  const attrEq = /^([a-zA-Z0-9_-]*)\[([a-zA-Z0-9_-]+)="([^"]*)"\]$/.exec(sel);
  if (attrEq) {
    if (attrEq[1] && el.tagName !== attrEq[1].toUpperCase()) {
      return false;
    }
    return el.attrs[attrEq[2]] === attrEq[3];
  }
  const attrHas = /^([a-zA-Z0-9_-]*)\[([a-zA-Z0-9_-]+)\]$/.exec(sel);
  if (attrHas) {
    if (attrHas[1] && el.tagName !== attrHas[1].toUpperCase()) {
      return false;
    }
    return Object.hasOwn(el.attrs, attrHas[2]);
  }
  return el.tagName === sel.toUpperCase();
}

function makeEl(tag, attrs, elementsMap) {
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
  const el = {
    tagName: tag.toUpperCase(),
    id: (attrs && attrs.id) || "",
    hidden: Boolean(attrs && Object.hasOwn(attrs, "hidden")),
    disabled: Boolean(attrs && Object.hasOwn(attrs, "disabled")),
    checked: Boolean(attrs && Object.hasOwn(attrs, "checked")),
    required: Boolean(attrs && Object.hasOwn(attrs, "required")),
    textContent: "",
    value: (attrs && attrs.value) || "",
    dataset,
    attrs: Object.assign({}, attrs),
    className: (attrs && attrs.class) || "",
    children: [],
    parentElement: null,
    onclick: null,
    onsubmit: null,
    classList: {
      toggle(cls, force) {
        const set = new Set(el.className.split(/\s+/).filter(Boolean));
        if (force === undefined) {
          if (set.has(cls)) { set.delete(cls); } else { set.add(cls); }
        } else if (force) {
          set.add(cls);
        } else {
          set.delete(cls);
        }
        el.className = Array.from(set).join(" ");
      },
      contains(cls) {
        return el.className.split(/\s+/).includes(cls);
      },
    },
    get innerHTML() {
      return innerHtmlVal;
    },
    set innerHTML(v) {
      clearDescendantIds(el, elementsMap);
      innerHtmlVal = String(v || "");
      el.children = parseDomTree(innerHtmlVal, elementsMap);
      for (const ch of el.children) {
        ch.parentElement = el;
      }
    },
    insertAdjacentHTML(_pos, frag) {
      const added = parseDomTree(String(frag || ""), elementsMap);
      for (const ch of added) {
        ch.parentElement = el;
        el.children.push(ch);
      }
    },
    remove() {
      if (el.parentElement) {
        el.parentElement.children = el.parentElement.children.filter(
          (c) => c !== el
        );
      }
    },
    addEventListener(type, fn) {
      (listeners[type] = listeners[type] || []).push(fn);
    },
    dispatch(type, ev) {
      const evt = Object.assign({
        target: el,
        defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; },
        stopPropagation() {},
      }, ev || {});
      if (type === "click" && typeof el.onclick === "function") {
        el.onclick(evt);
      }
      if (type === "submit" && typeof el.onsubmit === "function") {
        el.onsubmit(evt);
      }
      for (const fn of listeners[type] || []) {
        fn(evt);
      }
      return evt;
    },
    click() {
      if (el.disabled) {
        return null;
      }
      return el.dispatch("click");
    },
    querySelectorAll(sel) {
      const desc = [];
      collectDescendants(el, desc);
      return desc.filter((c) => matchesSelector(c, sel));
    },
    querySelector(sel) {
      const all = el.querySelectorAll(sel);
      return all.length > 0 ? all[0] : null;
    },
    setAttribute(k, v) {
      el.attrs[k] = String(v);
    },
    getAttribute(k) {
      return Object.hasOwn(el.attrs, k) ? el.attrs[k] : null;
    },
    scrollIntoView() {},
    focus() {},
  };
  return el;
}

const elements = {};
const rootChildren = parseDomTree(indexHtml, elements);
const docRoot = makeEl("html", {}, elements);
docRoot.children = rootChildren;

const storage = new Map();
const localStorage = {
  getItem(k) { return storage.has(k) ? storage.get(k) : null; },
  setItem(k, v) { storage.set(k, String(v)); },
  removeItem(k) { storage.delete(k); },
};

const winListeners = {};
const docObj = {
  getElementById(id) { return elements[id] || null; },
  querySelectorAll(sel) { return docRoot.querySelectorAll(sel); },
  querySelector(sel) { return docRoot.querySelector(sel); },
  createElement(tag) { return makeEl(tag, {}, elements); },
  body: makeEl("body", {}, elements),
  addEventListener() {},
};

const winObj = {
  localStorage,
  AirYaml,
  AirMermaid,
  AirState,
  addEventListener(type, fn) {
    (winListeners[type] = winListeners[type] || []).push(fn);
  },
  dispatchWindow(type, ev) {
    for (const fn of winListeners[type] || []) {
      fn(ev || {});
    }
  },
  setTimeout: () => 0,
  clearTimeout: () => {},
  location: { protocol: "file:", hash: input.initialHash || "" },
};

const ctx = {
  window: winObj,
  document: docObj,
  localStorage,
  AirYaml,
  AirMermaid,
  AirState,
  setTimeout: () => 0,
  clearTimeout: () => {},
  encodeURIComponent,
  decodeURIComponent,
  JSON,
  Object,
  Array,
  Set,
  Map,
  String,
  Number,
  Boolean,
  Error,
  Date,
  Math,
  RegExp,
  Promise,
  console,
};

vm.runInNewContext(reviewDataJs, ctx);
if (input.reviewerOverride) {
  winObj.AIR_BOOTSTRAP.gitReviewer = input.reviewerOverride;
}
vm.runInNewContext(appJs, ctx);
"""


class RaamlAppGeneratorTests(unittest.TestCase):
    """Verify generate_app.py RAAML validation, offline bundle, and HTML."""

    def test_generate_app_renders_raaml_offline_data_and_standalone_html(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_raaml_fixture_repo(Path(tmp))
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                ensure_val_dir=True,
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent
            self.assertEqual(out_dir, (repo / "build" / "air").resolve())
            self.assertTrue(
                (
                    repo / "docs" / "70-validation" / "raaml" / "index.md"
                ).is_file()
            )

            fta_html = out_dir / "raaml" / "fta" / "kernel-panic" / "panic.html"
            sub_html = (
                out_dir
                / "raaml"
                / "fta"
                / "kernel-panic"
                / "subtrees"
                / "allocator-oom.html"
            )
            fmea_html = (
                out_dir
                / "raaml"
                / "fmea"
                / "page-allocator"
                / "loss-of-function.html"
            )
            self.assertTrue(fta_html.is_file())
            self.assertTrue(sub_html.is_file())
            self.assertTrue(fmea_html.is_file())

            fta_text = fta_html.read_text(encoding="utf-8")
            self.assertIn("based on OMG RAAML 1.1", fta_text)
            self.assertIn("#raaml/AIR-RAAML-001", fta_text)
            self.assertIn("data-air-link-kind='decision'", fta_text)
            self.assertIn("data-air-link-kind='walkthrough'", fta_text)
            self.assertIn("data-air-link-kind='component'", fta_text)
            self.assertIn("data-air-link-kind='raaml_analysis'", fta_text)

            data_js = (out_dir / "review-data.js").read_text(encoding="utf-8")
            home_str = str(Path.home().resolve(strict=False))
            self.assertNotIn(home_str, data_js)
            self.assertNotIn(home_str, fta_text)

            raw_json = data_js.split("window.AIR_BOOTSTRAP = ", 1)[1].rstrip(
                ";\n"
            )
            boot = json.loads(raw_json)
            raaml_map = boot["raamlAnalyses"]
            self.assertEqual(
                set(raaml_map.keys()), {"AIR-RAAML-001", "AIR-RAAML-002"}
            )
            fta_bundle = raaml_map["AIR-RAAML-001"]
            self.assertEqual(
                fta_bundle["standalone_rel_path"],
                "raaml/fta/kernel-panic/panic.html",
            )
            self.assertIn(".raaml-embed", fta_bundle["embedded_style"])
            self.assertIn("<svg", fta_bundle["embedded_diagram_html"])
            self.assertIn("class='legend'", fta_bundle["embedded_legend_html"])
            self.assertEqual(
                fta_bundle["metadata"]["top_event"], "kernel-panic"
            )
            self.assertEqual(
                fta_bundle["metadata"]["inhibit_gates"], ["top-gate"]
            )
            self.assertIn(
                "docs/70-validation/raaml/fta/kernel-panic/subtrees/"
                "allocator-oom.yaml",
                fta_bundle["transfer_standalone_paths"],
            )

            fmea_bundle = raaml_map["AIR-RAAML-002"]
            self.assertEqual(
                fmea_bundle["metadata"]["failure_mode_kind"], "LossOfFunction"
            )
            self.assertEqual(fmea_bundle["metadata"]["rpn"], 0.36)
            self.assertEqual(
                fmea_bundle["metadata"]["previous_rpn_values"], [2.7]
            )

    def test_generate_app_with_real_raaml_backend_when_installed(self) -> None:
        try:
            real_backend = discover_raaml_backend()
        except RaamlUnavailableError:
            self.skipTest("raaml skill backend is not installed locally")
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_raaml_fixture_repo(Path(tmp))
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                raaml_backend=real_backend,
            )
            out_dir = index_path.parent
            self.assertTrue(
                (
                    out_dir / "raaml" / "fta" / "kernel-panic" / "panic.html"
                ).is_file()
            )
            self.assertTrue(
                (
                    out_dir
                    / "raaml"
                    / "fmea"
                    / "page-allocator"
                    / "loss-of-function.html"
                ).is_file()
            )

    def test_generate_app_rejects_invalid_raaml_and_broken_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, model = _create_raaml_fixture_repo(Path(tmp))
            out_dir = repo / "build" / "air"

            # 1. Broken element_id in element_links[]
            bad_model = copy.deepcopy(model)
            bad_model["raaml_analyses"][0]["element_links"][0]["element_id"] = (
                "nonexistent-element"
            )
            bad_yaml = repo / "docs" / "70-validation" / "air" / "bad-link.yaml"
            bad_yaml.write_text(
                yaml.safe_dump(bad_model, sort_keys=False), encoding="utf-8"
            )
            with self.assertRaises(RaamlLinkError):
                generate_app(
                    bad_yaml,
                    repo=repo,
                    output_dir=out_dir,
                    raaml_backend=_build_mock_raaml_backend(),
                )
            self.assertFalse((out_dir / "index.html").exists())

            # 2. Invalid closed RAAML YAML (extra key rejected by raaml)
            fta_file = (
                repo
                / "docs"
                / "70-validation"
                / "raaml"
                / "fta"
                / "kernel-panic"
                / "panic.yaml"
            )
            fta_file.write_text(
                VALID_FTA_YAML + "\ncustom_extra: forbidden\n",
                encoding="utf-8",
            )
            with self.assertRaises(RaamlValidationError):
                generate_app(
                    review_path,
                    repo=repo,
                    output_dir=out_dir,
                    raaml_backend=_build_mock_raaml_backend(),
                )
            self.assertFalse((out_dir / "index.html").exists())

            # 3. CLI catches error cleanly without leaking $HOME
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = generate_app_main(
                    [
                        str(review_path),
                        "--repo",
                        str(repo),
                        "--raaml-bin",
                        str(Path.home() / "missing-raaml-bin-xyz"),
                    ]
                )
            self.assertEqual(rc, 1)
            err_text = err_buf.getvalue()
            self.assertIn("error:", err_text)
            self.assertNotIn(str(Path.home().resolve(strict=False)), err_text)

    def test_initial_review_without_raaml_cleans_stale_raaml_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "plain-repo"
            air_dir = repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            review_path = air_dir / "review.yaml"
            review_path.write_text(
                SAMPLE_YAML.read_text(encoding="utf-8"), encoding="utf-8"
            )
            out_dir = repo / "build" / "air"
            stale = out_dir / "raaml" / "fta" / "old" / "stale.html"
            stale.parent.mkdir(parents=True)
            stale.write_text("<html>stale</html>", encoding="utf-8")

            index_path = generate_app(
                review_path,
                output_dir=out_dir,
                ensure_val_dir=True,
                skip_validate=True,
            )
            self.assertTrue(index_path.is_file())
            self.assertFalse(stale.exists())
            self.assertFalse(
                (repo / "docs" / "70-validation" / "raaml").exists()
            )
            data_js = (out_dir / "review-data.js").read_text(encoding="utf-8")
            raw_json = data_js.split("window.AIR_BOOTSTRAP = ", 1)[1].rstrip(
                ";\n"
            )
            self.assertEqual(json.loads(raw_json)["raamlAnalyses"], {})

    def test_serve_mode_serves_standalone_raaml_and_keeps_bundle_on_save(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, model = _create_raaml_fixture_repo(Path(tmp))
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent
            val_dir = repo / "docs" / "70-validation" / "air"
            server, token = create_review_server(
                out_dir, val_dir, port=0, repo=repo
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address[:2]
                url = f"http://{host}:{port}/raaml/fta/kernel-panic/panic.html"
                with urllib.request.urlopen(url) as resp:
                    self.assertEqual(resp.status, 200)
                    body = resp.read().decode("utf-8")
                    self.assertIn("AIR-RAAML-001", body)

                updated = copy.deepcopy(model)
                updated["raaml_analyses"][0]["approvals"] = [
                    {
                        "id": "APP-AIR-RAAML-001-1",
                        "reviewer": {
                            "name": "Alice Reviewer",
                            "email": "alice@example.com",
                        },
                        "status": "approved",
                        "decided_at": "2026-12-17T12:00:00Z",
                        "approved_in_version": "1.0",
                    }
                ]
                updated["raaml_analyses"][0]["lifecycle"] = {
                    "review_status": "reviewed",
                    "approval_status": "approved",
                    "approved_in_version": "1.0",
                }
                save_payload = json.dumps(
                    {
                        "filename": "review-v1.0.yaml",
                        "yaml": yaml.safe_dump(updated, sort_keys=False),
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    f"http://{host}:{port}/api/save",
                    data=save_payload,
                    headers={
                        "Content-Type": "application/json",
                        "X-AIR-Token": token,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    res_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(res_data["ok"])

                data_js = (out_dir / "review-data.js").read_text(
                    encoding="utf-8"
                )
                raw_json = data_js.split("window.AIR_BOOTSTRAP = ", 1)[
                    1
                ].rstrip(";\n")
                boot = json.loads(raw_json)
                self.assertIn("AIR-RAAML-001", boot["raamlAnalyses"])
                self.assertIn("APP-AIR-RAAML-001-1", boot["reviewYaml"])
            finally:
                server.shutdown()
                server.server_close()


class RaamlAnalysesStateTests(unittest.TestCase):
    """Verify state.js RAAML approvals, comments, freeze locks, and links."""

    def test_approve_reject_comment_and_opposite_link_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _repo, review_path, _model = _create_raaml_fixture_repo(
                Path(tmp), include_extra_unlinked_cw=True
            )
            raw_yaml = review_path.read_text(encoding="utf-8")
            res = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const model = AirYaml.parse(raw);
                const alice = { name: "Alice", email: "alice@example.com" };
                const bob = { name: "Bob", email: "bob@example.com" };

                const decLinks = AirState.getLinkedRaamlForDecision(
                  model, "ARCH-001"
                );
                const cw1Links = AirState.getLinkedRaamlForWalkthrough(
                  model, "AIR-CW-001"
                );
                const cw2Links = AirState.getLinkedRaamlForWalkthrough(
                  model, "AIR-CW-002"
                );
                const backLinks = AirState.getLinkedRaamlForRaaml(
                  model, "AIR-RAAML-002"
                );

                AirState.approveRaamlAnalysis(
                  model, "AIR-RAAML-001", "approved", alice,
                  "2026-12-17T12:00:00Z"
                );
                model.raaml_analyses[0].approvals[0].item_sha256 =
                  "a".repeat(64);
                const approvedYaml = AirState.exportYaml(model);

                AirState.approveRaamlAnalysis(
                  model, "AIR-RAAML-001", "rejected", bob,
                  "2026-12-17T12:05:00Z"
                );
                const rejectedYaml = AirState.exportYaml(model);

                AirState.addRaamlComment(
                  model, "AIR-RAAML-002", "Verify RPN mitigation.", alice,
                  "2026-12-17T12:10:00Z"
                );
                const metrics = AirState.computeDashboardMetrics(model);
                const finalYaml = AirState.exportYaml(model);

                console.log(JSON.stringify({
                  decLinkIds: decLinks.map((x) => x.id),
                  cw1LinkIds: cw1Links.map((x) => x.id),
                  cw2LinkIds: cw2Links.map((x) => x.id),
                  backLinkIds: backLinks.map((x) => x.id),
                  approvedYaml,
                  rejectedYaml,
                  finalYaml,
                  metrics,
                }));
                """,
                raw_yaml,
            )

            self.assertEqual(
                res["decLinkIds"], ["AIR-RAAML-001", "AIR-RAAML-002"]
            )
            self.assertEqual(res["cw1LinkIds"], ["AIR-RAAML-001"])
            self.assertEqual(res["cw2LinkIds"], [])
            self.assertEqual(res["backLinkIds"], ["AIR-RAAML-001"])
            self.assertEqual(res["metrics"]["raamlCount"], 2)
            self.assertEqual(res["metrics"]["raamlFtaCount"], 1)
            self.assertEqual(res["metrics"]["raamlFmeaCount"], 1)
            self.assertEqual(res["metrics"]["raamlApprovedCount"], 0)

            for ykey in ("approvedYaml", "rejectedYaml", "finalYaml"):
                parsed = yaml.safe_load(res[ykey])
                self.assertEqual(validate_review_data(parsed), [], ykey)

            rej_doc = yaml.safe_load(res["rejectedYaml"])
            apps = rej_doc["raaml_analyses"][0]["approvals"]
            self.assertEqual(apps[0]["status"], "pending")
            self.assertIsNone(apps[0]["approved_in_version"])
            self.assertNotIn("item_sha256", apps[0])
            self.assertEqual(apps[1]["status"], "rejected")

    def test_raaml_state_guards_freeze_superseded_and_bad_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _repo, review_path, _model = _create_raaml_fixture_repo(Path(tmp))
            raw_yaml = review_path.read_text(encoding="utf-8")
            errs = _run_node(
                """
                const fs = require("fs");
                const AirYaml = require("./assets/templates/app/yaml-codec.js");
                const AirState = require("./assets/templates/app/state.js");
                const raw = JSON.parse(fs.readFileSync(0, "utf8"));
                const alice = { name: "Alice", email: "alice@example.com" };

                function capture(fn) {
                  try { fn(); return null; } catch (e) { return e.message; }
                }

                const m = AirYaml.parse(raw);
                const out = {};
                out.badStatus = capture(() =>
                  AirState.approveRaamlAnalysis(
                    m, "AIR-RAAML-001", "bogus", alice
                  )
                );
                out.blankCmt = capture(() =>
                  AirState.addRaamlComment(m, "AIR-RAAML-001", "   ", alice)
                );
                out.unknownId = capture(() =>
                  AirState.approveRaamlAnalysis(
                    m, "AIR-RAAML-999", "approved", alice
                  )
                );
                out.badReviewer = capture(() =>
                  AirState.approveRaamlAnalysis(
                    m, "AIR-RAAML-001", "approved", { name: "", email: "x" }
                  )
                );

                m.raaml_analyses[1].lifecycle = {
                  review_status: "superseded",
                  approval_status: "superseded",
                  approved_in_version: null,
                };
                out.supersededApprove = capture(() =>
                  AirState.approveRaamlAnalysis(
                    m, "AIR-RAAML-002", "approved", alice
                  )
                );
                out.supersededCmt = capture(() =>
                  AirState.addRaamlComment(
                    m, "AIR-RAAML-002", "Should fail", alice
                  )
                );

                AirState.createRaamlFtaRequest(m, {
                  title: "Extra FTA",
                  description: "Needed before freeze.",
                  raaml_request: { unwanted_event: "Watchdog reset" },
                }, alice);
                AirState.freezeReview(m, "2026-12-17T12:20:00Z");
                out.frozenApprove = capture(() =>
                  AirState.approveRaamlAnalysis(
                    m, "AIR-RAAML-001", "approved", alice
                  )
                );
                out.frozenCmt = capture(() =>
                  AirState.addRaamlComment(
                    m, "AIR-RAAML-001", "Blocked when frozen", alice
                  )
                );
                console.log(JSON.stringify(out));
                """,
                raw_yaml,
            )
            for key, msg in errs.items():
                self.assertIsNotNone(msg, f"Expected error for {key}")
            self.assertIn("frozen", errs["frozenApprove"].lower())
            self.assertIn("frozen", errs["frozenCmt"].lower())
            self.assertIn("superseded", errs["supersededApprove"].lower())
            self.assertIn("superseded", errs["supersededCmt"].lower())


class RaamlAnalysesAppUiTests(unittest.TestCase):
    """Run generated build/air/ HTML + review-data.js + app.js in Node.js."""

    def test_raaml_view_tabs_cards_diagrams_legends_and_freeze_locks(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_raaml_fixture_repo(Path(tmp))
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent

            script = (
                _MOCK_DOM_HARNESS
                + r"""
                const raamlNav = docObj.querySelector('[data-view="raaml"]');
                const navCount = elements["nav-raaml-pill"].textContent;
                const styleCss = elements["air-raaml-styles"].textContent;

                raamlNav.click();
                const allCards = elements["main-content"]
                  .querySelectorAll(".raaml-card")
                  .map((c) => c.dataset.raamlId);
                const allHtml = elements["main-content"].innerHTML;

                // Filter to FTA
                elements["main-content"]
                  .querySelector('[data-raaml-filter="fta"]')
                  .click();
                const ftaCards = elements["main-content"]
                  .querySelectorAll(".raaml-card")
                  .map((c) => c.dataset.raamlId);
                const ftaHtml = elements["main-content"].innerHTML;

                // Filter to FMEA
                elements["main-content"]
                  .querySelector('[data-raaml-filter="fmea"]')
                  .click();
                const fmeaCards = elements["main-content"]
                  .querySelectorAll(".raaml-card")
                  .map((c) => c.dataset.raamlId);
                const fmeaHtml = elements["main-content"].innerHTML;

                // Back to All, approve AIR-RAAML-001 and add comment
                elements["main-content"]
                  .querySelector('[data-raaml-filter="all"]')
                  .click();
                elements["main-content"]
                  .querySelector('[data-raaml-approve="AIR-RAAML-001"]')
                  .click();
                elements["raaml-cmt-AIR-RAAML-001"].value =
                  "Guard barrier INHIBIT gate verified.";
                elements["main-content"]
                  .querySelector('[data-raaml-comment-form="AIR-RAAML-001"]')
                  .dispatch("submit");

                const savedDraft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );

                // Freeze via Expansion & Freeze and confirm RAAML locks
                docObj.querySelector('[data-view="evolution"]').click();
                elements["btn-open-raaml-fta"].click();
                elements["fta-event"].value = "Bus timeout";
                elements["fta-title"].value = "Bus timeout FTA";
                elements["fta-desc"].value = "Pending request for freeze.";
                elements["raaml-fta-form"].dispatch("submit");
                elements["btn-freeze"].click();

                docObj.querySelector('[data-view="raaml"]').click();
                const frozenApproveBtn = elements["main-content"].querySelector(
                  '[data-raaml-approve="AIR-RAAML-001"]'
                );
                const frozenRejectBtn = elements["main-content"].querySelector(
                  '[data-raaml-reject="AIR-RAAML-001"]'
                );
                const frozenTextarea = elements["raaml-cmt-AIR-RAAML-001"];
                const frozenForm = elements["main-content"].querySelector(
                  '[data-raaml-comment-form="AIR-RAAML-001"]'
                );
                const frozenSubmitBtn = frozenForm.querySelector("button");

                // Even if form submit is forced while frozen, state stays safe
                frozenTextarea.value = "Should be blocked";
                frozenForm.dispatch("submit");
                const frozenToast = elements["toast"].textContent;
                const afterFrozenDraft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );

                console.log(JSON.stringify({
                  hasNav: Boolean(raamlNav),
                  navCount,
                  hasScopedCss: styleCss.includes(".raaml-embed"),
                  allCards,
                  ftaCards,
                  fmeaCards,
                  allHtml,
                  ftaHtml,
                  fmeaHtml,
                  savedYaml: savedDraft.yaml,
                  frozenLocks: {
                    approveDisabled: frozenApproveBtn.disabled,
                    rejectDisabled: frozenRejectBtn.disabled,
                    textareaDisabled: frozenTextarea.disabled,
                    submitDisabled: frozenSubmitBtn.disabled,
                    toast: frozenToast,
                  },
                  afterFrozenYaml: afterFrozenDraft.yaml,
                }));
                """
            )
            res = _run_node(
                script,
                {
                    "indexHtmlPath": str(index_path),
                    "reviewDataJsPath": str(out_dir / "review-data.js"),
                },
            )

            self.assertTrue(res["hasNav"])
            self.assertEqual(res["navCount"], "2")
            self.assertTrue(res["hasScopedCss"])
            self.assertEqual(
                res["allCards"], ["AIR-RAAML-001", "AIR-RAAML-002"]
            )
            self.assertEqual(res["ftaCards"], ["AIR-RAAML-001"])
            self.assertEqual(res["fmeaCards"], ["AIR-RAAML-002"])

            # FTA summary card metadata, diagram, and symbol legend
            fta_html = res["ftaHtml"]
            self.assertIn("Kernel panic during page fault", fta_html)
            self.assertIn("Guard page barrier", fta_html)
            self.assertIn("top-gate", fta_html)
            self.assertIn(
                "docs/70-validation/raaml/fta/kernel-panic/panic.yaml",
                fta_html,
            )
            self.assertIn("raaml/fta/kernel-panic/panic.html", fta_html)
            self.assertIn(
                "raaml/fta/kernel-panic/subtrees/allocator-oom.html", fta_html
            )
            self.assertIn("<svg", fta_html)
            self.assertIn("class='legend'", fta_html)

            # FMEA summary card metadata, failure mode type, RPN history
            fmea_html = res["fmeaHtml"]
            self.assertIn("LossOfFunction", fmea_html)
            self.assertIn("2.7", fmea_html)
            self.assertIn("0.36", fmea_html)
            self.assertIn(
                "docs/70-validation/raaml/fmea/page-allocator/"
                "loss-of-function.yaml",
                fmea_html,
            )
            self.assertIn(
                "raaml/fmea/page-allocator/loss-of-function.html", fmea_html
            )
            self.assertIn("<svg", fmea_html)
            self.assertIn("class='legend'", fmea_html)

            # Exported YAML after approval + comment validates cleanly
            saved_doc = yaml.safe_load(res["savedYaml"])
            self.assertEqual(validate_review_data(saved_doc, repo=repo), [])
            ra1 = saved_doc["raaml_analyses"][0]
            self.assertEqual(ra1["lifecycle"]["approval_status"], "approved")
            self.assertEqual(len(ra1["approvals"]), 1)
            self.assertEqual(
                ra1["comments"][0]["text"],
                "Guard barrier INHIBIT gate verified.",
            )

            # Freeze lock checks
            locks = res["frozenLocks"]
            self.assertTrue(locks["approveDisabled"])
            self.assertTrue(locks["rejectDisabled"])
            self.assertTrue(locks["textareaDisabled"])
            self.assertTrue(locks["submitDisabled"])
            self.assertIn("frozen", locks["toast"].lower())

            after_frozen = yaml.safe_load(res["afterFrozenYaml"])
            self.assertEqual(
                len(after_frozen["raaml_analyses"][0]["comments"]), 1
            )

    def test_element_links_opposite_links_and_hash_navigation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, review_path, _model = _create_raaml_fixture_repo(
                Path(tmp), include_extra_unlinked_cw=True
            )
            index_path = generate_app(
                review_path,
                repo=repo,
                reviewer_name="Alice Reviewer",
                reviewer_email="alice@example.com",
                raaml_backend=_build_mock_raaml_backend(),
            )
            out_dir = index_path.parent

            script = (
                _MOCK_DOM_HARNESS
                + r"""
                // Startup hash #raaml/AIR-RAAML-001 opens RAAML view focused
                const startFocused = Boolean(
                  elements["raaml-card-AIR-RAAML-001"] &&
                  elements["raaml-card-AIR-RAAML-001"].classList.contains(
                    "card-focused"
                  )
                );

                // 1. Click 'decision' element link in embedded FTA diagram
                const decLink = elements["main-content"].querySelector(
                  'a[data-air-link-kind="decision"]'
                );
                decLink.click();
                const onDecision = Boolean(
                  elements["decision-form"] &&
                  elements["main-content"].innerHTML.includes("ARCH-001")
                );
                const decOpposite = elements["main-content"].querySelectorAll(
                  "[data-jump-raaml]"
                ).map((b) => b.dataset.jumpRaaml);

                // Jump back via opposite link on Decision card
                elements["main-content"]
                  .querySelector('[data-jump-raaml="AIR-RAAML-001"]')
                  .click();
                const backFromDec = Boolean(
                  elements["raaml-card-AIR-RAAML-001"] &&
                  elements["raaml-card-AIR-RAAML-001"].classList.contains(
                    "card-focused"
                  )
                );

                // 2. Click 'walkthrough' element link in embedded FTA diagram
                const cwLink = elements["main-content"].querySelector(
                  'a[data-air-link-kind="walkthrough"]'
                );
                cwLink.click();
                const cw1Focused = Boolean(
                  elements["walkthrough-card-AIR-CW-001"] &&
                  elements["walkthrough-card-AIR-CW-001"].classList.contains(
                    "card-focused"
                  )
                );
                const cw1Opp = elements["walkthrough-card-AIR-CW-001"]
                  .querySelectorAll("[data-jump-raaml]")
                  .map((b) => b.dataset.jumpRaaml);
                const cw2Opp = elements["walkthrough-card-AIR-CW-002"]
                  .querySelectorAll("[data-jump-raaml]")
                  .map((b) => b.dataset.jumpRaaml);

                // Jump back via opposite link on Walkthrough card
                elements["walkthrough-card-AIR-CW-001"]
                  .querySelector('[data-jump-raaml="AIR-RAAML-001"]')
                  .click();

                // 3. Filter to FTA only, then click 'raaml_analysis' link
                // targeting FMEA AIR-RAAML-002 -> must clear filter & focus
                elements["main-content"]
                  .querySelector('[data-raaml-filter="fta"]')
                  .click();
                const raLink = elements["main-content"].querySelector(
                  'a[data-air-link-kind="raaml_analysis"]'
                );
                raLink.click();
                const ra2Focused = Boolean(
                  elements["raaml-card-AIR-RAAML-002"] &&
                  elements["raaml-card-AIR-RAAML-002"].classList.contains(
                    "card-focused"
                  )
                );

                // 4. Click 'component' element link in embedded FMEA diagram
                // -> opens drill-down modal pre-filled with code_target
                const compLink = elements["raaml-card-AIR-RAAML-002"]
                  .querySelector('a[data-air-link-kind="component"]');
                compLink.click();
                const ddPrefill = {
                  open: !elements["modal-backdrop"].hidden,
                  path: elements["dd-targets"].querySelector(".ct-path").value,
                  symbol:
                    elements["dd-targets"].querySelector(".ct-symbol").value,
                  lines:
                    elements["dd-targets"].querySelector(".ct-lines").value,
                  kind: elements["dd-targets"].querySelector(".ct-kind").value,
                };
                elements["dd-desc"].value =
                  "Drill into mm_alloc frame exhaustion path.";
                elements["drilldown-form"].dispatch("submit");

                // 5. Verify hashchange routing back to a decision
                winObj.location.hash = "#decision/ARCH-001";
                winObj.dispatchWindow("hashchange");
                const hashToDecision = Boolean(elements["decision-form"]);

                const draft = JSON.parse(
                  localStorage.getItem(Array.from(storage.keys())[0])
                );

                console.log(JSON.stringify({
                  startFocused,
                  onDecision,
                  decOpposite,
                  backFromDec,
                  cw1Focused,
                  cw1Opp,
                  cw2Opp,
                  ra2Focused,
                  ddPrefill,
                  hashToDecision,
                  exportedYaml: draft.yaml,
                }));
                """
            )
            res = _run_node(
                script,
                {
                    "indexHtmlPath": str(index_path),
                    "reviewDataJsPath": str(out_dir / "review-data.js"),
                    "initialHash": "#raaml/AIR-RAAML-001",
                },
            )

            self.assertTrue(res["startFocused"])
            self.assertTrue(res["onDecision"])
            self.assertEqual(
                res["decOpposite"], ["AIR-RAAML-001", "AIR-RAAML-002"]
            )
            self.assertTrue(res["backFromDec"])
            self.assertTrue(res["cw1Focused"])
            self.assertEqual(res["cw1Opp"], ["AIR-RAAML-001"])
            self.assertEqual(res["cw2Opp"], [])
            self.assertTrue(res["ra2Focused"])
            self.assertEqual(
                res["ddPrefill"],
                {
                    "open": True,
                    "path": "src/mm/alloc.c",
                    "symbol": "mm_alloc",
                    "lines": "12-64",
                    "kind": "function",
                },
            )
            self.assertTrue(res["hashToDecision"])

            exported = yaml.safe_load(res["exportedYaml"])
            self.assertEqual(validate_review_data(exported, repo=repo), [])
            exps = exported["review_evolution"]["expansion_requests"]
            new_dd = exps[-1]
            self.assertEqual(new_dd["type"], "drill_down_code")
            self.assertEqual(
                new_dd["target"]["code_targets"][0]["path"], "src/mm/alloc.c"
            )
            self.assertEqual(
                new_dd["target"]["code_targets"][0]["symbol"], "mm_alloc"
            )


if __name__ == "__main__":
    unittest.main()
