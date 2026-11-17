# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the SA427 re-audits of `68d55acb62c451a7e372ee5e50e086adf34cefd2` (2026-11-17),
> schemas `arch-audit/v12`, `tech-audit/v7`, `coherence-audit/v3`, each `run: complete`. Wave A
> (SA407–SA426, scheduled by SA399 from the SA398 audits) has landed; SA428 scheduled the re-audit's
> findings as SA429–SA440 (wave B) below, closed by SA441.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. M4 (steps 13–14) and M5 (quality check, audits, the SA407–SA426 fixes, a second quality check
   and fresh base project, a re-audit, its SA429–SA440 fixes, a third quality check and fresh base
   project, both site migrations) pass in order; then SA397 ships v0.90.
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
  `make release-gate`) runs only in SA448, SA441 and SA397, and on a task that touches shared build,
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
| Module names in core and kit (2026-11-17) | coherence `core-module-name-references`, arch `core-holds-module-vocabulary` | Audit option (c), hybrid: the restore gate becomes an explicit restore-request parameter (as `decisions.md` already says) and `module_architecture.md` is amended to agree; the purge-journal predicate becomes a capability its consumers declare through the existing registrar; storage imports and the backup-connection env names stay as listed rule 37 exceptions until storage exposes a capability. Env-var names are unchanged. Chosen 2026-11-17. Every remaining site is a rule 37 exception with a reason and a revisit trigger, and the debt is tracked under Deferred and monitored. |
| Recovery authority (2026-11-17, user decision) | arch `media-ownership-unmodeled` option 1, tech watch `lifecycle-lease-host-local` | Goals: back up and restore in Railway and locally without resurrecting a purged organization, and copy a production database to staging or local for testing. Purge history moves into the database (a table restore never overwrites) and every backup carries its history as of capture (B+C). Precedence: no history wins; a restore applies the **union** of the target's current history, the backup's history and, for a cross-database restore, the source database's current history, so a purge is never undone by a restore. The lifecycle lease becomes a PostgreSQL advisory lock on the target. The file journal retires after the cutover (SA436, SA437, SA442–SA444). Replaces the option 2 plan; SA339's other preconditions (media identity, retention authority) are unchanged. |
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
| SA429 | Wave B: roster export; publish path reads it | 1 | — | Required |
| SA430 | Wave B: CI and install stations read the roster | 1 | SA429 | Required |
| SA431 | Wave B: key kit Bandit suppressions by file and test ID | 1 | SA430 | Required |
| SA432 | Wave B: contract check that every LOGGING handler redacts | 1 | — | Required |
| SA434 | Wave B: refuse leftover retired env vars | 2 | — | Required |
| SA436 | Wave B: record purge history in the database | 2 | — | Required |
| SA437 | Wave B: in-place restore re-applies the database purge history | 2 | SA436, SA438 | Required |
| SA442 | Wave B: advisory lock replaces the lifecycle lease file | 2 | SA437 | Required |
| SA438 | Wave B: restore gate as an explicit request parameter | 3 | — | Required |
| SA439 | Wave B: purge-journal applicability as a declared capability | 3 | SA437, SA438 | Required |
| SA440 | Wave B: open-world module-name detector over core and kit | 3 | SA439 | Required |
| SA443 | Wave B: backups carry purge history; cross-database restore applies it | 3 | SA437, SA440 | Required |
| SA444 | Wave B: retire the file purge journal | 3 | SA442, SA443 | Required |
| SA448 | M5: full quality check and fix iteration after wave B | 1 | SA431, SA432, SA434, SA444 | Required |
| SA441 | M5: third quality check and fresh base project | 1 | SA448 | Required |
| SA395 | M5: migrate experto-ai-web (step 15) | 1 | SA441 | Required |
| SA396 | M5: migrate bap-web (step 15) | 1 | SA395 | Required |
| SA397 | M5: release v0.90 | 1 | SA396 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
Wave A ✓ ─► ✓ SA400 ─► ✓ SA427 (re-audit) ─► ✓ SA428 (schedule)

         Wave B (re-audit fixes)                               M5
Track 1: SA429 ─► SA430 ─► SA431 ─► SA432 ──────────────┐
Track 2: ✓ SA433 ─► SA434 ─► SA436 ─► SA437 ─► SA442 ───────────┐   │
                                       ▲      ▼                    ▼   │
