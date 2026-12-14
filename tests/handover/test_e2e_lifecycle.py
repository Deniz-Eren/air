##
# @file     test_e2e_lifecycle.py
# @brief    Automated end-to-end AIR lifecycle test (Phases 1 through 8)
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""End-to-end automated lifecycle tests across all eight AIR phases."""

# need:: VER_HANDOVER_0002

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools" / "air"))

from code_fingerprint import compute_review_body_sha256
from evolve_review import (
    export_handover_package,
    freeze_review_document,
    regenerate_review_document,
)
from generate_app import generate_app
from handover_review import (
    approve_review_document,
    build_final_report,
    check_handover_readiness,
    render_conformance_markdown,
    render_final_report_markdown,
    run_handover_preflight,
    verify_implementation_conformance,
)
from install_target_hooks import install_hooks
from merge_reviews import merge_review_documents
from validate_review import compute_content_sha256, validate_review_data
from verify_approvals import main as verify_approvals_main


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _create_sample_target_repo(tmp_dir: Path) -> tuple[Path, str]:
    """Build a realistic target Git repo with source, docs, tests, and skill."""
    repo = tmp_dir / "sample-service"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Alice Owner")
    _git(repo, "config", "user.email", "alice@example.com")

    if shutil.which("ssh-keygen"):
        alice_key = tmp_dir / "alice_ed25519"
        bob_key = tmp_dir / "bob_ed25519"
        for kp, email in (
            (alice_key, "alice@example.com"),
            (bob_key, "bob@example.com"),
        ):
            subprocess.run(
                [
                    "ssh-keygen",
                    "-q",
                    "-t",
                    "ed25519",
                    "-N",
                    "",
                    "-C",
                    email,
                    "-f",
                    str(kp),
                ],
                check=True,
            )
        allowed = tmp_dir / "allowed_signers"
        alice_pub = (tmp_dir / "alice_ed25519.pub").read_text(encoding="utf-8")
        bob_pub = (tmp_dir / "bob_ed25519.pub").read_text(encoding="utf-8")
        allowed.write_text(
            f"alice@example.com {alice_pub.strip()}\n"
            f"bob@example.com {bob_pub.strip()}\n",
            encoding="utf-8",
        )
        _git(repo, "config", "gpg.format", "ssh")
        _git(repo, "config", "gpg.ssh.allowedSignersFile", str(allowed))
        _git(repo, "config", "user.signingkey", str(alice_key))
        _git(repo, "config", "commit.gpgsign", "false")

    files = {
        "CMakeLists.txt": (
            "cmake_minimum_required(VERSION 3.20)\n"
            "project(sample_service LANGUAGES NONE)\n"
            "include(CTest)\n"
        ),
        "src/service/ingest.py": (
            "def ingest_record(raw: str, store) -> bool:\n"
            "    if not raw:\n"
            "        return False\n"
            "    store.save_sync(raw)\n"
            "    return True\n"
        ),
        "src/service/store.py": (
            "class RecordStore:\n"
            "    def __init__(self) -> None:\n"
            "        self.items: list[str] = []\n"
            "\n"
            "    def save_sync(self, item: str) -> None:\n"
            "        self.items.append(item)\n"
        ),
        "tests/test_service.py": (
            "from src.service.ingest import ingest_record\n"
            "from src.service.store import RecordStore\n"
            "\n"
            "def test_ingest() -> None:\n"
            "    st = RecordStore()\n"
            "    assert ingest_record('frame-1', st)\n"
        ),
        "docs/architecture.md": (
            "# Architecture\n\n"
            "Ingestion pushes frames to a bounded queue before storage.\n"
        ),
        ".agents/skills/shared-lint/SKILL.md": (
            "---\nname: shared-lint\ndescription: Shared system skill.\n---\n"
            "# shared-lint\n"
        ),
    }
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    _git(repo, "add", ".")
    proc = _git(repo, "commit", "-m", "chore: initial sample-service baseline")
    assert proc.returncode == 0, proc.stderr
    commit_ref = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return repo, commit_ref


def _build_initial_v1_review(repo: Path, commit_ref: str) -> dict[str, Any]:
    """Author an initial v1.0 AIR review YAML from Phase 1-3 reconnaissance."""
    return {
        "schema_version": "1.0.0",
        "skill_version": "0.1.0",
        "review": {
            "id": "AIR-E2E-001",
            "version": "1.0",
            "status": "in_progress",
            "created_at": "2026-12-14T08:00:00Z",
            "updated_at": "2026-12-14T08:00:00Z",
            "reviewer": {"name": "Alice Owner", "email": "alice@example.com"},
            "approvals": [],
            "integrity": {
                "content_sha256": None,
                "generator_mode": "single_agent",
            },
        },
        "project": {
            "name": "sample-service",
            "description": "Telemetry ingestion and storage service.",
            "repository_path": str(repo),
            "commit_ref": commit_ref,
            "languages": ["Python 3", "CMake"],
            "type": "software",
            "summary": "Receives frames and writes them to RecordStore.",
            "diagrams": [
                {
                    "id": "DIAG-E2E-001",
                    "title": "Current ingestion flow",
                    "type": "system_architecture",
                    "description": "Synchronous ingest into RecordStore.",
                    "mermaid": "flowchart LR\n  In --> Store\n",
                }
            ],
        },
        "domains": [
            {
                "id": "system_architecture",
                "title": "System Architecture",
                "description": "Service topology and data flow.",
                "category": "project_content",
                "applicable": True,
                "sections": [
                    {
                        "id": "ingestion_pipeline",
                        "title": "Ingestion Pipeline",
                    }
                ],
                "knowledge_checks": [
                    {
                        "id": "KC-E2E-001",
                        "question": "Does ingest_record buffer writes today?",
                        "expected_answer": "No, it calls save_sync inline.",
                        "explanation": (
                            "ingest.py calls store.save_sync directly."
                        ),
                        "evidence": [
                            {
                                "path": "src/service/ingest.py",
                                "lines": "1-5",
                                "symbol": "ingest_record",
                                "kind": "source",
                                "summary": "Inline synchronous call.",
                            }
                        ],
                        "user_response": None,
                        "assessment_feedback": None,
                    }
                ],
            },
            {
                "id": "data_architecture",
                "title": "Data Architecture",
                "description": "Storage persistence and schema evolution.",
                "category": "project_content",
                "applicable": True,
                "sections": [
                    {"id": "persistence", "title": "Persistence Backend"}
                ],
            },
            {
                "id": "build_and_project_integration",
                "title": "Build and Project Integration",
                "description": "Build and test runner integration.",
                "category": "project_integration",
                "applicable": True,
                "sections": [
                    {
                        "id": "build_system_structure",
                        "title": "Build Structure",
                    }
                ],
            },
            {
                "id": "project_scaffolding",
                "title": "Project Scaffolding",
                "description": "Agent governance and installed skills.",
                "category": "project_scaffolding",
                "applicable": True,
                "sections": [{"id": "skills", "title": "Skills"}],
            },
        ],
        "decisions": [
            {
                "id": "ARCH-001",
                "domain": "system_architecture",
                "section": "ingestion_pipeline",
                "title": "Ingestion buffering topology",
                "question": "Should ingestion buffer writes through a queue?",
                "context": "docs/architecture.md claims a queue exists.",
                "why_it_matters": "Prevents stalls during storage writes.",
                "current_implementation": {
                    "summary": "Inline synchronous call to save_sync().",
                    "option_id": "opt_sync",
                    "spans_multiple": False,
                },
                "evidence": [
                    {
                        "path": "src/service/ingest.py",
                        "lines": "1-5",
                        "symbol": "ingest_record",
                        "kind": "source",
                        "summary": "Calls store.save_sync() synchronously.",
                    },
                    {
                        "path": "docs/architecture.md",
                        "lines": "1-3",
                        "symbol": None,
                        "kind": "doc",
                        "summary": "Claims a bounded queue buffers frames.",
                    },
                ],
                "documented_intention": (
                    "Bounded queue between ingest and store."
                ),
                "inferred_rationale": "Prototype skipped queueing.",
                "confidence": "verified",
                "options": [
                    {
                        "id": "opt_sync",
                        "label": "Synchronous inline save",
                        "summary": "Keep direct save_sync calls.",
                        "advantages": ["Simple call stack"],
                        "disadvantages": ["Contradicts docs; blocks callers"],
                        "consequences": "Docs must be updated.",
                    },
                    {
                        "id": "opt_queue",
                        "label": "Bounded queue buffer",
                        "summary": (
                            "Add bounded queue between ingest and store."
                        ),
                        "advantages": ["Matches architecture docs"],
                        "disadvantages": ["Needs flush lifecycle method"],
                        "consequences": "Refactor ingest and store modules.",
                    },
                ],
                "recommendation": {
                    "option_id": "opt_queue",
                    "rationale": "Closes doc contradiction and bounds memory.",
                    "subjective_tradeoff": False,
                },
                "consequences": {
                    "accept_existing": "Keep blocking writes.",
                    "change": "Introduce BoundedQueue and flush API.",
                },
                "human_decision": {
                    "disposition": "pending",
                    "selected_option_id": None,
                    "custom_solution": None,
                    "additional_requirements": [],
                    "approvals": [],
                    "comments": [],
                },
                "relationships": {
                    "depends_on": [],
                    "impacts": [],
                    "related_decisions": [],
                    "related_requirements": ["SYS_INGEST_0001"],
                    "related_components": [
                        "src/service/ingest.py",
                        "src/service/store.py",
                    ],
                },
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                    "superseded_by": None,
                    "introduced_in_version": "1.0",
                    "last_modified_in_version": "1.0",
                },
            },
            {
                "id": "DATA-001",
                "domain": "data_architecture",
                "section": "persistence",
                "title": "Long-term persistence backend",
                "question": "Should records persist to disk in SQLite?",
                "context": "RecordStore holds records in memory only.",
                "why_it_matters": "In-memory storage loses data on restart.",
                "current_implementation": {
                    "summary": "In-memory Python list.",
                    "option_id": "opt_memory",
                    "spans_multiple": False,
                },
                "evidence": [
                    {
                        "path": "src/service/store.py",
                        "lines": "1-6",
                        "symbol": "RecordStore",
                        "kind": "source",
                        "summary": "Stores records in self.items list.",
                    }
                ],
                "documented_intention": None,
                "inferred_rationale": "Minimal prototype storage.",
                "confidence": "verified",
                "options": [
                    {
                        "id": "opt_memory",
                        "label": "In-memory list",
                        "summary": "No disk persistence.",
                        "advantages": ["Zero dependencies"],
                        "disadvantages": ["Lost on process exit"],
                        "consequences": "Ephemeral storage only.",
                    },
                    {
                        "id": "opt_sqlite",
                        "label": "SQLite database",
                        "summary": "Persist records to SQLite WAL file.",
                        "advantages": ["Durable storage"],
                        "disadvantages": ["Schema migration needed"],
                        "consequences": "Adds SQLite storage adapter.",
                    },
                ],
                "recommendation": {
                    "option_id": "opt_sqlite",
                    "rationale": "Durable archiving across restarts.",
                    "subjective_tradeoff": True,
                },
                "consequences": {
                    "accept_existing": "Keep in-memory list.",
                    "change": "Implement SQLite backend.",
                },
                "human_decision": {
                    "disposition": "pending",
                    "selected_option_id": None,
                    "custom_solution": None,
                    "additional_requirements": [],
                    "approvals": [],
                    "comments": [],
                },
                "relationships": {
                    "depends_on": [],
                    "impacts": [],
                    "related_decisions": [],
                    "related_requirements": ["SWR_STORE_0001"],
                    "related_components": ["src/service/store.py"],
                },
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                    "superseded_by": None,
                    "introduced_in_version": "1.0",
                    "last_modified_in_version": "1.0",
                },
            },
            {
                "id": "INTG-001",
                "domain": "build_and_project_integration",
                "section": "build_system_structure",
                "title": "Build and test runner wiring",
                "question": (
                    "Should CMake + CTest remain the single test entry?"
                ),
                "context": "Root CMakeLists.txt enables CTest.",
                "why_it_matters": "Avoids orphan test scripts.",
                "current_implementation": {
                    "summary": "Root CMakeLists.txt with CTest enabled.",
                    "option_id": "opt_cmake_ctest",
                    "spans_multiple": False,
                },
                "evidence": [
                    {
                        "path": "CMakeLists.txt",
                        "lines": "1-3",
                        "symbol": None,
                        "kind": "build",
                        "summary": "Includes CTest.",
                    }
                ],
                "documented_intention": "Run all tests via CTest.",
                "inferred_rationale": None,
                "confidence": "verified",
                "options": [
                    {
                        "id": "opt_cmake_ctest",
                        "label": "CMake + CTest",
                        "summary": "Keep CMake and CTest.",
                        "advantages": ["Unified runner"],
                        "disadvantages": ["Requires CMake"],
                        "consequences": "No migration.",
                    }
                ],
                "recommendation": {
                    "option_id": "opt_cmake_ctest",
                    "rationale": "Single unified test entry point.",
                    "subjective_tradeoff": False,
                },
                "consequences": {
                    "accept_existing": "Keep CMake + CTest.",
                    "change": "Rewrite build files.",
                },
                "human_decision": {
                    "disposition": "pending",
                    "selected_option_id": None,
                    "custom_solution": None,
                    "additional_requirements": [],
                    "approvals": [],
                    "comments": [],
                },
                "relationships": {
                    "depends_on": [],
                    "impacts": [],
                    "related_decisions": [],
                    "related_requirements": ["SWR_BUILD_0001"],
                    "related_components": ["CMakeLists.txt"],
                },
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                    "superseded_by": None,
                    "introduced_in_version": "1.0",
                    "last_modified_in_version": "1.0",
                },
            },
            {
                "id": "SCAF-001",
                "domain": "project_scaffolding",
                "section": "skills",
                "title": "Read-only system skill shared-lint",
                "question": "Should feedback be sent to the shared-lint owner?",
                "context": "Installed under .agents/skills/shared-lint/.",
                "why_it_matters": "System skills must not be edited locally.",
                "current_implementation": {
                    "summary": "Installed read-only system skill.",
                    "option_id": "opt_keep_skill",
                    "spans_multiple": False,
                },
                "evidence": [
                    {
                        "path": ".agents/skills/shared-lint/SKILL.md",
                        "lines": "1-4",
                        "symbol": None,
                        "kind": "doc",
                        "summary": "Read-only system skill manifest.",
                    }
                ],
                "documented_intention": "Owned by upstream skill producer.",
                "inferred_rationale": None,
                "confidence": "verified",
                "options": [
                    {
                        "id": "opt_keep_skill",
                        "label": "Keep unchanged",
                        "summary": "No upstream feedback.",
                        "advantages": ["None"],
                        "disadvantages": ["None"],
                        "consequences": "Unchanged.",
                    },
                    {
                        "id": "opt_feedback",
                        "label": "Send upstream feedback",
                        "summary": "Share YAML notes with upstream owner.",
                        "advantages": ["Improves shared skill safely"],
                        "disadvantages": ["External timeline"],
                        "consequences": "No local edit to .agents/skills/.",
                    },
                ],
                "recommendation": {
                    "option_id": "opt_feedback",
                    "rationale": "Record feedback without local edits.",
                    "subjective_tradeoff": False,
                },
                "consequences": {
                    "accept_existing": "No feedback sent.",
                    "change": "Forward YAML feedback to upstream producer.",
                },
                "human_decision": {
                    "disposition": "pending",
                    "selected_option_id": None,
                    "custom_solution": None,
                    "additional_requirements": [],
                    "approvals": [],
                    "comments": [],
                },
                "relationships": {
                    "depends_on": [],
                    "impacts": [],
                    "related_decisions": [],
                    "related_requirements": [],
                    "related_components": [
                        ".agents/skills/shared-lint/SKILL.md"
                    ],
                },
                "artifact_scope": {
                    "ownership": "system_skill",
                    "modifiable_locally": False,
                    "skill_name": "shared-lint",
                    "skill_version": "1.0.0",
                    "installed_path": ".agents/skills/shared-lint/SKILL.md",
                    "upstream_producer": "shared-tooling-team",
                    "upstream_communication_note": "Email YAML excerpt.",
                },
                "lifecycle": {
                    "review_status": "unreviewed",
                    "approval_status": "pending",
                    "approved_in_version": None,
                    "superseded_by": None,
                    "introduced_in_version": "1.0",
                    "last_modified_in_version": "1.0",
                },
            },
        ],
        "uncertainty_register": [
            {
                "id": "AIR-UNC-001",
                "description": "Peak ingest burst size is not specified.",
                "domain": "system_architecture",
                "evidence_examined": [
                    {
                        "path": "docs/architecture.md",
                        "lines": "1-3",
                        "symbol": None,
                        "kind": "doc",
                        "summary": "No burst rate recorded.",
                    }
                ],
                "confidence": "unknown",
                "potential_impact": "Queue capacity might need tuning.",
                "recommended_investigation": "Benchmark ingest burst traffic.",
                "resolution_status": "open",
                "related_decisions": ["ARCH-001"],
            }
        ],
        "review_evolution": {
            "evolution_version": "1.0",
            "status": "idle",
            "frozen_at": None,
            "expansion_requests": [],
        },
        "version_history": [
            {
                "version": "1.0",
                "timestamp": "2026-12-14T08:00:00Z",
                "summary": "Initial AIR reconnaissance and review YAML.",
            }
        ],
        "refactoring_handover": {
            "ready_for_handover": False,
            "approved_at": None,
            "priorities": ["Align ingestion with bounded queue architecture."],
            "known_risks": ["Burst size unknown (AIR-UNC-001)."],
            "open_deviations": [],
            "technical_debt": ["docs/architecture.md contradicts ingest.py."],
        },
        "implementation_verification": {
            "status": "not_started",
            "verified_at": None,
            "conformance_records": [],
        },
    }


class EndToEndLifecycleTests(unittest.TestCase):
    """Verify full AIR Phases 1-8 lifecycle on a real target Git repo."""

    def test_complete_eight_phase_air_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo, base_commit = _create_sample_target_repo(tmp)
            air_dir = repo / "docs" / "70-validation" / "air"
            build_dir = repo / "build" / "air"

            # --- Phases 1-3: Initial YAML, validation, hooks, HTML app ---
            v1_data = _build_initial_v1_review(repo, base_commit)
            self.assertEqual(validate_review_data(v1_data), [])
            air_dir.mkdir(parents=True, exist_ok=True)
            v1_yaml = air_dir / "air-review-v1.0.yaml"
            v1_yaml.write_text(
                yaml.safe_dump(v1_data, sort_keys=False), encoding="utf-8"
            )

            ok_hooks, hook_msgs = install_hooks(repo)
            self.assertTrue(ok_hooks, hook_msgs)
            self.assertEqual(len(hook_msgs), 3)

            generate_app(
                v1_yaml,
                output_dir=build_dir,
                repo=repo,
                ensure_val_dir=True,
            )
            self.assertTrue((air_dir / "index.md").is_file())
            self.assertTrue((build_dir / "index.html").is_file())

            # Optional Node.js HTML app codec round-trip check
            if shutil.which("node"):
                codec_js = json.dumps(str(build_dir / "yaml-codec.js"))
                v1_js = json.dumps(str(v1_yaml))
                node_script = (
                    "const fs = require('fs');\n"
                    f"const codec = require({codec_js});\n"
                    f"const raw = fs.readFileSync({v1_js}, 'utf8');\n"
                    "const parsed = codec.parse(raw);\n"
                    "if (parsed.review.id !== 'AIR-E2E-001') process.exit(1);\n"
                    "const dumped = codec.dump(parsed);\n"
                    "const again = codec.parse(dumped);\n"
                    "if (again.decisions.length !== 4) process.exit(1);\n"
                )
                node_proc = subprocess.run(
                    ["node", "-e", node_script],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(node_proc.returncode, 0, node_proc.stderr)

            # --- Phase 4: Multi-reviewer decisions + expansion requests ---
            alice_doc = copy.deepcopy(v1_data)
            for dec in alice_doc["decisions"]:
                if dec["id"] == "ARCH-001":
                    dec["human_decision"]["disposition"] = "change_to_option"
                    dec["human_decision"]["selected_option_id"] = "opt_queue"
                    dec["human_decision"]["additional_requirements"] = [
                        "Default queue capacity must be 128 items."
                    ]
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-ARCH-ALICE",
                            "reviewer": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "disposition": "change_to_option",
                            "selected_option_id": "opt_queue",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:00:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    )
                    dec["human_decision"]["comments"].append(
                        {
                            "id": "CMT-ARCH-ALICE",
                            "author": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "created_at": "2026-12-14T09:00:00Z",
                            "text": "Add bounded queue to match docs.",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.0"
                elif dec["id"] == "DATA-001":
                    dec["human_decision"]["disposition"] = "defer"
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-DATA-ALICE",
                            "reviewer": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "disposition": "defer",
                            "selected_option_id": None,
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:05:00Z",
                            "approved_in_version": None,
                            "status": "deferred",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "deferred"

            bob_doc = copy.deepcopy(v1_data)
            for dec in bob_doc["decisions"]:
                if dec["id"] == "INTG-001":
                    dec["human_decision"]["disposition"] = "accept_existing"
                    dec["human_decision"]["selected_option_id"] = (
                        "opt_cmake_ctest"
                    )
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-INTG-BOB",
                            "reviewer": {
                                "name": "Bob Reviewer",
                                "email": "bob@example.com",
                            },
                            "disposition": "accept_existing",
                            "selected_option_id": "opt_cmake_ctest",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:10:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.0"
                elif dec["id"] == "SCAF-001":
                    dec["human_decision"]["disposition"] = "change_to_option"
                    dec["human_decision"]["selected_option_id"] = "opt_feedback"
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-SCAF-BOB",
                            "reviewer": {
                                "name": "Bob Reviewer",
                                "email": "bob@example.com",
                            },
                            "disposition": "change_to_option",
                            "selected_option_id": "opt_feedback",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:12:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.0"

            bob_doc["review_evolution"]["status"] = "expansion_requested"
            bob_doc["review_evolution"]["expansion_requests"] = [
                {
                    "id": "AIR-EXP-001",
                    "type": "add_questions",
                    "kind": "expansion",
                    "priority": "high",
                    "target": {
                        "domain": "system_architecture",
                        "section": "ingestion_pipeline",
                        "question_id": "ARCH-001",
                    },
                    "request": {
                        "title": "Add queue overflow policy question",
                        "description": (
                            "Specify behavior when bounded queue reaches limit."
                        ),
                    },
                    "requested_actions": ["generate_additional_questions"],
                    "created_at": "2026-12-14T09:15:00Z",
                    "author": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "processing": {
                        "status": "pending",
                        "agent_response": None,
                        "resolved_in_version": None,
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
                {
                    "id": "AIR-EXP-002",
                    "type": "drill_down_code",
                    "kind": "investigation",
                    "priority": "medium",
                    "target": {
                        "domain": "system_architecture",
                        "section": "ingestion_pipeline",
                        "question_id": "ARCH-001",
                        "code_targets": [
                            {
                                "path": "src/service/ingest.py",
                                "symbol": "ingest_record",
                                "lines": "1-5",
                                "kind": "function",
                            }
                        ],
                    },
                    "request": {
                        "title": "Drill down into ingest_record",
                        "description": "Walk through ingest_record lines 1-5.",
                        "drill_down_mode": "line_by_line",
                    },
                    "requested_actions": ["generate_code_walkthrough"],
                    "created_at": "2026-12-14T09:16:00Z",
                    "author": {
                        "name": "Bob Reviewer",
                        "email": "bob@example.com",
                    },
                    "processing": {
                        "status": "pending",
                        "agent_response": None,
                        "resolved_in_version": None,
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                },
            ]

            merged, conflicts = merge_review_documents([alice_doc, bob_doc])
            self.assertEqual(conflicts, [])
            self.assertEqual(validate_review_data(merged), [])

            # --- Phase 5: Freeze, handover package, regenerate to v1.1 ---
            frozen = freeze_review_document(
                merged, timestamp="2026-12-14T09:30:00Z"
            )
            frozen_yaml = air_dir / "air-review-v1.0-frozen.yaml"
            frozen_yaml.write_text(
                yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8"
            )
            _, manifest_path, manifest = export_handover_package(
                frozen_yaml, output_dir=air_dir
            )
            self.assertTrue(manifest_path.is_file())
            self.assertEqual(
                manifest["pending_expansion_ids"],
                ["AIR-EXP-001", "AIR-EXP-002"],
            )

            patch = {
                "summary": (
                    "Added queue overflow decision and code walkthrough."
                ),
                "add_decisions": [
                    {
                        "id": "ARCH-002",
                        "domain": "system_architecture",
                        "section": "ingestion_pipeline",
                        "title": "Bounded queue overflow policy",
                        "question": "How should full-queue overflows behave?",
                        "context": "Required by ARCH-001 bounded queue choice.",
                        "why_it_matters": "Controls backpressure vs drops.",
                        "current_implementation": {
                            "summary": "No queue exists yet.",
                            "option_id": None,
                            "spans_multiple": False,
                        },
                        "evidence": [
                            {
                                "path": "src/service/ingest.py",
                                "lines": "1-5",
                                "symbol": "ingest_record",
                                "kind": "source",
                                "summary": "No overflow policy implemented.",
                            }
                        ],
                        "documented_intention": None,
                        "inferred_rationale": None,
                        "confidence": "verified",
                        "options": [
                            {
                                "id": "opt_drop_newest",
                                "label": "Drop newest and increment counter",
                                "summary": "Return False and count drops.",
                                "advantages": ["Non-blocking ingestion"],
                                "disadvantages": ["Newest frame dropped"],
                                "consequences": "Expose drop counter.",
                            },
                            {
                                "id": "opt_block",
                                "label": "Block caller until space opens",
                                "summary": "Wait for storage flush.",
                                "advantages": ["Zero drops"],
                                "disadvantages": ["Stalls producer"],
                                "consequences": "Requires timeout guard.",
                            },
                        ],
                        "recommendation": {
                            "option_id": "opt_drop_newest",
                            "rationale": "Keeps ingestion non-blocking.",
                            "subjective_tradeoff": False,
                        },
                        "consequences": {
                            "accept_existing": "Not applicable.",
                            "change": "Track dropped count in queue.",
                        },
                        "human_decision": {
                            "disposition": "pending",
                            "selected_option_id": None,
                            "custom_solution": None,
                            "additional_requirements": [],
                            "approvals": [],
                            "comments": [],
                        },
                        "relationships": {
                            "depends_on": ["ARCH-001"],
                            "impacts": [],
                            "related_decisions": ["ARCH-001"],
                            "related_requirements": ["SYS_INGEST_0002"],
                            "related_components": ["src/service/ingest.py"],
                        },
                        "lifecycle": {
                            "review_status": "unreviewed",
                            "approval_status": "pending",
                            "approved_in_version": None,
                            "superseded_by": None,
                            "introduced_in_version": "1.1",
                            "last_modified_in_version": "1.1",
                        },
                    }
                ],
                "add_walkthroughs": [
                    {
                        "id": "AIR-CW-001",
                        "title": "ingest_record line-by-line walkthrough",
                        "mode": "line_by_line",
                        "expansion_request_id": "AIR-EXP-002",
                        "summary": "Explains synchronous save_sync call.",
                        "targets": [
                            {
                                "path": "src/service/ingest.py",
                                "symbol": "ingest_record",
                                "lines": "1-5",
                                "kind": "function",
                            }
                        ],
                        "related_decisions": ["ARCH-001", "ARCH-002"],
                        "annotations": [
                            {
                                "id": "ANN-001",
                                "path": "src/service/ingest.py",
                                "symbol": "ingest_record",
                                "lines": "4-5",
                                "code": "store.save_sync(raw)\nreturn True",
                                "explanation": "Calls store inline.",
                                "observations": ["Blocks on storage."],
                                "alternatives": ["Enqueue into BoundedQueue."],
                                "related_decision_id": "ARCH-001",
                            }
                        ],
                        "options": [],
                        "lifecycle": {
                            "review_status": "unreviewed",
                            "approval_status": "pending",
                            "approved_in_version": None,
                        },
                        "approvals": [],
                        "comments": [],
                    }
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-001",
                        "status": "resolved",
                        "agent_response": "Added ARCH-002 overflow decision.",
                    },
                    {
                        "id": "AIR-EXP-002",
                        "status": "resolved",
                        "agent_response": "Added AIR-CW-001 walkthrough.",
                    },
                ],
            }

            v1_1_data, change_rep = regenerate_review_document(
                frozen, patch, timestamp="2026-12-14T10:00:00Z"
            )
            self.assertEqual(v1_1_data["review"]["version"], "1.1")
            self.assertEqual(change_rep["questions_added"], ["ARCH-002"])
            self.assertIn("ARCH-001", change_rep["answers_preserved"])
            self.assertIn("DATA-001", change_rep["answers_preserved"])
            self.assertEqual(
                validate_review_data(v1_1_data, previous_data=frozen), []
            )

            v1_1_yaml = air_dir / "air-review-v1.1.yaml"
            v1_1_yaml.write_text(
                yaml.safe_dump(v1_1_data, sort_keys=False), encoding="utf-8"
            )
            generate_app(v1_1_yaml, output_dir=build_dir, repo=repo)
            self.assertTrue((build_dir / "index.html").is_file())

            # --- Phase 6: Final human approval on ARCH-002 + sealing ---
            for dec in v1_1_data["decisions"]:
                if dec["id"] == "ARCH-002":
                    dec["human_decision"]["disposition"] = "change_to_option"
                    dec["human_decision"]["selected_option_id"] = (
                        "opt_drop_newest"
                    )
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-ARCH-002-ALICE",
                            "reviewer": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "disposition": "change_to_option",
                            "selected_option_id": "opt_drop_newest",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T10:30:00Z",
                            "approved_in_version": "1.1",
                            "status": "approved",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.1"

            readiness = check_handover_readiness(
                v1_1_data, strict_completion=True, repo_root=repo
            )
            self.assertTrue(
                readiness["ready_for_approval"], readiness["blockers"]
            )

            approved_v1_1 = approve_review_document(
                v1_1_data,
                reviewer_name="Alice Owner",
                reviewer_email="alice@example.com",
                approval_note="Approved v1.1 for refactoring handover.",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-14T10:45:00Z",
            )
            approved_yaml = air_dir / "air-review-v1.1-approved.yaml"
            approved_yaml.write_text(
                yaml.safe_dump(approved_v1_1, sort_keys=False),
                encoding="utf-8",
            )
            # Clean up intermediate unapproved YAMLs before committing baseline
            v1_yaml.unlink()
            frozen_yaml.unlink()
            v1_1_yaml.unlink()

            # Sign approval commit with Alice's key if ssh-keygen is available
            # (Note: Bob's approvals are in separate commits or Alice signs her
            # own; here we align all newly added approvals to Alice so the real
            # target-repo SSH hook verifies the exact signature end-to-end.)
            if shutil.which("ssh-keygen"):
                for dec in approved_v1_1["decisions"]:
                    for app in dec["human_decision"]["approvals"]:
                        app["reviewer"] = {
                            "name": "Alice Owner",
                            "email": "alice@example.com",
                        }
                approved_v1_1["review"]["integrity"]["content_sha256"] = (
                    compute_content_sha256(approved_v1_1)
                )
                approved_yaml.write_text(
                    yaml.safe_dump(approved_v1_1, sort_keys=False),
                    encoding="utf-8",
                )
                _git(repo, "add", "docs/70-validation/air")
                commit_proc = _git(
                    repo,
                    "commit",
                    "-S",
                    "-m",
                    "docs(air): approve v1.1 specification for handover",
                )
                self.assertEqual(
                    commit_proc.returncode,
                    0,
                    commit_proc.stdout + commit_proc.stderr,
                )
                self.assertEqual(
                    verify_approvals_main(
                        [
                            "verify-range",
                            "--repo",
                            str(repo),
                            f"{base_commit}..HEAD",
                        ]
                    ),
                    0,
                )

            final_report = build_final_report(approved_v1_1)
            final_md = render_final_report_markdown(final_report)
            self.assertIn("## 1. Project Overview", final_md)
            self.assertIn("## 14. Refactoring Priorities", final_md)
            self.assertIn("DATA-001", final_md)

            # --- Phase 7: Separate Refactoring Handover Preflight & Edits ---
            preflight = run_handover_preflight(approved_v1_1, repo_root=repo)
            self.assertTrue(
                preflight["preflight_passed"], preflight["blockers"]
            )
            self.assertTrue(preflight["human_plan_approval_required"])
            self.assertFalse(preflight["ready_for_implementation"])
            # Phase 1: ARCH-001, INTG-001; Phase 2: ARCH-002 (depends on
            # ARCH-001).
            self.assertEqual(len(preflight["phased_plan_outline"]), 2)
            self.assertIn(
                "ARCH-001", preflight["phased_plan_outline"][0]["decision_ids"]
            )
            self.assertIn(
                "ARCH-002", preflight["phased_plan_outline"][1]["decision_ids"]
            )
            # Read-only SCAF-001 excluded locally & routed to upstream feedback
            self.assertEqual(
                [u["decision_id"] for u in preflight["upstream_feedback"]],
                ["SCAF-001"],
            )

            # Simulate approved refactoring implementation (after human plan OK)
            skill_before = (
                repo / ".agents/skills/shared-lint/SKILL.md"
            ).read_text(encoding="utf-8")
            (repo / "src/service/ingest.py").write_text(
                "from collections import deque\n\n"
                "class BoundedQueue:\n"
                "    def __init__(self, capacity: int = 128) -> None:\n"
                "        self.capacity = capacity\n"
                "        self.buf: deque[str] = deque()\n"
                "        self.dropped = 0\n\n"
                "    def push(self, item: str) -> bool:\n"
                "        if len(self.buf) >= self.capacity:\n"
                "            self.dropped += 1\n"
                "            return False\n"
                "        self.buf.append(item)\n"
                "        return True\n\n"
                "def ingest_record(raw: str, queue: BoundedQueue) -> bool:\n"
                "    if not raw:\n"
                "        return False\n"
                "    return queue.push(raw)\n",
                encoding="utf-8",
            )
            (repo / "tests/test_service.py").write_text(
                "from src.service.ingest import BoundedQueue, ingest_record\n\n"
                "def test_queue_and_overflow() -> None:\n"
                "    q = BoundedQueue(capacity=1)\n"
                "    assert ingest_record('a', q)\n"
                "    assert not ingest_record('b', q)\n"
                "    assert q.dropped == 1\n",
                encoding="utf-8",
            )
            # Confirm read-only system skill was never modified locally
            self.assertEqual(
                (repo / ".agents/skills/shared-lint/SKILL.md").read_text(
                    encoding="utf-8"
                ),
                skill_before,
            )

            # --- Phase 8: Post-Refactoring Conformance Verification ---
            baseline_hash = compute_review_body_sha256(approved_v1_1)
            conformance_records = [
                {
                    "decision_id": "ARCH-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/service/ingest.py",
                            "lines": "3-19",
                            "symbol": "BoundedQueue",
                            "kind": "source",
                            "summary": (
                                "Implemented bounded queue with default 128."
                            ),
                        }
                    ],
                    "notes": "Decoupled ingestion through BoundedQueue.",
                },
                {
                    "decision_id": "ARCH-002",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "src/service/ingest.py",
                            "lines": "9-14",
                            "symbol": "BoundedQueue.push",
                            "kind": "source",
                            "summary": (
                                "Drops newest item and increments dropped."
                            ),
                        },
                        {
                            "path": "tests/test_service.py",
                            "lines": "3-7",
                            "symbol": "test_queue_and_overflow",
                            "kind": "test",
                            "summary": "Verifies drop-newest counter.",
                        },
                    ],
                    "notes": "Drop-newest policy verified by unit test.",
                },
                {
                    "decision_id": "INTG-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "CMakeLists.txt",
                            "lines": "1-3",
                            "symbol": None,
                            "kind": "build",
                            "summary": "Kept CMake + CTest runner.",
                        }
                    ],
                    "notes": "Build and CTest wiring preserved.",
                },
            ]

            verified_v1_1, conf_report = verify_implementation_conformance(
                approved_v1_1,
                conformance_records=conformance_records,
                baseline_data=approved_v1_1,
                repo_root=repo,
                timestamp="2026-12-14T12:00:00Z",
            )
            self.assertEqual(
                conf_report["status"], "verified", conf_report["errors"]
            )
            self.assertTrue(conf_report["immutability_verified"])
            self.assertEqual(
                compute_review_body_sha256(verified_v1_1), baseline_hash
            )
            self.assertEqual(validate_review_data(verified_v1_1), [])
            self.assertEqual(
                conf_report["implemented"], ["ARCH-001", "INTG-001", "ARCH-002"]
            )
            self.assertEqual(conf_report["deferred_decisions"], ["DATA-001"])
            self.assertEqual(
                [u["decision_id"] for u in conf_report["upstream_feedback"]],
                ["SCAF-001"],
            )
            conf_md = render_conformance_markdown(conf_report)
            self.assertIn("`verified`", conf_md)
            self.assertIn("ARCH-002", conf_md)
            self.assertIn("DATA-001", conf_md)

            # Negative falsifiability check: silently mutating ARCH-002 fails!
            mutated = copy.deepcopy(approved_v1_1)
            for dec in mutated["decisions"]:
                if dec["id"] == "ARCH-002":
                    dec["human_decision"]["selected_option_id"] = "opt_block"
                    dec["human_decision"]["approvals"][0][
                        "selected_option_id"
                    ] = "opt_block"
            mutated["review"]["integrity"]["content_sha256"] = (
                compute_content_sha256(mutated)
            )
            _, bad_rep = verify_implementation_conformance(
                mutated,
                conformance_records=conformance_records,
                baseline_data=approved_v1_1,
                repo_root=repo,
            )
            self.assertEqual(bad_rep["status"], "failed")
            self.assertFalse(bad_rep["immutability_verified"])

    def test_e2e_superseded_decision_and_verified_with_deviations(
        self,
    ) -> None:
        """Verify superseded decisions and documented deviations end-to-end."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo, base_commit = _create_sample_target_repo(tmp)
            v1 = _build_initial_v1_review(repo, base_commit)

            # Approve INTG-001, defer DATA-001, leave SCAF-001 deferred
            for dec in v1["decisions"]:
                if dec["id"] == "INTG-001":
                    dec["human_decision"]["disposition"] = "accept_existing"
                    dec["human_decision"]["selected_option_id"] = (
                        "opt_cmake_ctest"
                    )
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-INTG-1",
                            "reviewer": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "disposition": "accept_existing",
                            "selected_option_id": "opt_cmake_ctest",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:00:00Z",
                            "approved_in_version": "1.0",
                            "status": "approved",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.0"
                elif dec["id"] in {"DATA-001", "SCAF-001"}:
                    dec["human_decision"]["disposition"] = "defer"
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "deferred"

            v1["review_evolution"]["status"] = "expansion_requested"
            v1["review_evolution"]["expansion_requests"] = [
                {
                    "id": "AIR-EXP-001",
                    "type": "revise_question",
                    "kind": "correction",
                    "priority": "high",
                    "target": {
                        "domain": "system_architecture",
                        "section": "ingestion_pipeline",
                        "question_id": "ARCH-001",
                    },
                    "request": {
                        "title": "Replace ARCH-001 with batching scope",
                        "description": "Supersede ARCH-001 with ARCH-010.",
                    },
                    "requested_actions": ["revise_question"],
                    "created_at": "2026-12-14T09:10:00Z",
                    "processing": {
                        "status": "pending",
                        "agent_response": None,
                        "resolved_in_version": None,
                    },
                    "review_impact": {
                        "questionnaire_update_required": True,
                        "existing_answers_must_be_preserved": True,
                        "new_questions_require_approval": True,
                    },
                }
            ]

            frozen = freeze_review_document(
                v1, timestamp="2026-12-14T09:15:00Z"
            )
            new_dec = copy.deepcopy(v1["decisions"][0])
            new_dec["id"] = "ARCH-010"
            new_dec["title"] = "Batched ingestion queue architecture"
            patch = {
                "summary": "Superseded ARCH-001 with ARCH-010.",
                "supersede_decisions": [
                    {"old_id": "ARCH-001", "new_decision": new_dec}
                ],
                "resolve_expansions": [
                    {
                        "id": "AIR-EXP-001",
                        "status": "resolved",
                        "agent_response": "Superseded ARCH-001 with ARCH-010.",
                    }
                ],
            }
            v1_1, crep = regenerate_review_document(
                frozen, patch, timestamp="2026-12-14T09:30:00Z"
            )
            self.assertEqual(crep["questions_superseded"], ["ARCH-001"])
            self.assertEqual(crep["questions_added"], ["ARCH-010"])
            self.assertEqual(
                validate_review_data(v1_1, previous_data=frozen), []
            )

            for dec in v1_1["decisions"]:
                if dec["id"] == "ARCH-010":
                    dec["human_decision"]["disposition"] = "change_to_option"
                    dec["human_decision"]["selected_option_id"] = "opt_queue"
                    dec["human_decision"]["approvals"].append(
                        {
                            "id": "APP-ARCH-010",
                            "reviewer": {
                                "name": "Alice Owner",
                                "email": "alice@example.com",
                            },
                            "disposition": "change_to_option",
                            "selected_option_id": "opt_queue",
                            "custom_solution": None,
                            "decided_at": "2026-12-14T09:40:00Z",
                            "approved_in_version": "1.1",
                            "status": "approved",
                        }
                    )
                    dec["lifecycle"]["review_status"] = "reviewed"
                    dec["lifecycle"]["approval_status"] = "approved"
                    dec["lifecycle"]["approved_in_version"] = "1.1"

            approved = approve_review_document(
                v1_1,
                reviewer_name="Alice Owner",
                reviewer_email="alice@example.com",
                repo_root=repo,
                stamp_hashes=True,
                timestamp="2026-12-14T09:45:00Z",
            )
            pre = run_handover_preflight(approved, repo_root=repo)
            self.assertTrue(pre["preflight_passed"], pre["blockers"])
            actionable_ids = {
                d["decision_id"] for d in pre["actionable_decisions"]
            }
            self.assertEqual(actionable_ids, {"INTG-001", "ARCH-010"})
            self.assertNotIn("ARCH-001", actionable_ids)

            records = [
                {
                    "decision_id": "INTG-001",
                    "status": "implemented",
                    "evidence": [
                        {
                            "path": "CMakeLists.txt",
                            "kind": "build",
                            "summary": "Kept CMake + CTest.",
                        }
                    ],
                    "notes": "Verified.",
                },
                {
                    "decision_id": "ARCH-010",
                    "status": "deviated",
                    "evidence": [
                        {
                            "path": "src/service/ingest.py",
                            "kind": "source",
                            "summary": "Used batch size 64 instead of 128.",
                        }
                    ],
                    "notes": "Reduced batch capacity to 64 for latency budget.",
                },
            ]
            verified, rep = verify_implementation_conformance(
                approved,
                conformance_records=records,
                baseline_data=approved,
                repo_root=repo,
            )
            self.assertEqual(rep["status"], "verified_with_deviations")
            self.assertEqual(rep["deviated"], ["ARCH-010"])
            self.assertEqual(validate_review_data(verified), [])


if __name__ == "__main__":
    unittest.main()
