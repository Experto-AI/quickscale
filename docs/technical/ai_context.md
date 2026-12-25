# AI Context Baseline

Compact, derived baseline every AI role shares. It never overrides its sources: on any conflict
the owning document wins immediately and this file is corrected.

## Authority Order

1. [decisions.md](./decisions.md): repo-wide policy, tie-breakers, prohibitions; its
   [§ Document Responsibilities](./decisions.md#document-responsibilities) names the owner of every
   topic and marks the authoritative (**A**) documents.
2. The core **A** companions (the map lists the rest): [implementation_contract.md](./implementation_contract.md) (shipped
   contract, CLI), [module_architecture.md](./module_architecture.md),
   [module_conventions.md](./module_conventions.md),
   [release_gates_policy.md](./release_gates_policy.md),
   [validation_policy.md](./validation_policy.md),
   [generated_project_structure.md](./generated_project_structure.md),
   [repository_layout.md](./repository_layout.md).
3. [docs/contrib/rules.md](../contrib/rules.md): contributor engineering rules. Stage guides in
   `docs/contrib/` apply them and never override them.

READMEs, `START_HERE.md` and contributor routers are human-first and never authoritative.

## Workflow Baseline

- `quickscale plan <project>` writes `quickscale.yml` (desired state); `quickscale apply` inside
  the project materializes it. `.quickscale/state.yml` is the sole applied-state store, written
  under an advisory lock. `quickscale status` reports drift.
- Generated projects are standalone Django projects with no settings inheritance; they import
  runtime contracts from the versioned `quickscale_core.runtime.settings` facade and pin
  `quickscale-core` in lockstep.
- Modules are embedded runtime dependencies (git subtree, `modules/<name>/`); themes are one-time
  scaffolding copied into user-owned files.

## Stack Baseline

Poetry + `pyproject.toml`, `src/` layout, Ruff (format and lint), MyPy, pytest + pytest-django +
pytest-cov, Docker, PostgreSQL only. `requirements.txt`, `setup.py`, Black and Flake8 are
prohibited.

## Validation Entry Points

Shared workflows run through `make` targets. The tier bounds the obligation
([validation_policy.md §Validation Tiers](./validation_policy.md#validation-tiers)):

| Tier | When | Command |
|---|---|---|
| `change` | one phase or one correction | `make check-change T=<path-or-node>` |
| `task` | completed plan, cross-package delta, generator-template change (generated-project lane included) | `make check-task` |
| `release` | closeout, version bump, shared build/CI/test infrastructure | `make check-release` (VERSION parity, local pre-push filter; a green hosted `verify.yml` run on the `develop` push finishes the tier) |

Scoped runs (`K=`, `ARGS=`, `make ci ONLY=/FROM=/SKIP_INSTALL=`) satisfy no tier
([§Scoping and Rerun Variables](./validation_policy.md#scoping-and-rerun-variables)).
`make retry` re-runs the last failures.

## Generated-Project Ownership

Generated projects are user-owned code. `quickscale_modules/` is maintainer-repository context,
not generated-project structure.

The generated root contains `manage.py`, `quickscale.yml`, dependency and container
files, `Makefile` and `scripts/`. `<package>/settings/` and `<package>/urls.py`
are the Django host seams; `<package>/quickscale_managed/` is regenerated and
hash-tracked. `modules/<name>/` contains embedded dependencies. `frontend/` and
`templates/` contain user-owned starter output. Marker-paired regions of the
Makefile, Compose, CI workflow and Dockerfile are managed; surrounding lines belong to the user.

## Task-specific authority (read on demand)

- **Read on demand**: [decisions-upgrades.md](./decisions-upgrades.md) — for adoption evidence, immutable contract-step identity, supersession and ownership seams.
- **Read on demand**: [module_architecture.md](./module_architecture.md) and [versioning.md](./versioning.md) — for installed-module ownership and sealed delivery; consult the module publishing procedure in [publish_procedure.md](./publish_procedure.md).
- **Read on demand**: [generated_file_ownership.md](./generated_file_ownership.md) — before editing generated outputs or managed regions.
- **Read on demand**: [plan-apply-system.md](./plan-apply-system.md) and [decisions-recovery.md](./decisions-recovery.md) — for state writes, acknowledgement, interrupted operations and recovery.
- **Read on demand**: [roadmap.md](./roadmap.md) — for ticket acceptance, dependencies, slice size, review convergence and authorized remaining cycles.
