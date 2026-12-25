# RAAML Validation Records

This directory (`docs/70-validation/raaml/`) keeps canonical Fault Tree Analysis
(FTA) and Failure Mode and Effects Analysis (FMEA) YAML files for this project.
These YAML formats (`fta-1.0` and `fmea-1.0`) are based on OMG RAAML 1.1 through
the [`raaml`](https://github.com/Deniz-Eren/raaml) agent skill.

## Directory Layout

Keep each analysis file in a clear directory in `docs/70-validation/raaml/`:

- **`fta/<event-or-subsystem>/`:** Fault Tree Analysis (`fta-1.0`) files for
  unwanted top events, scenarios, and safety controls. Keep `TransferOut`
  subtrees in the same directory or a child `subtrees/` directory. Relative
  `TransferIn` paths then point to the target file.
- **`fmea/<component-or-subsystem>/`:** Failure Mode and Effects Analysis
  (`fmea-1.0`) files for components, failure modes, causes, effects, and RPN
  values.

## Rules for These YAML Files

- Keep all `fta-1.0` and `fmea-1.0` files closed with no added keys so `raaml
  validate` passes without errors.
- Keep AIR review metadata, per-reviewer approvals, comments, and diagram
  element links in `docs/70-validation/air/` (`raaml_analyses[]`), not in RAAML
  YAML files.
- Do not write that `raaml` or `air` has conformance or compliance with the OMG
  RAAML specification. Record that `raaml` is based on OMG RAAML 1.1.

## Necessary Skills for These Files

Use the **`raaml`** and **`air`** agent skills together for these files:

- **RAAML validation and diagrams:** Use the `raaml` skill (`raaml validate` and
  `raaml diagram`) to validate `fta-1.0` and `fmea-1.0` YAML files and generate
  layered HTML and SVG diagrams.
- **AIR review integration:** Use the `air` skill to start on-demand `raaml_fta`
  and `raaml_fmea` expansion requests. Connect canonical YAML files in
  `docs/70-validation/raaml/` to `raaml_analyses[]` in
  `docs/70-validation/air/`. Generate disposable HTML output in `build/air/` and
  `build/air/raaml/`.
