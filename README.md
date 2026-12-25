# air

Architectural and Implementation Review (AIR) agent skill examines existing
software repositories, explains their architecture, and records explicit human
decisions in a versioned YAML specification. It builds a disposable offline HTML
review application in `build/air/` so a human owner can review the system and
approve decisions before refactoring.

AIR is designed for software projects that had substantial AI assistance. It
reverses conventional AI-assisted development: the agent first reconstructs and
explains what exists, then the human selects what will change.

## Relationship to `docs-traceability-setup`

AIR acts as a natural extension to the
[docs-traceability-setup](https://github.com/Deniz-Eren/docs-traceability-setup)
skill. That skill uses the layered documentation folders `docs/00-overview/`
through `docs/60-verification/`. AIR continues that layout with
`docs/70-validation/` so review and approval YAML files integrate with the
folder structure and Sphinx-Needs traceability model of
`docs-traceability-setup`.

## What AIR Does

- **Read-only discovery:** Examines source code, build files, tests, CI, and
  documentation without editing the target repository.
- **Independent assessment:** Separates the current implementation, documented
  intent, inferred rationale, independent recommendation, and human decision.
- **Evidence-based findings:** Cites repository paths, symbols, and line ranges,
  and tags confidence as `verified`, `documented`, `inferred`, or `unknown`.
- **Interactive review:** Generates a self-contained offline HTML application
  for reviews with explanations, trade-offs, and Mermaid diagrams.
- **Durable specification:** Keeps canonical review and approval YAML in
  `docs/70-validation/air/` of the target repository. The HTML application is
  disposable output.
- **Evolution and handover:** Supports expansion requests, review freeze,
  regeneration without answer loss, approval sealing, and conformance checks.

The skill runs the eight-phase lifecycle in [SKILL.md](SKILL.md):

1. Project reconnaissance (read-only)
2. Independent architectural assessment
3. Review YAML and HTML generation
4. Human review in the HTML application
5. Review evolution and regeneration
6. Review completion and approval
7. Refactoring handover
8. Implementation conformance verification

## Requirements

- A coding agent that supports Agent Skills (`SKILL.md`).
- Git.
- A modern desktop browser for the offline HTML review application.
- Optional: Node.js for strict Mermaid diagram content checks.
- Optional: the [`raaml`](https://github.com/Deniz-Eren/raaml) skill (based on
  OMG RAAML 1.1, with no statement of conformance) for on-demand Fault Tree
  Analysis (FTA) and Failure Mode and Effects Analysis (FMEA) expansions.

## Quick Start

Install the skill in your local `.agents/skills/` folder. Run this command from
the root of the repository that you want to review:

```bash
mkdir -p .agents/skills
git clone https://github.com/Deniz-Eren/air.git .agents/skills/air
```

If you do not want the full repository, copy [SKILL.md](SKILL.md),
[references/](references/), [assets/](assets/), [scripts/](scripts/), and
[tools/air/](tools/air/) into `.agents/skills/air/`.

Ask your agent to review the repository, for example:

```text
Run an AIR review on this repository and generate the HTML app.
```

The agent writes canonical review YAML to `docs/70-validation/air/` and
generates the offline review application in `build/air/`. Open
`build/air/index.html` in a browser, review each decision, record comments and
approvals, and save the updated YAML back into `docs/70-validation/air/`.

## Target Repository Layout

AIR separates enduring specifications from disposable presentation output:

- **`docs/70-validation/air/`:** Canonical review, approval, and handover YAML
  files and `index.md`.
- **`docs/70-validation/raaml/`:** Optional on-demand FTA and FMEA YAML files in
  `fta/` and `fmea/` directories.
- **`build/air/`:** Disposable offline HTML application, CSS, JavaScript, and
  assets.
- **`build/air/raaml/`:** Optional standalone offline RAAML HTML diagrams.

## On-Demand RAAML Expansions

Initial reviews stay architectural with no default Fault Tree Analysis (FTA) or
Failure Mode and Effects Analysis (FMEA). When reviewers submit `raaml_fta` or
`raaml_fmea` expansion requests, AIR uses the
[`raaml`](https://github.com/Deniz-Eren/raaml) skill (based on OMG RAAML 1.1,
with no statement of conformance). Closed `fta-1.0` and `fmea-1.0` YAML files
stay in clear directories in `docs/70-validation/raaml/`. Diagram element links
stay in `docs/70-validation/air/` (`raaml_analyses[].element_links[]`), and
disposable offline diagrams in HTML go to `build/air/raaml/`.

## Skill Package Contents

The distributable skill consists of these paths:

- [SKILL.md](SKILL.md): Main skill instructions and lifecycle.
- [references/](references/): Detailed methodology, workflows, taxonomy, schema,
  questionnaire design, evolution, handover, and known limitations.
- [assets/](assets/): JSON Schema, starter template, HTML application templates,
  hooks, and complete lifecycle examples.
- [scripts/](scripts/): `air-python` launcher, review validator, and hooks.
- [tools/air/](tools/air/): CLI tools for review generation, evolution, merging,
  approval verification, RAAML integration, and handover.

The [docs/](docs/) directory holds traceability documentation for the `air`
project itself. Those files are not instructions for target repositories.
`AGENTS.md` holds governance for AI agents that develop `air`. You do not need
it to use the skill.

## Examples

- [sample-review.yaml](assets/examples/sample-review.yaml): Single-file sample
  review that shows the schema and decision structure.
- [lifecycle sample](assets/examples/lifecycle/README.md): Complete eight-phase
  lifecycle sample (`pulse-telemetry`) with reproduction commands.
- [RAAML lifecycle sample](assets/examples/raaml-lifecycle/README.md): On-demand
  RAAML FTA and FMEA lifecycle sample (`pulse-telemetry-raaml`).

## Learn More

- [SKILL.md](SKILL.md): Distributable AIR skill instructions and lifecycle
- [references/](references/): Skill reference documents
- [air-review.schema.json](assets/schemas/air-review.schema.json):
  Machine-readable AIR Review YAML schema
- [docs/00-overview/context.md](docs/00-overview/context.md): System overview,
  repository layout, and integration points
- [docs/10-product/vision.md](docs/10-product/vision.md): Product mission,
  guiding principles, and target result
- [CHANGELOG.md](CHANGELOG.md): Important changes to `air`

## License

The MIT License governs this project. See [LICENSE.md](LICENSE.md).

Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>

For third-party attributions, see
[docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md).