Track 3: ✓ SA435 ─► SA438 ─────────────┘─► SA439 ─► SA440 ─► SA443 ─► SA444 ┴─► SA448 ─► SA441 ─► SA395 ─► SA396 ─► SA397
Cross-track: SA438 (3) ─► SA437 (2), shared `_restore.py`; SA437 (2) ─► SA439 and SA443 (3), shared
`purge_authority.py` and the history store; SA442 (2) ─► SA444 (3).
Next ready work: SA434 (Track 2), SA438 (Track 3). SA429 (Track 1) is in progress.
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA429 → SA430 → SA431 → SA432 → SA448 → SA441 → SA395 → SA396 → SA397 | SA448 waits for Tracks 2 and 3 | SA448 joins all tracks | Owns release stations (`publish.yml`, `ci.yml`, `e2e.yml`, publish/install scripts), the workspace roster, `security_suppressions.json`, the contract vintage gate and `project_contract.yml` checks; M5 closeouts |
| 2 | SA434 → SA436 → SA437 → SA442 | SA437 after SA438 | SA439, SA443, SA444 (Track 3), SA441 | Owns listings services, the runtime env-var refusal, the database purge-history table and its write/re-apply path, `dr_engine/_lock.py` (advisory lock) |
| 3 | SA438 → SA439 → SA440 → SA443 → SA444 | SA439 and SA443 after SA437; SA444 after SA442 | SA437 (Track 2), SA441 | Owns `dr_engine/_connection.py`, `_restore.py`, `adapter.py`, `recovery.py`, the backups restore path, then `purge_authority.py` (after SA437), rule 37/rule 5 detectors and `module_conventions.md` |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA429 (in progress) | no | — | after its gate | after review, serialized queue | — |
| 2 | SA434 | yes | yes | after its gate | after review, serialized queue | — |
| 3 | SA438 | yes | yes | after its gate | after review, serialized queue | — |

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
Wave A (SA407–SA426), SA400, SA427 and SA428 have landed. Wave B, from the SA427 re-audit:

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA429 | arch `package-roster-hand-enumerated` (Finding 1, option 1: publish half) | 2-full | 1 | — | B |
| SA430 | arch `package-roster-hand-enumerated` (CI/install half) | 2-fast | 1 | SA429 | B |
| SA431 | arch `package-roster-hand-enumerated` (line-pinned kit suppressions) | 2-fast | 1 | SA430 | B |
| SA432 | coherence gap 49 (`sa413-log-redaction` presence-only check) | 2-fast | 1 | — | B |
| SA434 | arch watch `env-retirement-no-generic-refusal` (trigger: SA395/SA396; arch red-flag note) | 2-full | 2 | — | B |
| SA436 | arch `media-ownership-unmodeled` (Finding 2, option 1: history in the database) | 2-full | 2 | — | B |
| SA437 | arch `media-ownership-unmodeled` (in-place restore) | 2-full | 2 | SA436, SA438 | B |
| SA442 | arch `media-ownership-unmodeled` (lease); tech watch `lifecycle-lease-host-local` | 2-full | 2 | SA437 | B |
| SA438 | coherence `core-module-name-references` (restore-gate authority) | 2-full | 3 | — | B |
| SA439 | coherence `core-module-name-references` (SA410 purge predicate) | 2-full | 3 | SA437, SA438 | B |
| SA440 | coherence `core-module-name-references`, gaps 48 and 50 | 2-full | 3 | SA439 | B |
| SA443 | arch `media-ownership-unmodeled` (backup-carried history; production-to-staging copy) | 2-full | 3 | SA437, SA440 | B |
| SA444 | arch `media-ownership-unmodeled` (retire the file journal) | 2-full | 3 | SA442, SA443 | B |
| SA448 | full quality check and fix iteration (as SA394) | 2-full | 1 | every wave-B sink | M5 |
| SA441 | third quality check and fresh base (as SA400) | 2-full | 1 | SA448 | M5 |

