##
# @file     test_raaml_expansions_app.py
# @brief    Automated tests for on-demand RAAML expansion controls in HTML app
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Automated tests for RAAML FTA/FMEA controls in assets/templates/app/."""

# need:: VER_APP_0008

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from evolve_review import build_handover_manifest
from validate_review import validate_review_data

APP_TPL_DIR = ROOT / "assets" / "templates" / "app"
SAMPLE_YAML = ROOT / "assets" / "examples" / "sample-review.yaml"

EXPECTED_RAAML_FAILURE_MODES = [
    "LossOfFunction",
    "PartialFunction",
    "IntermittentFunction",
    "DelayedFunction",
    "ExceedingFunction",
    "DegradationOfFunction",
    "UnintendedFunction",
]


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


class RaamlExpansionStateTests(unittest.TestCase):
    """Verify state.js RAAML expansion builders, guards, and YAML export."""

    def test_initial_review_stays_architectural_with_no_default_raaml(
        self,
    ) -> None:
        raw_yaml = SAMPLE_YAML.read_text(encoding="utf-8")
        res = _run_node(
            """
            const fs = require("fs");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirState = require("./assets/templates/app/state.js");
            const raw = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = AirYaml.parse(raw);
            const exps = (model.review_evolution &&
              model.review_evolution.expansion_requests) || [];
            const raamlExps = exps.filter(
              (r) => r.type === "raaml_fta" || r.type === "raaml_fmea"
            );
            console.log(JSON.stringify({
              raamlExpCount: raamlExps.length,
              hasRaamlAnalyses: Object.hasOwn(model, "raaml_analyses"),
              failureModes: AirState.RAAML_FAILURE_MODES,
            }));
            """,
            raw_yaml,
        )
        self.assertEqual(res["raamlExpCount"], 0)
        self.assertFalse(res["hasRaamlAnalyses"])
        self.assertEqual(res["failureModes"], EXPECTED_RAAML_FAILURE_MODES)

    def test_create_raaml_fta_and_fmea_export_valid_yaml_and_manifest_parity(
        self,
    ) -> None:
        raw_yaml = SAMPLE_YAML.read_text(encoding="utf-8")
        res = _run_node(
            """
            const fs = require("fs");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirState = require("./assets/templates/app/state.js");
            const raw = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = AirYaml.parse(raw);
            const reviewer = {
              name: "Alice Reviewer",
              email: "alice@example.com",
            };

            const fta = AirState.createRaamlFtaRequest(
              model,
              {
                domain: "system_architecture",
                section: "core_topology",
                question_id: "ARCH-001",
                priority: "high",
                title: "FTA for kernel panic during page fault",
                description: "Examine page fault paths and guard barriers.",
                code_targets: [
                  {
                    path: "src/runtime/event_loop.cpp",
                    symbol: "EventLoop::step",
                    lines: "84-119",
                    kind: "method",
                  },
                ],
                raaml_request: {
                  unwanted_event: "Kernel panic during page fault",
                  subdir: "fta/kernel-panic",
                  controls_to_examine: [
                    "Guard page barrier",
                    "Allocator pressure cap",
                  ],
                },
              },
              reviewer,
              "2026-12-17T11:00:00Z"
            );

            const fmea = AirState.createRaamlFmeaRequest(
              model,
              {
                domain: "system_architecture",
                section: "core_topology",
                question_id: "ARCH-001",
                priority: "medium",
                title: "FMEA for SqliteStore::flush",
                description: "Assess failure modes and RPN history.",
                code_targets: [
                  {
                    path: "src/storage/sqlite_store.cpp",
                    symbol: "SqliteStore::flush",
                    lines: "10-55",
                    kind: "method",
                  },
                ],
                raaml_request: {
                  component_name: "SqliteStore::flush",
                  subdir: "fmea/sqlite-store",
                  failure_modes: [
                    "LossOfFunction",
                    "DelayedFunction",
                    "DegradationOfFunction",
                  ],
                  rpn_scale_note: "SEV 1-10, DET 1-10, OCC probability.",
                },
              },
              reviewer,
              "2026-12-17T11:05:00Z"
            );

            const activeYaml = AirState.exportYaml(model);
            const fname = AirState.defaultExportFilename(
              model, reviewer, "active"
            );
            const outPath = AirState.targetOutputPath(fname);

            AirState.freezeReview(model, "2026-12-17T11:10:00Z");
            const frozenYaml = AirState.exportYaml(model);
            const jsManifest = AirState.buildHandoverManifest(model);

            console.log(JSON.stringify({
              fta,
              fmea,
              activeYaml,
              outPath,
              frozenYaml,
              jsManifest,
            }));
            """,
            raw_yaml,
        )

        self.assertTrue(res["outPath"].startswith("docs/70-validation/air/"))
        self.assertEqual(res["fta"]["id"], "AIR-EXP-002")
        self.assertEqual(res["fta"]["type"], "raaml_fta")
        self.assertEqual(res["fta"]["kind"], "investigation")
        self.assertEqual(res["fmea"]["id"], "AIR-EXP-003")
        self.assertEqual(res["fmea"]["type"], "raaml_fmea")

        active_doc = yaml.safe_load(res["activeYaml"])
        self.assertEqual(validate_review_data(active_doc), [])

        frozen_doc = yaml.safe_load(res["frozenYaml"])
        self.assertEqual(validate_review_data(frozen_doc), [])

        py_manifest = build_handover_manifest(frozen_doc)
        self.assertEqual(res["jsManifest"], py_manifest)

    def test_raaml_state_rejects_invalid_inputs_and_obeys_freeze_lock(
        self,
    ) -> None:
        raw_yaml = SAMPLE_YAML.read_text(encoding="utf-8")
        res = _run_node(
            """
            const fs = require("fs");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirState = require("./assets/templates/app/state.js");
            const raw = JSON.parse(fs.readFileSync(0, "utf8"));
            const reviewer = { name: "Alice", email: "alice@example.com" };

            function capture(fn) {
              try {
                fn();
                return null;
              } catch (err) {
                return err.message;
              }
            }

            const m1 = AirYaml.parse(raw);
            const errs = {};
            errs.missingEvent = capture(() =>
              AirState.createRaamlFtaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { unwanted_event: "   " },
              }, reviewer)
            );
            errs.nullEvent = capture(() =>
              AirState.createRaamlFtaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { unwanted_event: null },
              }, reviewer)
            );
            errs.missingComp = capture(() =>
              AirState.createRaamlFmeaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { component_name: "" },
              }, reviewer)
            );
            errs.nullComp = capture(() =>
              AirState.createRaamlFmeaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { component_name: null },
              }, reviewer)
            );
            const blankRpnEntry = AirState.createRaamlFmeaRequest(
              m1,
              {
                title: "FMEA without optional RPN",
                description: "Verify null RPN note is omitted.",
                raaml_request: {
                  component_name: "net-client",
                  subdir: null,
                  rpn_scale_note: null,
                },
              },
              reviewer,
              "2026-12-17T11:15:00Z"
            );
            errs.blankRpnHasKey = Object.hasOwn(
              blankRpnEntry.request.raaml_request,
              "rpn_scale_note"
            );
            errs.blankRpnYaml = AirState.exportYaml(m1);
            errs.badSubdir = capture(() =>
              AirState.createRaamlFtaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: {
                  unwanted_event: "Crash",
                  subdir: "../escape",
                },
              }, reviewer)
            );
            errs.badMode = capture(() =>
              AirState.createRaamlFmeaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: {
                  component_name: "net",
                  failure_modes: ["NotARaamlMode"],
                },
              }, reviewer)
            );
            errs.badLines = capture(() =>
              AirState.createRaamlFtaRequest(m1, {
                title: "T",
                description: "D",
                code_targets: [{ path: "src/a.py", lines: "50-10" }],
                raaml_request: { unwanted_event: "Crash" },
              }, reviewer)
            );

            AirState.freezeReview(m1, "2026-12-17T11:20:00Z");
            errs.frozenFta = capture(() =>
              AirState.createRaamlFtaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { unwanted_event: "Crash" },
              }, reviewer)
            );
            errs.frozenFmea = capture(() =>
              AirState.createRaamlFmeaRequest(m1, {
                title: "T",
                description: "D",
                raaml_request: { component_name: "net" },
              }, reviewer)
            );
            console.log(JSON.stringify(errs));
            """,
            raw_yaml,
        )

        self.assertIn("unwanted top event", res["missingEvent"])
        self.assertIn("unwanted top event", res["nullEvent"])
        self.assertIn("target component", res["missingComp"])
        self.assertIn("target component", res["nullComp"])
        self.assertFalse(res["blankRpnHasKey"])
        self.assertEqual(
            validate_review_data(yaml.safe_load(res["blankRpnYaml"])), []
        )
        self.assertIn("directory name", res["badSubdir"])
        self.assertIn("failure mode class", res["badMode"])
        self.assertIn("start must be <= end", res["badLines"])
        self.assertIn("frozen", res["frozenFta"].lower())
        self.assertIn("frozen", res["frozenFmea"].lower())


_MOCK_DOM_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const AirYaml = require("./assets/templates/app/yaml-codec.js");
const AirMermaid = require("./assets/templates/app/mermaid-offline.js");
const AirState = require("./assets/templates/app/state.js");
const indexHtml = fs.readFileSync("./assets/templates/app/index.html", "utf8");
const appJs = fs.readFileSync("./assets/templates/app/app.js", "utf8");
const input = JSON.parse(fs.readFileSync(0, "utf8"));

const VOID_TAGS = new Set([
  "input", "br", "hr", "img", "meta", "link", "area", "base", "col",
]);

function parseDomTree(html, elementsMap) {
  const root = makeEl("div", {}, elementsMap);
  const stack = [root];
  const tokenRe = new RegExp(
    "<\\/([a-zA-Z][a-zA-Z0-9-]*)\\s*>" +
      "|<([a-zA-Z][a-zA-Z0-9-]*)([^>]*?)(\\/?)>",
    "g"
  );
  let m;
  while ((m = tokenRe.exec(html)) !== null) {
    if (m[1]) {
      const closeTag = m[1].toUpperCase();
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i].tagName === closeTag) {
          stack.length = i;
          break;
        }
      }
      continue;
    }
    const tag = m[2].toLowerCase();
    const rawAttrs = m[3] || "";
    const selfClosing = Boolean(m[4]) || VOID_TAGS.has(tag);
    const attrs = {};
    const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
    let am;
    while ((am = attrRe.exec(rawAttrs)) !== null) {
      attrs[am[1]] = am[2] !== undefined ? am[2] : "";
    }
    const node = makeEl(tag, attrs, elementsMap);
    const parent = stack[stack.length - 1];
    node.parentElement = parent;
    parent.children.push(node);
    if (tag === "option" && parent.tagName === "SELECT") {
      if (Object.hasOwn(attrs, "selected") || !parent._hasOption) {
        parent.value = attrs.value || "";
        parent._hasOption = true;
      }
    }
    if (node.id) {
      elementsMap[node.id] = node;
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
      toggle() {},
      contains() { return false; },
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
        preventDefault() {},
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
    },
    click() {
      if (el.disabled) {
        return;
      }
      el.dispatch("click");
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

const docObj = {
  getElementById(id) { return elements[id] || null; },
  querySelectorAll(sel) { return docRoot.querySelectorAll(sel); },
  querySelector(sel) { return docRoot.querySelector(sel); },
  createElement(tag) { return makeEl(tag, {}, elements); },
  body: makeEl("body", {}, elements),
  addEventListener() {},
};

const winObj = {
  AIR_BOOTSTRAP: {
    reviewYaml: input.reviewYaml,
    gitReviewer: { name: "Alice Reviewer", email: "alice@example.com" },
    targetYamlDir: "docs/70-validation/air",
    sourceFilename: "air-review-v1.0.yaml",
  },
  localStorage,
  AirYaml,
  AirMermaid,
  AirState,
  addEventListener() {},
  setTimeout: () => 0,
  clearTimeout: () => {},
  location: { protocol: "file:" },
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
vm.runInNewContext(appJs, ctx);
"""


