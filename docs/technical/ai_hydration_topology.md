# AI Hydration Topology

This file owns the include graph of the `adaptive.rules.md` files: which role hydrates which
document, and the rules for changing that. Technical facts are owned by the documents that
[ai_context.md](ai_context.md) names.

QuickScale is a target repo for Adaptive, the multi-agent coding pipeline in the sibling
`../adaptive` repo, which documents the agents and their task-size tiers. The wiring here:
`adaptive.yml` declares the domains, and each directory's `adaptive.rules.md` holds one section
per pipeline role. The agents hydrate five of them: the root agent requests `adaptive`,
`codebase-discovery`, `implement` and `quality-gate`; the scout `codebase-discovery`; the
reviewer `change-review` and `quality-gate`. The root agent adds `plan` only when a prompt asks
for a breakdown, and no agent requests `external-research` or `plan-review`, so the rules files
carry none of those three sections. The adaptive MCP server cascades these files from the root
down, extracts the role's section, and resolves `[include]`s.

## Role inputs

| Role | `[include]`d (inlined, counted in metrics) | Must-have facts |
|---|---|---|
| `adaptive` | baseline: [ai_context.md](ai_context.md) + `adaptive.intake.yml` | authority order, conflict policy, workflow and stack baseline, validation entrypoints, generated-project ownership |
| `codebase-discovery` | baseline + both structure docs | baseline + structure authority, generated-vs-maintainer boundary |
| `implement` | baseline + both structure docs + [contrib/code.md](../contrib/code.md), [contrib/rules.md](../contrib/rules.md); *pointer, not inlined*: [contrib/plan.md](../contrib/plan.md) | baseline + structure authority, implementation guardrails, `make`/pytest entrypoints; the planning checklist is opened for a multi-file or staged task |
| `quality-gate` | baseline + [contrib/rules.md](../contrib/rules.md); *pointers (`Read on demand`), not inlined*: [validation_policy.md](validation_policy.md) (57 KB at last measure), [contrib/testing.md](../contrib/testing.md), [contrib/debug.md](../contrib/debug.md) | baseline (tier table, scoping, `make retry`) + rules; policy, test-placement and debug detail are opened by section when a gate question needs them |
| `change-review` | baseline + [contrib/review.md](../contrib/review.md), [contrib/rules.md](../contrib/rules.md) | baseline + evidence standards, scope protection, regression review |

Hydration scoped to `docs/` also surfaces [docs/index.md](../index.md) as an *always-read pointer*: a read hint that
the agent fetches only when needed. Pointers are not inlined and not counted in metrics. The root `adaptive.rules.md`
writes its own pointers as `- **Read on demand**: [path](path) - what it holds`; `scripts/check_ai_hydration.py`
checks that each target exists.

## Hydration budget

The host (OpenCode 2) cuts one MCP tool result at 50,000 characters and keeps only its head, so
an oversized hydration silently loses its tail (the last role's rules). Agents are told to read the
saved output file of a truncated result, but a hydration MUST NOT depend on that. Budgets, enforced
by `scripts/test_check_ai_hydration.py`:

| Measure | Budget |
|---|---|
| one role, `get_hydrated_context(dirs=["."], sections=[role])` | 48,000 chars |
| the root agent's one request (`adaptive`, `codebase-discovery`, `implement`, `quality-gate`) | 48,000 chars |

Measured with `adaptive context -d . -s <role>`, before and after the removal of the unrequested
`plan` and `external-research` sections, which moved `contrib/plan.md` to an `implement` pointer
(the delta this file's rules require):

| Role | Before (chars / lines) | After (chars / lines) |
|---|---|---|
| `adaptive` | 5,443 / 126 | 5,443 / 126 |
| `codebase-discovery` | 34,431 / 553 | 34,431 / 553 |
| `implement` | 42,173 / 641 | 42,353 / 642 |
| `quality-gate` | 12,829 / 196 | 12,829 / 196 |
| `change-review` | 14,498 / 238 | 14,498 / 238 |
| root agent request (four sections) | 43,218 / 656 | 43,398 / 657 |

A repeated include in later sections of one call renders as `[already included above in this
hydration: <target>]` (adaptive MCP server), so the combined request counts each file once.

When a role outgrows its budget, run `python scripts/check_ai_hydration.py`: it prints each role's
hydrated size and the inlined files behind it. Demote the largest include to a `Read on demand`
bullet (path plus the section to open) in `adaptive.rules.md`, then update the table above. The
script's docstring is the fix procedure; the must-have facts it asserts per role live in
`ROLE_MARKERS` there. The measured tests need the `adaptive` binary (`ADAPTIVE_BIN` or `PATH`)
and skip without it; the include-graph tests (targets exist, large includes justified) always run.

## Release check

The budget check is not a registered gate: it needs the `adaptive` binary, which the hosted runner does
not install, and the [gate budget](release_gates_policy.md#gate-and-rule-budget) forbids a gate without
retiring one. Day-to-day it runs as `scripts/test_check_ai_hydration.py`, collected by
`make check-gate-suites` (every `scripts/test_*.py`), and skips where the binary is absent. As the release-time backstop it is run once per release, from the repository root,
**before** the final `make check-release` of [publish_procedure.md §1.2](publish_procedure.md#12-release-tier-validation)
(a doc fix it prompts is an edit, and any edit voids an earlier release-tier run):

- [ ] `python scripts/check_ai_hydration.py` exits 0 with the current `adaptive` binary (`ADAPTIVE_BIN` or
      `PATH`; build it from the sibling `adaptive` repository and restart any running OpenCode service so it
      does not keep serving an older server).
- [ ] On a failure, demote the largest include to a `Read on demand` pointer (the script's docstring is the
      fix procedure), update the tables above, and record the size delta in the release PR.

## Rules

- `[include]` is used only for a file the role cannot work without. Supplementary context is a pointer (`Read on demand`), never an include.
- Human-first documents (README.md, START_HERE.md, contrib/contributing.md) are never included.
- A change to any `adaptive.rules.md` or to `ai_context.md` updates the table above in the same change. It also states the hydrated line and size delta for every affected role, measured with the adaptive MCP `get_hydrated_context`.
- A new whole-file include over 20 KB requires a written reason why a narrower file is not enough, recorded in `LARGE_INCLUDE_REASONS` in `scripts/check_ai_hydration.py` (the test fails without it). `generated_project_structure.md` (23 KB) is the one accepted: discovery and implement cannot place files without the generated-project layout.
- A regression in one role is fixed in that role's block. The shared baseline is never widened to fix a single role.
- An edit to the include graph keeps every role's must-have facts, and a role's hydration MUST stay within the budget above.
