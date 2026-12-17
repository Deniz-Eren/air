# air

Architectural and Implementation Review (AIR) agent skill that examines,
explains, and specifies software projects. It stores canonical review YAML in
`docs/70-validation/air/` and builds a disposable offline HTML application in
`build/air/`.

## On-Demand RAAML Expansions

Initial reviews stay architectural with no default Fault Tree Analysis (FTA) or
Failure Mode and Effects Analysis (FMEA). When reviewers submit `raaml_fta` or
`raaml_fmea` expansion requests, AIR uses the `raaml` skill (based on OMG RAAML
1.1, with no statement of conformance). Closed `fta-1.0` and `fmea-1.0` YAML
files stay in clear directories in `docs/70-validation/raaml/`. Diagram element
links stay in `docs/70-validation/air/` (`raaml_analyses[].element_links[]`),
and disposable offline diagrams in HTML go to `build/air/raaml/`.

## Commands

```bash
cmake --build build
ctest --test-dir build --output-on-failure
```

## Development Environment

```bash
python3 -m venv .venv
```

For setup and activation steps, see the [dev-environment
skill](docs/skills/dev-environment/SKILL.md).

## Documentation

- [SKILL.md](SKILL.md): Distributable AIR skill instructions and lifecycle
- [AGENTS.md](AGENTS.md): Governance for AI agents (commit mode, git protocol,
  and pre-commit checklist)
- [lifecycle sample](assets/examples/lifecycle/README.md): Eight-phase lifecycle
  sample (`pulse-telemetry`)
- [RAAML lifecycle sample](assets/examples/raaml-lifecycle/README.md): On-demand
  RAAML FTA and FMEA lifecycle sample (`pulse-telemetry-raaml`)
- [docs/00-overview/context.md](docs/00-overview/context.md): System overview,
  repository layout, and integration points
- [docs/10-product/vision.md](docs/10-product/vision.md): Product mission,
  guiding principles, and target result
- [docs/records/CONVENTIONS.md](docs/records/CONVENTIONS.md): File naming,
  source text rules, STE rules, and copyright headers
- [docs/README.md](docs/README.md): Traceability contributor guide
- Skills:
  - [cmake](docs/skills/cmake/SKILL.md)
  - [create-skill](docs/skills/create-skill/SKILL.md)
  - [dev-environment](docs/skills/dev-environment/SKILL.md)
  - [git](docs/skills/git/SKILL.md)
  - [keepachangelog](docs/skills/keepachangelog/SKILL.md)
  - [pytest](docs/skills/pytest/SKILL.md)
  - [ruff](docs/skills/ruff/SKILL.md)
  - [state-management](docs/skills/state-management/SKILL.md)

## License

The MIT License governs this project. See [LICENSE.md](LICENSE.md).

Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>

For third-party attributions, see
[docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md).
