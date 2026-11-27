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
  the session writes a **Plan** block into the ticket (files, steps, tests and stop conditions),
  then stops for review. The second implements from that plan. A choice that belongs to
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
  messages and branch names. Tool self-tests may carry explicit detection examples. Preserve immutable
  contract IDs and their identity-bearing references, including fixtures that exercise those IDs.
  Other code, test data and shipped prose use behavior names or a version/date. The sweep checks
  uppercase, lowercase and IDs inside names with underscore or hyphen separators. List any identity exception by exact
  location and value, with its compatibility reason.
- **Threat model.** A task whose code must survive interruption or concurrent use states one
  **Threat model** line in its scope: interruption at any step then a re-run, the other actors in
  scope (or none) and what is out of scope. Name every actor the ticket's acceptance or closure
  criteria already require. Adaptive-mini's review treats a scenario whose actor neither the ticket
  nor the repository's callers, configuration or supported platforms name as a known limit to
  document, not a blocker. Without the line, the task runs **Plan first**.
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

The schedule reflects the confirmed audit decisions. Required **Before migration** work joins
at SA448. Required **Before publication** work can run independently of the site ports and joins
at SA397. **After release** work targets `v91` and can merge before SA397 only under the early
lane rule. An `Optional` row remains open without gating v0.90.

**Early post-release lane (`v91`).** An After release task with all prerequisites satisfied and no
dependency on SA397 can be delivered before publication. It merges into the `v91`
integration branch, never into `v90`, so the release candidate and SA448's verification stay
unchanged. Branch `v91` from `v90` when the first early task is ready to merge. Merge `v90` into
`v91` after every `v90` merge, including SA448/SA395/SA396 fixes, and resolve conflicts there.
After SA397 closes publication and merges the release into `main`, merge `main` into `v91`.
Keep `v91` as the next release's integration branch. A task with an SA397 prerequisite waits
for publication closeout. Track 1 takes early work only while SA579 cannot start; from
SA579 to SA397 it runs the migration chain only.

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
| SA511b | Verify Docker retry and separate startup from migrations | 3 | — | Required |
| SA512 | Use the applied module set when embedding is skipped | 3 | SA511b | Required |
| SA513 | Preserve provenance and keep recovery files out of commits | 3 | SA512 | Required |
| SA579 | Check both migration shapes at the update boundary | 1 | SA513 | Required |
| SA585 | Settle placement of deferred protections the migration needs | 1 | SA579 | Required |
| SA476 | Verify the migration-bound audit fixes | 1 | SA585 | Required |
| SA477 | Place remaining verification findings by delivery path | 1 | SA476 | Required |
| SA448 | M5 quality check and fix iteration | 1 | SA477 | Required |
| SA395 | Migrate experto-ai-web | 1 | SA448 | Required |
| SA396 | Migrate bap-web | 1 | SA395 | Required |
| SA397 | Release v0.90 | 1 | SA396 | Required |
| SA482 | Retire duplicate lifecycle write paths | 3 | SA476 | Optional |
| SA489 | Gate live serving on unfinished restore evidence | 3 | SA482, SA397 | Optional |
| SA490 | Retire redundant gate literals and expired tooling | 2 | QST7 | Optional |
| SA583 | Define the target-bound writer authority contract | 3 | SA482 | Optional |
| SA491 | Prototype archive fencing on isolated PostgreSQL | 3 | SA583, SA397 | Optional |
| SA503 | Derive workspace lint, typing and environment checks from the roster | 2 | SA490 | Optional |
| SA504 | Route scoped module tests through the owned database profile | 2 | SA503 | Optional |
| SA507 | Give removal a durable recovery record | 3 | — | Optional |
| SA508 | Recover update effects with durable ownership proof | 3 | SA507 | Optional |
| SA586 | Harden publication rollback against concurrent replacement | 4 | — | Optional |
| SA514 | Use named apply descriptors for the remaining stages | 3 | SA507, SA508, SA513, SA397 | Optional |
| SA584 | Define migration and replay writer authority contracts | 3 | SA491, SA397 | Optional |
| SA518 | Prove forward migration and replay use current operation authority | 3 | SA584, SA397 | Optional |
| SA558 | Normalize child failures and preserve their diagnostics | 4 | SA511b | Optional |
| SA559 | Document removal’s retained data behavior | 3 | SA507 | Optional |
| SA573 | Re-verify post-release update delivery on migrated vintages | 1 | SA397 | Optional |
| SA488 | Retire active checks older than the migrated v0.90 baseline | 1 | SA573, SA397 | Optional |
| SA521 | Publish local media replacements atomically | 3 | SA573, SA397 | Optional |
| SA522 | Separate artifact validation from restore ownership | 3 | SA573, SA482, SA397 | Optional |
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
| SA535 | Classify the public Billing pricing page through the kit | 4 | SA573, SA397 | Optional |
| SA537 | Wire the Stripe portal and confirmed cancellation in Billing | 4 | SA535, SA397, SA573 | Optional |
| SA538 | Preserve Billing provider failure classification | 4 | SA537, SA397 | Optional |
| SA539 | Protect media writes when a Blog insert fails | 4 | SA397, SA573 | Optional |
| SA540 | Bind Social cache fill to publication generation | 4 | SA397, SA573 | Optional |
| SA541 | Prove disabled provider projections on a configured profile | 4 | SA397, SA573 | Optional |
| SA551 | Cache full-page and fragment responses by their actual variants | 1 | SA573, SA397 | Optional |
| SA552 | Use a bounded report decoder and dependable throttle | 1 | SA573, SA397 | Optional |
| SA553 | Bound discarded browser report work | 1 | SA552, SA397 | Optional |
| SA554 | Keep enhanced Blog taxonomy navigation and its metadata in sync | 4 | SA539, SA551, SA397 | Optional |
| SA555 | Use the kit controls for VIEW-AS | 2 | SA397, SA573 | Optional |
| SA564 | Check post-redirect-get at its shared behavior boundary | 4 | SA531, SA397, SA581 | Optional |
| SA567 | Classify Social public pages in both runtime modes | 4 | SA397, SA573 | Optional |
| SA568 | Give account paths one effective owner | 2 | SA573, SA397 | Optional |
| SA527 | Scope profile saves to user-editable fields | 2 | SA573, SA568, SA397 | Optional |
| SA536 | Exclude anonymous Auth utility pages from search indexing | 2 | SA568, SA397 | Optional |
| SA569 | Retain provider configuration through module disable | 4 | SA541, SA397 | Optional |
| SA557 | Apply direct typed snapshot reads where rule 42 governs | 4 | SA569, SA397, SA581 | Optional |
| SA570 | Replace stale adoption witnesses without rewriting history | 1 | SA488, SA397 | Optional |
| SA571 | Validate adopted package proof against the effective pin | 1 | SA570, SA397 | Optional |
| SA574 | Verify a backend’s zero-send result is a delivery failure | 4 | SA569, SA397 | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 4 | SA397, SA573 | Optional |
| SA578 | Integrate the proven writer fence for isolated maintenance | 3 | SA518, SA397 | Optional |
| SA581 | Retire the closed SA267 split-parity controls | 2 | SA490 | Optional |
| QST7 | Remove ticket IDs from scripts, Make, CI and gate data | 2 | SA397 | Optional |
| QST9 | Enforce ticket-ID placement across the tree | 2 | QST7, SA397 | Optional |

A dash means the task consumes no other open task. Table order adds no edges. Track N uses
`../quickscale-wt-trackN`. Integrate migration and publication work into `v90` and post-release
work into `v91`. The readiness tool reports the written queue head and its open dependencies.
If an idle track's head is blocked, move an eligible task to the queue head and sync the board
before starting it. Use an earlier eligible phase first. When an earlier phase has only blocked
work, temporarily move its blocked entries behind the selected task in the board while keeping
their delivery phase in their task bodies. Check the task's integration branch and release
eligibility before starting. Leave an in-progress track and its queue head in place. Validate
publication work against a stable fixture revision while migration work changes product files. Prepare
separate databases, Compose projects, ports and build output paths. Shared validation runs after
a join and reads the merged files.

### Track board

| Track | Before migration | Before publication | After release |
|---|---|---|---|
| 1 | SA579 → SA585 → SA476 → SA477 → SA448 → SA395 → SA396 | SA397 | SA573 → SA488 → SA551 → SA552 → SA553 → SA570 → SA571 |
| 2 | — | — | QST7 → SA490 → SA503 → SA504 → SA581 → QST9 → SA528 → SA529 → SA555 → SA568 → SA527 → SA536 |
| 3 | SA511b → SA512 → SA513 | — | SA507 → SA508 → SA559 → SA482 → SA583 → SA489 → SA491 → SA514 → SA584 → SA518 → SA521 → SA522 → SA519 → SA523 → SA524 → SA525 → SA578 |
| 4 | — | — | SA586 → SA558 → SA530 → SA531 → SA532 → SA533 → SA534 → SA535 → SA537 → SA538 → SA539 → SA540 → SA541 → SA554 → SA564 → SA567 → SA569 → SA557 → SA574 → SA576 |

