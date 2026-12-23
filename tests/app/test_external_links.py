##
# @file     test_external_links.py
# @brief    Tests for native external links in the AIR HTML application
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Tests for external link generation and the browser link resolver."""

# need:: VER_APP_0011

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "air"))

from generate_app import generate_app
from generate_app import main as generate_app_main

SAMPLE_YAML = ROOT / "assets" / "examples" / "sample-review.yaml"
NODE_AVAILABLE = shutil.which("node") is not None


def _read_link_data(out_dir: Path) -> dict:
    text = (out_dir / "air-link-data.js").read_text(encoding="utf-8")
    match = re.search(
        r"window\.AIR_EXTERNAL_LINKS\s*=\s*(\{.*\});", text, re.DOTALL
    )
    if not match:
        raise AssertionError("air-link-data.js does not set links")
    return json.loads(match.group(1))


def _make_repo(tmp: str) -> tuple[Path, Path]:
    repo = Path(tmp) / "target"
    val_dir = repo / "docs" / "70-validation" / "air"
    val_dir.mkdir(parents=True)
    yaml_path = val_dir / "air-review-v1.0.yaml"
    shutil.copyfile(SAMPLE_YAML, yaml_path)
    return repo, yaml_path


def _run_node(script: str, payload: dict) -> dict:
    node_bin = shutil.which("node")
    if not node_bin:
        raise unittest.SkipTest("node is not installed in PATH")
    proc = subprocess.run(
        [node_bin, "-e", script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node script failed ({proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


class ExternalLinkGeneratorTests(unittest.TestCase):
    """Verify external link maps generated into build/air/."""

    def test_explicit_needs_json_and_sphinx_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            needs = Path(tmp) / "needs.json"
            needs.write_text(
                json.dumps(
                    {
                        "current_version": "1.0",
                        "versions": {
                            "1.0": {
                                "needs": {
                                    "SYS_APP_0001": {
                                        "docname": "20-system/app"
                                    },
                                    "EXT_0001": {
                                        "is_external": True,
                                        "external_url": (
                                            "https://example.com/ext#x"
                                        ),
                                    },
                                    "NODOC_0001": {"type": "concept"},
                                }
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            out_dir = Path(tmp) / "out"
            generate_app(
                yaml_path,
                repo=repo,
                output_dir=out_dir,
                skip_validate=True,
                needs_json=needs,
                sphinx_html_base="../site/html",
            )
            data = _read_link_data(out_dir)
            self.assertEqual(
                data["needs"],
                {
                    "EXT_0001": "https://example.com/ext#x",
                    "SYS_APP_0001": (
                        "../site/html/20-system/app.html#SYS_APP_0001"
                    ),
                },
            )
            self.assertEqual(data["files"], {})
            self.assertEqual(data["symbols"], {})
            self.assertEqual(data["fileSymbols"], {})
            html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertEqual(html.count('src="air-link-data.js"'), 1)
            self.assertEqual(html.count('src="external-links.js"'), 1)
            self.assertNotRegex(html, r'src="https?://')
            self.assertTrue((out_dir / "external-links.js").is_file())

    def test_auto_detects_nested_needs_and_links_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            docs_needs = repo / "build" / "docs" / "needs" / "needs.json"
            docs_needs.parent.mkdir(parents=True)
            docs_needs.write_text(
                json.dumps(
                    {
                        "current_version": "",
                        "versions": {
                            "": {
                                "needs": {
                                    "SYS_APP_0001": {"docname": "20-system/app"}
                                }
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            formal_needs = repo / "build" / "formal" / "needs.json"
            formal_needs.parent.mkdir(parents=True)
            formal_needs.write_text(
                json.dumps(
                    {
                        "current_version": "1.0",
                        "versions": {
                            "1.0": {
                                "needs": {"OTHER_0001": {"docname": "other"}}
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            links = repo / "build" / "docs" / "doxygen" / "links.json"
            links.parent.mkdir(parents=True)
            links.write_text(
                json.dumps(
                    {
                        "files": {
                            "include/sys/ipc.h": {
                                "url": "html/ipc_8h.html",
                                "source": "html/ipc_8h_source.html",
                            }
                        },
                        "symbols": {"CreateChannel": "html/ipc_8h.html#abc"},
                        "file_symbols": {
                            "include/sys/ipc.h::CreateChannel": (
                                "html/ipc_8h.html#abc"
                            )
                        },
                    }
                ),
                encoding="utf-8",
            )
            generate_app(yaml_path, repo=repo, skip_validate=True)
            data = _read_link_data(repo / "build" / "air")
            self.assertEqual(
                data["needs"],
                {
                    "SYS_APP_0001": (
                        "../docs/html/20-system/app.html#SYS_APP_0001"
                    )
                },
            )
            self.assertEqual(
                data["files"]["include/sys/ipc.h"],
                {
                    "url": "../docs/doxygen/html/ipc_8h.html",
                    "source": ("../docs/doxygen/html/ipc_8h_source.html"),
                },
            )
            self.assertEqual(
                data["symbols"]["CreateChannel"],
                "../docs/doxygen/html/ipc_8h.html#abc",
            )
            self.assertEqual(
                data["fileSymbols"]["include/sys/ipc.h::CreateChannel"],
                "../docs/doxygen/html/ipc_8h.html#abc",
            )

    def test_doxygen_tagfile_duplicate_symbols_and_source_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            root = repo.as_posix()
            tagfile = Path(tmp) / "project.tag"
            tagfile.write_text(
                f"""<?xml version='1.0' encoding='UTF-8'?>
