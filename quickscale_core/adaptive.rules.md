---
domain: quickscale_core
merge_strategy: append
---

# Shared
- Source lives at quickscale_core/src/quickscale_core/.
- This is the scaffolding engine. Changes here affect the output of every generated project.
- Template changes require regeneration testing — verify that a fresh plan/apply cycle
  produces valid output.
- Tests live at quickscale_core/tests/.

# Adaptive
[include](#shared)

# Plan
[include](#shared)

# Codebase Discovery
[include](#shared)

# External Research
[include](#shared)

# Implement
[include](#shared)
- Template edits in `quickscale_core/src/quickscale_core/generator/` affect generated-project output. Treat template changes as user-facing contract changes.

# Quality Gate
[include](#shared)
- Tier commands for this domain (see `docs/technical/validation_policy.md#validation-tiers`):
  `change` — `make check-change T=quickscale_core/tests/<file-or-node>`;
  `task` — `make check-task`; `release` — `make check-release`.
- A template change under `src/quickscale_core/generator/` is user-facing generated-project output: it escalates to `task` plus the generated-project lane, not to `release` by itself, and verifies generated project structure against `docs/technical/generated_project_structure.md`.

# Change Review
[include](#shared)
