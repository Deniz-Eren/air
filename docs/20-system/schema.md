# System and Software Requirements — SCHEMA

Domain `SCHEMA`: Canonical YAML specification for AIR reviews, machine-readable
JSON Schema, and automated integrity validation.

```{sys} Define a formal versioned AIR YAML specification
:id: SYS_SCHEMA_0001
:status: active

AIR must store project findings, evidence, alternatives, recommendations, human
decisions, uncertainties, and evolution history in a canonical YAML model.
```

```{swr} Validate AIR YAML reviews with a machine-readable schema
:id: SWR_SCHEMA_0001
:status: active
:derives: SYS_SCHEMA_0001

AIR must validate review YAML files against a versioned JSON Schema and verify
identifier uniqueness, referential integrity, and state rules for
{need}`SYS_SCHEMA_0001`.
```

```{swr} Enforce standardized schema and approval traceability across projects
:id: SWR_SCHEMA_0002
:status: active
:derives: SYS_SCHEMA_0001
:traces: ADR_0006

AIR must reject unlisted core fields across projects for
{need}`SYS_SCHEMA_0001`. Frozen or approved reviews must include per-approval
reviewer identity, `decided_at`, `approved_in_version`, `commit_ref`, and
verified `content_sha256` digests.
```

```{swr} Store canonical review YAML and index in docs/70-validation/air/
:id: SWR_SCHEMA_0003
:status: active
:derives: SYS_SCHEMA_0001
:traces: ADR_0007

AIR must make `docs/70-validation/air/` and `docs/70-validation/air/index.md` in
each target project for {need}`SYS_SCHEMA_0001`. All canonical AIR review and
approval YAML files must stay in `docs/70-validation/air/`. The `index.md` file
must tell what the YAML files hold and name the `air` skill.
```

```{swr} Record per-approval and per-comment reviewer identity and fingerprints
:id: SWR_SCHEMA_0004
:status: active
:derives: SYS_SCHEMA_0001
:traces: ADR_0009, ADR_0011

AIR must record `{ name, email }` on every entry in `review.approvals[]` for
{need}`SYS_SCHEMA_0001`. It must also record `{ name, email }` in per-item
`approvals[]` and `comments[]` arrays on decisions, walkthroughs, and
annotations. The schema must support SHA-256 fingerprints on approved items and
cited source targets.
```