<tagfile doxygen_version="1.9.4">
  <compound kind="file">
    <name>ipc.h</name>
    <path>{root}/include/sys/</path>
    <filename>ipc_8h.html</filename>
    <member kind="function">
      <name>CreateChannel</name>
      <anchorfile>ipc_8h.html</anchorfile>
      <anchor>abc</anchor>
    </member>
  </compound>
  <compound kind="file">
    <name>proc.c</name>
    <path>{root}/kernel/core/</path>
    <filename>proc_8c.html</filename>
    <member kind="function">
      <name>proc_spawn_init</name>
      <anchorfile>proc_8c.html</anchorfile>
      <anchor>def</anchor>
    </member>
    <member kind="function">
      <name>main</name>
      <anchorfile>proc_8c.html</anchorfile>
      <anchor>m1</anchor>
    </member>
  </compound>
  <compound kind="file">
    <name>sched.h</name>
    <path>{root}/kernel/include/kernel/</path>
    <filename>sched_8h.html</filename>
    <member kind="function">
      <name>proc_spawn_init</name>
      <anchorfile>sched_8h.html</anchorfile>
      <anchor>def</anchor>
    </member>
  </compound>
  <compound kind="file">
    <name>other.c</name>
    <path>{root}/kernel/core/</path>
    <filename>other_8c.html</filename>
    <member kind="function">
      <name>main</name>
      <anchorfile>other_8c.html</anchorfile>
      <anchor>m2</anchor>
    </member>
  </compound>
  <compound kind="struct">
    <name>ipc_recv_info_t</name>
    <filename>structipc__recv__info__t.html</filename>
  </compound>
