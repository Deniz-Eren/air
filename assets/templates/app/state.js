/**
 * @file     state.js
 * @brief    Client-side AIR review state, multi-reviewer approvals, and freeze
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

// need:: COMP_APP_0001
// need:: ICD_APP_0001

(function (root, factory) {
  const yamlMod =
    typeof module === "object" && module.exports
      ? require("./yaml-codec.js")
      : root && root.AirYaml;
  const api = factory(yamlMod);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.AirState = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function (AirYaml) {
  "use strict";

  const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  const LINES_RE = /^[1-9][0-9]*(-[1-9][0-9]*)?$/;
  const DEFAULT_YAML_DIR = "docs/70-validation/air";
  const RAAML_YAML_DIR = "docs/70-validation/raaml";
  const RAAML_SUBDIR_RE = /^[a-z0-9][a-z0-9._-]*(\/[a-z0-9][a-z0-9._-]*)*$/;
  const RAAML_FAILURE_MODES = [
    "LossOfFunction",
    "PartialFunction",
    "IntermittentFunction",
    "DelayedFunction",
    "ExceedingFunction",
    "DegradationOfFunction",
    "UnintendedFunction",
  ];
  const VALID_RAAML_FAILURE_MODES = new Set(RAAML_FAILURE_MODES);
  const DOMAIN_CATEGORIES = [
    "project_content",
    "project_integration",
    "project_scaffolding",
  ];
  const CATEGORY_LABELS = {
    project_content: "Project Content",
    project_integration: "Project Integration",
    project_scaffolding: "Project Scaffolding",
  };

  const APPROVABLE_DISPOSITIONS = new Set([
    "accept_existing",
    "change_to_option",
    "custom_solution",
    "not_applicable",
  ]);

  const VALID_DISPOSITIONS = new Set([
    "pending",
    "accept_existing",
    "change_to_option",
    "custom_solution",
    "defer",
    "not_applicable",
    "requires_investigation",
  ]);

  const VALID_DRILL_DOWN_MODES = new Set([
    "architectural_structure",
    "function_overview",
    "line_by_line",
  ]);

  const VALID_CODE_KINDS = new Set([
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
  ]);

  const VALID_EXPANSION_TYPES = new Set([
    "add_domain",
    "add_section",
    "add_questions",
    "expand_question",
    "drill_down_code",
    "raaml_fta",
    "raaml_fmea",
    "investigate",
    "add_visualisation",
    "revise_question",
    "correct_finding",
    "resolve_conflict",
    "other",
  ]);

  const SHA_K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
    0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
    0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];

  function utf8Bytes(str) {
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(str);
    }
    const bytes = [];
    for (let i = 0; i < str.length; i += 1) {
      let cp = str.charCodeAt(i);
      if (cp < 0x80) {
        bytes.push(cp);
      } else if (cp < 0x800) {
        bytes.push(0xc0 | (cp >> 6), 0x80 | (cp & 0x3f));
      } else if (cp >= 0xd800 && cp <= 0xdbff && i + 1 < str.length) {
        const lo = str.charCodeAt(i + 1);
        cp = 0x10000 + (((cp & 0x3ff) << 10) | (lo & 0x3ff));
        i += 1;
        bytes.push(
          0xf0 | (cp >> 18),
          0x80 | ((cp >> 12) & 0x3f),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      } else {
        bytes.push(
          0xe0 | (cp >> 12),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      }
    }
    return new Uint8Array(bytes);
  }

  function sha256Hex(input) {
    const data = utf8Bytes(String(input));
    const bitLenHi = Math.floor((data.length * 8) / 0x100000000);
    const bitLenLo = (data.length * 8) >>> 0;
    const padLen = ((data.length + 9 + 63) & ~63);
    const buf = new Uint8Array(padLen);
    buf.set(data);
    buf[data.length] = 0x80;
    const view = new DataView(buf.buffer);
    view.setUint32(padLen - 8, bitLenHi, false);
    view.setUint32(padLen - 4, bitLenLo, false);

    let h0 = 0x6a09e667;
    let h1 = 0xbb67ae85;
    let h2 = 0x3c6ef372;
    let h3 = 0xa54ff53a;
    let h4 = 0x510e527f;
    let h5 = 0x9b05688c;
    let h6 = 0x1f83d9ab;
    let h7 = 0x5be0cd19;
    const w = new Uint32Array(64);

    for (let off = 0; off < padLen; off += 64) {
      for (let i = 0; i < 16; i += 1) {
        w[i] = view.getUint32(off + i * 4, false);
      }
      for (let i = 16; i < 64; i += 1) {
        const x = w[i - 15];
        const y = w[i - 2];
        const s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^
          (x >>> 3);
        const s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^
          (y >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }

      let a = h0;
      let b = h1;
      let c = h2;
      let d = h3;
      let e = h4;
      let f = h5;
      let g = h6;
      let h = h7;

      for (let i = 0; i < 64; i += 1) {
        const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^
          ((e >>> 25) | (e << 7));
        const ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + SHA_K[i] + w[i]) >>> 0;
        const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^
          ((a >>> 22) | (a << 10));
        const maj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + maj) >>> 0;
        h = g;
        g = f;
        f = e;
        e = (d + t1) >>> 0;
        d = c;
        c = b;
        b = a;
        a = (t1 + t2) >>> 0;
      }

      h0 = (h0 + a) >>> 0;
      h1 = (h1 + b) >>> 0;
      h2 = (h2 + c) >>> 0;
      h3 = (h3 + d) >>> 0;
      h4 = (h4 + e) >>> 0;
      h5 = (h5 + f) >>> 0;
      h6 = (h6 + g) >>> 0;
      h7 = (h7 + h) >>> 0;
    }

    return [h0, h1, h2, h3, h4, h5, h6, h7]
      .map((n) => n.toString(16).padStart(8, "0"))
      .join("");
  }

  function escapePythonJsonString(str) {
    let out = '"';
    for (let i = 0; i < str.length; i += 1) {
      const code = str.charCodeAt(i);
      if (code === 0x22) {
        out += '\\"';
      } else if (code === 0x5c) {
        out += "\\\\";
      } else if (code === 0x08) {
        out += "\\b";
      } else if (code === 0x0c) {
        out += "\\f";
      } else if (code === 0x0a) {
        out += "\\n";
      } else if (code === 0x0d) {
        out += "\\r";
      } else if (code === 0x09) {
        out += "\\t";
      } else if (code < 0x20 || code > 0x7e) {
        out += "\\u" + code.toString(16).padStart(4, "0");
      } else {
        out += str[i];
      }
    }
    return out + '"';
  }

  function canonicalJson(val) {
    if (val === null || val === undefined) {
      return "null";
    }
    if (typeof val === "boolean") {
      return val ? "true" : "false";
    }
    if (typeof val === "number") {
      return Number.isFinite(val) ? String(val) : "null";
    }
    if (typeof val === "string") {
      return escapePythonJsonString(val);
    }
    if (Array.isArray(val)) {
      return "[" + val.map((item) => canonicalJson(item)).join(",") + "]";
    }
    const keys = Object.keys(val).sort();
    const parts = keys.map(
      (k) => escapePythonJsonString(k) + ":" + canonicalJson(val[k])
    );
    return "{" + parts.join(",") + "}";
  }

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function computeContentSha256(model) {
    const clone = deepClone(model);
    if (clone && clone.review && clone.review.integrity) {
      delete clone.review.integrity.content_sha256;
      if (Object.keys(clone.review.integrity).length === 0) {
        delete clone.review.integrity;
      }
    }
    return sha256Hex(canonicalJson(clone));
  }

  function isoNow(override) {
    if (typeof override === "string" && override.trim()) {
      return override.trim();
    }
    return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  function normalizeActor(actor) {
    if (!actor || typeof actor !== "object") {
      return { name: "", email: "" };
    }
    return {
      name: typeof actor.name === "string" ? actor.name.trim() : "",
      email: typeof actor.email === "string" ? actor.email.trim() : "",
    };
  }

  function isValidActor(actor) {
    const norm = normalizeActor(actor);
    return norm.name.length > 0 && EMAIL_RE.test(norm.email);
  }

  function requireValidActor(actor) {
    const norm = normalizeActor(actor);
    if (!norm.name) {
      throw new Error("Reviewer name is required.");
    }
    if (!EMAIL_RE.test(norm.email)) {
      throw new Error("Reviewer email must be a valid email address.");
    }
    return norm;
  }

  function resolveInitialReviewer(model, gitReviewer) {
    const gitNorm = normalizeActor(gitReviewer);
    if (isValidActor(gitNorm)) {
      return gitNorm;
    }
    const modelNorm = normalizeActor(model && model.review &&
      model.review.reviewer);
    if (isValidActor(modelNorm)) {
      return modelNorm;
    }
    return {
      name: gitNorm.name || modelNorm.name || "",
      email: gitNorm.email || modelNorm.email || "",
    };
  }

  function isFrozen(model) {
    if (!model || !model.review) {
      return false;
    }
    const revFrozen = model.review.status === "frozen";
    const evoFrozen = Boolean(
      model.review_evolution && model.review_evolution.status === "frozen"
    );
    return revFrozen || evoFrozen;
  }

  function getEffectiveSelection(decision) {
    const curr = decision.current_implementation || {};
    const rec = decision.recommendation || {};
    const hd = decision.human_decision || {};
    const currentOptionId = curr.option_id || null;
    const recommendedOptionId = rec.option_id || null;

    if (hd.selected_option_id) {
      return {
        optionId: hd.selected_option_id,
        isPreselected: false,
        currentOptionId: currentOptionId,
        recommendedOptionId: recommendedOptionId,
      };
    }

    const canPreselect =
      hd.disposition === "pending" &&
      Boolean(currentOptionId) &&
      decision.confidence !== "unknown" &&
      !curr.spans_multiple;

    return {
      optionId: canPreselect ? currentOptionId : null,
      isPreselected: canPreselect,
      currentOptionId: currentOptionId,
      recommendedOptionId: recommendedOptionId,
    };
  }

  function nextPrefixedId(items, prefix) {
    let maxNum = 0;
    const escPrefix = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp("^" + escPrefix + "([0-9]+)$");
    for (const item of items || []) {
      const m = item && typeof item.id === "string" ? re.exec(item.id) : null;
      if (m) {
        maxNum = Math.max(maxNum, Number.parseInt(m[1], 10));
      }
    }
    return prefix + String(maxNum + 1);
  }

  function nextExpansionId(model) {
    const reqs =
      (model.review_evolution && model.review_evolution.expansion_requests) ||
      [];
    let maxNum = 0;
    for (const r of reqs) {
      const m =
        r && typeof r.id === "string" ? /^AIR-EXP-([0-9]+)$/.exec(r.id) : null;
      if (m) {
        maxNum = Math.max(maxNum, Number.parseInt(m[1], 10));
      }
    }
    return "AIR-EXP-" + String(maxNum + 1).padStart(3, "0");
  }

  function findDecision(model, decisionId) {
    const list = (model && model.decisions) || [];
    const found = list.find((d) => d.id === decisionId);
    if (!found) {
      throw new Error("Unknown decision ID: " + decisionId);
    }
    return found;
  }

  function findWalkthrough(model, walkthroughId) {
    const list = (model && model.code_walkthroughs) || [];
    const found = list.find((cw) => cw.id === walkthroughId);
    if (!found) {
      throw new Error("Unknown code walkthrough ID: " + walkthroughId);
    }
    return found;
  }

  function findRaamlAnalysis(model, raamlId) {
    const list = (model && model.raaml_analyses) || [];
    const found = list.find((ra) => ra.id === raamlId);
    if (!found) {
      throw new Error("Unknown RAAML analysis ID: " + raamlId);
    }
    return found;
  }

  function leaveApprovedReview(model) {
    if (model.review && model.review.status === "approved") {
      model.review.status = "in_progress";
      model.review.approvals = [];
      if (model.review.integrity) {
        model.review.integrity.content_sha256 = null;
      }
      if (model.refactoring_handover) {
        model.refactoring_handover.ready_for_handover = false;
        model.refactoring_handover.approved_at = null;
      }
    }
  }

  function isSupersededLifecycle(lc) {
    return Boolean(
      lc &&
        (lc.review_status === "superseded" ||
          lc.approval_status === "superseded")
    );
  }

  function actorEmailKey(actor) {
    const norm = normalizeActor(actor);
    return norm.email ? norm.email.toLowerCase() : "";
  }

  function matchesActorEmail(entryActor, emailKey) {
    return Boolean(
      emailKey &&
        entryActor &&
        typeof entryActor.email === "string" &&
        entryActor.email.trim().toLowerCase() === emailKey
    );
  }

  function hasReviewerApproval(approvals, reviewer) {
    if (!isValidActor(reviewer) || !Array.isArray(approvals)) {
      return false;
    }
    const key = actorEmailKey(reviewer);
    return approvals.some(
      (a) => a && a.status === "approved" && matchesActorEmail(a.reviewer, key)
    );
  }

  function hasActiveDecisionRecord(approvals) {
    return (approvals || []).some(
      (a) =>
        a &&
        (a.status === "approved" ||
          a.status === "deferred" ||
          a.status === "rejected")
    );
  }

  function recomputeDecisionLifecycle(model, dec) {
    const hd = dec.human_decision;
    const lc = dec.lifecycle;
    const remApproved = (hd.approvals || []).find(
      (a) => a && a.status === "approved"
    );
    const remRejected = (hd.approvals || []).find(
      (a) => a && a.status === "rejected"
    );
    if (remApproved) {
      lc.review_status = "reviewed";
      lc.approval_status = "approved";
      lc.approved_in_version =
        remApproved.approved_in_version || model.review.version;
    } else if (hd.disposition === "defer") {
      lc.review_status = "reviewed";
      lc.approval_status = "deferred";
      lc.approved_in_version = null;
    } else if (hd.disposition === "requires_investigation") {
      lc.review_status = "needs_investigation";
      lc.approval_status = "pending";
      lc.approved_in_version = null;
    } else if (hd.disposition === "pending") {
      lc.review_status = "unreviewed";
      lc.approval_status = "pending";
      lc.approved_in_version = null;
    } else {
      lc.review_status = "reviewed";
      lc.approval_status = remRejected ? "rejected" : "pending";
      lc.approved_in_version = null;
    }
    lc.last_modified_in_version = model.review.version;
  }

  function recomputeItemLifecycle(model, item) {
    const apps = item.approvals || [];
    const remApproved = apps.find((a) => a && a.status === "approved");
    const remRejected = apps.find((a) => a && a.status === "rejected");
    if (remApproved) {
      item.lifecycle = {
        review_status: "reviewed",
        approval_status: "approved",
        approved_in_version:
          remApproved.approved_in_version || model.review.version,
      };
    } else if (remRejected) {
      item.lifecycle = {
        review_status: "reviewed",
        approval_status: "rejected",
        approved_in_version: null,
      };
    } else {
      item.lifecycle = {
        review_status: "unreviewed",
        approval_status: "pending",
        approved_in_version: null,
      };
    }
  }

  function recomputeAnnotationStatus(ann) {
    const remApproved = (ann.approvals || []).some(
      (a) => a && a.status === "approved"
    );
    ann.approval_status = remApproved ? "approved" : "pending";
  }

  function removeOwnedCommentFromList(comments, commentId, actor) {
    const list = Array.isArray(comments) ? comments : [];
    const idx = list.findIndex((c) => c && c.id === commentId);
    if (idx < 0) {
      throw new Error("Unknown comment ID: " + String(commentId));
    }
    const key = actorEmailKey(actor);
    if (!matchesActorEmail(list[idx].author, key)) {
      throw new Error(
        "Only comments authored by the active reviewer can be removed."
      );
    }
    return list.splice(idx, 1)[0];
  }

  function isDecisionInDefaultState(dec) {
    const hd = dec.human_decision || {};
    const lc = dec.lifecycle || {};
    return (
      hd.disposition === "pending" &&
      (hd.selected_option_id === null ||
        hd.selected_option_id === undefined) &&
      (hd.custom_solution === null || hd.custom_solution === undefined) &&
      (!Array.isArray(hd.additional_requirements) ||
        hd.additional_requirements.length === 0) &&
      lc.review_status === "unreviewed" &&
      lc.approval_status === "pending" &&
      (lc.approved_in_version === null || lc.approved_in_version === undefined)
    );
  }

  function updateDecision(model, decisionId, payload, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; decision editing is disabled.");
    }
    const dec = findDecision(model, decisionId);
    if (isSupersededLifecycle(dec.lifecycle)) {
      throw new Error("Superseded decision '" + dec.id + "' cannot be edited.");
    }
    const ts = isoNow(nowIso);
    const disp = payload.disposition;
    if (!VALID_DISPOSITIONS.has(disp)) {
      throw new Error("Invalid disposition: " + disp);
    }

    const optIds = new Set((dec.options || []).map((o) => o.id));
    const hasExplicitOpt = payload.selected_option_id !== undefined;
    let selectedOptionId = hasExplicitOpt
      ? payload.selected_option_id
      : dec.human_decision.selected_option_id;
    let customSolution =
      payload.custom_solution !== undefined
        ? payload.custom_solution
        : dec.human_decision.custom_solution;

    if (typeof customSolution === "string") {
      customSolution = customSolution.trim() || null;
    } else {
      customSolution = null;
    }

    if (disp === "accept_existing") {
      const currOpt = dec.current_implementation.option_id || null;
      if (hasExplicitOpt && selectedOptionId !== null &&
          selectedOptionId !== currOpt) {
        throw new Error(
          "Selected option '" +
            selectedOptionId +
            "' does not match current implementation '" +
            currOpt +
            "' for 'accept_existing'."
        );
      }
      selectedOptionId = currOpt;
      customSolution = null;
    } else if (disp === "change_to_option") {
      if (!selectedOptionId || !optIds.has(selectedOptionId)) {
        throw new Error(
          "Disposition 'change_to_option' requires a valid option."
        );
      }
      customSolution = null;
    } else if (disp === "custom_solution") {
      if (!customSolution) {
        throw new Error(
          "Disposition 'custom_solution' requires non-blank custom text."
        );
      }
      const otherOpt = (dec.options || []).find(
        (o) => o.id === selectedOptionId && o.is_other === true
      );
      selectedOptionId = otherOpt ? otherOpt.id : null;
    } else {
      selectedOptionId = null;
      customSolution = null;
    }

    const addReqs = Array.isArray(payload.additional_requirements)
      ? payload.additional_requirements
          .map((s) => String(s).trim())
          .filter((s) => s.length > 0)
      : dec.human_decision.additional_requirements || [];

    const approveNow = Boolean(payload.approve);
    let approvedActor = null;
    if (approveNow) {
      approvedActor = requireValidActor(reviewer);
      if (!APPROVABLE_DISPOSITIONS.has(disp)) {
        throw new Error("Disposition '" + disp + "' cannot be approved.");
      }
    }

    const hd = dec.human_decision;
    const lc = dec.lifecycle;
    const prevApproved = lc.approval_status === "approved";
    const prevReqsJson = JSON.stringify(hd.additional_requirements || []);
    const reqsChanged = prevReqsJson !== JSON.stringify(addReqs);

    hd.disposition = disp;
    hd.selected_option_id = selectedOptionId;
    hd.custom_solution = customSolution;
    hd.additional_requirements = addReqs;
    if (!Array.isArray(hd.approvals)) {
      hd.approvals = [];
    }
    if (!Array.isArray(hd.comments)) {
      hd.comments = [];
    }

    for (const app of hd.approvals) {
      if (app.status === "approved") {
        const appCustomNorm =
          typeof app.custom_solution === "string"
            ? app.custom_solution.trim() || null
            : null;
        const mismatch =
          reqsChanged ||
          app.disposition !== disp ||
          app.selected_option_id !== selectedOptionId ||
          appCustomNorm !== (customSolution || null);
        if (mismatch) {
          app.status = "pending";
          app.approved_in_version = null;
          delete app.item_sha256;
        }
      }
    }

    if (approveNow) {
      const actor = approvedActor;
      const existing = hd.approvals.find(
        (a) =>
          a.reviewer &&
          a.reviewer.email.toLowerCase() === actor.email.toLowerCase()
      );
      if (existing) {
        existing.reviewer = actor;
        existing.disposition = disp;
        existing.selected_option_id = selectedOptionId;
        existing.custom_solution = customSolution;
        existing.decided_at = ts;
        existing.approved_in_version = model.review.version;
        existing.status = "approved";
        delete existing.item_sha256;
      } else {
        hd.approvals.push({
          id: nextPrefixedId(hd.approvals, "APP-" + dec.id + "-"),
          reviewer: actor,
          disposition: disp,
          selected_option_id: selectedOptionId,
          custom_solution: customSolution,
          decided_at: ts,
          approved_in_version: model.review.version,
          status: "approved",
        });
      }
      lc.review_status = "reviewed";
      lc.approval_status = "approved";
      lc.approved_in_version = model.review.version;
    } else if (disp === "defer") {
      if (isValidActor(reviewer)) {
        const actor = normalizeActor(reviewer);
        const existing = hd.approvals.find(
          (a) =>
            a.reviewer &&
            a.reviewer.email.toLowerCase() === actor.email.toLowerCase()
        );
        if (existing) {
          existing.reviewer = actor;
          existing.disposition = "defer";
          existing.selected_option_id = null;
          existing.custom_solution = null;
          existing.decided_at = ts;
          existing.approved_in_version = null;
          existing.status = "deferred";
          delete existing.item_sha256;
        } else {
          hd.approvals.push({
            id: nextPrefixedId(hd.approvals, "APP-" + dec.id + "-"),
            reviewer: actor,
            disposition: "defer",
            selected_option_id: null,
            custom_solution: null,
            decided_at: ts,
            approved_in_version: null,
            status: "deferred",
          });
        }
      }
      lc.review_status = "reviewed";
      lc.approval_status = "deferred";
      lc.approved_in_version = null;
    } else if (disp === "requires_investigation") {
      lc.review_status = "needs_investigation";
      lc.approval_status = "pending";
      lc.approved_in_version = null;
    } else if (disp === "pending") {
      lc.review_status = "unreviewed";
      lc.approval_status = "pending";
      lc.approved_in_version = null;
    } else {
      const stillApproved = hd.approvals.some((a) => a.status === "approved");
      if (stillApproved) {
        lc.review_status = "reviewed";
        lc.approval_status = "approved";
        lc.approved_in_version = lc.approved_in_version || model.review.version;
      } else {
        lc.review_status = prevApproved ? "needs_reapproval" : "reviewed";
        lc.approval_status = "pending";
        lc.approved_in_version = null;
      }
    }

    lc.last_modified_in_version = model.review.version;
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    if (isValidActor(reviewer)) {
      model.review.reviewer = normalizeActor(reviewer);
    }
    return dec;
  }

  function addDecisionComment(
    model,
    decisionId,
    text,
    additionalReqs,
    author,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; adding comments is disabled.");
    }
    const dec = findDecision(model, decisionId);
    if (isSupersededLifecycle(dec.lifecycle)) {
      throw new Error("Superseded decision '" + dec.id + "' cannot be edited.");
    }
    const actor = requireValidActor(author);
    const body = String(text || "").trim();
    if (!body) {
      throw new Error("Comment text must not be blank.");
    }
    const ts = isoNow(nowIso);
    if (!Array.isArray(dec.human_decision.comments)) {
      dec.human_decision.comments = [];
    }
    const entry = {
      id: nextPrefixedId(dec.human_decision.comments, "CMT-" + dec.id + "-"),
      author: actor,
      created_at: ts,
      text: body,
    };
    const extra = Array.isArray(additionalReqs)
      ? additionalReqs.map((s) => String(s).trim()).filter((s) => s.length > 0)
      : [];
    if (extra.length > 0) {
      entry.additional_requirements = extra;
    }
    dec.human_decision.comments.push(entry);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return entry;
  }

  function approveWalkthrough(
    model,
    walkthroughId,
    status,
    selectedOptionId,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; walkthrough editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const ts = isoNow(nowIso);
    const optVal = selectedOptionId ? String(selectedOptionId).trim() : null;
    if (optVal) {
      const validOpts = new Set((cw.options || []).map((o) => o.id));
      if (!validOpts.has(optVal)) {
        throw new Error(
          "Unknown walkthrough option '" + optVal + "' in " + cw.id + "."
        );
      }
    }
    if (
      status !== "approved" &&
      status !== "rejected" &&
      status !== "pending"
    ) {
      throw new Error(
        "Invalid walkthrough approval status: " + String(status)
      );
    }
    const validStatus = status;
    if (!Array.isArray(cw.approvals)) {
      cw.approvals = [];
    }
    const approvedVer =
      validStatus === "approved" ? model.review.version : null;

    if (validStatus !== "approved") {
      for (const app of cw.approvals) {
        if (app.status === "approved") {
          app.status = "pending";
          app.approved_in_version = null;
          delete app.item_sha256;
        }
      }
    }

    const existing = cw.approvals.find(
      (a) =>
        a.reviewer &&
        a.reviewer.email.toLowerCase() === actor.email.toLowerCase()
    );
    if (existing) {
      existing.reviewer = actor;
      existing.status = validStatus;
      existing.selected_option_id = optVal;
      existing.decided_at = ts;
      existing.approved_in_version = approvedVer;
      delete existing.item_sha256;
    } else {
      cw.approvals.push({
        id: nextPrefixedId(cw.approvals, "APP-" + cw.id + "-"),
        reviewer: actor,
        status: validStatus,
        selected_option_id: optVal,
        decided_at: ts,
        approved_in_version: approvedVer,
      });
    }

    cw.lifecycle = {
      review_status: validStatus === "pending" ? "unreviewed" : "reviewed",
      approval_status: validStatus,
      approved_in_version: approvedVer,
    };
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return cw;
  }

  function addWalkthroughComment(model, walkthroughId, text, author, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; walkthrough comments are disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(author);
    const body = String(text || "").trim();
    if (!body) {
      throw new Error("Comment text must not be blank.");
    }
    const ts = isoNow(nowIso);
    if (!Array.isArray(cw.comments)) {
      cw.comments = [];
    }
    const entry = {
      id: nextPrefixedId(cw.comments, "CMT-" + cw.id + "-"),
      author: actor,
      created_at: ts,
      text: body,
    };
    cw.comments.push(entry);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return entry;
  }

  function approveAnnotation(
    model,
    walkthroughId,
    annIndex,
    status,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; annotation editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const anns = cw.annotations || [];
    if (annIndex < 0 || annIndex >= anns.length) {
      throw new Error("Invalid annotation index: " + annIndex);
    }
    const ann = anns[annIndex];
    const actor = requireValidActor(reviewer);
    const ts = isoNow(nowIso);
    if (status !== "approved" && status !== "pending") {
      throw new Error("Invalid annotation approval status: " + String(status));
    }
    const validStatus = status;
    if (!Array.isArray(ann.approvals)) {
      ann.approvals = [];
    }
    const approvedVer =
      validStatus === "approved" ? model.review.version : null;
    const prefix = "APP-" + cw.id + "-A" + (annIndex + 1) + "-";

    if (validStatus !== "approved") {
      for (const app of ann.approvals) {
        if (app.status === "approved") {
          app.status = "pending";
          app.approved_in_version = null;
          delete app.item_sha256;
        }
      }
    }

    const existing = ann.approvals.find(
      (a) =>
        a.reviewer &&
        a.reviewer.email.toLowerCase() === actor.email.toLowerCase()
    );
    if (existing) {
      existing.reviewer = actor;
      existing.status = validStatus;
      existing.decided_at = ts;
      existing.approved_in_version = approvedVer;
      delete existing.item_sha256;
    } else {
      ann.approvals.push({
        id: nextPrefixedId(ann.approvals, prefix),
        reviewer: actor,
        status: validStatus,
        decided_at: ts,
        approved_in_version: approvedVer,
      });
    }
    ann.approval_status = validStatus;
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return ann;
  }

  function addAnnotationComment(
    model,
    walkthroughId,
    annIndex,
    text,
    author,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; annotation comments are disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const anns = cw.annotations || [];
    if (annIndex < 0 || annIndex >= anns.length) {
      throw new Error("Invalid annotation index: " + annIndex);
    }
    const ann = anns[annIndex];
    const actor = requireValidActor(author);
    const body = String(text || "").trim();
    if (!body) {
      throw new Error("Comment text must not be blank.");
    }
    const ts = isoNow(nowIso);
    if (!Array.isArray(ann.comments)) {
      ann.comments = [];
    }
    const prefix = "CMT-" + cw.id + "-A" + (annIndex + 1) + "-";
    const entry = {
      id: nextPrefixedId(ann.comments, prefix),
      author: actor,
      created_at: ts,
      text: body,
    };
    ann.comments.push(entry);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return entry;
  }

  function approveRaamlAnalysis(model, raamlId, status, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; RAAML approval editing is disabled.");
    }
    const ra = findRaamlAnalysis(model, raamlId);
    if (isSupersededLifecycle(ra.lifecycle)) {
      throw new Error(
        "Superseded RAAML analysis '" + ra.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const ts = isoNow(nowIso);
    if (
      status !== "approved" &&
      status !== "rejected" &&
      status !== "pending"
    ) {
      throw new Error("Invalid RAAML approval status: " + String(status));
    }
    const validStatus = status;
    if (!Array.isArray(ra.approvals)) {
      ra.approvals = [];
    }
    const approvedVer =
      validStatus === "approved" ? model.review.version : null;

    if (validStatus !== "approved") {
      for (const app of ra.approvals) {
        if (app.status === "approved") {
          app.status = "pending";
          app.approved_in_version = null;
          delete app.item_sha256;
        }
      }
    }

    const existing = ra.approvals.find(
      (a) =>
        a.reviewer &&
        a.reviewer.email.toLowerCase() === actor.email.toLowerCase()
    );
    if (existing) {
      existing.reviewer = actor;
      existing.status = validStatus;
      existing.decided_at = ts;
      existing.approved_in_version = approvedVer;
      delete existing.item_sha256;
    } else {
      ra.approvals.push({
        id: nextPrefixedId(ra.approvals, "APP-" + ra.id + "-"),
        reviewer: actor,
        status: validStatus,
        decided_at: ts,
        approved_in_version: approvedVer,
      });
    }

    ra.lifecycle = {
      review_status: validStatus === "pending" ? "unreviewed" : "reviewed",
      approval_status: validStatus,
      approved_in_version: approvedVer,
    };
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return ra;
  }

  function addRaamlComment(model, raamlId, text, author, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; RAAML comments are disabled.");
    }
    const ra = findRaamlAnalysis(model, raamlId);
    if (isSupersededLifecycle(ra.lifecycle)) {
      throw new Error(
        "Superseded RAAML analysis '" + ra.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(author);
    const body = String(text || "").trim();
    if (!body) {
      throw new Error("Comment text must not be blank.");
    }
    const ts = isoNow(nowIso);
    if (!Array.isArray(ra.comments)) {
      ra.comments = [];
    }
    const entry = {
      id: nextPrefixedId(ra.comments, "CMT-" + ra.id + "-"),
      author: actor,
      created_at: ts,
      text: body,
    };
    ra.comments.push(entry);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return entry;
  }

  function unapproveDecision(model, decisionId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; decision editing is disabled.");
    }
    const dec = findDecision(model, decisionId);
    if (isSupersededLifecycle(dec.lifecycle)) {
      throw new Error("Superseded decision '" + dec.id + "' cannot be edited.");
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const hd = dec.human_decision;
    const before = Array.isArray(hd.approvals) ? hd.approvals : [];
    const kept = before.filter(
      (a) =>
        !(a && a.status === "approved" && matchesActorEmail(a.reviewer, key))
    );
    const removed = before.length - kept.length;
    if (removed === 0) {
      throw new Error(
        "No active approval found for " + actor.email + " on " + dec.id + "."
      );
    }
    const ts = isoNow(nowIso);
    hd.approvals = kept;
    recomputeDecisionLifecycle(model, dec);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return { decision: dec, approvalsRemoved: removed };
  }

  function resetDecisionToDefault(model, decisionId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; decision editing is disabled.");
    }
    const dec = findDecision(model, decisionId);
    if (isSupersededLifecycle(dec.lifecycle)) {
      throw new Error("Superseded decision '" + dec.id + "' cannot be edited.");
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const ts = isoNow(nowIso);
    const hd = dec.human_decision;

    const oldApps = Array.isArray(hd.approvals) ? hd.approvals : [];
    const keptApps = oldApps.filter(
      (a) => !(a && matchesActorEmail(a.reviewer, key))
    );
    const approvalsRemoved = oldApps.length - keptApps.length;
    hd.approvals = keptApps;

    const oldCmts = Array.isArray(hd.comments) ? hd.comments : [];
    const keptCmts = oldCmts.filter(
      (c) => !(c && matchesActorEmail(c.author, key))
    );
    const commentsRemoved = oldCmts.length - keptCmts.length;
    hd.comments = keptCmts;

    const otherActive = hasActiveDecisionRecord(keptApps);
    let resetToDefaults = false;
    if (!otherActive && !isDecisionInDefaultState(dec)) {
      hd.disposition = "pending";
      hd.selected_option_id = null;
      hd.custom_solution = null;
      hd.additional_requirements = [];
      resetToDefaults = true;
    }
    const changed =
      approvalsRemoved > 0 || commentsRemoved > 0 || resetToDefaults;
    if (changed) {
      recomputeDecisionLifecycle(model, dec);
      leaveApprovedReview(model);
      model.review.updated_at = ts;
    }
    return {
      decision: dec,
      approvalsRemoved: approvalsRemoved,
      commentsRemoved: commentsRemoved,
      resetToDefaults: resetToDefaults,
      otherApprovalsRemaining: otherActive,
      changed: changed,
    };
  }

  function removeDecisionComment(
    model,
    decisionId,
    commentId,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; removing comments is disabled.");
    }
    const dec = findDecision(model, decisionId);
    if (isSupersededLifecycle(dec.lifecycle)) {
      throw new Error("Superseded decision '" + dec.id + "' cannot be edited.");
    }
    const actor = requireValidActor(reviewer);
    const removed = removeOwnedCommentFromList(
      dec.human_decision.comments,
      commentId,
      actor
    );
    leaveApprovedReview(model);
    model.review.updated_at = isoNow(nowIso);
    return removed;
  }

  function unapproveWalkthrough(model, walkthroughId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; walkthrough editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const before = Array.isArray(cw.approvals) ? cw.approvals : [];
    const kept = before.filter(
      (a) =>
        !(a && a.status === "approved" && matchesActorEmail(a.reviewer, key))
    );
    const removed = before.length - kept.length;
    if (removed === 0) {
      throw new Error(
        "No active approval found for " + actor.email + " on " + cw.id + "."
      );
    }
    const ts = isoNow(nowIso);
    cw.approvals = kept;
    recomputeItemLifecycle(model, cw);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return { walkthrough: cw, approvalsRemoved: removed };
  }

  function resetWalkthroughToDefault(model, walkthroughId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; walkthrough editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const ts = isoNow(nowIso);

    const oldApps = Array.isArray(cw.approvals) ? cw.approvals : [];
    const keptApps = oldApps.filter(
      (a) => !(a && matchesActorEmail(a.reviewer, key))
    );
    let approvalsRemoved = oldApps.length - keptApps.length;
    cw.approvals = keptApps;

    const oldCmts = Array.isArray(cw.comments) ? cw.comments : [];
    const keptCmts = oldCmts.filter(
      (c) => !(c && matchesActorEmail(c.author, key))
    );
    let commentsRemoved = oldCmts.length - keptCmts.length;
    cw.comments = keptCmts;

    for (const ann of cw.annotations || []) {
      const aOldApps = Array.isArray(ann.approvals) ? ann.approvals : [];
      const aKeptApps = aOldApps.filter(
        (a) => !(a && matchesActorEmail(a.reviewer, key))
      );
      const aAppRem = aOldApps.length - aKeptApps.length;
      if (aAppRem > 0) {
        approvalsRemoved += aAppRem;
        ann.approvals = aKeptApps;
        recomputeAnnotationStatus(ann);
      }

      const aOldCmts = Array.isArray(ann.comments) ? ann.comments : [];
      const aKeptCmts = aOldCmts.filter(
        (c) => !(c && matchesActorEmail(c.author, key))
      );
      const aCmtRem = aOldCmts.length - aKeptCmts.length;
      if (aCmtRem > 0) {
        commentsRemoved += aCmtRem;
        ann.comments = aKeptCmts;
      }
    }

    const changed = approvalsRemoved > 0 || commentsRemoved > 0;
    if (changed) {
      recomputeItemLifecycle(model, cw);
      leaveApprovedReview(model);
      model.review.updated_at = ts;
    }
    const otherRemaining =
      keptApps.some(
        (a) => a && (a.status === "approved" || a.status === "rejected")
      ) ||
      (cw.annotations || []).some((ann) =>
        (ann.approvals || []).some((a) => a && a.status === "approved")
      );
    return {
      walkthrough: cw,
      approvalsRemoved: approvalsRemoved,
      commentsRemoved: commentsRemoved,
      otherApprovalsRemaining: otherRemaining,
      changed: changed,
    };
  }

  function removeWalkthroughComment(
    model,
    walkthroughId,
    commentId,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; removing comments is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const removed = removeOwnedCommentFromList(cw.comments, commentId, actor);
    leaveApprovedReview(model);
    model.review.updated_at = isoNow(nowIso);
    return removed;
  }

  function unapproveAnnotation(
    model,
    walkthroughId,
    annIndex,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; annotation editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const anns = cw.annotations || [];
    if (annIndex < 0 || annIndex >= anns.length) {
      throw new Error("Invalid annotation index: " + annIndex);
    }
    const ann = anns[annIndex];
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const before = Array.isArray(ann.approvals) ? ann.approvals : [];
    const kept = before.filter(
      (a) =>
        !(a && a.status === "approved" && matchesActorEmail(a.reviewer, key))
    );
    const removed = before.length - kept.length;
    if (removed === 0) {
      throw new Error(
        "No active approval found for " +
          actor.email +
          " on " +
          cw.id +
          " annotation #" +
          (annIndex + 1) +
          "."
      );
    }
    const ts = isoNow(nowIso);
    ann.approvals = kept;
    recomputeAnnotationStatus(ann);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return { annotation: ann, approvalsRemoved: removed };
  }

  function resetAnnotationToDefault(
    model,
    walkthroughId,
    annIndex,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; annotation editing is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const anns = cw.annotations || [];
    if (annIndex < 0 || annIndex >= anns.length) {
      throw new Error("Invalid annotation index: " + annIndex);
    }
    const ann = anns[annIndex];
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const ts = isoNow(nowIso);

    const oldApps = Array.isArray(ann.approvals) ? ann.approvals : [];
    const keptApps = oldApps.filter(
      (a) => !(a && matchesActorEmail(a.reviewer, key))
    );
    const approvalsRemoved = oldApps.length - keptApps.length;
    ann.approvals = keptApps;

    const oldCmts = Array.isArray(ann.comments) ? ann.comments : [];
    const keptCmts = oldCmts.filter(
      (c) => !(c && matchesActorEmail(c.author, key))
    );
    const commentsRemoved = oldCmts.length - keptCmts.length;
    ann.comments = keptCmts;

    const changed = approvalsRemoved > 0 || commentsRemoved > 0;
    if (changed) {
      recomputeAnnotationStatus(ann);
      leaveApprovedReview(model);
      model.review.updated_at = ts;
    }
    return {
      annotation: ann,
      approvalsRemoved: approvalsRemoved,
      commentsRemoved: commentsRemoved,
      otherApprovalsRemaining: keptApps.some(
        (a) => a && a.status === "approved"
      ),
      changed: changed,
    };
  }

  function removeAnnotationComment(
    model,
    walkthroughId,
    annIndex,
    commentId,
    reviewer,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; removing comments is disabled.");
    }
    const cw = findWalkthrough(model, walkthroughId);
    if (isSupersededLifecycle(cw.lifecycle)) {
      throw new Error(
        "Superseded walkthrough '" + cw.id + "' cannot be edited."
      );
    }
    const anns = cw.annotations || [];
    if (annIndex < 0 || annIndex >= anns.length) {
      throw new Error("Invalid annotation index: " + annIndex);
    }
    const actor = requireValidActor(reviewer);
    const removed = removeOwnedCommentFromList(
      anns[annIndex].comments,
      commentId,
      actor
    );
    leaveApprovedReview(model);
    model.review.updated_at = isoNow(nowIso);
    return removed;
  }

  function unapproveRaamlAnalysis(model, raamlId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; RAAML approval editing is disabled.");
    }
    const ra = findRaamlAnalysis(model, raamlId);
    if (isSupersededLifecycle(ra.lifecycle)) {
      throw new Error(
        "Superseded RAAML analysis '" + ra.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const before = Array.isArray(ra.approvals) ? ra.approvals : [];
    const kept = before.filter(
      (a) =>
        !(a && a.status === "approved" && matchesActorEmail(a.reviewer, key))
    );
    const removed = before.length - kept.length;
    if (removed === 0) {
      throw new Error(
        "No active approval found for " + actor.email + " on " + ra.id + "."
      );
    }
    const ts = isoNow(nowIso);
    ra.approvals = kept;
    recomputeItemLifecycle(model, ra);
    leaveApprovedReview(model);
    model.review.updated_at = ts;
    return { raaml: ra, approvalsRemoved: removed };
  }

  function resetRaamlToDefault(model, raamlId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; RAAML approval editing is disabled.");
    }
    const ra = findRaamlAnalysis(model, raamlId);
    if (isSupersededLifecycle(ra.lifecycle)) {
      throw new Error(
        "Superseded RAAML analysis '" + ra.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const ts = isoNow(nowIso);

    const oldApps = Array.isArray(ra.approvals) ? ra.approvals : [];
    const keptApps = oldApps.filter(
      (a) => !(a && matchesActorEmail(a.reviewer, key))
    );
    const approvalsRemoved = oldApps.length - keptApps.length;
    ra.approvals = keptApps;

    const oldCmts = Array.isArray(ra.comments) ? ra.comments : [];
    const keptCmts = oldCmts.filter(
      (c) => !(c && matchesActorEmail(c.author, key))
    );
    const commentsRemoved = oldCmts.length - keptCmts.length;
    ra.comments = keptCmts;

    const changed = approvalsRemoved > 0 || commentsRemoved > 0;
    if (changed) {
      recomputeItemLifecycle(model, ra);
      leaveApprovedReview(model);
      model.review.updated_at = ts;
    }
    return {
      raaml: ra,
      approvalsRemoved: approvalsRemoved,
      commentsRemoved: commentsRemoved,
      otherApprovalsRemaining: keptApps.some(
        (a) => a && (a.status === "approved" || a.status === "rejected")
      ),
      changed: changed,
    };
  }

  function removeRaamlComment(model, raamlId, commentId, reviewer, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; removing comments is disabled.");
    }
    const ra = findRaamlAnalysis(model, raamlId);
    if (isSupersededLifecycle(ra.lifecycle)) {
      throw new Error(
        "Superseded RAAML analysis '" + ra.id + "' cannot be edited."
      );
    }
    const actor = requireValidActor(reviewer);
    const removed = removeOwnedCommentFromList(ra.comments, commentId, actor);
    leaveApprovedReview(model);
    model.review.updated_at = isoNow(nowIso);
    return removed;
  }

  function countReviewerContributions(model, reviewer) {
    const key = actorEmailKey(reviewer);
    const counts = {
      ownApprovals: 0,
      ownComments: 0,
      ownReviewApprovals: 0,
      otherApprovals: 0,
      otherComments: 0,
      otherReviewApprovals: 0,
    };
    if (!model) {
      return counts;
    }

    function tallyApps(list) {
      for (const a of list || []) {
        if (!a) {
          continue;
        }
        if (matchesActorEmail(a.reviewer, key)) {
          counts.ownApprovals += 1;
        } else {
          counts.otherApprovals += 1;
        }
      }
    }

    function tallyCmts(list) {
      for (const c of list || []) {
        if (!c) {
          continue;
        }
        if (matchesActorEmail(c.author, key)) {
          counts.ownComments += 1;
        } else {
          counts.otherComments += 1;
        }
      }
    }

    for (const dec of model.decisions || []) {
      if (isSupersededLifecycle(dec.lifecycle)) {
        continue;
      }
      const hd = dec.human_decision || {};
      tallyApps(hd.approvals);
      tallyCmts(hd.comments);
    }
    for (const cw of model.code_walkthroughs || []) {
      if (isSupersededLifecycle(cw.lifecycle)) {
        continue;
      }
      tallyApps(cw.approvals);
      tallyCmts(cw.comments);
      for (const ann of cw.annotations || []) {
        tallyApps(ann.approvals);
        tallyCmts(ann.comments);
      }
    }
    for (const ra of model.raaml_analyses || []) {
      if (isSupersededLifecycle(ra.lifecycle)) {
        continue;
      }
      tallyApps(ra.approvals);
      tallyCmts(ra.comments);
    }
    for (const rapp of (model.review && model.review.approvals) || []) {
      if (!rapp) {
        continue;
      }
      if (matchesActorEmail(rapp.reviewer, key)) {
        counts.ownReviewApprovals += 1;
      } else {
        counts.otherReviewApprovals += 1;
      }
    }
    return counts;
  }

  function clearReviewerApprovalsAndComments(model, reviewer, opts, nowIso) {
    if (isFrozen(model)) {
      throw new Error(
        "Review is frozen; clearing approvals and comments is disabled."
      );
    }
    const actor = requireValidActor(reviewer);
    const key = actorEmailKey(actor);
    const resetItems = Boolean(opts && opts.resetItemsToDefaults);
    const ts = isoNow(nowIso);

    let approvalsRemoved = 0;
    let commentsRemoved = 0;
    let reviewApprovalsRemoved = 0;
    let itemsReset = 0;

    for (const dec of model.decisions || []) {
      if (isSupersededLifecycle(dec.lifecycle)) {
        continue;
      }
      const hd = dec.human_decision;
      const oldApps = Array.isArray(hd.approvals) ? hd.approvals : [];
      const keptApps = oldApps.filter(
        (a) => !(a && matchesActorEmail(a.reviewer, key))
      );
      const decAppRem = oldApps.length - keptApps.length;
      if (decAppRem > 0) {
        hd.approvals = keptApps;
        approvalsRemoved += decAppRem;
      }

      const oldCmts = Array.isArray(hd.comments) ? hd.comments : [];
      const keptCmts = oldCmts.filter(
        (c) => !(c && matchesActorEmail(c.author, key))
      );
      const decCmtRem = oldCmts.length - keptCmts.length;
      if (decCmtRem > 0) {
        hd.comments = keptCmts;
        commentsRemoved += decCmtRem;
      }

      let didReset = false;
      const otherActive = hasActiveDecisionRecord(keptApps);
      if (resetItems && !otherActive && !isDecisionInDefaultState(dec)) {
        hd.disposition = "pending";
        hd.selected_option_id = null;
        hd.custom_solution = null;
        hd.additional_requirements = [];
        didReset = true;
        itemsReset += 1;
      }
      if (decAppRem > 0 || didReset) {
        recomputeDecisionLifecycle(model, dec);
      }
    }

    for (const cw of model.code_walkthroughs || []) {
      if (isSupersededLifecycle(cw.lifecycle)) {
        continue;
      }
      const oldApps = Array.isArray(cw.approvals) ? cw.approvals : [];
      const keptApps = oldApps.filter(
        (a) => !(a && matchesActorEmail(a.reviewer, key))
      );
      const cwAppRem = oldApps.length - keptApps.length;
      if (cwAppRem > 0) {
        cw.approvals = keptApps;
        approvalsRemoved += cwAppRem;
        recomputeItemLifecycle(model, cw);
      }

      const oldCmts = Array.isArray(cw.comments) ? cw.comments : [];
      const keptCmts = oldCmts.filter(
        (c) => !(c && matchesActorEmail(c.author, key))
      );
      const cwCmtRem = oldCmts.length - keptCmts.length;
      if (cwCmtRem > 0) {
        cw.comments = keptCmts;
        commentsRemoved += cwCmtRem;
      }

      for (const ann of cw.annotations || []) {
        const aOldApps = Array.isArray(ann.approvals) ? ann.approvals : [];
        const aKeptApps = aOldApps.filter(
          (a) => !(a && matchesActorEmail(a.reviewer, key))
        );
        const aAppRem = aOldApps.length - aKeptApps.length;
        if (aAppRem > 0) {
          ann.approvals = aKeptApps;
          approvalsRemoved += aAppRem;
          recomputeAnnotationStatus(ann);
        }

        const aOldCmts = Array.isArray(ann.comments) ? ann.comments : [];
        const aKeptCmts = aOldCmts.filter(
          (c) => !(c && matchesActorEmail(c.author, key))
        );
        const aCmtRem = aOldCmts.length - aKeptCmts.length;
        if (aCmtRem > 0) {
          ann.comments = aKeptCmts;
          commentsRemoved += aCmtRem;
        }
      }
    }

    for (const ra of model.raaml_analyses || []) {
      if (isSupersededLifecycle(ra.lifecycle)) {
        continue;
      }
      const oldApps = Array.isArray(ra.approvals) ? ra.approvals : [];
      const keptApps = oldApps.filter(
        (a) => !(a && matchesActorEmail(a.reviewer, key))
      );
      const raAppRem = oldApps.length - keptApps.length;
      if (raAppRem > 0) {
        ra.approvals = keptApps;
        approvalsRemoved += raAppRem;
        recomputeItemLifecycle(model, ra);
      }

      const oldCmts = Array.isArray(ra.comments) ? ra.comments : [];
      const keptCmts = oldCmts.filter(
        (c) => !(c && matchesActorEmail(c.author, key))
      );
      const raCmtRem = oldCmts.length - keptCmts.length;
      if (raCmtRem > 0) {
        ra.comments = keptCmts;
        commentsRemoved += raCmtRem;
      }
    }

    const revApps =
      model.review && Array.isArray(model.review.approvals)
        ? model.review.approvals
        : [];
    const keptRevApps = revApps.filter(
      (a) => !(a && matchesActorEmail(a.reviewer, key))
    );
    reviewApprovalsRemoved = revApps.length - keptRevApps.length;
    if (reviewApprovalsRemoved > 0) {
      model.review.approvals = keptRevApps;
    }

    const itemChanges = approvalsRemoved + commentsRemoved + itemsReset;
    if (
      itemChanges > 0 ||
      (reviewApprovalsRemoved > 0 && keptRevApps.length === 0)
    ) {
      leaveApprovedReview(model);
    }
    if (itemChanges > 0 || reviewApprovalsRemoved > 0) {
      model.review.updated_at = ts;
      if (
        model.review &&
        model.review.status === "approved" &&
        reviewApprovalsRemoved > 0
      ) {
        if (!model.review.integrity) {
          model.review.integrity = {
            content_sha256: null,
            generator_mode: "single_agent",
          };
        }
        model.review.integrity.content_sha256 = computeContentSha256(model);
      }
    }

    return {
      approvalsRemoved: approvalsRemoved,
      commentsRemoved: commentsRemoved,
      reviewApprovalsRemoved: reviewApprovalsRemoved,
      itemsReset: itemsReset,
    };
  }

  function standaloneHtmlPathForRaamlYaml(yamlPath) {
    const raw = String(yamlPath || "").trim();
    const prefix = RAAML_YAML_DIR + "/";
    if (!raw.startsWith(prefix)) {
      return "";
    }
    const rel = raw.slice(prefix.length);
    if (!/\.ya?ml$/i.test(rel)) {
      return "";
    }
    return "raaml/" + rel.replace(/\.ya?ml$/i, ".html");
  }

  function summarizeLinkedRaaml(ra, viaElementIds) {
    const lc = ra.lifecycle || {};
    return {
      id: ra.id,
      title: ra.title || ra.id,
      analysis_type: ra.analysis_type,
      yaml_path: ra.yaml_path || "",
      approval_status: lc.approval_status || "pending",
      viaElementIds: viaElementIds,
    };
  }

  function getLinkedRaamlForDecision(model, decisionId) {
    if (!model || !decisionId) {
      return [];
    }
    const expReqs =
      (model.review_evolution && model.review_evolution.expansion_requests) ||
      [];
    const expForDecision = new Set(
      expReqs
        .filter((r) => r && r.target && r.target.question_id === decisionId)
        .map((r) => r.id)
    );
    const out = [];
    for (const ra of model.raaml_analyses || []) {
      const viaElems = [];
      for (const el of ra.element_links || []) {
        if (
          el &&
          el.target_kind === "decision" &&
          el.target_id === decisionId
        ) {
          if (el.element_id && !viaElems.includes(el.element_id)) {
            viaElems.push(el.element_id);
          }
        }
      }
      const inRelated = Array.isArray(ra.related_decisions) &&
        ra.related_decisions.includes(decisionId);
      const fromExp = expForDecision.has(ra.expansion_request_id);
      if (inRelated || viaElems.length > 0 || fromExp) {
        out.push(summarizeLinkedRaaml(ra, viaElems));
      }
    }
    return out;
  }

  function getLinkedRaamlForWalkthrough(model, walkthroughId) {
    if (!model || !walkthroughId) {
      return [];
    }
    const out = [];
    for (const ra of model.raaml_analyses || []) {
      const viaElems = [];
      for (const el of ra.element_links || []) {
        if (
          el &&
          el.target_kind === "walkthrough" &&
          el.target_id === walkthroughId
        ) {
          if (el.element_id && !viaElems.includes(el.element_id)) {
            viaElems.push(el.element_id);
          }
        }
      }
      if (viaElems.length > 0) {
        out.push(summarizeLinkedRaaml(ra, viaElems));
      }
    }
    return out;
  }

  function getLinkedRaamlForRaaml(model, raamlId) {
    if (!model || !raamlId) {
      return [];
    }
    const out = [];
    for (const ra of model.raaml_analyses || []) {
      if (ra.id === raamlId) {
        continue;
      }
      const viaElems = [];
      for (const el of ra.element_links || []) {
        if (
          el &&
          el.target_kind === "raaml_analysis" &&
          el.target_id === raamlId
        ) {
          if (el.element_id && !viaElems.includes(el.element_id)) {
            viaElems.push(el.element_id);
          }
        }
      }
      if (viaElems.length > 0) {
        out.push(summarizeLinkedRaaml(ra, viaElems));
      }
    }
    return out;
  }

  function updateKnowledgeCheckResponse(
    model,
    domainId,
    checkId,
    responseText,
    nowIso
  ) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; editing responses is disabled.");
    }
    const dom = (model.domains || []).find((d) => d.id === domainId);
    if (!dom) {
      throw new Error("Unknown domain ID: " + domainId);
    }
    const kc = (dom.knowledge_checks || []).find((k) => k.id === checkId);
    if (!kc) {
      throw new Error("Unknown knowledge check ID: " + checkId);
    }
    const trimmed = String(responseText || "").trim();
    kc.user_response = trimmed || null;
    leaveApprovedReview(model);
    model.review.updated_at = isoNow(nowIso);
    return kc;
  }

  function sanitizeCodeTargets(rawTargets) {
    const list = Array.isArray(rawTargets) ? rawTargets : [];
    const cleanTargets = [];
    for (const ct of list) {
      const path = String((ct && ct.path) || "").trim();
      if (!path) {
        continue;
      }
      const rawLines =
        ct.lines !== undefined && ct.lines !== null
          ? String(ct.lines).trim()
          : "";
      const lines = rawLines || null;
      if (lines) {
        if (!LINES_RE.test(lines)) {
          throw new Error(
            "Invalid line range '" + lines + "' (use 'N' or 'N-M')."
          );
        }
        const parts = lines.split("-");
        const start = Number(parts[0]);
        const end = parts.length === 2 ? Number(parts[1]) : start;
        if (end < start) {
          throw new Error(
            "Invalid line range '" + lines + "' (start must be <= end)."
          );
        }
      }
      const rawKind = ct.kind ? String(ct.kind).trim() : null;
      const kindVal =
        rawKind && VALID_CODE_KINDS.has(rawKind) ? rawKind : null;
      cleanTargets.push({
        path: path,
        symbol: ct.symbol ? String(ct.symbol).trim() || null : null,
        lines: lines,
        kind: kindVal,
      });
    }
    return cleanTargets;
  }

  function readOptionalText(primary, fallback) {
    const raw = primary !== undefined ? primary : fallback;
    if (raw === undefined || raw === null) {
      return "";
    }
    return String(raw).trim();
  }

  function validateRaamlSubdir(rawSubdir) {
    if (rawSubdir === undefined || rawSubdir === null) {
      return null;
    }
    const clean = String(rawSubdir).trim();
    if (!clean) {
      return null;
    }
    if (!RAAML_SUBDIR_RE.test(clean)) {
      throw new Error(
        "Invalid RAAML directory name '" +
          clean +
          "' (use lowercase relative path like 'fta/kernel-panic')."
      );
    }
    return clean;
  }

  function createExpansionRequest(model, opts, author, nowIso) {
    if (isFrozen(model)) {
      throw new Error("Review is frozen; unfreeze before adding requests.");
    }
    const reqType = opts.type || "other";
    if (!VALID_EXPANSION_TYPES.has(reqType)) {
      throw new Error("Invalid expansion request type: " + reqType);
    }
    const title = String(opts.title || "").trim();
    const description = String(opts.description || "").trim();
    if (!title || !description) {
      throw new Error("Expansion request requires title and description.");
    }

    const priority = ["low", "medium", "high", "critical"].includes(
      opts.priority
    )
      ? opts.priority
      : "medium";
    const isInvestigationType =
      reqType === "drill_down_code" ||
      reqType === "raaml_fta" ||
      reqType === "raaml_fmea" ||
      reqType === "investigate";
    const kind = [
      "expansion",
      "correction",
      "investigation",
      "decision_revision",
    ].includes(opts.kind)
      ? opts.kind
      : isInvestigationType
        ? "investigation"
        : "expansion";

    const target = {
      domain: opts.domain || null,
      section: opts.section || null,
      question_id: opts.question_id || null,
    };

    const reqBlock = {
      title: title,
      description: description,
    };

    if (reqType === "drill_down_code") {
      const mode = opts.drill_down_mode;
      if (!VALID_DRILL_DOWN_MODES.has(mode)) {
        throw new Error("Invalid drill_down_mode: " + mode);
      }
      const cleanTargets = sanitizeCodeTargets(opts.code_targets);
      if (cleanTargets.length === 0) {
        throw new Error(
          "Code drill-down request requires at least one code target path."
        );
      }
      target.code_targets = cleanTargets;
      reqBlock.drill_down_mode = mode;
    } else if (reqType === "raaml_fta" || reqType === "raaml_fmea") {
      const rawRaaml =
        opts.raaml_request && typeof opts.raaml_request === "object"
          ? opts.raaml_request
          : {};
      const cleanTargets = sanitizeCodeTargets(opts.code_targets);
      if (cleanTargets.length > 0) {
        target.code_targets = cleanTargets;
      }
      const subdir = validateRaamlSubdir(
        rawRaaml.subdir !== undefined ? rawRaaml.subdir : opts.subdir
      );
      const rawControls = Array.isArray(rawRaaml.controls_to_examine)
        ? rawRaaml.controls_to_examine
        : Array.isArray(opts.controls_to_examine)
          ? opts.controls_to_examine
          : [];
      const controls = rawControls
        .map((c) => String(c || "").trim())
        .filter(Boolean);
      const raamlReq = {};

      if (reqType === "raaml_fta") {
        const unwanted = readOptionalText(
          rawRaaml.unwanted_event,
          opts.unwanted_event
        );
        if (!unwanted) {
          throw new Error(
            "RAAML FTA request requires an unwanted top event."
          );
        }
        raamlReq.unwanted_event = unwanted;
        const comp = readOptionalText(
          rawRaaml.component_name,
          opts.component_name
        );
        if (comp) {
          raamlReq.component_name = comp;
        }
        if (subdir) {
          raamlReq.subdir = subdir;
        }
        if (controls.length > 0) {
          raamlReq.controls_to_examine = controls;
        }
      } else {
        const comp = readOptionalText(
          rawRaaml.component_name,
          opts.component_name
        );
        if (!comp) {
          throw new Error(
            "RAAML FMEA request requires a target component name."
          );
        }
        raamlReq.component_name = comp;
        if (subdir) {
          raamlReq.subdir = subdir;
        }
        const rawModes = Array.isArray(rawRaaml.failure_modes)
          ? rawRaaml.failure_modes
          : Array.isArray(opts.failure_modes)
            ? opts.failure_modes
            : [];
        const modes = [];
        for (const fm of rawModes) {
          const cleanFm =
            fm === undefined || fm === null ? "" : String(fm).trim();
          if (!cleanFm) {
            continue;
          }
          if (!VALID_RAAML_FAILURE_MODES.has(cleanFm)) {
            throw new Error("Invalid RAAML failure mode class: " + cleanFm);
          }
          if (!modes.includes(cleanFm)) {
            modes.push(cleanFm);
          }
        }
        if (modes.length > 0) {
          raamlReq.failure_modes = modes;
        }
        if (controls.length > 0) {
          raamlReq.controls_to_examine = controls;
        }
        const rpnNote = readOptionalText(
          rawRaaml.rpn_scale_note,
          opts.rpn_scale_note
        );
        if (rpnNote) {
          raamlReq.rpn_scale_note = rpnNote;
        }
      }
      reqBlock.raaml_request = raamlReq;
    }

    const coverage = Array.isArray(opts.required_coverage)
      ? opts.required_coverage.map((s) => String(s).trim()).filter(Boolean)
      : [];
    if (coverage.length > 0) {
      reqBlock.required_coverage = coverage;
    }
    const outputs = Array.isArray(opts.expected_outputs)
      ? opts.expected_outputs.map((s) => String(s).trim()).filter(Boolean)
      : [];
    if (outputs.length > 0) {
      reqBlock.expected_outputs = outputs;
    }

    const actions =
      Array.isArray(opts.requested_actions) && opts.requested_actions.length > 0
        ? opts.requested_actions.map((s) => String(s).trim()).filter(Boolean)
        : reqType === "drill_down_code"
          ? [
              "inspect_source_targets",
              "generate_code_walkthrough",
              "generate_structural_diagrams",
            ]
          : reqType === "raaml_fta"
            ? ["investigate_existing_implementation", "generate_raaml_fta"]
            : reqType === "raaml_fmea"
              ? ["investigate_existing_implementation", "generate_raaml_fmea"]
              : [
                  "investigate_existing_implementation",
                  "generate_additional_questions",
                ];

    const ts = isoNow(nowIso);
    const entry = {
      id: nextExpansionId(model),
      type: reqType,
      kind: kind,
      priority: priority,
      target: target,
      request: reqBlock,
      requested_actions: actions,
      created_at: ts,
      processing: {
        status: "pending",
        agent_response: null,
        resolved_in_version: null,
      },
      review_impact: {
        questionnaire_update_required: true,
        existing_answers_must_be_preserved: true,
        new_questions_require_approval: true,
      },
    };
    if (isValidActor(author)) {
      entry.author = normalizeActor(author);
    }

    if (!model.review_evolution) {
      model.review_evolution = {
        evolution_version: model.review.version,
        status: "expansion_requested",
        frozen_at: null,
        expansion_requests: [],
      };
    }
    model.review_evolution.expansion_requests.push(entry);
    leaveApprovedReview(model);
    if (
      model.review.status === "in_progress" ||
      model.review.status === "completed"
    ) {
      model.review.status = "expansion_requested";
    }
    if (
      model.review_evolution.status === "idle" ||
      model.review_evolution.status === "completed"
    ) {
      model.review_evolution.status = "expansion_requested";
    }
    model.review.updated_at = ts;
    return entry;
  }

  function createDrillDownRequest(model, opts, author, nowIso) {
    return createExpansionRequest(
      model,
      Object.assign({}, opts, { type: "drill_down_code" }),
      author,
      nowIso
    );
  }

  function createRaamlFtaRequest(model, opts, author, nowIso) {
    return createExpansionRequest(
      model,
      Object.assign({}, opts, { type: "raaml_fta" }),
      author,
      nowIso
    );
  }

  function createRaamlFmeaRequest(model, opts, author, nowIso) {
    return createExpansionRequest(
      model,
      Object.assign({}, opts, { type: "raaml_fmea" }),
      author,
      nowIso
    );
  }

  function freezeReview(model, nowIso) {
    const commitRef =
      model.project && typeof model.project.commit_ref === "string"
        ? model.project.commit_ref.trim()
        : "";
    if (!commitRef) {
      throw new Error(
        "project.commit_ref must be set before freezing the review."
      );
    }
    const activeReqs = (
      (model.review_evolution && model.review_evolution.expansion_requests) ||
      []
    ).filter(
      (r) =>
        r.processing &&
        (r.processing.status === "pending" ||
          r.processing.status === "in_progress")
    );
    if (activeReqs.length === 0) {
      throw new Error(
        "At least one pending or in_progress expansion request is required " +
          "before freezing the review."
      );
    }
    leaveApprovedReview(model);
    const ts = isoNow(nowIso);
    model.review.status = "frozen";
    model.review.updated_at = ts;
    model.review_evolution.status = "frozen";
    model.review_evolution.frozen_at = ts;
    if (!model.review.integrity) {
      model.review.integrity = {
        content_sha256: null,
        generator_mode: "single_agent",
      };
    }
    model.review.integrity.content_sha256 = computeContentSha256(model);
    return model;
  }

  function unfreezeReview(model, nowIso) {
    const ts = isoNow(nowIso);
    const hasPending =
      model.review_evolution &&
      (model.review_evolution.expansion_requests || []).some(
        (r) =>
          r.processing &&
          (r.processing.status === "pending" ||
            r.processing.status === "in_progress")
      );
    model.review.status = hasPending ? "expansion_requested" : "in_progress";
    model.review.updated_at = ts;
    if (model.review_evolution) {
      model.review_evolution.status = hasPending
        ? "expansion_requested"
        : "idle";
      model.review_evolution.frozen_at = null;
    }
    if (model.review.integrity) {
      model.review.integrity.content_sha256 = null;
    }
    return model;
  }

  function computeImpactWarnings(model) {
    const decisions = (model && model.decisions) || [];
    const byId = {};
    for (const d of decisions) {
      byId[d.id] = d;
    }
    const warnings = [];
    const seen = new Set();

    function pushWarn(sourceId, targetId, reason) {
      const key = sourceId + "->" + targetId + ":" + reason;
      if (!seen.has(key)) {
        seen.add(key);
        warnings.push({
          sourceId: sourceId,
          targetId: targetId,
          reason: reason,
        });
      }
    }

    for (const dec of decisions) {
      const rel = dec.relationships || {};
      if (rel.reconsideration_required) {
        pushWarn(
          dec.id,
          dec.id,
          "Marked as requiring reconsideration due to related changes."
        );
      }
      const disp = dec.human_decision && dec.human_decision.disposition;
      const changed =
        disp === "change_to_option" || disp === "custom_solution";
      if (changed) {
        for (const impId of rel.impacts || []) {
          const target = byId[impId];
          if (target) {
            pushWarn(
              dec.id,
              impId,
              dec.id +
                " changed (" +
                disp +
                ") and impacts " +
                impId +
                " (status: " +
                target.lifecycle.approval_status +
                ")."
            );
          }
        }
      }
      for (const depId of rel.depends_on || []) {
        const dep = byId[depId];
        if (!dep) {
          continue;
        }
        const depDisp = dep.human_decision && dep.human_decision.disposition;
        if (
          (depDisp === "change_to_option" || depDisp === "custom_solution") &&
          dec.human_decision.disposition === "accept_existing"
        ) {
          pushWarn(
            depId,
            dec.id,
            dec.id +
              " accepts existing implementation while dependency " +
              depId +
              " changed."
          );
        }
      }
    }
    return warnings;
  }

  function getDomainCategory(domain) {
    if (domain && domain.category === "project_scaffolding") {
      return "project_scaffolding";
    }
    if (domain && domain.category === "project_integration") {
      return "project_integration";
    }
    return "project_content";
  }

  function getDecisionScope(dec) {
    const raw = (dec && dec.artifact_scope) || null;
    const ownership =
      raw &&
      (raw.ownership === "system_skill" ||
        raw.ownership === "external_readonly")
        ? raw.ownership
        : "project_local";
    const modifiableLocally =
      raw && typeof raw.modifiable_locally === "boolean"
        ? raw.modifiable_locally
        : ownership === "project_local";
    return {
      ownership: ownership,
      modifiableLocally: modifiableLocally,
      isUpstreamFeedbackOnly: !modifiableLocally,
      skillName: (raw && raw.skill_name) || null,
      skillVersion: (raw && raw.skill_version) || null,
      installedPath: (raw && raw.installed_path) || null,
      upstreamProducer: (raw && raw.upstream_producer) || null,
      upstreamNote: (raw && raw.upstream_communication_note) || null,
    };
  }

  function computeDashboardMetrics(model) {
    const decisions = (model && model.decisions) || [];
    const domains = (model && model.domains) || [];
    const walkthroughs = (model && model.code_walkthroughs) || [];
    const raamlAnalyses = (model && model.raaml_analyses) || [];
    const uncertainties = (model && model.uncertainty_register) || [];
    const expReqs =
      (model &&
        model.review_evolution &&
        model.review_evolution.expansion_requests) ||
      [];
    const confRecs =
      (model &&
        model.implementation_verification &&
        model.implementation_verification.conformance_records) ||
      [];

    let activeCount = 0;
    let reviewedCount = 0;
    let approvedCount = 0;
    let pendingCount = 0;
    let deferredCount = 0;
    let investigationCount = 0;
    let reapprovalCount = 0;
    let supersededCount = 0;

    for (const d of decisions) {
      const lc = d.lifecycle || {};
      if (lc.review_status === "superseded") {
        supersededCount += 1;
        continue;
      }
      activeCount += 1;
      if (lc.review_status === "reviewed") {
        reviewedCount += 1;
      }
      if (lc.review_status === "needs_investigation") {
        investigationCount += 1;
      }
      if (lc.review_status === "needs_reapproval") {
        reapprovalCount += 1;
      }
      if (lc.approval_status === "approved") {
        approvedCount += 1;
      } else if (lc.approval_status === "deferred") {
        deferredCount += 1;
      } else {
        pendingCount += 1;
      }
    }

    const implementedCount = confRecs.filter(
      (r) => r.status === "implemented"
    ).length;
    const openExpansions = expReqs.filter(
      (r) =>
        r.processing &&
        (r.processing.status === "pending" ||
          r.processing.status === "in_progress")
    ).length;
    const openUncertainties = uncertainties.filter(
      (u) =>
        u.resolution_status === "open" ||
        u.resolution_status === "investigating"
    ).length;

    const domainProgress = domains.map((dom) => {
      const domDecs = decisions.filter(
        (d) =>
          d.domain === dom.id &&
          (!d.lifecycle || d.lifecycle.review_status !== "superseded")
      );
      const rev = domDecs.filter(
        (d) => d.lifecycle && d.lifecycle.review_status === "reviewed"
      ).length;
      const app = domDecs.filter(
        (d) => d.lifecycle && d.lifecycle.approval_status === "approved"
      ).length;
      const def = domDecs.filter(
        (d) => d.lifecycle && d.lifecycle.approval_status === "deferred"
      ).length;
      const upDecs = domDecs.filter(
        (d) => getDecisionScope(d).isUpstreamFeedbackOnly
      );
      const upApp = upDecs.filter(
        (d) => d.lifecycle && d.lifecycle.approval_status === "approved"
      ).length;
      return {
        id: dom.id,
        title: dom.title,
        category: getDomainCategory(dom),
        applicable: Boolean(dom.applicable),
        total: domDecs.length,
        reviewed: rev,
        approved: app,
        deferred: def,
        pending: domDecs.length - app - def,
        upstreamFeedback: upDecs.length,
        upstreamFeedbackApproved: upApp,
      };
    });

    const categoryProgress = {};
    for (const cat of DOMAIN_CATEGORIES) {
      const catDoms = domainProgress.filter((dp) => dp.category === cat);
      const catTotal = catDoms.reduce((s, d) => s + d.total, 0);
      const catRev = catDoms.reduce((s, d) => s + d.reviewed, 0);
      const catApp = catDoms.reduce((s, d) => s + d.approved, 0);
      const catDef = catDoms.reduce((s, d) => s + d.deferred, 0);
      const catPend = catDoms.reduce((s, d) => s + d.pending, 0);
      const catUp = catDoms.reduce((s, d) => s + d.upstreamFeedback, 0);
      const catUpApp = catDoms.reduce(
        (s, d) => s + d.upstreamFeedbackApproved,
        0
      );
      categoryProgress[cat] = {
        category: cat,
        label: CATEGORY_LABELS[cat],
        domains: catDoms.length,
        applicableDomains: catDoms.filter((d) => d.applicable).length,
        total: catTotal,
        reviewed: catRev,
        approved: catApp,
        deferred: catDef,
        pending: catPend,
        upstreamFeedback: catUp,
        upstreamFeedbackApproved: catUpApp,
        progressPct:
          catTotal > 0 ? Math.round((catRev / catTotal) * 100) : 0,
      };
    }

    const upstreamFeedbackCount = DOMAIN_CATEGORIES.reduce(
      (s, c) => s + categoryProgress[c].upstreamFeedback,
      0
    );
    const upstreamFeedbackApproved = DOMAIN_CATEGORIES.reduce(
      (s, c) => s + categoryProgress[c].upstreamFeedbackApproved,
      0
    );

    const impactWarnings = computeImpactWarnings(model);
    const progressPct =
      activeCount > 0 ? Math.round((reviewedCount / activeCount) * 100) : 0;

    return {
      totalDecisions: decisions.length,
      activeDecisions: activeCount,
      reviewedCount: reviewedCount,
      approvedCount: approvedCount,
      implementedCount: implementedCount,
      pendingCount: pendingCount,
      deferredCount: deferredCount,
      investigationCount: investigationCount,
      reapprovalCount: reapprovalCount,
      supersededCount: supersededCount,
      openExpansionRequests: openExpansions,
      totalExpansionRequests: expReqs.length,
      openUncertainties: openUncertainties,
      walkthroughCount: walkthroughs.length,
      raamlCount: raamlAnalyses.length,
      raamlFtaCount: raamlAnalyses.filter((r) => r.analysis_type === "fta")
        .length,
      raamlFmeaCount: raamlAnalyses.filter((r) => r.analysis_type === "fmea")
        .length,
      raamlApprovedCount: raamlAnalyses.filter(
        (r) => r.lifecycle && r.lifecycle.approval_status === "approved"
      ).length,
      upstreamFeedbackCount: upstreamFeedbackCount,
      upstreamFeedbackApproved: upstreamFeedbackApproved,
      impactWarnings: impactWarnings,
      domainProgress: domainProgress,
      categoryProgress: categoryProgress,
      progressPct: progressPct,
    };
  }

  function storageKey(model) {
    const id = (model && model.review && model.review.id) || "AIR";
    const ver = (model && model.review && model.review.version) || "1.0";
    return "air_review_autosave::" + id + "::" + ver;
  }

  function slugify(text) {
    return String(text || "reviewer")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "reviewer";
  }

  function defaultExportFilename(model, reviewer, mode) {
    const ver = (model && model.review && model.review.version) || "1.0";
    if (mode === "frozen" || isFrozen(model)) {
      return "air-review-v" + ver + "-frozen.yaml";
    }
    if (mode === "reviewer" && reviewer && (reviewer.email || reviewer.name)) {
      const base = reviewer.email
        ? reviewer.email.split("@")[0]
        : reviewer.name;
      return "air-review-v" + ver + "-" + slugify(base) + ".yaml";
    }
    return "air-review-v" + ver + ".yaml";
  }

  function targetOutputPath(filename, targetDir) {
    const dir = String(targetDir || DEFAULT_YAML_DIR).replace(/\/+$/, "");
    return dir + "/" + filename;
  }

  function exportYaml(model) {
    if (!AirYaml) {
      throw new Error("AirYaml codec is not loaded.");
    }
    const clone = deepClone(model);
    if (
      clone.review &&
      (clone.review.status === "frozen" || clone.review.status === "approved")
    ) {
      if (!clone.review.integrity) {
        clone.review.integrity = {
          content_sha256: null,
          generator_mode: "single_agent",
        };
      }
      clone.review.integrity.content_sha256 = computeContentSha256(clone);
    } else if (
      clone.review &&
      clone.review.integrity &&
      clone.review.integrity.content_sha256 !== undefined
    ) {
      clone.review.integrity.content_sha256 = null;
    }
    return AirYaml.dump(clone);
  }

  function incrementReviewVersion(version) {
    const str = String(version || "1.0").trim();
    const parts = str.split(".").map((p) => Number.parseInt(p, 10));
    if (parts.length < 2 || parts.some((n) => Number.isNaN(n))) {
      return "1.1";
    }
    if (parts.length === 2) {
      return String(parts[0]) + "." + String(parts[1] + 1);
    }
    return String(parts[0]) + "." + String(parts[1] + 1) + ".0";
  }

  function buildHandoverManifest(model, targetDir) {
    const dir = String(targetDir || DEFAULT_YAML_DIR).replace(/\/+$/, "");
    const ver = (model.review && model.review.version) || "1.0";
    const nextVer = incrementReviewVersion(ver);
    const fname = defaultExportFilename(model, null, "frozen");
    const targetYamlPath = dir + "/" + fname;
    const pending = (
      (model.review_evolution && model.review_evolution.expansion_requests) ||
      []
    ).filter(
      (r) =>
        r.processing &&
        (r.processing.status === "pending" ||
          r.processing.status === "in_progress")
    );
    const sha =
      (model.review &&
        model.review.integrity &&
        model.review.integrity.content_sha256) ||
      computeContentSha256(model);

    let hasRaamlExpansion = false;
    const pendingEntries = pending.map((p) => {
      const reqBody = p.request || {};
      const entry = {
        id: p.id,
        type: p.type,
        kind: p.kind || "expansion",
        priority: p.priority,
        title: reqBody.title || "",
        description: reqBody.description || "",
        target: deepClone(p.target || {}),
        requested_actions: Array.isArray(p.requested_actions)
          ? p.requested_actions.slice()
          : [],
      };
      if (reqBody.drill_down_mode !== undefined &&
          reqBody.drill_down_mode !== null) {
        entry.drill_down_mode = reqBody.drill_down_mode;
      }
      if (reqBody.raaml_request !== undefined &&
          reqBody.raaml_request !== null) {
        entry.raaml_request = deepClone(reqBody.raaml_request);
      }
      if (p.type === "raaml_fta" || p.type === "raaml_fmea") {
        hasRaamlExpansion = true;
        const isFta = p.type === "raaml_fta";
        entry.raaml_format = isFta ? "fta-1.0" : "fmea-1.0";
        const rReq =
          reqBody.raaml_request && typeof reqBody.raaml_request === "object"
            ? reqBody.raaml_request
            : {};
        const subdir =
          typeof rReq.subdir === "string" && rReq.subdir.trim()
            ? rReq.subdir.trim()
            : null;
        const defSub = isFta ? "fta/<topic>" : "fmea/<topic>";
        entry.raaml_target_dir =
          RAAML_YAML_DIR + "/" + (subdir || defSub);
      }
      if (Array.isArray(reqBody.required_coverage) &&
          reqBody.required_coverage.length > 0) {
        entry.required_coverage = reqBody.required_coverage.slice();
      }
      if (Array.isArray(reqBody.expected_outputs) &&
          reqBody.expected_outputs.length > 0) {
        entry.expected_outputs = reqBody.expected_outputs.slice();
      }
      return entry;
    });

    const instructions = [
      "Validate " + targetYamlPath + " with scripts/validate_review.py.",
      "Examine every entry in pending_expansions against the target " +
        "repository in read-only mode without relying on chat history.",
      "Keep every existing decision ID and human_decision intact; " +
        "supersede an ID with superseded_by only if its underlying " +
        "meaning changes materially.",
      "For drill_down_code requests, add code_walkthroughs (AIR-CW-*) " +
        "linked via expansion_request_id with the requested " +
        "drill_down_mode.",
    ];
    if (hasRaamlExpansion) {
      instructions.push(
        "For raaml_fta and raaml_fmea requests, use the raaml skill (based " +
          "on OMG RAAML 1.1) to write closed fta-1.0 and fmea-1.0 YAML files " +
          "in clear directories in docs/70-validation/raaml/ (for example " +
          "fta/<event>/ or fmea/<component>/) and ensure " +
          "docs/70-validation/raaml/index.md exists.",
        "Validate every RAAML YAML file and any TransferIn or TransferOut " +
          "subtrees with raaml validate or tools/air/raaml_integration.py " +
          "validate --repo <target> without adding custom keys to the " +
          "closed RAAML YAML.",
        "Record each analysis in raaml_analyses[] (AIR-RAAML-*) with " +
          "add_raaml_analyses linked via expansion_request_id, attach " +
          "diagram traceability in element_links[], and run evolve_review.py " +
          "regenerate with --repo <target>."
      );
    }
    instructions.push(
      "Regenerate to v" +
        nextVer +
        " with tools/air/evolve_review.py regenerate to record the " +
        "change_report and validate transitions with --previous.",
      "Regenerate the disposable offline HTML app in build/air/ with " +
        "tools/air/generate_app.py for continued human review."
    );

    return {
      handover_type: "air_review_evolution",
      review_id: model.review.id,
      review_version: ver,
      suggested_next_version: nextVer,
      schema_version: model.schema_version,
      skill_version: model.skill_version,
      project_name: (model.project && model.project.name) || "",
      repository_path: (model.project && model.project.repository_path) || "",
      commit_ref: (model.project && model.project.commit_ref) || "",
      status: model.review.status,
      frozen_at:
        (model.review_evolution && model.review_evolution.frozen_at) || null,
      content_sha256: sha,
      target_yaml_path: targetYamlPath,
      pending_expansion_ids: pending.map((p) => p.id),
      pending_expansions: pendingEntries,
      regeneration_instructions: instructions,
    };
  }

  return {
    DEFAULT_YAML_DIR: DEFAULT_YAML_DIR,
    RAAML_YAML_DIR: RAAML_YAML_DIR,
    RAAML_FAILURE_MODES: RAAML_FAILURE_MODES,
    DOMAIN_CATEGORIES: DOMAIN_CATEGORIES,
    CATEGORY_LABELS: CATEGORY_LABELS,
    getDomainCategory: getDomainCategory,
    getDecisionScope: getDecisionScope,
    sha256Hex: sha256Hex,
    canonicalJson: canonicalJson,
    computeContentSha256: computeContentSha256,
    normalizeActor: normalizeActor,
    isValidActor: isValidActor,
    resolveInitialReviewer: resolveInitialReviewer,
    isFrozen: isFrozen,
    getEffectiveSelection: getEffectiveSelection,
    updateDecision: updateDecision,
    unapproveDecision: unapproveDecision,
    resetDecisionToDefault: resetDecisionToDefault,
    addDecisionComment: addDecisionComment,
    removeDecisionComment: removeDecisionComment,
    approveWalkthrough: approveWalkthrough,
    unapproveWalkthrough: unapproveWalkthrough,
    resetWalkthroughToDefault: resetWalkthroughToDefault,
    addWalkthroughComment: addWalkthroughComment,
    removeWalkthroughComment: removeWalkthroughComment,
    approveAnnotation: approveAnnotation,
    unapproveAnnotation: unapproveAnnotation,
    resetAnnotationToDefault: resetAnnotationToDefault,
    addAnnotationComment: addAnnotationComment,
    removeAnnotationComment: removeAnnotationComment,
    approveRaamlAnalysis: approveRaamlAnalysis,
    unapproveRaamlAnalysis: unapproveRaamlAnalysis,
    resetRaamlToDefault: resetRaamlToDefault,
    addRaamlComment: addRaamlComment,
    removeRaamlComment: removeRaamlComment,
    hasReviewerApproval: hasReviewerApproval,
    countReviewerContributions: countReviewerContributions,
    clearReviewerApprovalsAndComments: clearReviewerApprovalsAndComments,
    standaloneHtmlPathForRaamlYaml: standaloneHtmlPathForRaamlYaml,
    getLinkedRaamlForDecision: getLinkedRaamlForDecision,
    getLinkedRaamlForWalkthrough: getLinkedRaamlForWalkthrough,
    getLinkedRaamlForRaaml: getLinkedRaamlForRaaml,
    updateKnowledgeCheckResponse: updateKnowledgeCheckResponse,
    createExpansionRequest: createExpansionRequest,
    createDrillDownRequest: createDrillDownRequest,
    createRaamlFtaRequest: createRaamlFtaRequest,
    createRaamlFmeaRequest: createRaamlFmeaRequest,
    freezeReview: freezeReview,
    unfreezeReview: unfreezeReview,
    computeImpactWarnings: computeImpactWarnings,
    computeDashboardMetrics: computeDashboardMetrics,
    storageKey: storageKey,
    defaultExportFilename: defaultExportFilename,
    targetOutputPath: targetOutputPath,
    exportYaml: exportYaml,
    buildHandoverManifest: buildHandoverManifest,
  };
});
