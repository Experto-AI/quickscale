# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the SA398 audits of `ce5933b7aeed799ebd6537a134d9c277a1c4f6dc` (2026-11-15), schemas
> `arch-audit/v12`, `tech-audit/v7`, `coherence-audit/v3`, each `run: complete`. 0.89.0 closed the
> previous schedule; SA399 scheduled these findings as SA407–SA426 below.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. M4 (steps 13–14) and M5 (quality check, audits, the SA407–SA426 fixes, a second quality check
   and fresh base project, a re-audit and its fixes, both site migrations) pass in order; then SA397
   ships v0.90.
3. SA339 production activation stays a watch until the first real upload or erasure.
4. Every open audit finding is a Tier 1/2 task below or a retained watch with a trigger.

**Invariants kept:** frozen module migration history (schema changes append migrations); immutable
backups; the server's string form-payload contract; the recorded one-organization/no-ordinary-switcher
SaaS policy; existing operator gates; user-owned theme edits preserved through adoption guidance.

**Not implied:** no release date, new schema conversion, live purge authority cutover or supported scale
commitment. Earlier verification (0.89.0 closeout) is history, not evidence for these fixes. Audit
references identify source findings, not evidence that their proposed checks have passed.

## Rules

- **Sizing.** Apply the Adaptive [operator guide](../../../adaptive/docs/guides/operator-guide.md#planning-and-implementation)
  and its [canonical task classification](../../../adaptive/agents/Adaptive.agent.md#task-classification).
  - **Tier 1:** one low-risk concern within context fit (~10,000 lines read, ~2,000 lines changed /
    20 edit sites, five coupled elements). Medium risk excludes Tier 1.
  - **Tier 2-fast:** known targets, settled choices, explicit acceptance and credible checks with no
    environment-sensitive prerequisites.
  - **Tier 2-full:** bounded discovery and planning are needed (callers, failure paths,
    PostgreSQL/browser/Docker integration). Most queued work is here. This is not permission for an
    incompatible transition.
  - **No Tier 3 is queued.** Ticket umbrellas with multiple slices are not executable tasks; dispatch
    one listed slice at a time. Tests, docs and generated output belong to the behavior they deliver.
- **Risk stop rule.** If discovery finds a serious data-loss, authorization or irreversible-transition
  risk, stop that mutation and split out bounded evidence or compatible work before rescheduling.
  Never relabel a high-risk change to fit this roadmap.
- **Never authorized by a ticket:** blind destructive conversion, rewriting frozen migration history,
  live purge/replay cutover, automatic history backfill, generic orphan deletion, or deletion of the
  only recoverable copy of data. Cleanup may delete only what it can prove it owns.
- **Slice size.** About 5 production files / 2 large modules. Each task names its files. Two tasks
  that share a production file run one after the other, even on different tracks.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload.
- **Closeout.** Each task closes at the gate its **Gate:** line names, from the `change`/`task` tiers
  in [validation policy](validation_policy.md#validation-tiers); a generator-template change adds a
  generated-project lane, not the release tier. The release gate (`make ci` or `make ci-e2e`, then
  `make release-gate`) runs only in SA394, SA400, SA428 and SA397, and on a task that touches shared build,
  CI or test infrastructure. A task's tests, docs, operator/user guidance, guard updates, audit
  reconciliation and one CHANGELOG line are part of that task.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. A multi-organization redesign is a new product decision. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation watch. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |
| v0.90 contents | user decision | One release: env-var rename, M2, M4 and M5. SA397 publishes it after the site migrations pass. |
| bap-web properties (2026-11-12) | design-system § 7 Open | Stays a project-owned app on the kit partials, not moved into `listings`. The property portal chain (SA153, SA154) stays out of scope. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md), user decision | Package and label slices N2–N13 wait for the migration release after M5 and block nothing; the two sites get a second, mechanical pass for them (N15). |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Module extension model (2026-11-14) | [extension standardization](../planning/module-extension-standardization.md), user decision | Four surfaces: settings, templates, base classes, one behavior mechanism. Behavior goes through a per-module `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION`; events go through post-commit signals; provider swaps are a `get_backend()` method. Each `module.yml` declares `extension_surfaces`. Only notifications migrates now; other modules migrate when a real project needs the extension point. No hook registry. |
| Kit shell ownership (2026-11-15) | arch `kit-runtime-in-user-owned-files`, coherence `view-as-banner-coverage` | The kit owns the page-shell wiring through `{% qs_shell_head %}` / `{% qs_shell_scripts %}` and a `quickscale_ui.settings` import; user files keep one-line references. The shell renders the VIEW-AS banner once (guarded so it is inert without orgs); module bases stop including it. Lands before SA395 so the sites adopt it once. |
| Contract step identity (2026-11-15) | arch `contract-step-identity-unbound` | A semantic change to an adopted step's check, targets or class needs a new ID; prose-only edits carry an explicit reviewed marker. Existing IDs stay stable; reissue only where a replay proves a silent rewrite. |
| Logging and report redaction (2026-11-15) | arch `log-redaction-absent`, tech `kit-report-sink-unthrottled-unredacted` | One policy: a report-field allowlist plus a shared redaction filter at the formatter boundary; no full URL, query token or email address in logs. |
| Tenant M2M through tables (2026-11-15) | arch `tenant-m2m-through-unprotected` | Derive the classification from relation endpoints now (SA421). The database protection is a one-way schema change and waits for the migration release (MIG) so the tables migrate once; see Deferred and monitored. |
| Env-var naming (ENV) | naming plan G3, G4 | (1) Every QuickScale-defined variable uses `QS_`; `QUICKSCALE_*` is retired. (2) Database names use `_DB_`, never `_DATABASE_` (URLs are `*_DB_URL`). (3) Module variables are `QS_<MODULE>_*`, module name as in its package. (4) Only platform-provided names are exempt; today only `DATABASE_URL`. No fallback reads of old names. Repo-internal names (tooling env vars, shell and private constants) use `_QS_*` (2026-11-07). |

**Global constraints:** every changed emitted or runtime contract is assessed against the vintage gate,
with required adoption steps in its owning task, preserving user edits and lockstep consumers. Do not
infer that every module-only change needs an emitted-file step. Close a linked coherence gap with both
rejecting and accepting controls; do not mark historical unverified items resolved because these pass.

**Seams kept:** `OrgCreateForm.save` as the shared creation boundary; the existing session-writing view
for organization selection; `dr_engine` internals behind a module-neutral port; module-owned idempotent
purge executors; Compose as the owner of its project's containers.

## Schedule and parallel execution

The scheduling table owns each ticket's track, dependencies and release requirement. Task bodies own
scope, sizing, write ownership and acceptance.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA412 | Audit fix: per-step contract identity gate | 1 | — | Required |
| SA414 | Audit fix: generated Vitest lane collects its tests | 1 | — | Required |
| SA426 | Audit fix: derive the closed-ticket and count pins | 1 | — | Required |
| SA425 | Audit fix: derive gate package roots; kit version lockstep | 1 | — | Required |
| SA415 | Audit fix: kit-owned shell fragments | 1 | SA412, SA413 | Required |
| SA416 | Audit fix: htmx CSRF token under the HttpOnly cookie | 1 | SA415 | Required |
| SA417 | Audit fix: shell-owned VIEW-AS banner | 1 | SA416 | Required |
| SA418 | Audit fix: CRM partial saves and protected-delete refusal | 2 | — | Required |
| SA419 | Audit fix: listing price, forms date filter, derived fields | 2 | — | Required |
| SA420 | Audit fix: tenant-scope cleanup keeps the original error | 2 | — | Required |
| SA421 | Audit fix: derived tenant M2M through-table check | 2 | SA420 | Required |
| SA422 | Audit fix: module kit dependency and template-surface answers | 2 | — | Required |
| SA423 | Audit fix: retire the inert `spa_routes` field | 2 | — | Required |
| SA424 | Audit fix: SPA-retirement residue and rule-reference check | 2 | SA422, SA423 | Required |
| SA413 | Audit fix: log redaction policy and bounded report sink | 3 | — | Required |
| SA407 | Audit fix: DR URL redaction and backup database identity | 3 | — | Required |
| SA408 | Audit fix: shared purge/restore lifecycle lease | 3 | — | Required |
| SA409 | Audit fix: no-op purge heal keeps the completion time | 3 | SA407, SA408 | Required |
| SA410 | Audit fix: refuse ephemeral purge-journal locations | 3 | SA408, SA413 | Required |
| SA411 | Audit fix: safe update resume; remove refuses an open journal | 3 | — | Required |
| SA400 | M5: full quality check again and fresh base project | 1 | SA409, SA410, SA411, SA414, SA417, SA418, SA419, SA421, SA424, SA425, SA426 | Required |
| SA427 | M5: human-launched re-audit (arch/tech/coherence) | 1 | SA400 | Required |
| SA428 | M5: fix the re-audit's blocking findings; quality check | 1 | SA427 | Required |
| SA395 | M5: migrate experto-ai-web (step 15) | 1 | SA428 | Required |
| SA396 | M5: migrate bap-web (step 15) | 1 | SA395 | Required |
| SA397 | M5: release v0.90 | 1 | SA396 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         Wave A (audit fixes)                                         M5
Track 1: SA412 ─► SA414 ─► SA426 ─► SA425 ─► SA415 ─► SA416 ─► SA417 ─┐
Track 2: SA418 ─► SA419 ─► SA420 ─► SA421 ─► SA422 ─► SA423 ─► SA424 ─┼─► SA400 ─► SA427 (human) ─► SA428 ─► SA395 ─► SA396 ─► SA397
Track 3: SA413 ─► SA407 ─► SA408 ─► SA409 ─► SA410 ─► SA411 ──────────┘
Cross-track: SA415 waits on SA413 (Track 3).
Next ready work: SA412 (Track 1), SA418 (Track 2), SA413 (Track 3).
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA412 → SA414 → SA426 → SA425 → SA415 → SA416 → SA417 → SA400 → SA427 → SA428 → SA395 → SA396 → SA397 | SA415 ← SA413 | SA400 joins all tracks | Owns theme `e2e/`, `ci.yml.j2`, theme base, kit templatetags, the contract vintage gate, Make/CI lanes (SA425) |
| 2 | SA418 → SA419 → SA420 → SA421 → SA422 → SA423 → SA424 | — | SA400 | Owns `quickscale_ui/tests/snapshots/`, every `module.yml`, the extension-surfaces check, `runtime/extensions.py`, notifications, `module-extension.md`; module bases are touched by SA417 (Track 1) after SA424 merges or rebased onto it |
| 3 | SA413 → SA407 → SA408 → SA409 → SA410 → SA411 | — | SA415, SA400 | Owns the generated pytest/conftest, generated settings, `dr_engine`, the orgs purge command, CLI update/remove, `quickscale_ui` reporting and caching helpers |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA412 | yes | — | after its gate | after review, serialized queue | SA415 waits on SA413 |
| 2 | SA418 | yes | — | after its gate | after review, serialized queue | — |
| 3 | SA413 | yes | — | after its gate | after review, serialized queue | — |

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA412 | arch `contract-step-identity-unbound` | 2-full | 1 | — | A |
| SA414 | tech `generated-vitest-collects-zero-tests` | 2-full | 1 | — | A |
| SA426 | arch `process-ledgers-hand-synced` | 2-fast | 1 | — | A |
| SA425 | arch `package-roster-hand-enumerated`; tech tooling gaps (UI stations, version lockstep) | 2-full | 1 | — | A |
| SA415 | arch `kit-runtime-in-user-owned-files` | 2-full | 1 | SA412, SA413 | A |
| SA416 | tech `generated-htmx-csrf-http-only` | 2-full | 1 | SA415 | A |
| SA417 | coherence `view-as-banner-coverage`, gap 42 | 2-full | 1 | SA416 | A |
| SA418 | tech `crm-update-full-row-clobbers-concurrent-fields`, `crm-protected-delete-500` | 2-fast | 2 | — | A |
| SA419 | tech `listing-publish-price-range-500`, `forms-submission-date-filter-500`, `publication-partial-save-derived-fields` | 2-fast | 2 | — | A |
| SA420 | tech `org-scope-restored-cleanup-masks-error` | 1 | 2 | — | A |
| SA421 | arch `tenant-m2m-through-unprotected` (check slice) | 2-full | 2 | SA420 | A |
| SA422 | coherence `orgs-ui-kit-dependency`, `notifications-template-extension-answer`, gaps 43, 46 | 2-fast | 2 | — | A |
| SA423 | coherence `manifest-declared-surface`, gap 44 | 2-fast | 2 | — | A |
| SA424 | coherence `spa-retirement-residue`, gap 45 | 2-full | 2 | SA422, SA423 | A |
| SA413 | arch `log-redaction-absent`; tech `kit-report-sink-unthrottled-unredacted` | 2-full | 3 | — | A |
| SA407 | tech `dr-backup-url-error-leaks-password`, `dr-capture-verifies-wrong-database` | 2-full | 3 | — | A |
| SA408 | tech `purge-restore-no-mutual-exclusion` | 2-full | 3 | — | A |
| SA409 | tech `purge-heal-advances-completion-time` | 1 | 3 | SA407, SA408 | A |
| SA410 | arch `media-ownership-unmodeled` (option 1 slice) | 2-full | 3 | SA408, SA413 | A |
| SA411 | tech `cli-update-resume-clobbers-later-work` | 2-full | 3 | — | A |
| SA400, SA427, SA428 | second quality check and fresh base; re-audit; its fixes | 2-full / 1 / 2-full | 1 | SA400 joins wave A, then serial | M5 |

**Tier 3 splits.** Three findings are Tier 3 as written and were split, never relabeled:
`kit-runtime-in-user-owned-files` + `generated-htmx-csrf-http-only` + `view-as-banner-coverage` share
the page shell and adoption step, so they run as SA415 → SA416 → SA417; `tenant-m2m-through-unprotected`
(one-way schema change on frozen history) keeps only its derived check now (SA421) and defers the
database protection to the migration release; `media-ownership-unmodeled` takes its contained
option 1 (SA410) and leaves production replay to the SA339 watch. `kit-report-sink-unthrottled-unredacted`
and `log-redaction-absent` are one policy and one Tier 2-full task (SA413).

**Parallelism.** Wave A runs on three tracks at once; the only cross-track edge is SA415 ← SA413
(shared generated `settings/base.py.j2` and `quickscale_ui`). Same-track edges serialize shared files:
SA409/SA410 share purge files with SA408; SA409 lands after SA407's identity check (tech batch E);
SA410 shares generated production settings with SA413; SA415–SA417 share the kit shell fragment;
SA424 edits manifests and the `url_prefixes` docstring after SA422/SA423. SA400 joins every wave-A
sink; M5 is then one serial chain, each step consuming the green commit of the one before it. These
are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: theme base templates, theme `e2e/`, `ci.yml.j2`, kit templatetags and `quickscale_ui/settings.py`, the contract vintage gate, Make/CI lane roots; M4/M5 closeouts.
- Track 2 owns: `quickscale_ui/tests/snapshots/`, the snapshot-update command and pinned image; every `module.yml` and the extension-surfaces check (rule 52); `quickscale_core/runtime/extensions.py`; the notifications module; `module-extension.md`.
- Track 3 owns: generated pytest/conftest, generated settings, `dr_engine`, the orgs purge command, CLI update/remove, `quickscale_ui/reporting.py` and the caching helper.
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `.github/workflows/`, convention/gate tests and generated-project locks
  serialize at merge. SA397 owns shared guides, CHANGELOG, audit status, this roadmap and generated docs.
- Parallel work requires disjoint write ownership and isolated databases, Compose projects and ports
  ([execution policy](validation_policy.md#candidate-review-and-integration)). Run shared checks after the join.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively.
Merge `v90` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
the roadmap consistency suite and the task's focused checks. Merge only the reviewed delivery through
the serialized queue, then update the track states.

## Work

Paths are starting points, not permission for unbounded changes. Every task includes its regression
tests, relevant guards, user/operator guidance, audit reconciliation and one CHANGELOG line on delivery.
Close a task with `[x]`, collapse it to its title; a finding closes after its last slice, not its first.

**Reading a task (cold-start guide).**

- **Finding slugs.** A finding such as `contract-step-identity-unbound` is a heading in the named audit
  (`arch` → [arch-audit.md](../others/arch-audit.md), `tech` → [tech-audit.md](../others/tech-audit.md),
  `coherence` → [coherence-audit.md](../others/coherence-audit.md)). Read that finding's evidence,
  options and acceptance check before planning. "Option N" means the numbered option in that finding.
- **Audit shorthand.** `tech F7`, `S4` and `batch C/D/E` are finding and batch labels from the
  tech audit's summary tables. `arch F3/F5` are arch-audit labels. `gap NN` is a row in the
  coherence audit's gap register.
- **Rule numbers.** "Rule 39" and "rule 52" are rows in
  [module_conventions.md](module_conventions.md). They are enforced by
  `scripts/check_module_conventions.py` and `scripts/module_conventions/`.
- **Gates.** "Task tier" and "release tier" are the tiers in
  [validation policy](validation_policy.md#validation-tiers). The vintage gate is
  `scripts/check_project_contract_vintage.py` (`make check-project-contract-vintage`). The
  generated-project lane renders a fresh project and runs its checks. To probe one offline, see
  `QS_SKIP_POETRY_LOCK=1` in [development.md](development.md).
- **Why.** The **Why** line on each task is the reason it is scheduled, not extra scope.
- **Paths.** Paths are given from the repo root as of `ce5933b7`. Recheck them with `git ls-files`
  before editing.

### Track 1 — Generated frontend, guidance and org API

- [x] **SA370 — Verify and document the combined release.**

#### Milestone M2 — kit and base (design system steps 4–5)

- [x] **SA389 — Declare the kit version and stamp the kit stylesheet.**

#### Milestone M2 — module templates (steps 6–8, 10)

- [x] **SA385 — Verify and document milestone M2.**

#### Milestone M4 — SPA retirement, islands, dark mode, drift guard (steps 11–14)

- [x] **SA402 — Add the public caching helper.**

#### Audit fixes — kit shell, generated frontend, gates (wave A)

- [ ] **SA412 — Gate per-step contract identity. Tier 2-full; Track 1.**
  **Context:** the gate compares the contract at the base and head commits. Today it accepts a
  changed `content_check`, target set, class or `optional` flag on an existing step ID. Projects
  that already recorded that ID never re-apply it, so the change silently never reaches them. SA390
  (`1638d66a`) did this to 31 steps.
  **Scope:** arch `contract-step-identity-unbound`, option 1. In `_contract_change_violation`, compute
  a semantic digest of every existing project step. The digest covers the check, the targets, the
  class and `optional`. A changed digest without a new ID fails. A prose-only edit must carry an
  explicit `prose_only` marker. Replay `1638d66a^..1638d66a` through the new gate. Reissue only the
  IDs the replay proves were silently rewritten, and list them in the CHANGELOG line.
  **Files:** `scripts/check_project_contract_vintage.py`,
  `quickscale_core/src/quickscale_core/data/project_contract.yml`, and that script's tests.
  **Acceptance:**
  - A synthetic declaration-only rewrite of an adopted step's check fails the gate.
  - A prose-only edit with the marker passes.
  - The replay output is recorded in the delivery.
  - A fresh project records only live IDs.

  **Dependencies:** —. **Sizing:** one gate plus step data. Medium risk, so not Tier 1. The risk
  stop rule applies to any reissue, because a reissued ID re-runs a step in existing projects.
  **Gate:** task tier plus `check-project-contract-vintage`.
  **Why:** SA415 and SA417 add steps under this gate.
- [ ] **SA414 — Make the generated Vitest lane collect its tests. Tier 2-full; Track 1.**
  **Context:** the theme's `vitest.config.ts` `include` pattern misses `src/test/`, so the generated
  frontend lane collects zero tests. The coverage thresholds then pass or fail without testing
  anything. `kitComponents.test.tsx` imports `@/components/kit`, which SA390 retired.
  **Scope:** tech `generated-vitest-collects-zero-tests`.
  1. Include `src/test/**/*.test.{ts,tsx}`, or move the island test.
  2. Delete `kitComponents.test.tsx` if it only covers retired components. Otherwise repair it.
  3. Fix the guard test in `test_react_theme_integration.py` that pins the old layout.
  4. Add a generated-project check that at least one test is collected and that
     `pnpm test:coverage` is green at the configured thresholds.

  **Files:** under `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/`:
  `vitest.config.ts` and `src/test/*`. Also `quickscale_core/tests/test_react_theme_integration.py`,
  and the generated Make/CI templates only if needed.
  **Acceptance:** a fresh project's `pnpm test:coverage` collects ≥1 test and is green.
  **Dependencies:** —. **Sizing:** small, but the pnpm/generated-project integration needs
  discovery. **Gate:** task tier plus the generated-project lane.
  **Why:** generated CI must pass as rendered.
- [ ] **SA426 — Derive the closed-ticket and count pins. Tier 2-fast; Track 1.**
  **Context:** `RETAINED_CLOSED_TICKETS` in `test_roadmap_consistency.py` repeats every `[x]` ticket
  the test already parses, so each closeout edits it and merges conflict on it. Three tests also pin
  the module-settings count as the literal `96`.
  **Scope:** arch `process-ledgers-hand-synced`, option 1.
  - Drop `RETAINED_CLOSED_TICKETS`, or derive it from the parsed checked set. Keep any check that a
    ticket closed earlier is not silently deleted, deriving it from the CHANGELOG if needed.
  - Replace each `== 96` with a sum computed from the shipped `module.yml` settings declarations.
  - Keep every structural check (tables, IDs, DAG, synthetic invalid shapes).

  **Files:**
  - `quickscale_core/tests/test_roadmap_consistency.py`
  - `quickscale_core/tests/test_generated_project_runtime.py` (two `== 96` sites, around L1440 and
    L2976)
  - `quickscale_cli/tests/test_module_wiring_manager_manifest.py` (around L529)

  **Acceptance:**
  - Closing a ticket changes only its checkbox and one CHANGELOG line.
  - Adding a module setting needs no count edit.
  - The synthetic-roadmap tests still reject invalid shapes.

  **Dependencies:** —. **Gate:** task tier.
  **Why:** this removes a merge cost from every later task.
- [ ] **SA425 — Derive gate package roots and gate the kit version. Tier 2-full; Track 1.**
  **Context:** each gate hard-codes its own list of package roots, and `quickscale_ui` (the kit) is
  missing from several. As a result, kit code skips Bandit, the CSRF-exempt gate, coverage, the
  unit/lint/typecheck lanes and the version bump.
  **Scope:** arch `package-roster-hand-enumerated`, option 1, plus the tech-audit tooling gaps.
  1. Define one distribution list, the workspace packages. If no single source exists yet, put it
     in `scripts/gate_registry.json`. The make lanes, Bandit, the CSRF-exempt AST gate, coverage and
     `version_tool.sh` all read it.
  2. Any root left out is a named exclusion with a reason.
  3. Add a `ui` section to the unit/lint/typecheck Make targets and to the CI `SECTION` matrix.
  4. Assert that `quickscale_ui.__version__` is in lockstep with the release version.
  5. `quickscale check` reads the installed kit version from the project's environment, not from
     the CLI's own environment.

  **Files:**
  - `Makefile`, `scripts/gates.mk`, `scripts/gate_registry.json`
  - `.github/workflows/ci.yml`
  - `scripts/version_tool.sh`
  - `scripts/_security_gates_bandit.py`, `scripts/check_csrf_exempt_gate.py`,
    `scripts/check_coverage_policy.py`
  - `quickscale_cli/src/quickscale_cli/commands/check_command.py`

  **Acceptance:**
  - Removing a root from a gate without a named exclusion fails.
  - The CI log shows the `ui` suite running.
  - A version mismatch in `quickscale_ui` fails.

  **Dependencies:** —. **Sizing:** shared build/CI infrastructure. **Gate:** release tier.
  **Why:** the kit is currently outside the gates.
- [ ] **SA415 — Move kit wiring into kit-owned shell fragments. Tier 2-full; Track 1.**
  **Context:** the kit's runtime wiring is written straight into files the user owns: the theme
  `base.html` (bootstrap script, kit scripts, CSP hash) and the generated settings (apps, middleware,
  CSP sources). Every kit change therefore needs an adoption step against edited user files.
  **Scope:** arch `kit-runtime-in-user-owned-files`, option 1 (see Decisions locked: Kit shell
  ownership).
  - Add `{% qs_shell_head %}` and `{% qs_shell_scripts %}` tags that emit the bootstrap, the kit
    scripts and the CSP hash.
  - Add `quickscale_ui/settings.py` exporting `KIT_APPS`, `KIT_MIDDLEWARE` and
    `kit_csp_script_sources`.
  - The theme base and the generated settings replace the inline wiring with one-line references.
  - Add one new contract step, under the SA412 gate, that adopts this in existing projects. Where a
    user edited the wiring block, the step reports and stops rather than overwriting.

  **Files:**
  - `quickscale_ui/src/quickscale_ui/templatetags/_head.py` (or a new `_shell.py`), registered in
    `qs_ui.py`
  - `quickscale_ui/src/quickscale_ui/settings.py` (new)
  - `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`
  - `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`
  - `project_contract.yml`

  **Acceptance:**
  - A fresh project renders through the fragments with an unchanged CSP.
  - A missing kit import fails at startup.
  - An existing project adopted through the step renders the same output as a fresh one.

  **Dependencies:** SA412 (the step gate), SA413 (SA413 also edits `settings/base.py.j2`).
  **Gate:** task tier plus the generated-project lane and the vintage gate.
  **Why:** the two sites should adopt the shell once, in SA395/SA396.
- [ ] **SA416 — Give htmx a CSRF token under the HttpOnly cookie. Tier 2-full; Track 1.**
  **Context:** production settings set `CSRF_COOKIE_HTTPONLY = True`, so `qs-csrf.js` cannot read the
  cookie. Any htmx POST outside a `<form>` that carries `{% csrf_token %}` gets a 403. That includes
  the documented extension path for module buttons.
  **Scope:** tech `generated-htmx-csrf-http-only`.
  - Keep `CSRF_COOKIE_HTTPONLY`.
  - `qs_shell_head` renders `<meta name="csrf-token">`, but only on responses that are not marked
    public-cacheable by the SA402 caching helper, so cached pages never carry a token.
  - `qs-csrf.js` prefers the meta and falls back to the cookie.
  - Add a browser test on the generated base with HttpOnly on.

  **Files:**
  - the SA415 shell fragment
  - `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/qs-csrf.js`
  - `quickscale_ui/tests/test_browser_csrf.py`

  **Acceptance:**
  - Under production settings, an unsafe htmx request outside a form succeeds.
  - A public-cacheable page carries no token.

  **Dependencies:** SA415. **Gate:** task tier plus the kit browser lane.
  **Why:** the documented extension path currently returns 403.
- [ ] **SA417 — Render the VIEW-AS banner from the shell. Tier 2-full; Track 1.**
  **Context:** VIEW-AS is the orgs debug mode in which a staff user previews a page as another role.
  Its warning banner is included by four module bases only, so analytics and billing pages render
  with no banner while VIEW-AS is active.
  **Scope:** coherence `view-as-banner-coverage`, option (b), and gap 42.
  - The kit shell renders the orgs debug banner exactly once while VIEW-AS is active. It is guarded
    so it is inert when orgs is not installed (no import error, no output).
  - Remove the four module-local includes (blog, CRM, listings, orgs), so analytics and billing
    inherit the banner.
  - Add one contract step for existing themes.
  - Replace the hard-coded page list in `test_debug.py` with discovery: walk the URL resolver for
    every view whose class inherits `OrgRoleMixin`.

  **Files:**
  - the SA415 shell fragment
  - in `quickscale_modules/orgs/src/quickscale_modules_orgs/`: `templates/quickscale_orgs/_debug_banner.html`
    and `templatetags/quickscale_orgs_debug.py`
  - `templates/quickscale_<m>/base.html` for blog, crm, listings and orgs
  - `quickscale_modules/orgs/tests/test_debug.py`
  - `project_contract.yml`

  **Acceptance:**
  - Under a debug session, every discovered org-scoped page and the theme shell show the banner
    exactly once.
  - An anonymous public page does not show it.

  **Dependencies:** SA416. If the guarded shell include proves unsound, land option (a) instead
  (analytics/billing includes plus the discovery test) and keep (b) as a watch.
  **Gate:** task tier plus the generated-project lane.
  **Why:** the VIEW-AS banner entry in `decisions.md`.

#### Milestone M5 — real-world check (step 15)

The two website migrations are the last proof that everything works. Order: every task above
lands, then SA398, SA399, the wave-A audit fixes (SA407–SA426), SA400, the re-audit (SA427) and
its fixes (SA428), the two sites, the release. **Fix until pass:** a step is
never closed red and the next never starts on a red one. A fault found
in a site migration is fixed in QuickScale (with its test), not by a site-only workaround; the
site itself is fixed only for project-owned code. After a QuickScale fix during SA395 or SA396,
rerun the SA428 checks before continuing. Every push, deploy, restore and deletion is operator-gated.

- [x] **SA394 — Run the full quality check.**
- [x] **SA398 — Run the architecture, technical and coherence audits.**
- [x] **SA399 — Schedule the audit findings.**
- [ ] **SA400 — Rerun the full quality check and build a fresh base project. Tier 2-full; Track 1.**
  **Scope:** after every wave-A fix (SA407–SA426) merges: `make ci-e2e` and `make release-gate`, fix
  every failure in QuickScale with its test (a fix past Tier 2 splits into its own ticket before
  continuing); generate a project with every module and walk its public and logged-in pages JS-off
  and JS-on. **Files:** whatever the failures name. **Acceptance:** gates green and every page
  renders. **Dependencies:** SA409, SA410, SA411, SA414, SA417, SA418, SA419, SA421, SA424, SA425,
  SA426. **Gate:** release tier.
  **Why:** the M5 entry gate.
- [ ] **SA427 — Re-run the architecture, technical and coherence audits. Tier 1, human-launched; Track 1.**
  **Scope:** the human launches the three audit prompts on the SA400-green commit; no AI session
  starts it. Each SA407–SA426 finding is reconciled (closed, reopened or regressed). **Files:**
  `docs/others/{arch,tech,coherence}-audit.md`. **Acceptance:** three reports audited at the same
  commit, `run: complete`. **Dependencies:** SA400. **Sizing:** no code change. **Gate:** each
  report's index names the commit and its `run`.
  **Why:** independent verification of wave A.
- [ ] **SA428 — Fix the re-audit's blocking findings and rerun the quality check. Tier 2-full; Track 1.**
  **Scope:** schedule SA427's findings here first: S1/S2, regressions of wave-A fixes and anything
  that changes the generated shell before the sites adopt it become Tier 1/2 tickets ahead of SA395
  (split any Tier 3); the rest become watches with triggers. Then rerun `make ci-e2e`,
  `make release-gate` and the SA400 fresh-project walk. **Files:** this roadmap; whatever the new
  tickets name. **Acceptance:** no open blocking re-audit finding; gates green on the commit SA395
  starts from. **Dependencies:** SA427. **Gate:** release tier.
  **Why:** the site migrations start from a green commit.
- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full; Track 1.**
  **Scope:** step 15, smallest site first. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally, green. (b) operator-gated deploy after a tested deploy-revert drill. **Files:** the site
  repo; QuickScale fixes with their tests. **Acceptance:** served pages and login pass on the live
  site; revert restores the previous revision. **Dependencies:** SA428; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA428 checks.
  **Why:** design-system step 15.
- [ ] **SA396 — Migrate bap-web. Tier 2-full; Track 1.**
  **Scope:** step 15. (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. (b) operator-gated deploy with a tested
  revert. (c) after a verified backup, drop the static `/properties/` sitemap entry and delete the
  12 demo listings (operator-gated). **Files:** the site repo; QuickScale fixes with their tests.
  **Acceptance:** as SA395; (c) row count drops by exactly 12 and the backup restores them.
  **Dependencies:** SA395; each slice after the previous. **Sizing:** deletion isolated in (c).
  **Gate:** as SA395.
  **Why:** design-system step 15.
- [ ] **SA397 — Release v0.90. Tier 2-full; Track 1.**
  **Scope:** when SA395, SA396 and SA428 are green on the final commit: `make release-gate`, merge
  `v90` into `main`, tag, publish, release notes. Tag push and PyPI upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the tag's wheels install.
  **Dependencies:** SA396. **Gate:** release tier.
  **Why:** finish-line goal 2.

### Track 2 — Module service and model behavior

- [x] **SA386 — Split `qs_ui.py` under the large-file limit.**

#### Module extension standardization

- [x] **SA406 — Rewrite the extension contract to the four-surface model.**

#### Audit fixes — module behavior and declarations (wave A)

- [ ] **SA418 — Save only changed CRM fields and refuse protected deletes as 409. Tier 2-fast; Track 2.**
  **Scope:** tech `crm-update-full-row-clobbers-concurrent-fields` and `crm-protected-delete-500`
  (batch D). `update_contact`/`update_deal` save with `update_fields`, wrap row and tags in
  `transaction.atomic()`, and move stage/probability by conditional update; `CrmError` (or a conflict
  subclass) declares `status_code` 409 and `default_code`. Context: today an edit form saves the whole
  row, so it overwrites fields that a note (`last_contacted_at`) or a bulk stage move changed in the
  meantime. A `ProtectedError` from deleting a stage that still has deals escapes as a 500.
  **Files:** under `quickscale_modules/crm/src/quickscale_modules_crm/`: `services.py`,
  `exceptions.py`, and `models.py` if needed. Also `quickscale_modules/crm/tests/`.
  **Acceptance:**
  - A stale phone edit after a note keeps the newer `last_contacted_at`.
  - A stale edit after a bulk stage move keeps the stage.
  - Deleting a stage with deals answers 409 with the `default_code`.

  **Dependencies:** —. **Gate:** task tier (crm integration).
  **Why:** tech-audit findings F7 and F11.
- [ ] **SA419 — Validate listing price and forms date filters; keep derived fields on partial saves. Tier 2-fast; Track 2.**
  **Scope:** tech `listing-publish-price-range-500` (range from `max_digits`/`decimal_places`, a
  `price` field error, defensive `DataError`), `forms-submission-date-filter-500` (`date.fromisoformat`,
  DRF 400), `publication-partial-save-derived-fields` (extend caller `update_fields` with changed
  slug/excerpt in `Post.save`/`Listing.save`). Context: today an out-of-range price raises a database
  `DataError` (500). A malformed `?date=` filter raises `ValueError` (500). `save(update_fields=[...])`
  recomputes the slug and excerpt but drops them, because they are not in `update_fields`.
  **Files:** listings `services.py`, `models.py` and `views.py`; forms `views.py`; blog `models.py`;
  and each module's tests. All of them live under `quickscale_modules/<m>/src/quickscale_modules_<m>/`.
  **Acceptance:**
  - `price=99999999999.99` and `price=-5` get a `price` field error.
  - An invalid date gets a 400.
  - A partial save persists the new slug.

  **Dependencies:** —. **Gate:** task tier (three module suites).
  **Why:** tech-audit findings F9, F10 and S4.
- [ ] **SA420 — Keep the original error when tenant-scope cleanup fails. Tier 1; Track 2.**
  **Scope:** tech `org-scope-restored-cleanup-masks-error`. Apply the `_scope_transaction_usable`
  guard to `org_scope_restored` and `_tenant_context` cleanup, preserving and logging the original
  exception, as `org_scope` already does. Context: after a database error the transaction is
  aborted. The cleanup step that resets the tenant setting then fails too, and its
  `InFailedSqlTransaction` replaces the real error.
  **Files:** `quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py` and its tests.
  **Acceptance:** a database error inside either context surfaces unchanged, and the cleanup failure
  is logged. **Dependencies:** —. **Gate:** task tier (orgs PostgreSQL integration).
  **Why:** tech-audit finding S4.
- [ ] **SA421 — Derive the tenant M2M through-table classification. Tier 2-full; Track 2.**
  **Scope:** arch `tenant-m2m-through-unprotected`, check slice only (Decisions locked). Derive every
  auto-created through table between tenant models from the endpoints instead of the
  `EXCLUDED_REVIEWED` hand entries; the three existing tables (`crm.Contact_tags`, `crm.Deal_tags`,
  `blog.Post_tags`) are listed as known-unprotected pending the migration release; a new one fails.
  No schema change. Context: an auto-created M2M through table has no `organization` column and no
  RLS policy, so it bypasses tenant isolation. Today such tables are excluded by hand.
  **Files:** under `quickscale_modules/orgs/`: `src/quickscale_modules_orgs/tenancy.py`,
  `src/quickscale_modules_orgs/checks.py`, `tests/_tenant_table_registry.py`, and
  `tests/test_tenant_table_conformance.py`.
  **Acceptance:**
  - A synthetic new tenant M2M fails the check.
  - The three known tables pass with their deferral reason.

  **Dependencies:** SA420 (same orgs tenancy area). **Gate:** task tier (orgs conformance).
  **Why:** stop the pattern from growing before the migration release fixes it.
- [ ] **SA422 — Declare the orgs kit dependency and name real template answers. Tier 2-fast; Track 2.**
  **Scope:** coherence `orgs-ui-kit-dependency` and `notifications-template-extension-answer`, gaps
  43 and 46. Add `quickscale-ui` to orgs `module.yml` and `pyproject.toml`; rule 39 scans module
  templates for `{% load qs_ui %}` and requires the dependency; notifications' README names the
  `templates/quickscale_notifications/` override path; rule 52 requires a project-override path or
  presentation-surface phrase. Context: orgs templates `{% load qs_ui %}` but orgs does not declare
  the kit, so a standalone install fails at render. The notifications README answers "how do I change
  templates" with sender wording instead of a real path.
  **Files:**
  - `quickscale_modules/orgs/module.yml` and `pyproject.toml`
  - `quickscale_modules/notifications/README.md`
  - rules 39 and 52 in `module_conventions.md`, and their checks under `scripts/module_conventions/`
    (find them by rule number)

  **Acceptance:**
  - Rejecting controls: a fixture of the old orgs manifest, and sender-only wording.
  - Accepting controls: the six modules that already declare the kit, and the eight current
    template answers.
  - Orgs installs standalone with the kit resolvable.

  **Dependencies:** —. **Gate:** task tier plus module conventions.
  **Why:** coherence-audit items 2 and 5.
- [ ] **SA423 — Retire the inert `spa_routes` manifest field. Tier 2-fast; Track 2.**
  **Scope:** coherence `manifest-declared-surface`, option (a), gap 44. Remove `spa_routes` from the
  loader schema, resolver, assembler and `ModuleWiringSpec`; a manifest declaring it is refused with a
  naming message. Context: SA390 retired the SPA, but manifests can still declare `spa_routes`, and
  nothing consumes it.
  **Files:**
  - under `quickscale_core/src/quickscale_core/`: `manifest/` (the loader, `resolver.py`,
    `resolver_wiring.py`, `assembler.py`, and the `loader_derivation*.py` and `derivation.py` that
    `git grep spa_routes` hits), `module_wiring.py` and `url_prefixes.py`
  - `quickscale_core/tests/test_url_prefixes.py` and `test_module_wiring.py`
  - `quickscale_core/tests/fixtures/sa90_emission_manifests.json`, if it carries the field

  **Acceptance:**
  - A manifest with `spa_routes` is refused with a message naming the field.
  - Every shipped manifest loads.
  - `git grep spa_routes` leaves only the refusal, its test and historical docs.

  **Dependencies:** —. **Gate:** task tier (core).
  **Why:** no inert manifest surface.
- [ ] **SA424 — Clean SPA-retirement residue and resolve rule references. Tier 2-full; Track 2.**
  **Scope:** coherence `spa-retirement-residue`, option (a), gap 45. Remove the three seam-table
  instructions; checklist names `_TEMPLATE_MODULE_URLS` only; add a retired-rule-31 stub; update the
  five manifest comments, blog README and the core/orgs docstrings; add a docs check that resolves
  rule numbers and rejects retired seam/client-hook identifiers in authoritative docs (historical
  contract text exempt). Context: the coherence finding lists the exact stale lines. Find any
  remaining ones with `git grep -nE "rule 31|SPA|client hook|spa_" -- docs quickscale_modules quickscale_core/src`.
  **Files:**
  - `docs/technical/module_conventions.md`
  - the five `module.yml` files named in the finding
  - `quickscale_modules/blog/README.md`
  - the core `url_prefixes.py` and orgs docstrings
  - the docs check, added to `scripts/module_conventions/_docs_readme.py` (or a sibling) with tests
    in `scripts/tests_module_conventions/`

  **Acceptance:**
  - The check rejects a stale rule-31 citation and a retired seam identifier.
  - It accepts the cleaned tree.

  **Dependencies:** SA422, SA423. **Gate:** task tier plus docs checks.
  **Why:** coherence-audit item 4.

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA387 — Bring the convention guards under CC 21.**

#### Audit fixes — logging, DR, purge and CLI (wave A)

- [ ] **SA413 — Redact logs and bound the client-report sink. Tier 2-full; Track 3.**
  **Scope:** arch `log-redaction-absent` and tech `kit-report-sink-unthrottled-unredacted` as one
  policy (Decisions locked). Report-field allowlist with bounded message/source/stack and a
  token-stripped path; per-request entry cap; per-IP/user throttle; a shared redaction filter for
  token and email shapes in the generated JSON formatter; forms logs submission/form identifiers, not
  recipients. Keep the deliberate CSRF exemption. Context: the kit's client-error endpoint accepts
  any JSON from anonymous clients and logs it verbatim, with no cap or throttle. Logs elsewhere carry
  full URLs, including password-reset and invitation tokens, and email addresses.
  **Files:**
  - `quickscale_ui/src/quickscale_ui/reporting.py` and `static/quickscale_ui/js/qs-errors.js`
  - `quickscale_modules/forms/src/quickscale_modules_forms/_email.py`
  - under `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/`:
    `base.py.j2` and `production.py.j2`
  - tests

  **Acceptance:**
  - A many-entry post logs a bounded count.
  - A reset or invitation URL and a recipient address never reach captured logs.
  - Throttling answers 429.
  - Unknown fields are rejected.

  **Dependencies:** —. **Gate:** task tier plus the generated-project lane and the kit browser lane.
  **Why:** tech-audit finding F1 and arch-audit finding F3.
- [ ] **SA407 — Redact DR URL errors and verify the backup database identity. Tier 2-full; Track 3.**
  **Scope:** tech `dr-backup-url-error-leaks-password` and `dr-capture-verifies-wrong-database`
  (share `_connection.py`). Never interpolate the URL or psycopg2 text; report the variable name and
  parse error class/position. Fail closed when the resolved NAME/HOST/PORT differs from the database
  the migration preflight read, or run the preflight on the resolved connection; document the proxy
  alias exception. Context: a malformed database URL currently produces an error message that
  contains the URL, password included. Capture can also verify migrations against one database and
  dump another when the URL and the Django settings disagree.
  **Files:**
  - under `quickscale_core/src/quickscale_core/dr_engine/`: `_connection.py`, `_metadata.py` and
    `_capture.py`
  - under `quickscale_cli/src/quickscale_cli/commands/`: `dr_commands.py` and `_dr_adapter.py`
  - tests

  **Acceptance:**
  - A synthetic password is absent from the exception, the CLI output and the sidecar.
  - A capture with two scratch databases refuses.

  **Dependencies:** —. **Gate:** task tier (DR PostgreSQL integration).
  **Why:** tech-audit findings F3 and F5.
- [ ] **SA408 — Share one lifecycle lease between purge, restore and media sync. Tier 2-full; Track 3.**
  **Scope:** tech `purge-restore-no-mutual-exclusion`. One cross-process lease (under `BASE_DIR` or a
  PostgreSQL advisory lock) held for the whole operation by purge, restore and media sync; re-check
  the purge barrier after acquiring; reuse the stale-lease handling; document that they wait on each
  other. Additive and fail-closed; the risk stop rule applies. Context: today a restore can load a
  backup that still contains an organization a concurrent purge has just erased, which brings purged
  data back.
  **Files:**
  - under `quickscale_core/src/quickscale_core/dr_engine/`: `_lock.py`, `_restore.py` and `_media.py`
  - under `quickscale_modules/orgs/src/quickscale_modules_orgs/`:
    `management/commands/quickscale_orgs_purge_organization.py` and `_purge_support.py`
  - a disposable-PostgreSQL drill test

  **Acceptance:** the drill pauses a restore between preflight and load and starts a purge. It ends
  with the org absent or the restore refused, never both.
  **Dependencies:** —. **Gate:** task tier (DR and orgs integration).
  **Why:** tech-audit finding F2.
- [ ] **SA409 — Keep the purge completion time on a no-op heal. Tier 1; Track 3.**
  **Scope:** tech `purge-heal-advances-completion-time`. A no-op tombstone heal preserves the original
  terminal time and records heal provenance. Context: re-running purge on an already-purged org
  rewrites the completion time to "now". The barrier then wrongly rejects valid backups taken
  between the real purge and the heal.
  **Files:** orgs `_purge_support.py`, `quickscale_core/src/quickscale_core/dr_engine/purge_barrier.py`
  and tests. **Acceptance:** a backup captured between the purge and the heal is accepted.
  **Dependencies:** SA407 (tech-audit batch E order), SA408 (shared file). **Gate:** task tier.
  **Why:** tech-audit finding S4.
- [ ] **SA410 — Refuse ephemeral purge-journal locations. Tier 2-full; Track 3.**
  **Scope:** arch `media-ownership-unmodeled`, option 1 only; production replay stays in the SA339
  watch. In production settings, purge and backup refuse unless the journal path is a declared
  persistent location; `_journal_lock` no longer creates a missing store when recovery points exist;
  Railway guidance names the volume. Context: the purge journal records which orgs were erased, so a
  restore cannot resurrect them. On Railway its default path is on the container filesystem, which is
  wiped on every deploy, so the record silently disappears.
  **Files:**
  - `quickscale_core/src/quickscale_core/purge_authority.py`
  - `_purge_authority_journal.py` (`_journal_lock`)
  - a new system check
  - the generated `settings/production.py.j2`
  - `docs/deployment/railway-operations.md`

  **Acceptance:**
  - Purge refuses in a container without a declared journal.
  - Capture after a dropped journal refuses, naming the lost history.

  **Dependencies:** SA408; SA413 (generated production settings).
  **Gate:** task tier plus the generated-project lane.
  **Why:** arch-audit finding F5.
- [ ] **SA411 — Refuse unsafe update resume; `remove` refuses an open journal. Tier 2-full; Track 3.**
  **Scope:** tech `cli-update-resume-clobbers-later-work` (batch C). Resume refuses when any commit in
  `pre_update_head..HEAD` lacks the transaction id; each restored path must match the baseline or a
  recorded transaction output; `quickscale remove` refuses while an update journal exists.
  Context: when `quickscale update` is interrupted, it writes a journal. Resuming from that journal
  currently restores the baseline files, which reverts any commits or edits the user made after the
  interruption.
  **Files:** under `quickscale_cli/src/quickscale_cli/commands/`: `_module_update_helpers.py`,
  `_module_update_io.py`, `_module_update.py` and `remove_command.py`. Also the CLI tests.
  **Acceptance:**
  - A dependency edited after the interruption is refused, not reverted.
  - Remove-then-resume refuses.

  **Dependencies:** —. **Gate:** task tier (CLI).
  **Why:** tech-audit finding F8.

## Out of scope for this release

<a id="out-of-scope"></a>
<a id="deferred-property-portal"></a>

The property portal chain resumes on top of the deployed `bap-web` when that project resumes; re-add
it to the scheduling table then. Before it starts, settle the extension surface under the
[extension contract](module-extension.md): no public API in `listings` and no generic property behavior
in generated projects.

| Task | Scope | Depends on |
|---|---|---|
| SA153 (j) | Close search → detail → inquiry gaps on `buenosairesproperties.com` over a project-owned JSON read API; test organization isolation under the restricted role and extension declarations, with module data through managed hooks (Tier 2-full). Acceptance: served documents, sitemap/robots, journey with isolation, `manage.py check`. | bap-web resumption |
| SA153 (f) | Deploy and re-prove the journey on the live site with operator approval and a tested deploy-revert path (Tier 2-full). | SA153 (j) |
| SA154 | Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 |
| Template eject | `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), story ID. DRF stays and theme switching is refused permanently (2026-11-11); scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked);
the env renames have shipped. Unchanged: product packages,
the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`.

| Slice | Scope and files | Depends on | Tier | Rollback and checks |
|---|---|---|---|---|
| N2 | `orgs` + `auth` packages: `pyproject.toml`, `src/qs_orgs/` + `src/qs_auth/`, 8 importing modules (58 files), 6 frozen migration imports, manifest copies, `runtime/seam.py`, `manifest/entry_point.py`, `module_wiring.py`, `migration_hashes.py`. | MIG | 2-full | Revert; `check-module-core-imports`, `check-core-compat`, orgs/auth integration. |
| N3 | `orgs` + `auth` labels: tables, constraints, `django_migrations`, content types, permissions, tenancy refs, `AUTH_USER_MODEL`, user table, template/static/tag/command surfaces, namespaces, manifests, label-derived keys, 6 frozen `dependencies`; RLS policy names stay. | N2, MIG | 2-full | Pre-release backup restore (no live downgrade); migration topology, RLS conformance, orgs/auth integration; downstream table counts and catalog parity. |
| N4 | `analytics` + `storage`: package, label, tag library, command, `app_name`, templates, settings, keys; no migrations or RLS. | N3 | 2-full | Revert; both module integration suites, conventions; downstream table counts. |
| N5 | `notifications` + `backups`: package, label, tables, constraints, `django_migrations`, content types, permissions, commands, templates, manifests, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, conventions; downstream table counts and catalog parity. |
| N6 | `blog` + `listings`: package, label, constraints, 4 migrations, RLS targets, `django_migrations`, content types, permissions, templates/static, namespaces, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, `pg_policies` 22/44 parity, downstream parity. |
| N7 | `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance, downstream parity. |
| N8 | `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, downstream parity. |
| N11 | Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin. | — | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
| N12 | Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make ci-e2e`. |
| N13 | Backup archives: restore maps or refuses pre-rename table names. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | Downstream bap-web/experto-ai-web: env rename, leftover-variable refusal, schema/table migration, backup and restore, republish/reseal, operator-gated. | N2–N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make release-gate`. |

No slice migrates or deletes durable records, except the reviewed naming slices' table renames on the two
accepted downstream sites ([naming-conventions.md](../planning/naming-conventions.md), accepted 2026-11-07);
every data-migration slice names a backup-based rollback and downstream parity check.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`, after SA421) | 2 | The migration release (MIG re-freeze) or a new tenant M2M a project needs. Then pick explicit org-scoped through models with RLS or a same-org trigger, as appended migrations or inside the re-freeze; Tier 2-full per module after the decision. |
| SA339 production activation (arch `media-ownership-unmodeled`) | 1–3 | First real upload/erasure requiring restore-surviving purge authority. First establish legacy history and retention authority, media identity, fail-closed coverage of every restore entry and a tested recovery path; then decompose into Tier 1/2 tasks or keep out of scope. Until then, refuse recovery that cannot prove recorded purges survive. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** see [decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
Not `complete`: coherence `coverage` rows B–U marked `partial` (P, Q inert). Continuation: SA427 reruns all three audits.
The closeout task does not turn these into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