```text
         Before migration                Before publication     After release
Track 1: SA579 → SA585 … SA396 ► SA397 ► SA573 → SA488 … SA571
Track 2: — ► — ► QST7 → SA490 … SA536
Track 3: SA511b → SA512 … SA513 ► — ► SA507 → SA508 … SA578
Track 4: — ► — ► SA586 → SA558 … SA576
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA579 | in progress in `quickscale-wt-track1` (55 commits ahead) | after SA513 lands | task tier on the integrated candidate | into `v90` after review, serialized queue | SA513 |
| 2 | QST7 | in progress in `quickscale-wt-track2` (62 commits ahead) | yes | release tier | after review, serialized queue into `v91` | SA397 |
| 3 | SA511b | in progress in `quickscale-wt-track3` (43 commits ahead) | yes: resume note `45eedc23c` | CLI and Core task tiers; isolated Docker/DB drill | after a clean review of `f37192ff4..HEAD`, serialized queue | — |
| 4 | SA586 | in progress in `quickscale-wt-track4` (73 commits ahead) | yes: resume note `dbbdaead1` | CLI task tier; roadmap checks | after a clean review of `291544a01..HEAD`, serialized queue into `v91` | — |

SA579 waits for Track 3's remaining slots through SA513. From SA579 to SA397 only Track 1 has
release work; Tracks 3–4 run the early post-release lane (Track 3 from SA507, Track 4 from SA586;
SA558 waits for SA511b because both change `development_commands.py`), and Track 2 waits for SA397.
SA564 and SA557 wait for SA581 because all three change the module-convention tests. SA579 assembles
the migration inputs, then SA476–SA448 verify the integrated candidate. Site migrations stay serial.

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. SA491, SA518 and SA578 prove and integrate the archive, schema and replay fence. |
| `upgrade-path-manual-ledger` · Generated-project upgrades | Expire obsolete active predicates in SA488 and SA570 without altering historical IDs. SA579/SA573 verify which downstream files receive the behavior. |
| `privilege-mode-multi-decider` · Privileged database roles | Only the per-site serving recheck remains, as a watch under Deferred and monitored. |
| `apply-step-ids-persisted-positional` · Apply checkpoint contract | SA511b delivers the live-target retry and migration-stage schema ownership. SA512/SA513 protect the effective module set and provenance. SA514 moves the remaining stage consumers onto the same contract. |
| `project-recovery-admission-procedural` · Project recovery admission | SA507 and SA508 add command-specific recovery evidence to the project lock owner. |
| `independently-rebuilt-release-candidates` · Release artifacts | SA397's closeout check re-attests the released bytes on the tag. |

The `restore-source-evidence-unbound` watch stays under Deferred and monitored. A named adjacent
finding can share the same task when it has the same owner and proof. SA478 keeps the three rule
37 exception retirements. Coherence `module-runtime-step-help-text` stays exempt: it predates the runtime-adoption rule.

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
remain verification scope with SA476 as applicable.

### Ownership and merge coordination

- Track 1 owns generated templates, runtime launch and vintage contracts, kit internals, migration
  tooling, the runtime credential boundary and milestone/roadmap closeout. Track 2 owns orgs and auth
  module behavior, conventions and release/CI proof. Track 3 owns project operation admission, CLI
  apply and deploy workflow, and DR internals after release. Track 4 owns Forms, CRM, Billing, Blog,
  Social and Notifications module behavior. Track 2 also takes SA490 (gate registry); Track 4 takes SA558
  (development wrappers) and SA586 (publication rollback races).
- Before concurrent dispatch, record concrete repo-relative write paths in the task or its Plan,
  including tests, templates, generated inputs, and shared configuration. Treat unproven overlap
  as discovery work until both owners can establish disjoint scopes or add a dependency.
- Cross-track files follow explicit edges. SA579 consumes the delivered island-output ownership
  inventory and the merged migration verification and promotion work.
- Queue one active delivery per track and serialize shared policy docs, CHANGELOG, audit reports,
  gate files and `project_contract.yml` appends during merge. If a task discovers a shared production
  file or reads a file another task is changing, add a dependency before running them concurrently.
  Run shared checks against the joined revision. See the
  [execution policy](validation_policy.md#candidate-review-and-integration).

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively. Merge the task's integration branch (`v90`, or
`v91` for an early post-release task) into the track checkout and resolve there. Recheck prerequisites and write ownership, run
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

- [ ] **SA476 — Verify the migration-bound audit fixes. Tier 2-full, Track 1.**
  Before migration. **Scope** Check current audit IDs and changed seams on the integrated migration candidate.
  Cover generated ownership and launchers, operation admission and apply recovery, and restore
  reconciliation. Run `quickscale_modules/orgs/tests/test_restore_reconciliation.py` or its current owning
  suite and the core DR restore tests against the merged candidate. Record the exact commands
  and candidate revision. Cover settled deployment admission (SA506), native schema authority
  (SA516), and the Docker apply recovery and provenance chain (SA511–SA513). Confirm the
  historical backups help edit is exempt at the rule activation boundary. Document each
  remaining source-only claim with its evidence and limits. **Files** audit
  evidence, `quickscale_modules/orgs/tests/test_restore_reconciliation.py` and other owning suites. **Acceptance** A bounded evidence record per changed seam
  cites the actual revision and command outcomes. **Dependencies** SA585. **Gate** Task tier per
  affected domain. **Sizing** Evidence across known seams, with website and artifact tests owned
  by their implementation tasks.

- [ ] **SA477 — Place remaining verification findings by delivery path. Tier 2-full, Track 1.**
  Before migration. **Scope** Reconcile the SA476 findings to the schedule and identify any newly required
  generated-file or one-time migration work before SA448. Apply the update cutoff to all other
  findings. Reproduce the recorded red gates in Deferred and monitored against the candidate.
  Give every reproduced migration or release blocker its own required task with an owner,
  reproducer and green acceptance, and add its edge to SA448. Mark historical failures with
  current passing evidence as cleared. **Files** this roadmap and linked evidence. **Acceptance** Every newly open finding
  has a bounded task or evidence trigger and any new migration dependency is explicit.
  **Dependencies** SA476. **Gate** Roadmap consistency.

#### Migration-bound audit work

- [ ] **SA579 — Check both migration shapes at the update boundary. Tier 2-full, Track 1.**
  Before migration. **Ownership** migration fixtures and M5 intake checklist. **Scope and
  acceptance** Start from QST10's per-site records and render a representative generated fixture
  for each shape from the integrated candidate. Confirm the records still hold against the merged
  SA500, SA506 and SA513 behavior and rehearse the affected ownership boundary on the fixture.
  Where a one-time workflow needs a deferred protection, record the hazard, the slice and the
  workflows that avoid it for SA585; do not choose the placement here. Hand SA395 and SA396 the
  inventory and required site-owned edits. The site ports run in those tickets. **Decision** D1.
  **Audit** D1 `upgrade-path-manual-ledger`. **Dependencies** SA513.
  **Handoff** For each fixture record donor revision and supported migration route, initial
  distribution pins, module set, launcher/override ownership, candidate SHA, and the command and
  result for Compose isolation, publication recovery, deploy admission and interrupted apply.
  List required manual edits and the operator evidence still needed per site. Use the
  [authoritative migration path](migration_upgrade_path.md) and [source support window](../planning/beta-site-migration.md#supported-source-versions).

- [ ] **SA585 — Settle placement of deferred protections the migration needs. Tier 2-fast, Track 1.**
  Before migration. **Decision ticket.** **Ownership** this roadmap's schedule and Decisions locked.
  **Scope and acceptance** For each hazard SA579 recorded, put the options to the user in plain
  terms: move the deferred slice before migration, or use a supported workflow that avoids the
  hazard. Record each choice under Decisions locked and update the schedule, board and SA395/SA396
  hand-off to match. With no recorded hazard, close with that statement. No product change.
  **Dependencies** SA579. **Gate** `scripts/roadmap_tool.py check` and its tests.
  An unanswered hazard holds SA476. Track 1 records the user’s decision and updates the affected schedule rows and handoffs.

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
  **Dependencies** SA573, SA397. **Gate** Task tier and the vintage gate.
  why → arch `upgrade-path-manual-ledger`
  Record the exact baseline and the active predicates being retired, with the evidence owner
  for each. Keep the separate website-migration donor window under its existing policy.

- [ ] **SA573 — Re-verify post-release update delivery on migrated vintages. Tier 2-full, Track 1.**
  After release. **Ownership** disposable fixtures from both migration shapes and installed-version
  update proof. **Scope and acceptance** Apply the supported version upgrade and sealed update to
  both migrated v0.90 fixtures, using the site inventories from SA579 and a sealed candidate with
  an observable module or managed-output change. Verify the new behavior after a normal redeploy,
  compare user-owned files before and after, and run status for managed drift. Use these fixtures
  as the baseline for SA488 and the deferred site-facing batches. Flag any site edit that defeats
  the D1 delivery assumption.
  **Audit** `upgrade-path-manual-ledger` `public-page-seo-head` `auth-single-allauth-mount`. **Dependencies** SA397.
  Save the baseline and candidate SHAs, artifact provenance, redeploy and status commands,
  ownership comparisons and observed behavior. Dependent tasks reuse both fixture shapes and
  rerun the affected assertions against their own candidate when claiming D1 delivery.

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
  SA573, SA397.
  Use the supported database-cache production profile alongside Redis. Preserve the configured
  budget and time window, and assert the concurrent accepted count and expected bad-input and
  throttled responses. Document the parser's supported shape and bound.

- [ ] **SA553 — Bound discarded browser report work. Tier 2-fast, Track 1.**
  After release. **Ownership** `quickscale_ui/src/quickscale_ui/reporting.py`. **Scope and acceptance** Apply the budget
  before normalizing a discarded report while preserving the accepted report format. Verify excess
  reports never reach normalization.
  **Audit** T `ui-report-normalizes-dropped-entries`. **Dependencies** SA552, SA397.

- [ ] **SA570 — Replace stale adoption witnesses without rewriting history. Tier 2-full, Track 1.**
  After release. **Ownership** adoption checks and module witness evidence. **Scope and acceptance**
  Keep prior IDs and their recorded evidence readable. Where the witness changes a check,
  target or class, issue a new ID under the locked identity rule and prove the transition for
  an already-adopted project. Use the active window and behavior witnesses to replace
  overlapping finalizer text checks without admitting a stale release, including the kit step that
  witnesses only `*KIT_APPS`. Exercise older installed fixtures and idempotent status.
  **Audit** `upgrade-path-manual-ledger` arch `ui-contract-not-kit-surface-bound`. **Dependencies** SA488, SA397.

- [ ] **SA571 — Validate adopted package proof against the effective pin. Tier 2-full, Track 1.**
  After release. **Ownership** package adoption classifier and status view. **Scope and acceptance**
  Re-adjudicate active package proof from the authoritative installed support and lock state. Test a
  supported upgrade, a downgraded package and a partial project install. Preserve recorded history.
  **Audit** A `package-proof-reads-core-pin-only`,`package-step-pin-not-self-satisfying`.
  **Dependencies** SA570, SA397.
  Define the proof from the declared version bounds, effective resolved lock entries, and
  installed distribution metadata for core and UI. Test a mismatch in each source and a missing
  distribution. An unsupported or incomplete install must leave current adoption proof unsatisfied.

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA448 — Run the general quality check and fix iteration on the migration candidate. Tier 2-full, Track 1.**
  **Scope:** after SA477 and any migration-required follow-up have merged, prepare publish
  Phases 1–5 in their documented order. The session runs Phases 1–4a; the Phase 4b Railway
  deploy and Phase 5 seal push are operator-gated. On the stamped candidate run `make ci-e2e`, then
  `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on the same bytes. Generate a project from the candidate with every module and walk its public and logged-in
  pages JS-off and JS-on. Drill in-place, cross-database and source-lost restores, using a genuinely
  empty replacement database for the last case. Fix migration blockers in QuickScale with their tests and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
  its own ticket first). **Files:** publish version and pin inputs, the generated-project and
  restore evidence records, and the scoped files named by any reproduced failure. Put each
  blocker outside the approved write set in its own task before continuing.
  **Acceptance:** gates green on one commit. Record a route and role matrix from the fresh
  project's URL configuration and module manifests. Include anonymous, member and owner pages
  with JS off and on, expected redirects and denials, and the readiness and liveness results.
  For each D3–D5 restore drill record the artifact and target, migration state, expected account
  and organization-purge outcomes, and rollback evidence. Prepare the unpublished site
  candidate on `v90` and follow the [M5 handoff](../planning/beta-site-migration.md#m5-candidate-and-operator-handoff).
  Record the stamped revision and sealed module refs before handing it to SA395.
  **Dependencies:** SA477. **Sizing:** fixes past Tier 2 split out. **Gate:** release tier.
  why → M5 entry gate on the integrated migration candidate

- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full, Track 1.**
  **Scope:** step 15, smallest site first. Apply the confirmed D10 site policy and the generated ownership inventory from SA579. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally using the [M5 candidate handoff](../planning/beta-site-migration.md#m5-candidate-and-operator-handoff).
  Prove the environment cutover and run the site's tests against the exact candidate pins and
  seal refs. (b) the maintainer
  executes the gated deploy after rehearsing code and data rollback. **Files:** the site port,
  handoff record, and any QuickScale fixes with their tests. **Acceptance:** local checks are green
  and the maintainer records served pages, login, and the tested revert result for the candidate. **Dependencies:** SA448; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA448 gates. why → design-system step 15

- [ ] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. Apply the confirmed D10 site policy and the generated ownership inventory from SA579. (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. Drop the static `/properties/` sitemap
  entry in this local slice. (b) the maintainer records the gated deploy and tested revert.
  (c) the maintainer approves exact identifiers for the 12 demo listings, reviews the cascade
  effects, proves recovery from the named artifact on a disposable target, and deletes the
  approved records. **Files:** the site port, handoff record, and any QuickScale fix with its
  tests. **Acceptance:** local proof as in SA395, including the sitemap. The maintainer's
  handoff attests the 12 reviewed records are absent and the unrelated listing set is preserved.
  The [external verification decision](decisions.md#beta-site-external-verification-scope)
  assigns live actions and evidence to the maintainer.
  **Dependencies:** SA395; each slice after the previous. **Sizing:** deletion isolated in (c).
  **Gate:** as SA395. why → design-system step 15

- [ ] **SA397 — Release v0.90. Tier 2-full, Track 1.**
  **Scope:** consume the final site evidence and the SA547/SA577 publication proof. Follow
  [publish Phases 6–7](publish_procedure.md#phase-6--publish) on `v90` using the stamped,
  sealed candidate from SA448. Bind both site records to it and re-prove any affected
  behavior before publishing if its tracked tree or split refs change. Run the
  release-tier commands on the final tagged tree, verify the installed candidate and promote the
  retained bytes. After publication, run the Phase 7 closeout on the exact released files and
  merge the tagged history into `main` by merge or fast-forward. Merge `main` into `v91` and run
  its task-tier checks. Tag push, any reseal push, and package upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the actual tag candidate
  passes installed and generated behavior, the normal promotion verifies TestPyPI, and the Phase 7
  live closeout matches every expected release file on both indexes (PyPI alone only on the
  documented production-only route).
  **Dependencies:** SA396. **Sizing:** release mechanics only. **Gate:** release tier.
  **Audit** `independently-rebuilt-release-candidates`. why → finish-line goal 2

### Track 2 — Module service, model behavior and convention gates

#### Post-release audit work

- [ ] **SA490 — Retire redundant gate literals and expired tooling. Tier 2-full, Track 2.**
  After release. **Scope** Delete the expired scope-guard tooling and its Makefile lines. Replace
  `EXPECTED_GATE_COUNT` with coverage of the registered gates against actual Make and CI
  consumers, using `gate_registry.json` as the source. Remove the superseded literal check. **Files** the SA117 scripts, `Makefile`, the gate
  registry tooling and generated CI. **Acceptance** Every remaining gate is in the registry; no
  hand-pinned gate count; the deleted tooling has no caller. **Dependencies** QST7 (it renames the SA117 files this task deletes). Consume the final promotion gate layout. **Sizing**
  Deletions plus one derived count. **Gate** Release tier (shared build and CI).
  why → arch `parity-gates-instead-of-single-source`

- [ ] **SA581 — Retire the closed SA267 split-parity controls. Tier 2-full, Track 2.**
  After release. **Ownership** the files in the purpose-based split-control inventory produced by QST7. Inventory
  `scripts/tests_module_conventions/*_parity.py` and top-level `*_parity.py` controls by
  diagnostic family and owning rule. **Scope and
  acceptance** For each control, confirm whether it pins a closed split (frozen pre-split
  diagnostics, private-helper import rules) or a live parity contract. Delete split
  controls once every diagnostic they pin is asserted by the rule's own behavior tests; move any
  uncovered case into those tests first. Keep live parity checks and give each kept file a
  one-line reason. The rules' own tests and the module-conventions suite pass. Record the before and after coverage command,
  per-rule branch baseline and retained file inventory. Branch coverage must not drop.
  **Sizing** Test-only deletions across about 21
  files (~8.4k lines), no production change; dispatch in two slices (module conventions, then
  top-level gates) if review load needs it. **Dependencies** SA490.
  **Gate** Task tier with the module-conventions suite
  and the gate-registry checks.
  why → arch `parity-gates-instead-of-single-source`; "Remove a copy, never only add a station"

- [ ] **SA503 — Derive workspace lint, typing and environment checks from the roster. Tier 2-full, Track 2.**
  After release. **Ownership** workspace roster and static-check dispatch. **Scope and acceptance**
  Discover eligible workspace members once and consume explicit owned exceptions. Prove a newly
  eligible package reaches each applicable gate and a deliberate exclusion is honored.
  **Audit** `workspace-static-roster-scope` `root-poetry-venv-scope`. **Dependencies** SA490.
  Use the root workspace membership and package manifest metadata to identify eligible
  members. List each exception with an owner and the lint, typing and environment checks it
  affects. Include a newly eligible package and one explicit exclusion in the same control.

- [ ] **SA504 — Route scoped module tests through the owned database profile. Tier 2-full, Track 2.**
  After release. **Ownership** Make scoped test dispatch and module integration runner. **Scope and
  acceptance** Delegate database scopes to the existing owned PostgreSQL and coverage runner. Prove
  a scoped test starts without an ambient database and focused pure checks stay light.
  **Audit** T `scoped-module-test-profile`. **Dependencies** SA503.
  List the database-backed scopes and pure targets with their Make invocations before
  editing dispatch. Run the selected PostgreSQL scope without an ambient database and verify
  the existing runner owns its setup and teardown.

- [ ] **SA555 — Use the kit controls for VIEW-AS. Tier 2-fast, Track 2.**
  After release. **Ownership** orgs VIEW-AS fragments and kit control templates. **Scope and
  acceptance** Keep the existing authorized form and method while using the kit control renderer.
  Verify keyboard semantics and role-based availability.
  **Audit** `orgs-view-as-kit-controls`. **Dependencies** SA397, SA573.

- [ ] **SA528 — Serialize invitation revoke and acceptance. Tier 2-full, Track 2.**
  After release. **Ownership** orgs invitation state transition. **Scope and acceptance** Use one
  locked invitation-state transition for both writers and keep authorization semantics and mail
  outcomes. Test mutually exclusive terminal outcomes and ordinary acceptance.
  **Audit** T `orgs-invite-revoke-accept-race`. **Dependencies** SA573, SA397.
  Check both race orders and assert only the winning transition changes state. Preserve the
  already-completed or unavailable invitation responses for the losing action.

- [ ] **SA529 — Make organization slug promotion atomic. Tier 2-full, Track 2.**
  After release. **Ownership** orgs promotion command and mutation helper. **Scope and acceptance**
  Keep preview read-only and apply the entire database set in one transaction. Inject failure after
  an earlier successful write and prove rollback and normal complete promotion.
  **Audit** T `orgs-promotion-atomicity`. **Dependencies** SA528, SA397.

- [ ] **SA568 — Give account paths one effective owner. Tier 2-full, Track 2.**
  After release. **Ownership** the Auth module manifest and URLconf, managed URL generation, and the standalone
  Auth setup instructions. **Scope and acceptance**
  Align mount priority around one canonical owner while preserving supported reverse names and
  aliases. Inspect effective nested paths with Auth enabled and disabled.
  **Audit** `auth-single-allauth-mount`. **Dependencies** SA573, SA397.
  Use direct allauth for its account routes and keep QuickScale's named namespace for its own
  routes. Inventory documented reverse names and the two site records. Escalate any required
  alias the canonical resolver cannot support before deleting it. Exercise duplicate-path
  rejection and valid distinct routes under a shared prefix.

- [ ] **SA527 — Scope profile saves to user-editable fields. Tier 2-full, Track 2.**
  After release. **Ownership** auth profile form and save path. **Scope and acceptance** Write only
  profile fields and preserve concurrent authoritative account changes. Exercise a stale form
  instance and normal profile refresh.
  **Audit** `auth-profile-stale-user-write`. **Dependencies** SA573, SA568, SA397.
  Use the profile form’s declared editable fields as the write set. Verify two saves from a
  stale form instance with an authoritative account field changed by a concurrent writer.

- [ ] **SA536 — Exclude anonymous Auth utility pages from search indexing. Tier 2-full, Track 2.**
  After release. **Ownership** auth templates and kit/auth metadata adapter.
  **Scope and acceptance** Serve titles and explicit noindex on anonymous sign-in, sign-up and
  recovery pages. Exercise the routes and verify public landing metadata and normal account
  navigation. **Decision** D7.
  **Audit** `public-page-seo-head`. **Dependencies** SA568, SA397.
  Enumerate sign-in, sign-up and each supported recovery route from the effective SA568 resolver.

#### Roadmap tooling and ticket-ID sweep

The board carries these tickets in Track 2's queues. Track 2 runs these `Optional` tickets in its
slack. Emitted ticket-ID cleanup is deferred to N11 without changing the vintage gate or adding an adoption step for comment-only changes. QST7 and QST9 wait for SA397. The optional sweep
does not gate publication. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. QST7 preserves behavior
and updates references required by file renames. Skip files another active delivery is changing, checking each track against its
integration branch and inspecting its working tree. QST9 sweeps the skipped files.

- [ ] **QST7 — Remove ticket IDs from scripts, Make, CI and gate data. Tier 2-full, Track 2.**
  After release. **Files** `scripts/gate_registry.json`, `scripts/sa117_scope.json`, the Makefile and `.github/workflows/`. **Scope** About 630 references under `scripts/`. Rename the
  `scripts/*sa117*` files and `scripts/sa117_scope.json` by purpose; drop `(SAnnn)` from CI job names at
  their source of truth (`scripts/gate_registry.json` and the CI generation check); rewrite
  `decision_ref` and rationale text in `scripts/security_suppressions.json` and
  `scripts/secret_scan_suppressions.json` after reading their validators. Record a purpose-based inventory for SA490 and SA581 before removing the old discovery
  markers. Update generated CI, every job-name consumer, affected callers and validator inputs
  with their renames. **Acceptance** The assigned files pass the ticket-ID rule, gate parity
  and CI generation checks. **Dependencies** SA397. **Gate** Release tier (shared CI and build
  infrastructure).

- [ ] **QST9 — Enforce ticket-ID placement across the tree. Tier 2-fast, Track 2.**
  After release. **Scope** Sweep the files QST4–QST8 skipped. Add
  `roadmap_tool.py check-ids` using the path and identity exceptions in Rules. Detect standalone
  IDs and IDs in names with underscore or hyphen separators, case-insensitively. Keep the
  self-test examples and immutable ID exceptions scoped to their explicit locations and values. Until N11 lands, also allow SA487 in emitted text in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py` and in `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/vite.config.ts`, SA391 in emitted text in `quickscale_core/src/quickscale_core/generator/island_entries.py`, SA377 in `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/public-pages.spec.ts`, and SA29 in `quickscale_core/src/quickscale_core/generator/templates/README.md.j2`. **Files** `scripts/roadmap_tool.py`,
  `scripts/test_roadmap_tool.py`, the skipped files. The QST5-skipped lifecycle files are
  `quickscale_core/src/quickscale_core/apply/ledger.py`, `quickscale_cli/src/quickscale_cli/commands/{_state,_steps,_apply_intent}.py`,
  `quickscale_devtools/src/quickscale_devtools/website_migration/{constants,planning,verification_environment}.py`;
  emitted template and renderer text stays unchanged until N11. **Acceptance** The check passes on the tree and rejects an added
  uppercase, lowercase, or underscore-embedded ID. Accept a preserved adoption identity and
  reject the same spelling in unrelated prose. **Dependencies** QST7, SA397. **Gate** Task tier.
   **Compatibility identities** (line numbers are lookup anchors, not allowlist keys): `qs-sa117b-` stays in `quickscale_cli/src/quickscale_cli/utils/_compose_identity.py:33` and `scripts/verify_public_module_apply.py:81–82` so cleanup still recognizes previously created verification resources.
   Keep `# F-EXCEPTION: F12.2` in `quickscale_core/src/quickscale_core/project_state_manager.py`, in `_read_through_import_legacy` and `materialize_authoritative_state`: the fail-hard policy requires these labels while the legacy state consolidation exception applies.
   Keep `# F-EXCEPTION: F12.2` in `quickscale_cli/src/quickscale_cli/commands/remove_command.py`, in `_load_legacy_tracking` and `_record_mutation_snapshots`: the fail-hard policy requires both labels for legacy tracking reads and rollback snapshots.
  Keep that prefix in the controls that assert the ownership boundary: `quickscale_cli/tests/commands/test_development_commands_extended.py:163,173,183,201,1038,2601,2639,2676`, `quickscale_cli/tests/test_apply_command_extended.py:580,594`, `quickscale_cli/tests/utils/test_docker_utils.py:1292`, `scripts/test_verify_public_module_apply.py:878,880,885,889,951,1013`.
  Keep `sa365-tailwind4-theme` where diagnostics or adoption guidance point to the existing Tailwind 4 step: `quickscale_core/src/quickscale_core/data/project_contract.yml:420,964`, `quickscale_devtools/src/quickscale_devtools/website_migration/design_layer.py:436`, `docs/releases/release-v0.90.0.md:167,227`, `docs/technical/generated_file_ownership.md:128,427`; keep its controls in `quickscale_cli/tests/test_website_migration_design_layer.py:164`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:308`, `quickscale_core/tests/test_manifest_loader.py:3737`, `scripts/_website_migration_smoke_cases.py:254`.
  Keep `sa486-env-var-rename-v3` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1001,1226`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:460`, `quickscale_cli/tests/test_website_migration.py:1741`, `quickscale_core/tests/test_manifest_loader.py:3828`, `quickscale_core/tests/test_contract_adoption_checks.py:987` to resolve or verify the existing env rename step.
  Keep `sa486-runtime-database-selection-v3` in `quickscale_core/src/quickscale_core/data/project_contract.yml:2068,2070`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:604`, `quickscale_cli/tests/test_website_migration.py:1812`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:302,324`, `quickscale_core/tests/test_manifest_loader.py:3830`, `quickscale_core/tests/test_contract_adoption_checks.py:1356`, `quickscale_core/tests/test_generator/test_templates.py:484` to resolve or verify the existing database selection step.
  Keep `sa486-launcher-environment-contract` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1027,2085`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:461,612`, `quickscale_core/tests/test_generator/test_templates.py:485` to resolve or verify the existing launcher step; likewise `sa486-generated-settings-environment-contract` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1027,2101`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:462,611`, `quickscale_cli/tests/test_website_migration.py:1813,2235,2272`, `quickscale_core/tests/test_generator/test_templates.py:486` for the existing settings step.

### Track 3 — Lifecycle, DR and CLI contracts

#### Migration-bound audit work

- [ ] **SA511b — Verify Docker retry and separate startup from migrations (SA511(b)). Tier 2-full, Track 3.**
  Before migration. **Scope and acceptance** Prove first-start volume ownership before attachment and match persisted Compose, daemon, volume and database evidence to the live target before idempotent migration. Reject missing or changed evidence, external targets and unrelated volumes. Carry the verified identity to the migration child and keep that stage the only apply schema owner; standalone `quickscale up` keeps migrating. A failed evidence write prevents migration. Exercise a nonempty environment overlay and restarts before startup, before migration and after migration but before checkpoint save. **Threat model** Interruption at any step, then a re-run. In scope: a competing apply on the same project namespace, a same-name volume recreated within the same second between runs unless explicitly accepted, and other changes to recorded Compose, daemon, volume or database evidence between runs. Out of scope: an outside actor changing Docker state between two steps of one run and a daemon or platform the host lacks.
  **Files** `quickscale_core/src/quickscale_core/apply/ledger.py`, `quickscale_cli/src/quickscale_cli/commands/_steps_docker.py`, `quickscale_cli/src/quickscale_cli/commands/_runtime.py`, `quickscale_cli/src/quickscale_cli/commands/_steps.py`, `quickscale_cli/src/quickscale_cli/commands/development_commands.py`, `quickscale_cli/src/quickscale_cli/commands/_development_up.py`, `quickscale_cli/tests/test_apply_recovery_intent.py`, `quickscale_cli/tests/utils/test_stale_compose_volumes.py`, `quickscale_cli/tests/commands/test_development_commands_extended.py`.
  **Audit** `apply-step-ids-persisted-positional` `apply-resume-skips-fresh-volume-guard` `cli-apply-docker-migration-phase` D15. **Dependencies** —. **Gate** CLI and Core task tiers; verify retry against isolated Docker/DB. **Sizing** Tier 2-full per slice: cumulative review plus child-process and database proofs exceed Tier 1; keep child lifetime, established-target compatibility, live retry and joined verification ordered.
  **Progress** A2c-1 delivered on `wt-track3`, not merged: a pending Docker attempt binds its Compose namespace in the recovery ledger and admits it under the project lock before regeneration, normalization, discard or the locked gate writes can replace the recovery evidence or a surviving child's mounted inputs, even when the retry resolves a different namespace from its own environment; a checkpoint past migration re-proves the recorded Compose, daemon, volume and database identity under that admission, within one short elapsed-time budget, before deploy or finalization; a settlement marker refuses a plain retry and `--discard-recovery` before any input or evidence write; an attempt recorded without a namespace binding refuses both instead of guessing from the retry's environment; and the namespace scope spans the locked step run. Controls live in `_steps_recovery.py` (resume gate, admission, verification), `_steps_docker.py` (startup and migration wiring), `_steps_lock.py` (pre-write admission), `_steps.py` (locked pre-regeneration admission and scope hand-off), `_compose_start_lock.py` (settlement marker and verification budget) and `apply/{ledger,executor}.py` (the namespace binding). Focused suites: 808 passed. A process control completes migration through the production executor checkpoint, asserts the persisted step-14 ledger keeps the evidence and namespace, then restarts through the normal apply gates (matching target, changed daemon, changed database, specific namespace lock); another runs plain retry and discard under a changed `COMPOSE_PROJECT_NAME` against a settlement-marker holder; a third kills the production runner's parent while its shim child is alive and proves the changed-namespace refusals, byte preservation of the mounted inputs and recovery record, and post-settlement discard; a legacy-evidence discard reaches fresh-plan admission with an unrenderable Compose model. The CLI/Core task tiers passed (CLI 3807; Core 5251 passed, 26 skipped). Checkpoint `24304b46f` remains the A2 record. A2c-2 is delivered on the same branch, not merged: `RecoveryLedger` keeps `docker_evidence` in its historical fifth positional slot with a positional save/load regression, and a legacy record still cannot authorize a Docker retry; startup, migration-child, post-migration superuser, unproven superuser-probe and backend-lookup failures and an interrupted startup or migration wait now name the pending-operation settlement procedure before any manual command; the failure summary keeps that guidance when the recovery rewrite fails; apply-owned startup prints no standalone rebuild command; regressions prove the settlement marker, retained target evidence and migration checkpoint survive and the runner dispatches no downstream work; `docker_workflows.md` places that procedure before the migration-troubleshooting commands and separates the verified apply retry from standalone troubleshooting. A3 is delivered on `wt-track3`, not merged, reviewed clean and green on the CLI/Core task gates: the ownership proof and its focused regressions are implemented (a per-checkout namespace owner record carrying the checkout and database target; a namespace volume/container census; the PostgreSQL 18 image-derived data directory; a read-only psql probe; live backing and PostgreSQL command/entrypoint override checks; PGDATA continuity; saved-evidence database comparison before startup and before evidence replacement; a recorded-volume-bound vacant reset; standalone post-start verification and recording; and namespace-lock admission). The working tree implements the A3 proof: normalized parent/child data-directory admission with trailing-slash acceptance; daemon-bound owner reuse and reset; owner bytes preserved through pre-dispatch refusals; reset replacement only after the started cluster is proved and before migration; both-absent and interrupted-reset replacement admission (distinct volume or recreated same-name volume); pending-attempt retry bound to the recorded namespace; apply-side owner publication before the startup checkpoint and before migration; namespace-locked teardown with a settlement marker; production-transport and real-lock controls. A3 also splits a confirmed removal rejection from an uncertain outcome: an uncertain volume-removal outcome (including a Docker client timeout or transport failure) retains the `.pending` settlement marker and denies same-namespace startup until an operator confirms the removal has stopped, while a confirmed failure clears the marker and exits nonzero; the settlement diagnostic and `docker_workflows.md` name interrupted volume teardown as a marker source and the confirmation to perform. Its review of `c402096ce..HEAD` passed and the CLI/Core task gates are green (CLI 4184 passed, 1 skipped at 90.01%; Core 5252 passed, 26 skipped at 90.56%). B is checkpointed at `45eedc23c` on `wt-track3`, not merged, green on the change-tier checks (lint, typecheck, focused 432 + 16 non-E2E); the isolated Docker/PostgreSQL drill passed on the pre-final bytes (1 passed in 239.95s). The pending closure criteria (10)-(13) remain; audit, release and joined-drill reconciliation remain slice C.
  **Closure criteria** A2c-1 delivered as above against: (1) a resumed deploy or finalization re-proves full live evidence under namespace admission, with matching and changed targets exercised from a real post-migration checkpoint, refusals preserving the ledger and dispatching no downstream effects; (2) a same-checkout parent-exit retry and `--discard-recovery` preserve the original recovery evidence and the surviving child's mounted inputs until settlement, including a changed or unset `COMPOSE_PROJECT_NAME`; (3) the proof runs through the production checkpoint and normal apply admission. A2c-2 delivered as above against: (4) the historical `docker_evidence` positional constructor slot stays loadable with a positional legacy save/load regression, and legacy evidence stays ineligible for Docker retry; (5) the pending-operation settlement procedure precedes the `docker_workflows.md` migration-troubleshooting commands, and the verified apply retry is distinct from standalone troubleshooting; (6) a failed post-migration superuser exec, an unproven status probe or backend lookup, an interrupted startup or parent migration wait, and a migration child that exits without stderr each expose the settlement procedure before any manual mutation; the failure summary keeps it when the recovery rewrite fails; with regressions asserting the marker, retained target evidence and recovery checkpoint remain and the runner dispatches no downstream work; standalone manage advice is unchanged. A3 is delivered and accepted against: (7) an uncertain volume-removal outcome, including a Docker client timeout, retaining the `.pending` settlement marker and denying same-namespace startup until operator settlement while a confirmed failure clears it; (8) the settlement diagnostic and `docker_workflows.md` naming interrupted volume teardown as a marker source and the operation to confirm; (9) the clean review of `c402096ce..HEAD` and the CLI/Core task gates. B is advanced against (10)-(13): (10) a non-Docker control drives a nonzero `down --volumes` through the drill finalizer, asserts the pending path is reported and no exact-label cleanup runs, then drives the next invocation's pre-clean and asserts zero cleanup calls until settlement; (11) the stopped-target restart recipe restores and verifies the recorded Docker context/daemon (its ID against the record) before the project-qualified `start` and the apply retry; (12) the repository E2E runner's automatic cleanup honors the retention marker, or the drill stays out of that path, with a non-Docker regression for the chosen boundary; (13) the final serial drill and a cumulative clean review of `f37192ff4..HEAD`, then the CLI/Core task gates. C, the joined drill and the audit/release reconciliation remain.
  **Resume** Read `git log -1 45eedc23c` first. The next delivery reviews `f37192ff4..HEAD` as one delta, checkpoint included.
  **Slices** (A1, checkpointed) Unify startup admission without treating applied state or discard as ownership; prove ambiguous refusals have no Docker side effects. Leave unmerged.
  (A2, relocation confirmed) The diagnostic relocation in `quickscale_cli/src/quickscale_cli/commands/{development_commands,_development_up_errors}.py` preserves the settlement guidance and keeps `development_commands.py` below 800 lines (799 at the checkpoint, 797 on the corrected tree); its regression is `quickscale_cli/tests/utils/test_compose_namespace_recovery.py`. The settlement hint now covers non-1 exec exits, interruption and the backend-lookup path (committed in the checkpoint). The rest of the checkpoint covers `quickscale_cli/src/quickscale_cli/commands/{_steps_docker,_development_identity}.py`, `quickscale_cli/src/quickscale_cli/utils/_compose_start_lock.py`, `quickscale_cli/tests/test_apply_recovery_intent.py`, `docs/technical/{docker_workflows,implementation_contract}.md`, and `docs/others/arch-audit.md`. Leave unmerged.
  (A2c-1, delivered) The runtime recovery gaps are closed in `quickscale_cli/src/quickscale_cli/commands/{_steps,_steps_lock,_steps_docker,_steps_recovery}.py`, `quickscale_cli/src/quickscale_cli/utils/_compose_start_lock.py`, `quickscale_core/src/quickscale_core/apply/{ledger,executor}.py`, and the listed tests: namespace binding, pre-write admission, post-migration verification and settlement-preserving refusals. Leave unmerged.
  (A2c-2, delivered) The guidance and compatibility gaps are closed in `quickscale_cli/src/quickscale_cli/commands/{_steps_docker,_development_up,_finalize,development_commands}.py`, `quickscale_cli/src/quickscale_cli/utils/_compose_identity.py`, `quickscale_core/src/quickscale_core/apply/ledger.py`, `docs/technical/docker_workflows.md`, and the listed tests: the historical positional evidence slot, settlement guidance on uncertain exec and probe outcomes with marker/evidence/checkpoint regressions, the apply-owned startup warning, the preserved fallback diagnostic, and the troubleshooting procedure order. Leave unmerged.
  (A3, delivered) Established-target ownership and the settlement corrections are delivered on the same branch, not merged: the namespace owner record (checkout and database target), namespace volume/container census, PostgreSQL 18 image-derived data directory, read-only psql probe, live backing and command/entrypoint override checks, PGDATA continuity, saved-evidence database comparison, recorded-volume-bound vacant reset, standalone post-start verification/recording, and namespace-lock admission are implemented with focused regressions. The A3 proof uses one normalized data-directory rule for the parent and the `up` child; daemon-bound owner reuse and reset; pre-dispatch refusals leaving the owner record byte-identical while a proved reset replaces it only after the started cluster is proved and before migration; both-absent and interrupted-reset replacement admission (distinct volume or recreated same-name volume); pending-attempt retry bound to the recorded namespace; apply-side owner publication before the startup checkpoint and before migration; and namespace-locked teardown with a settlement marker. An uncertain removal outcome retains that marker until operator settlement while a confirmed rejection clears it, and the diagnostic plus `docker_workflows.md` name interrupted volume teardown. Reviewed clean; CLI/Core task gates green. Merges with B after the cumulative clean review.
  (B, advanced; checkpointed at `45eedc23c`) The same-second limit is explicitly accepted: Docker's second-precision volume creation stamp cannot distinguish a same-name replacement, so the claims name the PostgreSQL data volume's recorded cluster identity as the refusing witness before migration, and a migration-only saved-evidence retry refuses a recreated backend container. The serial drill interrupts apply at the real startup-to-migration checkpoint, restarts exactly the existing containers with `docker compose start`, asserts unchanged backend/db/frontend container IDs and volume observations, and resumes apply's verified migration (1 passed in 239.95s on the pre-final bytes); a failed teardown writes a retention marker and the next run refuses until settlement. Remaining closure criteria (10)-(13) above. Files: `quickscale_cli/src/quickscale_cli/utils/{_docker_evidence,_docker_ownership}.py`, `docs/technical/{implementation_contract,docker_workflows}.md`, `quickscale_cli/tests/{utils/test_stale_compose_volumes,test_e2e_development_workflow}.py`, `CHANGELOG.md`. Merges only after the closure criteria and a clean review of `f37192ff4..HEAD`.
  (C, after B merges) Repeat the isolated drill on the joined candidate; reconcile `docs/technical/{implementation_contract,docker_workflows}.md`, `docs/others/{arch-audit,tech-audit,coherence-audit}.md`, and verified claims in `docs/releases/release-v0.90.0.md`; close the roadmap and `CHANGELOG.md`.

- [ ] **SA512 — Use the applied module set when embedding is skipped. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI apply wiring stage and managed output writer.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_steps.py`, applied state readers,
  and the managed output writer named by the wiring stage. **Scope and
  acceptance** Resolve the effective set at the apply boundary, using persisted applied modules when
  embedding is skipped. Prove desired-only additions stay pending and existing wiring still
  regenerates. **Threat model** Interruption at any step, then a re-run. Between runs: desired
  configuration edits and a missing or inconsistent applied set, as named below. No concurrent
  apply. Out of scope: hand edits to state or wiring during a run.
  **Audit** `apply-no-modules-wires-desired-set` `apply-step-ids-persisted-positional`. **Dependencies** SA511b.
  Cover desired-only additions and removals. If the applied module set is missing or
  inconsistent, use an existing verified legacy-state recovery path or refuse before rewriting
  wiring. Prove neither path treats the desired configuration as proof of applied modules.

- [ ] **SA513 — Preserve provenance and keep recovery files out of commits. Tier 2-full, Track 3.**
  Before migration. **Ownership** CLI embedding, state and checkpoint staging.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_embedding.py`, `_git_ops.py`,
  `_state.py`, and `_apply_intent.py` in the same directory. **Scope and
  acceptance** Use the owned checkpoint path set and carry verified partial embed refs into state.
  Accept already tracked legacy journals without erasing user history, and refuse unverified refs.
  Exercise interrupted multi-module embeds and inspect the commit.
  **Audit** T `apply-commits-transient-recovery-ledger`,`apply-drops-partial-embed-provenance` `apply-step-ids-persisted-positional`.
  **Dependencies** SA512.
  Name the stage-owned checkpoint paths and provenance evidence before changing staging.
  Accept an already-tracked legacy journal without deleting its history. Keep its transient
  updates and unrelated staged edits out of the embed commit. Prove recovery uses immutable
  local evidence for each successful partial embed.

#### Post-release audit work

- [ ] **SA482 — Delete the legacy lease branches and the retired purge journal. Tier 2-full, Track 3.**
  After release. **Scope** Make the non-PostgreSQL unit harness take the lease and delete the
  non-lease marker branches in `dr_engine/_restore.py`. Remove retired journal writers
  from the runtime facade and delete write-only journal code. Preserve the one-shot read-only import for the
  journals older releases wrote. Use `quickscale_core.runtime.purge_authority` and orgs'
  `quickscale_orgs_import_journal_history` as compatibility boundaries. Inventory the
  purge/lifecycle registrar callbacks the audit counts and guard the approved set at ten or
  fewer hooks, with one path per hook. **Files** under `quickscale_core/src/quickscale_core/`:
  `dr_engine/_restore.py`, `runtime/__init__.py`, `runtime/purge_records.py`,
  `runtime/purge_authority.py`, `purge_records.py`, `_purge_authority_journal.py` (keep its
  read-only legacy reader) and `_purge_authority_events.py`; the purge registrar, the orgs
  journal import command, and their owning tests. **Acceptance**
  The restore flow always uses the lease. The facade exposes the one-shot read-only import
  and the restore and replay PostgreSQL suites pass. **Dependencies** SA476. **Sizing** Mostly deletion. **Gate** Task tier with the
  core DR and orgs PostgreSQL suites. why → arch `recovery-lifecycle-protocol-unowned`

- [ ] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**
  After release. **Scope** An orgs middleware returns 503 with a maintenance page while the replay marker is set
  (core stays module-neutral); the runbook says to restore from the CLI or a one-off job, not the web
  admin. **Files** an orgs middleware module, its registration, tests, the backups runbook. **Acceptance** Pages and readiness return 503 while the marker is set and recover after
  it clears. Ordinary requests perform at most one inexpensive marker read. **Dependencies** SA482 and SA397. Prove the maintenance response against an already-running process. M5 uses traffic isolation (D4). **Sizing** One middleware.
  **Gate** Task tier with the orgs PostgreSQL suite. why → arch `async-work-has-no-owner`
  Return 503 from `/ready/` while restore evidence blocks serving, and keep `/healthcheck/`
  independent under D8. Explicitly list middleware bypass paths and distinguish an absent
  marker from unavailable evidence. Bound the normal request path to one inexpensive marker
  read and exercise both endpoint outcomes during recovery.

- [ ] **SA583 — Define the target-bound writer authority contract. Tier 2-full, Track 3.**
  After release. **Plan first** (this ticket is the planning cycle). **Ownership**
  `docs/planning/writer-authority-fencing.md` and SA491's **Plan** block. **Scope and acceptance**
  Read-only on product code. From the guarded restore boundary, `dr_engine/_lock.py` and the
  verified finalizer, write the writer authority contract: who holds authority, how a new attempt
  takes it, what a stale writer observes at commit, timeout and rollback. List every deployed path
  that must keep the current refusal. Then write SA491's **Plan** block: files, harness steps, the
  pause/disconnect proof and its stop conditions. If no contract can contain the commit boundary,
  say so and return to the risk stop rule. **Decision** D4. **Dependencies** SA482.
  **Gate** Review of the plan; no product gate.

- [ ] **SA491 — Prototype archive fencing on isolated PostgreSQL. Tier 2-full, Track 3.**
  After release. **Scope** Implement SA583's plan at the guarded restore boundary.
  Prototype the archive runner in scratch PostgreSQL. A session check around a separate process
  is insufficient; prove the stale writer cannot commit. Preserve current refusal and the
  verified finalizer on every deployed path. **Files** scratch restore runner and lease acceptance
  harness, `quickscale_core/src/quickscale_core/dr_engine/_lock.py` contract. **Acceptance** Pause or disconnect the owner and prove the
  old runner cannot write after a second attempt acquires authority. Document timeout, ownership
  and rollback evidence for SA584, SA518 and SA578. **Dependencies** SA583, SA397 and D4.
  **Sizing** Bounded proof for one effect. **Gate** Task tier and isolated PostgreSQL.
  why → arch `recovery-lifecycle-protocol-unowned` and tech `dr-advisory-lock-loss-unfenced`
  The isolated test must observe the old writer's attempted commit and prove its target
  effects are absent after authority transfers. Lease loss alone cannot satisfy acceptance.

- [ ] **SA507 — Give removal a durable recovery record. Tier 2-full, Track 3.**
  After release. **Ownership** `quickscale_cli/src/quickscale_cli/commands/remove_command.py` and project operation admission. **Scope and
  acceptance** Record owned preimages and intended outputs before writes. Reuse existing rollback
  for verified owned bytes and expose interrupted removal to other mutators. Prove restart refusal
  on ambiguous edits and exact compensation in a scratch repo. No automatic restore of ambiguous
  files. **Decision** D2.
  **Audit** `remove-interrupt-skips-rollback` `project-recovery-admission-procedural` D2. **Dependencies** —.
  Make the recovery record identify which operator continuation is available: resume
  the intended removal, compensate verified owned changes, or reconcile ambiguous state
  manually. Check the first mutator after an interruption and the next attempt after recovery.

- [ ] **SA508 — Recover update effects with durable ownership proof. Tier 2-full, Track 3.**
  After release. **Ownership** update journal, ownership checks and finalization. **Scope and
  acceptance** Record intended digests before tracked replacement and recognize exact owned pre- or
  post-images on resume. Test legacy journals, partial mutation and later user edits. Keep manual
  reconciliation for unknown evidence. **Decision** D2.
  **Audit** `update-resume-fail-closed-wedges` `project-recovery-admission-procedural` D2. **Dependencies** SA507.
  Use preexisting authoritative evidence for legacy records that lack an intended digest,
  or refuse without clearing the journal. Enumerate clearable terminal states and preserve
  unknown or user-edited files until manual reconciliation.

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
  Rerun SA491’s archive proof as a control against the same authority contract used for the two new boundaries.

- [ ] **SA559 — Document removal’s retained data behavior. Tier 2-fast, Track 3.**
  After release. **Ownership** CLI remove help and user manual. **Scope and acceptance** Describe
  the actual retained schema/data contract and verify current help, removed-app wiring and ordinary
  operators use the same words.
  **Audit** `cli-remove-keep-data-option-contract`. **Dependencies** SA507.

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
  **Dependencies** SA573, SA482, SA397.
  Document the checked status and allowed validation metadata at the catalog owner.
  A validator may record its own permitted evidence while preserving the active restore
  claim and its status. Test delayed validation and dry-run against the same claim.

- [ ] **SA519 — Use a single owned outcome for scheduled snapshot capture. Tier 2-full, Track 3.**
  After release. **Ownership** backups capture adapter and command outcome. **Scope and acceptance**
  Represent dump-only and full snapshot outcomes explicitly and propagate full-snapshot failure
  through the existing result. Prove the dump remains readable and the scheduler gets nonzero.
  **Audit** `backup-incomplete-capture-exits-success`. **Dependencies** SA522, SA573, SA397.
  Assert the scheduled command's result and output for successful dump-only and complete
  snapshots, and for a requested full snapshot whose media capture fails after its dump.

- [ ] **SA523 — Rehearse exclusive backup maintenance and interrupted cleanup. Tier 2-full, Track 3.**
  After release. **Ownership** existing lifecycle admission and scratch backup fixtures.
  **Scope and acceptance** Identify every prune, pin/unpin and restore-source entry point and the
  shared maintenance boundary that all participating processes can verify for the same
  backup catalog or store. Include a restore to another destination that uses the same source
  backup. Rehearse overlapping commands in separate processes and a failed remote deletion with
  fake storage. Prove the losing command makes no changes, a successful pin survives cleanup,
  and retry preserves the last recoverable copy. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA522, SA397.
  Deliver a scratch harness and a written handoff naming the canonical source identity
  and the command entry points. Record a refusal outcome for paths that cannot prove the
  same boundary, including cross-target restores that share the catalog.

- [ ] **SA524 — Enforce exclusive maintenance for prune, pins and restore sources. Tier 2-full, Track 3.**
  After release. **Ownership** shared lifecycle admission, DR prune, and backup catalog entry
  points. **Scope and acceptance** Apply SA523’s shared exclusive boundary to retention,
  pin/unpin and restore-source use. Recheck eligibility and existing pins while holding it; keep
  ownership until each operation has a known outcome. Refuse overlap and missing or ambiguous
  ownership. Use the existing failed-delete reconciliation path or stop while its result remains
  unproved. Verify all supported entry points, including scheduled retention, on a fixture catalog
  and fake storage. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA523, SA573, SA397.
  List the supported entry points and their eligibility checks. Document the existing
  failed-delete recovery command and accepted evidence, or record an explicit refusal when
  the outcome or recoverable copy count cannot be proven.

- [ ] **SA525 — Publish verification reports without losing history. Tier 2-full, Track 3.**
  After release. **Ownership** DR report and sidecar writer. **Scope and acceptance** Serialize
  append at the shared writer and atomically publish the new report. Distinguish absent from
  unreadable evidence. Inject failure after staging and race two appends.
  **Audit** T `backup-verification-report-rewrite-truncates-sidecar`. **Dependencies** SA522, SA573,
  SA397.
  Use separate processes for the two appenders. Assert both entries survive and an
  unreadable existing report keeps its original bytes while the writer reports failure.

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
  Name the maintenance entry point and eligible disposable environment in the
  reviewed plan. Verify refusal with default configuration and keep separate D4 approval
  for any wider activation.

### Track 4 — Embedded module behavior

#### Post-release audit work

- [ ] **SA558 — Normalize child failures and preserve their diagnostics. Tier 2-full, Track 4.**
  After release. **Ownership** CLI development wrappers, child runner and help. **Scope and
  acceptance** Return 1 for child failure in shell and manage and include the original code in
  redacted diagnostics. Reserve 2 for QuickScale usage errors and avoid printing already streamed
  output twice. Verify success, child status 2, usage status 2 and supported interactive interrupts.
  Document the exit-code change for automation. **Decision** D13.
  **Audit** `cli-development-child-exit-contract` `cli-container-failure-diagnostics`. **Dependencies** SA511b (both change `quickscale_cli/src/quickscale_cli/commands/development_commands.py`).
  Publish a status matrix for success, Click usage errors, child failure, launch
  failure and interactive interruption before changing wrappers. Preserve the existing
  interrupt convention where the command already defines one.

- [ ] **SA586 — Harden publication rollback against concurrent replacement. Tier 2-full, Track 4.**
  After release. **Plan first.** **Ownership** the `_generation_*` publication, rollback and stale cleanup modules in `quickscale_cli/src/quickscale_cli/commands/`. **Scope** The races the frozen SA505+SA582 review set aside, where another process replaces an entry between an ownership check and the action on it; drop a case that does not reproduce. **Acceptance** Each kept finding has a regression that failed before the fix; cleanup keeps and reports any entry it cannot prove it owns. **Dependencies** —. **Gate** Task tier.
  **Threat model** Interruption at any step, then a re-run; in scope, a same-uid non-cooperating writer at the two recorded helper windows; out of scope, a different-uid writer and the remaining windows recorded as a lead.
  **Plan** (reproduced on `291544a01`; `15de96fac` recorded F-008–F-010 as the 800-line note, the FIFO assertion and the marker-reader symlink; the 800-line note is dropped — `_generation.py` is 780 lines):
  1. FIFO (`_generation_stale._unlink_stale_fifo` 503-515, `_generation_stale_cleanup._remove_fifo_entry` 173-221): a replacement after the lstat is unlinked (control: `os.unlink` after the lstat). Move the verified FIFO into a fresh `.qs-discard-<16 hex>` stage whose owner marker records its `(st_dev, st_ino)`; re-prove the moved inode, then remove. Retry, under the existing locked cleanup, classifies a `fifo_stage` and removes only a matching inode; a same-type replacement, missing record or malformed marker is preserved and reported. Add that shape to `_copy_stage_marker`/`_stale_shape_still_matches`, `_shape_matches_at`, the copy branch of `_marker_matches_at`, and `_remove_directory_entry`'s marker mapping; update `implementation_contract.md:55`.
  2. FIFO outcome: return removed/owned/foreign/uncertain plus the real retained name; `_remove_fifo_entry` maps it to `_raise_retained_stage` and keeps the admitted descriptor on the no-alias branch; `_install_fifo_copy` keeps its original exception and reports the retained path. A moved FIFO whose inode does not match is never put back to the reserved `.qs-fifo-*` name: keep the `.qs-discard-*` stage and report its actual location, so a later apply re-proves the mismatch and preserves it. On the no-alias branch use `_shape_matches_at` and the descriptor-relative `_put_back_location_at`/`_rename_no_replace_at`, never the path-only `_put_back_location`; test a vacant source followed by plain apply (same inode survives) and an occupied source (both survive).
  3. Marker (`_generation_stale._read_owner_marker` 53-69, `_read_owner_marker_strict` 311-354): a same-shape file swapped after the lstat is read (control: `os.open` after the lstat). Compare the opened descriptor's `(st_dev, st_ino)` with the lstat identity; the lenient reader returns None, and the strict reader reports a distinct mismatch so classification preserves the stage and revocation says "not released", not success.
  4. Tests: add the FIFO survival assertion (`regular.read_text() == "user\n"`) to `test_f120_unlink_stale_fifo_refuses_unproven_entries` (5134) and point `test_f120_stale_marker_reader_fails_closed` (5083) at a readable valid-token target; add controls hooking both the baseline `os.unlink` of the original name and the fixed quarantine move so the injection proves the replacement occurred on either tree, covering both FIFO bindings and both readers and asserting survival, the retained location, the "not released" diagnostic, matching and mismatched `fifo_stage` retries under both bindings, a same-type foreign FIFO surviving a second plain apply, and the vacant/occupied-source outcomes; rewrite `test_f002_interrupted_fifo_cleanup_is_retryable` to interrupt at the quarantine move. Keep the strengthened tests distinct.
  5. `_generation_stale._marker_matches_at`'s marker stat→open proof stays out of scope and joins the lead; verify with the focused file, `make lint`, `make typecheck`, `make test-unit -- --cli`, the roadmap checks and a CHANGELOG line.
  **Stop** Drop an action that cannot be bound without changing the lock, admission or rename-fallback contracts; record it as a lead and never weaken an existing refusal.
  **Progress** Plan steps 1-5 are implemented in checkpoint `dbbdaead1` on `wt-track4`, not merged, green on the change tier (lint, typecheck, focused 194). The plan cycle is reviewed clean and merged; implementation review reached cycle 2 round 4 without a clean round.
  **Closure criteria** (1) a cancelled FIFO cleanup reports a stage-close failure without masking the cancellation, at both the handoff and rename boundaries; (2) the marker-restore cancellation regression is independent of the ambient umask and asserts exactly one marker close; (3) an interrupted quarantine whose marker is unreadable under an inherited default ACL is recoverable by plain retry, or refused before the quarantine is left, with pre-lock inspection read-only; (4) the locked permission recovery restores the original mode of any entry it cannot prove apply-owned, and foreign directory and marker cases keep their permissions; (5) the implementation-contract retry wording matches the verified behavior. Then the CLI task gate and a clean review of `291544a01..HEAD`.
  **Resume** Read `git log -1 dbbdaead1` first. The next delivery reviews `291544a01..HEAD` as one delta, checkpoint included.

- [ ] **SA530 — Validate Forms answers through the scalar field contract. Tier 2-full, Track 4.**
  After release. **Ownership** Forms field schema and HTML/JSON submission normalization. **Scope
  and acceptance** Make choice controls exclusive and reject multiple values, invalid typed values
  and internal-name collisions at their owner. Preserve boolean and legacy string payload shape.
  Exercise valid values through both entry points.
  **Audit** T
  `forms-option-checkbox-single-value`,`forms-reserved-honeypot-collides-with-field`,`forms-submit-typed-field-validation`. **Dependencies** SA397, SA573.
  Add rejecting controls for repeated values, invalid types, and newly configured
  internal-name collisions on both inputs. Rehearse existing choice-checkbox fields and
  existing reserved-name collisions, preserving stored strings. Record an owner-reviewed
  remediation for any existing config that would otherwise silently lose submissions.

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
  List the HTML service and JSON request-adapter entry points and the exclusion
  inputs the analytics service consumes. Use those same configured exclusions in both
  routes and keep optional analytics contexts supported.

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
  **Audit** T `public-page-seo-head`. **Dependencies** SA573, SA397.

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
  Compensate only when the allocated identity is owned by the failed attempt and
  no durable or competing row can reference it. Retain ambiguous objects and cover a shared
  or pre-existing object in the failure regression.

- [ ] **SA540 — Bind Social cache fill to publication generation. Tier 2-full, Track 4.**
  After release. **Ownership** Social service cache and model invalidation boundary. **Scope and
  acceptance** Capture the cache generation before querying and reject an older generation after
  withdrawal. Exercise controlled concurrent fill and publication without changing authorization.
  **Audit** T `social-cache-stale-refill-after-unpublish`. **Dependencies** SA397, SA573.
  Prove a stale fill cannot publish after invalidation and a new fill using the
  current generation still caches. Exercise the cache backend semantics used by the fixture.

- [ ] **SA541 — Prove disabled provider projections on a configured profile. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications fixture and off-switch profile controls. **Scope and
  acceptance** Add a non-default valid profile and establish which setting keys and runtime delivery
  behavior belong to the switch contract before changing the provider adapter. **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA397, SA573.
  Close with a passing characterization and an evidence matrix of configured
  on/off keys, including `ANYMAIL`, and delivery behavior. Record the current mismatch and
  hand the rejecting regression for the corrected invariant to SA569.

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
  List eligible HTML command paths, how each indicates successful persistence, and
  intentional direct-response exceptions. Include an accepted redirect, an intended error,
  and a rejecting direct render after confirmed success.

- [ ] **SA567 — Classify Social public pages in both runtime modes. Tier 2-full, Track 4.**
  After release. **Ownership** Social active and inactive public views. **Scope and acceptance** Use
  the shared metadata contract for preview and runtime public surfaces. Compare active and inactive
  views against direct serving.
  **Audit** T `public-page-seo-head`. **Dependencies** SA397, SA573.
  Enumerate the inactive views, previews and enabled runtime routes from the actual
  URLconfs. Record each as public or explicitly noindex under the kit policy and verify
  rendered results in both modes.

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
  Inventory the affected Rule 42 producers and existing typed accessor guarantees.
  Exercise accepted direct reads, rejected wrapped reads and unchanged invalid-input behavior.

- [ ] **SA574 — Verify a backend’s zero-send result is a delivery failure. Tier 2-fast, Track 4.**
  After release. **Ownership** Notifications Django delivery adapter and dispatch tests. **Scope and
  acceptance** Propagate failure through the existing state owner. Test zero, positive without a
  provider identifier and disabled service.
  **Audit** T `notifications-zero-send-marked-sent`. **Dependencies** SA569, SA397.

- [ ] **SA576 — Apply Forms public metadata through the packaged hook. Tier 2-full, Track 4.**
  After release. **Ownership** Forms public page view. **Scope and acceptance** Reuse the starter
  metadata contract and prove canonical and missing-context behavior on declared public routes.
  **Audit** T `public-page-seo-head`. **Dependencies** SA397, SA573.
  Enumerate declared public routes and cover unpublished, preview, or tokenized access
  where present. The kit must classify these before choosing whether to emit a public canonical.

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
| SA153 (f) | **Track 1.** Prepare the release handoff and tested deploy-revert path. The maintainer deploys and records the live journey in the site playbook (Tier 2-full). | SA153 (j) |
| SA154 | **Track 1.** Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 (j) |
| Template eject | **Track 1.** `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift. Before promotion, define the allowed destination and explicit overwrite behavior (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | **Track 1.** [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. DRF stays and theme switching is refused permanently (2026-11-11). Assign the story ID when promoted; scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
| SA445 | **Track 3.** Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released; earlier on a second media provider |
| SA446 | **Track 3.** Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35; all three connection names, coherence 2026-11-18); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released; earlier on the N5 backups rename |
| SA447 | **Track 1.** Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B). Plan the versioned handoff and choose dual-read or migration for existing lock, journal and record state. Prove mixed-version refusal and rollback, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
| SA457 | **Track 3.** Coherence `core-module-name-references` remainder: orgs declares its tombstone lookup through the purge-history registrar (`register_purge_history_table`); `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception (Tier 2-full). | v0.90 released; earlier on a second purge consumer |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked).
Before promoting any slice, record the pre-freeze and new baselines and the compatibility or
restore evidence required to move between them. Preserve frozen source history and stage the new
initial migrations at the explicit re-freeze boundary. Split large slices by package, callers or
gate ownership while keeping each cutover green. Unchanged: product packages, the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`.

| Slice | Scope and files | Depends on | Tier | Rollback and checks |
|---|---|---|---|---|
| N2 | **Track 2.** `orgs` + `auth` packages: `pyproject.toml`, `src/qs_orgs/` + `src/qs_auth/`, 8 importing modules (58 files), 6 frozen migration imports, manifest copies, `runtime/seam.py`, `manifest/entry_point.py`, `module_wiring.py`, `migration_hashes.py`. Plan package, caller and frozen-import compatibility slices before dispatch. | MIG | 2-full | Revert; `check-module-core-imports`, `check-core-compat`, orgs/auth integration. |
| N3 | **Track 2.** `orgs` + `auth` labels: tables, constraints, `django_migrations`, content types, permissions, tenancy refs, `AUTH_USER_MODEL`, user table, template/static/tag/command surfaces, namespaces, manifests, label-derived keys, 6 frozen `dependencies`; RLS policy names stay. Put new initial history on the new labels and rehearse the operator script or restore against an untouched pre-freeze archive. | N2, MIG | 2-full | Pre-release backup restore (no live downgrade); migration topology, RLS conformance, orgs/auth integration; downstream table counts and catalog parity. |
| N4 | **Track 2.** `analytics` + `storage`: package, label, tag library, command, `app_name`, templates, settings, keys; no migrations or RLS. | N3 | 2-full | Revert; both module integration suites, conventions; downstream table counts and analytics/storage settings and entry-point parity. |
| N5 | **Track 2.** `notifications` + `backups`: package, label, tables, constraints, `django_migrations`, content types, permissions, commands, templates, manifests, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, conventions; downstream table counts, notification/provider configuration and backup catalog parity. |
| N6 | **Track 2.** `blog` + `listings`: package, label, constraints, 4 migrations, RLS targets, `django_migrations`, content types, permissions, templates/static, namespaces, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, `pg_policies` 22/44 parity against an inventory captured before MIG, downstream parity. |
| N7 | **Track 2.** `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance with negative cross-tenant writes and catalog parity, downstream parity. |
| N8 | **Track 2.** `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, provider key and downstream data parity. |
| N11 | **Track 1.** Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, remove SA487 in `vite.config.ts` and emitted text in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py`, SA391 in emitted text in `quickscale_core/src/quickscale_core/generator/island_entries.py`, SA377 in `e2e/public-pages.spec.ts`, and SA29 in `generator/templates/README.md.j2`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin. | — | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
| N12 | **Track 1.** Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make ci-e2e`. |
| N13 | **Track 3.** Backup archives: inventory supported pre-rename archive vintages and decide which table mappings can be proved safe. Refuse unproved mappings before writing to the target. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | **Track 1.** Downstream bap-web/experto-ai-web: verify the v0.90 env baseline and refuse leftovers, then schema/table migration, backup and restore, republish/reseal, operator-gated. | N2, N3, N4, N5, N6, N7, N8, N11, N12, N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make release-gate`. |

In this naming batch, durable-record changes are limited to the accepted table renames on the two sites
([naming-conventions.md](../planning/naming-conventions.md)), each with a backup rollback and parity check.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Delivered on `v91` only (tech/coherence `extension-example-registration-idempotence`, coherence `generated-lockstep-floor-release-patch`, `release-wheel-dependency-rewrite-parity`, `starter-rendering-guides-current`, tech `e2e-wheel-transitive-input-trigger-gap`, `global-install-activation-loses-previous`, `secret-scan-acquisition-temp-leak`, `plan-custom-config-next-command`, coherence `forms-admin-anonymous-status-documentation`, `module-json-action-input-policy`) | 1 | SA550, SA549, SA548, SA560, SA562, SA563, SA561, SA556 and SA566 landed on `v91`; the `v90` code and audit entries stay open until the release branches join. No `v90` dispatch or backport. Copied extension receivers require owner adoption. |
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA445/SA446/SA457/SA478, 1 for SA447 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457); SA478 rides with SA446 or N5. Rule 37's string-form detector keeps the exception list from growing silently. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Generated-project merge updater (arch `upgrade-path-manual-ledger`) | 1 | A third generated project, or more than 20 manual contract steps in one release after SA488. A `copier update`-style three-way merge for user-owned files that could also replace the `website_migration` port tool. |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (SA579). The `http-api-shape` coverage watch stays. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the isolated fencing proofs land (SA491/SA518/SA578). Until then the M5 runbook keeps deployment blocked and escalates. |

- `make typecheck` fails on `quickscale_core/src/quickscale_core/dr_engine/_lock.py:212` ("Yield value expected") and reproduces on the base before the SA486 delta; repair it in the owning Track 3 delivery. (found in SA486)
- The pre-existing SA575 WIP checkpoint `7169b974` fails the per-commit contract identity rule when a vintage check walks a range that includes it; the delivered commit passes the staged and one-commit gates, and clearing the range needs an authorized history rewrite or a documented range exception. (found in SA575)
- QST9's tree-wide ticket-ID check must keep the live contract step IDs retained in `docs/technical` as identity exceptions by location and value: `sa320c-project-blocks` (user_manual.md, project-blocks step), `sa365-tailwind4-theme` (generated_file_ownership.md, Tailwind 4 adoption), `sa367-kit-component-classes` (generated_file_ownership.md, kit-class adoption), `sa376b-kit-base-shell-form-renderer` (user_manual.md, shell adoption), `sa390-spa-retirement` (generated_project_structure.md, SPA-retirement adoption), `sa486-tenant-isolation-lane-v3` (user_manual.md, tenant-lane adoption), and `sa493-gunicorn-access-log-policy` (generated_file_ownership.md, access-log adoption), plus the standing container name `pg18-af10` (validation_policy.md). (found in QST8)

**Additional activation watches.** Promote automated restore fencing only with successful SA491,
SA518 and SA578 drills and separate production approval. D5 selects exclusive maintenance.
Revisit concurrent retention only if a concrete operational need arises after SA523–SA524.
Keep unattended multi-surface DR
retry out of scope until a supported retry, a new destination or observed partial progress calls
for target-bound receipts. Existing scoped commands still report their actual outcome.

- Five files remain below the 80% per-file coverage floor (`quickscale_cli/commands/_module_update_ownership.py`, `quickscale_core/_purge_authority_registration.py`, `quickscale_core/_purge_authority_types.py`, `quickscale_core/_recorded_purge_registry.py`, `quickscale_core/purge_authority.py`), so the required coverage stage stays red until their owning Track 3 deliveries (`SA411`, `SA444b`, `SA470`, `SA479`) add the missing tests; `make ci` cannot pass before then. (found in SA502)
- `make check`'s module-conventions live-tree control remains red on `v90`: SA485's generated `OPERATIONS.md.j2`, `README.md.j2` and `start.sh.j2` name `QS_BACKUPS_DB_URL` and `QS_BACKUPS_SOURCE_DB_URL` (rules 30 and 37), reproduced on the clean base; repair it in the owning Track 1 delivery. (found in SA502)
- Release-tier checks on the merged tree remain red outside this task's surface and reproduce on clean `c8ec92f9`: security static-analysis (two Bandit B105 findings in the SA486 website-migration helpers), website-migration smoke (`.dockerignore` scaffold identity), split-facade imports (two core DR re-export imports), quality (17 fail-column findings) and secret scanning (four history findings); the typecheck, module-conventions and coverage reds are recorded above, and the vintage range checker passes directly but exceeds its focused test's 180s budget at a merge-commit HEAD. (found in SA565)
- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- Roadmap readiness and sync compare every track with the first worktree's branch, so an early-lane track can report in progress even when clean and merged into `v91`; derive the comparison branch from the delivery lane. (found in SA563)
- The module-conventions gate on clean `v91` reports rule 17 for `quickscale_backups_restore` raising `BackupConfigurationError`; reconcile the exception handling with the owning command contract. (found in SA563)
- Same-uid replacement windows remain after SA586 at the post-check path/name actions in `_generation_stale._marker_matches_at`, `_generation_stale_cleanup._revoke_marker_path`/`_revoke_marker_at`, `_generation_private._unlink_owned`, `_create_private_directory`, `_install_fifo_copy`, and the `.quickscale` merge and empty-target `rmdir`; outside the cooperative lock contract, not blocking. (found in SA586)
- Replacement admission accepts a changed same-name volume's later creation stamp as proof of an interrupted reset; the B delivery narrows the claim to that replacement's own labels, storage and database identity rather than continuity with the recorded cluster. A durable reset authorization remains a follow-up only if a between-run same-checkout replacement must be refused rather than adopted. (found in SA511b)
- Older CLI E2E workflow nodes reuse one durable Compose owner namespace across temporary checkouts; fixture cleanup removes Docker resources but not the owner record, so a later apply from a different checkout can be refused. (found in SA511b)

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 above.

**Coverage limits.** Units not `complete`: arch `operability-cost-and-capacity`,
`frontend-interaction-a11y` (sampled); tech III, V, VII, X (sampled); coherence modules
B C D G M O R S(pending) T V, cli D E J K O R T, django-commands J, http E F H I K S T V, ui A M O P
Q R, generated L O R, deployment B, validation M N, release U, adoption R. Continuation run: none
scheduled; SA476 covers the changed migration seams; release/U remote approval and provenance remain.
Hosted behavior and both site configurations need same-basis evidence.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run python scripts/roadmap_tool.py check` and
`poetry run python scripts/roadmap_tool.py sync --check`; the controls run as
`poetry run pytest scripts/test_roadmap_tool.py -q -o addopts= --no-cov`.
Roadmap tool: `ready [--json]` reports track readiness; a track is in progress while its worktree has
uncommitted changes or commits the base branch lacks, or its state row records progress;
`check-audits` checks audit and roadmap finding links; `sync` writes the board.
