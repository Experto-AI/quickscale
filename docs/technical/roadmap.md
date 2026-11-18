# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the wave-B re-audits of `fbe6bda98e699f9d412b32154fd3c1b1b5934e5f` (2026-11-18):
> `arch-audit/v12` and `tech-audit` `run: complete`, `coherence-audit/v4` `run: partial` (24 pairs
> still sampled). Wave B (SA429–SA449) is landed; this schedule addresses the 2026-11-18 findings
> (wave C), then a fresh audit round (SA458, SA459) before the M5 quality checks.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. The wave-C fixes, the SA458 audits and SA459's schedule, SA448, SA441 and both site migrations
   pass in order; then SA397 ships v0.90.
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
| Recovery authority (2026-11-17, user decision) | arch `media-ownership-unmodeled` option 1, tech watch `lifecycle-lease-host-local` | Goals: back up and restore in Railway and locally without resurrecting a purged organization, and copy a production database to staging or local for testing. Purge history moves into the database (a table restore never overwrites) and every backup carries its history as of capture (B+C). Precedence: no history wins; a restore applies the **union** of the target's current history, the backup's history and, for a cross-database restore, the source database's current history, so a purge is never undone by a restore. The lifecycle lease becomes a PostgreSQL advisory lock on the target. The file journal retires after the cutover (SA436, SA437, SA442–SA444b). Replaces the option 2 plan; SA339's other preconditions (media identity, retention authority) are unchanged. |
| Database-loss recovery (2026-11-18, user answers in tech audit) | tech `dr-cross-db-restore-blocked-when-source-lost`, `restore-reapply-not-guaranteed-after-pg-restore`; arch `purge-history-shares-database-fate` option 2 | Disaster recovery into a replacement database is critical and outranks purge continuity. A lost source is an explicit, typed, recorded override on the restore request (never implied by `--yes`), read by backups and passed to core like `allow_restore`; core reads no new env var. The restore unions the captured history of every retained report, not just the restored one. Arch option 1 (an out-of-database purge record) waits for the SA339 activation watch. 0.89 upgrades are unsupported; PgBouncer/pooling is unsupported. |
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
| SA450 | Wave C: explicit source-lost override for a cross-database restore | 3 | — | Required |
| SA451 | Wave C: restore unions the purge history of every retained report | 3 | SA450, SA452 | Required |
| SA452 | Wave C: guarantee purge re-apply after `pg_restore` commits | 2 | — | Required |
| SA453 | Wave C: a lock-release error does not mask a completed restore | 3 | SA451 | Required |
| SA454 | Wave C: align the retired-env guard with manifests, decouple and deploy preflight | 1 | — | Required |
| SA455 | Wave C: E2E triggers cover the roster inputs | 1 | — | Required |
| SA456 | Wave C: list the source-history env site under rule 37 and fix the probe trigger | 2 | SA450 | Required |
| SA458 | Re-run the architecture, technical and coherence audits after wave C | 1 | SA453, SA454, SA455, SA456 | Required |
| SA459 | Schedule the SA458 findings (wave D) | 1 | SA458 | Required |
| SA448 | M5: general quality check and fix iteration after the SA458 audit | 1 | SA459 | Required |
| SA441 | M5: third quality check and fresh base project | 1 | SA448 | Required |
| SA395 | M5: migrate experto-ai-web (step 15) | 1 | SA441 | Required |
| SA396 | M5: migrate bap-web (step 15) | 1 | SA395 | Required |
| SA397 | M5: release v0.90 | 1 | SA396 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         Wave C (2026-11-18 audit fixes)                Audit round       M5
Track 1: SA455 ─► SA454 ──────────────────────┐
Track 2: SA452 ─┬──────────► SA456 ───────────┼─► SA458 ─► SA459 ─► SA448 ─► SA441 ─► SA395 ─► SA396 ─► SA397
Track 3: SA450 ─┴─► SA451 ─► SA453 ───────────┘
Cross-track: SA450 (3) ─► SA456 (2); SA452 (2) ─► SA451 (3); every wave-C sink ─► SA458 (1).
Next ready work: SA455 and SA454 (Track 1), SA452 (Track 2), SA450 (Track 3).
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA455 → SA454 → SA458 → SA459 → SA448 → SA441 → SA395 → SA396 → SA397 | SA458 waits for SA453 (3) and SA456 (2) | SA458 joins all tracks | Owns release stations and the E2E trigger generator (`scripts/_sync_ci_gate_e2e.py`, `e2e.yml`), the workspace roster, `security_suppressions.json`, the vintage gate, the runtime retired-env guard (`runtime/_env_retirement.py`), the module `*_env_var` manifest options and the Railway deploy preflight; audit rounds and M5 closeouts |
| 2 | SA452 → SA456 | SA456 waits for SA450 (3) | SA451 (3) | Owns `_purge_replay.py`, orgs `_purge_history.py` and its system check; SA456 owns `rules_identity.py`'s rule 37 table and `_purge_barrier.py`'s listed trigger text. SA452's `_restore.py` edit lands before SA451 touches the same file |
| 3 | SA450 → SA451 → SA453 | SA451 waits for SA452 (2) | SA456 (2) | Owns `_cross_database.py`, the backups restore command, `quickscale dr` restore wiring, `_lock.py`, `recovery.py` and the DR runbook sections of `railway-operations.md`/`module_architecture.md`; all three tasks share the restore command, so they run in order |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA455 | yes | yes | after its gate | after review, serialized queue | — |
| 2 | SA452 | yes | yes | after its gate | after review, serialized queue | — |
| 3 | SA450 | yes | yes | after its gate | after review, serialized queue | — |

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA450 | tech `dr-cross-db-restore-blocked-when-source-lost` (S2, batch H1); arch `purge-history-shares-database-fate` option 2 (override half) | 2-full | 3 | — | C |
| SA451 | arch `purge-history-shares-database-fate` option 2 (retained-report union); tech tooling gap "DR drill into a fresh database" | 2-full | 3 | SA450, SA452 | C |
| SA452 | tech `restore-reapply-not-guaranteed-after-pg-restore` (S3, batch H2); arch watch `restore-outcome-not-durable` and Finding 1 detection signal | 2-full | 2 | — | C |
| SA453 | tech `restore-release-error-masks-completed-restore` (S4, batch J) | 1 | 3 | SA451 | C |
| SA454 | tech `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv`, `deploy-preflight-misses-guard-refused-vars` (S4, batch I) | 2-full | 1 | — | C |
| SA455 | tech `e2e-trigger-paths-omit-roster-inputs` (S4, batch K) | 1 | 1 | — | C |
| SA456 | coherence `core-module-name-references` re-run recheck, gap 51 | 1 | 2 | SA450 | C |
| SA458 | next audit round; coherence full census of the 24 sampled pairs and `packages/U` | 2-full | 1 | every wave-C sink | audit |
| SA459 | schedule SA458's findings | 2-full | 1 | SA458 | audit |
| SA448 | general quality check and fix iteration (as SA394) | 2-full | 1 | SA459 and its wave | M5 |
| SA441 | third quality check and fresh base (as SA400) | 2-full | 1 | SA448 | M5 |

