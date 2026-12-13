---
name: git
description: >
  Git conventions for air, including commit identity, Conventional Commits
  messages, Assisted-by footers, commit modes, git hooks, and branch rules. Use
  this skill when you install git hooks, make commits, write commit messages,
  tag releases, or manage branches.
---

# Git

## Commit mode

`operations.commit_mode` in `.agent-scaffolding.yml` at the project root sets
the commit mode.

| Mode | Signature | Behavior |
| --- | --- | --- |
| AUTONOMOUS | `--no-gpg-sign` | Commit without stopping. |
| HITL | Default signature | Print `WAITING FOR GPG SIGNATURE`. |

## Identity

Read the identity from `.agent-scaffolding.yml` (`identity.git_author_name`,
`identity.git_author_email`). The value `current_user` means the current user
identity (`git config user.name`, `git config user.email`). Give it inline. Do
not run `git config` to change the identity:

```bash
git -c user.name="<name>" -c user.email="<email>" commit -F <message-file>
```

In AUTONOMOUS mode, add `--no-gpg-sign`.

## Message format

Obey [Conventional Commits](references/COMMITS.md):

```text
<type>[(scope)][!]: <description>

[body]

Assisted-by: <AgentName>:<Model> [+ <Tool> ...]
```

- Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`,
  `ci`, `chore`, `revert`, `scaffold`.
- Breaking changes: Put `!` after the type, or add a `BREAKING CHANGE:` footer.
- `Assisted-by:` is mandatory for commits with AI help. Give the agent and model
  **of the current session**. Do not copy the footer from earlier commits.
- Keep subject and body lines within 80 columns (except URLs and trailers).

## Git hooks

This repository keeps tracked `pre-commit` and `commit-msg` hooks in
`scripts/hooks/`. Verify whether hooks are installed before you install them:

```bash
scripts/install-git-hooks.sh --check || scripts/install-git-hooks.sh
```

- **`scripts/hooks/pre-commit`:** Runs `scripts/formatter-agent.sh`,
  `scripts/build-agent.sh`, record header checks, relative link checks,
  placeholder checks, home-path checks, source-text checks, and STE checks
  (`ste_check.py`).
- **`scripts/hooks/commit-msg`:** Validates Conventional Commits syntax, blank
  line separation, uppercase `BREAKING CHANGE:` tokens, the `Assisted-by:`
  footer, and 80-column subject/body line length. For commits without AI help,
  set `ALLOW_NO_ASSISTED_BY=1`.

Do not use `--no-verify` to skip git hooks. Repair failures and commit again.

## Workflow

1. Make sure that git hooks are installed (`scripts/install-git-hooks.sh
   --check`). If not, run `scripts/install-git-hooks.sh`.
2. Run `git status` and stage only the files for this change.
3. Inspect the staged diff with `git diff --staged`.
4. Complete the pre-commit checklist in [AGENTS.md](../../../AGENTS.md). For
   state documents, see the [state-management
   skill](../state-management/SKILL.md).
5. Commit with the inline identity command above.
6. Do not push without clear approval from the human.

## Versions and releases

- Obey [Semantic Versioning](references/semver.md).
- Tag releases as `vX.Y.Z`. Move `## [Unreleased]` in
  [CHANGELOG.md](../../../CHANGELOG.md) into the new release section (see the
  [keepachangelog skill](../keepachangelog/SKILL.md)).

## Branches

- Protect the default branch (`main`). Make feature changes on branches from
  `main`.
- Squash-merge into `main` with a Conventional Commits message.
