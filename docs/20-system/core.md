# System and Software Requirements — CORE

Domain `CORE`: Core AIR agent skill methodology, reconnaissance rules, and
repository traceability verification.

```{sys} Deliver AIR as a portable modular agent skill
:id: SYS_CORE_0001
:status: active

The AIR skill must run read-only repository reconnaissance and independent
architectural assessment across software projects and AI coding platforms.
```

```{swr} Separate skill entry point from modular references
:id: SWR_CORE_0001
:status: active
:derives: SYS_CORE_0001

The AIR skill must separate the primary skill instructions from modular
workflow, taxonomy, schema, and template reference files for
{need}`SYS_CORE_0001`.
```

```{swr} Segregate content, integration, and scaffolding in taxonomy
:id: SWR_CORE_0004
:status: active
:derives: SYS_CORE_0001
:traces: ADR_0010

The AIR taxonomy and schema must segregate `project_content`,
`project_integration` (build modularity, test runner wiring, and structural
consistency), and `project_scaffolding` (`AGENTS.md`, skills, scripts, Git
hooks, and tooling) domains for {need}`SYS_CORE_0001`. Inside
`project_scaffolding`, a `skills` subsection and `decisions[].artifact_scope`
must separate local modifiable skills from read-only system skills (such as
`.agents/skills/`). Choices and comments for read-only system skills must stay
in the same YAML file for upstream skill producers.
```

````{sys} Maintain automated docs-as-code traceability
:id: SYS_CORE_0002
:status: active

The `air` repository must validate links, statuses, tags, and in-code
traceability markers automatically during default documentation generation.

```{swr} Audit exported traceability models
:id: SWR_CORE_0002
:status: active
:derives: SYS_CORE_0002

The traceability auditor must verify link symmetry, allowed link pairs,
verification coverage, and domain or decision filenames for
{need}`SYS_CORE_0002`.
```

```{swr} Scan source files for in-code traceability tags
:id: SWR_CORE_0003
:status: active
:derives: SYS_CORE_0002

The tag scanner must extract comment-anchored `need::` tags from tracked source
and test files and enforce prefix rules for {need}`SYS_CORE_0002`.
```
````
