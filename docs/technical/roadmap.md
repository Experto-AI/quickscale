# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Wave D follows the 2026-11-18 audits at `c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f`.
> Architecture and technical report complete. Coherence completed the full census of the 24
> sampled pairs and retains three named coverage limits. SA458 and SA459 are closed. The next
> audit round joins wave D before M5.
>
> Checkboxes record ticket closure. The audits retain finding evidence and the CHANGELOG records releases.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. Wave D, its re-audit and follow-up schedule, SA448, SA441 and both site migrations pass in order.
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
  that share a production file run one after the other, even on different tracks.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload.
- **Closeout.** Each task closes at the gate its **Gate** line names, from the `change`/`task` tiers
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
| Recovery authority (2026-11-17, user decision) | arch `media-ownership-unmodeled` option 1, tech watch `lifecycle-lease-host-local` | Restore in Railway and locally and copy production to staging or local. Apply the union of the verified target, artifact, retained-report and reachable source histories so restores preserve known purges. The target lifecycle lease is a PostgreSQL advisory lock. The database history replaces the file journal (SA436, SA437, SA442–SA444b). SA339 still covers media identity and retention authority. |
| Database-loss recovery | [Disaster recovery policy](decisions.md#backup-artifact-format-f5--m10), arch `purge-history-shares-database-fate` | Restore takes priority. The explicit, typed lost-source acknowledgement permits restore with the purge history that survives. After total loss, data purged after the available recovery point may return. Per-purge storage is optional. Recovery plans use frequent backups plus event-driven captures after completed organization purges. SA468 delivers operator guidance. |
| Interrupted restore | [Interrupted restore recovery](decisions.md#backup-artifact-format-f5--m10), tech `restore-marker-wedges-deploy-after-failed-pg-restore` | SA469 establishes proof. SA470 provides operator-run diagnostics and reconciliation for proved-safe outcomes. Unresolved outcomes keep deployment blocked. |
| Public forms notifications | [Notifications Contract](decisions.md#notifications-contract), coherence `post-commit-send-failure-status` | Keep best-effort delivery and the API status behavior. Clarify that the submission was saved, who receives the optional email and whether the submitter needs to act. SA466 implements the wording. |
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
| SA460 | Correct manual examples and the adapter census | 1 | — | Required |
| SA461 | Fix page landmarks and role selector names | 1 | — | Required |
| SA462 | Remove shadowed admin template copies | 1 | — | Required |
| SA463 | Prove scheduled-command contract adoption | 1 | — | Required |
| SA464 | Remove blog/social reader coercion and copied defaults | 2 | — | Required |
| SA465 | Stabilize collection pagination | 2 | — | Required |
| SA466 | Clarify form confirmation and notification status | 2 | SA465 | Required |
| SA467 | Redirect successful HTML form POSTs | 2 | SA466 | Required |
| SA468 | Document lost-source recovery and post-purge backups | 3 | — | Required |
| SA469 | Establish proof for interrupted restore outcomes | 3 | SA468 | Required |
| SA470 | Add safe operator reconciliation of replay markers | 3 | SA469 | Required |
| SA471 | Re-run the three audits after wave D | 1 | SA460, SA461, SA462, SA463, SA464, SA467, SA470 | Required |
| SA472 | Schedule the SA471 findings | 1 | SA471 | Required |
| SA448 | M5 general quality check and fix iteration | 1 | SA472 | Required |
| SA441 | M5 third quality check and fresh base project | 1 | SA448 | Required |
| SA395 | M5 migrate experto-ai-web | 1 | SA441 | Required |
| SA396 | M5 migrate bap-web | 1 | SA395 | Required |
| SA397 | M5 release v0.90 | 1 | SA396 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

### Track board

| Track | Preferred queue | Cross-track join | Production and test ownership |
|---|---|---|---|
| 1 | SA460 → SA461 → SA462 → SA463 → SA471 → SA472 → M5 | SA471 waits for SA464, SA467 and SA470 | Manual and architecture adapter table, analytics/orgs templates and accessibility checks, generator admin templates, vintage gate and adoption checks, audit and release closeouts |
| 2 | SA464 → SA465 → SA466 → SA467 | SA464 and SA467 feed SA471 | Blog/social readers and rule 3, CRM/forms ordering, forms send and redirect paths |
| 3 | SA468 → SA469 → SA470 | SA470 feeds SA471 | DR engine, backups restore/reporting, DR runbook, orgs purge-history checks and restore drills |

**Ready together** SA460, SA464 and SA468. SA465 can also proceed if SA464 is waiting on its own
environment. SA466 follows SA465 because both own forms `views.py`. SA467 follows SA466 to carry
the confirmation through the redirect. SA469 follows SA468 because both use the restore acceptance
fixtures. The independent Track 1 fixes can advance while restore evidence is gathered.
SA471 joins every wave-D sink on one merged commit. SA472 then schedules any new work before
SA448.

### Audit integration — tiering, tracks and batches

| Task | Audit finding or gap | Tier | Track | Sizing basis |
|---|---|---|---|---|
| SA460 | coherence `user-manual-plan-section`, gap 57 | 2-full | 1 | Discover documented commands and exceptions |
| SA461 | coherence `module-page-main-landmark`, `kit-select-accessible-name`, gap 56 | 2-full | 1 | One page accessibility concern with render and detector coverage |
| SA462 | coherence `generator-shadowed-admin-templates`, gap 55 | 2-full | 1 | Derive effective template precedence and prove emitted parity |
| SA463 | coherence `contract-step-class-runtime-only`, gap 54 | 2-full | 1 | Trace core-pin and embedded-module adoption evidence |
| SA464 | coherence `settings-reader-coercion-defaults`, gap 52 | 2-full | 2 | Two existing readers and one rule with source controls |
| SA465 | coherence `paged-collection-stable-order`, gap 58 | 2-full | 2 | Trace routed collections, client ordering and PostgreSQL verification |
| SA466 | coherence `post-commit-send-failure-status`, gap 53 | 2-full | 2 | Trace public HTML, JSON and custom confirmation text against the forms exception |
| SA467 | coherence `post-redirect-get`, gap 59 | 2-full | 2 | Trace success, validation and notification message transport |
| SA468 | arch `purge-history-shares-database-fate`, immediate containment | 2-full | 3 | Trace report callers and test a replacement database |
| SA469 | tech `restore-marker-wedges-deploy-after-failed-pg-restore`, evidence | 2-full | 3 | Isolated PostgreSQL outcome and failure-path investigation |
| SA470 | tech `restore-marker-wedges-deploy-after-failed-pg-restore`, repair | 2-full | 3 | Bounded, lease-protected reconciliation of proved outcomes |
| SA471 | Wave-D fix regression and named coverage limits | 2-full | 1 | Bounded audit continuation and artifact evidence |
| SA472 | Schedule SA471 findings | 2-full | 1 | Reconcile findings, write ownership and the release join |

The Tier 3 scope in the architecture findings is a production switch to independent purge
authority or a tenant through-table schema conversion. Both remain behind their activation
decisions. The compatible steps and isolated verification are listed under Deferred and monitored.
For the restore marker, SA469 separates evidence from SA470's bounded mutation. A recovery action
that could erase valid history or mark an incomplete restore safe re-enters the risk assessment.

### Ownership and merge coordination

- One active delivery per track. Merge reviewed changes into `v90` one at a time.
- Keep SA460's architecture edits to the adapter table. SA468 owns the DR runbook. SA461 owns
  orgs templates and rendered accessibility tests. SA469 and SA470 own the orgs replay checks and
  restore fixtures. SA463 owns vintage controls. Behavior owners assess their own adoption steps.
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

#### Audit round after wave C

- [x] **SA458 — Re-run the architecture, technical and coherence audits after wave C. Tier 2-full, Track 1.**
- [x] **SA459 — Schedule the SA458 findings. Tier 2-full, Track 1.**

SA458 covers product source at `c0fbb0d5`. Architecture and technical report complete. Coherence
censused all 24 formerly sampled pairs and recorded its remaining limits under Deferred and monitored.

#### Wave-D audit fixes — guidance, accessibility and contract checks

- [ ] **SA460 — Align the manual with the shipped commands and generated project. Tier 2-full, Track 1.**
  **Scope** Correct the plan overwrite workflow, orgs/module list, backup command names, required
  runtime DB URL, managed islands files, subtree recovery guidance and adapter census. Use the
  CLI, command discovery, generated settings, managed-path table and module catalog as authorities.
  **Files** `user_manual.md`, the adapter table in `module_architecture.md`, and docs-parity tests.
  **Acceptance** Focused checks reject the stale flag and command, accept real examples and allow
  clearly illustrative placeholders. Review required settings and lists against their owners.
  **Dependencies** —. **Gate** Core unit suite and documentation parity checks.

- [ ] **SA461 — Fix module landmarks and name the orgs role selectors. Tier 2-full, Track 1.**
  **Scope** Keep the shell as the main landmark on analytics pages and give each member-row role
  selector a contextual accessible name. Check module templates without making kit tag arguments
  mandatory for downstream callers. **Files** analytics `dashboard.html`, orgs `members.html`,
  `test_module_page_style_contract.py` and rendered module tests.
  **Acceptance** One visible main and each role selector named, with pre-fix templates as rejecting
  controls and conforming templates as accepting controls. **Dependencies** —.
  **Gate** Core unit suite and analytics/orgs integration.

- [ ] **SA462 — Keep one source for the generated admin templates. Tier 2-full, Track 1.**
  **Scope** Keep the emitted `common/templates/admin/` pair, remove the shadowed root pair and
  point the generator and tests at the actual winner. Check shadowing against generator precedence
  and preserve intentional theme overrides. **Files** `generator.py`, the admin template pairs
  and `tests/generator/test_themes.py`. **Acceptance** A shadowed root copy fails the guard,
  intentional overrides pass and generated admin output stays byte-identical.
  **Dependencies** —. **Gate** Core unit and generated-project lanes.

- [ ] **SA463 — Require adoption evidence for scheduled-command behavior. Tier 2-full, Track 1.**
  **Scope** Reissue `sa373b-scheduled-enabled-setting` under a new ID and fix the vintage
  classifier to see shipped module runtime changes. Use `package` and a package minimum only
  where the lockstep pin proves the behavior. Where the embedded module update is independently
  required, bind its existing module-vintage evidence so a new core pin alone cannot mark a
  stale checkout adopted. **Files** `data/project_contract.yml`, `scripts/_vintage_classes.py`,
  vintage tests and the relevant module manifest only if its adoption declaration needs revision.
  **Acceptance** Reject the old informational classification and stale adoption, accept updated
  consumers and informational docs/lockfile-only controls, and preserve existing recorded IDs.
  **Dependencies** —. **Gate** Core unit, adoption replay and the vintage gate. Apply release-tier
  checks if shared gate infrastructure changes.

#### Audit round after wave D

- [ ] **SA471 — Re-run the architecture, technical and coherence audits after wave D. Tier 2-full, Track 1.**
  **Scope** Review wave D fix regressions and re-verify open findings and fired watches on one
  merged product commit. Close the six-module export census (`modules/D`), the deployment
  runbook and architecture MUST-rule census (`docs-content/O`), and `packages/U` using local
  0.90 candidate artifacts or CI evidence for that same commit. Use the roster-driven
  installed-wheel lifecycle when suitable evidence is missing. **Files** The three audit reports.
  **Acceptance** Each report names the same product basis and records the tested controls,
  coverage and any specific limits with their next check. Check fresh-target DR evidence and
  distinguish observed results from source-only claims.
  **Dependencies** SA460, SA461, SA462, SA463, SA464, SA467, SA470.
  **Gate** Roadmap consistency and the candidate installed-artifact checks for `packages/U`.

- [ ] **SA472 — Schedule the SA471 findings. Tier 2-full, Track 1.**
  **Scope** Map open findings to bounded Tier 1 or Tier 2 tasks or triggered watches. Validate
  ownership and dependencies, and attach each release-required sink to SA448.
  **Files** This roadmap. **Acceptance** All findings are accounted for and every required fix
  reaches the M5 join. **Dependencies** SA471. **Gate** Roadmap consistency suite.

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA441 checks. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA448 — Run the general quality check and fix iteration after the wave-D audits. Tier 2-full; Track 1.**
  **Scope:** as SA394: after the wave-D re-audit, SA472 and any release-required follow-up have
  merged, run `make ci-e2e`, then `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on the same
  bytes. Generate a project from the candidate with every module and walk its public and logged-in
  pages JS-off and JS-on. Drill in-place, cross-database and source-lost restores, using a genuinely
  empty replacement database for the last case. Fix every failure in QuickScale with
  its test and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
  its own ticket first). **Files:** whatever the failures name.
  **Acceptance:** gates green and every page renders on one commit.
  **Dependencies:** SA472. **Gate:** release tier.
  **Why:** waves B–D changed restore, purge, env and release tooling; their fallout is fixed before
  the confirming pass.
- [ ] **SA441 — Rerun the full quality check and build a fresh base project. Tier 2-full; Track 1.**
  **Scope:** on the SA448-green commit: `make ci-e2e` and `make release-gate`, fix
  every failure in QuickScale with its test (a fix past Tier 2 splits into its own ticket before
  continuing); generate a project with every module and walk its public and logged-in pages JS-off
  and JS-on. **Files:** whatever the failures name. **Acceptance:** gates green and every page
  renders. **Dependencies:** SA448. **Gate:** release tier.
  **Why:** the M5 entry gate again, on the candidate SA395 starts from.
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

#### Wave-B audit fixes — restore re-apply and env guard (wave C)

- [x] **SA452 — Guarantee the purge re-apply after `pg_restore` commits.**
- [x] **SA454 — Align the retired-env guard with manifests, decouple and deploy preflight.**

#### Wave-D audit fixes — module settings and forms

- [ ] **SA464 — Read blog and social settings without coercion or copied defaults. Tier 2-full, Track 2.**
  **Scope** Use validated booleans for blog RSS and manifest-owned inputs for social's
  missing-configuration path. Add a targeted rule 3 detector for coercing readers and copied
  option defaults. **Files** blog `urls.py`, social `services.py`, `rules_settings.py` and tests.
  **Acceptance** Existing valid settings work, invalid or missing configuration remains explicit,
  the old sites fail the detector, and a raw reader passes. **Dependencies** —.
  **Gate** Blog/social integration and module conventions.

- [ ] **SA465 — Keep pagination stable when sort values tie. Tier 2-full, Track 2.**
  **Scope** Keep the existing primary sort and add a unique tie-breaker wherever effective
  ordering is tie-prone in CRM and forms, including CRM's client-selected sorts. Reuse DRF's
  ordering validation and the current paginator. **Files** CRM and forms `views.py`, focused API
  tests and the collection contract check. **Acceptance** Static tied data appears once across
  page boundaries for default and client ordering. Check every routed `PlainListPagination`
  collection and accept existing keys that are unique in their result scope.
  **Dependencies** —. **Gate** Core unit and CRM/forms PostgreSQL integration.

- [ ] **SA466 — Clarify form confirmation and notification status. Tier 2-full, Track 2.**
  **Scope** Use plain submission confirmation in public HTML and clarify the existing
  `notification_status` for API consumers. The optional email alerts the people who receive
  submissions for the form. Existing values describe the send workflow and carry no promise
  of delivery or a reply. Preserve custom success messages, best-effort sends and operator
  failure logging. **Files** Forms `views.py`, confirmation templates, forms README and
  API/HTML tests.
  **Acceptance** The submitter can tell the submission was saved and they need neither to
  resubmit nor wait for a confirmation email. Any notification copy names its purpose and
  recipient role without exposing addresses. Example copy is “Your submission was saved. You
  don’t need to send it again or wait for a confirmation email.” Cover configured and absent recipients, a send
  failure and the preserved API status values. Reconcile gap 53 with the recorded forms
  exception and retain the orgs sender-policy check.
  **Dependencies** SA465 (forms `views.py`). **Gate** Forms/orgs integration.

- [ ] **SA467 — Redirect after successful public form submissions. Tier 2-full, Track 2.**
  **Scope** Use post/redirect/get when no destination is configured and carry the success
  message through the redirect. Keep the configured redirect and 422
  validation rendering. **Files** Forms `views.py`, public form/thanks templates and HTML tests.
  **Acceptance** Successful POSTs redirect in both configurations, refreshing the resulting
  GET creates no submission or notification, and the rejecting control is the old 200-on-POST
  path. Keep the JSON response contract. **Dependencies** SA466 (forms response handling).
  **Gate** Forms integration.

### Track 3 — Lifecycle, DR and CLI contracts

#### Wave-B audit fixes — lost-source restore and module-name listing (wave C)

- [x] **SA450 — Add an explicit source-lost override to the cross-database restore.**
- [x] **SA456 — List the source-history env site under rule 37 and fix the probe trigger.**

- [x] **SA451 — Union the purge history of every retained report on restore.**
- [x] **SA453 — Keep a lock-release error from masking a completed restore.**

#### Wave-D audit fixes — database loss and interrupted restore

- [ ] **SA468 — Document lost-source recovery and post-purge backups. Tier 2-full, Track 3.**
  **Scope** Correct the source-lost warning, reports and operator text to reflect the restored
  capture's window when a replacement target has no same-source catalog. Qualify any narrower
  window with readable, matching evidence. Keep the typed acknowledgement and union behavior.
  Document frequent scheduled backups based on acceptable data loss and an event-driven
  capture after a completed organization purge using the existing capture workflow.
  **Files** `dr_engine/_cross_database.py` and `_restore.py`, backups restore command/help,
  `railway-operations.md` and focused report/drill tests.
  **Acceptance** An isolated empty-target drill has no surviving catalog, reports the verified
  limit and still restores successfully. Distinguish that result from the surviving-catalog
  case. The runbook explains when to take and verify a post-purge backup. **Dependencies** —.
  **Gate** Core unit and backups/orgs integration including the replacement-target drill.

- [ ] **SA469 — Prove which interrupted restore outcomes can be reconciled. Tier 2-full, Track 3.**
  **Scope** Use isolated PostgreSQL fixtures to distinguish rolled back, committed-but-unacknowledged,
  and committed-but-unreplayed restores. Include a cross-database case with live target orgs and
  source-derived pending rows. Trace lease ownership and the ordering of migration, source
  refresh, history replay and marker writes. **Files** Restore acceptance tests and DR guidance.
  **Acceptance** Record the durable evidence that distinguishes each outcome, checks still
  block unknown outcomes, and no failure test needs a live database. A non-zero runner exit
  and absence of E006 are individually insufficient proof. **Dependencies** SA468 (restore tests).
  **Gate** Core unit and isolated backups/orgs integration.

- [ ] **SA470 — Give operators a safe way to reconcile a replay marker. Tier 2-full, Track 3.**
  **Scope** Add a documented operator command that checks restore recovery state, explains
  what remains blocked and provides an explicit reconciliation action for a proved-safe case.
  Use the proof from SA469 and provide a read-only diagnostic mode.
  Take the target lifecycle lease, recheck the exact attempt and the full replay and E006
  invariants, and make the verified marker transition idempotent. Use additive attempt evidence
  if needed. Keep deployment blocked while proof is missing, while required history or schema
  work remains, or while an organization that should be purged is live. Marker clearance
  requires the explicit operator action.
  **Files** Orgs `_purge_history.py`, `checks.py`, management command and README, plus restore
  attempt evidence in the owning DR seam if needed.
  **Acceptance** Diagnostics report what blocks deployment without writing state.
  An isolated proven-safe case clears E005 without a second restore, and
  ambiguous commit, stale attempt, lease contention and unreconciled cross-database history
  refuse without losing purge records. If the verified proof requires changing restore or purge
  authority, keep refusal and rescope through the risk stop rule before authorizing mutation.
  **Dependencies** SA469. **Gate** Core unit and orgs/backups PostgreSQL integration.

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
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. The recovery window documented by SA468 is accepted. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Production local media (arch `production-local-media-flag`) | 1 | Ask whether experto-ai-web stores uploads at SA395 intake. Revisit the exception at first real upload or a second media-bearing project. |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Revisit snapshot no-op casts if rule 42 enforcement expands (Track 2), the contract `minimum` interpretation before any historical pin sweep (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a claimed billing action or kit accessibility regression in the M5 walkthrough (Track 1). |

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 above.

**Coverage limits.** SA458's architecture and technical runs are complete on their stated source
basis. Coherence reset all 24 sampling counters. Its remaining partial coverage is the six export
bodies in `modules/D`, runbook prose and architecture MUST-rules in `docs-content/O`, and the
absence of current built-artifact evidence in `packages/U`. SA471 owns those checks. The prior
sampled arch accessibility pair was already censused. Hosted or deployed behavior requires
same-basis evidence.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