**Sizing notes.** Finding 1 (arch, S, 11 sites over 9 stations) exceeds one slice's file budget, so
it splits by station group: SA429 creates the export and guard, SA430 moves the remaining stations,
SA431 removes the line-pinned list. Finding 2 (option 1, user decision) touches erasure and
destructive restore, a high-risk shape as one task; it splits into five Tier 2-full slices that
each stay fail-closed: the database history is written beside the file journal first (SA436), read
by in-place restore (SA437), carried by backups and read cross-database (SA443), the lease moves to
the database (SA442), and only then does the file journal retire (SA444). Its one-way door closes
cheapest now, before any real erasure exists; if discovery finds recorded production purges, the
risk stop rule applies and their migration becomes its own slice. Coherence item 2 as one task carries interdependent
decisions across the restore gate, the purge predicate and the detector (a Tier 3 shape); with
option (c) locked above it splits into three Tier 2-full slices, ordered so each decision lands
before the next slice consumes it. No wave-B task is Tier 3. Arch Finding 3 (tenant M2M) stays
deferred to the migration release; tech watch `gate-recipes-not-roster-derived` and the other new
watches stay with the audits (see Deferred and monitored).

**Parallelism.** Wave B runs on three tracks with disjoint ownership. Same-track edges serialize
shared files: SA429–SA431 share `publish.yml`/`ci.yml` and the security scripts; SA436, SA437 and
SA442 share `purge_authority.py` and the history store; SA438 follows SA435 on `_restore.py` and
`recovery.py`. Cross-track edges: SA438 → SA437 (`_restore.py`), SA437 → SA439 and SA443
(`purge_authority.py`, history store), SA442 → SA444. SA432 is
independent. SA448 joins every wave-B sink, then SA441; M5 is then one serial chain, each step consuming the
green commit of the one before it. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: the workspace roster and its export, release stations (`.github/workflows/publish.yml`, `ci.yml`, `e2e.yml`, `scripts/check_release_published.py`, `prepare_publish.py`, `publish.sh`, `_installed_wheel_venv.sh`, `install_global.sh`), `security_suppressions.json` and its checker, `project_contract.yml` checks and the vintage gate, kit templatetags; M5 closeouts.
- Track 2 owns: listings services; the runtime retired-env refusal; the database purge-history table, `runtime/purge_authority.py` until SA437 merges, and `dr_engine/_lock.py`.
- Track 3 owns: `dr_engine/_connection.py`, `_restore.py`, `adapter.py`, `recovery.py`; the backups restore command and admin path; `runtime/purge_authority.py` after SA437; orgs/backups `apps.py` registrations; rule 5/rule 37 detectors and `module_conventions.md`.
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
- **Audit shorthand.** `tech F8`, `S4` and `batch C/E` are finding and batch labels from the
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

- [x] **SA412 — Gate per-step contract identity.**
- [x] **SA414 — Make the generated Vitest lane collect its tests.**
- [x] **SA426 — Derive the closed-ticket and count pins.**
- [x] **SA425 — Derive gate package roots and gate the kit version.**
- [x] **SA415 — Move kit wiring into kit-owned shell fragments. Tier 2-full; Track 1.**
- [x] **SA416 — Give htmx a CSRF token under the HttpOnly cookie. Tier 2-full; Track 1.**
- [x] **SA417 — Render the VIEW-AS banner from the shell. Tier 2-full; Track 1.**

#### Re-audit fixes — release roster and contract checks (wave B)

- [ ] **SA429 — Export the workspace roster; the publish path reads it. Tier 2-full; Track 1.**
  **Scope:** arch `package-roster-hand-enumerated`, option 1, first half: add a
  `scripts/workspace_packages.py --format=shell|json` export and make the publish path derive its
  distribution list from it: `publish.yml:294` `PACKAGES=(…)` and the `:259` codecov list,
  `check_release_published.py:43`, `prepare_publish.py`, `publish.sh`, `_installed_wheel_venv.sh`.
  Add the guard: a roster test fails when a release station holds a literal distribution list
  (stations not yet migrated are listed as pending in the test; SA430 empties that list).
  **Files:** `scripts/workspace_packages.py`, `scripts/test_workspace_packages.py`,
  `.github/workflows/publish.yml`, `scripts/check_release_published.py`, the publish shell scripts.
  **Acceptance:** dropping `quickscale-ui` from the roster changes what publish builds and verifies,
  with no other edit (dry run); the guard rejects a reintroduced literal list.
  **Dependencies:** —. **Sizing:** the station inventory and the shell-consumption pattern need
  discovery; one concern. **Gate:** release tier (shared release infrastructure).
  **Why:** the N2 rename otherwise edits 11 sites with silent misses.