</tagfile>
""",
                encoding="utf-8",
            )
            out_dir = Path(tmp) / "out"
            generate_app(
                yaml_path,
                repo=repo,
                output_dir=out_dir,
                skip_validate=True,
                doxygen_tagfile=tagfile,
                doxygen_html_base="../docs/doxygen",
            )
            data = _read_link_data(out_dir)
            self.assertEqual(
                data["files"]["include/sys/ipc.h"],
                {
                    "url": "../docs/doxygen/html/ipc_8h.html",
                    "source": ("../docs/doxygen/html/ipc_8h_source.html"),
                },
            )
            self.assertEqual(
                data["files"]["kernel/core/proc.c"]["source"],
                "../docs/doxygen/html/proc_8c_source.html",
            )
            self.assertEqual(
                data["symbols"]["CreateChannel"],
                "../docs/doxygen/html/ipc_8h.html#abc",
            )
            self.assertEqual(
                data["symbols"]["proc_spawn_init"],
                "../docs/doxygen/html/proc_8c.html#def",
            )
            self.assertEqual(
                data["symbols"]["ipc_recv_info_t"],
                "../docs/doxygen/html/structipc__recv__info__t.html",
            )
            self.assertNotIn("main", data["symbols"])
            self.assertEqual(
                data["fileSymbols"]["kernel/core/proc.c::proc_spawn_init"],
                "../docs/doxygen/html/proc_8c.html#def",
            )
            self.assertEqual(
                data["fileSymbols"][
                    "kernel/include/kernel/sched.h::proc_spawn_init"
                ],
                "../docs/doxygen/html/sched_8h.html#def",
            )

    def test_doxygen_links_json_and_generic_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            links = Path(tmp) / "links.json"
            links.write_text(
                json.dumps(
                    {
                        "files": {
                            "kernel/core/proc.c": {
                                "url": "html/proc_8c.html",
                                "source": "html/proc_8c_source.html",
                            }
                        },
                        "symbols": {"proc_spawn_init": "html/proc_8c.html#def"},
                        "fileSymbols": {
                            "kernel/core/proc.c::proc_spawn_init": (
                                "html/proc_8c.html#def"
                            )
                        },
                    }
                ),
                encoding="utf-8",
            )
            manifest = Path(tmp) / "external-links.json"
            manifest.write_text(
                json.dumps(
                    {
                        "needs": {"SYS_APP_0001": "docs/app.html#SYS_APP_0001"},
                        "files": {"CMakeLists.txt": {"url": "docs/cmake.html"}},
                        "symbols": {"extra_symbol": "docs/extra.html#sym"},
                        "file_symbols": {
                            "kernel/core/proc.c::alt": ("docs/alt.html#alt")
                        },
                        "links": [
                            {
                                "kind": "need",
                                "id": "EXT_0002",
                                "url": "https://example.com/e#2",
                            },
                            {
                                "kind": "file",
                                "path": "README.md",
                                "url": "docs/readme.html",
                                "source": "docs/readme_source.html",
                            },
                            {
                                "kind": "symbol",
                                "symbol": "manifest_symbol",
                                "url": "docs/sym.html",
                            },
                            {
                                "kind": "file_symbol",
                                "path": "kernel/core/proc.c",
                                "symbol": "proc_spawn_init",
                                "url": "docs/override.html#def",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out_dir = Path(tmp) / "out"
            generate_app(
                yaml_path,
                repo=repo,
                output_dir=out_dir,
                skip_validate=True,
                doxygen_links_json=links,
                doxygen_html_base="../docs/doxygen",
                external_links=manifest,
            )
            data = _read_link_data(out_dir)
            self.assertEqual(
                data["files"]["kernel/core/proc.c"],
                {
                    "url": "../docs/doxygen/html/proc_8c.html",
                    "source": ("../docs/doxygen/html/proc_8c_source.html"),
                },
            )
            self.assertEqual(
                data["files"]["CMakeLists.txt"], {"url": "docs/cmake.html"}
            )
            self.assertEqual(
                data["files"]["README.md"],
                {
                    "url": "docs/readme.html",
                    "source": "docs/readme_source.html",
                },
            )
            self.assertEqual(
                data["needs"]["SYS_APP_0001"],
                "docs/app.html#SYS_APP_0001",
            )
            self.assertEqual(
                data["needs"]["EXT_0002"], "https://example.com/e#2"
            )
            self.assertEqual(
                data["symbols"]["extra_symbol"], "docs/extra.html#sym"
            )
            self.assertEqual(
                data["symbols"]["manifest_symbol"], "docs/sym.html"
            )
            self.assertEqual(
                data["fileSymbols"]["kernel/core/proc.c::proc_spawn_init"],
                "docs/override.html#def",
            )
            self.assertEqual(
                data["fileSymbols"]["kernel/core/proc.c::alt"],
                "docs/alt.html#alt",
            )

    def test_missing_maps_and_invalid_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            out_dir = Path(tmp) / "out"
            generate_app(
                yaml_path,
                repo=repo,
                output_dir=out_dir,
                skip_validate=True,
            )
            data = _read_link_data(out_dir)
            self.assertEqual(
                data,
                {
                    "needs": {},
                    "files": {},
                    "symbols": {},
                    "fileSymbols": {},
                },
            )
            missing = Path(tmp) / "missing.json"
            for kwargs in (
                {"needs_json": missing},
                {"doxygen_links_json": missing},
                {"doxygen_tagfile": missing},
                {"external_links": missing},
            ):
                with (
                    self.subTest(kwargs=kwargs),
                    self.assertRaises(FileNotFoundError),
                ):
                    generate_app(
                        yaml_path,
                        repo=repo,
                        output_dir=Path(tmp) / "out2",
                        skip_validate=True,
                        **kwargs,
                    )
            tag = Path(tmp) / "project.tag"
            tag.write_text("<tagfile/>", encoding="utf-8")
            with self.assertRaises(ValueError):
                generate_app(
                    yaml_path,
                    repo=repo,
                    output_dir=Path(tmp) / "out3",
                    skip_validate=True,
                    doxygen_tagfile=tag,
                    doxygen_links_json=missing,
                )
            bad_json = Path(tmp) / "bad.json"
            bad_json.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(ValueError):
                generate_app(
                    yaml_path,
                    repo=repo,
                    output_dir=Path(tmp) / "out4",
                    skip_validate=True,
                    external_links=bad_json,
                )
            bad_kind = Path(tmp) / "bad-kind.json"
            bad_kind.write_text(
                json.dumps([{"kind": "unknown", "url": "x.html"}]),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                generate_app(
                    yaml_path,
                    repo=repo,
                    output_dir=Path(tmp) / "out5",
                    skip_validate=True,
                    external_links=bad_kind,
                )
            bad_tag = Path(tmp) / "bad.tag"
            bad_tag.write_text("<tagfile>", encoding="utf-8")
            with self.assertRaises(ValueError):
                generate_app(
                    yaml_path,
                    repo=repo,
                    output_dir=Path(tmp) / "out6",
                    skip_validate=True,
                    doxygen_tagfile=bad_tag,
                )

    def test_cli_options_and_idempotent_regeneration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, yaml_path = _make_repo(tmp)
            needs = Path(tmp) / "needs.json"
            needs.write_text(
                json.dumps(
                    {
                        "current_version": "",
                        "versions": {
                            "": {
                                "needs": {
                                    "SYS_APP_0001": {"docname": "20-system/app"}
                                }
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            links = Path(tmp) / "links.json"
            links.write_text(
                json.dumps(
                    {
                        "files": {
                            "kernel/core/proc.c": {
                                "url": "html/proc_8c.html",
                                "source": "html/proc_8c_source.html",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps({"needs": {"EXT_0001": "https://example.com/ext"}}),
                encoding="utf-8",
            )
            out_dir = Path(tmp) / "out"
            argv = [
                str(yaml_path),
                "--repo",
                str(repo),
                "--output",
                str(out_dir),
                "--skip-validate",
                "--needs-json",
                str(needs),
                "--sphinx-html-base",
                "../docs/html",
                "--doxygen-links-json",
                str(links),
                "--doxygen-html-base",
                "../docs/doxygen",
                "--external-links",
                str(manifest),
            ]
            with contextlib.redirect_stdout(io.StringIO()):
                rc1 = generate_app_main(argv)
            first_links = (out_dir / "air-link-data.js").read_text(
                encoding="utf-8"
            )
            first_html = (out_dir / "index.html").read_text(encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                rc2 = generate_app_main(argv)
            second_links = (out_dir / "air-link-data.js").read_text(
                encoding="utf-8"
            )
            second_html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            self.assertEqual(first_links, second_links)
            self.assertEqual(first_html, second_html)
            self.assertEqual(second_html.count('src="air-link-data.js"'), 1)
            self.assertEqual(second_html.count('src="external-links.js"'), 1)
            self.assertNotIn("AIR_LINK_SCRIPTS", second_html)
            data = _read_link_data(out_dir)
            self.assertEqual(
                data["needs"]["SYS_APP_0001"],
                "../docs/html/20-system/app.html#SYS_APP_0001",
            )
            self.assertEqual(
                data["needs"]["EXT_0001"], "https://example.com/ext"
            )
            self.assertEqual(
                data["files"]["kernel/core/proc.c"]["source"],
                "../docs/doxygen/html/proc_8c_source.html",
            )

    def test_templates_and_docs_cover_external_links(self) -> None:
        app_dir = ROOT / "assets" / "templates" / "app"
        index_html = (app_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="air-link-data.js"', index_html)
        self.assertIn('src="external-links.js"', index_html)
        self.assertLess(
            index_html.index('src="air-link-data.js"'),
            index_html.index('src="external-links.js"'),
        )
        app_js = (app_dir / "app.js").read_text(encoding="utf-8")
        self.assertIn("AirExternalLinks.processTree", app_js)
        resolver = (app_dir / "external-links.js").read_text(encoding="utf-8")
        for tag in ("A: 1", "PRE: 1", "SVG: 1", "BUTTON: 1", "INPUT: 1"):
            self.assertIn(tag, resolver)
        styles = (app_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".air-ext-link {", styles)

        skill_docs = {
            "SKILL.md": (ROOT / "SKILL.md").read_text(encoding="utf-8"),
            "questionnaire": (
                ROOT / "references" / "questionnaire-design.md"
            ).read_text(encoding="utf-8"),
            "limitations": (
                ROOT / "references" / "known-limitations.md"
            ).read_text(encoding="utf-8"),
        }
        for name, text in skill_docs.items():
            for token in (
                "--needs-json",
                "--sphinx-html-base",
                "--doxygen-tagfile",
                "--doxygen-links-json",
                "--doxygen-html-base",
                "--external-links",
                "air-link-data.js",
                "external-links.js",
            ):
                self.assertIn(token, text, f"{name} missing {token}")
        for name in ("questionnaire", "limitations"):
            text = skill_docs[name]
            for token in ("file://", "<pre>", "<svg>", "form controls"):
                self.assertIn(token, text, f"{name} missing {token}")
        self.assertIn("file_symbols", skill_docs["questionnaire"])
        self.assertIn("fileSymbols", skill_docs["questionnaire"])


RESOLVER_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const resolverJs = fs.readFileSync(
  "./assets/templates/app/external-links.js", "utf8"
);
const input = JSON.parse(fs.readFileSync(0, "utf8"));

function makeText(value) {
  return {
    nodeType: 3,
    nodeValue: String(value),
    parentNode: null,
    parentElement: null,
  };
}

function makeElement(tag, attrs) {
  const el = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    attrs: Object.assign({}, attrs || {}),
    childNodes: [],
    parentNode: null,
    parentElement: null,
    className: (attrs && attrs.class) || "",
    hidden: false,
    target: "",
    rel: "",
    href: (attrs && attrs.href) || "",
    get textContent() {
      return this.childNodes
        .map((c) => (c.nodeType === 3 ? c.nodeValue : c.textContent))
        .join("");
    },
    set textContent(v) {
      this.childNodes = [];
      const t = makeText(v);
      t.parentNode = this;
      t.parentElement = this;
      this.childNodes.push(t);
    },
    setAttribute(k, v) {
      this.attrs[k] = String(v);
      if (k === "class") {
        this.className = String(v);
      }
    },
    getAttribute(k) {
      return this.attrs[k];
    },
    appendChild(child) {
      if (child.nodeType === 11) {
        for (const c of child.childNodes.slice()) {
          this.appendChild(c);
        }
        child.childNodes = [];
        return child;
      }
      child.parentNode = this;
      child.parentElement = this;
      this.childNodes.push(child);
      return child;
    },
    replaceChild(newChild, oldChild) {
      const idx = this.childNodes.indexOf(oldChild);
      if (idx < 0) {
        return oldChild;
      }
      this.childNodes.splice(idx, 1);
      oldChild.parentNode = null;
      oldChild.parentElement = null;
      if (newChild.nodeType === 11) {
        const items = newChild.childNodes.slice();
        newChild.childNodes = [];
        for (let i = 0; i < items.length; i++) {
          const c = items[i];
          c.parentNode = this;
          c.parentElement = this;
          this.childNodes.splice(idx + i, 0, c);
        }
      } else {
        newChild.parentNode = this;
        newChild.parentElement = this;
        this.childNodes.splice(idx, 0, newChild);
      }
      return oldChild;
    },
    querySelector(sel) {
      const want = String(sel).toUpperCase();
      function walk(node) {
        for (const c of node.childNodes || []) {
          if (c.nodeType === 1) {
            if (c.tagName === want) {
              return c;
            }
            const found = walk(c);
            if (found) {
              return found;
            }
          }
        }
        return null;
      }
      return walk(this);
    },
  };
  el.classList = {
    contains(name) {
      return String(el.className || "").split(/\s+/).includes(name);
    },
  };
  return el;
}

function makeFragment() {
  return {
    nodeType: 11,
    childNodes: [],
    appendChild(child) {
      child.parentNode = null;
      child.parentElement = null;
      this.childNodes.push(child);
      return child;
    },
  };
}

function makeTree(tag, attrs, children) {
  const el = makeElement(tag, attrs);
  for (const child of children || []) {
    if (typeof child === "string") {
      el.appendChild(makeText(child));
    } else if (child) {
      el.appendChild(child);
    }
  }
  return el;
}

const skipA = makeTree("a", { href: "#existing" }, ["SYS_APP_0001"]);
const skipPre = makeTree("pre", {}, ["kernel/core/proc.c:12-20"]);
const skipSvg = makeTree("svg", {}, [
  makeTree("text", {}, ["SYS_APP_0001"]),
]);
const skipButton = makeTree("button", {}, ["SYS_APP_0001"]);
const skipTextarea = makeTree("textarea", {}, ["SYS_APP_0001"]);
const skipSelect = makeTree("select", {}, [
  makeTree("option", {}, ["SYS_APP_0001"]),
]);
const skipLabel = makeTree("label", {}, ["SYS_APP_0001"]);
const skipInput = makeTree("input", { value: "SYS_APP_0001" }, []);

const main = makeTree("main", { id: "main-content" }, [
  makeTree("div", {}, [
    "Need SYS_APP_0001 and EXT_0001 at ",
    "kernel/core/proc.c:12-20.",
  ]),
  makeTree("div", { class: "evidence-item" }, [
    makeTree("code", {}, ["kernel/core/proc.c:12-20"]),
    " ",
    makeTree("span", { class: "pill" }, ["proc_spawn_init"]),
    " ",
    makeTree("div", {}, [
      "Summary references kernel/core/proc.c and CreateChannel.",
    ]),
  ]),
  makeTree("div", { class: "inline-list" }, [
    makeTree("span", { class: "pill" }, ["include/sys/ipc.h"]),
    " ",
    makeTree("span", { class: "pill" }, ["CMakeLists.txt"]),
  ]),
  "Plain proc_spawn_init is ambiguous and stays text.",
  skipA,
  skipPre,
  skipSvg,
  skipButton,
  skipTextarea,
  skipSelect,
  skipLabel,
  skipInput,
]);

const modal = makeTree("div", { id: "modal-body" }, [
  makeTree("div", {}, ["Modal SYS_APP_0001"]),
]);

const root = makeElement("html", {});
root.appendChild(main);
root.appendChild(modal);
const elements = { "main-content": main, "modal-body": modal };
const doc = {
  readyState: "complete",
  documentElement: root,
  getElementById(id) {
    return elements[id] || null;
  },
  createElement(tag) {
    return makeElement(tag, {});
  },
  createTextNode(v) {
    return makeText(v);
  },
  createDocumentFragment() {
    return makeFragment();
  },
  addEventListener() {},
};
const ctx = {
  window: null,
  document: doc,
  AIR_EXTERNAL_LINKS: input.links,
  console,
  Object,
  Array,
  String,
  Number,
  Boolean,
  Math,
  RegExp,
  JSON,
  Date,
  setTimeout() {
    return 1;
  },
  clearTimeout() {},
  addEventListener() {},
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.runInNewContext(resolverJs, ctx);
ctx.AirExternalLinks.processTree(main);
ctx.AirExternalLinks.processTree(main);

function collectLinks(node, out) {
  for (const c of node.childNodes || []) {
    if (c.nodeType === 1) {
      if (
        c.tagName === "A" &&
        c.attrs["data-air-link"] === "1"
      ) {
        out.push({
          href: c.href,
          text: c.textContent,
          className: c.className,
          target: c.target,
          rel: c.rel,
        });
      }
      collectLinks(c, out);
    }
  }
  return out;
}

const anchors = collectLinks(main, []);
const modalAnchors = collectLinks(modal, []);
const skipNodes = [
  skipA,
  skipPre,
  skipSvg,
  skipButton,
  skipTextarea,
  skipSelect,
  skipLabel,
  skipInput,
];
const skipLinks = [];
for (const node of skipNodes) {
  collectLinks(node, skipLinks);
}
console.log(
  JSON.stringify({
    anchors,
    modalAnchors,
    skipCount: skipLinks.length,
    existingAnchorHref: skipA.href,
    mainText: main.textContent,
    modalText: modal.textContent,
  })
);
"""