class RaamlExpansionAppUiTests(unittest.TestCase):
    """Verify app.js RAAML controls, panels, autofill, and freeze locks."""

    def test_decision_fta_and_evidence_fmea_controls_autofill_and_export(
        self,
    ) -> None:
        model = yaml.safe_load(SAMPLE_YAML.read_text(encoding="utf-8"))
        # Add a shared section ID ('core_topology') to technology_stack so
        # cross-domain retargeting proves stale pf.section is never reused even
        # when the new domain shares the same section name.
        tech_dom = next(
            d for d in model["domains"] if d["id"] == "technology_stack"
        )
        tech_dom["sections"].append(
            {"id": "core_topology", "title": "Core Topology"}
        )
        arch = next(d for d in model["decisions"] if d["id"] == "ARCH-001")
        arch["evidence"] = [
            {
                "path": "src/runtime/event_loop.cpp",
                "lines": "84-119",
                "symbol": "EventLoop::step",
                "component_kind": "method",
                "kind": "source",
                "summary": "Primary single-threaded event loop step.",
            },
            {
                "path": "src/net/http_client.py",
                "lines": "1-40",
                "symbol": None,
                "kind": "source",
                "summary": "HTTP client module without symbol.",
            },
        ]
        review_yaml = yaml.safe_dump(model, sort_keys=False)

        script = (
            _MOCK_DOM_HARNESS
            + r"""
            const decBtns = elements["domain-tree"].querySelectorAll(
              '[data-decision-id="ARCH-001"]'
            );
            decBtns[0].click();

            const ftaTrigger = elements["main-content"].querySelector(
              "[data-raaml-fta-dec]"
            );
            const fmeaTrigger = elements["main-content"].querySelector(
              "[data-raaml-fmea-ev]"
            );
            const triggersOk = Boolean(
              ftaTrigger && !ftaTrigger.disabled &&
              fmeaTrigger && !fmeaTrigger.disabled
            );

            // 1. Click Request RAAML FTA on ARCH-001 decision card
            ftaTrigger.click();
            const ftaModalHtml = elements["modal-body"].innerHTML;
            const ftaPrefill = {
              domain: elements["fta-domain"].value,
              question: elements["fta-question"].value,
              subdir: elements["fta-subdir"].value,
              title: elements["fta-title"].value,
              path: elements["fta-targets"].querySelector(".ct-path").value,
              symbol: elements["fta-targets"].querySelector(".ct-symbol").value,
              lines: elements["fta-targets"].querySelector(".ct-lines").value,
              kind: elements["fta-targets"].querySelector(".ct-kind").value,
            };

            elements["fta-event"].value = "Event loop deadlock under burst";
            elements["fta-subdir"].value = "fta/event-loop-deadlock";
            elements["fta-controls"].value =
              "Bounded queue capacity\nWatchdog timeout";
            elements["btn-fta-add-target"].click();
            const ftaRows =
              elements["fta-targets"].querySelectorAll(".target-row");
            ftaRows[1].querySelector(".ct-path").value =
              "src/net/http_client.py";
            elements["fta-desc"].value =
              "Model fault paths causing EventLoop::step deadlock.";
            elements["raaml-fta-form"].dispatch("submit");

            // 2. Click Request FMEA on the EventLoop::step evidence item
            const fmeaTriggers = elements["main-content"].querySelectorAll(
              "[data-raaml-fmea-ev]"
            );
            fmeaTriggers[0].click();
            const fmeaModalHtml = elements["modal-body"].innerHTML;
            const fmeaModeBoxes = elements["raaml-fmea-form"].querySelectorAll(
              'input[name="fmea-modes"]'
            );
            const fmeaModesRendered = fmeaModeBoxes.map((b) => b.value);
            const fmeaPrefill = {
              domain: elements["fmea-domain"].value,
              question: elements["fmea-question"].value,
              component: elements["fmea-component"].value,
              subdir: elements["fmea-subdir"].value,
              title: elements["fmea-title"].value,
              path: elements["fmea-targets"].querySelector(".ct-path").value,
              symbol:
                elements["fmea-targets"].querySelector(".ct-symbol").value,
              lines: elements["fmea-targets"].querySelector(".ct-lines").value,
              kind: elements["fmea-targets"].querySelector(".ct-kind").value,
            };

            for (const box of fmeaModeBoxes) {
              if (box.value === "LossOfFunction" ||
                  box.value === "DelayedFunction") {
                box.checked = true;
              }
            }
            elements["fmea-rpn"].value = "SEV 1-10, DET 1-10, OCC prob";
            elements["fmea-desc"].value =
              "Analyze EventLoop::step failure modes and mitigation RPN.";
            elements["raaml-fmea-form"].dispatch("submit");

            // 3. Click Request FMEA on evidence item without symbol and submit
            // with blank optional RPN scale to verify basename fallback and
            // omission of rpn_scale_note (never literal "null")
            const fmeaTriggersAfter = elements["main-content"].querySelectorAll(
              "[data-raaml-fmea-ev]"
            );
            fmeaTriggersAfter[1].click();
            const noSymPrefill = {
              component: elements["fmea-component"].value,
              subdir: elements["fmea-subdir"].value,
              path: elements["fmea-targets"].querySelector(".ct-path").value,
            };
            elements["fmea-rpn"].value = "";
            elements["fmea-desc"].value =
              "Assess HTTP client module without custom RPN scale.";
            elements["raaml-fmea-form"].dispatch("submit");

            // 4. Open FTA modal from ARCH-001, test invalid subdir rejection
            // (keeps modal open, shows toast, does not add entry), then clear
            // decision and retarget to technology_stack domain (must drop old
            // core_topology section)
            const ftaTriggerRetarget = elements["main-content"].querySelector(
              "[data-raaml-fta-dec]"
            );
            ftaTriggerRetarget.click();
            elements["fta-event"].value = "Build toolchain failure";
            elements["fta-subdir"].value = "../bad-dir";
            elements["fta-desc"].value = "Verify error handling on bad subdir.";
            elements["raaml-fta-form"].dispatch("submit");
            const invalidSubdirState = {
              modalStillOpen: !elements["modal-backdrop"].hidden,
              toastText: elements["toast"].textContent,
            };

            elements["fta-question"].value = "";
            elements["fta-domain"].value = "technology_stack";
            elements["fta-subdir"].value = "fta/build-failure";
            elements["fta-title"].value = "Retargeted FTA";
            elements["raaml-fta-form"].dispatch("submit");

            // Read autosaved YAML back from localStorage
            const savedKey = Array.from(storage.keys())[0];
            const savedYaml = JSON.parse(storage.get(savedKey)).yaml;

            console.log(JSON.stringify({
              triggersOk,
              ftaModalHtml,
              ftaPrefill,
              fmeaModalHtml,
              fmeaModesRendered,
              fmeaPrefill,
              noSymPrefill,
              invalidSubdirState,
              savedYaml,
            }));
            """
        )

        res = _run_node(script, {"reviewYaml": review_yaml})
        self.assertTrue(res["triggersOk"])

        # Check OMG RAAML 1.1 wording without conformance/compliance claims
        for html_chunk in (res["ftaModalHtml"], res["fmeaModalHtml"]):
            self.assertIn("based on OMG RAAML 1.1", html_chunk)
            self.assertNotIn("conform", html_chunk.lower())
            self.assertNotIn("complian", html_chunk.lower())

        # Verify automatic prefill from clicked decision card
        self.assertEqual(res["ftaPrefill"]["domain"], "system_architecture")
        self.assertEqual(res["ftaPrefill"]["question"], "ARCH-001")
        self.assertTrue(res["ftaPrefill"]["subdir"].startswith("fta/"))
        self.assertEqual(
            res["ftaPrefill"]["path"], "src/runtime/event_loop.cpp"
        )
        self.assertEqual(res["ftaPrefill"]["symbol"], "EventLoop::step")
        self.assertEqual(res["ftaPrefill"]["lines"], "84-119")
        self.assertEqual(res["ftaPrefill"]["kind"], "method")

        # Verify automatic prefill from clicked component evidence item
        self.assertEqual(res["fmeaModesRendered"], EXPECTED_RAAML_FAILURE_MODES)
        self.assertEqual(res["fmeaPrefill"]["domain"], "system_architecture")
        self.assertEqual(res["fmeaPrefill"]["question"], "ARCH-001")
        self.assertEqual(res["fmeaPrefill"]["component"], "EventLoop::step")
        self.assertTrue(res["fmeaPrefill"]["subdir"].startswith("fmea/"))
        self.assertEqual(
            res["fmeaPrefill"]["path"], "src/runtime/event_loop.cpp"
        )
        self.assertEqual(res["fmeaPrefill"]["symbol"], "EventLoop::step")
        self.assertEqual(res["fmeaPrefill"]["lines"], "84-119")
        self.assertEqual(res["fmeaPrefill"]["kind"], "method")
        self.assertEqual(res["noSymPrefill"]["component"], "http_client")
        self.assertEqual(res["noSymPrefill"]["subdir"], "fmea/http-client")
        self.assertEqual(res["noSymPrefill"]["path"], "src/net/http_client.py")
        self.assertTrue(res["invalidSubdirState"]["modalStillOpen"])
        self.assertIn("directory name", res["invalidSubdirState"]["toastText"])

        # Validate exported YAML against canonical AIR schema and validator
        parsed = yaml.safe_load(res["savedYaml"])
        self.assertEqual(validate_review_data(parsed), [])
        exps = {
            r["id"]: r for r in parsed["review_evolution"]["expansion_requests"]
        }
        self.assertEqual(
            set(exps.keys()),
            {
                "AIR-EXP-001",
                "AIR-EXP-002",
                "AIR-EXP-003",
                "AIR-EXP-004",
                "AIR-EXP-005",
            },
        )
        # AIR-EXP-004 had blank RPN scale -> omitted (never literal "null")
        self.assertNotIn(
            "rpn_scale_note", exps["AIR-EXP-004"]["request"]["raaml_request"]
        )
        # AIR-EXP-005 retargeted to technology_stack without decision -> stale
        # core_topology section cleared
        self.assertEqual(
            exps["AIR-EXP-005"]["target"]["domain"], "technology_stack"
        )
        self.assertIsNone(exps["AIR-EXP-005"]["target"]["section"])
        self.assertIsNone(exps["AIR-EXP-005"]["target"]["question_id"])

        fta_exp = exps["AIR-EXP-002"]
        self.assertEqual(fta_exp["type"], "raaml_fta")
        self.assertEqual(fta_exp["target"]["domain"], "system_architecture")
        self.assertEqual(fta_exp["target"]["section"], "core_topology")
        self.assertEqual(fta_exp["target"]["question_id"], "ARCH-001")
        self.assertEqual(
            fta_exp["request"]["raaml_request"]["unwanted_event"],
            "Event loop deadlock under burst",
        )
        self.assertEqual(
            fta_exp["request"]["raaml_request"]["subdir"],
            "fta/event-loop-deadlock",
        )
        self.assertEqual(
            fta_exp["request"]["raaml_request"]["controls_to_examine"],
            ["Bounded queue capacity", "Watchdog timeout"],
        )
        self.assertEqual(
            [ct["path"] for ct in fta_exp["target"]["code_targets"]],
            ["src/runtime/event_loop.cpp", "src/net/http_client.py"],
        )

        fmea_exp = exps["AIR-EXP-003"]
        self.assertEqual(fmea_exp["type"], "raaml_fmea")
        self.assertEqual(fmea_exp["target"]["domain"], "system_architecture")
        self.assertEqual(fmea_exp["target"]["section"], "core_topology")
        self.assertEqual(fmea_exp["target"]["question_id"], "ARCH-001")
        self.assertEqual(
            fmea_exp["request"]["raaml_request"]["component_name"],
            "EventLoop::step",
        )
        self.assertEqual(
            fmea_exp["request"]["raaml_request"]["failure_modes"],
            ["LossOfFunction", "DelayedFunction"],
        )
        self.assertEqual(
            fmea_exp["request"]["raaml_request"]["rpn_scale_note"],
            "SEV 1-10, DET 1-10, OCC prob",
        )

    def test_evolution_view_inline_raaml_panels_and_freeze_locks(self) -> None:
        review_yaml = SAMPLE_YAML.read_text(encoding="utf-8")

        script = (
            _MOCK_DOM_HARNESS
            + r"""
            const evoNav = docObj.querySelector('[data-view="evolution"]');
            evoNav.click();

            const expTypeOpts = elements["exp-type"]
              .querySelectorAll("option")
              .map((o) => o.value);
            const initialHidden = {
              fta: elements["exp-raaml-fta-panel"].hidden,
              fmea: elements["exp-raaml-fmea-panel"].hidden,
            };

            // Verify unfrozen top-bar buttons open RAAML FTA and FMEA modals
            elements["btn-open-raaml-fta"].click();
            const openBtnFtaModal = {
              visible: !elements["modal-backdrop"].hidden,
              hasForm: Boolean(elements["raaml-fta-form"]),
            };
            elements["modal-close"].click();

            elements["btn-open-raaml-fmea"].click();
            const openBtnFmeaModal = {
              visible: !elements["modal-backdrop"].hidden,
              hasForm: Boolean(elements["raaml-fmea-form"]),
              modeCount: elements["raaml-fmea-form"]
                ? elements["raaml-fmea-form"].querySelectorAll(
                    'input[name="fmea-modes"]'
                  ).length
                : 0,
            };
            elements["modal-close"].click();

            // Select raaml_fta inline and submit
            elements["exp-type"].value = "raaml_fta";
            elements["exp-type"].dispatch("change");
            const afterFtaSelect = {
              ftaHidden: elements["exp-raaml-fta-panel"].hidden,
              fmeaHidden: elements["exp-raaml-fmea-panel"].hidden,
              kind: elements["exp-kind"].value,
            };
            elements["exp-domain"].value = "system_architecture";
            elements["exp-question"].value = "ARCH-001";
            elements["exp-fta-event"].value = "Telemetry frame drop";
            elements["exp-fta-subdir"].value = "fta/frame-drop";
            elements["exp-fta-controls"].value = "Backpressure queue limit";
            elements["exp-fta-targets"].querySelector(".ct-path").value =
              "src/runtime/event_loop.cpp";
            elements["exp-title"].value = "Inline RAAML FTA request";
            elements["exp-desc"].value = "Examine frame drop fault tree.";
            elements["expansion-form"].dispatch("submit");

            // Select raaml_fmea inline and submit
            elements["exp-type"].value = "raaml_fmea";
            elements["exp-type"].dispatch("change");
            const afterFmeaSelect = {
              ftaHidden: elements["exp-raaml-fta-panel"].hidden,
              fmeaHidden: elements["exp-raaml-fmea-panel"].hidden,
              modeCount: elements["expansion-form"].querySelectorAll(
                'input[name="exp-fmea-modes"]'
              ).length,
            };
            elements["exp-domain"].value = "system_architecture";
            elements["exp-question"].value = "ARCH-001";
            elements["exp-fmea-component"].value = "json-frame-parser";
            elements["exp-fmea-subdir"].value = "fmea/json-frame-parser";
            elements["exp-fmea-rpn"].value = "";
            const inlineModes = elements["expansion-form"].querySelectorAll(
              'input[name="exp-fmea-modes"]'
            );
            for (const cb of inlineModes) {
              if (cb.value === "PartialFunction" ||
                  cb.value === "UnintendedFunction") {
                cb.checked = true;
              }
            }
            elements["exp-title"].value = "Inline RAAML FMEA request";
            elements["exp-desc"].value = "Assess parser failure classes.";
            elements["expansion-form"].dispatch("submit");

            const evoHtmlAfterSubmit = elements["main-content"].innerHTML;
            const savedKey = Array.from(storage.keys())[0];
            const activeYaml = JSON.parse(storage.get(savedKey)).yaml;

            // Freeze review and verify all RAAML controls are locked
            elements["btn-freeze"].click();
            const frozenEvoLocks = {
              btnFtaDisabled: elements["btn-open-raaml-fta"].disabled,
              btnFmeaDisabled: elements["btn-open-raaml-fmea"].disabled,
              expTypeDisabled: elements["exp-type"].disabled,
              ftaEventDisabled: elements["exp-fta-event"].disabled,
              fmeaCompDisabled: elements["exp-fmea-component"].disabled,
              allModesDisabled: elements["expansion-form"]
                .querySelectorAll('input[name="exp-fmea-modes"]')
                .every((cb) => cb.disabled),
            };

            // Even dispatching click directly on frozen buttons must not open
            // the modal
            elements["btn-open-raaml-fta"].dispatch("click");
            const modalHiddenAfterFta = elements["modal-backdrop"].hidden;
            elements["btn-open-raaml-fmea"].dispatch("click");
            const modalHiddenAfterFmea = elements["modal-backdrop"].hidden;

            // Navigate to ARCH-001 while frozen and check direct controls
            const decBtn = elements["domain-tree"].querySelector(
              '[data-decision-id="ARCH-001"]'
            );
            decBtn.click();
            const ftaDecFrozen = elements["main-content"].querySelector(
              "[data-raaml-fta-dec]"
            );
            const fmeaEvFrozen = elements["main-content"].querySelector(
              "[data-raaml-fmea-ev]"
            );
            ftaDecFrozen.dispatch("click");
            const modalHiddenAfterDec = elements["modal-backdrop"].hidden;
            fmeaEvFrozen.dispatch("click");
            const modalHiddenAfterEv = elements["modal-backdrop"].hidden;

            console.log(JSON.stringify({
              expTypeOpts,
              initialHidden,
              openBtnFtaModal,
              openBtnFmeaModal,
              afterFtaSelect,
              afterFmeaSelect,
              evoHtmlAfterSubmit,
              activeYaml,
              frozenEvoLocks,
              modalHiddenAfterFta,
              modalHiddenAfterFmea,
              decBtnDisabled: ftaDecFrozen.disabled,
              evBtnDisabled: fmeaEvFrozen.disabled,
              modalHiddenAfterDec,
              modalHiddenAfterEv,
            }));
            """
        )

        res = _run_node(script, {"reviewYaml": review_yaml})
        self.assertIn("raaml_fta", res["expTypeOpts"])
        self.assertIn("raaml_fmea", res["expTypeOpts"])
        self.assertTrue(res["initialHidden"]["fta"])
        self.assertTrue(res["initialHidden"]["fmea"])
        self.assertTrue(res["openBtnFtaModal"]["visible"])
        self.assertTrue(res["openBtnFtaModal"]["hasForm"])
        self.assertTrue(res["openBtnFmeaModal"]["visible"])
        self.assertTrue(res["openBtnFmeaModal"]["hasForm"])
        self.assertEqual(res["openBtnFmeaModal"]["modeCount"], 7)

        self.assertFalse(res["afterFtaSelect"]["ftaHidden"])
        self.assertTrue(res["afterFtaSelect"]["fmeaHidden"])
        self.assertEqual(res["afterFtaSelect"]["kind"], "investigation")

        self.assertTrue(res["afterFmeaSelect"]["ftaHidden"])
        self.assertFalse(res["afterFmeaSelect"]["fmeaHidden"])
        self.assertEqual(res["afterFmeaSelect"]["modeCount"], 7)

        # Recorded expansion cards render RAAML request details
        self.assertIn("Telemetry frame drop", res["evoHtmlAfterSubmit"])
        self.assertIn(
            "docs/70-validation/raaml/fta/frame-drop",
            res["evoHtmlAfterSubmit"],
        )
        self.assertIn("json-frame-parser", res["evoHtmlAfterSubmit"])
        self.assertIn("PartialFunction", res["evoHtmlAfterSubmit"])

        # Exported YAML validates cleanly and omits blank inline rpn_scale_note
        parsed = yaml.safe_load(res["activeYaml"])
        self.assertEqual(validate_review_data(parsed), [])
        inline_fmea = next(
            r
            for r in parsed["review_evolution"]["expansion_requests"]
            if r["type"] == "raaml_fmea"
        )
        self.assertNotIn(
            "rpn_scale_note", inline_fmea["request"]["raaml_request"]
        )

        # Freeze edit locks verified across Expansion & Freeze, decision card,
        # and evidence items
        for lock_name, locked in res["frozenEvoLocks"].items():
            self.assertTrue(locked, f"Expected freeze lock for {lock_name}")
        self.assertTrue(res["decBtnDisabled"])
        self.assertTrue(res["evBtnDisabled"])
        self.assertTrue(res["modalHiddenAfterFta"])
        self.assertTrue(res["modalHiddenAfterFmea"])
        self.assertTrue(res["modalHiddenAfterDec"])
        self.assertTrue(res["modalHiddenAfterEv"])

    def test_checkbox_item_css_specificity_beats_form_group_label(self) -> None:
        css = (APP_TPL_DIR / "styles.css").read_text(encoding="utf-8")
        # Ensure .form-group label.checkbox-item (specificity 0,2,1) overrides
        # .form-group label (specificity 0,1,1) with inline-flex and weight 400
        self.assertIn(".form-group label.checkbox-item", css)
        rule_start = css.index(".form-group label.checkbox-item")
        rule_end = css.index("}", rule_start)
        rule_body = css[rule_start:rule_end]
        self.assertIn("display: inline-flex;", rule_body)
        self.assertIn("font-weight: 400;", rule_body)
        self.assertIn("margin-bottom: 0;", rule_body)


if __name__ == "__main__":
    unittest.main()
