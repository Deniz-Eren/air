/**
 * @file     mermaid-offline.js
 * @brief    Offline Mermaid SVG renderer with optional vendored Mermaid bridge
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

  function esc(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function wrapLabel(text, maxChars) {
    const segments = String(text)
      .split(/<br\s*\/?>/i)
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
    const lines = [];
    for (const seg of segments) {
      const words = seg.split(/\s+/);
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
    const idMatch = /^([A-Za-z0-9_.*-]+)/.exec(token);
    if (!idMatch) {
      return null;
    }
    return { id: idMatch[1], label: idMatch[1], shape: "rect" };
  }

  function registerNode(nodes, order, parsed) {
    if (!parsed) {
      return null;
    }
    if (!nodes[parsed.id]) {
      nodes[parsed.id] = {
        id: parsed.id,
        label: parsed.label,
        shape: parsed.shape,
      };
      order.push(parsed.id);
    } else if (
      parsed.label !== parsed.id &&
      nodes[parsed.id].label === parsed.id
    ) {
      nodes[parsed.id].label = parsed.label;
      nodes[parsed.id].shape = parsed.shape;
    }
    return parsed.id;
  }

  function splitFlowchartLine(norm) {
    const parts = [];
    const ops = [];
    const edgeAtRe = /^(~~~|-->|-\.+->|==>|---|--)\s*(?:\|([^|]+)\|)?\s*/;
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

  function parseFlowchart(lines, direction) {
    const nodes = {};
    const order = [];
    const edges = [];

    for (const raw of lines) {
      const line = raw.trim();
      if (
        !line ||
        line.startsWith("%%") ||
        line.startsWith("subgraph") ||
        line === "end" ||
        /^direction\s+(?:TB|TD|BT|RL|LR)\b/i.test(line) ||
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
        registerNode(nodes, order, solo);
        continue;
      }

      for (let i = 0; i < ops.length; i += 1) {
        const fromId = registerNode(nodes, order, parseNodeToken(parts[i]));
        const toId = registerNode(nodes, order, parseNodeToken(parts[i + 1]));
        if (fromId && toId) {
          edges.push({
            from: fromId,
            to: toId,
            label: ops[i].label,
            style: ops[i].style,
          });
        }
      }
    }

    return renderGraphSvg(nodes, order, edges, direction);
  }

  function parseStateDiagram(lines) {
    const nodes = {};
    const order = [];
    const edges = [];
    let termCount = 0;

    const stateRe = new RegExp(
      "^(\\[\\*\\]|[A-Za-z0-9_-]+)\\s*-->\\s*" +
        "(\\[\\*\\]|[A-Za-z0-9_-]+)(?:\\s*:\\s*(.+))?$"
    );

    for (const raw of lines) {
      const line = raw.trim();
      if (!line || line.startsWith("%%") || line.startsWith("note ")) {
        continue;
      }
      const m = stateRe.exec(line);
      if (m) {
        let src = m[1];
        let dst = m[2];
        if (src === "[*]") {
          src = "__start_" + termCount;
          termCount += 1;
          registerNode(nodes, order, {
            id: src,
            label: "Start",
            shape: "terminal",
          });
        } else {
          registerNode(nodes, order, { id: src, label: src, shape: "round" });
        }
        if (dst === "[*]") {
          dst = "__end_" + termCount;
          termCount += 1;
          registerNode(nodes, order, {
            id: dst,
            label: "End",
            shape: "terminal",
          });
        } else {
          registerNode(nodes, order, { id: dst, label: dst, shape: "round" });
        }
        edges.push({
          from: src,
          to: dst,
          label: m[3] ? m[3].trim() : "",
          style: "solid",
        });
      }
    }
    return renderGraphSvg(nodes, order, edges, "TD");
  }

  function renderGraphSvg(nodes, order, edges, direction) {
    if (order.length === 0) {
      return renderFallbackSvg("Empty Mermaid diagram");
    }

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
    for (const id of order) {
      const r = ranks[id];
      maxRank = Math.max(maxRank, r);
      if (!columns[r]) {
        columns[r] = [];
      }
      columns[r].push(id);
    }

    const boxW = 164;
    const boxH = 54;
    const gapX = 56;
    const gapY = 44;
    const pad = 28;
    const pos = {};
    let maxPerRank = 1;
    for (let r = 0; r <= maxRank; r += 1) {
      maxPerRank = Math.max(maxPerRank, (columns[r] || []).length);
    }

    const depth = maxRank + 1;
    const effDir =
      !direction || direction === "AUTO"
        ? chooseFlowchartDirection(maxPerRank, depth)
        : direction;
    const horiz = effDir === "LR" || effDir === "RL";

    const totalW = horiz
      ? pad * 2 + (maxRank + 1) * boxW + maxRank * gapX
      : pad * 2 + maxPerRank * boxW + (maxPerRank - 1) * gapX;
    const totalH = horiz
      ? pad * 2 + maxPerRank * boxH + (maxPerRank - 1) * gapY
      : pad * 2 + (maxRank + 1) * boxH + maxRank * gapY;

    for (let r = 0; r <= maxRank; r += 1) {
      const col = columns[r] || [];
      const rankIdx = effDir === "RL" ? maxRank - r : r;
      col.forEach((id, idx) => {
        const span = col.length;
        if (horiz) {
          const usedH = span * boxH + (span - 1) * gapY;
          const offsetY = (totalH - usedH) / 2;
          pos[id] = {
            x: pad + rankIdx * (boxW + gapX),
            y: offsetY + idx * (boxH + gapY),
          };
        } else {
          const usedW = span * boxW + (span - 1) * gapX;
          const offsetX = (totalW - usedW) / 2;
          pos[id] = {
            x: offsetX + idx * (boxW + gapX),
            y: pad + rankIdx * (boxH + gapY),
          };
        }
      });
    }

    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 ' +
        Math.ceil(totalW) +
        " " +
        Math.ceil(totalH) +
        '" role="img" aria-label="Mermaid diagram">',
      "<defs>",
      '<marker id="air-arrow" viewBox="0 0 10 10" refX="9" refY="5" ' +
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
      '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />',
      "</marker>",
      "</defs>",
    ];

    for (const e of edges) {
      if (e.style === "invisible") {
        continue;
      }
      const a = pos[e.from];
      const b = pos[e.to];
      if (!a || !b) {
        continue;
      }
      let x1 = a.x + boxW / 2;
      let y1 = a.y + boxH / 2;
      let x2 = b.x + boxW / 2;
      let y2 = b.y + boxH / 2;

      if (horiz) {
        if (b.x >= a.x) {
          x1 = a.x + boxW;
          x2 = b.x;
        } else {
          x1 = a.x;
          x2 = b.x + boxW;
        }
      } else if (b.y >= a.y) {
        y1 = a.y + boxH;
        y2 = b.y;
      } else {
        y1 = a.y;
        y2 = b.y + boxH;
      }

      const midX = (x1 + x2) / 2;
      const midY = (y1 + y2) / 2;
      const dash = e.style === "dashed" ? ' stroke-dasharray="5,4"' : "";
      const pathD = horiz
        ? "M " + x1 + " " + y1 + " C " + midX + " " + y1 + ", " + midX + " " +
          y2 + ", " + x2 + " " + y2
        : "M " + x1 + " " + y1 + " C " + x1 + " " + midY + ", " + x2 + " " +
          midY + ", " + x2 + " " + y2;

      out.push(
        '<path d="' +
          pathD +
          '" fill="none" stroke="#475569" stroke-width="1.8"' +
          dash +
          ' marker-end="url(#air-arrow)" />'
      );

      if (e.label) {
        const lw = Math.min(140, Math.max(44, e.label.length * 7 + 12));
        out.push(
          '<rect x="' +
            (midX - lw / 2) +
            '" y="' +
            (midY - 10) +
            '" width="' +
            lw +
            '" height="20" rx="4" fill="#ffffff" stroke="#cbd5e1" />'
        );
        out.push(
          '<text x="' +
            midX +
            '" y="' +
            (midY + 4) +
            '" text-anchor="middle" font-size="11" fill="#334155">' +
            esc(e.label) +
            "</text>"
        );
      }
    }

    for (const id of order) {
      const node = nodes[id];
      const p = pos[id];
      const cx = p.x + boxW / 2;
      const cy = p.y + boxH / 2;
      const wrapped = wrapLabel(node.label, 20).slice(0, 3);

      if (node.shape === "terminal") {
        out.push(
          '<circle cx="' +
            cx +
            '" cy="' +
            cy +
            '" r="18" fill="#0f766e" stroke="#134e4a" stroke-width="2" />'
        );
        out.push(
          '<text x="' +
            cx +
            '" y="' +
            (cy + 4) +
            '" text-anchor="middle" font-size="11" fill="#ffffff">' +
            esc(node.label) +
            "</text>"
        );
        continue;
      }

      if (node.shape === "diamond") {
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
          (p.y + boxH) +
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
            boxH +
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
            'font-weight="600" fill="#0f172a">' +
            esc(ln) +
            "</text>"
        );
      });
    }

    out.push("</svg>");
    return out.join("\n");
  }

  function parseSequenceDiagram(lines) {
    const actors = [];
    const labels = {};
    const messages = [];

    function ensureActor(id, label) {
      if (!labels[id]) {
        actors.push(id);
        labels[id] = label || id;
      }
    }

    const partRe =
      /^(?:participant|actor)\s+([A-Za-z0-9_-]+)(?:\s+as\s+(.+))?$/;
    const msgRe =
      /^([A-Za-z0-9_-]+)\s*(-->>|->>|-->|->)\s*([A-Za-z0-9_-]+)\s*:\s*(.*)$/;

    for (const raw of lines) {
      const line = raw.trim();
      if (!line || line.startsWith("%%")) {
        continue;
      }
      const pMatch = partRe.exec(line);
      if (pMatch) {
        ensureActor(pMatch[1], pMatch[2] ? pMatch[2].trim() : pMatch[1]);
        continue;
      }
      const mMatch = msgRe.exec(line);
      if (mMatch) {
        ensureActor(mMatch[1]);
        ensureActor(mMatch[3]);
        messages.push({
          from: mMatch[1],
          arrow: mMatch[2],
          to: mMatch[3],
          text: mMatch[4].trim(),
        });
      }
    }

    if (actors.length === 0) {
      return renderFallbackSvg("Empty sequence diagram");
    }

    const colW = 170;
    const pad = 24;
    const topH = 40;
    const rowH = 44;
    const totalW = pad * 2 + actors.length * colW;
    const totalH = pad * 2 + topH + Math.max(1, messages.length) * rowH + 24;
    const xOf = {};
    actors.forEach((a, i) => {
      xOf[a] = pad + i * colW + colW / 2;
    });

    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 ' +
        totalW +
        " " +
        totalH +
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
      out.push(
        '<text x="' +
          cx +
          '" y="' +
          (pad + 24) +
          '" text-anchor="middle" font-size="12" font-weight="600" ' +
          'fill="#0f172a">' +
          esc(labels[a]) +
          "</text>"
      );
    }

    messages.forEach((msg, idx) => {
      const y = pad + topH + 28 + idx * rowH;
      const x1 = xOf[msg.from];
      const x2 = xOf[msg.to];
      const dash = msg.arrow.startsWith("--") ? ' stroke-dasharray="5,4"' : "";
      out.push(
        '<line x1="' +
          x1 +
          '" y1="' +
          y +
          '" x2="' +
          x2 +
          '" y2="' +
          y +
          '" stroke="#334155" stroke-width="1.6"' +
          dash +
          ' marker-end="url(#air-seq-arrow)" />'
      );
      out.push(
        '<text x="' +
          (x1 + x2) / 2 +
          '" y="' +
          (y - 7) +
          '" text-anchor="middle" font-size="11" fill="#1e293b">' +
          esc(msg.text) +
          "</text>"
      );
    });

    out.push("</svg>");
    return out.join("\n");
  }

  function renderFallbackSvg(code) {
    const lines = String(code || "").split("\n").slice(0, 14);
    const height = Math.max(84, lines.length * 18 + 36);
    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" class="air-mermaid-svg" ' +
        'viewBox="0 0 640 ' +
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

  function renderSvgSync(source) {
    const raw = String(source || "").trim();
    if (!raw) {
      return renderFallbackSvg("No Mermaid source provided.");
    }
    const lines = raw.replace(/\r\n/g, "\n").split("\n");
    const first = lines[0].trim();
    const flowMatch =
      /^(?:flowchart|graph)(?:\s+(LR|RL|TD|TB|AUTO))?\b/i.exec(first);
    if (flowMatch) {
      const dir = flowMatch[1] ? flowMatch[1].toUpperCase() : "AUTO";
      return parseFlowchart(lines.slice(1), dir);
    }
    if (/^sequenceDiagram\b/i.test(first)) {
      return parseSequenceDiagram(lines.slice(1));
    }
    if (/^stateDiagram(?:-v2)?\b/i.test(first)) {
      return parseStateDiagram(lines.slice(1));
    }
    return renderFallbackSvg(raw);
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
    renderSvgSync: renderSvgSync,
    renderDiagram: renderDiagram,
  };
});
