/**
 * @file     app.js
 * @brief    Vanilla JavaScript UI controller for the offline AIR review app
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

// need:: COMP_APP_0001
// need:: ARC_APP_0001

(function () {
  "use strict";

  const AirYaml = window.AirYaml;
  const AirMermaid = window.AirMermaid;
  const AirState = window.AirState;
  const BOOT = window.AIR_BOOTSTRAP || {};
  const FILE_PICKER_ID = "air-review-yaml";
  const HANDLE_DB_NAME = "air_review_handles";
  const HANDLE_STORE_NAME = "file_handles";

  const ui = {
    model: null,
    reviewer: { name: "", email: "" },
    targetYamlDir: BOOT.targetYamlDir || AirState.DEFAULT_YAML_DIR,
    sourceFilename: BOOT.sourceFilename || "",
    view: "dashboard",
    selectedDecisionId: null,
    selectedWalkthroughId: null,
    selectedRaamlId: null,
    raamlFilter: "all",
    categoryFilter: "all",
    searchQuery: "",
    dirty: false,
    saving: false,
    lastAutosaveAt: null,
    lastSavedTarget: "",
    pendingDraft: null,
    fileHandle: null,
  };

  function hasServerSave() {
    const loc = window.location;
    const proto = loc && typeof loc.protocol === "string" ? loc.protocol : "";
    return Boolean(
      BOOT.saveEndpoint &&
        typeof window.fetch === "function" &&
        (proto === "http:" || proto === "https:")
    );
  }

  function fileHandleKey(model) {
    const id = (model && model.review && model.review.id) || "AIR";
    const ver = (model && model.review && model.review.version) || "1.0";
    return "air_file_handle::" + id + "::" + ver;
  }

  function openHandleDb() {
    return new Promise(function (resolve) {
      const idb = window.indexedDB;
      if (!idb || typeof idb.open !== "function") {
        resolve(null);
        return;
      }
      try {
        const req = idb.open(HANDLE_DB_NAME, 1);
        req.onupgradeneeded = function () {
          const db = req.result;
          if (db && !db.objectStoreNames.contains(HANDLE_STORE_NAME)) {
            db.createObjectStore(HANDLE_STORE_NAME);
          }
        };
        req.onsuccess = function () {
          resolve(req.result || null);
        };
        req.onerror = function () {
          resolve(null);
        };
        req.onblocked = function () {
          resolve(null);
        };
      } catch (_err) {
        resolve(null);
      }
    });
  }

  async function persistFileHandle(handle) {
    if (!ui.model || !handle) {
      return false;
    }
    const db = await openHandleDb();
    if (!db) {
      return false;
    }
    const key = fileHandleKey(ui.model);
    return new Promise(function (resolve) {
      try {
        const tx = db.transaction(HANDLE_STORE_NAME, "readwrite");
        const store = tx.objectStore(HANDLE_STORE_NAME);
        store.put(handle, key);
        tx.oncomplete = function () {
          try {
            db.close();
          } catch (_err) {
            // Ignore close errors.
          }
          resolve(true);
        };
        tx.onerror = function () {
          try {
            db.close();
          } catch (_err) {
            // Ignore close errors.
          }
          resolve(false);
        };
        tx.onabort = function () {
          try {
            db.close();
          } catch (_err) {
            // Ignore close errors.
          }
          resolve(false);
        };
      } catch (_err) {
        try {
          db.close();
        } catch (_e2) {
          // Ignore close errors.
        }
        resolve(false);
      }
    });
  }

  async function restoreFileHandle(model) {
    if (!model) {
      return null;
    }
    const db = await openHandleDb();
    if (!db) {
      return null;
    }
    const key = fileHandleKey(model);
    return new Promise(function (resolve) {
      try {
        const tx = db.transaction(HANDLE_STORE_NAME, "readonly");
        const store = tx.objectStore(HANDLE_STORE_NAME);
        const req = store.get(key);
        req.onsuccess = function () {
          const val = req.result || null;
          try {
            db.close();
          } catch (_err) {
            // Ignore close errors.
          }
          resolve(val);
        };
        req.onerror = function () {
          try {
            db.close();
          } catch (_err) {
            // Ignore close errors.
          }
          resolve(null);
        };
      } catch (_err) {
        try {
          db.close();
        } catch (_e2) {
          // Ignore close errors.
        }
        resolve(null);
      }
    });
  }

  function restoreHandleForCurrentModel() {
    if (!ui.model || ui.fileHandle || hasServerSave()) {
      return;
    }
    const expectedKey = fileHandleKey(ui.model);
    restoreFileHandle(ui.model).then(function (handle) {
      if (
        handle &&
        !ui.fileHandle &&
        ui.model &&
        fileHandleKey(ui.model) === expectedKey
      ) {
        ui.fileHandle = handle;
        if (handle.name) {
          ui.sourceFilename = handle.name;
        }
        updateTopbar();
      }
    });
  }

  function resolveDirectSaveFilename(mode) {
    if (mode === "frozen" || (!mode && AirState.isFrozen(ui.model))) {
      return AirState.defaultExportFilename(ui.model, ui.reviewer, "frozen");
    }
    if (mode === "reviewer") {
      return AirState.defaultExportFilename(ui.model, ui.reviewer, "reviewer");
    }
    if (!hasServerSave() && ui.fileHandle && ui.fileHandle.name) {
      return ui.fileHandle.name;
    }
    if (ui.sourceFilename) {
      return ui.sourceFilename;
    }
    return AirState.defaultExportFilename(ui.model, ui.reviewer, "default");
  }

  function buildSavePickerOptions(suggestedName) {
    const opts = {
      id: FILE_PICKER_ID,
      suggestedName: suggestedName,
      types: [
        {
          description: "AIR Review YAML",
          accept: { "text/yaml": [".yaml", ".yml"] },
        },
      ],
    };
    if (ui.fileHandle) {
      opts.startIn = ui.fileHandle;
    }
    return opts;
  }

  function buildOpenPickerOptions() {
    const opts = {
      id: FILE_PICKER_ID,
      multiple: false,
      types: [
        {
          description: "AIR Review YAML",
          accept: { "text/yaml": [".yaml", ".yml"] },
        },
      ],
    };
    if (ui.fileHandle) {
      opts.startIn = ui.fileHandle;
    }
    return opts;
  }

  async function ensureWritePermission(handle) {
    if (!handle) {
      return false;
    }
    if (typeof handle.queryPermission === "function") {
      const opts = { mode: "readwrite" };
      let state = await handle.queryPermission(opts);
      if (state === "granted") {
        return true;
      }
      if (typeof handle.requestPermission === "function") {
        state = await handle.requestPermission(opts);
        return state === "granted";
      }
      return false;
    }
    return true;
  }

  function markSaved(targetLabel, toastMsg) {
    ui.lastAutosaveAt = new Date().toISOString();
    ui.lastSavedTarget = targetLabel || "";
    ui.dirty = false;
    updateTopbar();
    if (toastMsg) {
      showToast(toastMsg);
    }
  }

  async function writeYamlToHandle(handle, yamlText) {
    const allowed = await ensureWritePermission(handle);
    if (!allowed) {
      throw new Error("Write permission denied for selected file.");
    }
    const writable = await handle.createWritable();
    await writable.write(yamlText);
    await writable.close();
    ui.fileHandle = handle;
    if (handle.name) {
      ui.sourceFilename = handle.name;
    }
    await persistFileHandle(handle);
    const label = handle.name || "selected file";
    markSaved(label, "Saved " + label);
  }

  async function saveViaServer(filename, yamlText) {
    const headers = { "Content-Type": "application/json;charset=utf-8" };
    if (BOOT.saveToken) {
      headers["X-AIR-Token"] = BOOT.saveToken;
    }
    const resp = await window.fetch(BOOT.saveEndpoint, {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ filename: filename, yaml: yamlText }),
    });
    let data = null;
    try {
      data = await resp.json();
    } catch (_err) {
      data = null;
    }
    if (!resp.ok || (data && data.ok === false)) {
      const msg =
        (data && data.error) || "HTTP save failed (" + resp.status + ").";
      throw new Error(msg);
    }
    const savedName = (data && data.filename) || filename;
    const savedPath =
      (data && data.path) ||
      AirState.targetOutputPath(savedName, ui.targetYamlDir);
    ui.fileHandle = null;
    ui.sourceFilename = savedName;
    markSaved(savedPath, "Saved " + savedPath);
  }

  async function saveCurrentReview() {
    if (!ui.model || ui.saving) {
      return;
    }
    ui.saving = true;
    try {
      const yamlText = AirState.exportYaml(ui.model);
      if (hasServerSave()) {
        const fname = resolveDirectSaveFilename();
        try {
          await saveViaServer(fname, yamlText);
        } catch (err) {
          showToast("Save failed: " + err.message);
        }
        return;
      }
      if (ui.fileHandle) {
        try {
          await writeYamlToHandle(ui.fileHandle, yamlText);
        } catch (err) {
          if (err && err.name !== "AbortError") {
            showToast("Save failed: " + err.message);
          }
        }
        return;
      }
      if (typeof window.showSaveFilePicker === "function") {
        const fname = resolveDirectSaveFilename();
        try {
          const handle = await window.showSaveFilePicker(
            buildSavePickerOptions(fname)
          );
          await writeYamlToHandle(handle, yamlText);
        } catch (err) {
          if (err && err.name !== "AbortError") {
            showToast("Save failed: " + err.message);
          }
        }
        return;
      }
      openExportModal();
    } finally {
      ui.saving = false;
    }
  }

  function $(id) {
    return document.getElementById(id);
  }

  function esc(str) {
    return String(str === null || str === undefined ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.hidden = false;
    window.clearTimeout(showToast._timer);
    showToast._timer = window.setTimeout(function () {
      el.hidden = true;
    }, 3200);
  }

  function isCurrentReviewerActor(actor) {
    if (!AirState.isValidActor(ui.reviewer) || !actor) {
      return false;
    }
    const curEmail = String(ui.reviewer.email || "").trim().toLowerCase();
    const otherEmail =
      typeof actor.email === "string" ? actor.email.trim().toLowerCase() : "";
    return Boolean(curEmail && otherEmail && curEmail === otherEmail);
  }

  function statusPillClass(status) {
    if (
      status === "approved" ||
      status === "reviewed" ||
      status === "resolved"
    ) {
      return "pill-success";
    }
    if (
      status === "frozen" ||
      status === "needs_investigation" ||
      status === "needs_reapproval" ||
      status === "expansion_requested" ||
      status === "deferred"
    ) {
      return "pill-warn";
    }
    if (status === "rejected" || status === "failed" || status === "critical") {
      return "pill-danger";
    }
    if (status === "verified" || status === "documented") {
      return "pill-info";
    }
    return "pill-muted";
  }

  function decisionMap(model) {
    const out = {};
    const list =
      model && Array.isArray(model.decisions) ? model.decisions : [];
    for (const dec of list) {
      if (dec && typeof dec.id === "string") {
        out[dec.id] = dec;
      }
    }
    return out;
  }

  function isApprovedDecision(decision) {
    return Boolean(
      decision &&
        decision.lifecycle &&
        decision.lifecycle.approval_status === "approved"
    );
  }

  function decisionHref(id) {
    return "#decision/" + encodeURIComponent(id);
  }

  function warningBoxClass(decision) {
    return isApprovedDecision(decision)
      ? "warning-box warning-box-approved"
      : "warning-box";
  }

  function escapeRegExp(text) {
    return String(text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function renderDecisionRef(id, variant, decisions) {
    const key = String(id);
    const decision = decisions ? decisions[key] : null;
    if (!decision) {
      if (variant === "chip") {
        return '<span class="pill">' + esc(key) + "</span>";
      }
      return esc(key);
    }
    const classes = variant === "chip" ? ["chip-btn"] : ["decision-ref"];
    if (isApprovedDecision(decision)) {
      classes.push("decision-ref-approved");
    }
    return (
      '<a class="' +
      classes.join(" ") +
      '" href="' +
      esc(decisionHref(key)) +
      '" data-air-link-kind="decision" data-air-target-id="' +
      esc(key) +
      '">' +
      esc(key) +
      "</a>"
    );
  }

  function renderDecisionText(text, decisions) {
    const raw = String(text == null ? "" : text);
    const ids = decisions ? Object.keys(decisions) : [];
    if (ids.length === 0) {
      return esc(raw);
    }
    ids.sort(function (a, b) {
      return b.length - a.length || a.localeCompare(b);
    });
    const re = new RegExp(ids.map(escapeRegExp).join("|"), "g");
    const out = [];
    const boundary = /^[A-Za-z0-9_-]$/;
    let cursor = 0;
    let match;
    while ((match = re.exec(raw)) !== null) {
      const start = match.index;
      const end = start + match[0].length;
      const before = start > 0 ? raw.charAt(start - 1) : "";
      const after = end < raw.length ? raw.charAt(end) : "";
      const valid =
        (before === "" || !boundary.test(before)) &&
        (after === "" || !boundary.test(after));
      out.push(esc(raw.slice(cursor, start)));
      if (valid) {
        out.push(renderDecisionRef(match[0], "inline", decisions));
      } else {
        out.push(esc(match[0]));
      }
      cursor = end;
    }
    out.push(esc(raw.slice(cursor)));
    return out.join("");
  }

  function saveToLocalStorage() {
    if (!ui.model) {
      return;
    }
    try {
      const key = AirState.storageKey(ui.model);
      const payload = {
        savedAt: new Date().toISOString(),
        reviewer: ui.reviewer,
        yaml: AirState.exportYaml(ui.model),
      };
      window.localStorage.setItem(key, JSON.stringify(payload));
      ui.lastAutosaveAt = payload.savedAt;
      ui.dirty = true;
      updateTopbar();
    } catch (_err) {
      // Ignore storage quota errors in restricted private browsing modes.
    }
  }

  function checkAutosavedDraft() {
    if (!ui.model) {
      return;
    }
    try {
      const raw = window.localStorage.getItem(AirState.storageKey(ui.model));
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw);
      if (parsed && parsed.yaml) {
        ui.pendingDraft = parsed;
        $("recovery-msg").textContent =
          "Autosaved browser draft found (" +
          parsed.savedAt +
          "). Restore it or discard to use the bundled YAML.";
        $("recovery-banner").hidden = false;
      }
    } catch (_err) {
      ui.pendingDraft = null;
    }
  }

  function updateTopbar() {
    if (!ui.model) {
      return;
    }
    const proj = ui.model.project || {};
    const rev = ui.model.review || {};
    $("project-title").textContent =
      (proj.name || "Project") + " — AIR Review";
    $("review-meta").textContent =
      rev.id +
      " | v" +
      rev.version +
      " | status: " +
      rev.status +
      " | YAML target: " +
      ui.targetYamlDir +
      "/";

    const valid = AirState.isValidActor(ui.reviewer);
    const pill = $("reviewer-valid");
    pill.textContent = valid ? "Ready" : "Set name + email";
    pill.className = "pill " + (valid ? "pill-success" : "pill-warn");

    const saveEl = $("autosave-status");
    if (ui.lastAutosaveAt) {
      const prefix = ui.dirty
        ? "Autosaved (export pending) "
        : ui.lastSavedTarget
          ? "Saved " + ui.lastSavedTarget + " "
          : "Exported ";
      saveEl.textContent = prefix + ui.lastAutosaveAt.slice(11, 19) + "Z";
    } else if (hasServerSave()) {
      saveEl.textContent = "Direct save: " + ui.targetYamlDir + "/";
    } else if (ui.fileHandle && ui.fileHandle.name) {
      saveEl.textContent = "Linked: " + ui.fileHandle.name;
    } else {
      saveEl.textContent = "Loaded v" + rev.version;
    }

    const saveBtn = $("btn-save");
    if (saveBtn) {
      if (hasServerSave()) {
        saveBtn.title =
          "Save directly to " +
          AirState.targetOutputPath(
            resolveDirectSaveFilename(),
            ui.targetYamlDir
          ) +
          " (Ctrl+S)";
      } else if (ui.fileHandle && ui.fileHandle.name) {
        saveBtn.title =
          "Save directly to " + ui.fileHandle.name + " (Ctrl+S)";
      } else {
        saveBtn.title = "Save YAML directly (Ctrl+S)";
      }
    }

    const clearBtn = $("btn-clear-my-review");
    if (clearBtn) {
      clearBtn.disabled =
        !ui.model || AirState.isFrozen(ui.model) || !valid;
    }

    $("freeze-banner").hidden = !AirState.isFrozen(ui.model);
  }

  function categoryPillClass(cat) {
    if (cat === "project_scaffolding") {
      return "pill-warn";
    }
    if (cat === "project_integration") {
      return "pill-success";
    }
    return "pill-info";
  }

  function categoryHeadingClass(cat) {
    if (cat === "project_scaffolding") {
      return "category-heading scaffolding";
    }
    if (cat === "project_integration") {
      return "category-heading integration";
    }
    return "category-heading";
  }

  function renderSidebar() {
    if (!ui.model) {
      return;
    }
    const metrics = AirState.computeDashboardMetrics(ui.model);
    $("nav-progress-pill").textContent = metrics.progressPct + "%";
    $("nav-cw-pill").textContent = String(metrics.walkthroughCount);
    if ($("nav-raaml-pill")) {
      $("nav-raaml-pill").textContent = String(metrics.raamlCount);
    }
    $("nav-exp-pill").textContent = String(metrics.openExpansionRequests);
    $("nav-unc-pill").textContent = String(metrics.openUncertainties);
    $("nav-ver-pill").textContent = String(
      (ui.model.version_history || []).length
    );

    document.querySelectorAll(".nav-item").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.view === ui.view);
    });
    document.querySelectorAll("[data-cat-filter]").forEach(function (btn) {
      const isActive = btn.dataset.catFilter === ui.categoryFilter;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", String(isActive));
    });

    const q = ui.searchQuery.trim().toLowerCase();
    const tree = $("domain-tree");
    const html = [];

    const catsToShow =
      ui.categoryFilter === "all"
        ? AirState.DOMAIN_CATEGORIES
        : [ui.categoryFilter];

    for (const cat of catsToShow) {
      const catDomains = (ui.model.domains || []).filter(
        (d) => AirState.getDomainCategory(d) === cat
      );
      const matchedDomains = [];
      for (const dom of catDomains) {
        const domDecs = (ui.model.decisions || []).filter(
          (d) => d.domain === dom.id
        );
        const filtered = q
          ? domDecs.filter(function (d) {
              const evPaths = (d.evidence || []).map((e) => e.path).join(" ");
              const hay = (
                d.id +
                " " +
                d.title +
                " " +
                d.question +
                " " +
                dom.title +
                " " +
                evPaths
              ).toLowerCase();
              return hay.includes(q);
            })
          : domDecs;

        if (
          q &&
          filtered.length === 0 &&
          !dom.title.toLowerCase().includes(q)
        ) {
          continue;
        }
        matchedDomains.push({ dom: dom, filtered: filtered });
      }

      if (matchedDomains.length === 0 && ui.categoryFilter === "all") {
        continue;
      }
      const catLabel = AirState.CATEGORY_LABELS[cat] || cat;
      const headCls = categoryHeadingClass(cat);
      html.push('<div class="' + headCls + '">' + esc(catLabel) + "</div>");
      if (matchedDomains.length === 0) {
        html.push(
          '<p class="muted" style="font-size:12px">' +
            (q
              ? "No matching domains in this category."
              : "No domains in this category.") +
            "</p>"
        );
        continue;
      }

      for (const item of matchedDomains) {
        const dom = item.dom;
        const filtered = item.filtered;

        html.push('<div class="domain-group">');
        html.push(
          '<div class="domain-title' +
            (dom.applicable ? "" : " inactive") +
            '"><span>' +
            esc(dom.title) +
            "</span><span>" +
            (dom.applicable ? filtered.length : "N/A") +
            "</span></div>"
        );

        if (dom.applicable) {
          for (const sec of dom.sections || []) {
            const secDecs = filtered.filter((d) => d.section === sec.id);
            if (secDecs.length === 0) {
              continue;
            }
            html.push(
              '<div class="section-label">' + esc(sec.title) + "</div>"
            );
            for (const dec of secDecs) {
              const active =
                ui.view === "decision" && ui.selectedDecisionId === dec.id;
              const st = dec.lifecycle.approval_status;
              const revSt = dec.lifecycle.review_status;
              const label =
                revSt === "needs_investigation"
                  ? "investigate"
                  : revSt === "needs_reapproval"
                    ? "reapprove"
                    : st;
              const scope = AirState.getDecisionScope(dec);
              const upTag = scope.isUpstreamFeedbackOnly
                ? ' <span class="pill pill-warn">upstream</span>'
                : "";
              html.push(
                '<button class="decision-link' +
                  (active ? " active" : "") +
                  '" data-decision-id="' +
                  esc(dec.id) +
                  '" type="button">' +
                  "<span><strong>" +
                  esc(dec.id) +
                  "</strong> " +
                  esc(dec.title) +
                  upTag +
                  '</span><span class="pill ' +
                  statusPillClass(
                    revSt === "needs_investigation" ||
                      revSt === "needs_reapproval"
                      ? revSt
                      : st
                  ) +
                  '">' +
                  esc(label) +
                  "</span></button>"
              );
            }
          }
        }
        html.push("</div>");
      }
    }

    tree.innerHTML = html.join("");
    tree.querySelectorAll("[data-decision-id]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        ui.view = "decision";
        ui.selectedDecisionId = btn.dataset.decisionId;
        renderAll();
      });
    });
  }

  function renderRaamlChipButtons(items) {
    return (items || [])
      .map(function (item) {
        const typeTag = String(item.analysis_type || "").toUpperCase();
        const via =
          Array.isArray(item.viaElementIds) && item.viaElementIds.length > 0
            ? " (via elements: " + item.viaElementIds.join(", ") + ")"
            : "";
        return (
          '<button class="chip-btn" data-jump-raaml="' +
          esc(item.id) +
          '" title="' +
          esc(item.yaml_path + via) +
          '" type="button">' +
          esc(item.id) +
          " (" +
          esc(typeTag) +
          ") — " +
          esc(item.title) +
          "</button>"
        );
      })
      .join(" ");
  }

  function syncRaamlEmbedStyles() {
    const styleEl = $("air-raaml-styles");
    if (!styleEl) {
      return;
    }
    const rendered = (BOOT && BOOT.raamlAnalyses) || {};
    const seen = new Set();
    const chunks = [];
    for (const key of Object.keys(rendered)) {
      const entry = rendered[key];
      const css =
        entry && typeof entry.embedded_style === "string"
          ? entry.embedded_style.trim()
          : "";
      if (css && !seen.has(css)) {
        seen.add(css);
        chunks.push(css);
      }
    }
    styleEl.textContent = chunks.join("\n");
  }

  function focusRaamlCard(raamlId) {
    const list = (ui.model && ui.model.raaml_analyses) || [];
    const target = list.find((r) => r.id === raamlId);
    if (!target) {
      showToast("Unknown RAAML analysis: " + raamlId);
      return false;
    }
    ui.view = "raaml";
    ui.selectedRaamlId = target.id;
    if (ui.raamlFilter !== "all" && ui.raamlFilter !== target.analysis_type) {
      ui.raamlFilter = "all";
    }
    renderAll();
    const card = $("raaml-card-" + target.id);
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    return true;
  }

  function focusWalkthroughCard(walkthroughId) {
    const list = (ui.model && ui.model.code_walkthroughs) || [];
    const target = list.find((cw) => cw.id === walkthroughId);
    if (!target) {
      showToast("Unknown code walkthrough: " + walkthroughId);
      return false;
    }
    ui.view = "walkthroughs";
    ui.selectedWalkthroughId = target.id;
    renderAll();
    const card = $("walkthrough-card-" + target.id);
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    return true;
  }

  function focusDecisionCard(decisionId) {
    const list = (ui.model && ui.model.decisions) || [];
    const target = list.find((d) => d.id === decisionId);
    if (!target) {
      showToast("Unknown decision: " + decisionId);
      return false;
    }
    ui.view = "decision";
    ui.selectedDecisionId = target.id;
    renderAll();
    return true;
  }

  function renderMermaidBox(source, id) {
    const src = source || "";
    const boxId = id || "diag";
    const svg = AirMermaid.renderSvgSync(src);
    return (
      '<div class="mermaid-render" data-mermaid-id="' +
      esc(boxId) +
      '" data-mermaid-src="' +
      esc(encodeURIComponent(src)) +
      '">' +
      svg +
      "</div>"
    );
  }

  function renderDiagramCard(diag) {
    return (
      '<div class="diagram-box">' +
      '<div class="card-header"><strong>' +
      esc(diag.title) +
      '</strong><span class="pill pill-info">' +
      esc(diag.type || "diagram") +
      "</span></div>" +
      (diag.description
        ? '<p class="muted">' + esc(diag.description) + "</p>"
        : "") +
      renderMermaidBox(diag.mermaid, diag.id) +
      "<details><summary>View Mermaid source</summary><pre>" +
      esc(diag.mermaid) +
      "</pre></details>" +
      "</div>"
    );
  }

  function renderEvidenceItem(ev, ctx) {
    const frozen = AirState.isFrozen(ui.model);
    const payload = encodeURIComponent(
      JSON.stringify({
        path: ev.path,
        symbol: ev.symbol || "",
        component_kind: ev.component_kind || "",
        lines: ev.lines || "",
        domain: ctx.domain || null,
        section: ctx.section || null,
        question_id: ctx.question_id || null,
      })
    );
    return (
      '<div class="evidence-item"><div>' +
      "<code>" +
      esc(ev.path) +
      (ev.lines ? ":" + esc(ev.lines) : "") +
      "</code> " +
      (ev.symbol ? '<span class="pill">' + esc(ev.symbol) + "</span> " : "") +
      (ev.component_kind
        ? '<span class="pill pill-muted">' + esc(ev.component_kind) + "</span> "
        : "") +
      '<span class="pill pill-info">' +
      esc(ev.kind) +
      "</span>" +
      (ev.content_sha256
        ? ' <span class="pill pill-muted">sha256:' +
          esc(ev.content_sha256.slice(0, 10)) +
          "</span>"
        : "") +
      "<div>" +
      esc(ev.summary) +
      "</div></div>" +
      '<div class="inline-list">' +
      '<button class="btn btn-small btn-secondary" ' +
      'data-drilldown-ev="' +
      payload +
      '" type="button"' +
      (frozen ? " disabled" : "") +
      ">Drill Down Code</button>" +
      '<button class="btn btn-small btn-secondary" ' +
      'data-raaml-fmea-ev="' +
      payload +
      '" type="button"' +
      (frozen ? " disabled" : "") +
      ">Request FMEA</button></div></div>"
    );
  }

  function renderDashboard() {
    const m = AirState.computeDashboardMetrics(ui.model);
    const proj = ui.model.project || {};
    const decisions = decisionMap(ui.model);
    const out = [];

    out.push(
      '<div class="callout-path">' +
        "<strong>Canonical YAML storage:</strong> Save exported YAML files " +
        "into <code>" +
        esc(ui.targetYamlDir) +
        "/</code>. This HTML app in <code>build/air/</code> is disposable " +
        "and works 100% offline.</div>"
    );

    out.push('<div class="grid-metrics">');
    const cards = [
      ["Reviewed", m.reviewedCount + " / " + m.activeDecisions],
      ["Approved", m.approvedCount + " / " + m.activeDecisions],
      ["Implemented", String(m.implementedCount)],
      ["Pending", String(m.pendingCount)],
      ["Deferred", String(m.deferredCount)],
      ["Needs Investigation", String(m.investigationCount)],
      ["Open Expansions", String(m.openExpansionRequests)],
      ["Open Uncertainties", String(m.openUncertainties)],
    ];
    for (const [label, val] of cards) {
      out.push(
        '<div class="metric-card"><div class="metric-label">' +
          esc(label) +
          '</div><div class="metric-value">' +
          esc(val) +
          "</div></div>"
      );
    }
    out.push("</div>");

    if (m.impactWarnings.length > 0) {
      out.push(
        '<div class="card"><h3>Decision Impact &amp; Conflict Warnings</h3>'
      );
      for (const w of m.impactWarnings) {
        const targetDecision = decisions[w.targetId];
        const inspectClasses = ["chip-btn"];
        if (isApprovedDecision(targetDecision)) {
          inspectClasses.push("decision-ref-approved");
        }
        const inspectHtml = targetDecision
          ? '<a class="' +
            inspectClasses.join(" ") +
            '" href="' +
            esc(decisionHref(w.targetId)) +
            '" data-air-link-kind="decision" data-air-target-id="' +
            esc(w.targetId) +
            '">Inspect ' +
            esc(w.targetId) +
            "</a>"
          : '<span class="pill">Inspect ' + esc(w.targetId) + "</span>";
        out.push(
          '<div class="' +
            warningBoxClass(targetDecision) +
            '"><strong>' +
            renderDecisionRef(w.sourceId, "inline", decisions) +
            " &rarr; " +
            renderDecisionRef(w.targetId, "inline", decisions) +
            ":</strong> " +
            renderDecisionText(w.reason, decisions) +
            " " +
            inspectHtml +
            "</div>"
        );
      }
      out.push("</div>");
    }

    out.push(
      '<div class="card"><div class="card-header"><h2>' +
        esc(proj.name || "Project Overview") +
        '</h2><span class="pill pill-info">' +
        esc(proj.type || "software") +
        "</span></div>" +
        "<p>" +
        esc(proj.description || "") +
        "</p>" +
        (proj.summary ? "<p>" + esc(proj.summary) + "</p>" : "") +
        '<div class="inline-list">' +
        (proj.languages || [])
          .map((l) => '<span class="pill">' + esc(l) + "</span>")
          .join("") +
        (proj.commit_ref
          ? '<span class="pill pill-muted">commit: ' +
            esc(proj.commit_ref) +
            "</span>"
          : "") +
        "</div>"
    );
    for (const diag of proj.diagrams || []) {
      out.push(renderDiagramCard(diag));
    }
    out.push("</div>");

    out.push('<div class="card"><h3>Review Category Separation</h3>');
    out.push('<div class="grid-three">');
    for (const cat of AirState.DOMAIN_CATEGORIES) {
      const cp = m.categoryProgress[cat];
      const pillCls = categoryPillClass(cat);
      out.push(
        '<div class="option-card"><div class="card-header"><strong>' +
          esc(cp.label) +
          '</strong><span class="pill ' +
          pillCls +
          '">' +
          esc(cp.applicableDomains) +
          " domains</span></div>" +
          '<p class="muted">Reviewed ' +
          cp.reviewed +
          "/" +
          cp.total +
          " | Approved " +
          cp.approved +
          "/" +
          cp.total +
          " | Pending " +
          cp.pending +
          (cp.upstreamFeedback > 0
            ? " | Upstream feedback " +
              cp.upstreamFeedbackApproved +
              "/" +
              cp.upstreamFeedback
            : "") +
          "</p>" +
          '<div class="progress-bar"><div class="progress-fill" ' +
          'style="width:' +
          cp.progressPct +
          '%"></div></div></div>'
      );
    }
    out.push("</div></div>");

    out.push('<div class="card"><h3>Domain Coverage</h3>');
    for (const cat of AirState.DOMAIN_CATEGORIES) {
      const catList = m.domainProgress.filter((dp) => dp.category === cat);
      if (catList.length === 0) {
        continue;
      }
      out.push("<h4>" + esc(AirState.CATEGORY_LABELS[cat]) + "</h4>");
      for (const dp of catList) {
        const pct =
          dp.total > 0 ? Math.round((dp.approved / dp.total) * 100) : 0;
        out.push(
          '<div style="margin-bottom:10px">' +
            '<div class="card-header" style="margin-bottom:2px">' +
            "<strong>" +
            esc(dp.title) +
            "</strong>" +
            '<span class="muted">' +
            (dp.applicable
              ? "Reviewed " +
                dp.reviewed +
                "/" +
                dp.total +
                " | Approved " +
                dp.approved +
                "/" +
                dp.total
              : "Not applicable") +
            "</span></div>" +
            (dp.applicable
              ? '<div class="progress-bar"><div class="progress-fill" ' +
                'style="width:' +
                pct +
                '%"></div></div>'
              : "") +
            "</div>"
        );
      }
    }
    out.push("</div>");

    return out.join("");
  }

  function renderComparison(comp) {
    if (!comp) {
      return "";
    }
    const cols = [
      ["existing", "Existing Architecture", comp.existing],
      ["recommended", "Recommended Architecture", comp.recommended],
      ["alternative", "Alternative Architecture", comp.alternative],
    ].filter((entry) => Boolean(entry[2]));

    if (cols.length === 0) {
      return "";
    }
    const html = [
      '<div class="card"><h3>Architecture Comparison Mode</h3>' +
        '<div class="grid-three">',
    ];
    for (const [key, title, prof] of cols) {
      html.push('<div class="option-card"><h4>' + esc(title) + "</h4>");
      html.push("<p>" + esc(prof.summary) + "</p>");
      if (prof.diagram_mermaid) {
        html.push(
          '<div class="diagram-box">' +
            renderMermaidBox(prof.diagram_mermaid, "comparison-" + key) +
            "</div>"
        );
      }
      if (prof.data_flow) {
        html.push(
          "<p><strong>Data flow:</strong> " + esc(prof.data_flow) + "</p>"
        );
      }
      if ((prof.responsibilities || []).length) {
        html.push(
          "<p><strong>Responsibilities:</strong></p><ul>" +
            prof.responsibilities
              .map((r) => "<li>" + esc(r) + "</li>")
              .join("") +
            "</ul>"
        );
      }
      if ((prof.dependencies || []).length) {
        html.push(
          "<p><strong>Dependencies:</strong></p><ul>" +
            prof.dependencies
              .map((dep) => "<li>" + esc(dep) + "</li>")
              .join("") +
            "</ul>"
        );
      }
      if ((prof.advantages || []).length) {
        html.push(
          "<p><strong>Advantages:</strong></p><ul>" +
            prof.advantages.map((a) => "<li>" + esc(a) + "</li>").join("") +
            "</ul>"
        );
      }
      if ((prof.disadvantages || []).length) {
        html.push(
          "<p><strong>Disadvantages:</strong></p><ul>" +
            prof.disadvantages.map((d) => "<li>" + esc(d) + "</li>").join("") +
            "</ul>"
        );
      }
      const extras = [
        ["Operational", prof.operational_implications],
        ["Complexity", prof.implementation_complexity],
        ["Migration", prof.migration_implications],
        ["Maintainability", prof.long_term_maintainability],
      ];
      for (const [lbl, val] of extras) {
        if (val) {
          html.push(
            "<p><strong>" + esc(lbl) + ":</strong> " + esc(val) + "</p>"
          );
        }
      }
      html.push("</div>");
    }
    html.push("</div></div>");
    return html.join("");
  }

  function renderDecisionView(decId) {
    const dec = (ui.model.decisions || []).find((d) => d.id === decId);
    if (!dec) {
      return (
        '<div class="card"><p>Select a decision from the sidebar.</p></div>'
      );
    }
    const decisions = decisionMap(ui.model);
    const frozen = AirState.isFrozen(ui.model);
    const eff = AirState.getEffectiveSelection(dec);
    const hd = dec.human_decision;
    const lc = dec.lifecycle;
    const dom = (ui.model.domains || []).find((d) => d.id === dec.domain);
    const warnings = AirState.computeImpactWarnings(ui.model).filter(
      (w) => w.sourceId === dec.id || w.targetId === dec.id
    );

    const domCat = AirState.getDomainCategory(dom);
    const catPill = categoryPillClass(domCat);
    const scope = AirState.getDecisionScope(dec);

    const primaryEv =
      Array.isArray(dec.evidence) && dec.evidence.length > 0
        ? dec.evidence[0]
        : null;
    const ftaDecPayload = encodeURIComponent(
      JSON.stringify({
        domain: dec.domain,
        section: dec.section,
        question_id: dec.id,
        decision_title: dec.title,
        path: primaryEv ? primaryEv.path : "",
        symbol: primaryEv ? primaryEv.symbol || "" : "",
        component_kind: primaryEv ? primaryEv.component_kind || "" : "",
        lines: primaryEv ? primaryEv.lines || "" : "",
      })
    );

    const out = [];
    out.push('<div class="card">');
    out.push(
      '<div class="card-header"><div>' +
        '<span class="muted">' +
        esc(dom ? dom.title : dec.domain) +
        " / " +
        esc(dec.section) +
        "</span>" +
        "<h2>" +
        esc(dec.id) +
        " — " +
        esc(dec.title) +
        "</h2></div>" +
        '<div class="inline-list">' +
        '<span class="pill ' +
        catPill +
        '">' +
        esc(AirState.CATEGORY_LABELS[domCat]) +
        "</span>" +
        (scope.isUpstreamFeedbackOnly
          ? '<span class="pill pill-warn">Upstream Feedback Only</span>'
          : "") +
        '<span class="pill ' +
        statusPillClass(dec.confidence) +
        '">confidence: ' +
        esc(dec.confidence) +
        "</span>" +
        '<span class="pill ' +
        statusPillClass(lc.review_status) +
        '">review: ' +
        esc(lc.review_status) +
        "</span>" +
        '<span class="pill ' +
        statusPillClass(lc.approval_status) +
        '">approval: ' +
        esc(lc.approval_status) +
        "</span>" +
        '<button class="btn btn-small btn-secondary" ' +
        'data-raaml-fta-dec="' +
        ftaDecPayload +
        '" type="button"' +
        (frozen ? " disabled" : "") +
        ">Request RAAML FTA</button>" +
        "</div></div>"
    );

    if (scope.isUpstreamFeedbackOnly) {
      const heading =
        scope.ownership === "system_skill"
          ? "Read-Only System Skill — Upstream Feedback Only"
          : "Read-Only External Artifact — Upstream Feedback Only";
      out.push(
        '<div class="warning-box"><strong>' +
          esc(heading) +
          " (Do Not Modify Locally):</strong> " +
          (scope.skillName
            ? "Skill <code>" + esc(scope.skillName) + "</code>"
            : "This artifact") +
          (scope.skillVersion ? " (" + esc(scope.skillVersion) + ")" : "") +
          (scope.installedPath
            ? " at <code>" + esc(scope.installedPath) + "</code>"
            : "") +
          " cannot be modified inside this repository. " +
          (scope.upstreamProducer
            ? "Upstream producer: <code>" +
              esc(scope.upstreamProducer) +
              "</code>. "
            : "") +
          "Record modification choices and comments below; they stay in " +
          "this canonical YAML file for communication to the producer." +
          (scope.upstreamNote
            ? " <em>" + esc(scope.upstreamNote) + "</em>"
            : "") +
          "</div>"
      );
    } else if (scope.skillName || scope.installedPath) {
      out.push(
        '<div class="callout-path"><strong>Embedded Local Skill ' +
          "(Modifiable Locally):</strong> " +
          (scope.skillName
            ? "<code>" + esc(scope.skillName) + "</code>"
            : "This local skill") +
          (scope.skillVersion ? " (" + esc(scope.skillVersion) + ")" : "") +
          (scope.installedPath
            ? " at <code>" + esc(scope.installedPath) + "</code>"
            : "") +
          " is owned by this repository and can be refactored locally.</div>"
      );
    }

    for (const w of warnings) {
      const targetDecision = decisions[w.targetId];
      out.push(
        '<div class="' +
          warningBoxClass(targetDecision) +
          '">' +
          renderDecisionText(w.reason, decisions) +
          "</div>"
      );
    }

    out.push(
      "<p><strong>Question:</strong> " +
        esc(dec.question) +
        "</p>" +
        "<p><strong>Context:</strong> " +
        esc(dec.context) +
        "</p>" +
        "<p><strong>Why it matters:</strong> " +
        esc(dec.why_it_matters) +
        "</p>"
    );

    out.push('<div class="grid-two">');
    out.push(
      '<div class="option-card"><h4>Current Implementation</h4><p>' +
        esc(dec.current_implementation.summary) +
        "</p>" +
        (dec.current_implementation.spans_multiple
          ? '<span class="pill pill-warn">Spans multiple approaches ' +
            "(no single preselection)</span>"
          : "") +
        (dec.documented_intention
          ? "<p><strong>Documented intention:</strong> " +
            esc(dec.documented_intention) +
            "</p>"
          : '<p class="muted">Documented intention: none found.</p>') +
        (dec.inferred_rationale
          ? "<p><strong>Inferred rationale:</strong> " +
            esc(dec.inferred_rationale) +
            "</p>"
          : "") +
        "</div>"
    );

    const recOpt = (dec.options || []).find(
      (o) => o.id === dec.recommendation.option_id
    );
    out.push(
      '<div class="option-card"><h4>Independent Agent Recommendation</h4>' +
        "<p><strong>Recommended option:</strong> " +
        esc(recOpt ? recOpt.label : dec.recommendation.option_id || "None") +
        "</p><p>" +
        esc(dec.recommendation.rationale) +
        "</p>" +
        (dec.recommendation.subjective_tradeoff
          ? '<span class="pill pill-info">Subjective trade-off</span>'
          : "") +
        "<p><strong>If kept:</strong> " +
        esc(dec.consequences.accept_existing) +
        "</p><p><strong>If changed:</strong> " +
        esc(dec.consequences.change) +
        "</p></div>"
    );
    out.push("</div></div>");

    out.push('<div class="card"><h3>Evidence &amp; Source References</h3>');
    if ((dec.evidence || []).length === 0) {
      out.push('<p class="muted">No repository evidence cited.</p>');
    } else {
      for (const ev of dec.evidence) {
        out.push(
          renderEvidenceItem(ev, {
            domain: dec.domain,
            section: dec.section,
            question_id: dec.id,
          })
        );
      }
    }
    out.push("</div>");

    if ((dec.diagrams || []).length > 0) {
      out.push('<div class="card"><h3>Diagrams</h3>');
      for (const diag of dec.diagrams) {
        out.push(renderDiagramCard(diag));
      }
      out.push("</div>");
    }

    out.push(renderComparison(dec.architecture_comparison));

    const decSuperseded =
      lc.review_status === "superseded" || lc.approval_status === "superseded";
    const decLocked = frozen || decSuperseded;

    out.push('<div class="card"><h3>Options &amp; Human Decision</h3>');
    for (const opt of dec.options || []) {
      const isSelected = eff.optionId === opt.id;
      const isCurrent = eff.currentOptionId === opt.id;
      const isRec = eff.recommendedOptionId === opt.id;
      out.push(
        '<div class="option-card' +
          (isSelected ? " selected" : "") +
          '">' +
          '<div class="option-head">' +
          '<input type="radio" name="dec-option" value="' +
          esc(opt.id) +
          '"' +
          (isSelected ? " checked" : "") +
          (decLocked ? " disabled" : "") +
          " /> <strong>" +
          esc(opt.label) +
          "</strong>" +
          (isCurrent
            ? '<span class="pill pill-muted">Current implementation</span>'
            : "") +
          (isRec
            ? '<span class="pill pill-info">Agent recommendation</span>'
            : "") +
          (isSelected && eff.isPreselected
            ? '<span class="pill pill-warn">Preselected (unapproved)</span>'
            : "") +
          "</div><p>" +
          esc(opt.summary) +
          "</p>" +
          '<div class="grid-two"><div><strong>Advantages:</strong><ul>' +
          (opt.advantages || [])
            .map((a) => "<li>" + esc(a) + "</li>")
            .join("") +
          "</ul></div><div><strong>Disadvantages:</strong><ul>" +
          (opt.disadvantages || [])
            .map((d) => "<li>" + esc(d) + "</li>")
            .join("") +
          "</ul></div></div>" +
          "<p><strong>Consequences:</strong> " +
          esc(opt.consequences) +
          "</p></div>"
      );
    }

    const disps = [
      ["pending", "Pending (unanswered)"],
      ["accept_existing", "Accept existing implementation"],
      ["change_to_option", "Change to selected option"],
      ["custom_solution", "Specify custom solution"],
      ["defer", "Defer decision"],
      ["not_applicable", "Not applicable"],
      ["requires_investigation", "Requires further investigation"],
    ];
    const decHasOwnApproval = AirState.hasReviewerApproval(
      hd.approvals,
      ui.reviewer
    );
    out.push(
      '<form id="decision-form">' +
        '<div class="form-group"><label for="dec-disposition">Disposition' +
        '</label><select id="dec-disposition"' +
        (decLocked ? " disabled" : "") +
        ">" +
        disps
          .map(
            ([val, lbl]) =>
              '<option value="' +
              val +
              '"' +
              (hd.disposition === val ? " selected" : "") +
              ">" +
              esc(lbl) +
              "</option>"
          )
          .join("") +
        "</select></div>" +
        '<div class="form-group"><label for="dec-custom">Custom solution ' +
        "(required for custom_solution)</label>" +
        '<textarea id="dec-custom"' +
        (decLocked ? " disabled" : "") +
        ">" +
        esc(hd.custom_solution || "") +
        "</textarea></div>" +
        '<div class="form-group"><label for="dec-add-reqs">Additional ' +
        "requirements (one per line)</label>" +
        '<textarea id="dec-add-reqs"' +
        (decLocked ? " disabled" : "") +
        ">" +
        esc((hd.additional_requirements || []).join("\n")) +
        "</textarea></div>" +
        '<div class="inline-list">' +
        '<button id="btn-save-dec" class="btn btn-primary" type="submit"' +
        (decLocked ? " disabled" : "") +
        ">Save Decision</button>" +
        '<button id="btn-approve-dec" class="btn btn-success" type="button"' +
        (decLocked ? " disabled" : "") +
        ">Save &amp; Approve as Current Reviewer</button>" +
        '<button id="btn-unapprove-dec" class="btn btn-secondary" ' +
        'type="button"' +
        (decLocked || !decHasOwnApproval ? " disabled" : "") +
        ">Unapprove</button>" +
        '<button id="btn-reset-dec" class="btn btn-secondary" type="button"' +
        (decLocked ? " disabled" : "") +
        ">Reset to Defaults</button>" +
        "</div></form></div>"
    );

    out.push('<div class="card"><div class="grid-two"><div>');
    out.push(
      "<h3>Per-Reviewer Approvals (" + (hd.approvals || []).length + ")</h3>"
    );
    if ((hd.approvals || []).length === 0) {
      out.push('<p class="muted">No reviewer approvals recorded yet.</p>');
    } else {
      for (const app of hd.approvals) {
        out.push(
          '<div class="approval-item">' +
            "<strong>" +
            esc(app.reviewer.name) +
            "</strong> &lt;" +
            esc(app.reviewer.email) +
            '&gt; <span class="pill ' +
            statusPillClass(app.status) +
            '">' +
            esc(app.status) +
            "</span><br />" +
            "Disposition: <code>" +
            esc(app.disposition) +
            "</code>" +
            (app.selected_option_id
              ? " | Option: <code>" + esc(app.selected_option_id) + "</code>"
              : "") +
            " | " +
            esc(app.decided_at) +
            (app.approved_in_version
              ? " (v" + esc(app.approved_in_version) + ")"
              : "") +
            "</div>"
        );
      }
    }
    out.push("</div><div>");
    out.push(
      "<h3>Per-Reviewer Comments (" + (hd.comments || []).length + ")</h3>"
    );
    for (const cmt of hd.comments || []) {
      const canDel = !decLocked && isCurrentReviewerActor(cmt.author);
      out.push(
        '<div class="comment-item"><div class="comment-head"><span><strong>' +
          esc(cmt.author.name) +
          "</strong> &lt;" +
          esc(cmt.author.email) +
          '&gt; <span class="muted">' +
          esc(cmt.created_at) +
          "</span></span>" +
          (canDel
            ? '<button class="btn btn-small btn-secondary" ' +
              'data-del-dec-cmt="' +
              esc(cmt.id) +
              '" type="button">Remove</button>'
            : "") +
          "</div><div>" +
          esc(cmt.text) +
          "</div></div>"
      );
    }
    out.push(
      '<form id="comment-form"><div class="form-group">' +
        '<label for="dec-comment-text">Add comment as active reviewer</label>' +
        '<textarea id="dec-comment-text" placeholder="Rationale, ' +
        'constraints, or concerns..."' +
        (decLocked ? " disabled" : "") +
        "></textarea></div>" +
        '<button class="btn btn-secondary" type="submit"' +
        (decLocked ? " disabled" : "") +
        ">Add Comment</button></form>"
    );
    out.push("</div></div></div>");

    const rel = dec.relationships || {};
    out.push('<div class="card"><h3>Relationships &amp; Traceability</h3>');
    const relGroups = [
      ["Depends on", rel.depends_on || [], true],
      ["Impacts", rel.impacts || [], true],
      ["Related decisions", rel.related_decisions || [], true],
      ["Related requirements", rel.related_requirements || [], false],
      ["Related components", rel.related_components || [], false],
    ];
    for (const [label, list, jumpable] of relGroups) {
      if (list.length === 0) {
        continue;
      }
      out.push(
        "<div><strong>" +
          esc(label) +
          ':</strong> <span class="inline-list">' +
          list
            .map((id) =>
              jumpable
                ? renderDecisionRef(id, "chip", decisions)
                : '<span class="pill">' + esc(id) + "</span>"
            )
            .join(" ") +
          "</span></div>"
      );
    }
    const linkedRaaml = AirState.getLinkedRaamlForDecision(ui.model, dec.id);
    if (linkedRaaml.length > 0) {
      out.push(
        '<div><strong>Related RAAML analyses:</strong> ' +
          '<span class="inline-list">' +
          renderRaamlChipButtons(linkedRaaml) +
          "</span></div>"
      );
    }
    out.push("</div>");

    if (dom && (dom.knowledge_checks || []).length > 0) {
      out.push(
        '<div class="card"><h3>Domain Knowledge Checks (' +
          esc(dom.title) +
          ")</h3>"
      );
      for (const kc of dom.knowledge_checks) {
        out.push(
          '<div class="option-card"><strong>' +
            esc(kc.id) +
            ": " +
            esc(kc.question) +
            '</strong><div class="form-group" style="margin-top:8px">' +
            '<textarea data-kc-dom="' +
            esc(dom.id) +
            '" data-kc-id="' +
            esc(kc.id) +
            '" placeholder="Write your understanding..."' +
            (frozen ? " disabled" : "") +
            ">" +
            esc(kc.user_response || "") +
            "</textarea></div>" +
            "<details><summary>Reveal expected answer &amp; explanation" +
            "</summary><p><strong>Expected:</strong> " +
            esc(kc.expected_answer) +
            "</p><p><strong>Explanation:</strong> " +
            esc(kc.explanation) +
            "</p>" +
            (kc.assessment_feedback
              ? "<p><strong>Assessment feedback:</strong> " +
                esc(kc.assessment_feedback) +
                "</p>"
              : "") +
            ((kc.evidence || []).length > 0
              ? "<div><strong>Source references:</strong>" +
                kc.evidence
                  .map((ev) =>
                    renderEvidenceItem(ev, {
                      domain: dom.id,
                      section: null,
                      question_id: null,
                    })
                  )
                  .join("") +
                "</div>"
              : "") +
            "</details></div>"
        );
      }
      out.push("</div>");
    }

    return out.join("");
  }

  function renderWalkthroughsView() {
    const list = ui.model.code_walkthroughs || [];
    const frozen = AirState.isFrozen(ui.model);
    const out = [];

    out.push(
      '<div class="card"><div class="card-header"><h2>Offline Code ' +
        "Walkthroughs</h2>" +
        '<button class="btn btn-primary btn-small" id="btn-new-cw-req" ' +
        'type="button"' +
        (frozen ? " disabled" : "") +
        ">Request Code Drill-Down</button></div>" +
        '<p class="muted">Generated from on-demand <code>drill_down_code' +
        "</code> requests. View structural diagrams, line-by-line " +
        "annotations, and implementation alternatives offline.</p></div>"
    );

    if (list.length === 0) {
      out.push(
        '<div class="card"><p class="muted">No code walkthroughs exist in ' +
          "this review yet. Click <strong>Drill Down Code</strong> on any " +
          "evidence item or in the toolbar to record an " +
          "<code>AIR-EXP-*</code> drill-down request.</p></div>"
      );
      return out.join("");
    }

    for (const cw of list) {
      const lc = cw.lifecycle || {
        review_status: "unreviewed",
        approval_status: "pending",
      };
      const cwSuperseded =
        lc.review_status === "superseded" ||
        lc.approval_status === "superseded";
      const cwLocked = frozen || cwSuperseded;
      const isFocused = ui.selectedWalkthroughId === cw.id;
      out.push(
        '<div class="card' +
          (isFocused ? " card-focused" : "") +
          '" id="walkthrough-card-' +
          esc(cw.id) +
          '" data-walkthrough-id="' +
          esc(cw.id) +
          '">'
      );
      out.push(
        '<div class="card-header"><div><h3>' +
          esc(cw.id) +
          " — " +
          esc(cw.title) +
          "</h3>" +
          '<span class="muted">Requested by <code>' +
          esc(cw.expansion_request_id) +
          "</code></span></div>" +
          '<div class="inline-list">' +
          '<span class="pill pill-info">' +
          esc(cw.mode) +
          "</span>" +
          '<span class="pill ' +
          statusPillClass(lc.approval_status) +
          '">' +
          esc(lc.approval_status) +
          "</span></div></div>"
      );
      out.push("<p>" + esc(cw.summary) + "</p>");

      out.push('<div class="inline-list"><strong>Targets:</strong>');
      for (const t of cw.targets || []) {
        out.push(
          '<span class="pill"><code>' +
            esc(t.path) +
            (t.lines ? ":" + esc(t.lines) : "") +
            "</code>" +
            (t.symbol ? " (" + esc(t.symbol) + ")" : "") +
            "</span>"
        );
      }
      out.push("</div>");

      if ((cw.related_decisions || []).length > 0) {
        out.push(
          '<div class="inline-list"><strong>Related decisions:</strong>'
        );
        for (const did of cw.related_decisions) {
          out.push(
            '<button class="chip-btn" data-jump-dec="' +
              esc(did) +
              '" type="button">' +
              esc(did) +
              "</button>"
          );
        }
        out.push("</div>");
      }

      const linkedRaaml = AirState.getLinkedRaamlForWalkthrough(
        ui.model,
        cw.id
      );
      if (linkedRaaml.length > 0) {
        out.push(
          '<div class="inline-list"><strong>Related RAAML analyses:</strong>' +
            renderRaamlChipButtons(linkedRaaml) +
            "</div>"
        );
      }

      for (const diag of cw.diagrams || []) {
        out.push(renderDiagramCard(diag));
      }

      if ((cw.annotations || []).length > 0) {
        out.push("<h4>Line-by-Line Annotations</h4>");
        cw.annotations.forEach(function (ann, idx) {
          out.push(
            '<div class="option-card">' +
              '<div class="card-header"><strong><code>' +
              esc(ann.path) +
              ":" +
              esc(ann.lines) +
              "</code>" +
              (ann.symbol ? " — " + esc(ann.symbol) : "") +
              '</strong><span class="pill ' +
              statusPillClass(ann.approval_status || "pending") +
              '">' +
              esc(ann.approval_status || "pending") +
              "</span></div>" +
              "<pre>" +
              esc(ann.code) +
              "</pre>" +
              "<p>" +
              esc(ann.explanation) +
              "</p>"
          );
          if ((ann.observations || []).length > 0) {
            out.push(
              "<p><strong>Observations:</strong></p><ul>" +
                ann.observations
                  .map((o) => "<li>" + esc(o) + "</li>")
                  .join("") +
                "</ul>"
            );
          }
          if ((ann.alternatives || []).length > 0) {
            out.push(
              "<p><strong>Implementation alternatives:</strong></p><ul>" +
                ann.alternatives
                  .map((a) => "<li>" + esc(a) + "</li>")
                  .join("") +
                "</ul>"
            );
          }
          const annHasOwnApp = AirState.hasReviewerApproval(
            ann.approvals,
            ui.reviewer
          );
          out.push(
            '<div class="inline-list">' +
              '<button class="btn btn-small btn-success" data-ann-approve="' +
              esc(cw.id) +
              '" data-ann-idx="' +
              idx +
              '" type="button"' +
              (cwLocked ? " disabled" : "") +
              ">Approve Annotation</button>" +
              '<button class="btn btn-small btn-secondary" ' +
              'data-ann-unapprove="' +
              esc(cw.id) +
              '" data-ann-idx="' +
              idx +
              '" type="button"' +
              (cwLocked || !annHasOwnApp ? " disabled" : "") +
              ">Unapprove</button>" +
              '<button class="btn btn-small btn-secondary" data-ann-comment="' +
              esc(cw.id) +
              '" data-ann-idx="' +
              idx +
              '" type="button"' +
              (cwLocked ? " disabled" : "") +
              ">Comment</button>" +
              '<button class="btn btn-small btn-secondary" data-ann-reset="' +
              esc(cw.id) +
              '" data-ann-idx="' +
              idx +
              '" type="button"' +
              (cwLocked ? " disabled" : "") +
              ">Reset</button></div>"
          );
          if ((ann.approvals || []).length > 0) {
            for (const app of ann.approvals) {
              out.push(
                '<div class="approval-item"><strong>' +
                  esc(app.reviewer.name) +
                  "</strong> &lt;" +
                  esc(app.reviewer.email) +
                  "&gt; — " +
                  esc(app.status) +
                  " (" +
                  esc(app.decided_at) +
                  ")</div>"
              );
            }
          }
          if ((ann.comments || []).length > 0) {
            for (const cmt of ann.comments) {
              const canDel = !cwLocked && isCurrentReviewerActor(cmt.author);
              out.push(
                '<div class="comment-item"><div class="comment-head"><span>' +
                  "<strong>" +
                  esc(cmt.author.name) +
                  "</strong>: " +
                  esc(cmt.text) +
                  "</span>" +
                  (canDel
                    ? '<button class="btn btn-small btn-secondary" ' +
                      'data-del-ann-cmt="' +
                      esc(cw.id) +
                      '" data-ann-idx="' +
                      idx +
                      '" data-cmt-id="' +
                      esc(cmt.id) +
                      '" type="button">Remove</button>'
                    : "") +
                  "</div></div>"
              );
            }
          }
          out.push("</div>");
        });
      }

      if ((cw.options || []).length > 0) {
        out.push("<h4>Implementation Alternatives</h4>");
        const curSel = (cw.approvals || []).reduce(
          (acc, a) => (a.selected_option_id ? a.selected_option_id : acc),
          ""
        );
        for (const opt of cw.options) {
          out.push(
            '<div class="option-card"><div class="option-head">' +
              '<input type="radio" name="cw-opt-' +
              esc(cw.id) +
              '" value="' +
              esc(opt.id) +
              '"' +
              (curSel === opt.id ? " checked" : "") +
              (cwLocked ? " disabled" : "") +
              " /> <strong>" +
              esc(opt.label) +
              "</strong></div><p>" +
              esc(opt.summary) +
              '</p><div class="grid-two"><div><strong>Advantages:</strong>' +
              "<ul>" +
              (opt.advantages || [])
                .map((a) => "<li>" + esc(a) + "</li>")
                .join("") +
              "</ul></div><div><strong>Disadvantages:</strong><ul>" +
              (opt.disadvantages || [])
                .map((d) => "<li>" + esc(d) + "</li>")
                .join("") +
              "</ul></div></div><p><strong>Consequences:</strong> " +
              esc(opt.consequences) +
              "</p></div>"
          );
        }
      }

      const cwHasOwnApp = AirState.hasReviewerApproval(
        cw.approvals,
        ui.reviewer
      );
      out.push(
        '<div class="inline-list" style="margin-top:10px">' +
          '<button class="btn btn-small btn-success" data-cw-approve="' +
          esc(cw.id) +
          '" type="button"' +
          (cwLocked ? " disabled" : "") +
          ">Approve Walkthrough</button>" +
          '<button class="btn btn-small btn-secondary" data-cw-unapprove="' +
          esc(cw.id) +
          '" type="button"' +
          (cwLocked || !cwHasOwnApp ? " disabled" : "") +
          ">Unapprove</button>" +
          '<button class="btn btn-small btn-secondary" data-cw-comment="' +
          esc(cw.id) +
          '" type="button"' +
          (cwLocked ? " disabled" : "") +
          ">Add Walkthrough Comment</button>" +
          '<button class="btn btn-small btn-secondary" data-cw-reset="' +
          esc(cw.id) +
          '" type="button"' +
          (cwLocked ? " disabled" : "") +
          ">Reset to Defaults</button></div>"
      );

      if ((cw.approvals || []).length > 0) {
        out.push("<h4>Walkthrough Approvals</h4>");
        for (const app of cw.approvals) {
          out.push(
            '<div class="approval-item"><strong>' +
              esc(app.reviewer.name) +
              "</strong> &lt;" +
              esc(app.reviewer.email) +
              "&gt; — " +
              esc(app.status) +
              " (" +
              esc(app.decided_at) +
              ")</div>"
          );
        }
      }
      if ((cw.comments || []).length > 0) {
        out.push("<h4>Walkthrough Comments</h4>");
        for (const cmt of cw.comments) {
          const canDel = !cwLocked && isCurrentReviewerActor(cmt.author);
          out.push(
            '<div class="comment-item"><div class="comment-head"><span>' +
              "<strong>" +
              esc(cmt.author.name) +
              "</strong>: " +
              esc(cmt.text) +
              "</span>" +
              (canDel
                ? '<button class="btn btn-small btn-secondary" ' +
                  'data-del-cw-cmt="' +
                  esc(cw.id) +
                  '" data-cmt-id="' +
                  esc(cmt.id) +
                  '" type="button">Remove</button>'
                : "") +
              "</div></div>"
          );
        }
      }

      out.push("</div>");
    }

    return out.join("");
  }

  function renderRaamlMetaBox(label, bodyHtml) {
    return (
      '<div class="raaml-meta-item"><div class="raaml-meta-label">' +
      esc(label) +
      "</div><div>" +
      bodyHtml +
      "</div></div>"
    );
  }

  function renderRaamlView() {
    const allItems = ui.model.raaml_analyses || [];
    const frozen = AirState.isFrozen(ui.model);
    const renderedMap = (BOOT && BOOT.raamlAnalyses) || {};
    const ftaCount = allItems.filter((r) => r.analysis_type === "fta").length;
    const fmeaCount = allItems.filter((r) => r.analysis_type === "fmea").length;
    const approvedCount = allItems.filter(
      (r) => r.lifecycle && r.lifecycle.approval_status === "approved"
    ).length;
    const filter = ui.raamlFilter || "all";
    const items =
      filter === "all"
        ? allItems
        : allItems.filter((r) => r.analysis_type === filter);

    const out = [];
    out.push(
      '<div class="card"><div class="card-header"><h2>RAAML Analyses ' +
        "(FTA &amp; FMEA)</h2>" +
        '<div class="inline-list">' +
        '<button class="btn btn-secondary btn-small" id="btn-raaml-new-fta" ' +
        'type="button"' +
        (frozen ? " disabled" : "") +
        ">Request RAAML FTA</button>" +
        '<button class="btn btn-secondary btn-small" ' +
        'id="btn-raaml-new-fmea" type="button"' +
        (frozen ? " disabled" : "") +
        ">Request RAAML FMEA</button></div></div>" +
        '<p class="muted">On-demand Fault Tree Analysis (<code>fta-1.0</code>' +
        ") and Failure Mode &amp; Effects Analysis (<code>fmea-1.0</code>, " +
        "based on OMG RAAML 1.1). Canonical YAML files live in " +
        "<code>docs/70-validation/raaml/</code>; standalone offline HTML " +
        "diagrams live in <code>build/air/raaml/</code>.</p>" +
        '<div class="raaml-filter-tabs" role="tablist" ' +
        'aria-label="Filter RAAML analyses by type">' +
        [
          ["all", "All (" + allItems.length + ")"],
          ["fta", "FTA (" + ftaCount + ")"],
          ["fmea", "FMEA (" + fmeaCount + ")"],
        ]
          .map(function (pair) {
            const val = pair[0];
            const lbl = pair[1];
            const active = filter === val;
            return (
              '<button class="raaml-tab' +
              (active ? " active" : "") +
              '" role="tab" aria-selected="' +
              String(active) +
              '" data-raaml-filter="' +
              val +
              '" type="button">' +
              esc(lbl) +
              "</button>"
            );
          })
          .join("") +
        "</div></div>"
    );

    if (allItems.length === 0) {
      out.push(
        '<div class="card"><p class="muted">No RAAML FTA or FMEA analyses ' +
          "are linked in this review yet. Initial AIR reviews stay " +
          "architectural by default. Use <strong>Request RAAML FTA</strong> " +
          "or <strong>Request RAAML FMEA</strong> above, on decision cards, " +
          "or on evidence items to record an on-demand " +
          "<code>AIR-EXP-*</code> request.</p></div>"
      );
      return out.join("");
    }

    out.push('<div class="grid-metrics">');
    const summaryCards = [
      ["Total RAAML", String(allItems.length)],
      ["FTA Analyses", String(ftaCount)],
      ["FMEA Analyses", String(fmeaCount)],
      ["Approved", approvedCount + " / " + allItems.length],
    ];
    for (const [lbl, val] of summaryCards) {
      out.push(
        '<div class="metric-card"><div class="metric-label">' +
          esc(lbl) +
          '</div><div class="metric-value">' +
          esc(val) +
          "</div></div>"
      );
    }
    out.push("</div>");

    if (items.length === 0) {
      out.push(
        '<div class="card"><p class="muted">No ' +
          esc(filter.toUpperCase()) +
          " analyses match the active filter.</p></div>"
      );
      return out.join("");
    }

    for (const ra of items) {
      const lc = ra.lifecycle || {
        review_status: "unreviewed",
        approval_status: "pending",
        approved_in_version: null,
      };
      const isSuperseded =
        lc.review_status === "superseded" ||
        lc.approval_status === "superseded";
      const locked = frozen || isSuperseded;
      const isFocused = ui.selectedRaamlId === ra.id;
      const bundle = renderedMap[ra.id] || null;
      const meta = (bundle && bundle.metadata) || {};
      const htmlRel =
        (bundle && bundle.standalone_rel_path) ||
        AirState.standaloneHtmlPathForRaamlYaml(ra.yaml_path);
      const typeLabel = ra.analysis_type === "fta" ? "FTA" : "FMEA";

      out.push(
        '<div class="card raaml-card' +
          (isFocused ? " card-focused" : "") +
          '" id="raaml-card-' +
          esc(ra.id) +
          '" data-raaml-id="' +
          esc(ra.id) +
          '" data-raaml-type="' +
          esc(ra.analysis_type) +
          '">'
      );
      out.push(
        '<div class="card-header"><div><h3>' +
          esc(ra.id) +
          " — " +
          esc(ra.title) +
          "</h3>" +
          '<span class="muted">Requested by <code>' +
          esc(ra.expansion_request_id) +
          "</code></span></div>" +
          '<div class="inline-list">' +
          '<span class="pill pill-info">' +
          esc(typeLabel) +
          "</span>" +
          '<span class="pill ' +
          statusPillClass(lc.review_status) +
          '">review: ' +
          esc(lc.review_status) +
          "</span>" +
          '<span class="pill ' +
          statusPillClass(lc.approval_status) +
          '">approval: ' +
          esc(lc.approval_status) +
          "</span></div></div>"
      );

      out.push("<p>" + esc(ra.summary) + "</p>");

      out.push('<div class="raaml-summary-grid">');
      if (ra.analysis_type === "fta") {
        const topParts = [];
        if (ra.unwanted_event) {
          topParts.push("<strong>" + esc(ra.unwanted_event) + "</strong>");
        }
        if (meta.top_event) {
          topParts.push("<code>" + esc(meta.top_event) + "</code>");
        }
        if (
          meta.top_event_description &&
          meta.top_event_description !== ra.unwanted_event
        ) {
          topParts.push(esc(meta.top_event_description));
        }
        out.push(
          renderRaamlMetaBox(
            "Top Event",
            topParts.length > 0
              ? topParts.join(" — ")
              : '<span class="muted">Not specified</span>'
          )
        );

        const ctrlParts = [];
        const assessed = Array.isArray(ra.controls_assessed)
          ? ra.controls_assessed
          : [];
        if (assessed.length > 0) {
          ctrlParts.push(assessed.map((c) => esc(c)).join(", "));
        }
        const inh = Array.isArray(meta.inhibit_gates)
          ? meta.inhibit_gates
          : [];
        if (inh.length > 0) {
          ctrlParts.push(
            "INHIBIT gates: " +
              inh.map((g) => "<code>" + esc(g) + "</code>").join(", ")
          );
        }
        out.push(
          renderRaamlMetaBox(
            "Controls",
            ctrlParts.length > 0
              ? ctrlParts.join("<br />")
              : '<span class="muted">None recorded</span>'
          )
        );

        if (ra.component_name) {
          out.push(
            renderRaamlMetaBox(
              "Scope / Component",
              "<code>" + esc(ra.component_name) + "</code>"
            )
          );
        }
      } else {
        const compName = ra.component_name || meta.item_name || "";
        out.push(
          renderRaamlMetaBox(
            "Component / Item",
            compName
              ? "<code>" +
                  esc(compName) +
                  "</code>" +
                  (meta.item_id
                    ? ' <span class="pill pill-muted">' +
                      esc(meta.item_id) +
                      "</span>"
                    : "")
              : '<span class="muted">Not specified</span>'
          )
        );

        const fmKind = meta.failure_mode_kind || "";
        const fmBody = fmKind
          ? '<span class="pill pill-info">' +
            esc(fmKind) +
            "</span>" +
            (meta.failure_mode_description
              ? "<br />" + esc(meta.failure_mode_description)
              : "") +
            (meta.detectability !== undefined && meta.detectability !== null
              ? '<br /><span class="muted">Detectability: ' +
                esc(meta.detectability) +
                "</span>"
              : "")
          : '<span class="muted">Not extracted</span>';
        out.push(renderRaamlMetaBox("Failure Mode Type", fmBody));

        const rpnParts = [];
        if (meta.rpn !== undefined && meta.rpn !== null) {
          rpnParts.push("<strong>Current RPN:</strong> " + esc(meta.rpn));
        }
        const prevRpn = Array.isArray(meta.previous_rpn_values)
          ? meta.previous_rpn_values
          : [];
        if (prevRpn.length > 0) {
          rpnParts.push(
            "<strong>History:</strong> " +
              prevRpn.map((v) => esc(v)).join(" &rarr; ") +
              (meta.rpn !== undefined && meta.rpn !== null
                ? " &rarr; " + esc(meta.rpn)
                : "")
          );
        }
        out.push(
          renderRaamlMetaBox(
            "RPN History",
            rpnParts.length > 0
              ? rpnParts.join("<br />")
              : '<span class="muted">Not recorded</span>'
          )
        );

        if (
          Array.isArray(ra.controls_assessed) &&
          ra.controls_assessed.length > 0
        ) {
          out.push(
            renderRaamlMetaBox(
              "Controls",
              ra.controls_assessed.map((c) => esc(c)).join(", ")
            )
          );
        }
      }

      const transferYamls = Array.isArray(ra.transfer_yaml_paths)
        ? ra.transfer_yaml_paths
        : Array.isArray(meta.transfer_in_paths)
          ? meta.transfer_in_paths
          : [];
      const yamlBody =
        "<code>" +
        esc(ra.yaml_path) +
        "</code>" +
        (ra.yaml_sha256
          ? ' <span class="pill pill-muted">sha256:' +
            esc(ra.yaml_sha256.slice(0, 10)) +
            "</span>"
          : "") +
        (transferYamls.length > 0
          ? '<br /><span class="muted">Transfers:</span> ' +
            transferYamls.map((tp) => "<code>" + esc(tp) + "</code>").join(", ")
          : "");
      out.push(renderRaamlMetaBox("Canonical YAML Path", yamlBody));

      const transferMap = (bundle && bundle.transfer_standalone_paths) || {};
      const transferLinks = Object.keys(transferMap).map(function (tYaml) {
        const tHtml = transferMap[tYaml];
        return (
          '<br /><span class="muted">Subtree:</span> ' +
          '<a class="air-raaml-standalone-link" href="' +
          esc(tHtml) +
          '" target="_blank" rel="noopener">' +
          esc(tHtml) +
          "</a>"
        );
      });
      const htmlBody = htmlRel
        ? '<a class="air-raaml-standalone-link" href="' +
          esc(htmlRel) +
          '" target="_blank" rel="noopener">Open standalone HTML (' +
          esc(htmlRel) +
          ")</a>" +
          transferLinks.join("")
        : '<span class="muted">Unavailable</span>';
      out.push(renderRaamlMetaBox("Standalone HTML", htmlBody));
      out.push("</div>");

      const firstRelDec =
        Array.isArray(ra.related_decisions) && ra.related_decisions.length > 0
          ? (ui.model.decisions || []).find(
              (d) => d.id === ra.related_decisions[0]
            ) || null
          : null;

      if ((ra.targets || []).length > 0) {
        out.push('<div class="inline-list"><strong>Targets:</strong>');
        for (const t of ra.targets) {
          const ddPayload = encodeURIComponent(
            JSON.stringify({
              path: t.path,
              symbol: t.symbol || "",
              component_kind: t.kind || "",
              lines: t.lines || "",
              domain: firstRelDec ? firstRelDec.domain : null,
              section: firstRelDec ? firstRelDec.section : null,
              question_id: firstRelDec ? firstRelDec.id : null,
            })
          );
          out.push(
            '<span class="pill"><code>' +
              esc(t.path) +
              (t.lines ? ":" + esc(t.lines) : "") +
              "</code>" +
              (t.symbol ? " (" + esc(t.symbol) + ")" : "") +
              '</span><button class="btn btn-small btn-secondary" ' +
              'data-drilldown-ev="' +
              ddPayload +
              '" type="button"' +
              (frozen ? " disabled" : "") +
              ">Drill Down</button>"
          );
        }
        out.push("</div>");
      }

      if ((ra.related_decisions || []).length > 0) {
        out.push(
          '<div class="inline-list"><strong>Related decisions:</strong>'
        );
        for (const did of ra.related_decisions) {
          out.push(
            '<button class="chip-btn" data-jump-dec="' +
              esc(did) +
              '" type="button">' +
              esc(did) +
              "</button>"
          );
        }
        out.push("</div>");
      }

      const backRaaml = AirState.getLinkedRaamlForRaaml(ui.model, ra.id);
      if (backRaaml.length > 0) {
        out.push(
          '<div class="inline-list"><strong>Referenced by RAAML ' +
            "analyses:</strong>" +
            renderRaamlChipButtons(backRaaml) +
            "</div>"
        );
      }

      if (bundle && bundle.embedded_diagram_html) {
        out.push(
          '<div class="raaml-embed" data-raaml-embed="' +
            esc(ra.id) +
            '">' +
            (bundle.embedded_info_html || "") +
            bundle.embedded_diagram_html +
            (bundle.embedded_legend_html || "") +
            "</div>"
        );
      } else {
        out.push(
          '<div class="callout-path">Offline HTML and SVG diagram for ' +
            "<code>" +
            esc(ra.id) +
            "</code> is not bundled in this page. Regenerate " +
            "<code>build/air/</code> with <code>tools/air/generate_app.py" +
            "</code> to render offline diagrams and legends.</div>"
        );
      }

      const raHasOwnApp = AirState.hasReviewerApproval(
        ra.approvals,
        ui.reviewer
      );
      out.push(
        '<div class="inline-list" style="margin-top:10px">' +
          '<button class="btn btn-small btn-success" data-raaml-approve="' +
          esc(ra.id) +
          '" type="button"' +
          (locked ? " disabled" : "") +
          ">Approve Analysis</button>" +
          '<button class="btn btn-small btn-secondary" data-raaml-unapprove="' +
          esc(ra.id) +
          '" type="button"' +
          (locked || !raHasOwnApp ? " disabled" : "") +
          ">Unapprove</button>" +
          '<button class="btn btn-small btn-secondary" data-raaml-reject="' +
          esc(ra.id) +
          '" type="button"' +
          (locked ? " disabled" : "") +
          ">Reject Analysis</button>" +
          '<button class="btn btn-small btn-secondary" data-raaml-reset="' +
          esc(ra.id) +
          '" type="button"' +
          (locked ? " disabled" : "") +
          ">Reset to Defaults</button></div>"
      );

      out.push('<div class="grid-two" style="margin-top:10px"><div>');
      out.push(
        "<h4>Per-Reviewer Approvals (" + (ra.approvals || []).length + ")</h4>"
      );
      if ((ra.approvals || []).length === 0) {
        out.push('<p class="muted">No reviewer approvals recorded yet.</p>');
      } else {
        for (const app of ra.approvals) {
          out.push(
            '<div class="approval-item"><strong>' +
              esc(app.reviewer.name) +
              "</strong> &lt;" +
              esc(app.reviewer.email) +
              '&gt; <span class="pill ' +
              statusPillClass(app.status) +
              '">' +
              esc(app.status) +
              "</span><br />" +
              esc(app.decided_at) +
              (app.approved_in_version
                ? " (v" + esc(app.approved_in_version) + ")"
                : "") +
              "</div>"
          );
        }
      }
      out.push("</div><div>");
      out.push(
        "<h4>Per-Reviewer Comments (" + (ra.comments || []).length + ")</h4>"
      );
      for (const cmt of ra.comments || []) {
        const canDel = !locked && isCurrentReviewerActor(cmt.author);
        out.push(
          '<div class="comment-item"><div class="comment-head"><span><strong>' +
            esc(cmt.author.name) +
            "</strong> &lt;" +
            esc(cmt.author.email) +
            '&gt; <span class="muted">' +
            esc(cmt.created_at) +
            "</span></span>" +
            (canDel
              ? '<button class="btn btn-small btn-secondary" ' +
                'data-del-raaml-cmt="' +
                esc(ra.id) +
                '" data-cmt-id="' +
                esc(cmt.id) +
                '" type="button">Remove</button>'
              : "") +
            "</div><div>" +
            esc(cmt.text) +
            "</div></div>"
        );
      }
      out.push(
        '<form class="raaml-comment-form" data-raaml-comment-form="' +
          esc(ra.id) +
          '"><div class="form-group">' +
          '<label for="raaml-cmt-' +
          esc(ra.id) +
          '">Add comment as active reviewer</label>' +
          '<textarea id="raaml-cmt-' +
          esc(ra.id) +
          '" data-raaml-comment-input="' +
          esc(ra.id) +
          '" placeholder="Review notes, control gaps, or RPN feedback..."' +
          (locked ? " disabled" : "") +
          "></textarea></div>" +
          '<button class="btn btn-secondary btn-small" type="submit"' +
          (locked ? " disabled" : "") +
          ">Add Comment</button></form>"
      );
      out.push("</div></div></div>");
    }

    return out.join("");
  }

  function renderRaamlRequestDetails(r) {
    const rr = r && r.request && r.request.raaml_request;
    if (!rr || typeof rr !== "object") {
      return "";
    }
    const parts = [];
    if (rr.unwanted_event) {
      parts.push(
        "<p><strong>Unwanted top event:</strong> " +
          esc(rr.unwanted_event) +
          "</p>"
      );
    }
    if (rr.component_name) {
      parts.push(
        "<p><strong>Target component:</strong> <code>" +
          esc(rr.component_name) +
          "</code></p>"
      );
    }
    if (rr.subdir) {
      parts.push(
        "<p><strong>RAAML directory:</strong> <code>" +
          esc(AirState.RAAML_YAML_DIR + "/" + rr.subdir) +
          "</code></p>"
      );
    }
    if (Array.isArray(rr.controls_to_examine) &&
        rr.controls_to_examine.length > 0) {
      parts.push(
        "<p><strong>Controls to examine:</strong> " +
          rr.controls_to_examine.map((c) => esc(c)).join(", ") +
          "</p>"
      );
    }
    if (Array.isArray(rr.failure_modes) && rr.failure_modes.length > 0) {
      parts.push(
        '<div class="inline-list">' +
          rr.failure_modes
            .map((fm) => '<span class="pill pill-info">' + esc(fm) + "</span>")
            .join("") +
          "</div>"
      );
    }
    if (rr.rpn_scale_note) {
      parts.push(
        "<p><strong>RPN scale:</strong> " + esc(rr.rpn_scale_note) + "</p>"
      );
    }
    return parts.join("");
  }

  function renderEvolutionView() {
    const evo = ui.model.review_evolution || { expansion_requests: [] };
    const reqs = evo.expansion_requests || [];
    const frozen = AirState.isFrozen(ui.model);
    const out = [];

    out.push(
      '<div class="card"><div class="card-header"><h2>Review Freeze &amp; ' +
        'Handover</h2><span class="pill ' +
        statusPillClass(ui.model.review.status) +
        '">' +
        esc(ui.model.review.status) +
        "</span></div>" +
        "<p>Freeze locks decision editing, seals " +
        "<code>review.integrity.content_sha256</code>, and prepares the " +
        "handover YAML for <code>" +
        esc(ui.targetYamlDir) +
        "/</code>.</p>" +
        '<div class="inline-list">' +
        (frozen
          ? '<button id="btn-export-frozen" class="btn btn-primary" ' +
            'type="button">Export Frozen Handover YAML</button>' +
            '<button id="btn-export-manifest" class="btn btn-secondary" ' +
            'type="button">Download Handover Manifest</button>' +
            '<button id="btn-unfreeze" class="btn btn-secondary" ' +
            'type="button">Unfreeze Review</button>'
          : '<button id="btn-freeze" class="btn btn-warn" type="button">' +
            "Freeze Review for Regeneration</button>") +
        '<button id="btn-open-drilldown" class="btn btn-secondary" ' +
        'type="button"' +
        (frozen ? " disabled" : "") +
        ">New Code Drill-Down Request</button>" +
        '<button id="btn-open-raaml-fta" class="btn btn-secondary" ' +
        'type="button"' +
        (frozen ? " disabled" : "") +
        ">New RAAML FTA Request</button>" +
        '<button id="btn-open-raaml-fmea" class="btn btn-secondary" ' +
        'type="button"' +
        (frozen ? " disabled" : "") +
        ">New RAAML FMEA Request</button></div>"
    );

    if (frozen) {
      const manifest = AirState.buildHandoverManifest(
        ui.model,
        ui.targetYamlDir
      );
      out.push(
        "<pre>" + esc(JSON.stringify(manifest, null, 2)) + "</pre>"
      );
    }
    out.push("</div>");

    out.push(
      '<div class="card"><h3>Recorded Expansion Requests (' +
        reqs.length +
        ")</h3>"
    );
    if (reqs.length === 0) {
      out.push('<p class="muted">No expansion requests recorded.</p>');
    } else {
      for (const r of reqs) {
        out.push(
          '<div class="option-card"><div class="card-header"><strong>' +
            esc(r.id) +
            " — " +
            esc(r.request.title) +
            '</strong><div class="inline-list">' +
            (r.kind
              ? '<span class="pill">' + esc(r.kind) + "</span>"
              : "") +
            '<span class="pill pill-info">' +
            esc(r.type) +
            '</span><span class="pill ' +
            statusPillClass(r.priority) +
            '">' +
            esc(r.priority) +
            '</span><span class="pill ' +
            statusPillClass(r.processing.status) +
            '">' +
            esc(r.processing.status) +
            "</span></div></div>" +
            "<p>" +
            esc(r.request.description) +
            "</p>" +
            (r.processing && r.processing.agent_response
              ? "<p><strong>Agent response:</strong> " +
                esc(r.processing.agent_response) +
                (r.processing.resolved_in_version
                  ? " (<code>v" +
                    esc(r.processing.resolved_in_version) +
                    "</code>)"
                  : "") +
                "</p>"
              : "") +
            (r.request.drill_down_mode
              ? "<p><strong>Mode:</strong> <code>" +
                esc(r.request.drill_down_mode) +
                "</code></p>"
              : "") +
            renderRaamlRequestDetails(r) +
            (((r.target && r.target.code_targets) || []).length > 0
              ? '<div class="inline-list">' +
                r.target.code_targets
                  .map(
                    (ct) =>
                      '<span class="pill"><code>' +
                      esc(ct.path) +
                      (ct.lines ? ":" + esc(ct.lines) : "") +
                      "</code>" +
                      (ct.symbol ? " " + esc(ct.symbol) : "") +
                      "</span>"
                  )
                  .join("") +
                "</div>"
              : "") +
            "</div>"
        );
      }
    }
    out.push("</div>");

    const domOpts = ['<option value="">(optional)</option>'].concat(
      (ui.model.domains || []).map(
        (d) =>
          '<option value="' +
          esc(d.id) +
          '">' +
          esc(d.id + " — " + d.title) +
          "</option>"
      )
    );
    const decOpts = ['<option value="">(optional)</option>'].concat(
      (ui.model.decisions || []).map(
        (d) =>
          '<option value="' +
          esc(d.id) +
          '">' +
          esc(d.id + " — " + d.title) +
          "</option>"
      )
    );

    out.push(
      '<div class="card"><h3>Submit General Expansion Request</h3>' +
        '<form id="expansion-form">' +
        '<div class="grid-two">' +
        '<div class="form-group"><label for="exp-type">Category</label>' +
        '<select id="exp-type"' +
        (frozen ? " disabled" : "") +
        ">" +
        '<option value="expand_question">expand_question</option>' +
        '<option value="add_domain">add_domain</option>' +
        '<option value="add_section">add_section</option>' +
        '<option value="add_questions">add_questions</option>' +
        '<option value="raaml_fta">raaml_fta (on-demand FTA)</option>' +
        '<option value="raaml_fmea">raaml_fmea (on-demand FMEA)</option>' +
        '<option value="investigate">investigate</option>' +
        '<option value="add_visualisation">add_visualisation</option>' +
        '<option value="revise_question">revise_question</option>' +
        '<option value="correct_finding">correct_finding</option>' +
        '<option value="resolve_conflict">resolve_conflict</option>' +
        '<option value="other">other</option>' +
        "</select></div>" +
        '<div class="form-group"><label for="exp-priority">Priority</label>' +
        '<select id="exp-priority"' +
        (frozen ? " disabled" : "") +
        ">" +
        '<option value="medium">medium</option>' +
        '<option value="high">high</option>' +
        '<option value="critical">critical</option>' +
        '<option value="low">low</option>' +
        "</select></div></div>" +
        '<div class="grid-two">' +
        '<div class="form-group"><label for="exp-domain">Target Domain' +
        '</label><select id="exp-domain"' +
        (frozen ? " disabled" : "") +
        ">" +
        domOpts.join("") +
        "</select></div>" +
        '<div class="form-group"><label for="exp-question">Target Question' +
        '</label><select id="exp-question"' +
        (frozen ? " disabled" : "") +
        ">" +
        decOpts.join("") +
        "</select></div></div>" +
        '<div id="exp-raaml-fta-panel" class="raaml-panel" hidden>' +
        '<h4>RAAML Fault Tree Analysis (<code>fta-1.0</code>, based on ' +
        "OMG RAAML 1.1)</h4>" +
        '<div class="grid-two">' +
        '<div class="form-group"><label for="exp-fta-event">Unwanted Top ' +
        'Event</label><input id="exp-fta-event" type="text" ' +
        'placeholder="e.g. Kernel panic during page fault"' +
        (frozen ? " disabled" : "") +
        " /></div>" +
        '<div class="form-group"><label for="exp-fta-subdir">Directory in ' +
        "<code>docs/70-validation/raaml/</code></label>" +
        '<input id="exp-fta-subdir" type="text" ' +
        'placeholder="fta/kernel-panic"' +
        (frozen ? " disabled" : "") +
        " /></div></div>" +
        '<div class="form-group"><label for="exp-fta-controls">Controls to ' +
        "examine (one per line, optional)</label>" +
        '<textarea id="exp-fta-controls" placeholder="Guard page barrier"' +
        (frozen ? " disabled" : "") +
        "></textarea></div>" +
        '<div class="form-group"><label>Target Components (optional)</label>' +
        '<div id="exp-fta-targets">' +
        makeTargetRowHtml({}, false, frozen) +
        "</div>" +
        '<button id="btn-exp-fta-add-target" class="btn btn-small ' +
        'btn-secondary" type="button"' +
        (frozen ? " disabled" : "") +
        ">+ Add Target</button></div></div>" +
        '<div id="exp-raaml-fmea-panel" class="raaml-panel" hidden>' +
        '<h4>RAAML Failure Mode &amp; Effects Analysis ' +
        "(<code>fmea-1.0</code>, based on OMG RAAML 1.1)</h4>" +
        '<div class="grid-two">' +
        '<div class="form-group"><label for="exp-fmea-component">Target ' +
        'Component</label><input id="exp-fmea-component" type="text" ' +
        'placeholder="e.g. page-allocator"' +
        (frozen ? " disabled" : "") +
        " /></div>" +
        '<div class="form-group"><label for="exp-fmea-subdir">Directory in ' +
        "<code>docs/70-validation/raaml/</code></label>" +
        '<input id="exp-fmea-subdir" type="text" ' +
        'placeholder="fmea/page-allocator"' +
        (frozen ? " disabled" : "") +
        " /></div></div>" +
        '<div class="form-group"><label>Failure Mode Classes ' +
        "(7 RAAML classes)</label>" +
        makeFailureModeCheckboxesHtml("exp-fmea-modes", [], frozen) +
        "</div>" +
        '<div class="form-group"><label for="exp-fmea-rpn">RPN Scale ' +
        '(optional)</label><input id="exp-fmea-rpn" type="text" ' +
        'placeholder="SEV 1-10, DET 1-10, OCC probability"' +
        (frozen ? " disabled" : "") +
        " /></div>" +
        '<div class="form-group"><label>Target Components (optional)</label>' +
        '<div id="exp-fmea-targets">' +
        makeTargetRowHtml({}, false, frozen) +
        "</div>" +
        '<button id="btn-exp-fmea-add-target" class="btn btn-small ' +
        'btn-secondary" type="button"' +
        (frozen ? " disabled" : "") +
        ">+ Add Target</button></div></div>" +
        '<div class="form-group"><label for="exp-title">Title</label>' +
        '<input id="exp-title" type="text" required ' +
        'placeholder="What is missing or needs correction?"' +
        (frozen ? " disabled" : "") +
        " /></div>" +
        '<div class="form-group"><label for="exp-desc">Description</label>' +
        '<textarea id="exp-desc" required ' +
        'placeholder="Describe what the agent should examine..."' +
        (frozen ? " disabled" : "") +
        "></textarea></div>" +
        '<div class="form-group"><label for="exp-kind">Request Kind</label>' +
        '<select id="exp-kind"' +
        (frozen ? " disabled" : "") +
        ">" +
        '<option value="expansion">expansion (missing coverage)</option>' +
        '<option value="correction">correction (wrong finding)</option>' +
        '<option value="investigation">investigation (unknown detail)' +
        "</option>" +
        '<option value="decision_revision">decision_revision</option>' +
        "</select></div>" +
        '<div class="form-group"><label for="exp-coverage">Required coverage ' +
        '(one topic per line, optional)</label><textarea id="exp-coverage"' +
        (frozen ? " disabled" : "") +
        "></textarea></div>" +
        '<div class="form-group"><label for="exp-outputs">Expected outputs ' +
        '(one item per line, optional)</label><textarea id="exp-outputs"' +
        (frozen ? " disabled" : "") +
        "></textarea></div>" +
        '<button class="btn btn-primary" type="submit"' +
        (frozen ? " disabled" : "") +
        ">Add Expansion Request</button></form></div>"
    );

    return out.join("");
  }

  function renderUncertaintiesView() {
    const items = ui.model.uncertainty_register || [];
    const out = ['<div class="card"><h2>Uncertainty Register</h2>'];
    if (items.length === 0) {
      out.push('<p class="muted">No uncertainties recorded.</p>');
    }
    for (const u of items) {
      out.push(
        '<div class="option-card"><div class="card-header"><strong>' +
          esc(u.id) +
          '</strong><div class="inline-list">' +
          '<span class="pill">' +
          esc(u.domain) +
          '</span><span class="pill ' +
          statusPillClass(u.confidence || "unknown") +
          '">confidence: ' +
          esc(u.confidence || "unknown") +
          '</span><span class="pill ' +
          statusPillClass(u.resolution_status) +
          '">' +
          esc(u.resolution_status) +
          "</span></div></div>" +
          "<p>" +
          esc(u.description) +
          "</p><p><strong>Potential impact:</strong> " +
          esc(u.potential_impact) +
          "</p><p><strong>Recommended investigation:</strong> " +
          esc(u.recommended_investigation) +
          "</p>"
      );
      if ((u.related_decisions || []).length > 0) {
        out.push(
          '<div class="inline-list"><strong>Related decisions:</strong> ' +
            u.related_decisions
              .map(
                (did) =>
                  '<button class="chip-btn" data-jump-dec="' +
                  esc(did) +
                  '" type="button">' +
                  esc(did) +
                  "</button>"
              )
              .join(" ") +
            "</div>"
        );
      }
      for (const ev of u.evidence_examined || []) {
        out.push(
          renderEvidenceItem(ev, {
            domain: u.domain,
            section: null,
            question_id: null,
          })
        );
      }
      out.push("</div>");
    }
    out.push("</div>");
    return out.join("");
  }

  function renderHistoryView() {
    const list = ui.model.version_history || [];
    const out = [
      '<div class="card"><h2>Version History &amp; Change Reports</h2>',
    ];
    for (const v of list) {
      out.push(
        '<div class="option-card"><div class="card-header"><strong>v' +
          esc(v.version) +
          '</strong><span class="muted">' +
          esc(v.timestamp) +
          "</span></div><p>" +
          esc(v.summary) +
          "</p>"
      );
      if (v.change_report) {
        const cr = v.change_report;
        const fields = [
          ["Questions added", cr.questions_added],
          ["Questions modified", cr.questions_modified],
          ["Questions superseded", cr.questions_superseded],
          ["Questions removed", cr.questions_removed],
          ["Diagrams changed", cr.diagrams_changed],
          ["Evidence added", cr.evidence_added],
          ["Answers preserved", cr.answers_preserved],
          ["Reapproval required", cr.decisions_requiring_reapproval],
          ["Outstanding expansions", cr.outstanding_expansion_requests],
          ["New issues discovered", cr.new_issues_discovered],
        ];
        out.push('<div class="callout-path"><strong>Change Report</strong>');
        for (const pair of fields) {
          const items = Array.isArray(pair[1]) ? pair[1] : [];
          if (items.length > 0) {
            out.push(
              "<p><strong>" +
                esc(pair[0]) +
                " (" +
                items.length +
                "):</strong> " +
                items.map((x) => "<code>" + esc(x) + "</code>").join(", ") +
                "</p>"
            );
          }
        }
        out.push("</div>");
      }
      out.push("</div>");
    }
    out.push("</div>");
    return out.join("");
  }

  function openModal(title, htmlContent) {
    $("modal-title").textContent = title;
    $("modal-body").innerHTML = htmlContent;
    $("modal-backdrop").hidden = false;
    if (
      window.AirExternalLinks &&
      typeof window.AirExternalLinks.processTree === "function"
    ) {
      window.AirExternalLinks.processTree($("modal-body"));
    }
  }

  function closeModal() {
    $("modal-backdrop").hidden = true;
    $("modal-body").innerHTML = "";
  }

  function makeRaamlSlug(text, fallback) {
    const clean = String(text || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
    return clean || fallback || "analysis";
  }

  function suggestComponentName(pf) {
    if (pf && pf.component_name) {
      return String(pf.component_name).trim();
    }
    if (pf && pf.symbol) {
      return String(pf.symbol).trim();
    }
    if (pf && pf.path) {
      const segs = String(pf.path).split("/");
      const base = segs[segs.length - 1] || "";
      return base.replace(/\.[^.]+$/, "") || base;
    }
    return "";
  }

  function makeFailureModeCheckboxesHtml(inputName, selectedModes, disabled) {
    const selSet = new Set(Array.isArray(selectedModes) ? selectedModes : []);
    const modes = AirState.RAAML_FAILURE_MODES || [];
    return (
      '<div class="checkbox-grid">' +
      modes
        .map(function (fm) {
          return (
            '<label class="checkbox-item">' +
            '<input type="checkbox" name="' +
            esc(inputName) +
            '" value="' +
            esc(fm) +
            '"' +
            (selSet.has(fm) ? " checked" : "") +
            (disabled ? " disabled" : "") +
            " /><span>" +
            esc(fm) +
            "</span></label>"
          );
        })
        .join("") +
      "</div>"
    );
  }

  function makeTargetRowHtml(ct, requiredPath, disabled) {
    const reqAttr = requiredPath === false ? "" : " required";
    const disAttr = disabled ? " disabled" : "";
    const kinds = [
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
    ];
    return (
      '<div class="target-row">' +
      '<input type="text" class="ct-path" placeholder="src/path/file.py" ' +
      'value="' +
      esc((ct && ct.path) || "") +
      '"' +
      reqAttr +
      disAttr +
      " />" +
      '<input type="text" class="ct-symbol" placeholder="Symbol (optional)" ' +
      'value="' +
      esc((ct && ct.symbol) || "") +
      '"' +
      disAttr +
      " />" +
      '<input type="text" class="ct-lines" placeholder="10-45" ' +
      'value="' +
      esc((ct && ct.lines) || "") +
      '"' +
      disAttr +
      " />" +
      '<select class="ct-kind"' +
      disAttr +
      ">" +
      kinds
        .map(
          (k) =>
            '<option value="' +
            k +
            '"' +
            ((ct && ct.kind) === k ? " selected" : "") +
            ">" +
            (k || "kind...") +
            "</option>"
        )
        .join("") +
      "</select>" +
      '<button class="btn btn-small btn-secondary ct-remove" ' +
      'type="button"' +
      disAttr +
      ">&times;</button></div>"
    );
  }

  function collectTargetRows(targetsBox) {
    if (!targetsBox) {
      return [];
    }
    const rows = Array.from(targetsBox.querySelectorAll(".target-row"));
    return rows.map(function (row) {
      const pathEl = row.querySelector(".ct-path");
      const symEl = row.querySelector(".ct-symbol");
      const linesEl = row.querySelector(".ct-lines");
      const kindEl = row.querySelector(".ct-kind");
      return {
        path: pathEl ? pathEl.value.trim() : "",
        symbol: symEl ? symEl.value.trim() || null : null,
        lines: linesEl ? linesEl.value.trim() || null : null,
        kind: kindEl ? kindEl.value || null : null,
      };
    });
  }

  function wireTargetBox(targetsBox, addBtn, requiredPath) {
    if (!targetsBox) {
      return;
    }
    function wireRemove() {
      targetsBox.querySelectorAll(".ct-remove").forEach(function (btn) {
        btn.onclick = function () {
          if (targetsBox.children.length > 1) {
            btn.parentElement.remove();
          }
        };
      });
    }
    wireRemove();
    if (addBtn) {
      addBtn.onclick = function () {
        targetsBox.insertAdjacentHTML(
          "beforeend",
          makeTargetRowHtml({}, requiredPath, false)
        );
        wireRemove();
      };
    }
  }

  function resolveTargetContext(domainVal, questionVal, fallbackSection) {
    let domId = domainVal || null;
    let secId = fallbackSection || null;
    const qId = questionVal || null;
    if (qId) {
      const matched = (ui.model.decisions || []).find((d) => d.id === qId);
      if (matched) {
        if (!domId) {
          domId = matched.domain;
        }
        if (domId === matched.domain) {
          secId = matched.section;
        } else {
          secId = null;
        }
      }
    }
    if (!domId) {
      secId = null;
    } else if (secId) {
      const domObj = (ui.model.domains || []).find((d) => d.id === domId);
      const validSec =
        domObj &&
        Array.isArray(domObj.sections) &&
        domObj.sections.some((s) => s.id === secId);
      if (!validSec) {
        secId = null;
      }
    }
    return { domain: domId, section: secId, question_id: qId };
  }

  function buildDomainAndDecisionOptions(selectedDomain, selectedDecision) {
    const domOpts = ['<option value="">(optional)</option>'].concat(
      (ui.model.domains || []).map(
        (d) =>
          '<option value="' +
          esc(d.id) +
          '"' +
          (selectedDomain === d.id ? " selected" : "") +
          ">" +
          esc(d.id + " — " + d.title) +
          "</option>"
      )
    );
    const decOpts = ['<option value="">(optional)</option>'].concat(
      (ui.model.decisions || []).map(
        (d) =>
          '<option value="' +
          esc(d.id) +
          '"' +
          (selectedDecision === d.id ? " selected" : "") +
          ">" +
          esc(d.id + " — " + d.title) +
          "</option>"
      )
    );
    return { domOpts: domOpts.join(""), decOpts: decOpts.join("") };
  }

  function openDrillDownModal(prefill) {
    if (AirState.isFrozen(ui.model)) {
      showToast("Review is frozen. Unfreeze first to add drill-down requests.");
      return;
    }
    const pf = prefill || {};
    const initTarget = pf.path
      ? {
          path: pf.path,
          symbol: pf.symbol || "",
          lines: pf.lines || "",
          kind: pf.component_kind || (pf.symbol ? "function" : "file"),
        }
      : { path: "", symbol: "", lines: "", kind: "file" };
    const defaultTitle = pf.path
      ? "Drill down into " + pf.path + (pf.symbol ? " (" + pf.symbol + ")" : "")
      : "";

    const body =
      '<form id="drilldown-form">' +
      '<p class="muted">Records a structured <code>AIR-EXP-*</code> ' +
      "(<code>type: drill_down_code</code>) entry in canonical YAML.</p>" +
      '<div class="form-group"><label>Code Targets (path, symbol, lines, ' +
      "kind)</label>" +
      '<div id="dd-targets">' +
      makeTargetRowHtml(initTarget) +
      "</div>" +
      '<button id="btn-add-target" class="btn btn-small btn-secondary" ' +
      'type="button">+ Add Target</button></div>' +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="dd-mode">Drill-Down Mode</label>' +
      '<select id="dd-mode">' +
      '<option value="architectural_structure">architectural_structure' +
      "</option>" +
      '<option value="function_overview">function_overview</option>' +
      '<option value="line_by_line">line_by_line</option>' +
      "</select></div>" +
      '<div class="form-group"><label for="dd-priority">Priority</label>' +
      '<select id="dd-priority">' +
      '<option value="high">high</option>' +
      '<option value="medium">medium</option>' +
      '<option value="critical">critical</option>' +
      '<option value="low">low</option>' +
      "</select></div></div>" +
      '<div class="form-group"><label for="dd-title">Request Title</label>' +
      '<input id="dd-title" type="text" required value="' +
      esc(defaultTitle) +
      '" placeholder="Explain what to inspect" /></div>' +
      '<div class="form-group"><label for="dd-desc">Description</label>' +
      '<textarea id="dd-desc" required placeholder="Specify questions, ' +
      'invariants, or alternatives to examine..."></textarea></div>' +
      '<button class="btn btn-primary" type="submit">' +
      "Record AIR-EXP Drill-Down</button></form>";

    openModal("Request Code / Structural Drill-Down", body);

    const targetsBox = $("dd-targets");
    function wireRemoveButtons() {
      targetsBox.querySelectorAll(".ct-remove").forEach(function (btn) {
        btn.onclick = function () {
          if (targetsBox.children.length > 1) {
            btn.parentElement.remove();
          }
        };
      });
    }
    wireRemoveButtons();

    $("btn-add-target").onclick = function () {
      targetsBox.insertAdjacentHTML("beforeend", makeTargetRowHtml({}));
      wireRemoveButtons();
    };

    $("drilldown-form").onsubmit = function (ev) {
      ev.preventDefault();
      const rows = Array.from(targetsBox.querySelectorAll(".target-row"));
      const codeTargets = rows.map(function (row) {
        return {
          path: row.querySelector(".ct-path").value.trim(),
          symbol: row.querySelector(".ct-symbol").value.trim() || null,
          lines: row.querySelector(".ct-lines").value.trim() || null,
          kind: row.querySelector(".ct-kind").value || null,
        };
      });
      try {
        const entry = AirState.createDrillDownRequest(
          ui.model,
          {
            domain: pf.domain || null,
            section: pf.section || null,
            question_id: pf.question_id || null,
            code_targets: codeTargets,
            drill_down_mode: $("dd-mode").value,
            priority: $("dd-priority").value,
            title: $("dd-title").value,
            description: $("dd-desc").value,
          },
          ui.reviewer
        );
        saveToLocalStorage();
        closeModal();
        showToast("Recorded drill-down request " + entry.id);
        renderAll();
      } catch (err) {
        showToast(err.message);
      }
    };
  }

  function openRaamlFtaModal(prefill) {
    if (AirState.isFrozen(ui.model)) {
      showToast("Review is frozen. Unfreeze first to add RAAML FTA requests.");
      return;
    }
    const pf = prefill || {};
    const initTarget = pf.path
      ? {
          path: pf.path,
          symbol: pf.symbol || "",
          lines: pf.lines || "",
          kind: pf.component_kind || (pf.symbol ? "function" : "file"),
        }
      : { path: "", symbol: "", lines: "", kind: "" };
    const defaultEvent = pf.unwanted_event || "";
    const slugSeed =
      pf.unwanted_event || pf.decision_title || pf.question_id || "";
    const defaultSubdir = pf.subdir
      ? pf.subdir
      : slugSeed
        ? "fta/" + makeRaamlSlug(slugSeed, "event")
        : "";
    const defaultTitle = pf.title
      ? pf.title
      : pf.question_id
        ? "RAAML FTA for " + pf.question_id + " unwanted event"
        : "";
    const selOpts = buildDomainAndDecisionOptions(
      pf.domain || "",
      pf.question_id || ""
    );

    const body =
      '<form id="raaml-fta-form">' +
      '<p class="muted">Records an on-demand <code>AIR-EXP-*</code> ' +
      "(<code>type: raaml_fta</code>) request for closed " +
      "<code>fta-1.0</code> YAML in <code>docs/70-validation/raaml/</code> " +
      "(based on OMG RAAML 1.1).</p>" +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fta-domain">Target Domain' +
      '</label><select id="fta-domain">' +
      selOpts.domOpts +
      "</select></div>" +
      '<div class="form-group"><label for="fta-question">Target Decision' +
      '</label><select id="fta-question">' +
      selOpts.decOpts +
      "</select></div></div>" +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fta-event">Unwanted Top Event' +
      '</label><input id="fta-event" type="text" required value="' +
      esc(defaultEvent) +
      '" placeholder="e.g. Kernel panic during page fault" /></div>' +
      '<div class="form-group"><label for="fta-subdir">Directory in ' +
      "<code>docs/70-validation/raaml/</code></label>" +
      '<input id="fta-subdir" type="text" value="' +
      esc(defaultSubdir) +
      '" placeholder="fta/kernel-panic" /></div></div>' +
      '<div class="form-group"><label for="fta-controls">Controls to ' +
      "Examine (one per line, optional)</label>" +
      '<textarea id="fta-controls" placeholder="Guard page barrier">' +
      "</textarea></div>" +
      '<div class="form-group"><label>Target Components (optional)</label>' +
      '<div id="fta-targets">' +
      makeTargetRowHtml(initTarget, false, false) +
      "</div>" +
      '<button id="btn-fta-add-target" class="btn btn-small btn-secondary" ' +
      'type="button">+ Add Target</button></div>' +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fta-title">Request Title</label>' +
      '<input id="fta-title" type="text" required value="' +
      esc(defaultTitle) +
      '" placeholder="Fault Tree Analysis for unwanted event" /></div>' +
      '<div class="form-group"><label for="fta-priority">Priority</label>' +
      '<select id="fta-priority">' +
      '<option value="high">high</option>' +
      '<option value="medium">medium</option>' +
      '<option value="critical">critical</option>' +
      '<option value="low">low</option>' +
      "</select></div></div>" +
      '<div class="form-group"><label for="fta-desc">Description</label>' +
      '<textarea id="fta-desc" required placeholder="Describe fault paths, ' +
      'barriers, or INHIBIT gates to examine..."></textarea></div>' +
      '<button class="btn btn-primary" type="submit">' +
      "Record AIR-EXP RAAML FTA</button></form>";

    openModal("Request On-Demand RAAML FTA", body);

    if (pf.domain) {
      $("fta-domain").value = pf.domain;
    }
    if (pf.question_id) {
      $("fta-question").value = pf.question_id;
    }

    const targetsBox = $("fta-targets");
    wireTargetBox(targetsBox, $("btn-fta-add-target"), false);

    $("raaml-fta-form").onsubmit = function (ev) {
      ev.preventDefault();
      const ftaDom = $("fta-domain").value;
      const ftaFallbackSec =
        !pf.domain || ftaDom === pf.domain ? pf.section || null : null;
      const ctx = resolveTargetContext(
        ftaDom,
        $("fta-question").value,
        ftaFallbackSec
      );
      const controls = $("fta-controls")
        .value.split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      try {
        const entry = AirState.createRaamlFtaRequest(
          ui.model,
          {
            domain: ctx.domain,
            section: ctx.section,
            question_id: ctx.question_id,
            code_targets: collectTargetRows(targetsBox),
            priority: $("fta-priority").value,
            title: $("fta-title").value,
            description: $("fta-desc").value,
            raaml_request: {
              unwanted_event: $("fta-event").value,
              subdir: $("fta-subdir").value || null,
              controls_to_examine: controls,
            },
          },
          ui.reviewer
        );
        saveToLocalStorage();
        closeModal();
        showToast("Recorded RAAML FTA request " + entry.id);
        renderAll();
      } catch (err) {
        showToast(err.message);
      }
    };
  }

  function openRaamlFmeaModal(prefill) {
    if (AirState.isFrozen(ui.model)) {
      showToast(
        "Review is frozen. Unfreeze first to add RAAML FMEA requests."
      );
      return;
    }
    const pf = prefill || {};
    const initTarget = pf.path
      ? {
          path: pf.path,
          symbol: pf.symbol || "",
          lines: pf.lines || "",
          kind: pf.component_kind || (pf.symbol ? "function" : "file"),
        }
      : { path: "", symbol: "", lines: "", kind: "" };
    const compName = suggestComponentName(pf);
    const defaultSubdir = pf.subdir
      ? pf.subdir
      : compName
        ? "fmea/" + makeRaamlSlug(compName, "component")
        : "";
    const defaultTitle = pf.title
      ? pf.title
      : compName
        ? "RAAML FMEA for " + compName
        : "";
    const selOpts = buildDomainAndDecisionOptions(
      pf.domain || "",
      pf.question_id || ""
    );

    const body =
      '<form id="raaml-fmea-form">' +
      '<p class="muted">Records an on-demand <code>AIR-EXP-*</code> ' +
      "(<code>type: raaml_fmea</code>) request for closed " +
      "<code>fmea-1.0</code> YAML in <code>docs/70-validation/raaml/</code> " +
      "(based on OMG RAAML 1.1).</p>" +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fmea-domain">Target Domain' +
      '</label><select id="fmea-domain">' +
      selOpts.domOpts +
      "</select></div>" +
      '<div class="form-group"><label for="fmea-question">Target Decision' +
      '</label><select id="fmea-question">' +
      selOpts.decOpts +
      "</select></div></div>" +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fmea-component">Target Component' +
      '</label><input id="fmea-component" type="text" required value="' +
      esc(compName) +
      '" placeholder="e.g. page-allocator" /></div>' +
      '<div class="form-group"><label for="fmea-subdir">Directory in ' +
      "<code>docs/70-validation/raaml/</code></label>" +
      '<input id="fmea-subdir" type="text" value="' +
      esc(defaultSubdir) +
      '" placeholder="fmea/page-allocator" /></div></div>' +
      '<div class="form-group"><label>Failure Mode Types ' +
      "(7 RAAML classes)</label>" +
      makeFailureModeCheckboxesHtml("fmea-modes", pf.failure_modes, false) +
      "</div>" +
      '<div class="form-group"><label for="fmea-rpn">RPN Scale ' +
      '(optional)</label><input id="fmea-rpn" type="text" value="' +
      esc(pf.rpn_scale_note || "") +
      '" placeholder="SEV 1-10, DET 1-10, OCC probability" /></div>' +
      '<div class="form-group"><label>Target Components (optional)</label>' +
      '<div id="fmea-targets">' +
      makeTargetRowHtml(initTarget, false, false) +
      "</div>" +
      '<button id="btn-fmea-add-target" class="btn btn-small btn-secondary" ' +
      'type="button">+ Add Target</button></div>' +
      '<div class="grid-two">' +
      '<div class="form-group"><label for="fmea-title">Request Title</label>' +
      '<input id="fmea-title" type="text" required value="' +
      esc(defaultTitle) +
      '" placeholder="FMEA for component failure modes" /></div>' +
      '<div class="form-group"><label for="fmea-priority">Priority</label>' +
      '<select id="fmea-priority">' +
      '<option value="high">high</option>' +
      '<option value="medium">medium</option>' +
      '<option value="critical">critical</option>' +
      '<option value="low">low</option>' +
      "</select></div></div>" +
      '<div class="form-group"><label for="fmea-desc">Description</label>' +
      '<textarea id="fmea-desc" required placeholder="Describe failure ' +
      'modes, causes, effects, and detection controls..."></textarea></div>' +
      '<button class="btn btn-primary" type="submit">' +
      "Record AIR-EXP RAAML FMEA</button></form>";

    openModal("Request On-Demand RAAML FMEA", body);

    if (pf.domain) {
      $("fmea-domain").value = pf.domain;
    }
    if (pf.question_id) {
      $("fmea-question").value = pf.question_id;
    }

    const targetsBox = $("fmea-targets");
    wireTargetBox(targetsBox, $("btn-fmea-add-target"), false);

    $("raaml-fmea-form").onsubmit = function (ev) {
      ev.preventDefault();
      const fmeaDom = $("fmea-domain").value;
      const fmeaFallbackSec =
        !pf.domain || fmeaDom === pf.domain ? pf.section || null : null;
      const ctx = resolveTargetContext(
        fmeaDom,
        $("fmea-question").value,
        fmeaFallbackSec
      );
      const checkedModes = Array.from(
        $("raaml-fmea-form").querySelectorAll('input[name="fmea-modes"]')
      )
        .filter((cb) => cb.checked)
        .map((cb) => cb.value);
      try {
        const entry = AirState.createRaamlFmeaRequest(
          ui.model,
          {
            domain: ctx.domain,
            section: ctx.section,
            question_id: ctx.question_id,
            code_targets: collectTargetRows(targetsBox),
            priority: $("fmea-priority").value,
            title: $("fmea-title").value,
            description: $("fmea-desc").value,
            raaml_request: {
              component_name: $("fmea-component").value,
              subdir: $("fmea-subdir").value || null,
              failure_modes: checkedModes,
              rpn_scale_note: $("fmea-rpn").value || null,
            },
          },
          ui.reviewer
        );
        saveToLocalStorage();
        closeModal();
        showToast("Recorded RAAML FMEA request " + entry.id);
        renderAll();
      } catch (err) {
        showToast(err.message);
      }
    };
  }

  function openExportModal(mode) {
    const yamlText = AirState.exportYaml(ui.model);
    const fname = resolveDirectSaveFilename(mode);
    const targetPath = AirState.targetOutputPath(fname, ui.targetYamlDir);
    const hasFsApi = typeof window.showSaveFilePicker === "function";
    const serverMode = hasServerSave();
    const fsBtnLabel = serverMode
      ? "Save As..."
      : "Save to docs/70-validation/air/...";

    const body =
      '<div class="callout-path"><strong>Target YAML path:</strong> ' +
      "Save this file to <code>" +
      esc(targetPath) +
      "</code> in the target repository.</div>" +
      '<div class="form-group"><label for="export-fname">Filename</label>' +
      '<input id="export-fname" type="text" value="' +
      esc(fname) +
      '" /></div>' +
      '<div class="inline-list" style="margin-bottom:12px">' +
      (serverMode
        ? '<button id="btn-server-save" class="btn btn-success" ' +
          'type="button">Save to docs/70-validation/air/...</button>'
        : "") +
      '<button id="btn-dl-yaml" class="btn btn-primary" type="button">' +
      "Download YAML</button>" +
      (hasFsApi
        ? '<button id="btn-fs-save" class="btn ' +
          (serverMode ? "btn-secondary" : "btn-success") +
          '" type="button">' +
          fsBtnLabel +
          "</button>"
        : "") +
      '<button id="btn-copy-yaml" class="btn btn-secondary" type="button">' +
      "Copy YAML</button>" +
      '<button id="btn-reviewer-fname" class="btn btn-secondary btn-small" ' +
      'type="button">Use Per-Reviewer Filename</button></div>' +
      '<pre id="export-preview" style="max-height:340px">' +
      esc(yamlText) +
      "</pre>";

    openModal("Export Canonical AIR Review YAML", body);

    $("btn-reviewer-fname").onclick = function () {
      $("export-fname").value = AirState.defaultExportFilename(
        ui.model,
        ui.reviewer,
        "reviewer"
      );
    };

    if (serverMode && $("btn-server-save")) {
      $("btn-server-save").onclick = async function () {
        const name = $("export-fname").value.trim() || fname;
        try {
          await saveViaServer(name, yamlText);
        } catch (err) {
          showToast("Save failed: " + err.message);
        }
      };
    }

    $("btn-dl-yaml").onclick = function () {
      const name = $("export-fname").value.trim() || fname;
      const blob = new Blob([yamlText], { type: "text/yaml;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      markSaved(
        name,
        "Downloaded " + name + " — move into " + ui.targetYamlDir + "/"
      );
    };

    if (hasFsApi && $("btn-fs-save")) {
      $("btn-fs-save").onclick = async function () {
        const name = $("export-fname").value.trim() || fname;
        try {
          const handle = await window.showSaveFilePicker(
            buildSavePickerOptions(name)
          );
          await writeYamlToHandle(handle, yamlText);
        } catch (err) {
          if (err && err.name !== "AbortError") {
            showToast("Save failed: " + err.message);
          }
        }
      };
    }

    $("btn-copy-yaml").onclick = function () {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(yamlText).then(
          function () {
            showToast("Copied YAML to clipboard.");
          },
          function () {
            showToast("Clipboard copy blocked by browser.");
          }
        );
      }
    };
  }

  function openClearMyReviewModal() {
    if (!ui.model) {
      return;
    }
    if (AirState.isFrozen(ui.model)) {
      showToast(
        "Review is frozen. Unfreeze first to clear approvals and comments."
      );
      return;
    }
    if (!AirState.isValidActor(ui.reviewer)) {
      showToast("Set a valid reviewer name and email first.");
      return;
    }
    const c = AirState.countReviewerContributions(ui.model, ui.reviewer);
    const totalOwnApps = c.ownApprovals + c.ownReviewApprovals;
    const totalOtherApps = c.otherApprovals + c.otherReviewApprovals;
    const body =
      '<div class="warning-box"><strong>Scope: Active Reviewer Only</strong> ' +
      "Only approvals and comments belonging to <strong>" +
      esc(ui.reviewer.name) +
      "</strong> (&lt;" +
      esc(ui.reviewer.email) +
      "&gt;) will be cleared across this review.</div>" +
      "<p><strong>Your recorded items:</strong> " +
      esc(totalOwnApps) +
      " approval(s), " +
      esc(c.ownComments) +
      " comment(s).</p>" +
      "<p class=\"muted\"><strong>Preserved items from other reviewers:" +
      "</strong> " +
      esc(totalOtherApps) +
      " approval(s), " +
      esc(c.otherComments) +
      " comment(s) (never modified by this action).</p>" +
      '<div class="form-group"><label class="checkbox-item">' +
      '<input id="clear-reset-defaults" type="checkbox" />' +
      "<span>Also reset review items (with no remaining approvals) to " +
      "original empty defaults</span></label></div>" +
      '<div class="inline-list">' +
      '<button id="btn-confirm-clear-all" class="btn btn-danger" ' +
      'type="button">Clear My Approvals &amp; Comments</button>' +
      '<button id="btn-cancel-clear-all" class="btn btn-secondary" ' +
      'type="button">Cancel</button></div>';

    openModal("Clear My Approvals & Comments", body);

    $("btn-cancel-clear-all").onclick = closeModal;
    $("btn-confirm-clear-all").onclick = function () {
      const resetBox = $("clear-reset-defaults");
      const resetDefaults = Boolean(resetBox && resetBox.checked);
      try {
        const res = AirState.clearReviewerApprovalsAndComments(
          ui.model,
          ui.reviewer,
          { resetItemsToDefaults: resetDefaults }
        );
        const totalApps = res.approvalsRemoved + res.reviewApprovalsRemoved;
        const anyChange =
          totalApps > 0 || res.commentsRemoved > 0 || res.itemsReset > 0;
        if (anyChange) {
          saveToLocalStorage();
        }
        closeModal();
        if (anyChange) {
          showToast(
            "Cleared " +
              totalApps +
              " approval(s) and " +
              res.commentsRemoved +
              " comment(s)" +
              (res.itemsReset > 0
                ? " and reset " + res.itemsReset + " item(s)"
                : "") +
              " for " +
              ui.reviewer.email +
              "."
          );
          renderAll();
        } else {
          showToast(
            "No approvals or comments found for " + ui.reviewer.email + "."
          );
        }
      } catch (err) {
        showToast(err.message);
      }
    };
  }

  function wireMainEvents() {
    const main = $("main-content");

    main.querySelectorAll(".mermaid-render[data-mermaid-src]").forEach(
      function (box, idx) {
        const src = decodeURIComponent(box.dataset.mermaidSrc || "");
        const rid = (box.dataset.mermaidId || "diag") + "-" + idx;
        AirMermaid.renderDiagram(src, rid)
          .then(function (svg) {
            if (svg) {
              box.innerHTML = svg;
            }
          })
          .catch(function () {});
      }
    );

    main.querySelectorAll("[data-jump-dec]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        focusDecisionCard(btn.dataset.jumpDec);
      });
    });

    main.querySelectorAll("[data-jump-raaml]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        focusRaamlCard(btn.dataset.jumpRaaml);
      });
    });

    main.querySelectorAll("[data-raaml-filter]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        ui.raamlFilter = btn.dataset.raamlFilter || "all";
        renderAll();
      });
    });

    main.querySelectorAll("a[data-air-link-kind]").forEach(function (link) {
      link.addEventListener("click", function (ev) {
        const kind = link.dataset.airLinkKind;
        if (kind === "raaml_transfer") {
          return;
        }
        ev.preventDefault();
        if (kind === "decision") {
          focusDecisionCard(link.dataset.airTargetId || "");
        } else if (kind === "walkthrough") {
          focusWalkthroughCard(link.dataset.airTargetId || "");
        } else if (kind === "raaml_analysis") {
          focusRaamlCard(link.dataset.airTargetId || "");
        } else if (kind === "component") {
          let parentRaId = null;
          let cur = link.parentElement;
          while (cur) {
            if (cur.dataset && cur.dataset.raamlEmbed) {
              parentRaId = cur.dataset.raamlEmbed;
              break;
            }
            cur = cur.parentElement;
          }
          const parentRa = parentRaId
            ? (ui.model.raaml_analyses || []).find((r) => r.id === parentRaId)
            : null;
          const relDecId =
            parentRa &&
            Array.isArray(parentRa.related_decisions) &&
            parentRa.related_decisions.length > 0
              ? parentRa.related_decisions[0]
              : null;
          const relDec = relDecId
            ? (ui.model.decisions || []).find((d) => d.id === relDecId)
            : null;
          openDrillDownModal({
            path: link.dataset.airPath || "",
            symbol: link.dataset.airSymbol || "",
            lines: link.dataset.airLines || "",
            component_kind: link.dataset.airComponentKind || "",
            domain: relDec ? relDec.domain : null,
            section: relDec ? relDec.section : null,
            question_id: relDec ? relDec.id : null,
          });
        }
      });
    });

    main.querySelectorAll("[data-raaml-approve]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const raId = btn.dataset.raamlApprove;
        try {
          AirState.approveRaamlAnalysis(
            ui.model,
            raId,
            "approved",
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Approved RAAML analysis " + raId);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-raaml-reject]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const raId = btn.dataset.raamlReject;
        try {
          AirState.approveRaamlAnalysis(
            ui.model,
            raId,
            "rejected",
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Rejected RAAML analysis " + raId);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-raaml-unapprove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const raId = btn.dataset.raamlUnapprove;
        try {
          AirState.unapproveRaamlAnalysis(ui.model, raId, ui.reviewer);
          saveToLocalStorage();
          showToast("Unapproved RAAML analysis " + raId);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-raaml-reset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const raId = btn.dataset.raamlReset;
        try {
          const res = AirState.resetRaamlToDefault(ui.model, raId, ui.reviewer);
          if (res.changed) {
            saveToLocalStorage();
            showToast(
              res.otherApprovalsRemaining
                ? "Cleared your RAAML entries; another reviewer's record " +
                    "remains."
                : "Reset RAAML analysis " + raId + " to defaults."
            );
            renderAll();
          } else {
            showToast(
              "No entries to clear for " + ui.reviewer.email + " on " +
                raId + "."
            );
          }
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-del-raaml-cmt]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.removeRaamlComment(
            ui.model,
            btn.dataset.delRaamlCmt,
            btn.dataset.cmtId,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Removed your RAAML comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-raaml-comment-form]").forEach(function (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const raId = form.dataset.raamlCommentForm;
        const inputEl = $("raaml-cmt-" + raId);
        const text = inputEl ? inputEl.value : "";
        try {
          AirState.addRaamlComment(ui.model, raId, text, ui.reviewer);
          saveToLocalStorage();
          showToast("Added RAAML comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    const newRaamlFtaBtn = $("btn-raaml-new-fta");
    if (newRaamlFtaBtn) {
      newRaamlFtaBtn.addEventListener("click", function () {
        openRaamlFtaModal({});
      });
    }

    const newRaamlFmeaBtn = $("btn-raaml-new-fmea");
    if (newRaamlFmeaBtn) {
      newRaamlFmeaBtn.addEventListener("click", function () {
        openRaamlFmeaModal({});
      });
    }

    main.querySelectorAll("[data-drilldown-ev]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const data = JSON.parse(decodeURIComponent(btn.dataset.drilldownEv));
        openDrillDownModal(data);
      });
    });

    main.querySelectorAll("[data-raaml-fta-dec]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const data = JSON.parse(decodeURIComponent(btn.dataset.raamlFtaDec));
        openRaamlFtaModal(data);
      });
    });

    main.querySelectorAll("[data-raaml-fmea-ev]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const data = JSON.parse(decodeURIComponent(btn.dataset.raamlFmeaEv));
        openRaamlFmeaModal(data);
      });
    });

    const decForm = $("decision-form");
    if (decForm) {
      const activeDec = (ui.model.decisions || []).find(
        (d) => d.id === ui.selectedDecisionId
      );
      main.querySelectorAll('input[name="dec-option"]').forEach(function (inp) {
        inp.addEventListener("change", function () {
          if (!activeDec || !inp.checked) {
            return;
          }
          const optObj = (activeDec.options || []).find(
            (o) => o.id === inp.value
          );
          const dispEl = $("dec-disposition");
          if (optObj && optObj.is_other) {
            dispEl.value = "custom_solution";
          } else if (
            activeDec.current_implementation &&
            inp.value === activeDec.current_implementation.option_id
          ) {
            dispEl.value = "accept_existing";
          } else {
            dispEl.value = "change_to_option";
          }
        });
      });

      const dispEl = $("dec-disposition");
      if (dispEl) {
        dispEl.addEventListener("change", function () {
          if (!activeDec) {
            return;
          }
          const val = dispEl.value;
          const radios = main.querySelectorAll('input[name="dec-option"]');
          if (val === "accept_existing") {
            const currOpt =
              (activeDec.current_implementation &&
                activeDec.current_implementation.option_id) ||
              null;
            radios.forEach(function (r) {
              r.checked = currOpt !== null && r.value === currOpt;
            });
          } else if (val === "custom_solution") {
            const otherOpt = (activeDec.options || []).find(
              (o) => o.is_other === true
            );
            radios.forEach(function (r) {
              r.checked = Boolean(otherOpt && r.value === otherOpt.id);
            });
          } else if (
            val === "pending" ||
            val === "defer" ||
            val === "not_applicable" ||
            val === "requires_investigation"
          ) {
            radios.forEach(function (r) {
              r.checked = false;
            });
          }
        });
      }

      const saveDecision = function (approveFlag) {
        const checked = main.querySelector('input[name="dec-option"]:checked');
        const disp = $("dec-disposition").value;
        const currOpt =
          activeDec && activeDec.current_implementation
            ? activeDec.current_implementation.option_id || null
            : null;
        const selOpt =
          disp === "accept_existing"
            ? currOpt
            : checked
              ? checked.value
              : null;
        const custom = $("dec-custom").value;
        const addReqs = $("dec-add-reqs").value.split("\n");
        try {
          AirState.updateDecision(
            ui.model,
            ui.selectedDecisionId,
            {
              disposition: disp,
              selected_option_id: selOpt,
              custom_solution: custom,
              additional_requirements: addReqs,
              approve: approveFlag,
            },
            ui.reviewer
          );
          saveToLocalStorage();
          showToast(
            approveFlag
              ? "Approved " + ui.selectedDecisionId
              : "Saved " + ui.selectedDecisionId
          );
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      };

      decForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        saveDecision(false);
      });

      const appBtn = $("btn-approve-dec");
      if (appBtn) {
        appBtn.addEventListener("click", function () {
          saveDecision(true);
        });
      }

      const unappBtn = $("btn-unapprove-dec");
      if (unappBtn) {
        unappBtn.addEventListener("click", function () {
          try {
            AirState.unapproveDecision(
              ui.model,
              ui.selectedDecisionId,
              ui.reviewer
            );
            saveToLocalStorage();
            showToast("Unapproved " + ui.selectedDecisionId);
            renderAll();
          } catch (err) {
            showToast(err.message);
          }
        });
      }

      const resetDecBtn = $("btn-reset-dec");
      if (resetDecBtn) {
        resetDecBtn.addEventListener("click", function () {
          try {
            const res = AirState.resetDecisionToDefault(
              ui.model,
              ui.selectedDecisionId,
              ui.reviewer
            );
            if (res.changed) {
              saveToLocalStorage();
              showToast(
                res.otherApprovalsRemaining
                  ? "Cleared your approval and comments; another reviewer's " +
                      "record remains."
                  : "Reset " + ui.selectedDecisionId + " to defaults."
              );
              renderAll();
            } else {
              showToast(
                "No entries to clear for " +
                  ui.reviewer.email +
                  " on " +
                  ui.selectedDecisionId +
                  "."
              );
            }
          } catch (err) {
            showToast(err.message);
          }
        });
      }
    }

    main.querySelectorAll("[data-del-dec-cmt]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.removeDecisionComment(
            ui.model,
            ui.selectedDecisionId,
            btn.dataset.delDecCmt,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Removed your comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    const cmtForm = $("comment-form");
    if (cmtForm) {
      cmtForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        try {
          AirState.addDecisionComment(
            ui.model,
            ui.selectedDecisionId,
            $("dec-comment-text").value,
            [],
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Added comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    }

    main.querySelectorAll("[data-kc-id]").forEach(function (ta) {
      ta.addEventListener("change", function () {
        try {
          AirState.updateKnowledgeCheckResponse(
            ui.model,
            ta.dataset.kcDom,
            ta.dataset.kcId,
            ta.value
          );
          saveToLocalStorage();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-cw-approve]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const cwId = btn.dataset.cwApprove;
        const checkedOpt = main.querySelector(
          'input[name="cw-opt-' + cwId + '"]:checked'
        );
        const selOpt = checkedOpt ? checkedOpt.value : null;
        try {
          AirState.approveWalkthrough(
            ui.model,
            cwId,
            "approved",
            selOpt,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Approved walkthrough " + cwId);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-cw-unapprove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const cwId = btn.dataset.cwUnapprove;
        try {
          AirState.unapproveWalkthrough(ui.model, cwId, ui.reviewer);
          saveToLocalStorage();
          showToast("Unapproved walkthrough " + cwId);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-cw-reset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const cwId = btn.dataset.cwReset;
        try {
          const res = AirState.resetWalkthroughToDefault(
            ui.model,
            cwId,
            ui.reviewer
          );
          if (res.changed) {
            saveToLocalStorage();
            showToast(
              res.otherApprovalsRemaining
                ? "Cleared your walkthrough entries; another reviewer's " +
                    "record remains."
                : "Reset walkthrough " + cwId + " to defaults."
            );
            renderAll();
          } else {
            showToast(
              "No entries to clear for " + ui.reviewer.email + " on " +
                cwId + "."
            );
          }
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-del-cw-cmt]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.removeWalkthroughComment(
            ui.model,
            btn.dataset.delCwCmt,
            btn.dataset.cmtId,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Removed your walkthrough comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-cw-comment]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const text = window.prompt("Walkthrough comment:");
        if (!text) {
          return;
        }
        try {
          AirState.addWalkthroughComment(
            ui.model,
            btn.dataset.cwComment,
            text,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Added walkthrough comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-ann-approve]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.approveAnnotation(
            ui.model,
            btn.dataset.annApprove,
            Number.parseInt(btn.dataset.annIdx, 10),
            "approved",
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Approved code annotation.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-ann-unapprove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.unapproveAnnotation(
            ui.model,
            btn.dataset.annUnapprove,
            Number.parseInt(btn.dataset.annIdx, 10),
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Unapproved code annotation.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-ann-reset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          const res = AirState.resetAnnotationToDefault(
            ui.model,
            btn.dataset.annReset,
            Number.parseInt(btn.dataset.annIdx, 10),
            ui.reviewer
          );
          if (res.changed) {
            saveToLocalStorage();
            showToast(
              res.otherApprovalsRemaining
                ? "Cleared your annotation entries; another reviewer's " +
                    "approval remains."
                : "Reset code annotation to defaults."
            );
            renderAll();
          } else {
            showToast(
              "No annotation entries to clear for " + ui.reviewer.email + "."
            );
          }
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-del-ann-cmt]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        try {
          AirState.removeAnnotationComment(
            ui.model,
            btn.dataset.delAnnCmt,
            Number.parseInt(btn.dataset.annIdx, 10),
            btn.dataset.cmtId,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Removed your annotation comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    main.querySelectorAll("[data-ann-comment]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const text = window.prompt("Annotation comment:");
        if (!text) {
          return;
        }
        try {
          AirState.addAnnotationComment(
            ui.model,
            btn.dataset.annComment,
            Number.parseInt(btn.dataset.annIdx, 10),
            text,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Added annotation comment.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    const newCwBtn = $("btn-new-cw-req");
    if (newCwBtn) {
      newCwBtn.addEventListener("click", function () {
        openDrillDownModal({});
      });
    }

    const openDdBtn = $("btn-open-drilldown");
    if (openDdBtn) {
      openDdBtn.addEventListener("click", function () {
        openDrillDownModal({});
      });
    }

    const openFtaBtn = $("btn-open-raaml-fta");
    if (openFtaBtn) {
      openFtaBtn.addEventListener("click", function () {
        openRaamlFtaModal({});
      });
    }

    const openFmeaBtn = $("btn-open-raaml-fmea");
    if (openFmeaBtn) {
      openFmeaBtn.addEventListener("click", function () {
        openRaamlFmeaModal({});
      });
    }

    const freezeBtn = $("btn-freeze");
    if (freezeBtn) {
      freezeBtn.addEventListener("click", function () {
        try {
          AirState.freezeReview(ui.model);
          saveToLocalStorage();
          showToast("Review frozen and sealed with SHA-256.");
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    }

    const unfreezeBtn = $("btn-unfreeze");
    if (unfreezeBtn) {
      unfreezeBtn.addEventListener("click", function () {
        AirState.unfreezeReview(ui.model);
        saveToLocalStorage();
        showToast("Review unfrozen for editing.");
        renderAll();
      });
    }

    const expFrozenBtn = $("btn-export-frozen");
    if (expFrozenBtn) {
      expFrozenBtn.addEventListener("click", function () {
        openExportModal("frozen");
      });
    }

    const expManifestBtn = $("btn-export-manifest");
    if (expManifestBtn) {
      expManifestBtn.addEventListener("click", function () {
        const manifest = AirState.buildHandoverManifest(
          ui.model,
          ui.targetYamlDir
        );
        const ver = (ui.model.review && ui.model.review.version) || "1.0";
        const fname = "air-review-v" + ver + "-handover-manifest.json";
        const text = JSON.stringify(manifest, null, 2) + "\n";
        const blob = new Blob([text], {
          type: "application/json;charset=utf-8",
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showToast(
          "Downloaded " + fname + " — move into " + ui.targetYamlDir + "/"
        );
      });
    }

    const expForm = $("expansion-form");
    if (expForm) {
      const expTypeEl = $("exp-type");
      const ftaPanel = $("exp-raaml-fta-panel");
      const fmeaPanel = $("exp-raaml-fmea-panel");
      const ftaEventEl = $("exp-fta-event");
      const fmeaCompEl = $("exp-fmea-component");
      const kindEl = $("exp-kind");

      wireTargetBox(
        $("exp-fta-targets"),
        $("btn-exp-fta-add-target"),
        false
      );
      wireTargetBox(
        $("exp-fmea-targets"),
        $("btn-exp-fmea-add-target"),
        false
      );

      const syncRaamlPanels = function () {
        if (!expTypeEl) {
          return;
        }
        const curType = expTypeEl.value;
        const isFta = curType === "raaml_fta";
        const isFmea = curType === "raaml_fmea";
        if (ftaPanel) {
          ftaPanel.hidden = !isFta;
        }
        if (fmeaPanel) {
          fmeaPanel.hidden = !isFmea;
        }
        if (ftaEventEl) {
          ftaEventEl.required = isFta;
        }
        if (fmeaCompEl) {
          fmeaCompEl.required = isFmea;
        }
        if ((isFta || isFmea) && kindEl) {
          kindEl.value = "investigation";
        }
      };

      if (expTypeEl) {
        expTypeEl.addEventListener("change", syncRaamlPanels);
        syncRaamlPanels();
      }

      expForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        try {
          const domEl = $("exp-domain");
          const qEl = $("exp-question");
          const covEl = $("exp-coverage");
          const outEl = $("exp-outputs");
          const reqType = $("exp-type").value;
          const ctx = resolveTargetContext(
            domEl && domEl.value ? domEl.value : "",
            qEl && qEl.value ? qEl.value : "",
            null
          );
          const payload = {
            type: reqType,
            kind: kindEl ? kindEl.value : undefined,
            priority: $("exp-priority").value,
            domain: ctx.domain,
            section: ctx.section,
            question_id: ctx.question_id,
            title: $("exp-title").value,
            description: $("exp-desc").value,
            required_coverage: covEl ? covEl.value.split("\n") : [],
            expected_outputs: outEl ? outEl.value.split("\n") : [],
          };
          if (reqType === "raaml_fta") {
            const ctrlEl = $("exp-fta-controls");
            const subEl = $("exp-fta-subdir");
            payload.code_targets = collectTargetRows($("exp-fta-targets"));
            payload.raaml_request = {
              unwanted_event: ftaEventEl ? ftaEventEl.value : "",
              subdir: subEl && subEl.value ? subEl.value : null,
              controls_to_examine: ctrlEl ? ctrlEl.value.split("\n") : [],
            };
          } else if (reqType === "raaml_fmea") {
            const subEl = $("exp-fmea-subdir");
            const rpnEl = $("exp-fmea-rpn");
            const checkedModes = Array.from(
              expForm.querySelectorAll('input[name="exp-fmea-modes"]')
            )
              .filter((cb) => cb.checked)
              .map((cb) => cb.value);
            payload.code_targets = collectTargetRows($("exp-fmea-targets"));
            payload.raaml_request = {
              component_name: fmeaCompEl ? fmeaCompEl.value : "",
              subdir: subEl && subEl.value ? subEl.value : null,
              failure_modes: checkedModes,
              rpn_scale_note: rpnEl && rpnEl.value ? rpnEl.value : null,
            };
          }
          const entry = AirState.createExpansionRequest(
            ui.model,
            payload,
            ui.reviewer
          );
          saveToLocalStorage();
          showToast("Recorded expansion request " + entry.id);
          renderAll();
        } catch (err) {
          showToast(err.message);
        }
      });
    }
  }

  function renderMain() {
    const main = $("main-content");
    if (!ui.model) {
      main.innerHTML =
        '<div class="card"><p>Import an AIR Review YAML file from ' +
        "<code>docs/70-validation/air/</code> to start.</p></div>";
      return;
    }
    if (ui.view === "dashboard") {
      main.innerHTML = renderDashboard();
    } else if (ui.view === "decision") {
      main.innerHTML = renderDecisionView(ui.selectedDecisionId);
    } else if (ui.view === "walkthroughs") {
      main.innerHTML = renderWalkthroughsView();
    } else if (ui.view === "raaml") {
      main.innerHTML = renderRaamlView();
    } else if (ui.view === "evolution") {
      main.innerHTML = renderEvolutionView();
    } else if (ui.view === "uncertainties") {
      main.innerHTML = renderUncertaintiesView();
    } else if (ui.view === "history") {
      main.innerHTML = renderHistoryView();
    }
    wireMainEvents();
    if (
      window.AirExternalLinks &&
      typeof window.AirExternalLinks.processTree === "function"
    ) {
      window.AirExternalLinks.processTree(main);
    }
  }

  function renderAll() {
    updateTopbar();
    renderSidebar();
    renderMain();
  }

  function loadYamlString(yamlText, filename) {
    const parsed = AirYaml.parse(yamlText);
    if (!parsed || !parsed.review || !parsed.domains) {
      throw new Error("Invalid AIR Review YAML structure.");
    }
    ui.model = parsed;
    if (filename) {
      ui.sourceFilename = filename;
    }
    if (!AirState.isValidActor(ui.reviewer)) {
      ui.reviewer = AirState.resolveInitialReviewer(
        ui.model,
        BOOT.gitReviewer
      );
    }
    $("reviewer-name").value = ui.reviewer.name;
    $("reviewer-email").value = ui.reviewer.email;
    const decs = ui.model.decisions || [];
    const hasCurrent = decs.some((d) => d.id === ui.selectedDecisionId);
    if (!hasCurrent) {
      ui.selectedDecisionId = decs.length > 0 ? decs[0].id : null;
    }
    const cws = ui.model.code_walkthroughs || [];
    if (!cws.some((cw) => cw.id === ui.selectedWalkthroughId)) {
      ui.selectedWalkthroughId = null;
    }
    const raamls = ui.model.raaml_analyses || [];
    if (!raamls.some((r) => r.id === ui.selectedRaamlId)) {
      ui.selectedRaamlId = null;
    }
    renderAll();
  }

  function applyLocationHash() {
    if (!ui.model || !window.location) {
      return;
    }
    const raw =
      typeof window.location.hash === "string" ? window.location.hash : "";
    if (!raw || raw === "#") {
      return;
    }
    const clean = raw.replace(/^#/, "");
    if (clean === "raaml") {
      ui.view = "raaml";
      renderAll();
      return;
    }
    const slash = clean.indexOf("/");
    if (slash < 0) {
      return;
    }
    const prefix = clean.slice(0, slash);
    let rest = clean.slice(slash + 1);
    try {
      rest = decodeURIComponent(rest);
    } catch (_err) {
      // Keep raw string if malformed percent-encoding.
    }
    if (prefix === "decision" && rest) {
      focusDecisionCard(rest);
    } else if (prefix === "walkthrough" && rest) {
      focusWalkthroughCard(rest);
    } else if (prefix === "raaml" && rest) {
      focusRaamlCard(rest);
    } else if (prefix === "component" && rest) {
      openDrillDownModal({ path: rest });
    }
  }

  function init() {
    syncRaamlEmbedStyles();
    document.querySelectorAll(".nav-item").forEach(function (btn) {
      btn.addEventListener("click", function () {
        ui.view = btn.dataset.view;
        renderAll();
      });
    });

    document.querySelectorAll("[data-cat-filter]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        ui.categoryFilter = btn.dataset.catFilter;
        renderSidebar();
      });
    });

    $("nav-search").addEventListener("input", function (ev) {
      ui.searchQuery = ev.target.value;
      renderSidebar();
    });

    const syncReviewer = function () {
      const prevEmail = String(ui.reviewer.email || "").trim().toLowerCase();
      const prevValid = AirState.isValidActor(ui.reviewer);
      ui.reviewer = AirState.normalizeActor({
        name: $("reviewer-name").value,
        email: $("reviewer-email").value,
      });
      if (
        ui.model &&
        !AirState.isFrozen(ui.model) &&
        ui.model.review.status !== "approved" &&
        AirState.isValidActor(ui.reviewer)
      ) {
        ui.model.review.reviewer = ui.reviewer;
      }
      updateTopbar();
      const nextEmail = String(ui.reviewer.email || "").trim().toLowerCase();
      const nextValid = AirState.isValidActor(ui.reviewer);
      if (ui.model && (prevEmail !== nextEmail || prevValid !== nextValid)) {
        renderMain();
      }
    };
    $("reviewer-name").addEventListener("input", syncReviewer);
    $("reviewer-email").addEventListener("input", syncReviewer);

    const clearMyBtn = $("btn-clear-my-review");
    if (clearMyBtn) {
      clearMyBtn.addEventListener("click", function () {
        openClearMyReviewModal();
      });
    }

    $("btn-import").addEventListener("click", async function () {
      if (typeof window.showOpenFilePicker === "function") {
        let handle = null;
        try {
          const handles = await window.showOpenFilePicker(
            buildOpenPickerOptions()
          );
          handle = handles && handles[0];
        } catch (err) {
          if (err && err.name === "AbortError") {
            return;
          }
          $("file-import").click();
          return;
        }
        if (!handle) {
          return;
        }
        try {
          const file = await handle.getFile();
          const text = await file.text();
          ui.pendingDraft = null;
          $("recovery-banner").hidden = true;
          loadYamlString(String(text || ""), file.name || handle.name);
          ui.fileHandle = handle;
          ui.lastAutosaveAt = null;
          ui.lastSavedTarget = "";
          ui.dirty = false;
          await persistFileHandle(handle);
          updateTopbar();
          checkAutosavedDraft();
          showToast("Imported " + (file.name || handle.name || "YAML"));
        } catch (err) {
          showToast("Import error: " + err.message);
        }
        return;
      }
      $("file-import").click();
    });

    $("file-import").addEventListener("change", function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) {
        return;
      }
      const reader = new FileReader();
      reader.onload = function () {
        try {
          ui.pendingDraft = null;
          $("recovery-banner").hidden = true;
          loadYamlString(String(reader.result || ""), file.name);
          ui.fileHandle = null;
          ui.lastAutosaveAt = null;
          ui.lastSavedTarget = "";
          ui.dirty = false;
          updateTopbar();
          checkAutosavedDraft();
          showToast("Imported " + file.name);
        } catch (err) {
          showToast("Import error: " + err.message);
        }
      };
      reader.readAsText(file);
      ev.target.value = "";
    });

    $("btn-drilldown").addEventListener("click", function () {
      const dec =
        ui.view === "decision" && ui.model
          ? (ui.model.decisions || []).find(
              (d) => d.id === ui.selectedDecisionId
            )
          : null;
      openDrillDownModal(
        dec
          ? { domain: dec.domain, section: dec.section, question_id: dec.id }
          : {}
      );
    });

    const saveBtn = $("btn-save");
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        saveCurrentReview();
      });
    }

    $("btn-export").addEventListener("click", function () {
      if (!ui.model) {
        return;
      }
      openExportModal();
    });

    window.addEventListener("keydown", function (ev) {
      if (
        (ev.ctrlKey || ev.metaKey) &&
        !ev.altKey &&
        !ev.shiftKey &&
        String(ev.key || "").toLowerCase() === "s"
      ) {
        ev.preventDefault();
        if (!ev.repeat) {
          saveCurrentReview();
        }
      }
    });

    $("modal-close").addEventListener("click", closeModal);
    $("modal-backdrop").addEventListener("click", function (ev) {
      if (ev.target === $("modal-backdrop")) {
        closeModal();
      }
    });

    $("btn-restore-draft").addEventListener("click", function () {
      if (ui.pendingDraft && ui.pendingDraft.yaml) {
        loadYamlString(ui.pendingDraft.yaml);
        if (ui.pendingDraft.reviewer) {
          ui.reviewer = AirState.normalizeActor(ui.pendingDraft.reviewer);
          $("reviewer-name").value = ui.reviewer.name;
          $("reviewer-email").value = ui.reviewer.email;
        }
        $("recovery-banner").hidden = true;
        showToast("Restored autosaved draft.");
        renderAll();
      }
    });

    $("btn-discard-draft").addEventListener("click", function () {
      if (ui.model) {
        try {
          window.localStorage.removeItem(AirState.storageKey(ui.model));
        } catch (_err) {
          // Ignore.
        }
      }
      ui.pendingDraft = null;
      $("recovery-banner").hidden = true;
      showToast("Discarded local draft.");
    });

    window.addEventListener("beforeunload", function (ev) {
      if (ui.dirty) {
        ev.preventDefault();
        ev.returnValue = "";
      }
    });

    window.addEventListener("hashchange", function () {
      applyLocationHash();
    });

    if (BOOT.reviewYaml) {
      try {
        loadYamlString(BOOT.reviewYaml, BOOT.sourceFilename);
        applyLocationHash();
        checkAutosavedDraft();
        restoreHandleForCurrentModel();
      } catch (err) {
        $("main-content").innerHTML =
          '<div class="card"><p>Failed to parse bundled YAML: ' +
          esc(err.message) +
          "</p></div>";
      }
    } else {
      renderAll();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
