# System Context

`air` is the repository for the Architectural and Implementation Review (AIR)
agent skill. AIR examines target software repositories in read-only mode and
assesses their architecture independently. It stores canonical review and
approval YAML files in `docs/70-validation/air/` and generates disposable HTML
pages for reviews in `build/air/` of the target project.

## External Actors

- **Human project owner:** Reviews the discovered architecture in the generated
  HTML application, approves decisions, and submits expansion requests.
- **Review AI agent:** Runs reconnaissance, independent architectural
  assessment, questionnaire generation, and review regeneration.
- **Refactoring AI agent:** Reads the approved AIR YAML specification, prepares
  an implementation plan, and refactors the target repository.
- **Target software repository:** Supplies source code, configuration, tests,
  and documentation for examination.

## Repository Layout

The repository separates governance, traceability documentation, Sphinx build
configuration, automation scripts, and tests:

```text
air/
├── AGENTS.md
├── CHANGELOG.md
├── CMakeLists.txt
├── LICENSE.md
├── README.md
├── SKILL.md
├── .agent-scaffolding.yml
├── .docs-traceability-setup.yml
├── .editorconfig
├── .agents/skills -> ../docs/skills
├── assets/
│   ├── examples/
│   ├── schemas/
│   └── templates/
├── config/sphinx/
├── docs/
│   ├── 00-overview/
│   ├── 10-product/
│   ├── 20-system/
│   ├── 30-architecture/
│   ├── 40-interfaces/
│   ├── 50-components/
│   ├── 60-verification/
│   ├── 70-validation/
│   │   └── air/
│   ├── records/
│   ├── agents/
│   └── skills/
├── references/
├── scripts/
├── tests/
│   ├── app/
│   ├── core/
│   ├── evolution/
│   ├── handover/
│   ├── schema/
│   └── traceability/
└── tools/
    ├── air/
    └── traceability/
```

## Integration Points

- **Pre-existing bootstrap record:**
  `docs/records/bootstrap/inception-prompt.md` holds the immutable inception
  brief for AIR.
- **Agent skill discovery:** `.agents/skills` links to `docs/skills/` for
  project-local workflow skills.
- **Traceability targets:** `CMakeLists.txt` and `docs/CMakeLists.txt` run
  Sphinx HTML generation, JSON model generation, and CTest checks into
  `build/docs/`.
- **Distributable skill:** `SKILL.md`, `references/`, `assets/`, `scripts/`, and
  `tools/air/` form the portable AIR skill. `AGENTS.md` and `docs/` govern
  development of `air` itself.
- **Build, format, and review automation:** `docs/agents/build.md` and
  `docs/agents/format-validator.md` delegate checks to `scripts/build-agent.sh`
  and `scripts/formatter-agent.sh`. `docs/agents/review.md` runs a fresh-context
  read-only adversarial review before commits.
