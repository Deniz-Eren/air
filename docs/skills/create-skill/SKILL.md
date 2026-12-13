---
name: create-skill
description: >
  Make a new agent skill in this project. Obey the Agent Skills specification.
  Use this skill when you add a new tool, a new workflow, or a new task to
  docs/skills/.
---

# Make a Skill

## Before you start

1. Look at `docs/skills/`. Make sure that no current skill has the same task.
2. If the new skill shares more than 30 percent of its instructions with a
   current skill, extend that skill.

## Steps

1. **Name the skill:** Use 1 to 64 characters (lowercase letters, digits, and
   single hyphens). Do not put a hyphen at the start or end. The directory name
   must match `name`.
2. **Write the description:** Use 1 to 1024 characters. Tell what the skill does
   **and** when to use it.
3. **Make `docs/skills/<name>/SKILL.md`:**

   ```markdown
   ---
   name: <name>
   description: <what it does>. Use when <trigger>.
   ---

   # <Title>

   <Short instructions for an agent. Keep the body under 500 lines.>
   ```

4. **Add support files if necessary:** Put executables in `scripts/`, extra
   reference files in `references/`, and templates in `assets/`. Link to them
   from the skill directory. Keep references one level deep.
5. **Validate:** Make sure that `name` matches the directory, the frontmatter is
   valid YAML, and the description obeys the length limit.
6. **Register the skill:** Add the skill to
   [docs/00-overview/context.md](../../00-overview/context.md) and to the skill
   index in [README.md](../../../README.md). Add an entry to
   [CHANGELOG.md](../../../CHANGELOG.md) in `## [Unreleased]`. Then commit (see
   the [git skill](../git/SKILL.md)).

## Reference

- Specification: [references/SKILLS.mdx](references/SKILLS.mdx)
