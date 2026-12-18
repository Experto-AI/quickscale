---
domain: root
merge_strategy: append
---

<!-- The role inventory and the rules for changing this include graph live in docs/technical/ai_hydration_topology.md. Keep # Shared on the compact baseline. -->

# Shared

[include](docs/technical/ai_context.md)
[include](adaptive.intake.yml)

# Adaptive
[include](#shared)


# Plan
[include](#shared)
[include](docs/technical/generated_project_structure.md)
[include](docs/technical/repository_layout.md)
[include](docs/contrib/plan.md)
[include](docs/contrib/rules.md)

# Codebase Discovery
[include](#shared)
[include](docs/technical/generated_project_structure.md)
[include](docs/technical/repository_layout.md)


# External Research
[include](#shared)

# Implement
[include](#shared)
[include](docs/technical/generated_project_structure.md)
[include](docs/technical/repository_layout.md)
[include](docs/contrib/code.md)
[include](docs/contrib/rules.md)

# Quality Gate
[include](#shared)
- **Read on demand** (not inlined): [docs/technical/validation_policy.md](docs/technical/validation_policy.md) — tier, scoping and E2E detail beyond the baseline's Validation Entry Points; open the named § only when the gate question needs it.
- **Read on demand** (not inlined): [docs/contrib/testing.md](docs/contrib/testing.md) — test category decision tree, placement, DB-backed setup, exit criteria.
- **Read on demand** (not inlined): [docs/contrib/debug.md](docs/contrib/debug.md) — debugging loop and repo-specific failure-analysis commands (`make retry`, `-x`, focused reruns).
[include](docs/contrib/rules.md)

# Change Review
[include](#shared)
[include](docs/contrib/review.md)
[include](docs/contrib/rules.md)