**Sizing.** No wave-C task is Tier 3. The restore batch (tech batch H) splits along its two
independent failure paths: the lost-source branch (SA450, then its retained-report widening SA451)
and the post-commit re-apply branch (SA452). Neither is an incompatible transition: the override is
additive and opt-in, the union only adds purges, and the marker plus check only refuse. The three
env-guard S4s are one Tier 2-full concern (batch I: one guard, its manifest grammar and its one
reuse) rather than three Tier 1 tasks. SA453, SA455 and SA456 are single bounded fixes (Tier 1).
Watch-only items (arch watchlist, tech watchlist, arch Finding 2) stay in Deferred and monitored.

**Parallelism.** Tracks 1, 2 and 3 start together. Track 1's env-guard and E2E work shares no file
with the restore path. SA452 (Track 2) and SA450 (Track 3) touch disjoint files (`_restore.py`,
`_purge_replay.py`, orgs versus `_cross_database.py`, the restore command); SA451 reads both and
waits for each. SA456 lists the env-read sites that exist after SA450. SA458 joins every track.
These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: the workspace roster and its export, release stations (`.github/workflows/publish.yml`, `ci.yml`, `e2e.yml`, `scripts/check_release_published.py`, `prepare_publish.py`, `publish.sh`, `_installed_wheel_venv.sh`, `install_global.sh`) and the E2E trigger generator (`scripts/_sync_ci_gate_e2e.py`), `security_suppressions.json` and its checker, `project_contract.yml` checks other than the log-redaction step and the vintage gate, kit templatetags; the runtime retired-env refusal (`runtime/_env_retirement.py`), the modules' `*_env_var` manifest options and `quickscale_cli/.../_deploy_service_config.py` (SA454); audit rounds and M5 closeouts.
- Track 2 owns: listings services; the orgs purge-history table, its writer, `_purge_history.py`, its replay-pending marker and system check, and SA444a's import command; `dr_engine/_purge_replay.py`; rule 37's exception table in `scripts/module_conventions/rules_identity.py` and the `_purge_barrier.py` listed-site text (SA456).
- Track 3 owns: `dr_engine/_connection.py`, `_cross_database.py`, `_restore.py` (after SA452's edit), `_lock.py`, `adapter.py`, `recovery.py`; the backups restore command and admin path; `quickscale dr` restore wiring (`dr_commands.py`, `_dr_adapter.py`); `runtime/purge_authority.py`; orgs/backups `apps.py` registrations; rule 5 detectors, `module_conventions.md` and the log-redaction contract check; the DR runbook (`railway-operations.md`).
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `.github/workflows/`, convention/gate tests and generated-project locks
  serialize at merge. SA397 owns shared guides, CHANGELOG, audit status, this roadmap and generated docs.
- Parallel work requires disjoint write ownership and isolated databases, Compose projects and ports
  ([execution policy](validation_policy.md#candidate-review-and-integration)). Run shared checks after the join.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively. Merge `v90` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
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
- **Rule numbers.** "Rule 37" and "rule 5" are rows in
  [module_conventions.md](module_conventions.md). They are enforced by
  `scripts/check_module_conventions.py` and `scripts/module_conventions/`.
- **Gates.** "Task tier" and "release tier" are the tiers in
  [validation policy](validation_policy.md#validation-tiers). The vintage gate is
  `scripts/check_project_contract_vintage.py` (`make check-project-contract-vintage`). The
  generated-project lane renders a fresh project and runs its checks. To probe one offline, see
  `QS_SKIP_POETRY_LOCK=1` in [development.md](development.md).
- **Why.** The **Why** line on each task is the reason it is scheduled, not extra scope.
- **Paths.** From the repo root; recheck them with `git ls-files` before editing.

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
- [x] **SA415 — Move kit wiring into kit-owned shell fragments.**
- [x] **SA416 — Give htmx a CSRF token under the HttpOnly cookie.**
- [x] **SA417 — Render the VIEW-AS banner from the shell.**

#### Re-audit fixes — release roster and contract checks (wave B)

- [x] **SA429 — Export the workspace roster; the publish path reads it.**
- [x] **SA430 — CI and install stations read the roster.**
- [x] **SA431 — Key kit Bandit suppressions by file and test ID.**

#### Milestone M5 — audit rounds and wave-B close (step 15 preparation)

- [x] **SA394 — Run the full quality check.**
- [x] **SA398 — Run the architecture, technical and coherence audits.**
- [x] **SA399 — Schedule the audit findings.**
- [x] **SA400 — Rerun the full quality check and build a fresh base project.**
- [x] **SA427 — Re-run the architecture, technical and coherence audits.**
- [x] **SA428 — Schedule the re-audit findings.**
- [x] **SA443a — Capture records the source purge history in the artifact metadata.**
- [x] **SA443b — Cross-database restore applies the captured purge history.**
- [x] **SA449 — Align the contract-vintage package minimums with SA439.**

#### Wave-B audit fixes — env guard and E2E triggers (wave C)

- [ ] **SA455 — Make the E2E triggers cover the roster inputs. Tier 1; Track 1.**
  **Scope:** tech `e2e-trigger-paths-omit-roster-inputs`: add `scripts/workspace_packages.py`,
  `scripts/gate_registry.json`, `quickscale_cli/pyproject.toml` and `quickscale/pyproject.toml` to
  the generator of `e2e.yml`'s trigger region (the E2E wheel build reads them since SA430), then
  regenerate. Add the tooling-gap check: every file the E2E job reads is a trigger path.
  **Files:** `scripts/_sync_ci_gate_e2e.py`, `.github/workflows/e2e.yml` (generated region), its
  sync/parity test. **Acceptance:** regenerated region lists the four paths; the sync check fails on
  a removed path. **Dependencies:** —. **Gate:** release tier (it touches shared CI infrastructure).
  **Why:** a roster break first shows at the release tag.
- [ ] **SA454 — Align the retired-env guard with manifests, decouple and deploy preflight. Tier 2-full; Track 1.**
  **Scope:** tech batch I, one guard and its reuse. (a) `retired-env-guard-refuses-manifest-accepted-names`:
  every `*_env_var` manifest pattern (backups, billing, notifications, storage, analytics) excludes
  `^QUICKSCALE_` and `_DATABASE_`, so `plan` refuses up front; the guard consults the module rename
  maps before the prefix rewrite (`QUICKSCALE_MODE` → `QS_ORGS_MODE`). (b)
  `retired-env-guard-reads-only-project-dotenv`: resolve the file through decouple's `AutoConfig`
  search path (`settings.ini` precedence included). (c) `deploy-preflight-misses-guard-refused-vars`:
  `quickscale deploy railway` calls `require_no_retired_env_vars` on the Railway variable map before
  any mutation. Add the tooling-gap check that each `*_env_var` pattern excludes the guard's refused
  names. **Files:** `runtime/_env_retirement.py`, the five `module.yml` env-var options,
  `quickscale_cli/.../commands/_deploy_service_config.py`, sa372b/SA434 adoption prose if it says
  "keep unchanged". **Acceptance:** `plan` refuses a `QUICKSCALE_*` custom name; the guard reads the
  file decouple reads; deploy preflight refuses before touching Railway; each with a rejecting and an
  accepting control. **Dependencies:** —. **Gate:** change tier plus the generated-project lane.
  **Why:** each gap fails a deploy at predeploy or silently ignores a value.

#### Audit round after wave C

- [ ] **SA458 — Re-run the architecture, technical and coherence audits after wave C. Tier 2-full; Track 1.**
  **Scope:** as SA427: on the commit where every wave-C task has merged, re-run the three audits
  (current prompts) with a fix-regression pass over SA450–SA456 and re-verification of every open
  ID and watch. The coherence run is the dedicated **full census** its 2026-11-18 pass asked for: the
  24 pairs at `runs_sampled: 3` (`modules` B–V, `commands/J`, `docs-content/O`,
  `project-contract-steps` R/L, `theme` P/Q, `generator-templates/L`), then `packages/U`, and arch
  `frontend-interaction-a11y`. Read-only on product code. **Files:** the three audit files.
  **Acceptance:** each audit is `run: complete` on one clean commit. **Dependencies:** SA453, SA454,
  SA455, SA456 (with their predecessors, every wave-C task). **Gate:** none (read-only); the roadmap
  consistency suite. **Why:** wave C changed the restore path again; the audit confirms it before M5.
- [ ] **SA459 — Schedule the SA458 findings. Tier 2-full; Track 1.**
  **Scope:** as SA428: integrate every open SA458 finding into this roadmap as Tier 1/Tier 2 tasks
  (split any Tier 3), with tracks, dependencies and parallelism; add every new sink as a dependency
  of SA448; a finding with no fix becomes a watch with a trigger. **Files:** this roadmap.
  **Acceptance:** the roadmap consistency suite passes; every open finding maps to a task or watch.
  **Dependencies:** SA458. **Gate:** the roadmap consistency suite. **Why:** finish-line goal 4.

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA441 checks. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA448 — Run the general quality check and fix iteration after the SA458 audit. Tier 2-full; Track 1.**
  **Scope:** as SA394: after SA459 and every task it schedules (wave D) have merged, run
  `make ci-e2e`, then `make release-gate`; generate a project from the candidate with every module
  and walk its public and logged-in pages JS-off and JS-on, including a DR drill that restores into a
  fresh database (in place, cross-database and source-lost). Fix every failure in QuickScale with
  its test and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
  its own ticket first). **Files:** whatever the failures name.
  **Acceptance:** gates green and every page renders on one commit.
  **Dependencies:** SA459 (with every task it schedules). **Gate:** release tier.
  **Why:** waves B–D changed restore, purge, env and release tooling; their fallout is fixed before
  the confirming pass.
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
- [x] **SA423 — Retire the inert `spa_routes` manifest field.**
- [x] **SA424 — Clean SPA-retirement residue and resolve rule references.**

#### Re-audit fixes — listings, env retirement, recovery location (wave B)

- [x] **SA433 — Report only price errors as price errors on listing publish.**
- [x] **SA434 — Refuse leftover retired QuickScale env vars at startup.**
- [x] **SA436 — Record purge history in the database.**
- [x] **SA437 — In-place restore re-applies the database purge history.**
- [x] **SA442 — Replace the lifecycle lease file with a database advisory lock.**
- [x] **SA444a — Import an existing file journal into the database purge history.**

#### Wave-B audit fixes — restore re-apply and module-name listing (wave C)

- [ ] **SA452 — Guarantee the purge re-apply after `pg_restore` commits. Tier 2-full; Track 2.**
  **Scope:** tech `restore-reapply-not-guaranteed-after-pg-restore` (batch H2). (a) When the
  cross-database `refresh()` or the forward migration raises after `pg_restore`, re-apply the
  already-known `first_decision.replay_history` before raising. (b) Write a durable "replay pending"
  marker into the preserved history table before `pg_restore` and clear it after the re-apply. (c)
  An orgs deploy-blocking system check (not a request-time 500) errors while a marker is present or a
  live organization has a completed history row (arch Finding 1's detection signal). Add the
  fault-injection test that raises at each post-`pg_restore` step. **Files:**
  `dr_engine/_restore.py`, `dr_engine/_purge_replay.py`, orgs `_purge_history.py` (plus an appended
  migration if the marker needs a column) and orgs `apps.py`/checks. **Acceptance:** with `refresh()`
  raising, the known purges are applied; a seeded history row plus live org fails the check; an
  interrupted restore leaves the marker and the check blocks deploy until a retry clears it.
  **Dependencies:** —. **Sizing:** risk stop rule applies; an appended migration only, never an edit
  to a frozen one. **Gate:** change tier plus PostgreSQL integration. **Why:** since SA437 a crash
  after `pg_restore` serves a purged organization with nothing to detect it.
- [ ] **SA456 — List the source-history env site under rule 37 and fix the probe trigger. Tier 1; Track 2.**
  **Scope:** coherence `core-module-name-references` re-run recheck (gap 51). Add a
  `RULE_37_ALLOWED_STRING_SITES` entry for `dr_engine/_cross_database.py` → backups
  (`QS_BACKUPS_SOURCE_DB_URL` and its second `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` read) with reason,
  revisit trigger SA446 and conforming fix; replace `_purge_barrier.py`'s self-referential revisit
  trigger with SA457; document both backups connection names in the backups README. **Files:**
  `scripts/module_conventions/rules_identity.py`, `module_conventions.md` rule 37,
  `dr_engine/_purge_barrier.py` (listed-site text only), backups README. **Acceptance:**
  `check-module-conventions` passes; rejecting control: the unlisted constant; accepting control:
  `_connection.py:43`. **Dependencies:** SA450 (lists the sites as SA450 leaves them).
  **Gate:** change tier. **Why:** gap 51 predicts a red convention gate.

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA387 — Bring the convention guards under CC 21.**

#### Audit fixes — logging, DR, purge and CLI (wave A)

- [x] **SA413 — Redact logs and bound the client-report sink.**
- [x] **SA407 — Redact DR URL errors and verify the backup database identity.**
- [x] **SA408 — Share one lifecycle lease between purge, restore and media sync.**
- [x] **SA409 — Keep the purge completion time on a no-op heal.**
- [x] **SA410 — Refuse ephemeral purge-journal locations.**
- [x] **SA411 — Refuse unsafe update resume; `remove` refuses an open journal.**

#### Re-audit fixes — DR connection guards, module names and contract checks (wave B)

- [x] **SA435 — Guard the backup connection on restore and post-restore.**
- [x] **SA438 — Make the restore gate an explicit request parameter.**
- [x] **SA432 — Contract check that every LOGGING handler redacts.**
- [x] **SA439 — Declare purge-journal applicability as a capability.**
- [x] **SA440 — Detect string-form module names in core and kit.**
- [x] **SA444b — Retire the file purge journal.**

#### Wave-B audit fixes — lost-source restore (wave C)

- [ ] **SA450 — Add an explicit source-lost override to the cross-database restore. Tier 2-full; Track 3.**
  **Scope:** tech `dr-cross-db-restore-blocked-when-source-lost` (S2, batch H1). A named override
  (`--source-lost` plus a typed confirmation) on the backups restore command and `quickscale dr`
  restore; backups passes it on the restore request (as SA438 did for `allow_restore`), so core
  reads no new env var. With it, `resolve_cross_database_history` skips the source read, unions the
  target's and the artifact's history, and the restore report records that purges completed on the
  source after the capture time cannot be re-applied. Never implied by `--yes`; the normal copy path
  is unchanged. Document it in the DR runbook and update `module_architecture.md:155-167`'s MUST.
  **Files:** `dr_engine/_cross_database.py`, `dr_engine/recovery.py` (request field), backups
  `quickscale_backups_restore.py`, CLI `dr_commands.py`/`_dr_adapter.py`,
  `railway-operations.md`/`module_architecture.md`. **Acceptance:** unreachable source + override
  proceeds, applies the captured history and the report carries the warning; the same restore
  without the override still refuses; `--yes` alone refuses. **Dependencies:** —. **Gate:** change
  tier plus PostgreSQL integration. **Why:** disaster recovery into a replacement database has no
  supported path today.
- [ ] **SA451 — Union the purge history of every retained report on restore. Tier 2-full; Track 3.**
  **Scope:** arch `purge-history-shares-database-fate` option 2 (retained-report half): the restore
  decision reads `source_purge_history` from every retained snapshot report of the same source, not
  just the restored artifact, so a restore of an older point (in place, copy or SA450's source-lost)
  keeps purges recorded only in newer captures. Unreadable reports refuse (fail closed). Add the DR
  drill test: empty target, two reports, purge recorded only in the newer one. **Files:**
  `_cross_database.py`, `_restore.py` (decision input), the backups report reader that lists
  retained reports, restore tests. **Acceptance:** the drill keeps the organization absent;
  source-checkable that the decision reads every retained report. **Dependencies:** SA450, SA452
  (shared `_restore.py`). **Gate:** change tier plus PostgreSQL integration. **Why:** narrows the
  lost-database window to purges since the newest capture.
- [ ] **SA453 — Keep a lock-release error from masking a completed restore. Tier 1; Track 3.**
  **Scope:** tech `restore-release-error-masks-completed-restore` (batch J): an advisory-lock release
  error after a successful restore reports success with a warning that the database was replaced,
  and does not mark the artifact FAILED, matching the orgs purge wrapper (`_purge_support.py:219-229`).
  **Files:** `dr_engine/_lock.py`, backups `quickscale_backups_restore.py`. **Acceptance:** a
  release-only failure leaves the artifact succeeded with the warning; a restore failure still marks
  FAILED. **Dependencies:** SA451 (shared restore command). **Gate:** change tier.
  **Why:** the operator would otherwise re-run a restore that already replaced the database.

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
| SA445 | Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released; earlier on a second media provider |
| SA446 | Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35; all three connection names, coherence 2026-11-18); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released; earlier on the N5 backups rename |
| SA447 | Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
| SA457 | Coherence `core-module-name-references` remainder: orgs declares its tombstone lookup through the purge-history registrar (`register_purge_history_table`); `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception (Tier 2-full). | v0.90 released; earlier on a second purge consumer |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked). Unchanged: product packages, the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`.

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

No slice migrates or deletes durable records except the accepted naming table renames on the two sites
([naming-conventions.md](../planning/naming-conventions.md)), each with a backup rollback and parity check.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457). Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`, re-verified 2026-11-17; check slice SA421 landed; tech watch `tenant-m2m-mixed-through-unclassified`) | 2 | The migration release (MIG re-freeze) or a new tenant M2M a project needs. Then pick explicit org-scoped through models with RLS or a same-org trigger, as appended migrations or inside the re-freeze; Tier 2-full per module after the decision. |
| SA339 production activation (arch `media-ownership-unmodeled`; purge authority is in the database since SA444b) | 1–3 | First real upload/erasure. The purge-history store is delivered by wave B; still establish retention authority, media identity, fail-closed coverage of every restore entry and a tested recovery path; then decompose into Tier 1/2 tasks or keep out of scope. Arch `purge-history-shares-database-fate` option 1 (each purge writes an immutable record to the backup store) is promoted with this watch; SA450/SA451 deliver option 2. Until then, refuse recovery that cannot prove recorded purges survive. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** see [decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
Not `complete`: coherence pairs at `runs_sampled: 2` (`modules` B–V, `commands/J`, `docs-content/O`, `project-contract-steps` R/L, `theme` P/Q, `generator-templates/L`) and `packages/U`; arch `frontend-interaction-a11y` sampled. SA458 must promote them (full census).
The closeout task does not turn these into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