- [ ] **SA430 — CI and install stations read the roster. Tier 2-fast; Track 1.**
  **Scope:** the second half of option 1, on SA429's export and guard: `ci.yml` codecov files and
  lane flags (the six `--ui` sites SA425 added), `e2e.yml`, and the `install_global.sh:316-321`
  per-package build block. Empty the guard's pending list. **Files:** `.github/workflows/ci.yml`,
  `.github/workflows/e2e.yml`, `scripts/install_global.sh`, the roster test. **Acceptance:** the
  guard passes with no pending station; `make ci` lanes and coverage uploads are unchanged for
  today's roster. **Dependencies:** SA429. **Gate:** release tier (CI). **Why:** finishes Finding 1's
  station list.
- [ ] **SA431 — Key kit Bandit suppressions by file and test ID. Tier 2-fast; Track 1.**
  **Scope:** arch Finding 1 recommendation, second part: replace the 20 line-pinned `quickscale_ui`
  entries in `scripts/security_suppressions.json` with file-plus-test-ID entries (or fix the code
  where trivial), teach the checker that form, and refuse new line-only entries for that package.
  **Files:** `scripts/security_suppressions.json`, its checker and test. **Acceptance:** an edit
  that shifts lines in a suppressed kit file needs no re-pin; a new unsuppressed finding still fails.
  **Dependencies:** SA430 (shared security/CI scripts). **Gate:** release tier. **Why:** line pins
  churn with every kit edit (SA417 re-pinned all 20).
- [ ] **SA432 — Contract check that every LOGGING handler redacts. Tier 2-fast; Track 1.**
  **Scope:** coherence gap 49: the `sa413-log-redaction` adoption check accepts a project when
  `"redaction": {` appears. Check instead that every handler in every `LOGGING` block lists the
  `redaction` filter, and tighten the generator test the same way. Per the contract step identity
  decision, a semantic check change needs a new step ID (`-v2`). **Files:** `project_contract.yml`,
  the adoption check, `test_templates.py` near `:1252-1263`. **Acceptance:** rejecting control: a
  production `mail_admins` handler without the filter; accepting control: the current templates;
  the vintage gate passes. **Dependencies:** —. **Gate:** task tier plus generated-project lane.
  **Why:** the guard checks presence, not coverage.

#### Milestone M5 — real-world check (step 15)

The two website migrations are the last proof that everything works. Order: every task above
lands, then the wave-A audit fixes (SA407–SA426), SA400, the re-audit (SA427), its
wave-B fixes (SA429–SA444), SA448, SA441, the two sites, the release. **Fix until pass:** a step is
never closed red and the next never starts on a red one. A fault found
in a site migration is fixed in QuickScale (with its test), not by a site-only workaround; the
site itself is fixed only for project-owned code. After a QuickScale fix during SA395 or SA396,
rerun the SA441 checks before continuing. Every push, deploy, restore and deletion is operator-gated.

- [x] **SA394 — Run the full quality check.**
- [x] **SA398 — Run the architecture, technical and coherence audits.**
- [x] **SA399 — Schedule the audit findings.**
- [x] **SA400 — Rerun the full quality check and build a fresh base project.**
- [x] **SA427 — Re-run the architecture, technical and coherence audits.**
- [x] **SA428 — Schedule the re-audit findings.**
- [ ] **SA448 — Run the full quality check and fix iteration after wave B. Tier 2-full; Track 1.**
  **Scope:** as SA394 before the SA398 audits: after every wave-B task (SA429–SA444) merges, run
  `make ci-e2e`, then `make release-gate`; generate a project from the candidate with every module
  and walk its public and logged-in pages JS-off and JS-on. Fix every failure in QuickScale with its
  test and rerun until both the gates and the base project pass (a fix past Tier 2 splits into its
  own ticket first). **Files:** whatever the failures name. **Acceptance:** gates green and every
  page renders on one commit. **Dependencies:** SA431, SA432, SA434, SA444 (with their predecessors,
  every wave-B task). **Gate:** release tier.
  **Why:** wave B changed restore, purge and release tooling; its fallout is fixed before the
  confirming pass.
