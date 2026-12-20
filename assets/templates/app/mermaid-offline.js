/**
 * @file     mermaid-offline.js
 * @brief    Offline Mermaid SVG renderer with deterministic diagram linter
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

// need:: COMP_APP_0001
// need:: ARC_APP_0001

(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.AirMermaid = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const BLOCKING_CODES = new Set([
    "unsupported_header",
    "empty_diagram",
    "unsupported_subgraph",
    "edge_to_subgraph",
    "unsupported_construct",
    "unrecognized_line",
  ]);

  function esc(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function wrapLabel(text, maxChars, hardBreak) {
    const segments = String(text)
      .split(/<br\s*\/?>/i)
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
    const lines = [];
    for (const seg of segments) {
      let words = seg.split(/\s+/);
      if (hardBreak) {
        const chunks = [];
        for (const word of words) {
          if (word.length <= maxChars) {
            chunks.push(word);
          } else {
            for (let i = 0; i < word.length; i += maxChars) {
              chunks.push(word.slice(i, i + maxChars));
            }
          }
        }
        words = chunks;
      }
      let current = "";
      for (const w of words) {
        if (!current) {
          current = w;
        } else if (current.length + 1 + w.length <= maxChars) {
          current += " " + w;
        } else {
          lines.push(current);
          current = w;
        }
      }
      if (current) {
        lines.push(current);
      }
    }
    return lines.length > 0 ? lines : [""];
  }

  function chooseFlowchartDirection(maxBreadth, depth) {
    if (maxBreadth >= 4 && depth <= 3) {
      return "LR";
    }
    return "TD";
  }

  function addDiagnostic(list, code, severity, message, line) {
    list.push({
      code: code,
      severity: severity,
      message: message,
      line: typeof line === "number" ? line : null,
    });
  }

  function finalizeDiagnostics(list) {
    const sorted = list.slice().sort((a, b) => {
      const la = a.line === null || a.line === undefined ? Infinity : a.line;
      const lb = b.line === null || b.line === undefined ? Infinity : b.line;
      if (la !== lb) {
        return la - lb;
      }
      if (a.code !== b.code) {
        return a.code < b.code ? -1 : 1;
      }
      if (a.message !== b.message) {
        return a.message < b.message ? -1 : 1;
      }
      return 0;
    });
    const out = [];
    const seen = new Set();
    for (const d of sorted) {
      const key = d.code + "\u0000" + String(d.line) + "\u0000" + d.message;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      out.push(d);
    }
    return out;
  }

  function parseNodeToken(rawToken) {
    const token = rawToken.trim();
    const patterns = [
      { re: /^([A-Za-z0-9_.*-]+)\[\["([^"]+)"\]\]$/, shape: "subroutine" },
      { re: /^([A-Za-z0-9_.*-]+)\["([^"]+)"\]$/, shape: "rect" },
      { re: /^([A-Za-z0-9_.*-]+)\[([^\]]+)\]$/, shape: "rect" },
      { re: /^([A-Za-z0-9_.*-]+)\(\("([^"]+)"\)\)$/, shape: "circle" },
      { re: /^([A-Za-z0-9_.*-]+)\("([^"]+)"\)$/, shape: "round" },
      { re: /^([A-Za-z0-9_.*-]+)\(([^)]+)\)$/, shape: "round" },
      { re: /^([A-Za-z0-9_.*-]+)\{"([^"]+)"\}$/, shape: "diamond" },
      { re: /^([A-Za-z0-9_.*-]+)\{([^}]+)\}$/, shape: "diamond" },
    ];
    for (const p of patterns) {
      const m = p.re.exec(token);
      if (m) {
        return { id: m[1], label: m[2].trim(), shape: p.shape };
      }
    }
    if (token === "[*]") {
      return { id: "[*]", label: "Start / End", shape: "terminal" };
    }
    const idOnly = /^([A-Za-z0-9_.*-]+)$/.exec(token);
    if (!idOnly) {
      return null;
    }
    return { id: idOnly[1], label: idOnly[1], shape: "rect" };
  }

  function registerNode(nodes, order, parsed, line) {
    if (!parsed) {
      return null;
    }
    if (!nodes[parsed.id]) {
      nodes[parsed.id] = {
        id: parsed.id,
        label: parsed.label,
        shape: parsed.shape,
        line: line,
      };
      order.push(parsed.id);
    } else {
      if (
        parsed.label !== parsed.id &&
        nodes[parsed.id].label === parsed.id
      ) {
        nodes[parsed.id].label = parsed.label;
        nodes[parsed.id].shape = parsed.shape;
      }
      if (nodes[parsed.id].line === null && typeof line === "number") {
        nodes[parsed.id].line = line;
      }
    }
    return parsed.id;
  }

  function splitFlowchartLine(norm) {
    const parts = [];
    const ops = [];
    const edgeAtRe =
      /^(~~~|-->|-\.+->|==>|---|--)\s*(?:\|([^|]+)\|)?\s*/;
    let inQuote = false;
    let depth = 0;
    let lastIdx = 0;
    let i = 0;

    while (i < norm.length) {
      const ch = norm[i];
      if (ch === '"') {
        inQuote = !inQuote;
        i += 1;
        continue;
      }
      if (!inQuote) {
        if (ch === "[" || ch === "(" || ch === "{") {
          depth += 1;
          i += 1;
          continue;
        }
        if (ch === "]" || ch === ")" || ch === "}") {
          depth = Math.max(0, depth - 1);
          i += 1;
          continue;
        }
        if (depth === 0) {
          const m = edgeAtRe.exec(norm.slice(i));
          if (m) {
            parts.push(norm.slice(lastIdx, i).trim());
            ops.push({
              style:
                m[1] === "~~~"
                  ? "invisible"
                  : m[1].includes(".")
                    ? "dashed"
                    : "solid",
              label: m[2] ? m[2].trim() : "",
            });
            i += m[0].length;
            lastIdx = i;
            continue;
          }
        }
      }
      i += 1;
    }
    parts.push(norm.slice(lastIdx).trim());
    return { parts: parts, ops: ops };
  }

  function stripEdgeLabelQuotes(label) {
    let out = label;
    if (
      out.length >= 2 &&
      out.startsWith('"') &&
      out.endsWith('"')
    ) {
      out = out.slice(1, -1);
    }
    return out;
  }

  function edgeLabelStillQuoted(label) {
    if (!label || label.length < 2) {
      return false;
    }
    return (
      (label.startsWith('"') && label.endsWith('"')) ||
      (label.startsWith("'") && label.endsWith("'"))
    );
  }

  function collectSubgraphIds(lines) {
    const ids = new Set();
    for (const raw of lines) {
      const line = raw.trim();
      if (!/^subgraph(?:\s|$)/.test(line)) {
        continue;
      }
      const m = /^subgraph\s+([A-Za-z0-9_.*-]+)/.exec(line);
      if (m) {
        ids.add(m[1]);
      }
    }
    return ids;
  }

  function parseFlowchart(lines, direction, startLine) {
    const nodes = {};
    const order = [];
    const edges = [];
    const diagnostics = [];
    const subgraphIds = collectSubgraphIds(lines);

    for (let idx = 0; idx < lines.length; idx += 1) {
      const raw = lines[idx];
      const lineNo = startLine + idx;
      const line = raw.trim();
      if (!line || line.startsWith("%%")) {
        continue;
      }
      if (/^subgraph(?:\s|$)/.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_subgraph",
          "error",
          "Mermaid subgraphs are not supported by the offline renderer.",
          lineNo
        );
        continue;
      }
      if (/^end$/.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_subgraph",
          "error",
          "Mermaid subgraphs are not supported by the offline renderer.",
          lineNo
        );
        continue;
      }
      if (/^direction\s+/.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_subgraph",
          "error",
          "Inner direction statements are not supported by the offline "
            + "renderer.",
          lineNo
        );
        continue;
      }
      if (
        line.startsWith("classDef ") ||
        line.startsWith("class ") ||
        line.startsWith("style ") ||
        line.startsWith("linkStyle ") ||
        line.startsWith("click ")
      ) {
        continue;
      }

      const norm = line
        .replace(/\s+--\s+([^->]+?)\s+-->\s+/g, " -->|$1| ")
        .replace(/\s+-\.\s+([^.]+?)\s+\.->\s+/g, " -.->|$1| ");
      const split = splitFlowchartLine(norm);
      const parts = split.parts;
      const ops = split.ops;

      if (ops.length === 0) {
        const solo = parseNodeToken(parts[0]);
        if (!solo) {
          addDiagnostic(
            diagnostics,
            "unrecognized_line",
            "error",
            "Unrecognized Mermaid flowchart line: '" + line + "'.",
            lineNo
          );
          continue;
        }
        registerNode(nodes, order, solo, lineNo);
        continue;
      }

      let bad = false;
      const parsedParts = [];
      for (const part of parts) {
        const parsed = parseNodeToken(part);
        if (!parsed) {
          bad = true;
          break;
        }
        parsedParts.push(parsed);
      }
      if (bad) {
        addDiagnostic(
          diagnostics,
          "unrecognized_line",
          "error",
          "Unrecognized Mermaid flowchart line: '" + line + "'.",
          lineNo
        );
        continue;
      }

      let touchesSubgraph = false;
      for (let i = 0; i < ops.length; i += 1) {
        if (
          subgraphIds.has(parsedParts[i].id) ||
          subgraphIds.has(parsedParts[i + 1].id)
        ) {
          touchesSubgraph = true;
        }
      }
      if (touchesSubgraph) {
        addDiagnostic(
          diagnostics,
          "edge_to_subgraph",
          "error",
          "Mermaid edge targets a subgraph ID that the offline renderer "
            + "cannot lay out.",
          lineNo
        );
        continue;
      }

      for (let i = 0; i < ops.length; i += 1) {
        const fromId = registerNode(
          nodes,
          order,
          parsedParts[i],
          lineNo
        );
        const toId = registerNode(
          nodes,
          order,
          parsedParts[i + 1],
          lineNo
        );
        if (!fromId || !toId) {
          continue;
        }
        const rawLabel = ops[i].label || "";
        const label = stripEdgeLabelQuotes(rawLabel);
        if (
          ops[i].style !== "invisible" &&
          edgeLabelStillQuoted(label)
        ) {
          addDiagnostic(
            diagnostics,
            "quoted_edge_label",
            "error",
            "Edge label still contains surrounding quotes: '" + label + "'.",
            lineNo
          );
        }
        edges.push({
          from: fromId,
          to: toId,
          label: label,
          style: ops[i].style,
          line: lineNo,
        });
      }
    }

    return {
      nodes: nodes,
      order: order,
      edges: edges,
      diagnostics: diagnostics,
      direction: direction,
    };
  }

  function parseStateDiagram(lines, startLine) {
    const nodes = {};
    const order = [];
    const edges = [];
    const diagnostics = [];
    let termCount = 0;
    const stateRe = new RegExp(
      "^(\\[\\*\\]|[A-Za-z0-9_-]+)\\s*-->\\s*" +
        "(\\[\\*\\]|[A-Za-z0-9_-]+)(?:\\s*:\\s*(.+))?$"
    );

    for (let idx = 0; idx < lines.length; idx += 1) {
      const raw = lines[idx];
      const lineNo = startLine + idx;
      const line = raw.trim();
      if (!line || line.startsWith("%%")) {
        continue;
      }
      if (/^note(?:\s|$)/i.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_construct",
          "error",
          "Mermaid state notes are not supported by the offline renderer.",
          lineNo
        );
        continue;
      }
      const m = stateRe.exec(line);
      if (m) {
        let src = m[1];
        let dst = m[2];
        if (src === "[*]") {
          src = "__start_" + termCount;
          termCount += 1;
          registerNode(
            nodes,
            order,
            { id: src, label: "Start", shape: "terminal" },
            lineNo
          );
        } else {
          registerNode(
            nodes,
            order,
            { id: src, label: src, shape: "round" },
            lineNo
          );
        }
        if (dst === "[*]") {
          dst = "__end_" + termCount;
          termCount += 1;
          registerNode(
            nodes,
            order,
            { id: dst, label: "End", shape: "terminal" },
            lineNo
          );
        } else {
          registerNode(
            nodes,
            order,
            { id: dst, label: dst, shape: "round" },
            lineNo
          );
        }
        edges.push({
          from: src,
          to: dst,
          label: m[3] ? m[3].trim() : "",
          style: "solid",
          line: lineNo,
        });
        continue;
      }
      addDiagnostic(
        diagnostics,
        "unrecognized_line",
        "error",
        "Unrecognized Mermaid state line: '" + line + "'.",
        lineNo
      );
    }

    return {
      nodes: nodes,
      order: order,
      edges: edges,
      diagnostics: diagnostics,
      direction: "TD",
    };
  }

  function sampleCubic(x1, y1, cx1, cy1, cx2, cy2, x2, y2, steps) {
    const pts = [];
    for (let i = 0; i <= steps; i += 1) {
      const t = i / steps;
      const mt = 1 - t;
      const a = mt * mt * mt;
      const b = 3 * mt * mt * t;
      const c = 3 * mt * t * t;
      const d = t * t * t;
      pts.push({
        x: a * x1 + b * cx1 + c * cx2 + d * x2,
        y: a * y1 + b * cy1 + c * cy2 + d * y2,
      });
    }
    return pts;
  }

  function samplePolyline(points, steps) {
    const lens = [];
    let total = 0;
    for (let i = 0; i < points.length - 1; i += 1) {
      const dx = points[i + 1].x - points[i].x;
      const dy = points[i + 1].y - points[i].y;
      const len = Math.sqrt(dx * dx + dy * dy);
      lens.push(len);
      total += len;
    }
    if (total <= 0) {
      return [points[0], points[0]];
    }
    const out = [];
    for (let step = 0; step <= steps; step += 1) {
      const target = (total * step) / steps;
      let acc = 0;
      let placed = false;
      for (let i = 0; i < lens.length; i += 1) {
        if (acc + lens[i] >= target - 1e-9) {
          const frac = lens[i] > 0 ? (target - acc) / lens[i] : 0;
          out.push({
            x: points[i].x + (points[i + 1].x - points[i].x) * frac,
            y: points[i].y + (points[i + 1].y - points[i].y) * frac,
          });
          placed = true;
          break;
        }
        acc += lens[i];
      }
      if (!placed) {
        out.push(points[points.length - 1]);
      }
    }
    return out;
  }

  function segmentIntersectsRect(p1, p2, rect) {
    const minX = rect.x;
    const maxX = rect.x + rect.w;
    const minY = rect.y;
    const maxY = rect.y + rect.h;
    let t0 = 0;
    let t1 = 1;
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const p = [-dx, dx, -dy, dy];
    const q = [p1.x - minX, maxX - p1.x, p1.y - minY, maxY - p1.y];
    for (let i = 0; i < 4; i += 1) {
      if (Math.abs(p[i]) < 1e-12) {
        if (q[i] < 0) {
          return false;
        }
      } else {
        const r = q[i] / p[i];
        if (p[i] < 0) {
          if (r > t1) {
            return false;
          }
          if (r > t0) {
            t0 = r;
          }
        } else {
          if (r < t0) {
            return false;
          }
          if (r < t1) {
            t1 = r;
          }
        }
      }
    }
    return t0 <= t1;
  }

  function pathHitsNode(points, node, sourceId, targetId, nodeId) {
    if (nodeId === sourceId || nodeId === targetId) {
      return false;
    }
    const rect = {
      x: node.x - 4,
      y: node.y - 4,
      w: 164 + 8,
      h: node.h + 8,
    };
    for (let i = 0; i < points.length - 1; i += 1) {
      if (segmentIntersectsRect(points[i], points[i + 1], rect)) {
        return true;
      }
    }
    return false;
  }

  function rectsIntersect(a, b, inflate) {
    const m = inflate || 0;
    return !(
      a.x + a.w + m <= b.x ||
      b.x + b.w + m <= a.x ||
      a.y + a.h + m <= b.y ||
      b.y + b.h + m <= a.y
    );
  }

  function overlapArea(a, b) {
    const x1 = Math.max(a.x, b.x);
    const y1 = Math.max(a.y, b.y);
    const x2 = Math.min(a.x + a.w, b.x + b.w);
    const y2 = Math.min(a.y + a.h, b.y + b.h);
    if (x2 <= x1 || y2 <= y1) {
      return 0;
    }
    return (x2 - x1) * (y2 - y1);
  }

  function outsideArea(rect, totalW, totalH) {
    const insideW = Math.max(
      0,
      Math.min(rect.x + rect.w, totalW) - Math.max(rect.x, 0)
    );
    const insideH = Math.max(
      0,
      Math.min(rect.y + rect.h, totalH) - Math.max(rect.y, 0)
    );
    return rect.w * rect.h - insideW * insideH;
  }

  function edgeEndpoints(a, b, horiz) {
    const boxW = 164;
    let x1;
    let y1;
    let x2;
    let y2;
    if (horiz) {
      if (b.x > a.x) {
        x1 = a.x + boxW;
        y1 = a.y + a.h / 2;
        x2 = b.x;
        y2 = b.y + b.h / 2;
      } else {
        x1 = a.x;
        y1 = a.y + a.h / 2;
        x2 = b.x + boxW;
        y2 = b.y + b.h / 2;
      }
    } else if (b.y > a.y) {
      x1 = a.x + boxW / 2;
      y1 = a.y + a.h;
      x2 = b.x + boxW / 2;
      y2 = b.y;
    } else {
      x1 = a.x + boxW / 2;
      y1 = a.y;
      x2 = b.x + boxW / 2;
      y2 = b.y + b.h;
    }
    return { x1: x1, y1: y1, x2: x2, y2: y2 };
  }

  function renderGraphSvg(
    nodes,
    order,
    edges,
    direction,
    diagnostics,
    headerLine
  ) {
    if (order.length === 0) {
      addDiagnostic(
        diagnostics,
        "empty_diagram",
        "error",
        "Mermaid diagram has no nodes.",
        null
      );
      return null;
    }

    const boxW = 164;
    const gapX = 56;
    const gapY = 44;
    const pad = 28;
    const lanePad = 28;

    const ranks = {};
    for (const id of order) {
      ranks[id] = 0;
    }
    for (let pass = 0; pass < order.length; pass += 1) {
      let changed = false;
      for (const e of edges) {
        if (e.from !== e.to && ranks[e.to] <= ranks[e.from]) {
          ranks[e.to] = Math.min(order.length, ranks[e.from] + 1);
          changed = true;
        }
      }
      if (!changed) {
        break;
      }
    }

    const columns = {};
    let maxRank = 0;
    let maxPerRank = 1;
    for (const id of order) {
      const r = ranks[id];
      maxRank = Math.max(maxRank, r);
      if (!columns[r]) {
        columns[r] = [];
      }
      columns[r].push(id);
    }
    for (let r = 0; r <= maxRank; r += 1) {
      maxPerRank = Math.max(maxPerRank, (columns[r] || []).length);
    }

    const depth = maxRank + 1;
    const effDir =
      !direction || direction === "AUTO"
        ? chooseFlowchartDirection(maxPerRank, depth)
        : direction;
    if (direction && direction !== "AUTO") {
      const recommended = chooseFlowchartDirection(maxPerRank, depth);
      const explicitHoriz = direction === "LR" || direction === "RL";
      const recommendedHoriz = recommended === "LR";
      if (explicitHoriz !== recommendedHoriz) {
        addDiagnostic(
          diagnostics,
          "flowchart_direction",
          "warning",
          "Explicit flowchart direction '" +
            direction +
            "' disagrees with recommended '" +
            recommended +
            "' for max breadth " +
            maxPerRank +
            " and depth " +
            depth +
            ".",
          headerLine
        );
      }
    }
    const horiz = effDir === "LR" || effDir === "RL";

    const labelLines = {};
    const nodeH = {};
    const usableByShape = {
      rect: 148,
      round: 148,
      subroutine: 148,
      diamond: 132,
      circle: 32,
      terminal: 32,
    };
    for (const id of order) {
      const node = nodes[id];
      const lines = wrapLabel(node.label, 20, true);
      labelLines[id] = lines;
      nodeH[id] = Math.max(54, lines.length * 14 + 24);
      const usable = usableByShape[node.shape] || 148;
      for (const ln of lines) {
        if (ln.length * 6 > usable) {
          addDiagnostic(
            diagnostics,
            "node_label_overflow",
            "error",
            "Node '" +
              id +
              "' label line '" +
              ln +
              "' exceeds usable width " +
              usable +
              " for shape " +
              node.shape +
              ".",
            node.line
          );
        }
      }
      const sourceClean = String(node.label)
        .replace(/<br\s*\/?>/gi, "")
        .replace(/\s+/g, "");
      const renderedClean = lines.join("").replace(/\s+/g, "");
      if (sourceClean !== renderedClean) {
        addDiagnostic(
          diagnostics,
          "node_label_truncated",
          "error",
          "Node '" + id + "' label text was truncated by wrapping.",
          node.line
        );
      }
    }

    const pos = {};
    let totalW;
    let totalH;
    if (horiz) {
      let maxStackH = 0;
      const stackHeights = {};
      for (let r = 0; r <= maxRank; r += 1) {
        const col = columns[r] || [];
        let h = 0;
        col.forEach((id, idx) => {
          h += nodeH[id];
          if (idx < col.length - 1) {
            h += gapY;
          }
        });
        stackHeights[r] = h;
        maxStackH = Math.max(maxStackH, h);
      }
      totalW = pad * 2 + (maxRank + 1) * boxW + maxRank * gapX;
      totalH = pad * 2 + maxStackH;
      for (let r = 0; r <= maxRank; r += 1) {
        const col = columns[r] || [];
        const rankIdx = effDir === "RL" ? maxRank - r : r;
        const offsetY = pad + (maxStackH - stackHeights[r]) / 2;
        let y = offsetY;
        col.forEach((id) => {
          pos[id] = {
            x: pad + rankIdx * (boxW + gapX),
            y: y,
            w: boxW,
            h: nodeH[id],
          };
          y += nodeH[id] + gapY;
        });
      }
    } else {
      const rowHeights = {};
      let sumRows = 0;
      for (let r = 0; r <= maxRank; r += 1) {
        const col = columns[r] || [];
        let h = 0;
        for (const id of col) {
          h = Math.max(h, nodeH[id]);
        }
        rowHeights[r] = h;
        sumRows += h;
      }
      totalW = pad * 2 + maxPerRank * boxW + (maxPerRank - 1) * gapX;
      totalH = pad * 2 + sumRows + maxRank * gapY;
      let rowY = pad;
      for (let r = 0; r <= maxRank; r += 1) {
        const col = columns[r] || [];
        const usedW = col.length * boxW + (col.length - 1) * gapX;
        const offsetX = (totalW - usedW) / 2;
        col.forEach((id, idx) => {
          pos[id] = {
            x: offsetX + idx * (boxW + gapX),
            y: rowY + (rowHeights[r] - nodeH[id]) / 2,
            w: boxW,
            h: nodeH[id],
          };
        });
        rowY += rowHeights[r] + gapY;
      }
    }

    const initialW = totalW;
    const initialH = totalH;

    const renderedEdges = [];
    for (const e of edges) {
      if (e.style === "invisible") {
        continue;
      }
      const a = pos[e.from];
      const b = pos[e.to];
      if (!a || !b) {
        continue;
      }
      const ep = edgeEndpoints(a, b, horiz);
      const midX = (ep.x1 + ep.x2) / 2;
      const midY = (ep.y1 + ep.y2) / 2;
      const cubic = horiz
        ? {
            kind: "cubic",
            x1: ep.x1,
            y1: ep.y1,
            cx1: midX,
            cy1: ep.y1,
            cx2: midX,
            cy2: ep.y2,
            x2: ep.x2,
            y2: ep.y2,
          }
        : {
            kind: "cubic",
            x1: ep.x1,
            y1: ep.y1,
            cx1: ep.x1,
            cy1: midY,
            cx2: ep.x2,
            cy2: midY,
            x2: ep.x2,
            y2: ep.y2,
          };
      renderedEdges.push({ edge: e, cubic: cubic });
    }

    const sideCounts = {
      left: 0,
      right: 0,
      top: 0,
      bottom: 0,
    };
    const detours = {};
    for (let eidx = 0; eidx < renderedEdges.length; eidx += 1) {
      const item = renderedEdges[eidx];
      const c = item.cubic;
      const pts = sampleCubic(
        c.x1,
        c.y1,
        c.cx1,
        c.cy1,
        c.cx2,
        c.cy2,
        c.x2,
        c.y2,
        24
      );
      let hits = false;
      for (const id of order) {
        if (
          pathHitsNode(
            pts,
            pos[id],
            item.edge.from,
            item.edge.to,
            id
          )
        ) {
          hits = true;
          break;
        }
      }
      if (!hits) {
        continue;
      }
      let side;
      if (horiz) {
        const avgY = (c.y1 + c.y2) / 2;
        side = avgY <= totalH / 2 ? "top" : "bottom";
      } else {
        const avgX = (c.x1 + c.x2) / 2;
        side = avgX <= totalW / 2 ? "left" : "right";
      }
      const index = sideCounts[side];
      sideCounts[side] += 1;
      detours[eidx] = { side: side, index: index };
    }

    const addedLeft =
      sideCounts.left > 0 ? lanePad + sideCounts.left * 12 : 0;
    const addedRight =
      sideCounts.right > 0 ? lanePad + sideCounts.right * 12 : 0;
    const addedTop =
      sideCounts.top > 0 ? lanePad + sideCounts.top * 12 : 0;
    const addedBottom =
      sideCounts.bottom > 0 ? lanePad + sideCounts.bottom * 12 : 0;

    totalW = initialW + addedLeft + addedRight;
    totalH = initialH + addedTop + addedBottom;
    for (const id of order) {
      pos[id].x += addedLeft;
      pos[id].y += addedTop;
    }

    const paths = [];
    for (let eidx = 0; eidx < renderedEdges.length; eidx += 1) {
      const item = renderedEdges[eidx];
      const e = item.edge;
      const a = pos[e.from];
      const b = pos[e.to];
      const ep = edgeEndpoints(a, b, horiz);
      const midX = (ep.x1 + ep.x2) / 2;
      const midY = (ep.y1 + ep.y2) / 2;
      const detour = detours[eidx];
      let path;
      let sampled;
      if (detour) {
        let points;
        if (detour.side === "left") {
          const laneX = addedLeft - detour.index * 12;
          points = [
            { x: ep.x1, y: ep.y1 },
            { x: laneX, y: ep.y1 },
            { x: laneX, y: ep.y2 },
            { x: ep.x2, y: ep.y2 },
          ];
        } else if (detour.side === "right") {
          const laneX = initialW + addedLeft + detour.index * 12;
          points = [
            { x: ep.x1, y: ep.y1 },
            { x: laneX, y: ep.y1 },
            { x: laneX, y: ep.y2 },
            { x: ep.x2, y: ep.y2 },
          ];
        } else if (detour.side === "top") {
          const laneY = addedTop - detour.index * 12;
          points = [
            { x: ep.x1, y: ep.y1 },
            { x: ep.x1, y: laneY },
            { x: ep.x2, y: laneY },
            { x: ep.x2, y: ep.y2 },
          ];
        } else {
          const laneY = initialH + addedTop + detour.index * 12;
          points = [
            { x: ep.x1, y: ep.y1 },
            { x: ep.x1, y: laneY },
            { x: ep.x2, y: laneY },
            { x: ep.x2, y: ep.y2 },
          ];
        }
        path =
          "M " +
          points[0].x +
          " " +
          points[0].y +
          points
            .slice(1)
            .map((p) => " L " + p.x + " " + p.y)
            .join("");
        sampled = samplePolyline(points, 24);
      } else {
        const cubic = horiz
          ? {
              x1: ep.x1,
              y1: ep.y1,
              cx1: midX,
              cy1: ep.y1,
              cx2: midX,
              cy2: ep.y2,
              x2: ep.x2,
              y2: ep.y2,
            }
          : {
              x1: ep.x1,
              y1: ep.y1,
              cx1: ep.x1,
              cy1: midY,
              cx2: ep.x2,
              cy2: midY,
              x2: ep.x2,
              y2: ep.y2,
            };
        path =
          "M " +
          cubic.x1 +
          " " +
          cubic.y1 +
          " C " +
          cubic.cx1 +
          " " +
          cubic.cy1 +
          ", " +
          cubic.cx2 +
          " " +
          cubic.cy2 +
          ", " +
          cubic.x2 +
          " " +
          cubic.y2;
        sampled = sampleCubic(
          cubic.x1,
          cubic.y1,
          cubic.cx1,
          cubic.cy1,
          cubic.cx2,
          cubic.cy2,
          cubic.x2,
          cubic.y2,
          24
        );
      }
      let stillHits = false;
      for (const id of order) {
        if (
          pathHitsNode(sampled, pos[id], e.from, e.to, id)
        ) {
          stillHits = true;
          break;
        }
      }
      if (stillHits) {
        addDiagnostic(
          diagnostics,
          "edge_through_node",
          "error",
          "Edge '" +
            e.from +
            " -> " +
            e.to +
            "' passes through an unrelated node.",
          e.line
        );
      }
      paths.push({
        edge: e,
        pathD: path,
        x1: ep.x1,
        y1: ep.y1,
        x2: ep.x2,
        y2: ep.y2,
      });
    }

    const placedLabels = [];
    const labelItems = [];
    const offsets = [
      [0, 0],
      [0, -1],
      [0, 1],
      [-1, 0],
      [1, 0],
      [-1, -1],
      [1, -1],
      [-1, 1],
      [1, 1],
    ];
    for (const p of paths) {
      const e = p.edge;
      if (!e.label) {
        continue;
      }
      const lines = wrapLabel(e.label, 18, true);
      let maxChars = 0;
      for (const ln of lines) {
        maxChars = Math.max(maxChars, ln.length);
      }
      const labelW = Math.max(44, maxChars * 6 + 12);
      const labelH = Math.max(20, lines.length * 12 + 8);
      const baseX = (p.x1 + p.x2) / 2;
      const baseY = (p.y1 + p.y2) / 2;
      const candidates = [];
      for (const off of offsets) {
        const cx = baseX + off[0] * (labelW / 2 + 6);
        const cy = baseY + off[1] * (labelH / 2 + 6);
        candidates.push({
          cx: cx,
          cy: cy,
          rect: {
            x: cx - labelW / 2,
            y: cy - labelH / 2,
            w: labelW,
            h: labelH,
          },
        });
      }
      let chosen = null;
      for (const cand of candidates) {
        const r = cand.rect;
        let clean =
          r.x >= 4 &&
          r.y >= 4 &&
          r.x + r.w <= totalW - 4 &&
          r.y + r.h <= totalH - 4;
        if (clean) {
          for (const id of order) {
            if (rectsIntersect(r, pos[id], 4)) {
              clean = false;
              break;
            }
          }
        }
        if (clean) {
          for (const placed of placedLabels) {
            if (rectsIntersect(r, placed, 4)) {
              clean = false;
              break;
            }
          }
        }
        if (clean) {
          chosen = cand;
          break;
        }
      }
      if (!chosen) {
        let bestArea = Infinity;
        for (const cand of candidates) {
          const r = cand.rect;
          let area = outsideArea(r, totalW, totalH);
          for (const id of order) {
            area += overlapArea(r, pos[id]);
          }
          for (const placed of placedLabels) {
            area += overlapArea(r, placed);
          }
          if (area < bestArea) {
            bestArea = area;
            chosen = cand;
          }
        }
        addDiagnostic(
          diagnostics,
          "edge_label_overlap",
          "error",
          "Edge label '" +
            e.label +
            "' overlaps a node, another label, or the diagram edge.",
          e.line
        );
      }
      placedLabels.push(chosen.rect);
      let overflow = false;
      for (const ln of lines) {
        if (ln.length * 6 > labelW - 8) {
          overflow = true;
        }
      }
      const r = chosen.rect;
      if (
        r.x < 0 ||
        r.y < 0 ||
        r.x + r.w > totalW ||
        r.y + r.h > totalH
      ) {
        overflow = true;
      }
      if (overflow) {
        addDiagnostic(
          diagnostics,
          "edge_label_overflow",
          "error",
          "Edge label '" +
            e.label +
            "' exceeds its label box or leaves the viewBox.",
          e.line
        );
      }
      labelItems.push({
        cx: chosen.cx,
        rect: chosen.rect,
        lines: lines,
        labelH: labelH,
      });
    }

    const vbW = Math.ceil(totalW);
    const vbH = Math.ceil(totalH);
    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 ' +
        vbW +
        " " +
        vbH +
        '" width="' +
        vbW +
        '" height="' +
        vbH +
        '" role="img" aria-label="Mermaid diagram">',
      "<defs>",
      '<marker id="air-arrow" viewBox="0 0 10 10" refX="9" refY="5" ' +
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
      '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />',
      "</marker>",
      "</defs>",
    ];

    for (const p of paths) {
      const dash =
        p.edge.style === "dashed" ? ' stroke-dasharray="5,4"' : "";
      out.push(
        '<path d="' +
          p.pathD +
          '" fill="none" stroke="#475569" stroke-width="1.8"' +
          dash +
          ' marker-end="url(#air-arrow)" />'
      );
    }

    for (const li of labelItems) {
      const r = li.rect;
      out.push(
        '<rect x="' +
          r.x +
          '" y="' +
          r.y +
          '" width="' +
          r.w +
          '" height="' +
          r.h +
          '" rx="4" fill="#ffffff" stroke="#cbd5e1" />'
      );
      li.lines.forEach((ln, idx) => {
        out.push(
          '<text x="' +
            li.cx +
            '" y="' +
            (r.y + 14 + idx * 12) +
            '" text-anchor="middle" font-size="11" fill="#334155">' +
            esc(ln) +
            "</text>"
        );
      });
    }

    for (const id of order) {
      const node = nodes[id];
      const p = pos[id];
      const cx = p.x + boxW / 2;
      const cy = p.y + p.h / 2;
      const wrapped = labelLines[id];

      if (node.shape === "terminal") {
        out.push(
          '<circle cx="' +
            cx +
            '" cy="' +
            cy +
            '" r="18" fill="#0f766e" stroke="#134e4a" stroke-width="2" />'
        );
      } else if (node.shape === "diamond") {
        const pts =
          cx +
          "," +
          p.y +
          " " +
          (p.x + boxW) +
          "," +
          cy +
          " " +
          cx +
          "," +
          (p.y + p.h) +
          " " +
          p.x +
          "," +
          cy;
        out.push(
          '<polygon points="' +
            pts +
            '" fill="#fef3c7" stroke="#b45309" stroke-width="1.6" />'
        );
      } else {
        const rx = node.shape === "round" ? "20" : "8";
        out.push(
          '<rect x="' +
            p.x +
            '" y="' +
            p.y +
            '" width="' +
            boxW +
            '" height="' +
            p.h +
            '" rx="' +
            rx +
            '" fill="#f8fafc" stroke="#2563eb" stroke-width="1.6" />'
        );
      }

      const lineH = 14;
      const startY = cy - ((wrapped.length - 1) * lineH) / 2 + 4;
      wrapped.forEach((ln, idx) => {
        out.push(
          '<text x="' +
            cx +
            '" y="' +
            (startY + idx * lineH) +
            '" text-anchor="middle" font-size="12" ' +
            'font-weight="600" fill="' +
            (node.shape === "terminal" ? "#ffffff" : "#0f172a") +
            '">' +
            esc(ln) +
            "</text>"
        );
      });
    }

    out.push("</svg>");
    return out.join("\n");
  }

  function parseSequenceDiagram(lines, startLine) {
    const actors = [];
    const labels = {};
    const rows = [];
    const diagnostics = [];
    const actorRe = /[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*/;
    const partRe = new RegExp(
      "^(?:participant|actor)\\s+(" +
        actorRe.source +
        ")(?:\\s+as\\s+(.+))?$"
    );
    const msgRe = new RegExp(
      "^(" +
        actorRe.source +
        ")\\s*(-->>|->>|-->|->)\\s*(" +
        actorRe.source +
        ")\\s*:\\s*(.*)$"
    );
    const directiveRe = new RegExp(
      "^(?:alt|else|end|loop|opt|par|and|critical|option|break|rect|" +
        "activate|deactivate|autonumber|box)(?:\\s|$)"
    );
    const noteOverRe = /^Note\s+over\s+([^:]*):\s*(.*)$/;
    const noteSideRe = /^Note\s+(?:left|right)\s+of(?:\s|$)/;
    const actorIdRe = new RegExp("^" + actorRe.source + "$");

    function ensureActor(id, label) {
      if (!labels[id]) {
        actors.push(id);
        labels[id] = label || id;
      }
    }

    for (let idx = 0; idx < lines.length; idx += 1) {
      const raw = lines[idx];
      const lineNo = startLine + idx;
      const line = raw.trim();
      if (!line || line.startsWith("%%")) {
        continue;
      }
      const pMatch = partRe.exec(line);
      if (pMatch) {
        ensureActor(pMatch[1], pMatch[2] ? pMatch[2].trim() : pMatch[1]);
        continue;
      }
      if (noteSideRe.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_construct",
          "error",
          "Mermaid sequence notes beside an actor are not supported.",
          lineNo
        );
        continue;
      }
      if (/^Note\s+over(?:\s|$)/.test(line)) {
        const nMatch = noteOverRe.exec(line);
        if (!nMatch) {
          addDiagnostic(
            diagnostics,
            "unrecognized_line",
            "error",
            "Malformed Mermaid Note over line: '" + line + "'.",
            lineNo
          );
          continue;
        }
        const ids = nMatch[1].split(",").map((s) => s.trim());
        const valid =
          ids.length >= 1 &&
          ids.length <= 2 &&
          ids.every((id) => actorIdRe.test(id));
        if (!valid) {
          addDiagnostic(
            diagnostics,
            "unrecognized_line",
            "error",
            "Malformed Mermaid Note over line: '" + line + "'.",
            lineNo
          );
          continue;
        }
        for (const id of ids) {
          ensureActor(id, id);
        }
        rows.push({
          type: "note",
          ids: ids,
          text: nMatch[2].trim(),
          line: lineNo,
        });
        continue;
      }
      if (directiveRe.test(line)) {
        addDiagnostic(
          diagnostics,
          "unsupported_construct",
          "error",
          "Unsupported Mermaid sequence construct: '" + line + "'.",
          lineNo
        );
        continue;
      }
      const mMatch = msgRe.exec(line);
      if (mMatch) {
        ensureActor(mMatch[1]);
        ensureActor(mMatch[3]);
        rows.push({
          type: "message",
          from: mMatch[1],
          arrow: mMatch[2],
          to: mMatch[3],
          text: mMatch[4].trim(),
          line: lineNo,
        });
        continue;
      }
      addDiagnostic(
        diagnostics,
        "unrecognized_line",
        "error",
        "Unrecognized Mermaid sequence line: '" + line + "'.",
        lineNo
      );
    }

    if (actors.length === 0) {
      return { svg: null, diagnostics: diagnostics };
    }

    const colW = 170;
    const pad = 24;
    const actorBoxW = 128;
    const xOf = {};
    const actorLines = {};
    let maxActorLines = 1;
    actors.forEach((a, i) => {
      xOf[a] = pad + i * colW + colW / 2;
      actorLines[a] = wrapLabel(labels[a], 18, false);
      maxActorLines = Math.max(maxActorLines, actorLines[a].length);
    });
    const topH = Math.max(40, maxActorLines * 14 + 16);
    const totalW = pad * 2 + actors.length * colW;

    let rowsHeight = 0;
    const measured = [];
    for (const row of rows) {
      if (row.type === "message") {
        const lines = wrapLabel(row.text, 25, false);
        const height = Math.max(44, lines.length * 14 + 16);
        measured.push({
          row: row,
          lines: lines,
          height: height,
        });
        rowsHeight += height;
      } else {
        const leftX = Math.min(
          xOf[row.ids[0]],
          xOf[row.ids[row.ids.length - 1]]
        );
        const rightX = Math.max(
          xOf[row.ids[0]],
          xOf[row.ids[row.ids.length - 1]]
        );
        const noteX = leftX - 64;
        const noteW = rightX + 64 - noteX;
        const wrapW = Math.max(1, Math.floor((noteW - 16) / 6));
        const lines = wrapLabel(row.text, wrapW, false);
        const height = Math.max(32, lines.length * 14 + 16);
        measured.push({
          row: row,
          lines: lines,
          height: height,
          noteX: noteX,
          noteW: noteW,
        });
        rowsHeight += height;
      }
    }
    const totalH = pad + topH + rowsHeight + pad;

    for (const a of actors) {
      for (const ln of actorLines[a]) {
        if (ln.length * 6 > 112) {
          addDiagnostic(
            diagnostics,
            "sequence_text_overflow",
            "error",
            "Sequence actor label '" +
              ln +
              "' exceeds its usable width.",
            null
          );
        }
      }
      const boxLeft = xOf[a] - 64;
      const boxRight = xOf[a] + 64;
      if (
        boxLeft < 0 ||
        boxRight > totalW ||
        pad < 0 ||
        pad + topH > totalH
      ) {
        addDiagnostic(
          diagnostics,
          "sequence_text_overflow",
          "error",
          "Sequence actor box leaves the viewBox.",
          null
        );
      }
    }

    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 ' +
        Math.ceil(totalW) +
        " " +
        Math.ceil(totalH) +
        '" width="' +
        Math.ceil(totalW) +
        '" height="' +
        Math.ceil(totalH) +
        '" role="img" aria-label="Mermaid sequence diagram">',
      "<defs>",
      '<marker id="air-seq-arrow" viewBox="0 0 10 10" refX="9" refY="5" ' +
        'markerWidth="7" markerHeight="7" orient="auto">',
      '<path d="M 0 1 L 10 5 L 0 9 z" fill="#334155" />',
      "</marker>",
      "</defs>",
    ];

    for (const a of actors) {
      const cx = xOf[a];
      out.push(
        '<line x1="' +
          cx +
          '" y1="' +
          (pad + topH) +
          '" x2="' +
          cx +
          '" y2="' +
          (totalH - pad) +
          '" stroke="#cbd5e1" stroke-dasharray="4,4" stroke-width="1.5" />'
      );
      out.push(
        '<rect x="' +
          (cx - 64) +
          '" y="' +
          pad +
          '" width="128" height="' +
          topH +
          '" rx="6" fill="#eff6ff" stroke="#2563eb" stroke-width="1.5" />'
      );
      const lines = actorLines[a];
      const startY =
        pad + topH / 2 - ((lines.length - 1) * 14) / 2 + 4;
      lines.forEach((ln, idx) => {
        out.push(
          '<text x="' +
            cx +
            '" y="' +
            (startY + idx * 14) +
            '" text-anchor="middle" font-size="12" font-weight="600" ' +
            'fill="#0f172a">' +
            esc(ln) +
            "</text>"
        );
      });
    }

    let rowTop = pad + topH;
    for (const item of measured) {
      const row = item.row;
      const lines = item.lines;
      if (row.type === "message") {
        const x1 = xOf[row.from];
        const x2 = xOf[row.to];
        const arrowY = rowTop + item.height - 10;
        const dash = row.arrow.startsWith("--")
          ? ' stroke-dasharray="5,4"'
          : "";
        out.push(
          '<line x1="' +
            x1 +
            '" y1="' +
            arrowY +
            '" x2="' +
            x2 +
            '" y2="' +
            arrowY +
            '" stroke="#334155" stroke-width="1.6"' +
            dash +
            ' marker-end="url(#air-seq-arrow)" />'
        );
        const midX = (x1 + x2) / 2;
        lines.forEach((ln, idx) => {
          out.push(
            '<text x="' +
              midX +
              '" y="' +
              (arrowY - 8 - (lines.length - 1 - idx) * 14) +
              '" text-anchor="middle" font-size="11" fill="#1e293b">' +
              esc(ln) +
              "</text>"
          );
        });
        const usable = Math.abs(x2 - x1) > 0 ? Math.abs(x2 - x1) : colW;
        for (const ln of lines) {
          if (
            ln.length * 6 > usable ||
            midX - (ln.length * 6) / 2 < 0 ||
            midX + (ln.length * 6) / 2 > totalW
          ) {
            addDiagnostic(
              diagnostics,
              "sequence_text_overflow",
              "error",
              "Sequence message text '" +
                ln +
                "' exceeds its usable width or leaves the viewBox.",
              row.line
            );
          }
        }
      } else {
        const noteY = rowTop + 6;
        const boxH = item.height;
        out.push(
          '<rect x="' +
            item.noteX +
            '" y="' +
            noteY +
            '" width="' +
            item.noteW +
            '" height="' +
            boxH +
            '" rx="4" fill="#fef9c3" stroke="#ca8a04" stroke-width="1.4" />'
        );
        const midX = item.noteX + item.noteW / 2;
        lines.forEach((ln, idx) => {
          out.push(
            '<text x="' +
              midX +
              '" y="' +
              (noteY + 18 + idx * 14) +
              '" text-anchor="middle" font-size="11" fill="#713f12">' +
              esc(ln) +
              "</text>"
          );
        });
        for (const ln of lines) {
          if (
            ln.length * 6 > item.noteW - 16 ||
            item.noteX < 0 ||
            item.noteX + item.noteW > totalW ||
            noteY < 0 ||
            noteY + boxH > totalH
          ) {
            addDiagnostic(
              diagnostics,
              "sequence_text_overflow",
              "error",
              "Sequence note text '" +
                ln +
                "' exceeds its usable width or leaves the viewBox.",
              row.line
            );
          }
        }
      }
      rowTop += item.height;
    }

    out.push("</svg>");
    return { svg: out.join("\n"), diagnostics: diagnostics };
  }

  function renderFallbackSvg(code) {
    const lines = String(code || "").split("\n").slice(0, 14);
    const height = Math.max(84, lines.length * 18 + 36);
    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 640 ' +
        height +
        '" width="640" height="' +
        height +
        '" role="img" aria-label="Mermaid source preview">',
      '<rect x="4" y="4" width="632" height="' +
        (height - 8) +
        '" rx="8" fill="#f8fafc" stroke="#94a3b8" stroke-width="1.2" />',
    ];
    lines.forEach((ln, idx) => {
      out.push(
        '<text x="16" y="' +
          (26 + idx * 18) +
          '" font-family="monospace" font-size="12" fill="#1e293b">' +
          esc(ln) +
          "</text>"
      );
    });
    out.push("</svg>");
    return out.join("\n");
  }

  function lintDiagram(source) {
    const normalized = String(source || "").replace(/\r\n/g, "\n");
    const trimmed = normalized.trim();
    const diagnostics = [];

    if (!trimmed) {
      addDiagnostic(
        diagnostics,
        "empty_diagram",
        "error",
        "No Mermaid source provided.",
        null
      );
      return {
        svg: renderFallbackSvg("No Mermaid source provided."),
        fallback: true,
        diagnostics: finalizeDiagnostics(diagnostics),
      };
    }

    const rawLines = normalized.split("\n");
    let headerIdx = 0;
    while (headerIdx < rawLines.length && !rawLines[headerIdx].trim()) {
      headerIdx += 1;
    }
    const headerLine = headerIdx + 1;
    const first = rawLines[headerIdx].trim();
    const contentLines = rawLines.slice(headerIdx + 1);
    const startLine = headerLine + 1;

    const flowMatch =
      /^(?:flowchart|graph)(?:\s+(LR|RL|TD|TB|AUTO))?(?:\s*%%.*)?$/i.exec(
        first
      );
    let scene = null;
    let sceneKind = null;
    if (flowMatch) {
      const dir = flowMatch[1] ? flowMatch[1].toUpperCase() : "AUTO";
      scene = parseFlowchart(contentLines, dir, startLine);
      sceneKind = "flowchart";
    } else if (/^sequenceDiagram(?:\s*%%.*)?$/i.test(first)) {
      scene = parseSequenceDiagram(contentLines, startLine);
      sceneKind = "sequence";
    } else if (/^stateDiagram(?:-v2)?(?:\s*%%.*)?$/i.test(first)) {
      scene = parseStateDiagram(contentLines, startLine);
      sceneKind = "flowchart";
    } else {
      addDiagnostic(
        diagnostics,
        "unsupported_header",
        "error",
        "Unsupported Mermaid header: '" + first + "'.",
        headerLine
      );
      return {
        svg: renderFallbackSvg(trimmed),
        fallback: true,
        diagnostics: finalizeDiagnostics(diagnostics),
      };
    }

    diagnostics.push(...scene.diagnostics);

    if (sceneKind === "sequence") {
      if (!scene.svg && scene.diagnostics.length === 0) {
        addDiagnostic(
          diagnostics,
          "empty_diagram",
          "error",
          "Mermaid sequence diagram has no actors.",
          null
        );
      }
      const blocking = diagnostics.some((d) =>
        BLOCKING_CODES.has(d.code)
      );
      if (blocking || !scene.svg) {
        return {
          svg: renderFallbackSvg(trimmed),
          fallback: true,
          diagnostics: finalizeDiagnostics(diagnostics),
        };
      }
      return {
        svg: scene.svg,
        fallback: false,
        diagnostics: finalizeDiagnostics(diagnostics),
      };
    }

    const hasNodes = scene.order && scene.order.length > 0;
    if (!hasNodes) {
      if (!diagnostics.some((d) => BLOCKING_CODES.has(d.code))) {
        addDiagnostic(
          diagnostics,
          "empty_diagram",
          "error",
          "Mermaid diagram has no nodes.",
          null
        );
      }
    }

    let svg = null;
    if (hasNodes) {
      svg = renderGraphSvg(
        scene.nodes,
        scene.order,
        scene.edges,
        scene.direction,
        diagnostics,
        headerLine
      );
    }

    const blocking = diagnostics.some((d) =>
      BLOCKING_CODES.has(d.code)
    );
    if (blocking || !svg) {
      return {
        svg: renderFallbackSvg(trimmed),
        fallback: true,
        diagnostics: finalizeDiagnostics(diagnostics),
      };
    }
    return {
      svg: svg,
      fallback: false,
      diagnostics: finalizeDiagnostics(diagnostics),
    };
  }

  function renderSvgSync(source) {
    return lintDiagram(source).svg;
  }

  async function renderDiagram(source, renderId) {
    if (
      typeof globalThis !== "undefined" &&
      globalThis.mermaid &&
      typeof globalThis.mermaid.render === "function"
    ) {
      try {
        const res = await globalThis.mermaid.render(
          renderId || "air-diag",
          String(source || "")
        );
        return typeof res === "string" ? res : res.svg;
      } catch (_err) {
        return renderSvgSync(source);
      }
    }
    return renderSvgSync(source);
  }

  return {
    chooseFlowchartDirection: chooseFlowchartDirection,
    lintDiagram: lintDiagram,
    renderSvgSync: renderSvgSync,
    renderDiagram: renderDiagram,
  };
});

if (typeof module !== "undefined" && require.main === module) {
  const fs = require("fs");
  const inputText = fs.readFileSync(0, "utf8");
  const payload = inputText.trim() ? JSON.parse(inputText) : {};
  const results = {};
  for (const item of payload.sources || []) {
    const linted = module.exports.lintDiagram(item.source);
    results[item.id] = {
      svg: linted.svg,
      fallback: linted.fallback,
      diagnostics: linted.diagnostics,
    };
  }
  process.stdout.write(JSON.stringify({ results: results }));
}
