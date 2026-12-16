# Components — APP

Domain `APP`: White-box component specifications for the disposable, offline
HTML5 templates and generator CLI.

```{comp} Offline HTML5 templates and generator for the review application
---
id: COMP_APP_0001
status: active
refines: ARC_APP_0001, ICD_APP_0001
satisfies: SWR_APP_0001, SWR_APP_0002, SWR_APP_0003, SWR_APP_0004, SWR_APP_0005
traces: ADR_0005, ADR_0007, ADR_0008, ADR_0009, ADR_0010
---

`tools/air/generate_app.py` and `assets/templates/app/` satisfy
{need}`ARC_APP_0001`. The generator checks canonical YAML (with `--repo`
evidence checks when `--repo` is set and `--skip-validate` is not set) and scans
tokens with `yaml.scan()` to reject `&`, `*`, `<<`, `!`, and multi-document
files. It shows notices for Mermaid headers not in `mermaid-offline.js` (and
stops on `--strict-app`), reads Git reviewer `{ name, email }`, and writes
disposable browser assets into `build/air/`. Its CLI writes output paths
relative to `<target>` (or `~`) and does not write absolute paths below `$HOME`.

The client application draws Mermaid diagrams offline, preselects the current
implementation separately from recommendations, and segregates
`project_content`, `project_integration`, and `project_scaffolding`. It shows
feedback notices for read-only system skills and supports multi-reviewer
approvals, comments, and freeze edit locks. It also supports `AIR-EXP-*`
drill-down requests, offline `code_walkthroughs`, and YAML outputs into
`docs/70-validation/air/`.
```