- [ ] **SA441 — Rerun the full quality check and build a fresh base project. Tier 2-full; Track 1.**
  **Scope:** on the SA448-green commit: `make ci-e2e` and `make release-gate`, fix
  every failure in QuickScale with its test (a fix past Tier 2 splits into its own ticket before
  continuing); generate a project with every module and walk its public and logged-in pages JS-off
  and JS-on. **Files:** whatever the failures name. **Acceptance:** gates green and every page
  renders. **Dependencies:** SA448. **Gate:** release tier.
  **Why:** the M5 entry gate again, on the wave-B commit SA395 starts from.
- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full; Track 1.**
  **Scope:** step 15, smallest site first. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally, green. (b) operator-gated deploy after a tested deploy-revert drill. **Files:** the site
  repo; QuickScale fixes with their tests. **Acceptance:** served pages and login pass on the live
  site; revert restores the previous revision. **Dependencies:** SA441; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA441 checks.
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
  **Scope:** when SA395, SA396 and SA441 are green on the final commit: `make release-gate`, merge
  `v90` into `main`, tag, publish, release notes. Tag push and PyPI upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the tag's wheels install.
  **Dependencies:** SA396. **Gate:** release tier.
  **Why:** finish-line goal 2.

### Track 2 — Module service and model behavior

- [x] **SA386 — Split `qs_ui.py` under the large-file limit.**

#### Module extension standardization

- [x] **SA406 — Rewrite the extension contract to the four-surface model.**

#### Audit fixes — module behavior and declarations (wave A)

- [x] **SA418 — Save only changed CRM fields and refuse protected deletes as 409.**
- [x] **SA419 — Validate listing price and forms date filters; keep derived fields on partial saves.**
- [x] **SA420 — Keep the original error when tenant-scope cleanup fails.**
- [x] **SA421 — Derive the tenant M2M through-table classification.**
- [x] **SA422 — Declare the orgs kit dependency and name real template answers.**
- [x] **SA423 — Retire the inert `spa_routes` manifest field. Tier 2-fast; Track 2.**
- [x] **SA424 — Clean SPA-retirement residue and resolve rule references. Tier 2-full; Track 2.**

#### Re-audit fixes — listings, env retirement, recovery location (wave B)

- [x] **SA433 — Report only price errors as price errors on listing publish. Tier 1; Track 2.**
- [ ] **SA434 — Refuse leftover retired QuickScale env vars at startup. Tier 2-full; Track 2.**
  **Scope:** arch watch `env-retirement-no-generic-refusal`, whose trigger is SA395/SA396: a
  generated project that still sets a retired `QUICKSCALE_*` name (for example
  `QUICKSCALE_ENVIRONMENT`) is silently ignored today. Add one generic refusal (a system check or
  settings-load error naming the `QS_` replacement) driven by the ENV rename map, not a per-name
  list. Discover where the rename map lives and which settings load first. **Files:** the runtime
  settings/check module, the rename map, generated settings only if the check must be wired there
  (then with its adoption step), tests. **Acceptance:** a project with `QUICKSCALE_ENVIRONMENT` set
  refuses with the replacement name; one with only `QS_*` names starts; platform names
  (`DATABASE_URL`) are untouched. **Dependencies:** —. **Gate:** task tier plus generated-project
  lane. **Why:** the site migrations are the first real projects carrying old names.
- [ ] **SA436 — Record purge history in the database. Tier 2-full; Track 2.**
  **Scope:** Recovery authority decision, first slice: a purge writes its record (organization
  identity, purge ID, completion time) to a purge-history table that a restore never overwrites (a
  dedicated schema or a table excluded from dump and restore; discovery picks one), in the same
  transaction as the purge, beside the existing file journal. No reader changes yet. **Files:**
  `runtime/purge_authority.py`, the orgs purge command, an appended migration in the owning module
  (no edit to frozen migrations), tests. **Acceptance:** after a purge the table and the file journal
  agree; a dump excludes the table; a failed purge writes neither. **Dependencies:** —.
  **Sizing:** medium risk (erasure record), additive. **Gate:** task tier (orgs and backups
  integration). **Why:** the history must live with the data, not on one host.
