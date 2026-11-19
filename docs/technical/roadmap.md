# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the SA471 audits of `f7b918cc6044433d9b2f0a047e52aea3971a802a` (2026-11-19): technical
> complete; coherence complete except `packages/U` (see Coverage limits; SA476 continues it). Architecture:
> the independent full pass of `48fced77` (2026-11-19, Findings 1–7 and two red flags), scheduled as wave F.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. Wave E (SA479 and SA473–SA475), wave F (SA480–SA490), their re-audit (SA476) and follow-up schedule,
   SA448 and both site migrations pass in order.
   SA397 then ships v0.90.
3. SA339 stays on the watchlist until a real upload, erasure obligation or MIG move by restore
   requires a recovery decision.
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
  that share a production file run one after the other, even on different tracks. Exception:
  append-only step additions to `project_contract.yml` are serialized at merge (rebase on `v90`
  first), not by dependency edges.
- **Remove a copy, never only add a station.** A fix removes a duplicate or moves the fact to its
  owner. A new gate or parity test must retire or derive an existing copy, or name why generation is
  impossible. Ticket-scoped tooling carries an expiry and is deleted with its ticket.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload.
- **Closeout.** Each task closes at the gate its **Gate** line names, from the `change`/`task` tiers
  in [validation policy](validation_policy.md#validation-tiers); a generator-template change adds a
  generated-project lane, not the release tier. The release gate (`make ci` or `make ci-e2e`, then
  `make release-gate`) runs only in SA448 and SA397, and on a task that touches shared build,
  CI or test infrastructure. A task's tests, docs, operator/user guidance, guard updates, audit
  reconciliation and one CHANGELOG line are part of that task.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation watch. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |
| v0.90 contents | user decision | One release: env-var rename, M2, M4 and M5. SA397 publishes it after the site migrations pass. |
| bap-web properties (2026-11-12) | design-system § 7 Open | Stays a project-owned app on the kit partials, not moved into `listings`. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md), user decision | Package and label slices N2–N13 wait for the migration release after M5 and block nothing; the two sites get a second, mechanical pass for them (N15). |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Module extension model (2026-11-14) | [extension standardization](../planning/module-extension-standardization.md), user decision | Four surfaces: settings, templates, base classes, one behavior mechanism. Behavior goes through a per-module `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION`; events go through post-commit signals; provider swaps are a `get_backend()` method. Each `module.yml` declares `extension_surfaces`. Only notifications migrates now; other modules migrate when a real project needs the extension point. No hook registry. |
| Kit shell ownership (2026-11-15) | arch `kit-runtime-in-user-owned-files`, coherence `view-as-banner-coverage` | The kit owns the page-shell wiring through `{% qs_shell_head %}` / `{% qs_shell_scripts %}` and a `quickscale_ui.settings` import; user files keep one-line references. The shell renders the VIEW-AS banner once (guarded so it is inert without orgs); module bases stop including it. |
| Contract step identity (2026-11-15) | arch `contract-step-identity-unbound` | A semantic change to an adopted step's check, targets or class needs a new ID; prose-only edits carry an explicit reviewed marker. Existing IDs stay stable; reissue only where a replay proves a silent rewrite. |
| Logging and report redaction (2026-11-15) | arch `log-redaction-absent`, tech `kit-report-sink-unthrottled-unredacted` | One policy: a report-field allowlist plus a shared redaction filter at the formatter boundary; no full URL, query token or email address in logs. |
| Tenant M2M through tables (2026-11-15) | arch `tenant-m2m-through-unprotected` | Derive the classification from relation endpoints now (SA421). The database protection is a one-way schema change and waits for the migration release (MIG) so the tables migrate once; see Deferred and monitored. |
| Module names in core and kit (2026-11-17) | coherence `core-module-name-references`, arch `core-holds-module-vocabulary` | Audit option (c), hybrid: the restore gate becomes an explicit restore-request parameter (as `decisions.md` already says) and `module_architecture.md` is amended to agree; the purge-journal predicate becomes a capability its consumers declare through the existing registrar; storage imports and the backup-connection env names stay as listed rule 37 exceptions until storage exposes a capability. Env-var names are unchanged; the remainder is tracked under Deferred and monitored. |
| Recovery authority (2026-11-17, user decision) | arch `media-ownership-unmodeled` option 1, tech watch `lifecycle-lease-host-local` | Restore in Railway and locally and copy production to staging or local. Apply the union of the verified target, artifact, retained-report and reachable source histories so restores preserve known purges. The target lifecycle lease is a PostgreSQL advisory lock. SA339 still covers media identity and retention authority. |
| Database-loss recovery | [Disaster recovery policy](decisions.md#backup-artifact-format-f5--m10), arch `purge-history-shares-database-fate` | Restore takes priority. The explicit, typed lost-source acknowledgement permits restore with the purge history that survives. After total loss, data purged after the available recovery point may return. Per-purge storage is optional. Recovery plans use frequent backups plus captures after completed organization purges. |
| Interrupted restore | [Interrupted restore recovery](decisions.md#backup-artifact-format-f5--m10), tech `restore-marker-wedges-deploy-after-failed-pg-restore` | SA470 added operator-run diagnostics and reconciliation for proved-safe outcomes. Unresolved outcomes keep deployment blocked. |
| Public forms notifications | [Notifications Contract](decisions.md#notifications-contract), coherence `post-commit-send-failure-status` | Keep best-effort delivery and the API status behavior. The page says the submission was saved and whether the submitter needs to act. |
| Restore retry discharge (2026-11-19, team answer) | tech `restore-retry-cannot-clear-after-unresolved-attempt` | A fully successful restore under the lease discharges earlier unresolved attempts: it records them `superseded`, bound to an earlier `started_at` and the held lease generation. `quickscale_orgs_reconcile_restore --clear` keeps refusing them. |
| Restore-attempt outcome vocabulary (2026-11-19, user decision) | arch watch `restore-attempt-outcome-untyped`, arch hand-off | One outcome constant in code; the column stays a plain `CharField` with no migration. Typed choices wait for MIG. |
| Public list tie-break (2026-11-19, user decision) | tech `public-list-pagination-non-unique-order`, tech hand-off | Not fixed: publish timestamps carry sub-second precision. Revisit if a seed or bulk import writes equal timestamps; then add `-pk` in the two page views (no migration). |
| Rule 17 preview (2026-11-19, user decision) | coherence gap 60, question 12 | A read-only default run that reports what the write flag would remove satisfies rule 17; the checker flags a flag-selected write mode with neither a read-only default nor `--dry-run`. The report keeps exit 0. |
| DR state directory name (2026-11-19, user decision) | coherence `core-module-name-references`, gap 61 | Now: rule 37 reads path-segment literals and lists the three `.quickscale/backups/` sites as exceptions. Later: move DR state to a core-owned directory (SA478, Out of scope). |
| Wave F timing (2026-11-19, user decision) | arch audit `48fced77` | Fix the audit's roots before the site migrations so both sites adopt the final generated shape once. Wave F joins wave E at SA476; v0.90 waits for it. |
| Recovery lifecycle (2026-11-19, user decision) | arch `recovery-lifecycle-protocol-unowned` option 3 + first step | No erasure obligation is recorded. Delete the legacy lease branches and retired journal write API, freeze the hook set by guard, report the account anonymizations a restore would revert, and state in the DR policy that account erasure is not restore-safe. A core-owned subject-destruction ledger is a watch that lands with MIG. |
| Operator access (2026-11-19, user decision) | arch `operator-authority-multi-path` option 2 + option 3 | Only the platform owner uses `/admin`. The admin org selector requires superuser or membership and audits each switch; a system check fails when a non-superuser has `is_staff` in SaaS mode. The `operator_scope` seam is a watch. |
| Background work (2026-11-19, user decision) | arch `async-work-has-no-owner` option 3 | Accept the single service. Serve a maintenance 503 while the replay marker is set; the runbook prefers CLI or one-off-job restores. Django 6 Tasks (DB backend) is the watch's promotion path. |
| Privilege mode (2026-11-19, user decision) | arch `privilege-mode-multi-decider` option 1 | One `runtime` decider and one privileged-command set; role sync moves to predeploy; the web launcher strips `DATABASE_URL` before starting the server. |
| Generated-project upgrades (2026-11-19, user decision) | arch `upgrade-path-manual-ledger` option 1 + retirement | DB URL/role selection, launcher env checks, dev-proxy routes and env-name reads move behind package calls (one line in the user file). Contract steps older than the oldest supported vintage retire. A merge updater is a watch. |
| Parity gates (2026-11-19, user decision) | arch `parity-gates-instead-of-single-source` options 1 + 2 | Derive instead of pin wherever wave F touches a copy; one cleanup task (SA490); the "remove a copy" rule in Rules. |
| Media privacy (2026-11-19, user decision) | arch red flag (public media URLs) | Deferred: ask at SA395 intake whether experto-ai-web stores private uploads, then choose signed URLs or a public/private storage split. The lockfile red flag is fixed in SA480. |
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
| SA473 | Supersede unresolved restore attempts on a successful retry | 3 | — | Required |
| SA474 | Rule 17 preview and rule 37 path-segment detection | 2 | — | Required |
| SA475 | Backups contract step for the SA468 help text | 3 | SA473 | Required |
| SA480 | Require a lockfile in generated projects | 1 | — | Required |
| SA481 | Gate admin org selection; staff implies superuser | 2 | SA474 | Required |
| SA482 | Delete the legacy lease branches and retired purge journal | 3 | SA475 | Required |
| SA483 | Report the account anonymizations a restore would revert | 3 | SA482 | Required |
| SA484 | One privilege-mode owner in `runtime` | 1 | SA480, SA481 | Required |
| SA485 | The web process never holds the superuser credential | 1 | SA484 | Required |
| SA486 | Launcher env checks and env-name reads from the package | 1 | SA485 | Required |
| SA487 | Dev-proxy routes from module manifests | 1 | SA486 | Required |
| SA488 | Retire contract steps older than the supported vintage | 1 | SA487 | Required |
| SA489 | Maintenance mode while a restore is unfinished | 3 | SA483 | Required |
| SA490 | Gate cleanup: derive counts, delete expired tooling | 1 | SA488 | Required |
| SA476 | Re-run the three audits after waves E and F | 1 | SA473, SA474, SA475, SA481, SA489, SA490 | Required |
| SA477 | Schedule the SA476 findings | 1 | SA476 | Required |
| SA448 | M5 general quality check and fix iteration | 1 | SA477 | Required |
| SA395 | M5 migrate experto-ai-web | 1 | SA448 | Required |
| SA396 | M5 migrate bap-web | 1 | SA395 | Required |
| SA397 | M5 release v0.90 | 1 | SA396 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         Waves E and F                                              Join            M5
Track 1: SA480 → SA484 → SA485 → SA486 → SA487 → SA488 → SA490 ──► SA476 → SA477 → SA448 → SA395 → SA396 → SA397
Track 2: SA474 → SA481 ──┘ (SA484 waits for SA481)                ┘
Track 3: SA473 → SA475 → SA482 → SA483 → SA489 ───────────────────┘
Next ready work: SA480 (Track 1). SA473 in progress; SA474 blocked.
```

Arrows show queue order. Only the table's dependencies require a predecessor to merge.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA480 → SA484 → SA485 → SA486 → SA487 → SA488 → SA490 → SA476 → SA477 → SA448 → SA395 → SA396 → SA397 | SA481 (for SA484); SA473, SA474, SA475, SA489 (for SA476) | — | Owns CHANGELOG, roadmap, audits at closeout; generator templates and vintage scripts in wave F |
| 2 | SA474 → SA481 | — | SA476, SA484 | `scripts/module_conventions/`, `module_conventions.md`; SA481 and SA484 share orgs `checks.py` |
| 3 | SA473 → SA475 → SA482 → SA483 → SA489 | — | SA476 | SA473 and SA475 share `project_contract.yml`; SA482/SA483 share `dr_engine/_restore.py` |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA480 | yes | — | — | — | — |
| 2 | SA474 | no: parked on `sa474-wip`; gate repair pending | no | no | no | SA470 orgs convention failures (reported by Track 2) |
| 3 | SA473 | no: implementation in progress | — | — | — | — |

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA473 | tech `restore-retry-cannot-clear-after-unresolved-attempt` (F17); arch `preserved-table-migration-state-hand-coded` option 2; arch hand-off on the outcome sets | 2-full | 3 | — | E |
| SA474 | coherence gaps 60 and 61; `core-module-name-references` path-segment widening | 2-full | 2 | — | E |
| SA475 | coherence `module-runtime-step-help-text` | 2-full | 3 | SA473 | E |
| SA480 | arch red flag (lockfile optional) | 2-fast | 1 | — | F |
| SA481 | arch `operator-authority-multi-path` (Finding 5) options 2 and 3 | 2-full | 2 | SA474 | F |
| SA482 | arch `recovery-lifecycle-protocol-unowned` (Finding 1) first step | 2-full | 3 | SA475 | F |
| SA483 | arch Finding 1 erasure gap (option 3 containment) | 2-full | 3 | SA482 | F |
| SA484 | arch `privilege-mode-multi-decider` (Finding 4); Finding 3 first step | 2-full | 1 | SA480, SA481 | F |
| SA485 | arch Finding 4 (credential in web); Finding 2 first step | 2-full | 1 | SA484 | F |
| SA486 | arch `upgrade-path-manual-ledger` (Finding 2) launcher/env hot spots | 2-full | 1 | SA485 | F |
| SA487 | arch Finding 2 dev-proxy routes | 2-full | 1 | SA486 | F |
| SA488 | arch Finding 2 step retirement | 2-full | 1 | SA487 | F |
| SA489 | arch `async-work-has-no-owner` (Finding 7) option 3 | 2-full | 3 | SA483 | F |
| SA490 | arch `parity-gates-instead-of-single-source` (Finding 3) | 2-full | 1 | SA488 | F |
| SA476 | wave-E/F regressions; coherence unit `packages/U` | 2-full | 1 | SA473–SA475, SA481, SA489, SA490 | Join |
| SA477 | SA476 findings | 2-full | 1 | SA476 | Join |

Wave F maps the `48fced77` architecture audit: Findings 1, 2, 3, 4, 5 and 7 and the lockfile red flag
are tasks above; Finding 6 stays with MIG (Decisions locked); the media red flag is deferred to SA395
intake (Decisions locked). Wave F's edges follow shared files: SA484 waits for SA481 (orgs `checks.py`),
Track 3's chain shares orgs restore files and `dr_engine/_restore.py`, and Track 1's chain shares the
generated launchers, settings templates and vintage scripts.

SA471, SA472 and SA479 are complete. SA473 shares no files with SA474's checker work, but SA474's
four gate repairs are in SA473's files and wait for Track 3.
SA475 follows SA473 because both append to `project_contract.yml`. SA476 audits the merged wave-E result;
SA477 schedules its findings; the M5 chain runs in order on that result. No finding needed Tier 3:
F17 is bounded by the team answer (supersede only on a proven retry under the lease). A recovery action
that could erase valid history or mark an incomplete restore safe re-enters the risk stop rule. These
are the complete task dependencies.

Not scheduled from SA471, by decision or trigger: tech F18 (Decisions locked, public list tie-break);
arch Finding 1 and Finding 2 option 1 (MIG, Deferred and monitored); the new watches
`restore-attempt-outcome-untyped`, `purge-port-hook-surface-growth` and `reconcile-probe-target-name-only`
and coherence gap 59 (audit-side, with triggers); coherence question 11 (not an item). The `48fced77` architecture pass
merged `restore-attempt-outcome-untyped` and `purge-port-hook-surface-growth` into its Finding 1 (wave F).

### Ownership and merge coordination

- Track 1 owns: the audit reports, this roadmap, CHANGELOG and release files; in wave F the generator,
  the generated launchers and settings templates, `runtime` privilege mode, the vintage scripts and
  the gate registry.
- Track 2 owns: `scripts/module_conventions/` (rule 17 and rule 37 checks), their tests and
  `module_conventions.md` rows 17 and 37; in wave F orgs `admin.py` and the staff check in `checks.py`.
- Track 3 owns: orgs `_purge_history.py`, `_restore_reconciliation.py`, the restore acceptance tests,
  `dr_engine/_purge_replay.py` messages and the wave-E `project_contract.yml` steps; in wave F
  `dr_engine/_restore.py`, the retired journal modules, the restore anonymization report and the
  orgs maintenance middleware.
- One active delivery per track. Merge reviewed changes into `v90` one at a time.
- Serialize edits to this roadmap, CHANGELOG, the audit reports, `project_contract.yml`,
  `module_conventions.md` and shared gate files. If two tasks discover they need the same file,
  reconcile ownership before both edit it.
- Use separate PostgreSQL databases, Compose projects and ports for parallel suites.
  Run shared checks after the join. See the [execution policy](validation_policy.md#candidate-review-and-integration).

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

- [x] **SA458 — Re-run the architecture, technical and coherence audits after wave C.**
- [x] **SA459 — Schedule the SA458 findings.**
- [x] **SA460 — Align the manual with the shipped commands and generated project.**
- [x] **SA461 — Fix module landmarks and name the orgs role selectors.**
- [x] **SA462 — Keep one source for the generated admin templates.**
- [x] **SA463 — Require adoption evidence for scheduled-command behavior.**

- [x] **SA471 — Re-run the architecture, technical and coherence audits after wave D.**
- [x] **SA472 — Schedule the SA471 findings.**

- [ ] **SA480 — Require a lockfile in generated projects. Tier 2-fast, Track 1.**
  **Scope** Generation fails when `poetry lock` fails, times out or Poetry is missing (unless
  `QS_SKIP_POETRY_LOCK=1`, which stays the offline probe path); the generated Dockerfile copies
  `poetry.lock` as required. Add the adoption step. **Files** `generator/generator.py`,
  `generator/templates/Dockerfile.j2`, their tests, `project_contract.yml`. **Acceptance** A
  simulated lock failure exits nonzero with no project left half-written; a Docker build without
  `poetry.lock` fails; the skip variable still generates. **Dependencies** —. **Sizing** Two files
  plus a step. **Gate** Task tier plus the generated-project lane. why → arch red flag (lockfile)

- [ ] **SA484 — Give privilege mode one owner in `runtime`. Tier 2-full, Track 1.**
  **Scope** `quickscale_core.runtime` exports `privilege_mode()` and the privileged-command set; the
  settings resolver, the orgs boot guard, `dr_engine/_connection.py`, `dr_engine/adapter.py`, the
  CLI dev commands and devtools import them and drop their copies of
  `frozenset({"migrate", "createcachetable"})`. Delete `test_privileged_command_contract.py`; add an
  architecture test that only `runtime` reads `QS_PRIVILEGED_COMMAND` and `QS_ALLOW_BYPASSRLS`.
  **Files** `runtime/settings.py`, `runtime/__init__.py`, orgs `checks.py`, `dr_engine/_connection.py`,
  `dr_engine/adapter.py`, CLI `development_commands.py`, devtools `constants.py`. **Acceptance** One
  definition of the set repo-wide (`git grep` of the literal returns only `runtime`); existing
  fail-closed behavior unchanged (production refuses `QS_ALLOW_BYPASSRLS` while serving).
  **Dependencies** SA480 (queue), SA481 (orgs `checks.py`). **Sizing** One derive concern across
  seven files, accepted over the usual slice size. **Gate** Task tier with the orgs PostgreSQL boot
  guard tests. why → arch Finding 4; Finding 3 first step

- [ ] **SA485 — Keep the superuser credential out of the web process. Tier 2-full, Track 1.**
  **Scope** Role sync moves from `start.sh.j2` to `predeploy.sh.j2`; `start.sh.j2` starts the server
  with `DATABASE_URL` removed from its environment; `production.py.j2` and `local.py.j2` select the
  database through one runtime call (removing deciders 1 and 2). Add the adoption steps and the
  Railway deployment-contract note. **Files** `start.sh.j2`, `predeploy.sh.j2`, `production.py.j2`,
  `local.py.j2`, `runtime/settings.py`, `project_contract.yml`, the deployment docs. **Acceptance**
  Isolated container experiment: the web process has no superuser URL in `os.environ` and still
  serves; predeploy syncs the role; the boot guard rejects a template test where `start.sh.j2`
  reads `DATABASE_URL` after the strip. **Dependencies** SA484. **Sizing** Four templates plus one
  runtime function. **Gate** Task tier plus the generated-project lane and the vintage gate.
  why → arch Finding 4; Finding 2 first step

- [ ] **SA486 — Read launcher env checks and env names through the package. Tier 2-full, Track 1.**
  **Scope** The hard-coded `critical_vars` lists in the launchers and the remaining QuickScale env
  reads in the settings templates become runtime calls, so a rename touches the package, not every
  project. **Files** `start.sh.j2`, `predeploy.sh.j2`, `base.py.j2`/`production.py.j2`, a runtime
  env module, `project_contract.yml`. **Acceptance** No user-owned generated file names
  `QS_RUNTIME_DB_URL`; renaming it in a scratch branch touches no template (paper probe recorded in
  the task). **Dependencies** SA485. **Sizing** Launchers plus one runtime module. **Gate** Task
  tier plus the generated-project lane and the vintage gate. why → arch Finding 2 (env probe)

- [ ] **SA487 — Derive the dev-proxy routes from module manifests. Tier 2-full, Track 1.**
  **Scope** The `vite.config.ts` proxy reads a generated or managed route list built from the
  manifests' mounts; rule 7 covers it. **Files** the Vite config template, the route-list emitter,
  `module_conventions/rules_routes.py`, `project_contract.yml`. **Acceptance** analytics, billing,
  forms, notifications and orgs mounts are proxied; a synthetic module mount appears without a
  template edit; rule 7 rejects a hand-listed route. **Dependencies** SA486. **Sizing** One emitter
  plus one template. **Gate** Task tier plus the generated-project lane. why → arch Finding 2 (proxy drift)

- [ ] **SA488 — Retire contract steps older than the supported vintage. Tier 2-full, Track 1.**
  **Scope** Define the oldest supported vintage; the contract loader and vintage gate fold away
  steps older than it; a new behavior-changing `manual` step on a user-owned target fails unless
  it carries `exception: <reason>`. **Files** `project_contract.yml` schema/loader,
  `scripts/check_project_contract_vintage.py`, `scripts/_vintage_adoption.py`, their tests.
  **Acceptance** An apply from the oldest supported vintage still passes; a synthetic unexcepted
  manual step fails; retired steps leave the active list. **Dependencies** SA487. **Sizing** One
  rule in the loader and gate. **Gate** Task tier with the vintage gate and its script tests.
  why → arch Finding 2 (retirement rule)

- [ ] **SA490 — Clean up the gates wave F made redundant. Tier 2-full, Track 1.**
  **Scope** Delete the SA117 scope-guard tooling and its Makefile lines (or give it an owner and an
  expiry); replace `EXPECTED_GATE_COUNT` with the count derived from `gate_registry.json`; delete
  parity tests wave F replaced with derivation. **Files** the SA117 scripts, `Makefile`, the gate
  registry tooling and generated CI. **Acceptance** Every remaining gate is in the registry; no
  hand-pinned gate count; the deleted tooling has no caller. **Dependencies** SA488. **Sizing**
  Deletions plus one derived count. **Gate** Release tier (shared build and CI).
  why → arch Finding 3

- [ ] **SA476 — Re-run the architecture, technical and coherence audits after waves E and F. Tier 2-full, Track 1.**
  **Scope** Review the SA479, SA473–SA475 and SA480–SA490 fix regressions and re-verify open findings
  and fired watches on one merged product commit, including whether wave F closed arch Findings 2–5,
  the Finding 1 scope taken, the Finding 7 acceptance and the lockfile flag. Close `packages/U` with local 0.90 candidate artifacts built from that
  commit (the roster-driven installed-wheel lifecycle), or CI evidence for the same commit. Run the
  PostgreSQL restore-reconciliation suite that SA471 left as a paper trace.
  **Files** The three audit reports. **Acceptance** Each report names the same product basis and
  records the tested controls, coverage and any specific limits with their next check; observed
  results are distinguished from source-only claims. **Dependencies** SA473–SA475, SA481, SA489, SA490.
  **Sizing** Bounded continuation of one named unit plus the wave E and F delta.
  **Gate** Roadmap consistency and the candidate installed-artifact checks for `packages/U`.
  why → coherence coverage limit `packages/U`; wave-E and wave-F fix regressions

- [ ] **SA477 — Schedule the SA476 findings. Tier 2-full, Track 1.**
  **Scope** Map open findings to bounded Tier 1 or Tier 2 tasks or triggered watches. Validate
  ownership and dependencies, and attach each release-required sink to SA448.
  **Files** This roadmap. **Acceptance** All findings are accounted for and every required fix
  reaches the M5 join. **Dependencies** SA476. **Sizing** Planning only, no product code.
  **Gate** Roadmap consistency suite. why → SA476 findings

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA448 — Run the general quality check and fix iteration after the wave-D audits. Tier 2-full; Track 1.**
  **Scope:** as SA394: after the wave-E re-audit, SA477 and any release-required follow-up have
  merged, run `make ci-e2e`, then `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on the same
  bytes. Generate a project from the candidate with every module and walk its public and logged-in
  pages JS-off and JS-on. Drill in-place, cross-database and source-lost restores, using a genuinely
  empty replacement database for the last case. Fix every failure in QuickScale with
  its test and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
  its own ticket first). **Files:** whatever the failures name.
  **Acceptance:** gates green and every page renders on one commit; SA395 starts from it.
  **Dependencies:** SA477. **Sizing:** fixes past Tier 2 split out. **Gate:** release tier.
  why → waves B–E changed restore, purge, env and release tooling (M5 entry gate)
- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full; Track 1.**
  **Scope:** step 15, smallest site first. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally, green. (b) operator-gated deploy after a tested deploy-revert drill. **Files:** the site
  repo; QuickScale fixes with their tests. **Acceptance:** served pages and login pass on the live
  site; revert restores the previous revision. **Dependencies:** SA448; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA448 gates. why → design-system step 15
- [ ] **SA396 — Migrate bap-web. Tier 2-full; Track 1.**
  **Scope:** step 15. (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. (b) operator-gated deploy with a tested
  revert. (c) after a verified backup, drop the static `/properties/` sitemap entry and delete the
  12 demo listings (operator-gated). **Files:** the site repo; QuickScale fixes with their tests.
  **Acceptance:** as SA395; (c) row count drops by exactly 12 and the backup restores them.
  **Dependencies:** SA395; each slice after the previous. **Sizing:** deletion isolated in (c).
  **Gate:** as SA395. why → design-system step 15
- [ ] **SA397 — Release v0.90. Tier 2-full; Track 1.**
  **Scope:** when SA395, SA396 and SA448 are green on the final commit: `make release-gate`, merge
  `v90` into `main`, tag, publish, release notes. Tag push and PyPI upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the tag's wheels install.
  **Dependencies:** SA396. **Sizing:** release mechanics only. **Gate:** release tier.
  why → finish-line goal 2

### Track 2 — Module service, model behavior and convention gates

- [x] **SA452 — Guarantee the purge re-apply after `pg_restore` commits.**
- [x] **SA454 — Align the retired-env guard with manifests, decouple and deploy preflight.**
- [x] **SA464 — Read blog and social settings without coercion or copied defaults.**
- [x] **SA465 — Keep pagination stable when sort values tie.**
- [x] **SA466 — Clarify form confirmation and notification status.**

- [x] **SA467 — Redirect after successful public form submissions.**

- [ ] **SA474 — Accept a read-only preview under rule 17 and detect module names in core path segments. Tier 2-full, Track 2.**
  **Scope** (1) Gap 60: reword rule 17 so a command whose default run is read-only and reports what
  its write flag would remove satisfies it; change the destructive-command check to classify by a
  flag-selected write mode instead of the called operation's name, and flag a write mode with
  neither a read-only default nor `--dry-run`. (2) Gap 61: rule 37's vocabulary scan reads bare
  module names in path-segment literals; list the three `.quickscale/backups/` sites
  (core `dr_engine/_lock.py`, `_purge_authority_journal.py`, `purge_records.py`) as exceptions pointing at
  SA478. No product runtime change. **Files** `scripts/module_conventions/_package_commands.py`, the
  rule 37 detector module and its allowlist, their tests in `scripts/tests_module_conventions/`,
  `docs/technical/module_conventions.md` rows 17 and 37. **Acceptance** Rejecting controls: a
  synthetic flag-selected delete with no preview fails rule 17; `_DR_STATE_DIRECTORY_NAME =
  "backups"` in core fails rule 37. Accepting controls: `quickscale_orgs_reconcile_restore` passes
  rule 17 unchanged; a core-owned directory name passes rule 37; every shipped module still passes
  (discover and settle any new hit before merging). Coherence gaps 60 and 61 closed in the audit.
  **Dependencies** —. **Sizing** Two checker changes in one package with discovery of the hit set.
  **Gate** Task tier: `make check-module-conventions` and its script tests.
  **Progress** The checker changes and their controls are parked on branch `sa474-wip`
  (checkpoint `f82fe077`), synced with `v90`; the focused controls and script suite pass, and the
  checker reports no new rule 17/37 hit. **Gate dependency** Track 3 must land the four SA470
  convention repairs on `v90`: the clock, logger and ticket ID in `_restore_reconciliation.py`,
  and the ticket ID in `quickscale_orgs_reconcile_restore.py`. Then rerun the task gate and close
  gaps 60 and 61 in the audit.
  why → coherence gaps 60, 61; `core-module-name-references` widening

- [ ] **SA481 — Gate admin org selection and make "staff implies superuser" executable. Tier 2-full, Track 2.**
  **Scope** `_resolve_active_org_id` in orgs `admin.py` accepts an explicit organization only for a
  platform operator or a member, and logs actor, organization and path for every switch. Add an orgs
  system check that errors when a non-superuser has `is_staff` in SaaS mode. Fix the CRM staff
  fixture that contradicts the policy; record the policy in `organizations.md` and `decisions.md`.
  **Files** orgs `admin.py`, `checks.py`, their tests, `crm/tests/conftest.py`, the two docs; a
  contract step if the vintage gate requires one. **Acceptance** Rejecting: a non-superuser staff
  user posting another org's UUID gets an empty queryset and a log line; the check fires on a
  non-superuser staff user. Accepting: a member and a superuser keep their admin views.
  **Dependencies** SA474 (queue). **Sizing** One selector plus one check. **Gate** Task tier with the
  orgs PostgreSQL suite. why → arch Finding 5

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA450 — Add an explicit source-lost override to the cross-database restore.**
- [x] **SA451 — Union the purge history of every retained report on restore.**
- [x] **SA453 — Keep a lock-release error from masking a completed restore.**
- [x] **SA456 — List the source-history env site under rule 37 and fix the probe trigger.**
- [x] **SA468 — Document lost-source recovery and post-purge backups.**
- [x] **SA469 — Prove which interrupted restore outcomes can be reconciled.**

- [x] **SA470 — Give operators a safe way to reconcile a replay marker.**

- [x] **SA479 — Verify the restore lease when clearing the replay marker.**

- [ ] **SA473 — Let a successful retry supersede unresolved restore attempts, and gate every preserved table's migrations. Tier 2-full, Track 3.**
  **Scope** (1) Tech F17: in the successful-restore clear (lease held, replay complete), record
  earlier unresolved, unknown, committed or unfinished attempts as `superseded` by the completing
  attempt, only when their `started_at` precedes it and the held lease generation matches; keep the
  `quickscale_orgs_reconcile_restore --clear` refusal. Define the outcome vocabulary once (replaces
  `_ATTEMPT_OUTCOMES`/`_RESOLVED_OUTCOMES`; no migration, per Decisions locked). Update the
  `_purge_replay.py` escalation text and the orgs README retry promise. Add the orgs `manual` step
  and the core `package` step the vintage gate requires. (2) Arch Finding 2 option 2: the
  migration-scan test iterates `registered_dump_excluded_tables()` and each model's lowercase name, so
  a migration altering `OrganizationRestoreAttempt` without a reconciliation entry fails.
  **Files** orgs `_purge_history.py`, `_restore_reconciliation.py`, `README.md`,
  `tests/test_restore_replay_acceptance.py`, `tests/test_restore_reconciliation.py`; core
  `dr_engine/_purge_replay.py`; `project_contract.yml`. **Acceptance** PostgreSQL acceptance: a
  `committed` attempt, then (separately) an unfinished attempt, followed by a successful retry, clears
   the marker, clears E005 and records the earlier attempt `superseded`; a late-skewed row keeps its
   evidence. Terminate the retry's lock backend before clear: E005 and all otherwise-supersedable
   rows stay unchanged, including when a competing restore acquires the lease; its evidence and
   marker stay untouched. Keep the existing reconcile refusal test unchanged. A synthetic `0006`
   touching `OrganizationRestoreAttempt` fails the widened scan (keep this guard in SA473).
   **Dependencies** —. **Sizing** One restore clear path plus one test widening; medium risk
   bounded by the team answer. **Gate** Task tier with
  the orgs PostgreSQL suites and `make check-project-contract-vintage`.
  why → tech F17 (S3, SA470 regression of the SA452 retry); arch Finding 2

- [ ] **SA475 — Add the backups contract step for the SA468 help text, and confirm the vintage gate sees it. Tier 2-full, Track 3.**
  **Scope** Coherence Item 12 option (a): add one `manual` step bound to `modules/backups/` with a
  non-optional content target for the `--source-lost` help literal changed in `5253f791`. Find out
  whether the vintage gate evaluated that commit: if it admits a module `src/` change with no step,
  fix the gate (`scripts/_vintage_module_runtime.py` / `_vintage_adoption.py`) with a rejecting
  control. **Files** `project_contract.yml`, the vintage gate scripts and their tests if the gate
  is at fault. **Acceptance** `make check-project-contract-vintage` passes on a range including
  `5253f791`, and fails on that range without the new step. **Dependencies** SA473 (shared
  `project_contract.yml`). **Sizing** One step plus a bounded gate investigation.
  **Gate** Task tier with the vintage gate and its script tests.
  why → coherence `module-runtime-step-help-text`

- [ ] **SA482 — Delete the legacy lease branches and the retired purge journal. Tier 2-full, Track 3.**
  **Scope** Make the non-PostgreSQL unit harness take the lease and delete the non-lease marker
  branches in `dr_engine/_restore.py`; remove the retired journal write API from the runtime facade
  and delete the journal modules. If any released version wrote the journal, keep only the one-shot
  importer's read path; otherwise retire the importer too. Add a guard that `PurgeHistoryTable` has
  at most 10 hooks and one code path per hook. **Files** `dr_engine/_restore.py`,
  `runtime/purge_records.py`, `runtime/__init__.py`, `_purge_authority_journal.py`,
  `_purge_authority_events.py`, `purge_records.py`, their tests. **Acceptance** 0 legacy-lease
  branches; the journal is absent from the facade; the restore and replay PostgreSQL suites pass
  unchanged. **Dependencies** SA475 (queue). **Sizing** Mostly deletion. **Gate** Task tier with the
  core DR and orgs PostgreSQL suites. why → arch Finding 1 first step

- [ ] **SA483 — Report the account anonymizations a restore would revert. Tier 2-full, Track 3.**
  **Scope** Restore preflight lists the subjects anonymized in the target but not in the artifact,
  through a module-declared reader on the existing registrar (no new protocol hook); the restore
  needs an explicit acknowledgement when the list is non-empty and prints the re-anonymize command.
  Record in the DR policy that account erasure is not restore-safe. Risk stop rule: if this needs a
  new dump-excluded store, stop and re-plan. **Files** `dr_engine/_restore.py`, the registrar in
  `purge_authority.py`, auth `_anonymization.py`, `decisions.md`, tests. **Acceptance** Drill:
  capture, anonymize an account, restore: the report names it and refuses without the
  acknowledgement; a restore with no anonymizations is unchanged. **Dependencies** SA482.
  **Sizing** One reader plus one preflight branch. **Gate** Task tier with the restore PostgreSQL
  suites. why → arch Finding 1 erasure gap

- [ ] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**
  **Scope** An orgs middleware returns 503 with a maintenance page while the replay marker is set
  (core stays module-neutral); the runbook says to restore from the CLI or a one-off job, not the web
  admin; record the single-service acceptance in `decisions.md`. **Files** an orgs middleware module,
  its registration, tests, the backups runbook, `decisions.md`. **Acceptance** Marker set → pages
  503 and health check reports it; marker cleared → serving resumes; no extra query when no restore
  ever ran beyond one cheap read. **Dependencies** SA483 (queue). **Sizing** One middleware.
  **Gate** Task tier with the orgs PostgreSQL suite. why → arch Finding 7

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
| SA478 | Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B): dual-read or migrate existing lock, journal and record state, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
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
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457); SA478 rides with SA446 or N5. Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`, formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. The recovery window documented by SA468 is accepted. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Production local media (arch `production-local-media-flag`) | 1 | Ask whether experto-ai-web stores uploads at SA395 intake. Revisit the exception at first real upload or a second media-bearing project. Media privacy (arch red flag, public URLs by default) is decided at the same intake: a private upload picks signed URLs or a public/private storage split before it ships. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Until then SA483's report is the containment. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. SA481's system check must be relaxed in the same change. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Generated-project merge updater (arch `upgrade-path-manual-ledger`) | 1 | A third generated project, or more than 20 manual contract steps in one release after SA488. A `copier update`-style three-way merge for user-owned files that could also replace the `website_migration` port tool. |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Revisit snapshot no-op casts if rule 42 enforcement expands (Track 2), the contract `minimum` interpretation before any historical pin sweep (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a claimed billing action or kit accessibility regression in the M5 walkthrough (Track 1). |

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 above.

**Coverage limits.** Coherence unit not yet complete: `packages/U` (no 0.90 artifact built).
Continuation: SA476. SA471 ran the restore-reconciliation suite on paper only; SA476 runs it. Hosted or deployed behavior requires same-basis evidence.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
