# RAAML Expansion Lifecycle Sample (`pulse-telemetry-raaml`)

This directory holds a self-contained end-to-end AIR sample with on-demand Fault
Tree Analysis (`raaml_fta`) and Failure Mode and Effects Analysis (`raaml_fmea`)
expansions. The RAAML YAML files use the
[`raaml`](https://github.com/Deniz-Eren/raaml) agent skill (based on OMG RAAML
1.1, with no statement of conformance).

## Directory Layout

- **`src/telemetry/`:** Sample C++20 and Python source files
  ([queue.cpp](src/telemetry/queue.cpp) and
  [storage_writer.py](src/telemetry/storage_writer.py)) cited by AIR decisions
  and RAAML element links.
- **`docs/70-validation/raaml/`:** Closed canonical RAAML YAML files in clear
  directories with [index.md](docs/70-validation/raaml/index.md):
  - `fta/data-loss/data-loss.yaml`: Closed `fta-1.0` tree with an `INHIBIT`
    backpressure control gate (`barrier-gate`).
  - `fta/data-loss/subtrees/queue-overflow.yaml`: Closed `fta-1.0` `transferOut:
    true` subtree linked through `TransferIn`.
  - `fmea/storage-writer/storage-writer.yaml`: Closed `fmea-1.0`
    `LossOfFunction` analysis with current RPN `0.48` and previous RPN `2.7`.
- **`docs/70-validation/air/`:** Canonical AIR review YAML files with
  [index.md](docs/70-validation/air/index.md):
  - [v1.0-frozen.yaml](docs/70-validation/air/v1.0-frozen.yaml): Frozen
    architectural review with pending `AIR-EXP-001` (`raaml_fta`) and
    `AIR-EXP-002` (`raaml_fmea`).
  - `v1.0-handover-manifest.yaml`: Handover manifest with RAAML regeneration
    instructions.
  - [v1.1-regenerated.yaml](docs/70-validation/air/v1.1-regenerated.yaml):
    Regenerated v1.1 review with preserved v1.0 answers and validated RAAML
    references.
  - [v1.1-approved.yaml](docs/70-validation/air/v1.1-approved.yaml): Approved
    and hash-sealed specification with RAAML YAML and component SHA-256
    fingerprints.
- **[v1.0-to-v1.1-patch.yaml](v1.0-to-v1.1-patch.yaml):** Evolution patch kept
  outside `docs/70-validation/air/` so every non-manifest YAML file in
  `docs/70-validation/air/` obeys the AIR Review YAML schema. It adds
  `AIR-RAAML-001` and `AIR-RAAML-002` with `element_links[]`.

## Reproduction Commands

Start these commands from the root of the `air` repository:

```bash
SAMPLE=assets/examples/raaml-lifecycle
AIR="$SAMPLE/docs/70-validation/air"

# Validate closed RAAML YAML files and AIR review YAML files
scripts/air-python tools/air/raaml_integration.py validate \
  docs/70-validation/raaml/fta/data-loss/data-loss.yaml \
  --repo "$SAMPLE" --expected-type fta
scripts/air-python tools/air/raaml_integration.py validate \
  docs/70-validation/raaml/fmea/storage-writer/storage-writer.yaml \
  --repo "$SAMPLE" --expected-type fmea
scripts/air-python scripts/validate_review.py \
  "$AIR/v1.1-regenerated.yaml" --previous "$AIR/v1.0-frozen.yaml" \
  --repo "$SAMPLE"
scripts/air-python scripts/validate_review.py \
  "$AIR/v1.1-approved.yaml" --strict-completion --repo "$SAMPLE"

# Generate offline HTML with linked RAAML diagrams in build/air-raaml-sample/
scripts/air-python tools/air/generate_app.py \
  "$AIR/v1.1-regenerated.yaml" --repo "$SAMPLE" \
  --output build/air-raaml-sample --strict-app

# Run Phase 6 checks, Section 15 RAAML report, and Phase 7 preflight
scripts/air-python tools/air/handover_review.py check \
  "$AIR/v1.1-approved.yaml" --strict-completion --repo "$SAMPLE"
scripts/air-python tools/air/handover_review.py report \
  "$AIR/v1.1-approved.yaml" --repo "$SAMPLE"
scripts/air-python tools/air/handover_review.py preflight \
  "$AIR/v1.1-approved.yaml" --repo "$SAMPLE"
```