class ExternalLinkResolverTests(unittest.TestCase):
    """Verify the browser resolver links text and skips protected contexts."""

    def _links(self) -> dict:
        return {
            "needs": {
                "SYS_APP_0001": (
                    "../docs/html/20-system/app.html#SYS_APP_0001"
                ),
                "EXT_0001": "https://example.com/ext#x",
            },
            "files": {
                "kernel/core/proc.c": {
                    "url": "../docs/doxygen/html/proc_8c.html",
                    "source": ("../docs/doxygen/html/proc_8c_source.html"),
                },
                "include/sys/ipc.h": {
                    "url": "../docs/doxygen/html/ipc_8h.html",
                    "source": ("../docs/doxygen/html/ipc_8h_source.html"),
                },
                "CMakeLists.txt": {
                    "url": "../docs/doxygen/html/CMakeLists_8txt.html"
                },
            },
            "symbols": {
                "CreateChannel": "../docs/doxygen/html/ipc_8h.html#abc"
            },
            "fileSymbols": {
                "kernel/core/proc.c::proc_spawn_init": (
                    "../docs/doxygen/html/proc_8c.html#def"
                )
            },
        }

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_links_needs_paths_lines_symbols_and_skips(self) -> None:
        res = _run_node(RESOLVER_HARNESS, {"links": self._links()})
        anchors = res["anchors"]
        by_text: dict[str, list[dict]] = {}
        for anchor in anchors:
            by_text.setdefault(anchor["text"], []).append(anchor)

        self.assertEqual(len(anchors), 9)
        self.assertEqual(
            by_text["SYS_APP_0001"][0]["href"],
            "../docs/html/20-system/app.html#SYS_APP_0001",
        )
        self.assertEqual(
            by_text["EXT_0001"][0]["href"],
            "https://example.com/ext#x",
        )
        line_anchors = by_text["kernel/core/proc.c:12-20"]
        self.assertEqual(len(line_anchors), 2)
        for anchor in line_anchors:
            self.assertEqual(
                anchor["href"],
                "../docs/doxygen/html/proc_8c_source.html#l00012",
            )
            self.assertTrue(anchor["href"].startswith("../"))
            self.assertEqual(anchor["target"], "_blank")
            self.assertEqual(anchor["rel"], "noopener")
            self.assertEqual(anchor["className"], "air-ext-link")
        file_anchors = by_text["kernel/core/proc.c"]
        self.assertEqual(len(file_anchors), 1)
        self.assertEqual(
            file_anchors[0]["href"],
            "../docs/doxygen/html/proc_8c.html",
        )
        self.assertEqual(
            by_text["proc_spawn_init"][0]["href"],
            "../docs/doxygen/html/proc_8c.html#def",
        )
        self.assertEqual(
            by_text["CreateChannel"][0]["href"],
            "../docs/doxygen/html/ipc_8h.html#abc",
        )
        self.assertEqual(
            by_text["include/sys/ipc.h"][0]["href"],
            "../docs/doxygen/html/ipc_8h.html",
        )
        self.assertEqual(
            by_text["CMakeLists.txt"][0]["href"],
            "../docs/doxygen/html/CMakeLists_8txt.html",
        )
        self.assertEqual(len(by_text["proc_spawn_init"]), 1)
        self.assertEqual(res["skipCount"], 0)
        self.assertEqual(res["existingAnchorHref"], "#existing")
        self.assertEqual(len(res["modalAnchors"]), 1)
        self.assertEqual(
            res["modalAnchors"][0]["href"],
            "../docs/html/20-system/app.html#SYS_APP_0001",
        )
        self.assertIn(
            "Plain proc_spawn_init is ambiguous and stays text.",
            res["mainText"],
        )
        self.assertEqual(len(by_text["SYS_APP_0001"]), 1)
        self.assertIn(
            "kernel/core/proc.c:12-20",
            res["mainText"],
        )

    @unittest.skipUnless(NODE_AVAILABLE, "Node.js not available")
    def test_missing_link_maps_leave_text_unchanged(self) -> None:
        res = _run_node(RESOLVER_HARNESS, {"links": {}})
        self.assertEqual(res["anchors"], [])
        self.assertEqual(res["modalAnchors"], [])
        self.assertEqual(res["skipCount"], 0)
        self.assertIn("Need SYS_APP_0001 and EXT_0001", res["mainText"])
        self.assertIn("kernel/core/proc.c:12-20", res["mainText"])


if __name__ == "__main__":
    unittest.main()
