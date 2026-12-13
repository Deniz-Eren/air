# AIR Review Domain Taxonomy

Use this extensible taxonomy during Phase 1 reconnaissance to organize review
coverage across target projects. Aim for thorough coverage of real decisions,
not an oversized questionnaire filled with trivial questions.

## Applicability Rules

- Evaluate all 11 baseline domains against `<target>`.
- Set `applicable: true` with at least one section for every relevant domain.
- Set `applicable: false` with a clear `not_applicable_reason` when a baseline
  domain does not apply to the target project.
- Add project-specific domains whenever the target has major concerns outside
  the 11 baseline domains. No core schema change is necessary.

## Baseline Domains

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
- **`dev_infrastructure` — Development Infrastructure:** Repository layout,
  coding standards, CI/CD, static analysis, formatting, linting, developer
  tooling, release management, and versioning.
- **`documentation_maintainability` — Documentation and Maintainability:**
  Documentation layout, API docs, ADRs, traceability, readability,
  maintainability, technical debt, and knowledge transfer.
- **`future_evolution` — Future Evolution:** Extensibility, scalability,
  portability, compatibility, anticipated changes, architectural flexibility,
  and long-term maintenance.

## Project-Specific Extension Packs

Add custom domain IDs in lowercase `snake_case` when applicable:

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

- `PROJ-001`, `ARCH-001`, `TECH-001`, `DES-001`, `CONC-001`, `DATA-001`,
  `EXEC-001`, `SEC-001`, `TEST-001`, `DEV-001`, `DOC-001`, `EVOL-001`.
- Custom domains obey the same rule (for example `HW-001`, `RT-001`, `API-001`,
  `CLI-001`).
