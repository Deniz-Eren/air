# AIR Review Domain Taxonomy

Use this extensible taxonomy during Phase 1 reconnaissance to organize review
coverage across target projects. Aim for thorough coverage of real decisions,
not an oversized questionnaire filled with trivial questions.

## Review Categories (Separation of Concerns)

AIR separates every domain into one of three explicit review categories with
`domains[].category`:

- **`project_content` (default when omitted):** Domains for the software product
  itself (objectives, system architecture and interfaces, stack, component
  design, data, runtime, security, test strategy, product docs, and evolution).
- **`project_integration`:** Domains for glue between scaffolding and product
  code. Cover modular `CMakeLists.txt` files per folder instead of monoliths and
  one test runner for all tests (such as CTest). Also cover consistent
  repository structure and style.
- **`project_scaffolding`:** Domains for repository and AI agent scaffolding
  (`AGENTS.md`, agent definitions, local and system skills, helper scripts, Git
  hooks, scaffolding manifests, CI/CD, and linters).

Keep product content, integration glue, and scaffolding questions strictly
segregated so reviewers evaluate each concern independently.

## Applicability Rules

- Evaluate all 13 baseline domains against `<target>`.
- Set `category` explicitly (`project_content`, `project_integration`, or
  `project_scaffolding`) on each domain.
- Set `applicable: true` with at least one section for every relevant domain.
- Set `applicable: false` with a clear `not_applicable_reason` when a baseline
  domain does not apply to the target project.
- Add project-specific domains whenever the target has primary concerns outside
  the 13 baseline domains. No core schema change is necessary.

## Baseline Domains — Project Content (`category: project_content`)

- **`project_identity` — Project Identity and Objectives:** Purpose, functional
  and non-functional requirements, intended users, operating environments,
  constraints, and explicit exclusions.
- **`system_architecture` — System Architecture:** Architectural style, system
  boundaries, subsystems, responsibilities, interfaces, dependency direction,
  communication mechanisms, patterns, and deployment.
- **`technology_stack` — Technology Stack:** Programming languages, frameworks,
  libraries, build systems, package management, runtimes, external dependencies,
  versioning, and compatibility.
- **`detailed_design` — Detailed Software Design:** Interfaces and contracts,
  data structures, object models, algorithms, state management, error handling,
  concurrency, synchronization, resource ownership, and lifecycles.
- **`data_architecture` — Data Architecture:** Data models, persistence, file
  formats, configuration, serialization, validation, migrations, and data
  integrity.
- **`execution_behaviour` — Execution and Operational Behavior:** Startup and
  shutdown, execution flow, scheduling, threading, async tasks, logging,
  diagnostics, fault handling, and recovery.
- **`security_reliability` — Security and Reliability:** Trust boundaries,
  authentication, authorization, input validation, secrets, failure modes,
  resilience, safety considerations, and threat models.
- **`testing_verification` — Testing and Verification:** Unit, integration,
  system, acceptance, and performance tests, coverage, mocking, platform tests,
  and requirements verification.
- **`documentation_maintainability` — Documentation and Maintainability:**
  Documentation layout, API docs, ADRs, traceability, readability,
  maintainability, technical debt, and knowledge transfer.
- **`future_evolution` — Future Evolution:** Extensibility, scalability,
  portability, compatibility, anticipated changes, architectural flexibility,
  and long-term maintenance.

## Baseline Domains — Project Integration (`category: project_integration`)

- **`build_and_project_integration` — Build, Test Wiring, and Structural
  Consistency:** How the project glues its parts together cleanly between
  scaffolding and product code. Organize this domain with three standard
  subsections:
  - `build_system_structure`: Modularity of build definitions (structured
    per-directory `CMakeLists.txt` or workspace files instead of monolithic
    build scripts at the root, clean target boundaries, and dependency glue).
  - `test_harness_integration`: Test framework integration (for example, if
    CTest or the primary test runner runs all test suites so no tests sit
    outside the harness).
  - `structural_consistency`: Consistent folder layout, file naming, file
    headers, formatting, and cross-file look-and-feel across the repository.

