# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `90fb85ef` (2026-11-20) — deep-architectural-audit v12
> (`arch-audit/v12`, run: complete), deep-technical-audit v9 (`tech-audit/v7`, run: complete),
> deep-coherence-audit v4 (`coherence-audit/v3`, run: partial). The schedule applies the D1 update cutoff.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. Complete the migration-bound work, its verification and both site migrations. The release-only
   lane can proceed in parallel and joins at SA397. Update-deliverable work follows v0.90.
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
  - **Agent.** Deliver every task, Tier 2-full included, with Adaptive-mini: its scouts cover the
    discovery and its plan covers the planning. Do not route a task to the full Adaptive root. The
    dispatch prompt makes the task's **Gate** line Adaptive-mini's full gate, so the tier checks
    still run. A delivery merges back only after a clean review. A blocked cycle leaves its delta
    unmerged in the track worktree and records each open finding in the task body as a closure
    criterion.
  - **No Tier 3 is queued.** Tier 3 is the only tier that would need the full Adaptive root; a task
    that discovery pushes there is split under the risk stop rule, not escalated or abandoned.
    Ticket umbrellas with multiple slices are not executable tasks; dispatch
    one listed slice at a time. Tests, docs and generated output belong to the behavior they deliver.
- **Plan first.** A task marked **Plan first** must settle a design, contract or placement before
  code. It runs as two Adaptive-mini cycles. The first is read-only: scouts gather the evidence and
  the session writes a **Plan** block into the ticket (files, steps, tests and stop conditions, as
  SA526 has), then stops for review. The second implements from that plan. A choice that belongs to
  the user is never settled inside a plan; it goes to its own decision ticket.
