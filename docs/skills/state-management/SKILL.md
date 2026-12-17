---
name: state-management
description: >
  Procedures to update air project records and decisions in docs/records/,
  docs/30-architecture/adr/, docs/10-product/bdr/, docs/00-overview/wdr/,
  docs/THIRD-PARTY-NOTICES.md, and CHANGELOG.md. Use this skill before each
  commit, when you finish a task, record a decision, or add a third-party
  dependency.
---

# State Management

`air` keeps state records in the layered Sphinx-Needs model in `docs/`. Do not
erase earlier entries or use IDs again. Write dates in ISO format
(`YYYY-MM-DD`).

## Tasks, Roadmap, and History

- **Add a task:** Add a `{task}` directive with the next 4-digit `TSK_<NNNN>` ID
  in [docs/records/TASKS.md](../../records/TASKS.md). Put it in importance
  sequence with `:status: open` or `:status: in_progress` and `:traces:` links.
- **Add a roadmap item:** Add a `{roadmap}` directive with the next `RDM_<NNNN>`
  ID in [docs/records/ROADMAP.md](../../records/ROADMAP.md).
- **Complete or cancel an entry:** Move the entry with no ID changes from
  `TASKS.md` or `ROADMAP.md` to the top of
  [docs/records/HISTORY.md](../../records/HISTORY.md). Set `:status: done` or
  `:status: cancelled` and record the completion date in its body.
- **Task files:** You can keep a task file in `docs/records/tasks/TSK_<NNNN>.md`
  with YAML frontmatter (`id`, `status`, `created`, and `updated`). `TASKS.md`
  and `HISTORY.md` record the primary status. When the task status changes,
  update `status` (`open`, `in_progress`, `done`, or `cancelled`) and `updated`
  in the task file.
- Normative items (`sys`, `swr`, `arc`, `icd`, `comp`, `ver`, decisions, and
  conventions) must not trace `TSK_` or `RDM_` IDs.

## Decisions (ADR, BDR, WDR)

Add one file for each significant decision:

- Architecture decision: `docs/30-architecture/adr/ADR_<NNNN>.md` (`{adr}`)
- Business decision: `docs/10-product/bdr/BDR_<NNNN>.md` (`{bdr}`, must set
  `:drives:` or `:governs:`)
- Workflow decision: `docs/00-overview/wdr/WDR_<NNNN>.md` (`{wdr}`, sets
  `:governs:`)

1. Find the highest number for that decision prefix and add 1.
2. Make `<ID>.md` with `:id: <ID>`, `:status: accepted`, and sections `##
   Context`, `## Decision`, `## Rejected alternatives`, and `## Consequences`.
3. To supersede an earlier decision, add `:supersedes: <OLD_ID>` on the new
   record and change the earlier record to `:status: superseded`.

## Conventions

Edit standing rules in position in
[docs/records/CONVENTIONS.md](../../records/CONVENTIONS.md) (`CNV_<NNNN>`).
Trace each convention to its initial decision. Retire earlier conventions with
`:status: obsolete`.

## CHANGELOG.md

Obey the [keepachangelog skill](../keepachangelog/SKILL.md). Add important
changes at the top of the applicable category in `## [Unreleased]` of
[CHANGELOG.md](../../../CHANGELOG.md).

## THIRD-PARTY-NOTICES.md

Update [docs/THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) when you add
a third-party file, dependency, or build tool. Write a short summary with the
source URL and license type. Do not copy full license text.

## Before each commit

1. Update `docs/records/TASKS.md` and `docs/records/HISTORY.md`.
2. Update `CHANGELOG.md` in `## [Unreleased]`.
3. Add a decision file (`ADR_`, `BDR_`, or `WDR_`) for each new decision.
4. Update `docs/THIRD-PARTY-NOTICES.md` for each new third-party component.
5. Make sure that all new and changed source files have Doxygen or copyright
   headers from [docs/records/CONVENTIONS.md](../../records/CONVENTIONS.md).
