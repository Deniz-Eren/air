# air

Architectural and Implementation Review (AIR) agent skill for examining,
understanding, and specifying software projects.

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

- [AGENTS.md](AGENTS.md): Governance for AI agents (commit mode, git protocol,
  and pre-commit checklist)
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
