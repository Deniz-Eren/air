##
# @file     yaml_format.py
# @brief    Canonical YAML serializer matching app/yaml-codec.js
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Canonical YAML output layout shared by Python CLI tools and yaml-codec.js."""

# need:: COMP_SCHEMA_0001
# need:: COMP_APP_0001
# need:: ICD_APP_0001

from __future__ import annotations

import datetime
import json
import math
import re
from pathlib import Path
from typing import Any

SIMPLE_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
YAML_KEYWORD_RE = re.compile(
    r"^(?:true|false|null|yes|no|on|off|y|n)$", re.IGNORECASE
)
CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]")
TRAILING_WS_RE = re.compile(r"[ \t]+$")
ARRAY_INDEX_KEY_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")
MAX_ARRAY_INDEX = (1 << 32) - 2


def _ordered_entries(mapping: dict[Any, Any]) -> list[tuple[str, Any]]:
    """Order dict items identically to ECMAScript Object.entries()."""
    index_entries: list[tuple[int, str, Any]] = []
    string_entries: list[tuple[str, Any]] = []
    for k, v in mapping.items():
        ks = str(k)
        if ARRAY_INDEX_KEY_RE.fullmatch(ks):
            idx = int(ks)
            if idx <= MAX_ARRAY_INDEX:
                index_entries.append((idx, ks, v))
                continue
        string_entries.append((ks, v))
    if not index_entries:
        return string_entries
    index_entries.sort(key=lambda item: item[0])
    return [(ks, v) for _, ks, v in index_entries] + string_entries


def quote_string(text: str) -> str:
    """Return a canonical YAML double-quoted string with no line wrapping."""
    escaped = json.dumps(text, ensure_ascii=False)
    return (
        escaped.replace("\x7f", "\\u007f")
        .replace("\x85", "\\u0085")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def format_key(key: Any) -> str:
    """Format a mapping key unquoted when safe, else double-quoted."""
    key_str = str(key)
    if SIMPLE_KEY_RE.fullmatch(key_str) and not YAML_KEYWORD_RE.fullmatch(
        key_str
    ):
        return key_str
    return quote_string(key_str)


def _format_number(val: float) -> str:
    if isinstance(val, int):
        return str(val)
    if not math.isfinite(val):
        return "null"
    if val == 0:
        return "0"
    neg = val < 0
    raw = repr(abs(val)).lower()
    mant, _, exp_str = raw.partition("e")
    exp = int(exp_str) if exp_str else 0
    if "." in mant:
        int_part, frac_part = mant.split(".", 1)
        digits = int_part + frac_part
        exp -= len(frac_part)
    else:
        digits = mant
    digits = digits.lstrip("0")
    stripped = digits.rstrip("0")
    exp += len(digits) - len(stripped)
    digits = stripped
    k = len(digits)
    n = k + exp
    if k <= n <= 21:
        body = digits + ("0" * (n - k))
    elif 0 < n <= 21:
        body = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        body = "0." + ("0" * (-n)) + digits
    else:
        exp_val = n - 1
        sign_e = "+" if exp_val >= 0 else "-"
        exp_abs = str(abs(exp_val))
        if k == 1:
            body = f"{digits}.0e{sign_e}{exp_abs}"
        else:
            body = f"{digits[0]}.{digits[1:]}e{sign_e}{exp_abs}"
    return ("-" + body) if neg else body


def dump_scalar(val: Any, indent: int) -> str:
    """Serialize one scalar value in canonical AIR YAML layout."""
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return _format_number(val)
    if isinstance(val, datetime.datetime):
        return quote_string(val.isoformat().replace("+00:00", "Z"))
    if isinstance(val, datetime.date):
        return quote_string(val.isoformat())

    text = str(val)
    if "\n" in text and not CTRL_RE.search(text):
        split_lines = text.split("\n")
        first_non_empty = next(
            (line for line in split_lines if len(line) > 0), ""
        )
        has_trailing_ws = any(
            TRAILING_WS_RE.search(line) for line in split_lines
        )
        if (
            not first_non_empty
            or first_non_empty.startswith("\t")
            or has_trailing_ws
        ):
            return quote_string(text)

        needs_explicit_indent = first_non_empty.startswith(" ")
        chomp = "-"
        trimmed = text
        if text.endswith("\n\n"):
            chomp = "+"
            trimmed = text[:-1]
        elif text.endswith("\n"):
            chomp = ""
            trimmed = text[:-1]

        lines = trimmed.split("\n")
        pad = " " * (indent + 2)
        header = "|" + ("2" if needs_explicit_indent else "") + chomp
        body = "\n".join("" if line == "" else pad + line for line in lines)
        return header + "\n" + body

    return quote_string(text)


def _dump_entry(key: Any, val: Any, indent: int) -> str:
    pad = " " * indent
    fk = format_key(key)
    if isinstance(val, list):
        if len(val) == 0:
            return f"{pad}{fk}: []"
        return f"{pad}{fk}:\n{_dump_node(val, indent + 2)}"
    if isinstance(val, dict):
        if len(val) == 0:
            return f"{pad}{fk}: {{}}"
        return f"{pad}{fk}:\n{_dump_node(val, indent + 2)}"
    return f"{pad}{fk}: {dump_scalar(val, indent)}"


def _dump_node(val: Any, indent: int) -> str:
    pad = " " * indent
    if isinstance(val, list):
        if len(val) == 0:
            return f"{pad}[]"
        chunks: list[str] = []
        for item in val:
            if isinstance(item, dict):
                entries = _ordered_entries(item)
                if len(entries) == 0:
                    chunks.append(f"{pad}- {{}}")
                    continue
                first_key, first_val = entries[0]
                first_line = _dump_entry(first_key, first_val, indent + 2)
                first_trimmed = first_line[indent + 2 :]
                chunks.append(f"{pad}- {first_trimmed}")
                for k, v in entries[1:]:
                    chunks.append(_dump_entry(k, v, indent + 2))
            elif isinstance(item, list):
                if len(item) == 0:
                    chunks.append(f"{pad}- []")
                else:
                    chunks.append(f"{pad}-\n{_dump_node(item, indent + 2)}")
            else:
                chunks.append(f"{pad}- {dump_scalar(item, indent)}")
        return "\n".join(chunks)

    if isinstance(val, dict):
        entries = _ordered_entries(val)
        if len(entries) == 0:
            return f"{pad}{{}}"
        return "\n".join(_dump_entry(k, v, indent) for k, v in entries)

    return f"{pad}{dump_scalar(val, indent)}"


def dump_yaml(obj: Any) -> str:
    """Serialize `obj` to canonical AIR YAML matching `yaml-codec.js`."""
    if obj is None:
        return "null\n"
    return _dump_node(obj, 0) + "\n"


def write_yaml(path: Path, data: Any) -> None:
    """Write `data` to `path` using the canonical AIR YAML layout."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_yaml(data), encoding="utf-8", newline="\n")
