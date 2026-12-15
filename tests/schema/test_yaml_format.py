##
# @file     test_yaml_format.py
# @brief    Verify Python CLI and yaml-codec.js canonical YAML parity and diffs
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Automated parity and exclusion tests for canonical AIR YAML output."""

# need:: VER_SCHEMA_0004

from __future__ import annotations

import copy
import datetime
import difflib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "tools" / "air") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools" / "air"))
if str(REPO_ROOT / "config" / "sphinx") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "config" / "sphinx"))

from needs_model import load_config
from validate_review import compute_content_sha256, validate_review_data
from yaml_format import dump_yaml, write_yaml

SAMPLE_PATH = REPO_ROOT / "assets" / "examples" / "sample-review.yaml"
STARTER_PATH = REPO_ROOT / "assets" / "templates" / "questionnaire-starter.yaml"
LIFECYCLE_DIR = REPO_ROOT / "assets" / "examples" / "lifecycle"
YAML_CODEC_JS = REPO_ROOT / "assets" / "templates" / "app" / "yaml-codec.js"
STATE_JS = REPO_ROOT / "assets" / "templates" / "app" / "state.js"


def _run_node(script: str, payload: dict[str, Any]) -> dict[str, Any]:
    proc = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node.js helper failed (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def _js_dump_and_parse(data: Any) -> tuple[str, Any]:
    res = _run_node(
        """
        const fs = require("fs");
        const AirYaml = require("./assets/templates/app/yaml-codec.js");
        const input = JSON.parse(fs.readFileSync(0, "utf8"));
        const dumped = AirYaml.dump(input.data);
        const reparsed = AirYaml.parse(dumped);
        console.log(JSON.stringify({ dumped, reparsed }));
        """,
        {"data": data},
    )
    return res["dumped"], res["reparsed"]


def _js_dump_from_yaml(yaml_text: str) -> str:
    res = _run_node(
        """
        const fs = require("fs");
        const AirYaml = require("./assets/templates/app/yaml-codec.js");
        const input = JSON.parse(fs.readFileSync(0, "utf8"));
        const parsed = AirYaml.parse(input.yamlText);
        console.log(JSON.stringify({ dumped: AirYaml.dump(parsed) }));
        """,
        {"yamlText": yaml_text},
    )
    return res["dumped"]


def _run_py_cli(
    script_rel: str, args: list[str]
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / script_rel), *args],
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        check=False,
    )


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    )


class YamlFormatParityTests(unittest.TestCase):
    """Verify byte-for-byte YAML parity across Python CLI tools and JS app."""

    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("node") is None:
            raise unittest.SkipTest("Node.js is required for JS parity tests.")

    def test_parity_across_all_repository_air_yaml_files(self) -> None:
        yaml_files = [
            SAMPLE_PATH,
            STARTER_PATH,
            *sorted(LIFECYCLE_DIR.glob("*.yaml")),
        ]
        self.assertGreaterEqual(len(yaml_files), 10)
        for path in yaml_files:
            with self.subTest(file=path.name):
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                py_text = dump_yaml(data)
                js_text, js_reparsed = _js_dump_and_parse(data)
                self.assertEqual(py_text, js_text)
                py_reparsed = yaml.safe_load(py_text)
                self.assertEqual(py_reparsed, data)
                self.assertEqual(js_reparsed, data)
                self.assertEqual(dump_yaml(py_reparsed), py_text)
                if (
                    isinstance(data, dict)
                    and "schema_version" in data
                    and "review" in data
                ):
                    self.assertEqual(validate_review_data(py_reparsed), [])
                    self.assertEqual(
                        compute_content_sha256(py_reparsed),
                        compute_content_sha256(data),
                    )

    def test_parity_edge_cases_keys_scalars_blocks_and_long_lines(self) -> None:
        long_line = (
            "This single-line AIR review description intentionally exceeds "
            "eighty columns by a wide margin so neither Python CLI tools nor "
            "yaml-codec.js wrap or reflow it across lines."
        )
        self.assertGreater(len(long_line), 120)

        json_safe_payload: dict[str, Any] = {
            "true": "keyword-true",
            "false": "keyword-false",
            "null": "keyword-null",
            "yes": "keyword-yes",
            "no": "keyword-no",
            "on": "keyword-on",
            "off": "keyword-off",
            "y": "keyword-y",
            "n": "keyword-n",
            "YES": "keyword-upper",
            "10": "index-10",
            "2": "index-2",
            "0": "index-0",
            "4294967295": "non-index-max-uint32",
            "123": "numeric-key",
            "a:b": "colon-key",
            "with space": "space-key",
            "simple_key-1": "unquoted-key",
            "primitives": {
                "nil": None,
                "t": True,
                "f": False,
                "zero": 0,
                "int_val": 42,
                "neg_int": -7,
                "float_val": 1.5,
                "neg_float": -3.14,
                "small_fixed_e5": 1e-5,
                "small_fixed_e6": 1e-6,
                "small_sci_e7": 1e-7,
                "small_sci_neg": -1.23e-7,
                "large_fixed_e20": 1e20,
                "large_sci_e21": 1e21,
                "large_sci_frac": 1.23e21,
                "empty_str": "",
                "unicode": "café — 🚀",
                "long_line": long_line,
            },
            "escapes": {
                "ctrl_all": "".join(chr(c) for c in range(0x20)),
                "del_and_breaks": "\x7f\x85\u2028\u2029",
                "quotes_slash": 'a "b" \\ c / d',
                "crlf": "line1\r\nline2",
            },
            "blocks": {
                "strip": "line1\nline2",
                "clip": "line1\nline2\n",
                "keep2": "line1\nline2\n\n",
                "keep3": "line1\nline2\n\n\n",
                "indent_strip": "  lead\nline2",
                "indent_clip": "  lead\nline2\n",
                "indent_keep": "  lead\nline2\n\n",
                "leading_blank_indent": "\n  lead\nline2",
                "leading_blank_plain": "\n\nhello",
                "leading_tab": "\tindented\nline2",
                "ws_only_line": "  if (ok) {\n    \n  }",
                "trailing_space_line": "line1 \nline2",
                "nl_only": "\n",
                "nl_two": "\n\n",
            },
            "containers": {
                "empty_dict": {},
                "empty_list": [],
                "nested_lists": [["a", "b"], []],
                "list_of_maps": [
                    {},
                    {"first_list": ["x", "y"], "k": 1},
                    {"first_dict": {"nested": True}, "k": 2},
                    {"first_empty_list": [], "first_empty_dict": {}},
                    {"first_block": "  a\nb", "after": "ok"},
                    {"first_str": "plain", "second": None},
                ],
                "list_of_blocks": ["line1\nline2", "  lead\nline2"],
            },
        }

        py_text = dump_yaml(json_safe_payload)
        js_text, js_reparsed = _js_dump_and_parse(json_safe_payload)
        self.assertEqual(py_text, js_text)
        self.assertIn(f'long_line: "{long_line}"', py_text)
        self.assertEqual(yaml.safe_load(py_text), json_safe_payload)
        self.assertEqual(js_reparsed, json_safe_payload)

        # Verify Python-specific numeric and date normalization matches JS.
        py_special = dump_yaml(
            {
                "neg_zero": -0.0,
                "whole_float": 1.0,
                "nan": float("nan"),
                "pos_inf": float("inf"),
                "neg_inf": float("-inf"),
                "dt": datetime.datetime(
                    2026, 12, 15, 8, 30, 0, tzinfo=datetime.UTC
                ),
                "d": datetime.date(2026, 12, 15),
            }
        )
        js_special_expected = _run_node(
            """
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const dumped = AirYaml.dump({
              neg_zero: -0,
              whole_float: 1.0,
              nan: Number.NaN,
              pos_inf: Number.POSITIVE_INFINITY,
              neg_inf: Number.NEGATIVE_INFINITY,
              dt: "2026-12-15T08:30:00Z",
              d: "2026-12-15",
            });
            console.log(JSON.stringify({ dumped }));
            """,
            {},
        )["dumped"]
        self.assertEqual(py_special, js_special_expected)
        self.assertEqual(dump_yaml(None), "null\n")
        self.assertEqual(dump_yaml([]), "[]\n")
        self.assertEqual(dump_yaml({}), "{}\n")

    def test_all_python_cli_tools_match_yaml_codec_js_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1_src = LIFECYCLE_DIR / "v1.0-initial.yaml"
            v1_data = yaml.safe_load(v1_src.read_text(encoding="utf-8"))

            # 1. merge_reviews.py
            alice = copy.deepcopy(v1_data)
            bob = copy.deepcopy(v1_data)
            alice["decisions"][0]["human_decision"]["comments"].append(
                {
                    "id": "CMT-ALICE-001",
                    "author": {
                        "name": "Alice Owner",
                        "email": "alice@example.com",
                    },
                    "created_at": "2026-12-15T08:00:00Z",
                    "text": (
                        "Long reviewer comment from Alice that exceeds eighty "
                        "columns to prove merge_reviews.py writes canonical "
                        "YAML without line wrapping."
                    ),
                }
            )
            bob["decisions"][0]["human_decision"]["comments"].append(
                {
                    "id": "CMT-BOB-001",
                    "author": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "created_at": "2026-12-15T08:05:00Z",
                    "text": "Agree with Alice.",
                }
            )
            alice_p = root / "alice.yaml"
            bob_p = root / "bob.yaml"
            merged_p = root / "merged.yaml"
            write_yaml(alice_p, alice)
            write_yaml(bob_p, bob)
            proc = _run_py_cli(
                "tools/air/merge_reviews.py",
                [str(alice_p), str(bob_p), "-o", str(merged_p)],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            merged_txt = merged_p.read_text(encoding="utf-8")
            self.assertEqual(merged_txt, _js_dump_from_yaml(merged_txt))

            # 2. evolve_review.py freeze
            frozen_in = root / "for-freeze.yaml"
            shutil.copyfile(SAMPLE_PATH, frozen_in)
            frozen_out = root / "air-review-v1.0-frozen.yaml"
            manifest_out = root / "air-review-v1.0-handover-manifest.yaml"
            proc = _run_py_cli(
                "tools/air/evolve_review.py",
                [
                    "freeze",
                    str(frozen_in),
                    "-o",
                    str(frozen_out),
                    "--manifest",
                    str(manifest_out),
                    "--timestamp",
                    "2026-12-15T09:00:00Z",
                ],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for out_file in (frozen_out, manifest_out):
                txt = out_file.read_text(encoding="utf-8")
                self.assertEqual(txt, _js_dump_from_yaml(txt))

            # 3. evolve_review.py handover
            ho_dir = root / "handover-pkg"
            proc = _run_py_cli(
                "tools/air/evolve_review.py",
                ["handover", str(frozen_out), "-o", str(ho_dir)],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for out_file in (
                ho_dir / "air-review-v1.0-frozen.yaml",
                ho_dir / "air-review-v1.0-handover-manifest.yaml",
            ):
                txt = out_file.read_text(encoding="utf-8")
                self.assertEqual(txt, _js_dump_from_yaml(txt))

            # 4. evolve_review.py regenerate
            v11_out = root / "air-review-v1.1.yaml"
            proc = _run_py_cli(
                "tools/air/evolve_review.py",
                [
                    "regenerate",
                    str(LIFECYCLE_DIR / "v1.0-frozen.yaml"),
                    str(LIFECYCLE_DIR / "v1.0-to-v1.1-patch.yaml"),
                    "-o",
                    str(v11_out),
                    "--timestamp",
                    "2026-12-15T09:30:00Z",
                ],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            v11_txt = v11_out.read_text(encoding="utf-8")
            self.assertEqual(v11_txt, _js_dump_from_yaml(v11_txt))

            # 5. evolve_review.py diff
            proc = _run_py_cli(
                "tools/air/evolve_review.py",
                [
                    "diff",
                    str(LIFECYCLE_DIR / "v1.0-frozen.yaml"),
                    str(v11_out),
                ],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, _js_dump_from_yaml(proc.stdout))

            # 6. handover_review.py approve and verify
            approved_out = root / "air-review-v1.1-approved.yaml"
            proc = _run_py_cli(
                "tools/air/handover_review.py",
                [
                    "approve",
                    str(LIFECYCLE_DIR / "v1.1-approved.yaml"),
                    "-o",
                    str(approved_out),
                    "--reviewer-name",
                    "Alice Owner",
                    "--reviewer-email",
                    "alice@example.com",
                    "--commit-ref",
                    "abcdef1234567890",
                    "--timestamp",
                    "2026-12-15T10:00:00Z",
                ],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            app_txt = approved_out.read_text(encoding="utf-8")
            self.assertEqual(app_txt, _js_dump_from_yaml(app_txt))

            verified_out = root / "air-review-v1.1-verified.yaml"
            proc = _run_py_cli(
                "tools/air/handover_review.py",
                [
                    "verify",
                    str(approved_out),
                    "--baseline",
                    str(approved_out),
                    "--records",
                    str(LIFECYCLE_DIR / "v1.1-conformance-records.yaml"),
                    "-o",
                    str(verified_out),
                    "--timestamp",
                    "2026-12-15T10:30:00Z",
                ],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            ver_txt = verified_out.read_text(encoding="utf-8")
            self.assertEqual(ver_txt, _js_dump_from_yaml(ver_txt))

            # 7. verify_approvals.py fix (rewrites stale approval YAML)
            git_repo = root / "target-repo"
            git_repo.mkdir()
            _git(git_repo, "init")
            _git(git_repo, "config", "user.name", "Alice Owner")
            _git(git_repo, "config", "user.email", "alice@example.com")
            air_dir = git_repo / "docs" / "70-validation" / "air"
            air_dir.mkdir(parents=True)
            src_file = git_repo / "src" / "main.py"
            src_file.parent.mkdir(parents=True)
            src_file.write_text("def run():\n    return 1\n", encoding="utf-8")

            doc = yaml.safe_load(approved_out.read_text(encoding="utf-8"))
            doc["decisions"][0]["evidence"] = [
                {
                    "path": "src/main.py",
                    "lines": "1-2",
                    "symbol": "run",
                    "kind": "source",
                    "summary": "Entry point.",
                    "content_sha256": "0" * 64,
                }
            ]
            doc["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(doc)
            )
            tracked_yaml = air_dir / "air-review-v1.1.yaml"
            before_txt = yaml.safe_dump(doc, sort_keys=False)
            tracked_yaml.write_text(before_txt, encoding="utf-8")
            _git(git_repo, "add", ".")
            _git(git_repo, "commit", "--no-gpg-sign", "-m", "initial")

            proc = _run_py_cli(
                "tools/air/verify_approvals.py",
                ["fix", "--repo", str(git_repo)],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("UPDATED:", proc.stdout)
            self.assertIn("INVALIDATED: 1", proc.stdout)
            fixed_bytes = tracked_yaml.read_bytes()
            self.assertNotIn(b"\r\n", fixed_bytes)
            fixed_txt = fixed_bytes.decode("utf-8")
            self.assertNotEqual(fixed_txt, before_txt)
            self.assertEqual(fixed_txt, _js_dump_from_yaml(fixed_txt))

    def test_human_edit_diff_shows_only_decision_comment_and_approval_changes(
        self,
    ) -> None:
        base_data = yaml.safe_load(
            (LIFECYCLE_DIR / "v1.0-initial.yaml").read_text(encoding="utf-8")
        )
        base_data["project"]["summary"] = (
            "Very long summary exceeding eighty columns across the single "
            "canonical YAML line so any re-wrapping or quoting mismatch would "
            "pollute standard unified diffs immediately."
        )
        py_canonical = dump_yaml(base_data)

        # Simulate a human reviewing TECH-001 in the browser app via AirState.
        res = _run_node(
            """
            const fs = require("fs");
            const AirYaml = require("./assets/templates/app/yaml-codec.js");
            const AirState = require("./assets/templates/app/state.js");
            const input = JSON.parse(fs.readFileSync(0, "utf8"));
            const model = AirYaml.parse(input.pyCanonical);
            const alice = { name: "Alice Owner", email: "alice@example.com" };
            const ts = "2026-12-15T11:00:00Z";
            AirState.updateDecision(
              model,
              "TECH-001",
              { disposition: "accept_existing", approve: true },
              alice,
              ts
            );
            AirState.addDecisionComment(
              model,
              "TECH-001",
              "CMake setup is clean and meets our build requirements.",
              [],
              alice,
              ts
            );
            const jsExported = AirState.exportYaml(model);
            console.log(JSON.stringify({ jsExported }));
            """,
            {"pyCanonical": py_canonical},
        )
        js_exported = res["jsExported"]
        self.assertEqual(validate_review_data(yaml.safe_load(js_exported)), [])
        diff_lines = list(
            difflib.unified_diff(
                py_canonical.splitlines(),
                js_exported.splitlines(),
                fromfile="cli.yaml",
                tofile="app.yaml",
                n=0,
            )
        )
        changed = [
            ln
            for ln in diff_lines
            if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))
        ]
        self.assertGreater(len(changed), 0)
        # Ensure untouched sections (project summary, diagrams, other decisions)
        # have zero formatting diff noise.
        joined_diff = "\n".join(changed)
        self.assertNotIn("Very long summary", joined_diff)
        self.assertNotIn("DIAG-SYS-001", joined_diff)
        self.assertNotIn("ARCH-001", joined_diff)
        self.assertIn('+      disposition: "accept_existing"', changed)
        self.assertIn('+        - id: "CMT-TECH-001-1"', changed)
        self.assertIn('+          status: "approved"', changed)
        self.assertIn('+      approval_status: "approved"', changed)
        # Verify every changed line is strictly within review.updated_at or
        # TECH-001 human_decision/lifecycle fields.
        allowed_prefixes = (
            "  updated_at:",
            "      disposition:",
            "      selected_option_id:",
            "      approvals:",
            "      comments:",
            "        - id:",
            "          reviewer:",
            "          author:",
            "            name:",
            "            email:",
            "          status:",
            "          disposition:",
            "          selected_option_id:",
            "          custom_solution:",
            "          decided_at:",
            "          approved_in_version:",
            "          created_at:",
            "          text:",
            "      review_status:",
            "      approval_status:",
            "      approved_in_version:",
        )
        for line in changed:
            body = line[1:]
            self.assertTrue(
                any(body.startswith(p) for p in allowed_prefixes),
                f"Unexpected diff line outside decision/comment/approval: "
                f"{line!r}",
            )

    def test_air_yaml_excluded_from_line_length_and_prose_packing_checks(
        self,
    ) -> None:
        ec_text = (REPO_ROOT / ".editorconfig").read_text(encoding="utf-8")
        self.assertIn("[*.{yaml,yml,json}]", ec_text)
        self.assertIn("[docs/70-validation/air/**.{yaml,yml}]", ec_text)
        self.assertIn("max_line_length = off", ec_text)

        cfg = load_config(REPO_ROOT)
        excludes = cfg["model"]["code_tag_exclude"]
        self.assertIn("docs/70-validation/air", excludes)
        self.assertIn("assets/examples", excludes)
        self.assertIn("assets/templates/questionnaire-starter.yaml", excludes)

        for rel in (
            "SKILL.md",
            "references/workflows.md",
            "references/known-limitations.md",
        ):
            doc_text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("yaml_format.py", doc_text, rel)
            self.assertIn("yaml-codec.js", doc_text, rel)
            self.assertIn("max_line_length = off", doc_text, rel)
            self.assertIn("code_tag_exclude", doc_text, rel)

        # When docs-traceability-setup check_text.py is installed locally,
        # confirm it skips an AIR review YAML with >80-column lines and unpacked
        # comments under docs/70-validation/air/.
        check_text_script: Path | None = None
        for base in (
            Path.home() / ".agents" / "skills",
            Path.home() / ".gemini" / "skills",
        ):
            cand = (
                base / "docs-traceability-setup" / "scripts" / "check_text.py"
            )
            if cand.is_file():
                check_text_script = cand
                break

        if check_text_script is not None:
            long_yaml_body = "# short comment\n# unpacked next line\n" + (
                dump_yaml(
                    {
                        "long_value": (
                            "A single-line canonical AIR YAML scalar well "
                            "over eighty columns long that check_text.py "
                            "must never flag or wrap."
                        )
                    }
                )
            )
            with tempfile.TemporaryDirectory() as tmp:
                tmp_root = Path(tmp)
                shutil.copyfile(
                    REPO_ROOT / ".editorconfig", tmp_root / ".editorconfig"
                )
                shutil.copyfile(
                    REPO_ROOT / ".docs-traceability-setup.yml",
                    tmp_root / ".docs-traceability-setup.yml",
                )
                air_yaml = (
                    tmp_root
                    / "docs"
                    / "70-validation"
                    / "air"
                    / "air-review-v1.0.yaml"
                )
                air_yaml.parent.mkdir(parents=True)
                air_yaml.write_text(long_yaml_body, encoding="utf-8")
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(check_text_script),
                        "--root",
                        str(tmp_root),
                        "docs/70-validation/air/air-review-v1.0.yaml",
                    ],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(
                    proc.returncode, 0, f"{proc.stdout}\n{proc.stderr}"
                )
                self.assertEqual(proc.stdout.strip(), "")

            # Falsifiable target check: use ONLY the documented AIR stanza
            # without a global [*.{yaml,yml,json}] override, proving the AIR
            # file passes while an unexcluded YAML file fails line-length check.
            with tempfile.TemporaryDirectory() as tmp:
                tmp_root = Path(tmp)
                (tmp_root / ".editorconfig").write_text(
                    "root = true\n\n"
                    "[*]\n"
                    "charset = utf-8\n"
                    "end_of_line = lf\n"
                    "max_line_length = 80\n\n"
                    "[docs/70-validation/air/**.{yaml,yml}]\n"
                    "indent_size = 2\n"
                    "max_line_length = off\n",
                    encoding="utf-8",
                )
                shutil.copyfile(
                    REPO_ROOT / ".docs-traceability-setup.yml",
                    tmp_root / ".docs-traceability-setup.yml",
                )
                air_yaml = (
                    tmp_root
                    / "docs"
                    / "70-validation"
                    / "air"
                    / "air-review-v1.0.yaml"
                )
                air_yaml.parent.mkdir(parents=True)
                air_yaml.write_text(long_yaml_body, encoding="utf-8")
                other_yaml = tmp_root / "other" / "unexcluded.yaml"
                other_yaml.parent.mkdir(parents=True)
                other_yaml.write_text(long_yaml_body, encoding="utf-8")

                proc_air = subprocess.run(
                    [
                        sys.executable,
                        str(check_text_script),
                        "--root",
                        str(tmp_root),
                        "docs/70-validation/air/air-review-v1.0.yaml",
                    ],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(
                    proc_air.returncode,
                    0,
                    f"{proc_air.stdout}\n{proc_air.stderr}",
                )
                self.assertEqual(proc_air.stdout.strip(), "")

                proc_other = subprocess.run(
                    [
                        sys.executable,
                        str(check_text_script),
                        "--root",
                        str(tmp_root),
                        "other/unexcluded.yaml",
                    ],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(proc_other.returncode, 1)
                self.assertIn("other/unexcluded.yaml", proc_other.stdout)


if __name__ == "__main__":
    unittest.main()
