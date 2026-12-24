# AI Hydration Topology

This file owns the include graph of the `adaptive.rules.md` files: which role hydrates which
document, and the rules for changing that. Technical facts are owned by the documents that
[ai_context.md](ai_context.md) names.

QuickScale is a target repo for Adaptive, the multi-agent coding pipeline in the sibling
`../adaptive` repo, which documents the agents and their task-size tiers. The wiring here:
`adaptive.yml` declares the domains, and each directory's `adaptive.rules.md` names its
sections after the three agents. The root agent requests `adaptive`, the scout requests
`scout`, and the reviewer requests `review`. `# Shared` carries the baseline, `# Scout`
also supplies discovery guidance to `# Adaptive`, and the include-only `# Gates` supplies
validation guidance to `# Adaptive` and `# Review`. The Adaptive MCP server cascades these
files from the root down, extracts the requested section, and resolves `[include]`s.

## Role inputs

| Role | `[include]`d (inlined, counted in metrics) | Must-have facts |
|---|---|---|
| `adaptive` | baseline: [ai_context.md](ai_context.md) + `adaptive.intake.yml`; repository layout and compact generated-project summary via Scout; [contrib/code.md](../contrib/code.md); validation guidance via Gates; planning checklist [contrib/plan.md](../contrib/plan.md) read on demand | authority order, conflict policy, workflow and stack baseline, structure authority, implementation guardrails, validation entrypoints, generated-project ownership |
| `scout` | baseline + repository layout and compact generated-project summary | baseline + structure authority, generated-vs-maintainer boundary |
| `review` | baseline + [contrib/review.md](../contrib/review.md) + validation guidance via Gates | baseline + ticket acceptance, Operating Scale, reproducible failure evidence, blocking/advisory classification, regression review, tier commands |
| `gates` (include-only) | [contrib/rules.md](../contrib/rules.md); read-on-demand pointers to [validation_policy.md](validation_policy.md), [contrib/testing.md](../contrib/testing.md), [contrib/debug.md](../contrib/debug.md) | validation tiers, scoping, `make retry`, test placement and debugging guidance |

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
| the root agent's one request (`adaptive`) | 48,000 chars |

Measured using `adaptive context -d . -s <role>` and the cross-domain request
`-d .,quickscale_core,quickscale_cli,quickscale_modules,scripts,docs`. The 48,000-character
budget applies to each request, with a working target below 30,000 for the cross-domain Adaptive role.

| Agent | Prior root chars / lines | Current root chars / lines | Cross-domain chars / lines |
|---|---:|---:|---:|
| `adaptive` | 42,771 / 656 | 20,283 / 349 | 25,366 / 429 |
| `scout` | 34,253 / 562 | 11,765 / 255 | 14,481 / 308 |
| `review` | 14,950 / 240 | 16,861 / 256 | 21,174 / 325 |

The prior cross-domain Adaptive request was 47,854 characters. Adding the Dockerfile to the
baseline's managed-region inventory added 12 chars and no lines to every role (adaptive
20,271→20,283, scout 11,753→11,765, review 16,849→16,861; cross-domain adaptive 25,354→25,366). The generated-project structure
is now consulted on demand while the maintainer layout stays inline. All roles receive the
conditional authority pointers through the baseline; reviewers receive the ticket-specific
review and evidence guidance.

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
- A new whole-file include over 20 KB requires a written reason why a narrower file is not enough, recorded in `LARGE_INCLUDE_REASONS` in `scripts/check_ai_hydration.py` (the test fails without it). The generated-project structure is a read-on-demand reference with a compact ownership and directory summary in the baseline.
- A regression in one role is fixed in that role's block. The shared baseline is never widened to fix a single role.
- An edit to the include graph keeps every role's must-have facts, and a role's hydration MUST stay within the budget above.