- **Risk stop rule.** If discovery finds a serious data-loss, authorization or irreversible-transition
  risk, leave that mutation undone: deliver the bounded evidence or compatible part as this
  dispatch's slice and queue the rest as its own task. More files than the ticket names is not such
  a risk; deliver, or split under **Slice size**. A dispatch never stops empty-handed on discovery
  alone. Never relabel a high-risk change to fit this roadmap.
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
- **Execution model.** Each task goes to an Adaptive-mini session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload.
- **Closeout.** Each task closes at the gate its **Gate** line names, from the `change`/`task` tiers
  in [validation policy](validation_policy.md#validation-tiers); a generator-template change adds a
  generated-project lane, not the release tier. The release gate (`make ci` or `make ci-e2e`, then
  `make release-gate`) runs only in SA448 and SA397, and on a task that touches shared build,
  CI or test infrastructure. A task's tests, docs, operator/user guidance, guard updates, audit
  reconciliation and one CHANGELOG line are part of that task.
- **Ticket IDs.** Ticket IDs stay allowed only in this roadmap, the audits, `docs/planning/`, commit
  messages and branch names; code, tests and shipped documents carry none. Drop the ID when the
  sentence already states the reason; otherwise state the behavior or a version/date
  (`git log --grep <ID>` recovers what a ticket did).
- **Pending leads.** A non-blocking issue a task discovers is recorded under Deferred and monitored
  as `- <lead> (found in <ID>)`; it does not grow the task's scope.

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
| Interrupted restore | [Interrupted restore recovery](decisions.md#backup-artifact-format-f5--m10), tech `restore-marker-wedges-deploy-after-failed-pg-restore` | Operator-run diagnostics reconcile proved-safe outcomes. Unresolved outcomes keep deployment blocked. |
| Public forms notifications | [Notifications Contract](decisions.md#notifications-contract), coherence `post-commit-send-failure-status` | Keep best-effort delivery and the API status behavior. The page says the submission was saved and whether the submitter needs to act. |
| Restore retry discharge (2026-11-19, team answer) | tech `restore-retry-cannot-clear-after-unresolved-attempt` | A fully successful restore under the lease discharges earlier unresolved attempts: it records them `superseded`, bound to an earlier `started_at` and the held lease generation. `quickscale_orgs_reconcile_restore --clear` keeps refusing them. |
| Restore-attempt outcome vocabulary (2026-11-19, user decision) | arch watch `restore-attempt-outcome-untyped`, arch hand-off | One outcome constant in code; the column stays a plain `CharField` with no migration. Typed choices wait for MIG. |
| Public list tie-break (2026-11-19, user decision) | tech `public-list-pagination-non-unique-order`, tech hand-off | Not fixed: publish timestamps carry sub-second precision. Revisit if a seed or bulk import writes equal timestamps; then add `-pk` in the two page views (no migration). |
| Rule 17 preview (2026-11-19, user decision) | coherence gap 60, question 12 | A read-only default run that reports what the write flag would remove satisfies rule 17; the checker flags a flag-selected write mode with neither a read-only default nor `--dry-run`. The report keeps exit 0. |
| DR state directory name (2026-11-19, user decision) | coherence `core-module-name-references`, gap 61 | Now: rule 37 reads path-segment literals and lists the three `.quickscale/backups/` sites as exceptions. Later: move DR state to a core-owned directory (SA478, Out of scope). |
| Recovery lifecycle (2026-11-19, user decision) | arch `recovery-lifecycle-protocol-unowned` option 3 + first step | No erasure obligation is recorded. Delete the legacy lease branches and retired journal write API and freeze the hook set by guard. D10 settles the account case: restores use the backup’s account data and keep organization-purge replay. SA575 documents that boundary and tests it; the former SA483 per-account report returns only on a concrete requirement. |
| Operator access (2026-11-19, user decision) | arch `operator-authority-multi-path` option 2 + option 3 | Only the platform owner uses `/admin`. Scope activation requires the existing owner authorization in SaaS; outside that owner-only mode, any existing permitted staff path also requires membership. Each switch is audited; the SaaS staff check fails on non-superuser staff. D10 confirms owner-only access for both sites. The `operator_scope` seam is a watch. |
| Background work (2026-11-19, user decision) | arch `async-work-has-no-owner` option 3 | Accept the single service. Serve a maintenance 503 while the replay marker is set. D4 uses exclusive CLI or one-off-job restores with traffic drained for M5. The application maintenance response lands after release. Django 6 Tasks (DB backend) is the watch's promotion path. |
| Privilege mode (2026-11-19, user decision) | arch `privilege-mode-multi-decider` option 1 | One `runtime` decider and one privileged-command set; role sync moves to predeploy; the web launcher strips `DATABASE_URL` before starting the server. |
| Generated-project upgrades (2026-11-19, user decision) | arch `upgrade-path-manual-ledger` option 1 + retirement | DB URL/role selection, launcher env checks, dev-proxy routes and env-name reads move behind package calls (one line in the user file). Under D14, retire eligible checks older than the migrated v0.90 baseline after proving that baseline’s direct upgrade. A merge updater is a watch. |
| Parity gates (2026-11-19, user decision) | arch `parity-gates-instead-of-single-source` options 1 + 2 | Derive instead of pin wherever wave F touches a copy; one cleanup task (SA490); the "remove a copy" rule in Rules. |
| Media privacy (2026-11-19, user decision) | arch red flag (public media URLs) | D10 confirms both sites use public assets only for this rollout. Revisit signed URLs or a public/private storage split when a site plans its first private upload. The required generated lockfile closes the separate lockfile red flag. |
| Env-var naming (ENV) | naming plan G3, G4 | (1) Every QuickScale-defined variable uses `QS_`; `QUICKSCALE_*` is retired. (2) Database names use `_DB_`, never `_DATABASE_` (URLs are `*_DB_URL`). (3) Module variables are `QS_<MODULE>_*`, module name as in its package. (4) Only platform-provided names are exempt; today only `DATABASE_URL`. No fallback reads of old names. Repo-internal names (tooling env vars, shell and private constants) use `_QS_*` (2026-11-07). |

**Global constraints:** every changed emitted or runtime contract is assessed against the vintage gate,
with required adoption steps in its owning task, preserving user edits and lockstep consumers. Do not
infer that every module-only change needs an emitted-file step. Close a linked coherence gap with both
rejecting and accepting controls; do not mark historical unverified items resolved because these pass.

**Seams kept:** `OrgCreateForm.save` as the shared creation boundary; the existing session-writing view
for organization selection; `dr_engine` internals behind a module-neutral port; module-owned idempotent
purge executors; Compose as the owner of its project's containers.

### Audit decisions confirmed

| Decision | Selected policy |
|---|---|
| D1 (A) · Migration cutoff | A supported QuickScale package upgrade, sealed `quickscale update`, and normal redeploy count as downstream delivery when both sites can adopt the change without editing their own files. This supersedes the blanket wave-F migration order. |
| D2 (A) · Project recovery | Apply, update, remove and deploy share locked admission against unfinished work. Each operation keeps its own recovery record and continuation rules. |
| D3 (A) · Forward restore | Use an empty replacement or prove the existing target compatible before any destructive step. Refuse incompatible targets before replacing data. |
| D4 (A) · Restore execution | Drain ordinary traffic for M5. An operator runs the restore through the CLI or a scoped one-off job. Confirm previous writers have terminated before retrying. Prove automatic writer fencing separately after release. |
| D5 (B) · Backup retention | Serialize prune, rollback-pin changes and restore source use under exclusive maintenance. Suspend competing retention jobs for M5, preserve pins, and refuse overlapping operations. Concurrent per-artifact claims are outside the adopted design. |
| D6 (A) · Release promotion | Build once, install and verify the exact distribution files, confirm those files on TestPyPI, then promote them to PyPI. Preserve the documented manual production-only path with exact-file verification and its existing approval. |
| D7 (A) · Anonymous Auth metadata | Serve titles and explicit noindex for anonymous sign-in, sign-up and account recovery. |
| D8 (A) · Readiness | Check the prerequisites for the configured service, including the database cache table when that backend is selected. Process liveness remains independent. |
| D9 (A) · Billing dashboard | Wire both existing controls. Open the Stripe portal for management and allow direct cancellation in QuickScale with the existing permission and confirmation rules. |
| D10 · Site policy | Both sites use owner-only admin and public assets only. Expiring links and separate private storage are future options if a private-media use case appears. Restore account data as held in the available backup, with no maximum data-loss window required and no account-erasure replay requirement. Continue replaying verified organization-purge history under the existing policy. |
| D11 (A) · Notifications disable | Preserve configured provider settings while disabling QuickScale sends. |
| D12 (A) · Bodyless JSON actions | Accept an absent body and validate supplied content through the shared JSON policy before mutation. |
| D13 (A) · CLI exit codes | Return 1 for underlying command failure and preserve the original status in redacted diagnostics. Reserve 2 for QuickScale usage errors. |
| D14 (C) · Direct upgrade floor | Support direct upgrades from the migrated v0.90 baseline only. Document the intermediate migration or adoption path for older projects, including v0.89. Keep historical adoption evidence and retire only obsolete active checks after proving the supported path. |
| D15 (A) · Apply checkpoints | Keep existing persisted IDs. The operator-run CLI's named stages re-observe their prerequisites when resumed, with no second workflow ledger. |

## Schedule and parallel execution

The schedule reflects the confirmed audit decisions. Read `Required` with the delivery
lane. **Before migration** joins at SA448. **Before publication** can run independently of the
site ports and joins at SA397. **After release** starts after SA397 (`Optional` in the schedule
schema means it does not gate v0.90, and the checkbox remains open).

Use the installed [update contract](user_manual.md#what-quickscale-update-changes-and-what-stays-yours)
to place work. A compatible sealed module, package runtime called by the migrated site, or managed
output goes after release under D1, with the two migrated v0.90 site shapes covered by SA573. User-owned launchers, Dockerfile,
starter pages, settings, Vite entrypoints and site-owned overrides need a migration-time change
when they are affected. A separate tool release cannot fix an already-run migration, build or
publication. Upstream-only improvements that do not affect those operations go after release.
M5 fixes discovered during verification use the same cutoff; record the frozen file, one-time
operation or failed release proof that requires early delivery.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA505 | Centralize admission for existing apply and update journals | 3 | — | Required |
| SA506 | Keep deploy on the settled project snapshot | 3 | SA505 | Required |
| SA509 | Resolve effective Compose service and namespace once | 3 | — | Required |
| SA499 | Make website-migration verification own its Compose project | 4 | SA509 | Required |
| SA500 | Promote migration recipients without losing the prior one | 4 | SA499 | Required |
| SA510 | Make desired config writes atomic | 3 | — | Required |
| SA516 | Use the shared schema authority in native development | 3 | — | Required |
| SA511 | Make Docker checkpoints prove prerequisites and migration | 3 | SA505, SA509, SA516 | Required |
| SA512 | Use the applied module set when embedding is skipped | 3 | SA511 | Required |
| SA513 | Preserve provenance and keep recovery files out of commits | 3 | SA512, SA510 | Required |
| SA486 | Read launcher environment policy from the package | 1 | — | Required |
| SA493 | Put access output under the shared log policy | 1 | SA486 | Required |
| SA495 | Prove effective production bootstrap in readiness | 1 | SA486 | Required |
| SA496 | Bind image policy to the configured media origin | 1 | SA486, SA495 | Required |
| SA497 | Resolve starter account links from active routes | 1 | SA495 | Required |
| SA501 | Give the starter landing page an explicit metadata classification | 1 | SA496, SA497 | Required |
| SA520 | Report a failed selected DR surface at the command boundary | 4 | — | Required |
| SA526 | Refuse restore when catalog identities collide | 4 | — | Required |
| SA575 | Document and verify the account and organization restore policy | 4 | SA526 | Required |
| SA582 | Lock-continuous publication for fresh and late apply targets | 3 | SA505 | Required |
| SA579 | Check both migration shapes at the update boundary | 1 | SA493, SA500, SA501, SA513, SA520, SA575, SA506, SA582 | Required |
| SA585 | Settle placement of deferred protections the migration needs | 1 | SA579 | Required |
| SA476 | Verify the migration-bound audit fixes | 1 | SA585 | Required |
| SA477 | Place remaining verification findings by delivery path | 1 | SA476 | Required |
| SA448 | M5 quality check and fix iteration | 1 | SA477 | Required |
| SA395 | Migrate experto-ai-web | 1 | SA448 | Required |
| SA396 | Migrate bap-web | 1 | SA395 | Required |
| SA542 | Build coordinated release distributions from the declared roster | 2 | — | Required |
| SA543 | Unify dependency metadata preparation for coordinated builds | 2 | SA542 | Required |
| SA565 | Use the rendered lint proof in the tag gate | 2 | — | Required |
| SA544 | Make the hosted build and install smoke consume one release candidate | 2 | SA543, SA565 | Required |
| SA545 | Bind manual publication to the verified candidate | 2 | SA544 | Required |
| SA546 | Reconcile publication against exact indexed bytes | 2 | SA544 | Required |
| SA580 | Record package and generated-install coverage for the verified candidate | 2 | SA544 | Required |
| SA547 | Require TestPyPI verification before normal PyPI promotion | 2 | SA545, SA546, SA580 | Required |
| SA577 | Attest exact release bytes at closeout | 2 | SA547 | Required |
| SA397 | Release v0.90 | 1 | SA396, SA577 | Required |
| SA475 | Backups help witness for the historical contract | 3 | SA397 | Optional |
| SA482 | Retire duplicate lifecycle write paths | 3 | SA475, SA397 | Optional |
| SA489 | Gate live serving on unfinished restore evidence | 3 | SA482, SA397 | Optional |
| SA490 | Retire redundant gate literals and expired tooling | 1 | SA547, SA397 | Optional |
| SA583 | Define the target-bound writer authority contract | 3 | SA482, SA397 | Optional |
| SA491 | Prototype archive fencing on isolated PostgreSQL | 3 | SA583, SA397 | Optional |
| SA503 | Derive workspace lint, typing and environment checks from the roster | 2 | SA490, SA542, SA397 | Optional |
| SA504 | Route scoped module tests through the owned database profile | 2 | SA503, SA397 | Optional |
| SA507 | Give removal a durable recovery record | 3 | SA505, SA397 | Optional |
| SA508 | Recover update effects with durable ownership proof | 3 | SA505, SA507, SA397 | Optional |
| SA514 | Use named apply descriptors for the remaining stages | 3 | SA507, SA508, SA513, SA397 | Optional |
| SA584 | Define migration and replay writer authority contracts | 3 | SA491, SA397 | Optional |
| SA518 | Prove forward migration and replay use current operation authority | 3 | SA584, SA397 | Optional |
| SA548 | Use shared prep in developer wheel consumers | 2 | SA543, SA547, SA397 | Optional |
| SA549 | Derive the generated core floor from the released version | 1 | SA397 | Optional |
| SA550 | Make documented extension registration idempotent | 1 | SA397 | Optional |
| SA556 | Document the Forms admin challenge consistently | 4 | SA397 | Optional |
| SA558 | Normalize child failures and preserve their diagnostics | 3 | SA516, SA509, SA397 | Optional |
| SA559 | Document removal’s retained data behavior | 3 | SA507, SA397 | Optional |
| SA560 | Describe the shipped starter and migration boundaries | 1 | SA397 | Optional |
| SA561 | Print the selected desired config in plan guidance | 3 | SA510, SA397 | Optional |
| SA562 | Keep the previous CLI install active through failed activation | 1 | SA548, SA397 | Optional |
| SA563 | Give scanner downloads a clear cleanup owner | 2 | SA397 | Optional |
| SA566 | Validate supplied content on bodyless JSON actions | 2 | SA397 | Optional |
| SA573 | Re-verify post-release update delivery on migrated vintages | 1 | SA544, SA397 | Optional |
| SA488 | Retire active checks older than the migrated v0.90 baseline | 1 | SA475, SA573, SA397 | Optional |
| SA521 | Publish local media replacements atomically | 3 | SA573, SA397 | Optional |
| SA522 | Separate artifact validation from restore ownership | 3 | SA526, SA573, SA482, SA397 | Optional |
| SA519 | Use a single owned outcome for scheduled snapshot capture | 3 | SA522, SA573, SA397 | Optional |
| SA523 | Rehearse exclusive backup maintenance and interrupted cleanup | 3 | SA522, SA397 | Optional |
| SA524 | Enforce exclusive maintenance for prune, pins and restore sources | 3 | SA523, SA573, SA397 | Optional |
| SA525 | Publish verification reports without losing history | 3 | SA522, SA573, SA397 | Optional |
| SA528 | Serialize invitation revoke and acceptance | 2 | SA573, SA397 | Optional |
| SA529 | Make organization slug promotion atomic | 2 | SA528, SA397 | Optional |
| SA530 | Validate Forms answers through the scalar field contract | 4 | SA397, SA573 | Optional |
| SA531 | Render Forms field feedback and required state through the kit | 4 | SA530, SA397 | Optional |
| SA532 | Bound Forms retention work by batch | 4 | SA530, SA573, SA397 | Optional |
| SA533 | Preserve analytics request policy in Forms adapters | 4 | SA530, SA397 | Optional |
| SA534 | Validate CRM nested notes before merging parent context | 4 | SA397, SA573 | Optional |
| SA535 | Classify the public Billing pricing page through the kit | 4 | SA501, SA573, SA397 | Optional |
| SA537 | Wire the Stripe portal and confirmed cancellation in Billing | 4 | SA535, SA397, SA573 | Optional |
| SA538 | Preserve Billing provider failure classification | 4 | SA537, SA397 | Optional |
| SA539 | Protect media writes when a Blog insert fails | 4 | SA397, SA573 | Optional |
| SA540 | Bind Social cache fill to publication generation | 4 | SA397, SA573 | Optional |
| SA541 | Prove disabled provider projections on a configured profile | 4 | SA397, SA573 | Optional |
| SA551 | Cache full-page and fragment responses by their actual variants | 1 | SA573, SA397 | Optional |
| SA552 | Use a bounded report decoder and dependable throttle | 1 | SA495, SA573, SA397 | Optional |
| SA553 | Bound discarded browser report work | 1 | SA552, SA397 | Optional |
| SA554 | Keep enhanced Blog taxonomy navigation and its metadata in sync | 4 | SA539, SA551, SA397 | Optional |
| SA555 | Use the kit controls for VIEW-AS | 2 | SA397, SA573 | Optional |
| SA564 | Check post-redirect-get at its shared behavior boundary | 4 | SA531, SA397, SA581 | Optional |
| SA567 | Classify Social public pages in both runtime modes | 4 | SA501, SA397, SA573 | Optional |
| SA568 | Give account paths one effective owner | 2 | SA573, SA397 | Optional |
| SA527 | Scope profile saves to user-editable fields | 2 | SA573, SA568, SA397 | Optional |
| SA536 | Exclude anonymous Auth utility pages from search indexing | 2 | SA568, SA397 | Optional |
| SA569 | Retain provider configuration through module disable | 4 | SA541, SA397 | Optional |
| SA557 | Apply direct typed snapshot reads where rule 42 governs | 4 | SA569, SA397, SA581 | Optional |
| SA570 | Replace stale adoption witnesses without rewriting history | 1 | SA488, SA397 | Optional |
| SA571 | Validate adopted package proof against the effective pin | 1 | SA570, SA397 | Optional |
| SA574 | Verify a backend’s zero-send result is a delivery failure | 4 | SA569, SA397 | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 4 | SA397, SA501, SA573 | Optional |
| SA578 | Integrate the proven writer fence for isolated maintenance | 3 | SA518, SA397 | Optional |
| SA581 | Retire the closed SA267 split-parity controls | 2 | SA490, SA397 | Optional |
| QST4 | Remove ticket IDs from shipped surfaces | 2 | — | Optional |
| QST5 | Remove ticket IDs from package source | 2 | — | Optional |
| QST6 | Remove ticket IDs from tests | 2 | — | Optional |
| QST7 | Remove ticket IDs from scripts, Make, CI and gate data | 2 | — | Optional |
| QST8 | Remove ticket IDs from technical docs | 2 | — | Optional |
| QST9 | Enforce ticket-ID placement across the tree | 2 | QST4, QST5, QST6, QST7, QST8, SA397 | Optional |

A dash means the task consumes no other open task. Table order adds no edges. Track N uses
`../quickscale-wt-trackN` and integrates into `v90`. Select the earliest ready task in either active lane on each
track; an unmet prerequisite frees that slot for another ready task. Validate
publication work against a stable fixture revision while migration work changes product files. Prepare
separate databases, Compose projects, ports and build output paths. Shared validation runs after
a join and reads the merged files.

### Track board

| Track | Before migration | Before publication | After release |
|---|---|---|---|
| 1 | SA486 → SA493 → SA495 → SA496 → SA497 → SA501 → SA579 → SA585 → SA476 → SA477 → SA448 → SA395 → SA396 | SA397 | SA490 → SA549 → SA550 → SA560 → SA562 → SA573 → SA488 → SA551 → SA552 → SA553 → SA570 → SA571 |
| 2 | — | SA542 → SA543 → SA565 → SA544 → SA545 → SA546 → SA580 → SA547 → SA577 → QST4 → QST5 → QST6 → QST7 → QST8 | QST9 → SA581 → SA503 → SA504 → SA548 → SA563 → SA566 → SA528 → SA529 → SA555 → SA568 → SA527 → SA536 |
| 3 | SA505+SA582 → SA509 → SA516 → SA510 → SA511 → SA512 → SA513 → SA506 | — | SA475 → SA482 → SA489 → SA583 → SA491 → SA507 → SA508 → SA514 → SA584 → SA518 → SA558 → SA559 → SA561 → SA521 → SA522 → SA519 → SA523 → SA524 → SA525 → SA578 |
| 4 | SA526 → SA575 → SA520 → SA499 → SA500 | — | SA556 → SA530 → SA531 → SA532 → SA533 → SA534 → SA535 → SA537 → SA538 → SA539 → SA540 → SA541 → SA554 → SA564 → SA567 → SA569 → SA557 → SA574 → SA576 |

```text
         Before migration                Before publication     After release
Track 1: SA486 → SA493 … SA396 ► SA397 ► SA490 → SA549 … SA571
Track 2: — ► SA542 → SA543 … QST8 ► QST9 → SA581 … SA536
Track 3: SA505+SA582 → SA509 … SA506 ► — ► SA475 → SA482 … SA578
Track 4: SA526 → SA575 … SA500 ► — ► SA556 → SA530 … SA576
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA486 | in progress in `quickscale-wt-track1` | yes | task tier, generated-project lane | after review, serialized queue | — |
| 2 | SA542 | in progress in `quickscale-wt-track2` (SA502) | — | release tier (shared CI) | after review, serialized queue | — |
| 3 | SA505+SA582 | in progress; partial merged at `4723c2df` | — | open findings F-017–F-025; next base `4723c2df..HEAD` | after a clean combined review | — |
| 4 | SA526 | in progress in `quickscale-wt-track4` | yes | task tier | after review, serialized queue | — |

SA505 and SA582 are one delivery and close together. SA509 shares `_steps.py` and `_context.py`
with it, so SA509 stays queued behind it on Track 3 and Track 4's SA499 waits for SA509. The
critical path to SA579 is about eight slots on each of Tracks 1, 3 and 4. Track 4 holds the restore
path and migration-verification tooling before release. SA515's target inventory and SA572's
serving credential boundary are delivered; SA485 delivered the credential contract. SA564 and
SA557 wait for SA581 because all three change the module-convention tests. Publication-only work
joins the site migrations at SA397; SA579 assembles the migration inputs, then SA476–SA448 verify
the integrated candidate. Site migrations stay serial.

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. SA515/SA517/SA526 bound M5 to compatible targets and isolated maintenance with proved writer termination. SA491, SA518 and SA578 prove and integrate the archive, schema and replay fence. |
| `upgrade-path-manual-ledger` · Generated-project upgrades | Move runtime and route policy behind package calls and managed output in SA485 and SA486, then expire obsolete active predicates in SA488 and SA570 without altering historical IDs. SA579/SA573 verify which downstream files receive the behavior. |
| `privilege-mode-multi-decider` · Privileged database roles | SA572 keeps credential resolution and generated serving on the restricted path, with maintenance in explicitly scoped jobs; SA485 removes the remaining inherited credential from the launcher. |
| `apply-step-ids-persisted-positional` · Apply checkpoint contract | SA511 uses stable stage IDs and observes durable prerequisites before claiming progress. SA512/SA513 protect the effective module set and provenance. SA514 moves the remaining stage consumers onto the same contract. |
| `project-recovery-admission-procedural` · Project recovery admission | SA505/SA506 put journal admission and deployment behind a project lock and settled snapshot. SA507 and SA508 add command-specific recovery evidence to that owner. |
| `independently-rebuilt-release-candidates` · Release artifacts | SA542–SA547 derive and prepare one release candidate, exercise it before publishing and bind index verification to the same filenames and digests. SA577/SA580 carry that evidence to closeout. |

The `restore-source-evidence-unbound` watch stays under Deferred and monitored. A named adjacent
finding can share the same task when it has the same owner and proof. SA478 keeps the three rule
37 exception retirements. SA475 carries the historical module help witness.

Tier 2-full covers bounded caller discovery, integration or state planning inside one
Adaptive-mini delivery. Tier 2-fast
entries have known targets and focused acceptance. Each task owns tests and contract/adoption
evidence with its change. Shared CI, test infrastructure and release-build tasks use the
release-tier checks in Rules. Generated output also takes the generated-project lane.
Production database or storage risk is bounded by read-only checks, preflight refusal,
compatible behavior or scratch rehearsals. Archive, schema migration and replay fencing are
separate proofs. Artifact deletion claims and delegation changes require further review before
production activation. An implementation task whose deployment would still have high-risk
failure modes must return to the sizing and risk rules before any live transition.

SA531 consumes the fired `kit-form-markup-two-sources` watch and SA570 the fired
`ui-contract-not-kit-surface-bound` watch. Other watches follow their recorded triggers. Coherence gaps
without a demonstrated defect, unverified historical IDs, and source-only package concerns
remain verification scope with SA476 or SA580 as applicable.

### Ownership and merge coordination

- Track 1 owns generated templates, runtime launch and vintage contracts, kit internals, migration
  tooling, the SA485 credential boundary and milestone/roadmap closeout. Track 2 owns orgs and auth
  module behavior, conventions and release/CI proof. Track 3 owns project operation admission, CLI
  apply and deploy workflow, and DR internals after release. Before release, Track 4 owns the M5
  restore path (SA515–SA575, SA520) and the SA499–SA500 migration-verification tooling. After
  release it owns Forms, CRM, Billing, Blog, Social and Notifications module behavior.
- Cross-track files follow explicit edges. SA572's landed credential contract precedes SA517 on
  maintenance authority, and SA485 consumed it for the launcher; the DR resolver and backups admin
  files border Track 4's SA515 and are untouched by the in-flight SA505+SA582. SA509 precedes
  SA499 and SA511 on Compose. SA579 consumes the island-output ownership inventory and the
  migration verification and promotion work from SA499–SA500.
  SA495 precedes SA497 on generated URL configuration. SA501 precedes the embedded metadata
  adopters. SA544 precedes SA573 on installed artifacts. SA548 precedes SA562 on installation.
- Queue one active delivery per track and serialize shared policy docs, CHANGELOG, audit reports,
  gate files and `project_contract.yml` appends during merge. If a task discovers a shared production
  file or reads a file another task is changing, add a dependency before running them concurrently.
  Run shared checks against the joined revision. See the
  [execution policy](validation_policy.md#candidate-review-and-integration).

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
- **Compact entries.** **Ownership** names the Files and **Audit** is the `why →` line. With no
  **Gate** line, the gate is task tier plus the generated-project lane for templates, the vintage
  gate for contract steps, and release tier for shared CI/build/test infrastructure. `why →` is
  the reason a task is scheduled, not extra scope.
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
- [x] **SA480 — Require a lockfile in generated projects.**
- [x] **SA484 — Give privilege mode one owner in `runtime`.**
- [x] **SA487 — Derive the dev-proxy routes from module manifests.**

- [x] **SA572 — Verify maintenance credentials stay outside the serving service.**

- [x] **SA485 — Keep the superuser credential out of the web process.**

- [ ] **SA486 — Read launcher env checks and env names through the package. Tier 2-full, Track 1.**
  Before migration. **Scope** The hard-coded `critical_vars` lists in the launchers and the remaining QuickScale env
  reads in the settings templates become runtime calls, so a rename touches the package, not every
  project's code. The operator interface keeps naming the variables it asks the operator to set:
  `.env.example`, the Compose environment, README/OPERATIONS and test fixtures that set them. The
  privileged/runtime database split is unchanged. **Files** `start.sh.j2`, `predeploy.sh.j2`,
  `base.py.j2`/`production.py.j2`/`local.py.j2`, a runtime env module, `project_contract.yml`.
  **Acceptance** No generated launcher or settings file names `QS_RUNTIME_DB_URL`; renaming it in a
  scratch branch touches no launcher or settings template, only the operator interface above (paper
  probe recorded in the task). **Dependencies** —. **Sizing** Launchers plus one runtime module. **Gate** Task
  tier plus the generated-project lane and the vintage gate. why → arch `upgrade-path-manual-ledger` (env probe)

- [ ] **SA476 — Verify the migration-bound audit fixes. Tier 2-full, Track 1.**
  Before migration. **Scope** Check current audit IDs and changed seams on the integrated migration candidate.
  Cover generated ownership and launchers, operation admission and apply recovery, and restore
  reconciliation. Run the previously paper-only restore reconciliation suite. Document each
  remaining source-only claim and hand installed-artifact evidence to SA580. **Files** audit
  evidence and selected owning suites. **Acceptance** A bounded evidence record per changed seam
  cites the actual revision and command outcomes. **Dependencies** SA585. **Gate** Task tier per
  affected domain. **Sizing** Evidence across known seams, with website and artifact tests owned
  by their implementation tasks.

- [ ] **SA477 — Place remaining verification findings by delivery path. Tier 2-full, Track 1.**
  Before migration. **Scope** Reconcile the SA476 findings to the schedule and identify any newly required
  generated-file or one-time migration work before SA448. Apply the update cutoff to all other
  findings. **Files** this roadmap and linked evidence. **Acceptance** Every newly open finding
  has a bounded task or evidence trigger and any new migration dependency is explicit.
  **Dependencies** SA476. **Gate** Roadmap consistency.

#### Migration-bound audit work

- [ ] **SA493 — Put access output under the shared log policy. Tier 2-full, Track 1.**
  Before migration. **Ownership** Gunicorn configuration and start template. **Scope and
  acceptance** Use one formatter policy for access and app logging. Assert bounded route data
  without sensitive request targets or referrers in emitted access output. Keep access events
  useful.
  **Audit** `generated-gunicorn-logs-sensitive-urls`, architecture access-log red flag. **Dependencies** SA486.

- [ ] **SA495 — Prove effective production bootstrap in readiness. Tier 2-full, Track 1.**
  Before migration. **Ownership** generated URLconf, predeploy bootstrap and runtime readiness.
  **Scope and acceptance** Share the cache bootstrap prerequisite across initialization and
  readiness. Check missing database-cache table with current migrations, healthy database cache and
  Redis. Keep process liveness database-free. **Decision** D8.
  **Audit** T `production-readiness-predeploy-cache` D8. **Dependencies** SA486.

- [ ] **SA496 — Bind image policy to the configured media origin. Tier 2-full, Track 1.**
  Before migration. **Ownership** generated settings and storage runtime policy. **Scope and
  acceptance** Derive the exact allowed origin through the existing settings seam or document a
  required explicit origin configuration. Test public cloud-backed assets and local defaults. **Decision**
  D10.
  **Audit** T `generated-csp-blocks-cloud-media` D10. **Dependencies** SA486, SA495.

- [ ] **SA497 — Resolve starter account links from active routes. Tier 2-full, Track 1.**
  Before migration. **Ownership** starter Profile template and route resolver. **Scope and
  acceptance** Resolve enabled account links by name. Test all supported Auth present and absent
  variants on rendered pages.
  **Audit** T `starter-auth-links-by-route`. **Dependencies** SA495.

- [ ] **SA501 — Give the starter landing page an explicit metadata classification. Tier 2-full, Track 1.**
  Before migration. **Ownership** starter home view and generated shell. **Scope and acceptance**
  Wire one package-owned policy hook into the generated shell and classify the starter landing page.
  Prove missing context fails on required routes and project-owned pages have an explicit
  classification path. Embedded page adoption follows after release.
  **Audit** T `public-page-seo-head`. **Dependencies** SA496, SA497.

- [ ] **SA579 — Check both migration shapes at the update boundary. Tier 2-full, Track 1.**
  Before migration. **Ownership** migration fixtures and M5 intake checklist. **Scope and
  acceptance** Produce one preflight record for each site from its current revision and a
  representative generated fixture. Record generated and managed files, project-owned overrides,
  distribution pins, selected modules and the apply, remove, update and restore flows M5 will use.
  For each deferred site-facing slice, name the package or managed seam that delivers it and any
  override that would mask it. Rehearse the affected ownership boundary on the fixture. Where a
  one-time workflow needs a deferred protection, record the hazard, the slice and the workflows
  that avoid it for SA585; do not choose the placement here. Hand SA395 and SA396 the inventory and
  required site-owned edits. The site ports run in those tickets. **Decision** D1.
  **Audit** D1 `upgrade-path-manual-ledger` `dynamic-island-output-ownership`. **Dependencies** SA493, SA500, SA501, SA513, SA520, SA575, SA506, SA582.

- [ ] **SA585 — Settle placement of deferred protections the migration needs. Tier 2-fast, Track 1.**
  Before migration. **Decision ticket.** **Ownership** this roadmap's schedule and Decisions locked.
  **Scope and acceptance** For each hazard SA579 recorded, put the options to the user in plain
  terms: move the deferred slice before migration, or use a supported workflow that avoids the
  hazard. Record each choice under Decisions locked and update the schedule, board and SA395/SA396
  hand-off to match. With no recorded hazard, close with that statement. No product change.
  **Dependencies** SA579. **Gate** `scripts/roadmap_tool.py check` and its tests.

#### Post-release audit work

- [ ] **SA488 — Retire active checks older than the migrated v0.90 baseline. Tier 2-full, Track 1.**
  After release. **Scope** Set the direct-upgrade floor to the migrated v0.90 baseline and retire
  eligible older active predicates while preserving immutable history and existing adoption IDs.
  Document how older sites reach the migrated baseline through the existing migration or adoption
  path, including v0.89. Require a reason for any new manual step affecting a user-owned target.
  **Files** `project_contract.yml` schema/loader, `scripts/check_project_contract_vintage.py`,
  `scripts/_vintage_adoption.py`, upgrade guidance and focused tests.
  **Acceptance** Rerun SA573’s two migrated-v0.90 upgrade fixtures with the new floor in effect.
  A pre-floor fixture receives a clear intermediate-path instruction. Exercise that documented
  path from a representative v0.89 fixture. Current applicable checks still reject missing
  adoption and the historical evidence remains readable. **Decision** D14.
  **Dependencies** SA475, SA573, SA397. **Gate** Task tier and the vintage gate.
  why → arch `upgrade-path-manual-ledger`

- [ ] **SA490 — Retire redundant gate literals and expired tooling. Tier 2-full, Track 1.**
  After release. **Scope** Delete the SA117 scope-guard tooling and its Makefile lines (or give it
  an owner and an expiry); replace `EXPECTED_GATE_COUNT` with the count derived from
  `gate_registry.json`; delete parity tests that derivation replaced. **Files** the SA117 scripts, `Makefile`, the gate
  registry tooling and generated CI. **Acceptance** Every remaining gate is in the registry; no
  hand-pinned gate count; the deleted tooling has no caller. **Dependencies** SA547, SA397. Consume the final promotion gate layout. **Sizing**
  Deletions plus one derived count. **Gate** Release tier (shared build and CI).
  why → arch `parity-gates-instead-of-single-source`

- [ ] **SA560 — Describe the shipped starter and migration boundaries. Tier 2-fast, Track 1.**
  After release. **Ownership** starter documentation, CLI discovery copy and legacy instructions.
  **Scope and acceptance** Describe Django templates and declared islands in current docs. Date
  legacy React migration instructions and keep historical references.
  **Audit** `starter-rendering-guides-current`. **Dependencies** SA397.

- [ ] **SA562 — Keep the previous CLI install active through failed activation. Tier 2-full, Track 1.**
  After release. **Ownership** scripts/install_global.sh. **Scope and acceptance** Publish a
  prepared installation only after prerequisites for the supported shim path are proved. Verify
  failed activation leaves the old command runnable.
  **Audit** T `global-install-activation-loses-previous`. **Dependencies** SA548, SA397.

- [ ] **SA573 — Re-verify post-release update delivery on migrated vintages. Tier 2-full, Track 1.**
  After release. **Ownership** disposable fixtures from both migration shapes and installed-version
  update proof. **Scope and acceptance** Apply the supported version upgrade and sealed update to
  both migrated v0.90 fixtures, using the site inventories from SA579 and a sealed candidate with
  an observable module or managed-output change. Verify the new behavior after a normal redeploy,
  compare user-owned files before and after, and run status for managed drift. Use these fixtures
  as the baseline for SA488 and the deferred site-facing batches. Flag any site edit that defeats
  the D1 delivery assumption.
  **Audit** `upgrade-path-manual-ledger` `public-page-seo-head` `auth-single-allauth-mount`. **Dependencies** SA544, SA397.

- [ ] **SA549 — Derive the generated core floor from the released version. Tier 2-full, Track 1.**
  After release. **Ownership** runtime_pins.py and release floor verifier. **Scope and acceptance**
  Use the declared full released version for the core lower bound and existing next-minor upper
  bound. Exercise .0 and a nonzero patch with generated dependencies and leave an existing valid
  lockfile intact.
  **Audit** `generated-lockstep-floor-release-patch`. **Dependencies** SA397.

- [ ] **SA550 — Make documented extension registration idempotent. Tier 2-full, Track 1.**
  After release. **Ownership** copyable extension example and receiver contract tests. **Scope and
  acceptance** Use a stable logical receiver identity and prove repeated registration still delivers
  exactly once. Retain guidance for existing project owners.
  **Audit** T `extension-example-registration-idempotence`. **Dependencies** SA397.

- [ ] **SA551 — Cache full-page and fragment responses by their actual variants. Tier 2-fast, Track 1.**
  After release. **Ownership** kit htmx and cache helpers. **Scope and acceptance** Vary on every
  request field used for history selection and preserve explicit revalidation. Exercise full,
  fragment and restore responses and explicit no-cache.
  **Audit** T `ui-htmx-history-vary`,`ui-public-cache-overwrites-no-cache`. **Dependencies** SA573,
  SA397.

- [ ] **SA552 — Use a bounded report decoder and dependable throttle. Tier 2-full, Track 1.**
  After release. **Ownership** kit reporting parser and cache limiter. **Scope and acceptance**
  Bound parsing and treat unsupported structure as bad input. Use a real atomic budget in the
  supported fallback with backend-specific tests. Exercise concurrent no-Redis reports, Redis and
  valid shallow input.
  **Audit** T `ui-client-report-json-depth`,`ui-database-cache-throttle-count-race`. **Dependencies**
  SA495, SA573, SA397.

- [ ] **SA553 — Bound discarded browser report work. Tier 2-fast, Track 1.**
  After release. **Ownership** kit browser report handler. **Scope and acceptance** Apply the budget
  before normalizing a discarded report while preserving the accepted report format. Verify excess
  reports never reach normalization.
  **Audit** T `ui-report-normalizes-dropped-entries`. **Dependencies** SA552, SA397.

- [ ] **SA570 — Replace stale adoption witnesses without rewriting history. Tier 2-full, Track 1.**
  After release. **Ownership** adoption checks and module witness evidence. **Scope and acceptance**
  Keep IDs and evidence history stable. Use the active window and behavior witnesses to replace
  overlapping finalizer text checks without admitting a stale release, including the kit step that
  witnesses only `*KIT_APPS`. Exercise older installed fixtures and idempotent status.
  **Audit** `upgrade-path-manual-ledger` arch `ui-contract-not-kit-surface-bound`. **Dependencies** SA488, SA397.

- [ ] **SA571 — Validate adopted package proof against the effective pin. Tier 2-full, Track 1.**
  After release. **Ownership** package adoption classifier and status view. **Scope and acceptance**
  Re-adjudicate active package proof from the authoritative installed support and lock state. Test a
  supported upgrade, a downgraded package and a partial project install. Preserve recorded history.
  **Audit** A `package-proof-reads-core-pin-only`,`package-step-pin-not-self-satisfying`.
  **Dependencies** SA570, SA397.

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA448 — Run the general quality check and fix iteration on the migration candidate. Tier 2-full, Track 1.**
  **Scope:** after SA477 and any migration-required follow-up have merged, run `make ci-e2e`, then `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on the same
  bytes. Generate a project from the candidate with every module and walk its public and logged-in
  pages JS-off and JS-on. Drill in-place, cross-database and source-lost restores, using a genuinely
  empty replacement database for the last case. Fix migration blockers in QuickScale with their tests and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
  its own ticket first). **Files:** whatever the failures name.
  **Acceptance:** gates green and every page renders on one commit; SA395 starts from it.
  **Dependencies:** SA477. **Sizing:** fixes past Tier 2 split out. **Gate:** release tier.
  why → M5 entry gate on the integrated migration candidate

- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full, Track 1.**
  **Scope:** step 15, smallest site first. Apply the confirmed D10 site policy and the generated ownership inventory from SA579. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally, green. (b) operator-gated deploy after a tested deploy-revert drill. **Files:** the site
  repo; QuickScale fixes with their tests. **Acceptance:** served pages and login pass on the live
  site; revert restores the previous revision. **Dependencies:** SA448; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA448 gates. why → design-system step 15

- [ ] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. Apply the confirmed D10 site policy and the generated ownership inventory from SA579. (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. (b) operator-gated deploy with a tested
  revert. (c) Identify the exact 12 demo listings, verify their recovery on a disposable target,
  and remove those records after operator approval. Drop the static `/properties/` sitemap entry.
  **Files:** the site repo and any QuickScale fix with its tests. **Acceptance:** as SA395.
  The sitemap omits the static entry, all 12 reviewed demo records are absent, and unrelated
  listings remain present.
  **Dependencies:** SA395; each slice after the previous. **Sizing:** deletion isolated in (c).
  **Gate:** as SA395. why → design-system step 15

- [ ] **SA397 — Release v0.90. Tier 2-full, Track 1.**
  **Scope:** join the final site evidence and publication proof. Revalidate any SA448 inputs changed
  by integration and run `make release-gate`. Merge `v90` into `main` and verify the tree to tag
  matches the validated tree or rerun affected proof before tagging. Complete the release notes,
  exact-candidate build and promotion. Tag push and PyPI upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the actual tag candidate
  passes installed and generated behavior, the normal promotion verifies TestPyPI, and SA577’s
  closeout matches every expected release file against PyPI.
  **Dependencies:** SA396, SA577. **Sizing:** release mechanics only. **Gate:** release tier.
  why → finish-line goal 2

### Track 2 — Module service, model behavior and convention gates

- [x] **SA452 — Guarantee the purge re-apply after `pg_restore` commits.**
- [x] **SA454 — Align the retired-env guard with manifests, decouple and deploy preflight.**
- [x] **SA464 — Read blog and social settings without coercion or copied defaults.**
- [x] **SA465 — Keep pagination stable when sort values tie.**
- [x] **SA466 — Clarify form confirmation and notification status.**
- [x] **SA467 — Redirect after successful public form submissions.**
- [x] **SA474 — Accept a read-only preview under rule 17 and detect module names in core path segments.**
- [x] **SA481 — Gate admin org selection and make "staff implies superuser" executable.**
- [x] **SA492 — Reject generated package names that collide with imports or scaffold paths.**
- [x] **SA494 — Keep local configuration outside image builds.**
- [x] **SA498 — Use one owner map for dynamic island outputs.**

#### Publication proof

- [x] **SA502 — Apply both documented coverage floors in required CI.**

- [ ] **SA542 — Build coordinated release distributions from the declared roster. Tier 2-full, Track 2.**
  Before publication. **Ownership** Make build and shared release roster. **Scope and acceptance**
  Derive full build dispatch from the roster. Add or remove a fixture distribution and verify all
  full entry points follow the same ordered set.
  **Audit** `coordinated-release-build-roster`. **Dependencies** —.

- [ ] **SA565 — Use the rendered lint proof in the tag gate. Tier 2-fast, Track 2.**
  Before publication. **Ownership** publish.yml and existing rendered frontend proof. **Scope and
  acceptance** Invoke the proof used by branch CI and reject an emitted ESLint-only failure while
  keeping the existing build check.
  **Audit** T `rendered-frontend-lint-publish-parity`. **Dependencies** —.

- [ ] **SA543 — Unify dependency metadata preparation for coordinated builds. Tier 2-full, Track 2.**
  Before publication. **Ownership** scripts/prepare_publish.py and wheel metadata checker. **Scope
  and acceptance** Use parsed roster-based staging as the policy owner. Assert release artifacts
  contain no coordinated sibling path and supported dependency ranges survive. Leave caller
  migrations to SA544 and SA545.
  **Audit** `release-wheel-dependency-rewrite-parity`. **Dependencies** SA542.

- [ ] **SA544 — Make the hosted build and install smoke consume one release candidate. Tier 2-full, Track 2.**
  Before publication. **Ownership** publish workflow and installed-wheel smoke input. **Scope and
  acceptance** Build once in an unprivileged job with the canonical metadata prep and a file and
  SHA-256 manifest. Install the exact wheels in an isolated job and verify supported sdists from
  that bundle. Reject mutated or extra artifacts.
  **Audit** `independently-rebuilt-release-candidates` `release-wheel-dependency-rewrite-parity`. **Dependencies** SA543, SA565.

- [ ] **SA545 — Bind manual publication to the verified candidate. Tier 2-full, Track 2.**
  Before publication. **Ownership** scripts/publish.sh and shared candidate manifest reader. **Scope
  and acceptance** Require a fresh scoped bundle or an explicitly supplied verified manifest. Smoke
  those same files and reject stale workspace output. Test manual staging and production-only paths
  with fake publishers.
  **Audit** `independently-rebuilt-release-candidates` `manual-publish-stale-dist` `release-wheel-dependency-rewrite-parity`. **Dependencies** SA544.

- [ ] **SA546 — Reconcile publication against exact indexed bytes. Tier 2-full, Track 2.**
  Before publication. **Ownership** index verifier and shared bundle manifest. **Scope and
  acceptance** Compare expected filename, version and SHA-256 on every retry, including
  already-present files. Retry transient index errors within one budget and keep terminal mismatches
  visible. Exercise network failure, partial upload and differing digests with fixtures.
  **Audit** `publish-artifact-index-divergence`,`publish-index-retries-skip-outages` `independently-rebuilt-release-candidates`. **Dependencies** SA544.

- [ ] **SA580 — Record package and generated-install coverage for the verified candidate. Tier 2-full, Track 2.**
  Before publication. **Ownership** installed release-artifact smoke, generated output and adoption
  fixtures. **Scope and acceptance** Run the source-unverified packages/U slice against an installed
  0.90 candidate. Check manifest inventory, dependency metadata, generated lock pins and managed
  ownership. Use SA544’s candidate input when it becomes available.
  **Audit** `independently-rebuilt-release-candidates`, coherence package artifact coverage. **Dependencies** SA544.

- [ ] **SA547 — Require TestPyPI verification before normal PyPI promotion. Tier 2-full, Track 2.**
  Before publication. **Ownership** publish workflow promotion jobs. **Scope and acceptance**
  Gate the normal production publisher on exact-bundle install proof and successful TestPyPI
  verification of the same filenames and digests. Reject changed files, failed staging or
  missing evidence. Preserve the documented manual production-only route under SA545’s exact-file
  verification and existing approval. Exercise the job graph and fake uploads. **Decision** D6.
  **Audit** `independently-rebuilt-release-candidates` `release-testpypi-promotion`. **Dependencies** SA545, SA546, SA580.

- [ ] **SA577 — Attest exact release bytes at closeout. Tier 2-full, Track 2.**
  Before publication. **Ownership** release checklist and synthetic closeout evidence. **Scope and
  acceptance** Dry-run the closeout against fixture index responses. Record the release source
  revision, candidate manifest, install result and each index’s observed filename, version and
  digest. A missing or mismatched distribution prevents closeout. SA397 runs the same check on
  the actual tag and published files. Keep existing approval gates.
  **Audit** `independently-rebuilt-release-candidates`. **Dependencies** SA547.

#### Post-release audit work

- [ ] **SA581 — Retire the closed SA267 split-parity controls. Tier 2-full, Track 2.**
  After release. **Ownership** `scripts/tests_module_conventions/*_parity.py` and the top-level
  `scripts/test_*_split_parity.py` / `*_parity.py` controls that name SA267. **Scope and
  acceptance** For each control, confirm whether it pins a closed split (frozen pre-split
  diagnostics, private-helper import rules) or a live parity contract. Delete split
  controls once every diagnostic they pin is asserted by the rule's own behavior tests; move any
  uncovered case into those tests first. Keep live parity checks and give each kept file a
  one-line reason. The rules' own tests and the module-conventions suite pass unchanged; per-rule
  branch coverage does not drop; `git grep SA267 -- scripts` returns only kept, justified files.
  **Sizing** Test-only deletions across about 21
  files (~8.4k lines), no production change; dispatch in two slices (module conventions, then
  top-level gates) if review load needs it. **Dependencies** SA490, SA397.
  **Gate** Task tier with the module-conventions suite
  and the gate-registry checks.
  why → arch `parity-gates-instead-of-single-source`; "Remove a copy, never only add a station"

- [ ] **SA503 — Derive workspace lint, typing and environment checks from the roster. Tier 2-full, Track 2.**
  After release. **Ownership** workspace roster and static-check dispatch. **Scope and acceptance**
  Discover eligible workspace members once and consume explicit owned exceptions. Prove a newly
  eligible package reaches each applicable gate and a deliberate exclusion is honored.
  **Audit** `workspace-static-roster-scope` `root-poetry-venv-scope`. **Dependencies** SA490, SA542, SA397.

- [ ] **SA504 — Route scoped module tests through the owned database profile. Tier 2-full, Track 2.**
  After release. **Ownership** Make scoped test dispatch and module integration runner. **Scope and
  acceptance** Delegate database scopes to the existing owned PostgreSQL and coverage runner. Prove
  a scoped test starts without an ambient database and focused pure checks stay light.
  **Audit** T `scoped-module-test-profile`. **Dependencies** SA503, SA397.

- [ ] **SA548 — Use shared prep in developer wheel consumers. Tier 2-full, Track 2.**
  After release. **Ownership** E2E workflow, global install and wheel input filter. **Scope and
  acceptance** Replace the remaining independent rewrite scripts and derive the E2E trigger from
  staged build inputs. Exercise changes only in the manifest, helper or package README.
  **Audit** `release-wheel-dependency-rewrite-parity` T `e2e-wheel-transitive-input-trigger-gap`. **Dependencies** SA543, SA547, SA397.

- [ ] **SA555 — Use the kit controls for VIEW-AS. Tier 2-fast, Track 2.**
  After release. **Ownership** orgs VIEW-AS fragments and kit control templates. **Scope and
  acceptance** Keep the existing authorized form and method while using the kit control renderer.
  Verify keyboard semantics and role-based availability.
  **Audit** `orgs-view-as-kit-controls`. **Dependencies** SA397, SA573.

- [ ] **SA563 — Give scanner downloads a clear cleanup owner. Tier 2-fast, Track 2.**
  After release. **Ownership** scripts/check_secret_scanning.py. **Scope and acceptance** Scope
  temporary acquisition across both scans and prove cleanup after success and failure without
  touching user-provided binaries.
  **Audit** T `secret-scan-acquisition-temp-leak`. **Dependencies** SA397.

- [ ] **SA528 — Serialize invitation revoke and acceptance. Tier 2-full, Track 2.**
  After release. **Ownership** orgs invitation state transition. **Scope and acceptance** Use one
  locked invitation-state transition for both writers and keep authorization semantics and mail
  outcomes. Test mutually exclusive terminal outcomes and ordinary acceptance.
  **Audit** T `orgs-invite-revoke-accept-race`. **Dependencies** SA573, SA397.

- [ ] **SA529 — Make organization slug promotion atomic. Tier 2-full, Track 2.**
  After release. **Ownership** orgs promotion command and mutation helper. **Scope and acceptance**
  Keep preview read-only and apply the entire database set in one transaction. Inject failure after
  an earlier successful write and prove rollback and normal complete promotion.
  **Audit** T `orgs-promotion-atomicity`. **Dependencies** SA528, SA397.

- [ ] **SA566 — Validate supplied content on bodyless JSON actions. Tier 2-full, Track 2.**
  After release. **Ownership** orgs member removal and invitation revoke, and the shared JSON action
  boundary. **Scope and acceptance** Accept a request with no body or valid optional JSON. Return
  the standard unsupported-media or malformed-JSON error before mutation for invalid content.
  Preserve authorization and normal response shapes. **Decision** D12.
  **Audit** `module-json-action-input-policy`. **Dependencies** SA397.

- [ ] **SA568 — Give account paths one effective owner. Tier 2-full, Track 2.**
  After release. **Ownership** auth mount declarations and managed URLs. **Scope and acceptance**
  Align mount priority around one canonical owner while preserving supported reverse names and
  aliases. Inspect effective nested paths with Auth enabled and disabled.
  **Audit** `auth-single-allauth-mount`. **Dependencies** SA573, SA397.

- [ ] **SA527 — Scope profile saves to user-editable fields. Tier 2-full, Track 2.**
  After release. **Ownership** auth profile form and save path. **Scope and acceptance** Write only
  profile fields and preserve concurrent authoritative account changes. Exercise a stale form
  instance and normal profile refresh.
  **Audit** `auth-profile-stale-user-write`. **Dependencies** SA573, SA568, SA397.

- [ ] **SA536 — Exclude anonymous Auth utility pages from search indexing. Tier 2-full, Track 2.**
  After release. **Ownership** auth templates and kit/auth metadata adapter.
  **Scope and acceptance** Serve titles and explicit noindex on anonymous sign-in, sign-up and
  recovery pages. Exercise the routes and verify public landing metadata and normal account
  navigation. **Decision** D7.
  **Audit** `public-page-seo-head`. **Dependencies** SA568, SA397.

#### Roadmap tooling and ticket-ID sweep

The board carries these tickets in Track 2's queues. Track 2 runs these `Optional` tickets in its
slack: QST4–QST8 follow SA577, since Track 2's publication work only has to land before SA397,
which waits on the site migrations. Only QST9 waits for SA397. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. QST4–QST8 change comments,
docstrings, prose and file names only, never behavior.

- [x] **QST1 — Compute roadmap readiness, claims and overlaps from the schedule. Tier 2-full, Track 2.**

- [x] **QST2 — Check audit and roadmap finding links. Tier 2-fast, Track 2.**

- [x] **QST3 — Keep the roadmap board current through the tool. Tier 2-fast, Track 2.**

- [ ] **QST4 — Remove ticket IDs from shipped surfaces. Tier 2-full, Track 2.**
  **Scope** Generator templates (for example `generator/templates/README.md.j2` and
  `themes/showcase_react/{README.md,vite.config.ts,e2e/public-pages.spec.ts}`), comments and step
  prose in `quickscale_core/src/quickscale_core/data/project_contract.yml` (prose edits carry the
  reviewed marker under "Contract step identity"), and user-visible CLI strings. Skip files that
  SA486 changes until it merges. **Files** found by `git grep` under `generator/templates/` plus
  `project_contract.yml`. **Acceptance** No ticket ID under `generator/templates/` or in contract step
  prose; no behavior change. **Dependencies** —. **Gate** Task tier plus the generated-project lane
  and the vintage gate.

- [ ] **QST5 — Remove ticket IDs from package source. Tier 2-fast, Track 2.**
  **Scope** Comments and docstrings under `quickscale_*/src` (about 210 references), outside QST4's
  files. **Acceptance** No ticket ID in package source; no behavior change. **Dependencies** —.
  **Gate** Task tier.

- [ ] **QST6 — Remove ticket IDs from tests. Tier 2-fast, Track 2.**
  **Scope** About 515 references in test code; rename `quickscale_cli/tests/test_sa94_theme_preflight.py`,
  `quickscale_core/tests/test_sa94_generator_removal.py` and
  `quickscale_core/tests/fixtures/sa90_emission_manifests.json` by purpose and update their loaders.
  **Acceptance** No ticket ID in test code or names; the same tests are collected. **Dependencies**
  —. **Gate** Task tier.

- [ ] **QST7 — Remove ticket IDs from scripts, Make, CI and gate data. Tier 2-full, Track 2.**
  **Scope** About 630 references under `scripts/`, the Makefile and `.github/workflows/`. Rename the
  `scripts/*sa117*` files and `scripts/sa117_scope.json` by purpose; drop `(SAnnn)` from CI job names at
  their source of truth (`scripts/gate_registry.json` and the CI generation check); rewrite
  `decision_ref` and rationale text in `scripts/security_suppressions.json` and
  `scripts/secret_scan_suppressions.json` after reading their validators. Update the SA490 and SA581
  bodies that name renamed files. **Acceptance** No ticket ID in these files or names; gate parity and
  CI generation checks agree. **Dependencies** —. **Gate** Release tier (shared CI and build
  infrastructure).

- [ ] **QST8 — Remove ticket IDs from technical docs. Tier 2-fast, Track 2.**
  **Scope** `docs/technical/*.md` except this roadmap, `docs/index.md`, and comments in `.gitignore`
  and `conftest.py`. **Acceptance** No ticket ID outside the allowed files. **Dependencies** —.
  **Gate** Task tier (docs checks).

- [ ] **QST9 — Enforce ticket-ID placement across the tree. Tier 2-fast, Track 2.**
  **Scope** Sweep the files QST4–QST8 skipped. Add `roadmap_tool.py check-ids` and a test: tracked
  files outside this roadmap, `docs/others/*-audit.md`, `docs/planning/` and the tool and its test
  contain no `\b(SA|QST)\d+[a-z]?\b`. **Files** `scripts/roadmap_tool.py`,
  `scripts/test_roadmap_tool.py`, the skipped files. **Acceptance** The check is green and rejects an
  added ID. **Dependencies** QST4–QST8, SA397. **Gate** Task tier.

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA450 — Add an explicit source-lost override to the cross-database restore.**
- [x] **SA451 — Union the purge history of every retained report on restore.**
- [x] **SA453 — Keep a lock-release error from masking a completed restore.**
- [x] **SA456 — List the source-history env site under rule 37 and fix the probe trigger.**
- [x] **SA468 — Document lost-source recovery and post-purge backups.**
- [x] **SA469 — Prove which interrupted restore outcomes can be reconciled.**
- [x] **SA470 — Give operators a safe way to reconcile a replay marker.**
- [x] **SA473 — Let a successful retry supersede unresolved restore attempts, and gate every preserved table's migrations.**
- [x] **SA479 — Verify the restore lease when clearing the replay marker.**

#### Migration-bound audit work

- [ ] **SA505 — Centralize admission for existing apply and update journals. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI context, operation lock and update guard. **Scope and
  acceptance** Use one under-lock check with existing journal formats and immutable intent. Move
  apply and update consumers to it. A journal created after preflight blocks a sibling, and the
  owner can resume. **Decision** D2.
  **Audit** `apply-update-journal-recheck` `cli-update-journal-check-at-operation` `project-recovery-admission-procedural` D2. **Dependencies** —.
  **Status** In progress. The narrowed SA505 delta and the partial SA582 delivery are merged into
  `v90` at `4723c2df`; the round-5 fixes (F-025, F-028–F-030) remain unreviewed. Keep SA505 and
  SA582 open until one clean combined Adaptive-mini review; see SA582's handoff.

- [ ] **SA506 — Keep deploy on the settled project snapshot. Tier 2-full, Track 3.**
  Before migration. **Ownership** deployment_commands.py and CLI vintage adoption lock. **Scope and
  acceptance** Consume project admission before local adoption and remote effects. Bind deployment
  preflight to the admitted project snapshot and refuse a competing operation or changed input
  before dispatch. Exercise supported approval boundaries. **Decision** D2.
  **Audit** `apply-update-journal-recheck` `cli-update-journal-check-at-operation` `project-recovery-admission-procedural` D2. **Dependencies** SA505.

- [ ] **SA509 — Resolve effective Compose service and namespace once. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI Docker utilities and project manager. **Scope and acceptance**
  Use Compose with its effective flags, environment and project directory for lookup, port preflight
  and volume scope. Test override precedence and a renamed checkout. Verify cleanup ownership
  without deleting pre-existing volumes.
  **Audit** `stale-volume-uses-directory-not-compose-project`,`cli-compose-target-identity`,`compose-port-dotenv-ignored`. **Dependencies** —.

- [ ] **SA510 — Make desired config writes atomic. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI _config.py and plan writers. **Scope and acceptance** Stage
  desired YAML beside the destination through one owner. Preserve permissions and prior bytes on
  failure and reopen through the same parser.
  **Audit** T `desired-config-truncate-on-write-failure`. **Dependencies** —.

- [ ] **SA516 — Use the shared schema authority in native development. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI development_commands.py and native command examples. **Scope
  and acceptance** Route native migrate and cache bootstrap through the existing privileged-command
  contract with separate serving credentials. Cover failure and ordinary serving; align maintained
  examples.
  **Audit** T `cli-local-schema-migration-role`. **Dependencies** —.

- [ ] **SA511 — Make Docker checkpoints prove prerequisites and migration. Tier 2-full, Track 3.**
  Before migration. **Ownership** apply step registry, CLI Docker stages and resume checkpoints.
  **Scope and acceptance** Keep historical step IDs readable. Named infrastructure stages
  re-observe Compose identity and prove first-start volume ownership before attachment. The
  migration stage owns schema changes. On resume after a missing or failed checkpoint, inspect
  actual migration state and run pending work only after proving the same target. If target identity
  or migration state is uncertain, stop before advancing. Exercise restart before first start,
  before migration and after migration succeeds but before the checkpoint is saved. **Decision** D15.
  **Audit** `apply-step-ids-persisted-positional` `apply-resume-skips-fresh-volume-guard`,`cli-apply-docker-migration-phase` D15. **Dependencies** SA505, SA509, SA516.

- [ ] **SA512 — Use the applied module set when embedding is skipped. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI apply wiring stage and managed output writer. **Scope and
  acceptance** Resolve the effective set at the apply boundary, using persisted applied modules when
  embedding is skipped. Prove desired-only additions stay pending and existing wiring still
  regenerates.
  **Audit** `apply-no-modules-wires-desired-set` `apply-step-ids-persisted-positional`. **Dependencies** SA511.

- [ ] **SA513 — Preserve provenance and keep recovery files out of commits. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI embedding, state and checkpoint staging. **Scope and
  acceptance** Use the owned checkpoint path set and carry verified partial embed refs into state.
  Accept already tracked legacy journals without erasing user history, and refuse unverified refs.
  Exercise interrupted multi-module embeds and inspect the commit.
  **Audit** T `apply-commits-transient-recovery-ledger`,`apply-drops-partial-embed-provenance` `apply-step-ids-persisted-positional`.
  **Dependencies** SA512, SA510.

- [ ] **SA582 — Lock-continuous publication for fresh and late apply targets. Tier 2-full, Track 3.**
  Before migration. **Ownership** apply generation and publication boundary. **Scope and
  acceptance** Admit the actual destination under the shared lock before every publication; keep
  one ownership scope through Git initialization and the step runner; validate the desired snapshot
  under the lock before the staged move; preserve a competing owner's files and byte-identical
  recovery data on refusal; clean only apply-owned staging on cancellation. Public tests cover a
  late-arriving target, a fresh-target competing owner, an admission-time edit, and cancellation
  lock reacquisition. **Source** `wt-track3-generation` at `bd22f4ac` (its message says SA581;
  port from it, never base on it). **Dependencies** SA505; delivered and closed with it after one
  clean combined Adaptive-mini review. **Gate** Task tier.
  **Handoff** In progress; partial delivery merged into `v90` at `4723c2df`. Open findings:
  F-017 directory/symlink rollback records a replacement's identity.
  F-020 cancellation after a successful directory install can leave it untracked.
  F-021 force rollback deletes late files inside a moved tree.
  F-022 lock verification can accept a detached lock descriptor.
  F-023 the fresh lock can be unreachable between context clearing and local adoption.
  F-024 restoring a populated 0555 directory fails or loses mode.
  F-025 a completed move interrupted before recording leaves a staged tree and a restore collision.
  The next review base is `4723c2df..HEAD`; the next cycle writes one reproduction test per finding
  and fixes only the ones that fail.

#### Post-release audit work

- [ ] **SA475 — Add the backups contract step for the SA468 help text, and confirm the vintage gate sees it. Tier 2-full, Track 3.**
  After release. **Scope** The historical coherence item: add one `manual` step bound to
  `modules/backups/` with a
  non-optional content target for the `--source-lost` help literal changed in `5253f791`. Find out
  whether the vintage gate evaluated that commit: if it admits a module `src/` change with no step,
  fix the gate (`scripts/_vintage_module_runtime.py` / `_vintage_adoption.py`) with a rejecting
  control. **Files** `project_contract.yml`, the vintage gate scripts and their tests if the gate
  is at fault. **Acceptance** `make check-project-contract-vintage` passes on a range including
  `5253f791`, and fails on that range without the new step. **Dependencies** SA397. In SA476, first verify release admission does not depend on adding a new site action for the historical help literal. **Sizing** One
  step plus a bounded gate investigation.
  **Gate** Task tier with the vintage gate and its script tests.
  why → coherence `module-runtime-step-help-text`

- [ ] **SA482 — Delete the legacy lease branches and the retired purge journal. Tier 2-full, Track 3.**
  After release. **Scope** Make the non-PostgreSQL unit harness take the lease and delete the
  non-lease marker
  branches in `dr_engine/_restore.py`; remove the retired journal write API from the runtime facade
  and delete the journal modules. If any released version wrote the journal, keep only the one-shot
  importer's read path; otherwise retire the importer too. Add a guard that `PurgeHistoryTable` has
  at most 10 hooks and one code path per hook. **Files** `dr_engine/_restore.py`,
  `runtime/purge_records.py`, `runtime/__init__.py`, `_purge_authority_journal.py`,
  `_purge_authority_events.py`, `purge_records.py`, their tests. **Acceptance** 0 legacy-lease
  branches; the journal is absent from the facade; the restore and replay PostgreSQL suites pass
  unchanged. **Dependencies** SA475, SA397. **Sizing** Mostly deletion. **Gate** Task tier with the
  core DR and orgs PostgreSQL suites. why → arch `recovery-lifecycle-protocol-unowned`

- [ ] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**
  After release. **Scope** An orgs middleware returns 503 with a maintenance page while the replay marker is set
  (core stays module-neutral); the runbook says to restore from the CLI or a one-off job, not the web
  admin. **Files** an orgs middleware module, its registration, tests, the backups runbook. **Acceptance** Marker set → pages
  503 and health check reports it; marker cleared → serving resumes; no extra query when no restore
  ever ran beyond one cheap read. **Dependencies** SA482 and SA397. Prove the maintenance response against an already-running process. M5 uses traffic isolation under SA517. **Sizing** One middleware.
  **Gate** Task tier with the orgs PostgreSQL suite. why → arch `async-work-has-no-owner`

- [ ] **SA583 — Define the target-bound writer authority contract. Tier 2-full, Track 3.**
  After release. **Plan first** (this ticket is the planning cycle). **Ownership**
  `docs/planning/writer-authority-fencing.md` and SA491's **Plan** block. **Scope and acceptance**
  Read-only on product code. From the guarded restore boundary, `dr_engine/_lock.py` and the
  verified finalizer, write the writer authority contract: who holds authority, how a new attempt
  takes it, what a stale writer observes at commit, timeout and rollback. List every deployed path
  that must keep the current refusal. Then write SA491's **Plan** block: files, harness steps, the
  pause/disconnect proof and its stop conditions. If no contract can contain the commit boundary,
  say so and return to the risk stop rule. **Decision** D4. **Dependencies** SA482, SA397.
  **Gate** Review of the plan; no product gate.

- [ ] **SA491 — Prototype archive fencing on isolated PostgreSQL. Tier 2-full, Track 3.**
  After release. **Scope** Implement SA583's plan at the guarded restore boundary.
  Prototype the archive runner in scratch PostgreSQL. A session check around a separate process
  is insufficient; prove the stale writer cannot commit. Preserve current refusal and the
  verified finalizer on every deployed path. **Files** scratch restore runner and lease acceptance
  harness, `dr_engine/_lock.py` contract. **Acceptance** Pause or disconnect the owner and prove the
  old runner cannot write after a second attempt acquires authority. Document timeout, ownership
  and rollback evidence for SA584, SA518 and SA578. **Dependencies** SA583, SA397 and D4.
  **Sizing** Bounded proof for one effect. **Gate** Task tier and isolated PostgreSQL.
  why → arch `recovery-lifecycle-protocol-unowned` and tech `dr-advisory-lock-loss-unfenced`

- [ ] **SA507 — Give removal a durable recovery record. Tier 2-full, Track 3.**
  After release. **Ownership** remove_command.py and project operation admission. **Scope and
  acceptance** Record owned preimages and intended outputs before writes. Reuse existing rollback
  for verified owned bytes and expose interrupted removal to other mutators. Prove restart refusal
  on ambiguous edits and exact compensation in a scratch repo. No automatic restore of ambiguous
  files. **Decision** D2.
  **Audit** `remove-interrupt-skips-rollback` `project-recovery-admission-procedural` D2. **Dependencies** SA505, SA397.

- [ ] **SA508 — Recover update effects with durable ownership proof. Tier 2-full, Track 3.**
  After release. **Ownership** update journal, ownership checks and finalization. **Scope and
  acceptance** Record intended digests before tracked replacement and recognize exact owned pre- or
  post-images on resume. Test legacy journals, partial mutation and later user edits. Keep manual
  reconciliation for unknown evidence. **Decision** D2.
  **Audit** `update-resume-fail-closed-wedges` `project-recovery-admission-procedural` D2. **Dependencies** SA505, SA507, SA397.

- [ ] **SA514 — Use named apply descriptors for the remaining stages. Tier 2-full, Track 3.**
  After release. **Plan first:** the planning cycle lists each remaining positional stage, its
  effect and the postcondition a successor needs; non-contained effects become their own tickets
  there, before any code. **Ownership** core apply step registry and CLI non-Docker orchestration. **Scope
  and acceptance** Move remaining positional dispatch onto the registry and declare how successors
  recover each necessary postcondition.
  Replay every previously supported persisted next ID. **Decision** D2, D15. **Audit** `apply-step-ids-persisted-positional`. **Dependencies** SA507, SA508, SA513, SA397.

- [ ] **SA584 — Define migration and replay writer authority contracts. Tier 2-full, Track 3.**
  After release. **Plan first** (this ticket is the planning cycle). **Ownership**
  `docs/planning/writer-authority-fencing.md` and SA518's **Plan** block. **Scope and acceptance**
  Read-only on product code. Extend SA583's contract with SA491's evidence to a bounded candidate
  contract for forward migration and for replay, each with its commit boundary, authority transfer
  and interrupted-attempt recovery. Then write SA518's **Plan** block: harness, the three boundary
  proofs and stop conditions. An effect whose commit boundary cannot be contained is recorded and
  returned to the risk stop rule. **Decision** D4. **Dependencies** SA491, SA397.
  **Gate** Review of the plan; no product gate.

- [ ] **SA518 — Prove forward migration and replay use current operation authority. Tier 2-full, Track 3.**
  After release. **Ownership** scratch forward-migrate and replay harness, existing registrar
  contracts. **Scope and acceptance** Implement SA584's plan. Prove on isolated data that no stale
  writer can commit when authority is transferred. Exercise separate archive, migration and replay
  boundaries plus interrupted-attempt recovery evidence against SA584's contracts.
  Activation requires a separate risk decision. **Decision** D4.
  **Audit** `recovery-lifecycle-protocol-unowned` D4. **Dependencies** SA584, SA397.

- [ ] **SA558 — Normalize child failures and preserve their diagnostics. Tier 2-full, Track 3.**
  After release. **Ownership** CLI development wrappers, child runner and help. **Scope and
  acceptance** Return 1 for child failure in shell and manage and include the original code in
  redacted diagnostics. Reserve 2 for QuickScale usage errors and avoid printing already streamed
  output twice. Verify success, child status 2, usage status 2 and supported interactive interrupts.
  Document the exit-code change for automation. **Decision** D13.
  **Audit** `cli-development-child-exit-contract` `cli-container-failure-diagnostics`. **Dependencies** SA516, SA509, SA397.

- [ ] **SA559 — Document removal’s retained data behavior. Tier 2-fast, Track 3.**
  After release. **Ownership** CLI remove help and user manual. **Scope and acceptance** Describe
  the actual retained schema/data contract and verify current help, removed-app wiring and ordinary
  operators use the same words.
  **Audit** `cli-remove-keep-data-option-contract`. **Dependencies** SA507, SA397.

- [ ] **SA561 — Print the selected desired config in plan guidance. Tier 2-fast, Track 3.**
  After release. **Ownership** CLI plan guidance. **Scope and acceptance** Generate the follow-up
  invocation from the config selected by the caller and verify custom file and default.
  **Audit** T `plan-custom-config-next-command`. **Dependencies** SA510, SA397.

- [ ] **SA521 — Publish local media replacements atomically. Tier 2-full, Track 3.**
  After release. **Ownership** DR local media writer. **Scope and acceptance** Stage in the
  destination directory and replace only after verified complete copy. Test failed copy preserves
  the previous file and a complete transfer publishes exactly once.
  **Audit** `backup-local-media-copy-clobbers-destination`. **Dependencies** SA573, SA397.

- [ ] **SA522 — Separate artifact validation from restore ownership. Tier 2-full, Track 3.**
  After release. **Ownership** backups restore command and report/catalog status writer. **Scope and
  acceptance** Use a checked transition at the catalog owner. Keep validation and dry-run read-only
  for restore claims and refuse stale status writes. Prove a concurrent restore claim survives both
  operations.
  **Audit** T `backup-restore-dry-run-mutates-claim`,`backup-validation-overwrites-restore-claim`.
  **Dependencies** SA526, SA573, SA482, SA397.

- [ ] **SA519 — Use a single owned outcome for scheduled snapshot capture. Tier 2-full, Track 3.**
  After release. **Ownership** backups capture adapter and command outcome. **Scope and acceptance**
  Represent dump-only and full snapshot outcomes explicitly and propagate full-snapshot failure
  through the existing result. Prove the dump remains readable and the scheduler gets nonzero.
  **Audit** `backup-incomplete-capture-exits-success`. **Dependencies** SA522, SA573, SA397.

- [ ] **SA523 — Rehearse exclusive backup maintenance and interrupted cleanup. Tier 2-full, Track 3.**
  After release. **Ownership** existing lifecycle admission and scratch backup fixtures.
  **Scope and acceptance** Identify every prune, pin/unpin and restore-source entry point and the
  shared maintenance boundary that all participating processes can verify for the same
  backup catalog or store. Include a restore to another destination that uses the same source
  backup. Rehearse overlapping commands in separate processes and a failed remote deletion with
  fake storage. Prove the losing command makes no changes, a successful pin survives cleanup,
  and retry preserves the last recoverable copy. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA522, SA397.

- [ ] **SA524 — Enforce exclusive maintenance for prune, pins and restore sources. Tier 2-full, Track 3.**
  After release. **Ownership** shared lifecycle admission, DR prune, and backup catalog entry
  points. **Scope and acceptance** Apply SA523’s shared exclusive boundary to retention,
  pin/unpin and restore-source use. Recheck eligibility and existing pins while holding it; keep
  ownership until each operation has a known outcome. Refuse overlap and missing or ambiguous
  ownership. Use the existing failed-delete reconciliation path or stop while its result remains
  unproved. Verify all supported entry points, including scheduled retention, on a fixture catalog
  and fake storage. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA523, SA573, SA397.

- [ ] **SA525 — Publish verification reports without losing history. Tier 2-full, Track 3.**
  After release. **Ownership** DR report and sidecar writer. **Scope and acceptance** Serialize
  append at the shared writer and atomically publish the new report. Distinguish absent from
  unreadable evidence. Inject failure after staging and race two appends.
  **Audit** T `backup-verification-report-rewrite-truncates-sidecar`. **Dependencies** SA522, SA573,
  SA397.

- [ ] **SA578 — Integrate the proven writer fence for isolated maintenance. Tier 2-full, Track 3.**
  After release. **Ownership** maintenance executor adapter and lifecycle lease contract. **Scope
  and acceptance** Integrate the proved archive, migrate and replay writer contract behind one
  explicitly selected isolated maintenance path, with a real restore drill against disposable
  PostgreSQL. Show a late writer cannot commit after a new attempt is admitted and an authorized
  retry completes known purge replay. Unsupported or ambiguous paths retain the existing refusal.
  A supported upgrade can install the code; expanding production use requires D4 evidence and
  approval. If the integration cannot contain the commit boundary, keep it in the rehearsal and
  return to the risk stop rule. **Decision** D4.
  **Audit** `recovery-lifecycle-protocol-unowned` D4. **Dependencies** SA518, SA397.

### Track 4 — Restore path before migration, then embedded module behavior

#### Migration-bound audit work

- [x] **SA515 — Reject incompatible forward-restore targets before replacement.**

- [x] **SA517 — Prepare the exclusive maintenance restore path.**

- [ ] **SA526 — Refuse restore when catalog identities collide. Tier 2-full, Track 4.**
  Before migration. **Ownership** DR catalog import and restore preflight. **Scope and acceptance**
  Compare immutable capture identity before mutation and refuse ambiguous primary-key collisions.
  Exercise two distinct captures with the same numeric ID and a valid same-identity retry. Do not
  remap or overwrite production rows.
  **Audit** T `backup-restore-overwrites-catalog-pk-collision`. **Dependencies** —.
  **Anchor correction** Admin uploads carry a trusted artifact and therefore take the identity check;
  dry runs read the original or staged path, while executed restores use a private stable copy.
  **Blocked** The reader is not yet proved fail-closed for all required malformed COPY and TOC
  cases or through the collision drill. A scratch PostgreSQL 18 test read a real dump and refused a
  truncated dump whose TOC remained readable; that is partial evidence only. The experimental reader,
  restore guard and persistence edits were reverted; do not ship a target-only check.
  **Plan** The collision is in the archive, not the target: after `pg_restore`,
  `_recreate_restored_artifact` (backups `persistence.py`) selects `BackupArtifact` by `pk` alone
  and rewrites whatever row the dump carried there. A post-restore refusal is too late, because the
  data restore has already committed. So the decision moves into restore preflight and reads the
  archive itself. Immutable capture identity is `(filename, checksum_sha256)`.
  1. Archive reader in `dr_engine/primitives.py`: add
     `_archive_table_rows(local_path, schema, table, columns)`. It returns a tuple of row dicts,
     `()` when the archive has no `TABLE DATA` entry for the table, and `None` when the result is
     unknown. It reuses `_PG_RESTORE_BINARY` and the same OSError and return-code handling as
     `_archive_schema_object_names`.
     - The existing TOC parser drops `TABLE DATA` lines, so the reader needs its own exact match
       for `TABLE DATA public quickscale_backups_backupartifact <owner>` in `pg_restore --list`.
     - For the data, it runs
       `pg_restore --data-only --schema=public --table=<t> --file=- <archive>`, which needs no
       database connection.
     - The output must contain exactly one `COPY public.<t> (<cols>) FROM stdin;` block that ends
       with `\.`. The reader maps the required columns by their position in the header. Fields
       are tab-separated and `\N` is NULL. It unescapes COPY text: `\\`, `\t`, `\n`, `\r`, `\b`,
       `\f`, `\v`, octal `\ooo` and hex `\xhh`.
     - It returns `None` for a missing client, a nonzero exit, zero or several COPY blocks, a
       missing column, a wrong field count, a missing terminator, or a bad escape.
  2. Preflight in `dr_engine/_restore.py`: add `_require_archive_catalog_identity(archive_path,
     backup_format, current_engine, artifact)`.
     - Call it in `_run()` right after `_require_forward_restore_target_compatible`, using
       `execution_source.local_path`, the private stable copy. The bytes it checks are then the
       bytes that get restored, and the check runs before the `before_restore` replay marker and
       `pg_restore`, for both dry runs and executed restores.
     - It skips when `artifact` is `None`. That is the file-backed or uploaded path, which
       rewrites no catalog row. It also skips when the format is not `pg_dump_custom` or the
       engine family is not PostgreSQL.
     - It raises `BackupRestoreBlocked`, with no subject data in the message, in three cases:
       - an archive row has `artifact.pk` with a different identity. The message names the id and
         both filenames.
       - an archive row has `artifact.filename` under another `pk`. This is a unique-key clash,
         and the restore never remaps the row.
       - the reader returns `None` ("archive catalog unreadable").
     - An archive row with the same `pk` and the same identity is a same-capture retry and
       proceeds. No matching row also proceeds, and the restore inserts through the sequence as it
       does today.
  3. Backups `persistence.py`, as defense in depth: `_recreate_restored_artifact` updates an
     existing `pk` row only when its `(filename, checksum_sha256)` equals the artifact's.
     Otherwise it raises `BackupError` and never overwrites. Preflight makes this unreachable, and
     a unit test pins it.
  4. Tests:
     - Unit tests in `test_dr_engine_primitives.py` cover the COPY parser: escapes, NULL, column
       order, a missing block, several blocks, a missing terminator and a missing client.
     - Unit tests in a new `test_dr_engine_restore_catalog_identity.py` cover each preflight
       branch with the reader mocked, and assert that `pg_restore` and the replay marker never run
       on a refusal.
     - An `@pytest.mark.integration` reader test on real `pg_dump` archives uses
       `per_test_db`/`postgres_url`, following `test_dr_engine_forward_restore_target.py`.
     - An end-to-end drill in backups `tests/test_restore_drill.py`, modeled on
       `test_aborted_restore_leaves_the_target_database_unchanged`, uses two real captures with
       the same `BackupArtifact.id` and different identities. The restore refuses, and the
       target's `BackupArtifact` rows and a seeded note are byte-for-byte unchanged. A
       same-capture retry restores and leaves one row. A no-collision restore inserts a new row.
  Production files: `primitives.py`, `_restore.py` and backups `persistence.py`, within the slice
  limit. They do not overlap Track 3's SA505+SA582. If the archive reader
  cannot be proved fail-closed on a real dump, stop under the risk rule and do not ship a
  target-only check.

- [ ] **SA575 — Document and verify the account and organization restore policy. Tier 2-full, Track 4.**
  Before migration. **Ownership** M5 DR checklist, DR policy and scratch restore fixtures.
  **Scope and acceptance** Document that both sites restore account data from the selected backup
  without reapplying later account erasure and accept the available recovery point. Keep replay of
  verified organization purges. In scratch data, prove a post-backup account anonymization can
  revert while a known post-backup organization purge is still replayed. Keep subject identifiers
  out of operator logs. **Decisions** D4, D10.
  **Audit** `recovery-lifecycle-protocol-unowned`. **Dependencies** SA526.

- [ ] **SA520 — Report a failed selected DR surface at the command boundary. Tier 2-full, Track 4.**
  Before migration. **Ownership** CLI DR executor and receipt adapter. **Scope and acceptance** Have
  both output modes persist the same aggregated outcome and return failure on any selected-surface
  failure, including receipt failure. Successful and intentional skips retain their documented
  status. Durable unattended resume remains a watch.
  **Audit** `cli-dr-execute-failure-exit`. **Dependencies** —.

- [ ] **SA499 — Make website-migration verification own its Compose project. Tier 2-full, Track 4.**
  Before migration. **Ownership** website_migration/verification_environment.py and
  execution_verification.py. **Scope and acceptance** Use the effective identity contract with an
  explicitly isolated verification project. Prove cleanup only affects resources created by the same
  run and preserves a same-basename checkout. Refuse ambiguous cleanup.
  **Audit** `website-migration-compose-project-collision`. **Dependencies** SA509.

- [ ] **SA500 — Promote migration recipients without losing the prior one. Tier 2-full, Track 4.**
  Before migration. **Ownership** website_migration/regeneration.py and execution.py. **Scope and
  acceptance** Stage beside the destination, retain the old directory until promotion is committed
  and preserve it on a failed final move. Exercise interruption and refusal on ambiguous ownership.
  **Audit** T `website-iterate-replace-gap`. **Dependencies** SA499.

#### Post-release audit work

- [ ] **SA556 — Document the Forms admin challenge consistently. Tier 2-fast, Track 4.**
  After release. **Ownership** Forms README and access contract checks. **Scope and acceptance**
  Derive the documented status from the supported unauthenticated admin behavior and keep API policy
  distinct.
  **Audit** `forms-admin-anonymous-status-documentation`. **Dependencies** SA397.

- [ ] **SA530 — Validate Forms answers through the scalar field contract. Tier 2-full, Track 4.**
  After release. **Ownership** Forms field schema and HTML/JSON submission normalization. **Scope
  and acceptance** Make choice controls exclusive and reject multiple values, invalid typed values
  and internal-name collisions at their owner. Preserve boolean and legacy string payload shape.
  Exercise valid values through both entry points.
  **Audit** T
  `forms-option-checkbox-single-value`,`forms-reserved-honeypot-collides-with-field`,`forms-submit-typed-field-validation`. **Dependencies** SA397, SA573.

- [ ] **SA531 — Render Forms field feedback and required state through the kit. Tier 2-full, Track 4.**
  After release. **Ownership** Forms field template and kit control attributes. **Scope and
  acceptance** Share the help, error and required attributes with kit rendering. Exercise all
  configurable controls with keyboard, grouping and browser/server validation.
  **Audit** T `forms-configurable-fields-accessible-feedback` `forms-required-control-semantics` arch `kit-form-markup-two-sources`. **Dependencies** SA530, SA397.

- [ ] **SA532 — Bound Forms retention work by batch. Tier 2-fast, Track 4.**
  After release. **Ownership** Forms retention command helper. **Scope and acceptance** Use an owned
  scoped predicate and bounded batches with a read-only preview. Test backlog size, cutoff
  boundaries and unchanged protected records.
  **Audit** T `forms-retention-unbounded-pk-materialization`. **Dependencies** SA530, SA573, SA397.

- [ ] **SA533 — Preserve analytics request policy in Forms adapters. Tier 2-full, Track 4.**
  After release. **Ownership** Forms request adapter and analytics policy context. **Scope and
  acceptance** Preserve only policy inputs the analytics owner requires. Test excluded and eligible
  actors on both request paths while retaining public endpoint permission semantics.
  **Audit** T `analytics-request-policy-conformance`. **Dependencies** SA530, SA397.

- [ ] **SA534 — Validate CRM nested notes before merging parent context. Tier 2-full, Track 4.**
  After release. **Ownership** CRM nested note actions and existing serializer boundary. **Scope and
  acceptance** Check both parsed bodies are objects before applying authoritative parent context.
  Reuse the normal validation response and verify authoritative parent and tenant scope are
  preserved.
  **Audit** T `api-nested-note-object-validation`. **Dependencies** SA397, SA573.

- [ ] **SA535 — Classify the public Billing pricing page through the kit. Tier 2-full, Track 4.**
  After release. **Ownership** Billing pricing view and kit metadata contract. **Scope and
  acceptance** Supply canonical metadata to public pricing and prove the pageload and
  missing-context checks.
  **Audit** T `public-page-seo-head`. **Dependencies** SA501, SA573, SA397.

- [ ] **SA537 — Wire the Stripe portal and confirmed cancellation in Billing. Tier 2-full, Track 4.**
  After release. **Ownership** Billing templates and action views. **Scope and acceptance** Connect
  the portal control to the existing organization-scoped portal endpoint and the cancellation
  control to the existing cancellation flow with confirmation. Reuse permission, POST and CSRF
  behavior. Test both actions as a subscribed owner, denied roles and the unsubscribed view.
  **Decision** D9.
  **Audit** T `billing-dashboard-subscription-actions`. **Dependencies** SA535, SA397, SA573.

- [ ] **SA538 — Preserve Billing provider failure classification. Tier 2-fast, Track 4.**
  After release. **Ownership** Billing webhook ingress. **Scope and acceptance** Reuse the adapter
  error boundary. Test invalid input, transient provider failure and valid retry without changing
  signature handling or event idempotence.
  **Audit** T `billing-webhook-retry-error-class`. **Dependencies** SA537, SA397.

- [ ] **SA539 — Protect media writes when a Blog insert fails. Tier 2-full, Track 4.**
  After release. **Ownership** Blog upload service and storage allocation boundary. **Scope and
  acceptance** Use the generated object identity and compensate only a definitely failed insertion.
  Prove concurrent or pre-existing objects survive and retry remains safe.
  **Audit** T `blog-upload-orphan-on-row-save`. **Dependencies** SA397, SA573.

- [ ] **SA540 — Bind Social cache fill to publication generation. Tier 2-full, Track 4.**
  After release. **Ownership** Social service cache and model invalidation boundary. **Scope and
  acceptance** Capture the cache generation before querying and reject an older generation after
  withdrawal. Exercise controlled concurrent fill and publication without changing authorization.
  **Audit** T `social-cache-stale-refill-after-unpublish`. **Dependencies** SA397, SA573.

- [ ] **SA541 — Prove disabled provider projections on a configured profile. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications fixture and off-switch profile controls. **Scope and
  acceptance** Add a non-default valid profile and establish which setting keys and runtime delivery
  behavior belong to the switch contract before changing the provider adapter. **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA397, SA573.

- [ ] **SA554 — Keep enhanced Blog taxonomy navigation and its metadata in sync. Tier 2-full, Track 4.**
  After release. **Ownership** Blog taxonomy routes and links. **Scope and acceptance** Use full
  navigation where current partial swaps cannot update the complete head through the shared
  contract. Prove JS-on, JS-off and history loads agree with direct load.
  **Audit** T `blog-taxonomy-navigation-head`. **Dependencies** SA539, SA551, SA397.

- [ ] **SA564 — Check post-redirect-get at its shared behavior boundary. Tier 2-full, Track 4.**
  After release. **Ownership** module convention tests and successful HTML POST cases. **Scope and
  acceptance** Discover eligible HTML POST successes, accept redirects, reject rendering directly
  after success and retain deliberate error responses.
  **Audit** `post-redirect-get`. **Dependencies** SA531, SA397, SA581.

- [ ] **SA567 — Classify Social public pages in both runtime modes. Tier 2-full, Track 4.**
  After release. **Ownership** Social active and inactive public views. **Scope and acceptance** Use
  the shared metadata contract for preview and runtime public surfaces. Compare active and inactive
  views against direct serving.
  **Audit** T `public-page-seo-head`. **Dependencies** SA501, SA397, SA573.

- [ ] **SA569 — Retain provider configuration through module disable. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications adapter and enabled-state profile controls. **Scope and
  acceptance** Preserve configured provider settings when the module is disabled. Verify the
  live-provider configuration survives the switch and prove the disabled module refuses sending.
  **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA541, SA397.

- [ ] **SA557 — Apply direct typed snapshot reads where rule 42 governs. Tier 2-full, Track 4.**
  After release. **Ownership** owned module snapshot producers and rule 42 scanner. **Scope and
  acceptance** Verify typed accessors already guarantee values before removing redundant casts. Test
  annotated reads, invalid inputs and a rejecting wrapped-read control.
  **Audit** `module-snapshot-scalar-coercion`. **Dependencies** SA569, SA397, SA581.

- [ ] **SA574 — Verify a backend’s zero-send result is a delivery failure. Tier 2-fast, Track 4.**
  After release. **Ownership** Notifications Django delivery adapter and dispatch tests. **Scope and
  acceptance** Propagate failure through the existing state owner. Test zero, positive without a
  provider identifier and disabled service.
  **Audit** T `notifications-zero-send-marked-sent`. **Dependencies** SA569, SA397.

- [ ] **SA576 — Apply Forms public metadata through the packaged hook. Tier 2-full, Track 4.**
  After release. **Ownership** Forms public page view. **Scope and acceptance** Reuse the starter
  metadata contract and prove canonical and missing-context behavior on declared public routes.
  **Audit** T `public-page-seo-head`. **Dependencies** SA397, SA501, SA573.

## Out of scope for this release

<a id="out-of-scope"></a>
<a id="deferred-property-portal"></a>

The property portal chain resumes on top of the deployed `bap-web` when that project resumes; re-add
it to the scheduling table then. Before it starts, settle the extension surface under the
[extension contract](module-extension.md): no public API in `listings` and no generic property behavior
in generated projects.

| Task | Scope | Depends on |
|---|---|---|
| SA153 (j) | **Track 1.** Close search → detail → inquiry gaps on `buenosairesproperties.com` over a project-owned JSON read API; test organization isolation under the restricted role and extension declarations, with module data through managed hooks (Tier 2-full). Acceptance: served documents, sitemap/robots, journey with isolation, `manage.py check`. | bap-web resumption |
| SA153 (f) | **Track 1.** Deploy and re-prove the journey on the live site with operator approval and a tested deploy-revert path (Tier 2-full). | SA153 (j) |
| SA154 | **Track 1.** Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 |
| Template eject | **Track 1.** `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | **Track 1.** [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), story ID. DRF stays and theme switching is refused permanently (2026-11-11); scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
| SA445 | **Track 3.** Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released; earlier on a second media provider |
| SA446 | **Track 3.** Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35; all three connection names, coherence 2026-11-18); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released; earlier on the N5 backups rename |
| SA447 | **Track 1.** Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B): dual-read or migrate existing lock, journal and record state, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
| SA457 | **Track 3.** Coherence `core-module-name-references` remainder: orgs declares its tombstone lookup through the purge-history registrar (`register_purge_history_table`); `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception (Tier 2-full). | v0.90 released; earlier on a second purge consumer |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked). Unchanged: product packages, the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`.

| Slice | Scope and files | Depends on | Tier | Rollback and checks |
|---|---|---|---|---|
| N2 | **Track 2.** `orgs` + `auth` packages: `pyproject.toml`, `src/qs_orgs/` + `src/qs_auth/`, 8 importing modules (58 files), 6 frozen migration imports, manifest copies, `runtime/seam.py`, `manifest/entry_point.py`, `module_wiring.py`, `migration_hashes.py`. | MIG | 2-full | Revert; `check-module-core-imports`, `check-core-compat`, orgs/auth integration. |
| N3 | **Track 2.** `orgs` + `auth` labels: tables, constraints, `django_migrations`, content types, permissions, tenancy refs, `AUTH_USER_MODEL`, user table, template/static/tag/command surfaces, namespaces, manifests, label-derived keys, 6 frozen `dependencies`; RLS policy names stay. | N2, MIG | 2-full | Pre-release backup restore (no live downgrade); migration topology, RLS conformance, orgs/auth integration; downstream table counts and catalog parity. |
| N4 | **Track 2.** `analytics` + `storage`: package, label, tag library, command, `app_name`, templates, settings, keys; no migrations or RLS. | N3 | 2-full | Revert; both module integration suites, conventions; downstream table counts. |
| N5 | **Track 2.** `notifications` + `backups`: package, label, tables, constraints, `django_migrations`, content types, permissions, commands, templates, manifests, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, conventions; downstream table counts and catalog parity. |
| N6 | **Track 2.** `blog` + `listings`: package, label, constraints, 4 migrations, RLS targets, `django_migrations`, content types, permissions, templates/static, namespaces, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, `pg_policies` 22/44 parity, downstream parity. |
| N7 | **Track 2.** `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance, downstream parity. |
| N8 | **Track 2.** `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, downstream parity. |
| N11 | **Track 1.** Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin. | — | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
| N12 | **Track 1.** Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make ci-e2e`. |
| N13 | **Track 3.** Backup archives: restore maps or refuses pre-rename table names. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | **Track 1.** Downstream bap-web/experto-ai-web: env rename, leftover-variable refusal, schema/table migration, backup and restore, republish/reseal, operator-gated. | N2–N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make release-gate`. |

No slice migrates or deletes durable records except the accepted naming table renames on the two sites
([naming-conventions.md](../planning/naming-conventions.md)), each with a backup rollback and parity check.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457); SA478 rides with SA446 or N5. Rule 37's string-form detector keeps the exception list from growing silently. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. SA575 verifies the accepted backup behavior. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Generated-project merge updater (arch `upgrade-path-manual-ledger`) | 1 | A third generated project, or more than 20 manual contract steps in one release after SA488. A `copier update`-style three-way merge for user-owned files that could also replace the `website_migration` port tool. |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (SA579). The `http-api-shape` coverage watch stays. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the isolated fencing proofs land (SA491/SA518/SA578). Until then the M5 runbook keeps deployment blocked and escalates. |

**Additional activation watches.** Promote automated restore fencing only with successful SA491,
SA518 and SA578 drills and separate production approval. D5 selects exclusive maintenance.
Revisit concurrent retention only if a concrete operational need arises after SA523–SA524.
Keep unattended multi-surface DR
retry out of scope until a supported retry, a new destination or observed partial progress calls
for target-bound receipts. Existing scoped commands still report their actual outcome under SA520.

- Six pre-existing files remain below the 80% per-file coverage floor on `v90` (`quickscale_cli/commands/_generation_files.py`, `quickscale_cli/commands/_module_update_ownership.py`, `quickscale_core/_purge_authority_registration.py`, `quickscale_core/_purge_authority_types.py`, `quickscale_core/_recorded_purge_registry.py`, `quickscale_core/purge_authority.py`), so the required coverage stage stays red until their owning Track 3 deliveries (`SA505`+`SA582`, `SA411`, `SA444b`, `SA470`, `SA479`) add the missing tests; `make ci` cannot pass before then. (found in SA502)
- `make check`'s module-conventions live-tree control remains red on `v90`: SA485's generated `OPERATIONS.md.j2`, `README.md.j2` and `start.sh.j2` name `QS_BACKUPS_DB_URL` and `QS_BACKUPS_SOURCE_DB_URL` (rules 30 and 37), reproduced on the clean base; repair it in the owning Track 1 delivery. (found in SA502)

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 above.

**Coverage limits.** Units not `complete`: arch `operability-cost-and-capacity`,
`frontend-interaction-a11y` (sampled); tech III, V, VII, X (sampled); coherence modules
B C D G M O R S(pending) T V, cli D E J K O R T, django-commands J, http E F H I K S T V, ui A M O P
Q R, generated L O R U, deployment B, validation M N, release U, adoption R. Continuation run: none
scheduled; SA476 covers the changed migration seams and SA580 `packages/U` on the actual candidate.
Hosted behavior and both site configurations need same-basis evidence.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run python scripts/roadmap_tool.py check` and
`poetry run python scripts/roadmap_tool.py sync --check`; the controls run as
`poetry run pytest scripts/test_roadmap_tool.py -q -o addopts= --no-cov`.
Roadmap tool: `ready [--json]` reports track readiness; `claim <track> <ticket>` and `release <track>`
own track claims; `check-audits` checks audit and roadmap finding links; `sync` writes the board.
