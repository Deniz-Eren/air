# Product Vision

## Mission

`air` supplies the Architectural and Implementation Review (AIR) agent skill.
AIR helps human project owners understand software repositories built with heavy
AI assistance. The skill examines the current architecture and shows design
choices in an interactive HTML review application. It records human decisions in
YAML and produces an authoritative specification for refactoring.

## Guiding Principles

- **Understand before change:** Keep initial reconnaissance and review
  generation read-only.
- **Independent assessment:** Separate what currently is in the code, what
  documents state, what an agent infers, what an agent recommends, and what the
  human wants.
- **Evidence first:** Support findings with verified repository paths, symbols,
  and line numbers, and record confidence explicitly.
- **Human ownership:** Let the human reviewer approve, change, defer, or reject
  each architectural decision.
- **Educational clarity:** Show concepts, trade-offs, consequences, and system
  behavior with project-specific Mermaid diagrams.
- **Iterative discovery:** Treat review expansion, freeze, handover, and
  regeneration as a primary workflow without losing earlier answers.
- **YAML as source of truth:** Generate the disposable HTML application from the
  canonical YAML specification.
- **Portable operation:** Support single-agent operation across coding platforms
  without vendor lock-in.

## Target Result

`air` keeps a continuous, traceable chain across four states. It connects the
current project, the mental model of the owner, the approved decisions, and the
verified refactoring result. The skill, schema, review files, and generated HTML
application evolve independently. Automated lifecycle tests verify the full
cycle, including a self-review of `air`.
