##
# @file     readme_include.py
# @brief    Sphinx extension to include README.md at the top of docs/index.md
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Include the repository README.md at the top of `docs/index.md`."""

# need:: COMP_CORE_0001

from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

from needs_model import CONFIG, REPO_ROOT
from sphinx.application import Sphinx

README_MARKER = "<!-- include-root-readme -->"
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_TOKEN_RE = re.compile(
    r"(?P<code>(`+)(?!`)(?:.+?)(?<!`)\2)"
    r"|(?P<link>(?<!!)\[(?P<label>[^\]]+)\]"
    r"\((?P<target>[^)\s]+)(?P<title>\s+(?:\"[^\"]*\"|'[^']*'))?\))",
    re.DOTALL,
)
_EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "#")


def _is_excluded(rel_posix: str, exclude_patterns: list[str]) -> bool:
    for pat in exclude_patterns:
        clean = pat.strip().rstrip("/")
        if not clean:
            continue
        if fnmatch.fnmatch(rel_posix, clean) or fnmatch.fnmatch(
            rel_posix, f"{clean}/*"
        ):
            return True
    return False


def _split_fenced_chunks(text: str) -> list[tuple[bool, str]]:
    """Split Markdown into `(is_code, chunk)` segments across code fences."""
    chunks: list[tuple[bool, str]] = []
    buf: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in text.splitlines(keepends=True):
        m = _FENCE_RE.match(line)
        if not in_fence:
            if m:
                if buf:
                    chunks.append((False, "".join(buf)))
                    buf = []
                token = m.group(1)
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
                buf.append(line)
            else:
                buf.append(line)
        else:
            buf.append(line)
            if (
                m
                and m.group(1)[0] == fence_char
                and len(m.group(1)) >= fence_len
                and line.strip() == m.group(1)
            ):
                chunks.append((True, "".join(buf)))
                buf = []
                in_fence = False
                fence_char = ""
                fence_len = 0

    if buf:
        chunks.append((in_fence, "".join(buf)))
    return chunks


def rewrite_readme_for_docs(
    text: str,
    repo_root: Path,
    docs_dir: Path,
    exclude_patterns: list[str],
    repo_url: str = "",
) -> str:
    """Rewrite root-relative links in `README.md` for inclusion in `docs/`."""
    repo_resolved = repo_root.resolve()
    docs_resolved = docs_dir.resolve()
    base_url = repo_url.rstrip("/")

    def _replace_token(match: re.Match[str]) -> str:
        if match.group("code") is not None:
            return match.group("code")

        label = match.group("label")
        target = match.group("target")
        title = match.group("title") or ""
        if target.startswith(_EXTERNAL_PREFIXES):
            return match.group(0)

        path_part, _, frag = target.partition("#")
        rel = path_part.removeprefix("./")
        candidate = (repo_resolved / rel).resolve()

        try:
            rel_to_docs = candidate.relative_to(docs_resolved)
        except ValueError:
            rel_to_docs = None

        if (
            rel_to_docs is not None
            and candidate.is_file()
            and candidate.suffix == ".md"
            and not _is_excluded(rel_to_docs.as_posix(), exclude_patterns)
        ):
            posix_rel = rel_to_docs.as_posix()
            if posix_rel == "index.md" and not frag:
                return f"[{label}](#traceability-documentation{title})"
            suffix = f"#{frag}" if frag else ""
            return f"[{label}]({posix_rel}{suffix}{title})"

        if base_url:
            kind = "tree" if candidate.is_dir() else "blob"
            suffix = f"#{frag}" if frag else ""
            return f"[{label}]({base_url}/{kind}/main/{rel}{suffix}{title})"

        clean_label = " ".join(label.split()).strip("`")
        if clean_label in (rel, path_part):
            return f"`{rel}`"
        return f"{label} (`{rel}`)"

    out: list[str] = []
    for is_code, chunk in _split_fenced_chunks(text):
        if is_code:
            out.append(chunk)
        else:
            out.append(_TOKEN_RE.sub(_replace_token, chunk))
    return "".join(out)


def _inject_root_readme(app: Sphinx, docname: str, source: list[str]) -> None:
    """Substitute the marker in `docs/index.md` with rewritten `README.md`."""
    if docname != "index" or README_MARKER not in source[0]:
        return

    readme_path = REPO_ROOT / "README.md"
    if not readme_path.is_file():
        return

    app.env.note_dependency(str(readme_path))
    raw_readme = readme_path.read_text(encoding="utf-8")
    repo_url = str(CONFIG["project"].get("repo_url", ""))
    rewritten = rewrite_readme_for_docs(
        raw_readme,
        repo_root=REPO_ROOT,
        docs_dir=Path(app.srcdir),
        exclude_patterns=list(app.config.exclude_patterns),
        repo_url=repo_url,
    )
    source[0] = source[0].replace(README_MARKER, rewritten.rstrip(), 1)


def setup(app: Sphinx) -> dict[str, Any]:
    """Register root `README.md` inclusion on `docs/index.md`."""
    app.connect("source-read", _inject_root_readme)
    return {
        "version": "1.0.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