## Baseline Domains — Project Scaffolding (`category: project_scaffolding`)

- **`project_scaffolding` — Project Scaffolding and Agent Governance:**
  `AGENTS.md` governance rules, commit modes, agent definitions, embedded local
  skills, read-only system skills, helper scripts, Git hooks (`pre-commit`,
  `commit-msg`, `post-commit`, `pre-push`), hook installers, and scaffolding
  manifests (`.agent-scaffolding.yml`, `.editorconfig`). Organize this domain
  with three standard subsections:
  - `agent_governance`: `AGENTS.md` rules, commit modes, and subagent files.
  - `skills`: Embedded project skills and installed system skills (see below).
  - `scripts_and_git_hooks`: Helper scripts, Git hooks, installers, manifests.
- **`dev_infrastructure` — Development Infrastructure:** Repository layout,
  coding standards, CI/CD, static analysis, formatting, linting, developer
  tooling, release management, and versioning.

### Skills Subsection: Embedded Local Skills and System Skills

In `project_scaffolding` -> section `skills`, inspect both local skills and
system skills, and set `decisions[].artifact_scope` explicitly on every skill
decision:

1. **Embedded local skills** (for example `docs/skills/<name>/SKILL.md` owned by
   the target repository):
   - Set `artifact_scope.ownership: "project_local"` and `modifiable_locally:
     true`.
   - Record `skill_name`, `skill_version` (when known), and `installed_path`.
   - Equivalent `project_local` skills can use one decision unless one skill
     must have an isolated review.
   - Reviewers examine and approve direct local edits for Phase 7.
2. **System or external skills** (for example skills installed or linked under
   `.agents/skills/` or global skill directories that this project does not
   own):
   - Give each read-only `system_skill` one decision with 1:1 `skill_name` and
     `upstream_producer`. Do not put two or more system skills into one
     decision.
   - Set `artifact_scope.ownership: "system_skill"` and `modifiable_locally:
     false`.
   - Record `skill_name`, `skill_version` (when known), `installed_path` (for
     example `.agents/skills/<name>/SKILL.md`), `upstream_producer` (maintainer,
     package, or repository URL), and an optional `upstream_communication_note`.
   - **Never modify these skills locally.** Still record modification options,
     human choices, and comments in the **same canonical YAML file**. The human
     can then send approved feedback to the skill producers later.

## Project-Specific Extension Packs

Add custom domain IDs in lowercase `snake_case` when applicable, and assign
`category: project_content`, `project_integration`, or `project_scaffolding`:

### Embedded and Control Systems

- `embedded_hardware`: Board architecture, peripherals, hardware abstraction.
- `realtime_timing`: Signal flow, determinism, scheduling, interrupt handling.
- `safety_faults`: Safe states, watchdogs, memory and power constraints.

### Web Applications and Services

- `frontend_architecture`: UI structure, state store, routing, browser support.
- `backend_api`: HTTP/RPC contracts, versioning, rate limits, auth flows.
- `deployment_scaling`: Session state, containers, horizontal scaling,
  observability.

### Data and Machine Learning Systems

- `data_pipelines`: Ingestion, orchestration, lineage, schema drift handling.
- `model_lifecycle`: Training reproducibility, evaluation metrics, serving,
  rollback.

### Agent Skills and Developer CLI Tools

- `skill_portability`: Platform compatibility, token budget, progressive
  loading.
- `cli_ergonomics`: Subcommands, exit codes, machine-readable output, offline
  operation.

## Decision ID Conventions

Keep decision IDs stable across review versions (`^[A-Z][A-Z0-9_-]{2,48}$`). Use
a short domain prefix plus a zero-padded sequence number:

- Product content: `PROJ-001`, `ARCH-001`, `TECH-001`, `DES-001`, `CONC-001`,
  `DATA-001`, `EXEC-001`, `SEC-001`, `TEST-001`, `DOC-001`, `EVOL-001`.
- Project integration: `INTG-001`.
- Project scaffolding: `SCAF-001`, `DEV-001`.
- Custom domains obey the same rule (for example `HW-001`, `RT-001`, `API-001`,
  `CLI-001`).