- [ ] **SA437 — In-place restore re-applies the database purge history. Tier 2-full; Track 2.**
  **Scope:** restore reads the target's purge history before `pg_restore`, keeps it through the
  restore, and re-applies every recorded purge afterwards inside the same guarded operation (the
  union rule: a purge recorded after the backup was taken still wins). The live tombstone stays as a
  second barrier. Refuse when the history table is unreadable. **Files:** `dr_engine/_restore.py`,
  `runtime/purge_authority.py`, `purge_barrier.py`, tests. **Acceptance:** back up, purge org X,
  restore that backup into the same database: X is absent; the same flow in Railway and locally,
  and from `quickscale dr` against a remote target. **Dependencies:** SA436, SA438 (same restore
  files). **Sizing:** medium risk, fail-closed. **Gate:** task tier (backups integration,
  PostgreSQL). **Why:** goal (a), restore without resurrection on any host.
- [ ] **SA442 — Replace the lifecycle lease file with a database advisory lock. Tier 2-full; Track 2.**
  **Scope:** purge, restore and media sync take one PostgreSQL advisory lock keyed by the target
  database identity (SA407) over the privileged direct connection, not through a pooler; the
  `BASE_DIR` lease file retires with a transition in which an old-path lease still blocks.
  **Files:** `dr_engine/_lock.py`, its callers, tests, the `_lock.py` docstrings. **Acceptance:** a
  purge from one host blocks a restore from another host against the same database; two spellings
  of one host take one lock. **Dependencies:** SA437. **Sizing:** medium risk, bounded (arch watch
  `session-advisory-lock-pooling` names the pooler caveat). **Gate:** task tier (PostgreSQL
  integration). **Why:** the file lease only excludes on one host.

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA387 — Bring the convention guards under CC 21.**

#### Audit fixes — logging, DR, purge and CLI (wave A)

- [x] **SA413 — Redact logs and bound the client-report sink.**
- [x] **SA407 — Redact DR URL errors and verify the backup database identity.**
- [x] **SA408 — Share one lifecycle lease between purge, restore and media sync.**
- [x] **SA409 — Keep the purge completion time on a no-op heal.**
- [x] **SA410 — Refuse ephemeral purge-journal locations.**
- [x] **SA411 — Refuse unsafe update resume; `remove` refuses an open journal.**

#### Re-audit fixes — DR connection guards and module names in core (wave B)

- [x] **SA435 — Guard the backup connection on restore and post-restore.**
- [ ] **SA438 — Make the restore gate an explicit request parameter. Tier 2-full; Track 3.**
  **Scope:** coherence `core-module-name-references`, option (c) first part (Decisions locked):
  backups reads `QS_BACKUPS_ALLOW_RESTORE` and passes `allow_restore` on the restore request; core
  `recovery.py:363-373` stops reading the env var and refuses when the parameter is absent. Amend
  `module_architecture.md:140-142` to agree with `decisions.md:377-378`. **Files:**
  `dr_engine/recovery.py`, `_restore.py` if the request type lives there, the backups restore
  command and admin path, tests, both docs. **Acceptance:** core holds no `QS_BACKUPS_ALLOW_RESTORE`
  read; restore with the env var unset still refuses from every entry point; the two docs agree.
  **Dependencies:** —. **Sizing:** medium risk (a destructive-operation gate
  moves), fail-closed by default. **Gate:** task tier (backups integration). **Why:** the restore
  gate has two contradicting authorities.
- [ ] **SA439 — Declare purge-journal applicability as a capability. Tier 2-full; Track 3.**
  **Scope:** option (c) second part: replace the SA410 predicate (`purge_authority.py:226`, which
  names orgs' label and a backups setting) with a capability the consumers declare when they call
  the existing `register_purge_authority_check()` registrar from their `apps.py`. **Files:**
  `runtime/purge_authority.py`, orgs and backups `apps.py`, tests. **Acceptance:** core names no
  module in the predicate; with orgs and backups installed the check applies exactly as today; a
  project without either is unaffected. **Dependencies:** SA437 (Track 2, same file), SA438
  (decision order). **Gate:** task tier (orgs and backups integration). **Why:** a thirteenth purge
  consumer would otherwise edit core.
- [ ] **SA440 — Detect string-form module names in core and kit. Tier 2-full; Track 3.**
  **Scope:** gaps 48 and 50: an open-world detector over core and `quickscale_ui` for string
  constants `quickscale_modules_<m>`, `quickscale_<m>/`, `QS_<M>_`, `getattr(settings, "QS_…")`,
  `os.getenv("QS_<M>_…")` and `import_module`/`is_installed` arguments, keyed to rule 37's
  allowlist. Add the kit tree to rule 37's corpus. List the remaining sites with reasons: storage
  imports, the backup-connection env names, and `_shell.py`'s orgs entries (module-owned
  registration stays the arch lead `kit-shell-fragment-registration`). Each new exception entry
  states its reason, its revisit trigger and the conforming fix (the Deferred and monitored row
  "Module names left in core and kit"), and the conformance harness fails on an entry without
  them. **Files:**
  `scripts/module_conventions/rules_identity.py`, `_core_ast.py`, their tests,
  `module_conventions.md` (rule 37 list). **Acceptance:** rejecting controls (fixtures of the
  pre-SA438/SA439 `recovery.py:373` and `purge_authority.py:226` forms); accepting controls
  `runtime/urls.py:127` and `module_options.py`; the tree passes with every remaining site listed.
  **Dependencies:** SA439 (and through it SA438). **Gate:** task tier (convention gate).
  **Why:** the rule 5/37 detectors miss these forms.
