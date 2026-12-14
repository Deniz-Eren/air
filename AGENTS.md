# AI Agent Governance

This file has the highest authority for AI agents that operate in **air**. The
skill files in [docs/skills/](docs/skills/) hold the full procedures. This file
links to them and does not copy their content.

---

## Commit Mode

`operations.commit_mode` in `.agent-scaffolding.yml` is the single source of
truth for the commit mode and for commit signatures. Read the mode from that
file. The [git skill](docs/skills/git/SKILL.md) specifies the behavior of each
mode. This file does not copy those rules.

---

## Predict -> Act -> Audit -> Verify

1. **Predict:** Examine the task, plan the steps, and find possible failures
   before you act.
2. **Act:** Do the planned steps. Stage new files (`git add -N`) before checks
   so `tag_scan.py` includes them.
3. **Audit (before you close a `TSK_` or commit):** Map each mandatory clause to
   exact code and a falsifiable test. Split deferred work into a new open
   `TSK_`. Run a read-only adversarial audit with
   [docs/agents/review.md](docs/agents/review.md) through a `review` subagent
   with a fresh context. Give the subagent only the active `TSK_` ID, canonical
   specification paths, and changed file paths (never author rationale,
   summaries, or re-audit claims). Use a self-audit only when the host platform
   has no subagent tool.
4. **Verify:** Run `scripts/formatter-agent.sh` and `scripts/build-agent.sh` (or
   their subagents), confirm `FORMAT: PASS`, `BUILD: PASS`, and `REVIEW: PASS`,
   then make one atomic commit.

If audit or verification fails, return to Act, repair the defect, and re-run
until all checks pass. Do not start the next phase until the current phase
passes.

---

## Failure Modes

| Failure | Step | If it continues |
| --- | --- | --- |
| Build fails | Fix scaffolding and rebuild. | Stop after 3 tries. Ask human. |
| Test fails | Repair cause and retest. | Stop after 3 tries. Ask human. |
| Bad config | Drop 1 setting, test, log ADR. | Use empty config. Log unknown. |
| Missing tool | Note in skill and log ADR. | None. |
| Git conflict | Fetch, resolve, and retry. | Ask human. |
| Token limit | Summarize and link files. | None. |

---

## Boundaries for CLI Commands

| Command | Permitted | Approval necessary |
| --- | --- | --- |
| Read files and run `--version` checks | Yes | No |
| Run build, test, formatter, and hook scripts | Yes | No |
| Commit changes | Obey `.agent-scaffolding.yml` | No |
| Install project dependencies in `.venv` | Yes | No |
| Install system packages | No | Yes |
| Erase project files | No | Yes |
| Change IMMUTABLE documents | No | Not permitted |
| Push to a remote | No | Yes |

**Build Agent First:** Delegate all build, test, and format runs to the
subagents in [docs/agents/](docs/agents/). If the platform has no subagents, run
the scripts and report only the summary line and failures.

---

## Token and Context Management

- Load a skill only when necessary for the task.
- Link to skill files and documents. Do not copy their content.
- Give a summary of earlier context. Do not state it again.
- Read related files in one batch.
- Write `~` or `$HOME`. Do not write an absolute home path.

---

## Git Protocol

Read the identity from `.agent-scaffolding.yml` (`identity.git_author_name`,
`identity.git_author_email`). The value `current_user` means the current git
identity (`git config user.name`, `git config user.email`). Give the identity
inline for each commit. Do not change git config:

```bash
git -c user.name="<name>" -c user.email="<email>" commit -F <message-file>
```

Each commit message obeys Conventional Commits. Put an empty line at the end
before an `Assisted-by:` footer. Name the agent and model **of the current
session**, and do not copy them from earlier commits:

```text
<type>[scope]: <description>

Assisted-by: <AgentName>:<Model> [+ <Tool> ...]
```

In HITL mode, stop before each commit and print `WAITING FOR GPG SIGNATURE`. Run
`scripts/install-git-hooks.sh` one time on each repository instance to install
the `pre-commit` and `commit-msg` hooks. Verify whether hooks are installed
first (`scripts/install-git-hooks.sh --check`). Do not bypass hooks with
`--no-verify`. For the full procedure, see the [git
skill](docs/skills/git/SKILL.md).

---

## Pre-Commit Checklist

Before each commit, make sure that:

- [ ] Git hooks are installed (`scripts/install-git-hooks.sh`), and `pre-commit`
      and `commit-msg` pass
- [ ] Read-only adversarial audit completed with a fresh-context subagent from
      [docs/agents/review.md](docs/agents/review.md) (`REVIEW: PASS`)
- [ ] The commit message obeys Conventional Commits and has `Assisted-by:`
- [ ] CMake compilation, CTest traceability checks, pytest, and static analysis
      pass
- [ ] The Ruff formatter reports no findings
- [ ] [docs/records/TASKS.md](docs/records/TASKS.md) and
      [docs/records/HISTORY.md](docs/records/HISTORY.md) are current
- [ ] [CHANGELOG.md](CHANGELOG.md) has an entry in `## [Unreleased]`
- [ ] Each new decision has a file in
      [docs/30-architecture/adr/](docs/30-architecture/adr/),
      [docs/10-product/bdr/](docs/10-product/bdr/), or
      [docs/00-overview/wdr/](docs/00-overview/wdr/)
- [ ] [docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md) lists each new
      third-party component
- [ ] All new and changed source files have Doxygen or copyright headers from
      [docs/records/CONVENTIONS.md](docs/records/CONVENTIONS.md)
- [ ] All changed documentation obeys STE with `ste-writing-skill`
- [ ] No IMMUTABLE document changed

For the update procedures, see the [state-management
skill](docs/skills/state-management/SKILL.md).

---

## Rules for This Project

- **Layered traceability layout:** Keep product vision in
  [docs/10-product/vision.md](docs/10-product/vision.md), system context in
  [docs/00-overview/context.md](docs/00-overview/context.md), decisions in
  per-ID files, and records in [docs/records/](docs/records/)
  ([ADR_0002](docs/30-architecture/adr/ADR_0002.md)).
- **STE documentation:** Write all project documents in STE with
  `ste-writing-skill` and do a manual STE check in addition to automated scans
  ([CNV_0005](docs/records/CONVENTIONS.md)).
- **Adversarial review:** Before you close a `TSK_` or commit substantial
  changes, run a fresh-context read-only review with
  [docs/agents/review.md](docs/agents/review.md)
  ([WDR_0002](docs/00-overview/wdr/WDR_0002.md)).
- **Source text rules:** Obey the 80-column limit, greedy prose packing, and
  Doxygen file headers in `.editorconfig` and `.docs-traceability-setup.yml`
  ([CNV_0002](docs/records/CONVENTIONS.md),
  [CNV_0003](docs/records/CONVENTIONS.md)).
- **Mermaid flowchart direction:** Select flowchart direction to keep horizontal
  boxes to a minimum in the HTML column. Use `flowchart TD` (with `direction
  TB`) for narrow or deep diagrams (at most 3 parallel nodes in one rank, or
  width <= depth). Use `flowchart LR` for shallow, wide diagrams (4 or more
  parallel nodes in one rank and depth <= 3). Divide long node text with
  `<br/>`. Put parallel nodes that are not connected into a vertical sequence in
  `TD` subgraphs with `~~~`. Do not put temporary test or item counts in
  diagrams.
