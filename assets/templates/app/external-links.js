/**
 * @file     external-links.js
 * @brief    Link review text to Sphinx-Needs and Doxygen HTML pages
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

(function () {
  "use strict";

  var LINKS = window.AIR_EXTERNAL_LINKS || {};
  var NEEDS = LINKS.needs || {};
  var FILES = LINKS.files || {};
  var SYMBOLS = LINKS.symbols || {};
  var FILE_SYMBOLS = LINKS.fileSymbols || {};

  var SKIP_TAGS = {
    A: 1,
    PRE: 1,
    SCRIPT: 1,
    STYLE: 1,
    TEXTAREA: 1,
    SVG: 1,
    BUTTON: 1,
    SELECT: 1,
    OPTION: 1,
    INPUT: 1,
    LABEL: 1,
  };

  function sortedKeys(obj) {
    return Object.keys(obj || {}).sort(function (a, b) {
      return b.length - a.length || a.localeCompare(b);
    });
  }

  function escapeRegExp(text) {
    return String(text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function buildRegex(keys) {
    if (!keys.length) {
      return null;
    }
    return new RegExp(keys.map(escapeRegExp).join("|"), "g");
  }

  var NEED_KEYS = sortedKeys(NEEDS);
  var PATH_KEYS = sortedKeys(FILES);
  var SYMBOL_KEYS = sortedKeys(SYMBOLS);
  var NEED_RE = buildRegex(NEED_KEYS);
  var PATH_RE = buildRegex(PATH_KEYS);
  var SYMBOL_RE = buildRegex(SYMBOL_KEYS);

  function pad5(value) {
    var text = String(value);
    while (text.length < 5) {
      text = "0" + text;
    }
    return text;
  }

  function isNeedBoundaryChar(ch) {
    return Boolean(ch && /[A-Za-z0-9_-]/.test(ch));
  }

  function isPathPrefixChar(ch) {
    return Boolean(ch && /[A-Za-z0-9_./-]/.test(ch));
  }

  function isPathSuffix(text, index) {
    if (index >= text.length) {
      return false;
    }
    var ch = text.charAt(index);
    if (/[A-Za-z0-9_/-]/.test(ch)) {
      return true;
    }
    if (ch === ".") {
      var next = text.charAt(index + 1);
      return Boolean(next && /[A-Za-z0-9_/-]/.test(next));
    }
    return false;
  }

  function isSymbolBoundaryChar(ch) {
    return Boolean(ch && /[A-Za-z0-9_]/.test(ch));
  }

  function makeLink(url, label) {
    var a = document.createElement("a");
    a.href = url;
    a.textContent = label;
    a.target = "_blank";
    a.rel = "noopener";
    a.className = "air-ext-link";
    a.setAttribute("data-air-link", "1");
    return a;
  }

  function fileUrl(path, lineStart) {
    var info = FILES[path];
    if (!info) {
      return null;
    }
    if (lineStart && info.source) {
      return info.source + "#l" + pad5(lineStart);
    }
    return info.url || info.source || null;
  }

  function symbolUrl(name, path) {
    if (path) {
      var key = path + "::" + name;
      if (FILE_SYMBOLS[key]) {
        return FILE_SYMBOLS[key];
      }
    }
    return SYMBOLS[name] || null;
  }

  function collectNeedMatches(text) {
    var out = [];
    if (!NEED_RE) {
      return out;
    }
    var re = new RegExp(NEED_RE.source, "g");
    var m;
    while ((m = re.exec(text)) !== null) {
      var start = m.index;
      var end = start + m[0].length;
      var before = start > 0 ? text.charAt(start - 1) : "";
      var after = end < text.length ? text.charAt(end) : "";
      if (isNeedBoundaryChar(before) || isNeedBoundaryChar(after)) {
        re.lastIndex = start + 1;
        continue;
      }
      if (NEEDS[m[0]]) {
        out.push({
          start: start,
          end: end,
          label: m[0],
          url: NEEDS[m[0]],
        });
      }
    }
    return out;
  }

  function collectPathMatches(text) {
    var out = [];
    if (!PATH_RE) {
      return out;
    }
    var re = new RegExp(PATH_RE.source, "g");
    var m;
    while ((m = re.exec(text)) !== null) {
      var start = m.index;
      var end = start + m[0].length;
      var before = start > 0 ? text.charAt(start - 1) : "";
      var path = m[0];
      var lineStart = null;
      var rest = text.slice(end);
      var lineMatch = /^:(\d+)(?:-\d+)?/.exec(rest);
      if (lineMatch) {
        lineStart = parseInt(lineMatch[1], 10);
        end += lineMatch[0].length;
      }
      if (isPathPrefixChar(before) || isPathSuffix(text, end)) {
        re.lastIndex = start + 1;
        continue;
      }
      var url = fileUrl(path, lineStart);
      if (url) {
        out.push({
          start: start,
          end: end,
          label: text.slice(start, end),
          url: url,
        });
      }
    }
    return out;
  }

  function collectSymbolMatches(text, path) {
    var out = [];
    if (!SYMBOL_RE) {
      return out;
    }
    var re = new RegExp(SYMBOL_RE.source, "g");
    var m;
    while ((m = re.exec(text)) !== null) {
      var start = m.index;
      var end = start + m[0].length;
      var before = start > 0 ? text.charAt(start - 1) : "";
      var after = end < text.length ? text.charAt(end) : "";
      if (isSymbolBoundaryChar(before) || isSymbolBoundaryChar(after)) {
        re.lastIndex = start + 1;
        continue;
      }
      var url = symbolUrl(m[0], path);
      if (url) {
        out.push({
          start: start,
          end: end,
          label: m[0],
          url: url,
        });
      }
    }
    return out;
  }

  function linkPlainText(text, path) {
    var matches = collectNeedMatches(text)
      .concat(collectPathMatches(text))
      .concat(collectSymbolMatches(text, path));
    if (!matches.length) {
      return null;
    }
    matches.sort(function (a, b) {
      return a.start - b.start || b.end - a.end;
    });
    var chosen = [];
    var lastEnd = -1;
    for (var i = 0; i < matches.length; i++) {
      if (matches[i].start < lastEnd) {
        continue;
      }
      chosen.push(matches[i]);
      lastEnd = matches[i].end;
    }
    var frag = document.createDocumentFragment();
    var cursor = 0;
    for (var j = 0; j < chosen.length; j++) {
      var match = chosen[j];
      if (match.start > cursor) {
        frag.appendChild(
          document.createTextNode(text.slice(cursor, match.start))
        );
      }
      frag.appendChild(makeLink(match.url, match.label));
      cursor = match.end;
    }
    if (cursor < text.length) {
      frag.appendChild(document.createTextNode(text.slice(cursor)));
    }
    return frag;
  }

  function ancestorTag(node, names) {
    var el = node && node.nodeType === 1 ? node : node && node.parentElement;
    while (el && el !== document.documentElement) {
      var tag = el.tagName ? el.tagName.toUpperCase() : "";
      if (names[tag]) {
        return el;
      }
      el = el.parentElement || el.parentNode;
      if (el && el.nodeType !== 1) {
        el = el.parentElement;
      }
    }
    return null;
  }

  function isSkipped(node) {
    return Boolean(ancestorTag(node, SKIP_TAGS));
  }

  function closestByClass(node, className) {
    var el = node && node.nodeType === 1 ? node : node && node.parentElement;
    while (el) {
      if (el.classList && el.classList.contains(className)) {
        return el;
      }
      var cls = el.className || "";
      if ((" " + cls + " ").indexOf(" " + className + " ") >= 0) {
        return el;
      }
      el = el.parentElement || el.parentNode;
      if (el && el.nodeType !== 1) {
        el = el.parentElement;
      }
    }
    return null;
  }

  function evidencePathFor(node) {
    var item = closestByClass(node, "evidence-item");
    if (!item || typeof item.querySelector !== "function") {
      return "";
    }
    var code = item.querySelector("code");
    if (!code) {
      return "";
    }
    var text = String(code.textContent || "").trim();
    var idx = text.indexOf(":");
    return idx >= 0 ? text.slice(0, idx) : text;
  }

  function processTextNode(node) {
    if (!node || node.nodeType !== 3) {
      return;
    }
    var text = node.nodeValue || "";
    if (!text.trim() || isSkipped(node)) {
      return;
    }
    var path = evidencePathFor(node);
    var isCode = Boolean(ancestorTag(node, { CODE: 1 }));
    var isPill = Boolean(closestByClass(node, "pill"));
    if (isCode || isPill) {
      var trimmed = text.trim();
      if (trimmed) {
        var symUrl = symbolUrl(trimmed, path);
        if (symUrl) {
          var index = text.indexOf(trimmed);
          var leading = text.slice(0, index);
          var trailing = text.slice(index + trimmed.length);
          var frag = document.createDocumentFragment();
          if (leading) {
            frag.appendChild(document.createTextNode(leading));
          }
          frag.appendChild(makeLink(symUrl, trimmed));
          if (trailing) {
            frag.appendChild(document.createTextNode(trailing));
          }
          node.parentNode.replaceChild(frag, node);
          return;
        }
      }
    }
    var linked = linkPlainText(text, path);
    if (linked) {
      node.parentNode.replaceChild(linked, node);
    }
  }

  function collectTextNodes(root, out) {
    if (!root) {
      return;
    }
    var children = root.childNodes || [];
    for (var i = 0; i < children.length; i++) {
      var child = children[i];
      if (child.nodeType === 3) {
        out.push(child);
      } else if (child.nodeType === 1) {
        var tag = child.tagName ? child.tagName.toUpperCase() : "";
        if (SKIP_TAGS[tag]) {
          continue;
        }
        collectTextNodes(child, out);
      }
    }
  }

  function processTree(root) {
    if (!root) {
      return;
    }
    var nodes = [];
    collectTextNodes(root, nodes);
    for (var i = 0; i < nodes.length; i++) {
      processTextNode(nodes[i]);
    }
  }

  function init() {
    var roots = [];
    var main = document.getElementById("main-content");
    var modal = document.getElementById("modal-body");
    if (main) {
      roots.push(main);
    }
    if (modal) {
      roots.push(modal);
    }
    if (!roots.length) {
      return;
    }
    var scheduled = false;
    var observer = null;

    function run() {
      scheduled = false;
      if (observer) {
        observer.disconnect();
      }
      for (var i = 0; i < roots.length; i++) {
        processTree(roots[i]);
      }
      if (observer) {
        for (var j = 0; j < roots.length; j++) {
          observer.observe(roots[j], {
            childList: true,
            subtree: true,
            characterData: true,
          });
        }
      }
    }

    function schedule() {
      if (scheduled) {
        return;
      }
      scheduled = true;
      if (window.requestAnimationFrame) {
        window.requestAnimationFrame(run);
      } else {
        window.setTimeout(run, 0);
      }
    }

    if (window.MutationObserver) {
      observer = new window.MutationObserver(schedule);
      for (var k = 0; k < roots.length; k++) {
        observer.observe(roots[k], {
          childList: true,
          subtree: true,
          characterData: true,
        });
      }
    }
    run();
    window.addEventListener("hashchange", schedule);
    window.setTimeout(schedule, 0);
  }

  window.AirExternalLinks = {
    processTree: processTree,
    processTextNode: processTextNode,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
