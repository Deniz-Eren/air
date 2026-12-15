/**
 * @file     yaml-codec.js
 * @brief    Zero-dependency offline YAML parser and serializer for AIR reviews
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

// need:: COMP_APP_0001
// need:: ICD_APP_0001

(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.AirYaml = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const SIMPLE_KEY_RE = /^[A-Za-z_][A-Za-z0-9_-]*$/;
  const YAML_KEYWORD_RE = /^(?:true|false|null|yes|no|on|off|y|n)$/i;
  const INT_RE = /^-?(?:0|[1-9][0-9]*)$/;
  const FLOAT_RE =
    /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?|[eE][+-]?[0-9]+)$/;
  const CTRL_RE = /[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]/;
  const TRAILING_WS_RE = /[ \t]+$/;

  function quoteString(text) {
    return JSON.stringify(text)
      .replace(/\x7f/g, "\\u007f")
      .replace(/\x85/g, "\\u0085")
      .replace(/\u2028/g, "\\u2028")
      .replace(/\u2029/g, "\\u2029");
  }

  function stripInlineComment(line) {
    let inSingle = false;
    let inDouble = false;
    let escaped = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (escaped) {
        escaped = false;
        continue;
      }
      if (ch === "\\" && inDouble) {
        escaped = true;
        continue;
      }
      if (ch === "'" && !inDouble) {
        if (inSingle && line[i + 1] === "'") {
          i += 1;
          continue;
        }
        inSingle = !inSingle;
      } else if (ch === '"' && !inSingle) {
        inDouble = !inDouble;
      } else if (
        ch === "#" &&
        !inSingle &&
        !inDouble &&
        (i === 0 || line[i - 1] === " " || line[i - 1] === "\t")
      ) {
        return line.slice(0, i).replace(/[ \t]+$/, "");
      }
    }
    return line.replace(/[ \t]+$/, "");
  }

  function findColonIndex(text) {
    let inSingle = false;
    let inDouble = false;
    let escaped = false;
    let depth = 0;
    for (let i = 0; i < text.length; i += 1) {
      const ch = text[i];
      if (escaped) {
        escaped = false;
        continue;
      }
      if (ch === "\\" && inDouble) {
        escaped = true;
        continue;
      }
      if (ch === "'" && !inDouble) {
        if (inSingle && text[i + 1] === "'") {
          i += 1;
          continue;
        }
        inSingle = !inSingle;
      } else if (ch === '"' && !inSingle) {
        inDouble = !inDouble;
      } else if (!inSingle && !inDouble) {
        if (ch === "[" || ch === "{") {
          depth += 1;
        } else if (ch === "]" || ch === "}") {
          depth = Math.max(0, depth - 1);
        } else if (
          ch === ":" &&
          depth === 0 &&
          (i + 1 === text.length ||
            text[i + 1] === " " ||
            text[i + 1] === "\t")
        ) {
          return i;
        }
      }
    }
    return -1;
  }

  function splitFlowItems(inner) {
    const items = [];
    let start = 0;
    let inSingle = false;
    let inDouble = false;
    let escaped = false;
    let depth = 0;
    for (let i = 0; i < inner.length; i += 1) {
      const ch = inner[i];
      if (escaped) {
        escaped = false;
        continue;
      }
      if (ch === "\\" && inDouble) {
        escaped = true;
        continue;
      }
      if (ch === "'" && !inDouble) {
        if (inSingle && inner[i + 1] === "'") {
          i += 1;
          continue;
        }
        inSingle = !inSingle;
      } else if (ch === '"' && !inSingle) {
        inDouble = !inDouble;
      } else if (!inSingle && !inDouble) {
        if (ch === "[" || ch === "{") {
          depth += 1;
        } else if (ch === "]" || ch === "}") {
          depth -= 1;
        } else if (ch === "," && depth === 0) {
          items.push(inner.slice(start, i).trim());
          start = i + 1;
        }
      }
    }
    const tail = inner.slice(start).trim();
    if (tail.length > 0) {
      items.push(tail);
    }
    return items;
  }

  function isClosedDoubleQuote(text) {
    if (!text.startsWith('"') || text.length < 2) {
      return false;
    }
    let escaped = false;
    for (let i = 1; i < text.length; i += 1) {
      if (escaped) {
        escaped = false;
        continue;
      }
      if (text[i] === "\\") {
        escaped = true;
        continue;
      }
      if (text[i] === '"') {
        return i === text.length - 1;
      }
    }
    return false;
  }

  function isClosedSingleQuote(text) {
    if (!text.startsWith("'") || text.length < 2) {
      return false;
    }
    for (let i = 1; i < text.length; i += 1) {
      if (text[i] === "'") {
        if (text[i + 1] === "'") {
          i += 1;
          continue;
        }
        return i === text.length - 1;
      }
    }
    return false;
  }

  function unescapeDoubleQuoted(val, lineNo) {
    let out = "";
    const inner = val.slice(1, -1);
    for (let i = 0; i < inner.length; i += 1) {
      const ch = inner[i];
      if (ch !== "\\") {
        out += ch;
        continue;
      }
      if (i + 1 >= inner.length) {
        throw new Error(
          "YAML line " + lineNo + ": trailing backslash in quoted string"
        );
      }
      const nx = inner[i + 1];
      i += 1;
      if (nx === "n") {
        out += "\n";
      } else if (nx === "r") {
        out += "\r";
      } else if (nx === "t" || nx === "\t") {
        out += "\t";
      } else if (nx === "b") {
        out += "\b";
      } else if (nx === "f") {
        out += "\f";
      } else if (nx === "0") {
        out += "\0";
      } else if (nx === "a") {
        out += "\x07";
      } else if (nx === "v") {
        out += "\x0b";
      } else if (nx === "e") {
        out += "\x1b";
      } else if (nx === '"' || nx === "\\" || nx === "/" || nx === " ") {
        out += nx;
      } else if (nx === "_") {
        out += "\u00a0";
      } else if (nx === "N") {
        out += "\u0085";
      } else if (nx === "L") {
        out += "\u2028";
      } else if (nx === "P") {
        out += "\u2029";
      } else if (nx === "x") {
        const hex = inner.slice(i + 1, i + 3);
        if (!/^[0-9a-fA-F]{2}$/.test(hex)) {
          throw new Error("YAML line " + lineNo + ": invalid \\x escape");
        }
        out += String.fromCharCode(Number.parseInt(hex, 16));
        i += 2;
      } else if (nx === "u") {
        const hex = inner.slice(i + 1, i + 5);
        if (!/^[0-9a-fA-F]{4}$/.test(hex)) {
          throw new Error("YAML line " + lineNo + ": invalid \\u escape");
        }
        out += String.fromCharCode(Number.parseInt(hex, 16));
        i += 4;
      } else if (nx === "U") {
        const hex = inner.slice(i + 1, i + 9);
        if (!/^[0-9a-fA-F]{8}$/.test(hex)) {
          throw new Error("YAML line " + lineNo + ": invalid \\U escape");
        }
        out += String.fromCodePoint(Number.parseInt(hex, 16));
        i += 8;
      } else {
        throw new Error(
          "YAML line " + lineNo + ": invalid double-quoted escape \\" + nx
        );
      }
    }
    return out;
  }

  function endsWithOddBackslashes(str) {
    let count = 0;
    for (let i = str.length - 1; i >= 0 && str[i] === "\\"; i -= 1) {
      count += 1;
    }
    return count % 2 === 1;
  }

  function parseScalar(raw, lineNo) {
    const val = raw.trim();
    if (val === "" || val === "null" || val === "Null" || val === "NULL") {
      return null;
    }
    if (val === "~") {
      return null;
    }
    if (val === "true" || val === "True" || val === "TRUE") {
      return true;
    }
    if (val === "false" || val === "False" || val === "FALSE") {
      return false;
    }
    if (isClosedDoubleQuote(val)) {
      return unescapeDoubleQuoted(val, lineNo);
    }
    if (isClosedSingleQuote(val)) {
      return val.slice(1, -1).replace(/''/g, "'");
    }
    if (val.startsWith("[") && val.endsWith("]")) {
      const inner = val.slice(1, -1).trim();
      if (!inner) {
        return [];
      }
      return splitFlowItems(inner).map((item) => parseScalar(item, lineNo));
    }
    if (val.startsWith("{") && val.endsWith("}")) {
      const inner = val.slice(1, -1).trim();
      if (!inner) {
        return {};
      }
      const out = {};
      for (const part of splitFlowItems(inner)) {
        const idx = findColonIndex(part);
        if (idx === -1) {
          throw new Error(
            "YAML line " + lineNo + ": invalid flow mapping entry"
          );
        }
        const k = String(parseScalar(part.slice(0, idx), lineNo));
        out[k] = parseScalar(part.slice(idx + 1), lineNo);
      }
      return out;
    }
    if (INT_RE.test(val)) {
      return Number.parseInt(val, 10);
    }
    if (FLOAT_RE.test(val)) {
      return Number.parseFloat(val);
    }
    return val;
  }

  function parseKey(raw, lineNo) {
    const trimmed = raw.trim();
    if (isClosedDoubleQuote(trimmed) || isClosedSingleQuote(trimmed)) {
      return String(parseScalar(trimmed, lineNo));
    }
    return trimmed;
  }

  function parseBlockHeader(raw) {
    const m = /^([|>])(?:([+-])([1-9])?|([1-9])([+-])?)?$/.exec(raw.trim());
    if (!m) {
      return null;
    }
    const chomp = m[2] || m[5] || "clip";
    const indStr = m[3] || m[4] || null;
    return {
      style: m[1],
      chomp: chomp,
      explicitIndent: indStr ? Number.parseInt(indStr, 10) : null,
    };
  }

  function foldBlockLines(lines) {
    const parts = [];
    let idx = 0;
    while (idx < lines.length) {
      const line = lines[idx];
      if (line === "") {
        let empties = 0;
        while (idx < lines.length && lines[idx] === "") {
          empties += 1;
          idx += 1;
        }
        if (parts.length > 0 && idx < lines.length) {
          parts.push("\n".repeat(empties));
        }
        continue;
      }
      const isMoreIndented = line.startsWith(" ") || line.startsWith("\t");
      if (parts.length > 0) {
        const prev = parts[parts.length - 1];
        if (!prev.endsWith("\n")) {
          if (isMoreIndented || prev.startsWith(" ")) {
            parts.push("\n");
          } else {
            parts.push(" ");
          }
        }
      }
      parts.push(line);
      idx += 1;
    }
    return parts.join("");
  }

  function foldFlowLines(lines) {
    const parts = [];
    let idx = 0;
    while (idx < lines.length) {
      const line = lines[idx];
      if (line === "") {
        let empties = 0;
        while (idx < lines.length && lines[idx] === "") {
          empties += 1;
          idx += 1;
        }
        if (parts.length > 0 && idx < lines.length) {
          parts.push("\n".repeat(empties));
        }
        continue;
      }
      if (parts.length > 0 && !parts[parts.length - 1].endsWith("\n")) {
        parts.push(" ");
      }
      parts.push(line);
      idx += 1;
    }
    return parts.join("");
  }

  function parse(text) {
    if (typeof text !== "string") {
      throw new Error("YAML input must be a string.");
    }
    const norm = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const rawLines = (norm.endsWith("\n") ? norm.slice(0, -1) : norm).split(
      "\n"
    );
    const total = rawLines.length;
    let pos = 0;

    function skipIgnorable() {
      while (pos < total) {
        const cleaned = stripInlineComment(rawLines[pos]);
        const trimmed = cleaned.trim();
        if (trimmed === "" || trimmed === "---" || trimmed === "...") {
          pos += 1;
          continue;
        }
        break;
      }
    }

    function currentIndent() {
      const line = rawLines[pos];
      let n = 0;
      while (n < line.length && line[n] === " ") {
        n += 1;
      }
      return n;
    }

    function readQuotedScalar(firstFragment, quoteChar, lineNo) {
      const isClosed =
        quoteChar === '"' ? isClosedDoubleQuote : isClosedSingleQuote;
      let acc = firstFragment;
      let emptyCount = 0;
      while (!isClosed(acc) && pos < total) {
        const raw = rawLines[pos];
        const trimmed = raw.trim();
        pos += 1;
        if (trimmed === "") {
          emptyCount += 1;
          continue;
        }
        const cleaned = raw.trim();
        if (quoteChar === '"' && endsWithOddBackslashes(acc)) {
          acc = stripInlineComment(acc.slice(0, -1) + cleaned);
          emptyCount = 0;
          continue;
        }
        const sep =
          emptyCount > 0
            ? quoteChar === '"'
              ? "\\n".repeat(emptyCount)
              : "\n".repeat(emptyCount)
            : " ";
        acc = stripInlineComment(acc + sep + cleaned);
        emptyCount = 0;
      }
      if (!isClosed(acc)) {
        throw new Error(
          "YAML line " + lineNo + ": unterminated quoted scalar"
        );
      }
      return parseScalar(acc, lineNo);
    }

    function readPlainScalar(firstFragment, parentIndent, lineNo) {
      const chunks = [firstFragment.trim()];
      let scan = pos;
      while (scan < total) {
        const raw = rawLines[scan];
        if (raw.trim() === "") {
          let look = scan;
          const blanks = [];
          while (look < total && rawLines[look].trim() === "") {
            blanks.push("");
            look += 1;
          }
          if (look >= total) {
            break;
          }
          const nextCleaned = stripInlineComment(rawLines[look]);
          if (nextCleaned.trim() === "") {
            break;
          }
          let ind = 0;
          while (ind < rawLines[look].length && rawLines[look][ind] === " ") {
            ind += 1;
          }
          if (ind <= parentIndent) {
            break;
          }
          chunks.push(...blanks);
          chunks.push(nextCleaned.trim());
          scan = look + 1;
          pos = scan;
          continue;
        }
        const cleaned = stripInlineComment(raw);
        if (cleaned.trim() === "") {
          break;
        }
        let ind = 0;
        while (ind < raw.length && raw[ind] === " ") {
          ind += 1;
        }
        if (ind <= parentIndent) {
          break;
        }
        chunks.push(cleaned.trim());
        scan += 1;
        pos = scan;
      }
      if (chunks.length === 1) {
        return parseScalar(chunks[0], lineNo);
      }
      return foldFlowLines(chunks);
    }

    function readInlineScalar(fragment, parentIndent, lineNo) {
      const trimmed = fragment.trim();
      if (trimmed.startsWith('"')) {
        return isClosedDoubleQuote(trimmed)
          ? parseScalar(trimmed, lineNo)
          : readQuotedScalar(trimmed, '"', lineNo);
      }
      if (trimmed.startsWith("'")) {
        return isClosedSingleQuote(trimmed)
          ? parseScalar(trimmed, lineNo)
          : readQuotedScalar(trimmed, "'", lineNo);
      }
      if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
        return parseScalar(trimmed, lineNo);
      }
      return readPlainScalar(trimmed, parentIndent, lineNo);
    }

    function readBlockScalar(parentIndent, header) {
      const collected = [];
      let contentIndent = header.explicitIndent
        ? parentIndent + header.explicitIndent
        : null;

      while (pos < total) {
        const line = rawLines[pos];
        const spacesOnly = /^ *$/.test(line);
        if (spacesOnly && (contentIndent === null ||
            line.length <= contentIndent)) {
          collected.push("");
          pos += 1;
          continue;
        }
        if (spacesOnly && contentIndent !== null &&
            line.length > contentIndent) {
          collected.push(line.slice(contentIndent));
          pos += 1;
          continue;
        }
        let ind = 0;
        while (ind < line.length && line[ind] === " ") {
          ind += 1;
        }
        if (ind <= parentIndent) {
          break;
        }
        if (contentIndent === null) {
          contentIndent = ind;
        }
        if (ind < contentIndent) {
          break;
        }
        collected.push(line.slice(contentIndent));
        pos += 1;
      }

      let trailingBlanks = 0;
      while (
        collected.length > 0 &&
        collected[collected.length - 1] === ""
      ) {
        collected.pop();
        trailingBlanks += 1;
      }

      if (collected.length === 0) {
        return header.chomp === "+" ? "\n".repeat(trailingBlanks) : "";
      }

      const body =
        header.style === "|"
          ? collected.join("\n")
          : foldBlockLines(collected);

      if (header.chomp === "-") {
        return body;
      }
      if (header.chomp === "+") {
        return body + "\n" + "\n".repeat(trailingBlanks);
      }
      return body + "\n";
    }

    function parseNode(minIndent) {
      skipIgnorable();
      if (pos >= total) {
        return null;
      }
      const indent = currentIndent();
      if (indent < minIndent) {
        return null;
      }
      const cleaned = stripInlineComment(rawLines[pos]);
      const content = cleaned.slice(indent);
      if (content === "-" || content.startsWith("- ")) {
        return parseSequence(indent);
      }
      if (findColonIndex(content) !== -1) {
        return parseMapping(indent);
      }
      const lineNo = pos + 1;
      pos += 1;
      return readInlineScalar(content, indent, lineNo);
    }

    function parseSequence(seqIndent) {
      const arr = [];
      while (true) {
        skipIgnorable();
        if (pos >= total) {
          break;
        }
        const indent = currentIndent();
        if (indent !== seqIndent) {
          break;
        }
        const cleaned = stripInlineComment(rawLines[pos]);
        const content = cleaned.slice(indent);
        if (content !== "-" && !content.startsWith("- ")) {
          break;
        }
        const lineNo = pos + 1;
        const afterDash = content.length > 1 ? content.slice(2) : "";
        const trimmedAfter = afterDash.trim();

        if (trimmedAfter === "") {
          pos += 1;
          skipIgnorable();
          if (pos < total && currentIndent() > seqIndent) {
            arr.push(parseNode(currentIndent()));
          } else {
            arr.push(null);
          }
          continue;
        }

        const blockHdr = parseBlockHeader(trimmedAfter);
        if (blockHdr) {
          pos += 1;
          arr.push(readBlockScalar(seqIndent, blockHdr));
          continue;
        }

        const colonIdx = findColonIndex(afterDash);
        if (colonIdx !== -1 && !trimmedAfter.startsWith("{")) {
          const itemIndent = seqIndent + 2;
          const mapObj = {};
          const key = parseKey(afterDash.slice(0, colonIdx), lineNo);
          const rest = afterDash.slice(colonIdx + 1).trim();
          pos += 1;
          mapObj[key] = resolveMappingValue(itemIndent, rest, lineNo);
          parseMappingContinuation(itemIndent, mapObj);
          arr.push(mapObj);
          continue;
        }

        pos += 1;
        arr.push(readInlineScalar(afterDash, seqIndent, lineNo));
      }
      return arr;
    }

    function resolveMappingValue(keyIndent, rest, lineNo) {
      if (rest === "") {
        skipIgnorable();
        if (pos >= total) {
          return null;
        }
        const nextInd = currentIndent();
        const nextCleaned = stripInlineComment(rawLines[pos]);
        const nextContent = nextCleaned.slice(nextInd);
        const isSeq = nextContent === "-" || nextContent.startsWith("- ");
        if (nextInd > keyIndent || (nextInd === keyIndent && isSeq)) {
          return parseNode(nextInd);
        }
        return null;
      }
      const blockHdr = parseBlockHeader(rest);
      if (blockHdr) {
        return readBlockScalar(keyIndent, blockHdr);
      }
      return readInlineScalar(rest, keyIndent, lineNo);
    }

    function parseMappingContinuation(mapIndent, obj) {
      while (true) {
        skipIgnorable();
        if (pos >= total) {
          break;
        }
        const indent = currentIndent();
        if (indent !== mapIndent) {
          break;
        }
        const cleaned = stripInlineComment(rawLines[pos]);
        const content = cleaned.slice(indent);
        if (content === "-" || content.startsWith("- ")) {
          break;
        }
        const colonIdx = findColonIndex(content);
        if (colonIdx === -1) {
          throw new Error(
            "YAML line " + (pos + 1) + ": expected mapping key: value"
          );
        }
        const lineNo = pos + 1;
        const key = parseKey(content.slice(0, colonIdx), lineNo);
        const rest = content.slice(colonIdx + 1).trim();
        pos += 1;
        obj[key] = resolveMappingValue(mapIndent, rest, lineNo);
      }
    }

    function parseMapping(mapIndent) {
      const obj = {};
      parseMappingContinuation(mapIndent, obj);
      return obj;
    }

    skipIgnorable();
    if (pos >= total) {
      return null;
    }
    return parseNode(currentIndent());
  }

  function formatKey(key) {
    const keyStr = String(key);
    return SIMPLE_KEY_RE.test(keyStr) && !YAML_KEYWORD_RE.test(keyStr)
      ? keyStr
      : quoteString(keyStr);
  }

  function isPlainObject(val) {
    return val !== null && typeof val === "object" && !Array.isArray(val);
  }

  function dumpScalar(val, indent) {
    if (val === null || val === undefined) {
      return "null";
    }
    if (typeof val === "boolean") {
      return val ? "true" : "false";
    }
    if (typeof val === "number") {
      if (!Number.isFinite(val)) {
        return "null";
      }
      if (val === 0) {
        return "0";
      }
      const raw = String(val);
      if (raw.includes("e") && !raw.includes(".")) {
        const idx = raw.indexOf("e");
        return raw.slice(0, idx) + ".0" + raw.slice(idx);
      }
      return raw;
    }
    const str = String(val);
    if (str.includes("\n") && !CTRL_RE.test(str)) {
      const splitLines = str.split("\n");
      const firstNonEmpty = splitLines.find((l) => l.length > 0) || "";
      const hasTrailingWs = splitLines.some((l) => TRAILING_WS_RE.test(l));
      if (!firstNonEmpty || firstNonEmpty.startsWith("\t") || hasTrailingWs) {
        return quoteString(str);
      }
      const needsExplicitIndent = firstNonEmpty.startsWith(" ");
      let chomp = "-";
      let trimmed = str;
      if (str.endsWith("\n\n")) {
        chomp = "+";
        trimmed = str.slice(0, -1);
      } else if (str.endsWith("\n")) {
        chomp = "";
        trimmed = str.slice(0, -1);
      }
      const lines = trimmed.split("\n");
      const pad = " ".repeat(indent + 2);
      const header = "|" + (needsExplicitIndent ? "2" : "") + chomp;
      const body = lines
        .map((line) => (line === "" ? "" : pad + line))
        .join("\n");
      return header + "\n" + body;
    }
    return quoteString(str);
  }

  function dumpNode(val, indent) {
    const pad = " ".repeat(indent);
    if (Array.isArray(val)) {
      if (val.length === 0) {
        return pad + "[]";
      }
      const chunks = [];
      for (const item of val) {
        if (isPlainObject(item)) {
          const entries = Object.entries(item);
          if (entries.length === 0) {
            chunks.push(pad + "- {}");
            continue;
          }
          const [firstKey, firstVal] = entries[0];
          const firstLine = dumpEntry(firstKey, firstVal, indent + 2);
          const firstTrimmed = firstLine.slice(indent + 2);
          chunks.push(pad + "- " + firstTrimmed);
          for (let i = 1; i < entries.length; i += 1) {
            const [k, v] = entries[i];
            chunks.push(dumpEntry(k, v, indent + 2));
          }
        } else if (Array.isArray(item)) {
          if (item.length === 0) {
            chunks.push(pad + "- []");
          } else {
            chunks.push(pad + "-\n" + dumpNode(item, indent + 2));
          }
        } else {
          chunks.push(pad + "- " + dumpScalar(item, indent));
        }
      }
      return chunks.join("\n");
    }

    if (isPlainObject(val)) {
      const entries = Object.entries(val);
      if (entries.length === 0) {
        return pad + "{}";
      }
      return entries.map(([k, v]) => dumpEntry(k, v, indent)).join("\n");
    }

    return pad + dumpScalar(val, indent);
  }

  function dumpEntry(key, val, indent) {
    const pad = " ".repeat(indent);
    const fk = formatKey(key);
    if (Array.isArray(val)) {
      if (val.length === 0) {
        return pad + fk + ": []";
      }
      return pad + fk + ":\n" + dumpNode(val, indent + 2);
    }
    if (isPlainObject(val)) {
      if (Object.keys(val).length === 0) {
        return pad + fk + ": {}";
      }
      return pad + fk + ":\n" + dumpNode(val, indent + 2);
    }
    return pad + fk + ": " + dumpScalar(val, indent);
  }

  function dump(obj) {
    if (obj === null || obj === undefined) {
      return "null\n";
    }
    return dumpNode(obj, 0) + "\n";
  }

  return { parse: parse, dump: dump };
});