- [ ] **SA443 — Backups carry purge history; cross-database restore applies it. Tier 2-full; Track 3.**
  **Scope:** capture stores the source's purge history as of capture in the artifact's metadata,
  with the source database identity. A restore into a different database (production to staging or
  local) applies the union of the target's history, the artifact's history and the source's current
  history read over a declared read-only source connection; it refuses when the source history is
  unreachable, since a purge after capture would otherwise return. Document the copy workflow.
  **Files:** `dr_engine/_capture.py`, `_metadata.py`, `_restore.py`, the backups restore command,
  tests, `railway-operations.md`. **Acceptance:** capture production, purge X there, restore the old
  artifact into a local database: X is absent; with the source unreachable the restore refuses.
  **Dependencies:** SA437 (history store), SA440 (Track 3 order on `_restore.py`). **Sizing:**
  medium risk, fail-closed. **Gate:** task tier (backups integration, two scratch databases).
  **Why:** goal (b), copy production for testing without resurrecting an erased organization.
- [ ] **SA444 — Retire the file purge journal. Tier 2-full; Track 3.**
  **Scope:** once SA437, SA442 and SA443 read only the database history, remove the file journal,
  `QS_PURGE_AUTHORITY_DIRECTORY`, the SA410 path rule and the volume guidance, with an adoption step
  and a startup refusal that names the retired variable. A project with an existing file journal
  imports it into the table once, verified, before the file is ignored. **Files:**
  `runtime/purge_authority.py`, generated settings and `railway.json.j2` notes, `project_contract.yml`,
  operator docs, tests. **Acceptance:** a fresh project has no journal setting; an existing journal
  imports with matching counts; the vintage gate passes. **Dependencies:** SA442, SA443.
  **Gate:** task tier plus generated-project lane. **Why:** one authority, not two.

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
| SA445 | Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released, SA440; earlier on a second media provider |
| SA446 | Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released, SA440; earlier on the N5 backups rename |
| SA447 | Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released, SA440; earlier on a second shell-fragment module |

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
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 | Scheduled after the release as SA445–SA447 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447). SA440's detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`, re-verified 2026-11-17; check slice SA421 landed; tech watch `tenant-m2m-mixed-through-unclassified`) | 2 | The migration release (MIG re-freeze) or a new tenant M2M a project needs. Then pick explicit org-scoped through models with RLS or a same-org trigger, as appended migrations or inside the re-freeze; Tier 2-full per module after the decision. |
| SA339 production activation (arch `media-ownership-unmodeled`; purge authority moves to the database in SA436–SA444) | 1–3 | First real upload/erasure. The purge-history store is delivered by wave B; still establish retention authority, media identity, fail-closed coverage of every restore entry and a tested recovery path; then decompose into Tier 1/2 tasks or keep out of scope. Until then, refuse recovery that cannot prove recorded purges survive. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** see [decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
Not `complete`: coherence pairs at `runs_sampled: 2` (`modules` B–V, `commands/J`, `docs-content/O`, `project-contract-steps` R/L, `theme` P/Q, `generator-templates/L`) and `packages/U`; arch `frontend-interaction-a11y` sampled. The next audit run must promote them; none is scheduled before v0.90.
The closeout task does not turn these into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
