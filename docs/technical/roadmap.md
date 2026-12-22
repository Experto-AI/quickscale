# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis · 2026-12-18 · all three runs partial
>
> - deep-architectural-audit v13 · `arch-audit/v12` · `a17da88c6` clean
> - deep-technical-audit v10 · `tech-audit/v7` · `46c4ce7e9` plus the architecture report
> - deep-coherence-audit v5 · `coherence-audit/v3` · `7e89c9ce8` plus the §1 working-tree manifest
>
> Open work since 0.90.0. Keep closure evidence in the audits and one line per delivery in the [changelog](../../CHANGELOG.md).

## Goal and finish line

1. Ship the confirmed audit fixes and their prerequisites on `v91`. Prevent loss of the last complete backup, misleading recovery or deployment success, and promotion of unverified files.
2. Prove the intended project receives each upgrade. Rehearse both migrated site shapes from SA573 and check rendered behavior, including overrides.
3. Cover 3 architectural, 22 technical and 24 coherence items, including nine decided rules, plus independent guard gap 77. Each finding stays open until its last required slice passes.
4. Close on one verified candidate. The merge study and broader continuation passes remain optional.

**Invariants kept:** frozen module migration history (schema changes append migrations); immutable
backups; the server's string form-payload contract; the recorded one-organization/no-ordinary-switcher
SaaS policy; existing operator gates; user-owned theme edits preserved through adoption guidance.

**Not implied:** no release date, new schema conversion, live purge authority cutover or supported scale
commitment. Earlier verification (the 0.90.0 closeout) is history, not evidence for these fixes. Audit
references identify source findings, not evidence that their proposed checks have passed.

## Rules

- **Sizing.** Apply the Adaptive operator guide's
  [canonical task classification](../../../adaptive/docs/guides/operator-guide.md#task-classification).
  - **Tier 1:** one low-risk concern within context fit (~10,000 lines read, ~2,000 lines changed /
    20 edit sites, five coupled elements). Medium risk excludes Tier 1.
  - **Tier 2-fast:** known targets, settled choices, explicit acceptance and credible checks with no
    environment-sensitive prerequisites.
  - **Tier 2-full:** bounded discovery and planning are needed (callers, failure paths,
    PostgreSQL/browser/Docker integration). Most queued work is here. This is not permission for an
    incompatible transition.
  - **Agent.** Deliver every task, Tier 2-full included, with Adaptive: its scouts cover the
    discovery and its plan covers the planning. The
    dispatch prompt makes the task's **Gate** line Adaptive's full gate, so the tier checks
    still run. A delivery merges back only after a clean review. A blocked cycle leaves its delta
    unmerged in the track worktree and records each open blocking finding (see **Review
    convergence**) in the task body as a closure criterion.
  - **No Tier 3 is queued.** Tier 3 work is not delivered by one Adaptive dispatch; a task
    that discovery pushes there is split under the risk stop rule, not escalated or abandoned.
    Ticket umbrellas with multiple slices are not executable tasks; dispatch
    one listed slice at a time. Tests, docs and generated output belong to the behavior they deliver.
- **Discovery preflight.** Verify the evidence mechanism on real inputs, merged prerequisites, exact file ownership and availability of required validation (tools, fixtures and environment) before implementation. Record reproducible baseline failures and separate their bounded repair or explicit prerequisite. Each executable ticket has concrete acceptance, bounded ownership and a credible gate.
- **Plan first.** A task marked **Plan first** must settle a design, contract or placement before
  code. It runs as two Adaptive cycles. The first is read-only: scouts gather the evidence and
  the session writes a **Plan** block into the ticket (files, steps, tests and stop conditions),
  then stops for review. The second implements from that plan. A choice that belongs to
  the user is never settled inside a plan; it goes to its own decision ticket. When the schedule
  gives the planning cycle its own ticket, merge the approved Plan block or link to its reviewed planning document into the implementation
  ticket before retiring the planning ticket. Recheck the plan against merged prerequisites
  before implementation.
- **Risk stop rule.** If discovery finds a serious data-loss, authorization or irreversible-transition
  risk, leave that mutation undone: deliver the bounded evidence or compatible part as this
  dispatch's slice and queue the rest as its own task. More files than the ticket names is not such
  a risk; deliver, or split under **Slice size**. A dispatch never stops empty-handed on discovery
  alone. Never relabel a high-risk change to fit this roadmap.
- **Never authorized by a ticket:** blind destructive conversion, rewriting frozen migration history,
  live purge/replay cutover, automatic history backfill, generic orphan deletion, or deletion of the
  only recoverable copy of data. Cleanup may delete only what it can prove it owns.
- **Slice size.** About 5 production files / 2 large modules. Decompose work exceeding this boundary before substantive implementation, with separate acceptance, gates and dependency edges for each independently mergeable slice. Each task names its files. Two tasks
  that share a production file run one after the other, even on different tracks. Exception:
  append-only step additions to the declaration's `contract_steps/<release>.yml` files are serialized at merge (rebase on `v91`
  first), not by dependency edges. The QST114/QST115 sizing notes carry the narrow form of this exception for their in-place
  declaration amendments.
- **Remove a copy, never only add a station.** A fix removes a duplicate or moves the fact to its
  owner. A new gate or parity test must retire or derive an existing copy, or name why generation is
  impossible. Ticket-scoped tooling carries an expiry and is deleted with its ticket.
- **Execution model.** Each task goes to an Adaptive session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload, and triages a ticket that stops under
  **Review convergence**. Release verification is branch-first: the hosted `verify.yml` run on the
  release branch is the authoritative release evidence and the local `make check` / release-tier
  commands are the pre-push filter ([validation policy](validation_policy.md#validation-tiers)).
- **Closeout.** Each task closes at the gate its **Gate** line names, from the `change`/`task` tiers
  in [validation policy](validation_policy.md#validation-tiers); a generator-template change adds a
  generated-project lane, not the release tier. The release gate runs hosted as the `verify.yml`
  run on the release branch — the authoritative release evidence, with `make check-release`
  locally as the pre-push filter — and runs only in the release ticket and
  on a task that touches shared build, CI or test infrastructure. A task's tests, docs, operator/user guidance, guard updates, audit
  reconciliation and one CHANGELOG line are part of that task.
  A delivery's closure, leads and board sync go in its own merge commit; do not add standalone
  sync-board commits.
- **Ticket IDs.** Ticket IDs stay allowed only in the roadmap, the audits, `docs/planning/`, commit
  messages and branch names. Tool self-tests may carry explicit detection examples. Preserve immutable
  contract IDs and their identity-bearing references, including fixtures that exercise those IDs.
  Other code, test data and shipped prose use behavior names or a version/date. The sweep checks
  uppercase, lowercase and IDs inside names with underscore or hyphen separators. List any identity exception by exact
  location and value, with its compatibility reason, in [ticket-ID exceptions](../planning/ticket-id-exceptions.md).
- **Threat model.** Every task's default threat model is
  [decisions.md § Operating Scale](decisions.md#operating-scale): one operator, one lifecycle
  command at a time, one web service; an interrupted command fails loudly, never loses the only
  copy of data, and its re-run continues or names the manual step. A task states a **Threat
  model** line only to name the in-model actors beyond the operator that its acceptance
  exercises (web visitors, bots, provider retries, default-on scheduled jobs). Adaptive's review
  treats a scenario outside that model as a known limit, not a blocker. Delivery never widens the line; adding an
  actor outside Operating Scale is a user decision recorded in `decisions.md`.
- **Review convergence.** A review finding blocks only when it is a scenario inside the ticket's
  scope and **Threat model** and comes with a control that fails on the delivered tree. A finding
  about code the delivery added to answer an earlier finding blocks only on the same terms. A
  finding that needs an actor or failure chain outside Operating Scale is a known limit: it is
  neither a closure criterion nor a pending lead.
  Every other finding is a pending lead or a new deferred task, never a closure criterion. A ticket that
  ends two Adaptive cycles without a clean round, counted across dispatches, salvages and
  resumes, stops: the next dispatch is the user's triage of each open finding (keep, defer or
  drop), never another review cycle before that triage. After the triage is recorded in the ticket, the ticket gets
  one more cycle for the kept findings; if that cycle also ends unclean, it stops for triage again.
  Merge each slice when it reviews clean instead of holding it for a later cumulative review.
- **Pending leads.** A non-blocking issue a task discovers is recorded under Deferred and monitored
  in the roadmap that holds the task, as `- <lead> (found in <ID>)`; it does not grow the task's scope.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| Operating scale (2026-12-18, user decision) | [decisions.md § Operating Scale](decisions.md#operating-scale) | One owner or a small coordinated team; one operator, one lifecycle command at a time, one web service. SA524 and QST28 dropped; SA445, SA446, SA447, SA457 and SA628 cut to watches; SA618's writer-mechanics criteria dropped; arch `recovery-lifecycle-protocol-unowned`, `project-recovery-admission-procedural` and tech `backup-prune-races-rollback-pin`, `restore-retry-cannot-clear-after-unresolved-attempt` accepted as known limits. |
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation watch. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |
| bap-web properties (2026-11-12) | design-system § 7 Open | Stays a project-owned app on the kit partials, not moved into `listings`. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md), user decision | Package and label slices N2–N13 wait for the migration release after M5 and block nothing; the two sites get a second, mechanical pass for them (N15). |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Module extension model (2026-11-14) | [extension standardization](../planning/module-extension-standardization.md), user decision | Four surfaces: settings, templates, base classes, one behavior mechanism. Behavior goes through a per-module `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION`; events go through post-commit signals; provider swaps are a `get_backend()` method. Each `module.yml` declares `extension_surfaces`. Only notifications migrates now; other modules migrate when a real project needs the extension point. No hook registry. |
| Kit shell ownership (2026-11-15) | arch `kit-runtime-in-user-owned-files`, coherence `view-as-banner-coverage` | The kit owns the page-shell wiring through `{% qs_shell_head %}` / `{% qs_shell_scripts %}` and a `quickscale_ui.settings` import; user files keep one-line references. The shell renders the VIEW-AS banner once (guarded so it is inert without orgs); module bases stop including it. |
| Contract step identity (2026-11-15) | arch `contract-step-identity-unbound` | A semantic change to an adopted step's check, targets or class needs a new ID; prose-only edits carry an explicit reviewed marker. Existing IDs stay stable; reissue only where a replay proves a silent rewrite. Superseded in part (2026-12-16): identity is `<release>/<name>` per [decisions.md § Contract Step Identity](decisions-upgrades.md#contract-step-identity); the new-step and prose-marker rules stand. |
| Logging and report redaction (2026-11-15) | arch `log-redaction-absent`, tech `kit-report-sink-unthrottled-unredacted` | One policy: a report-field allowlist plus a shared redaction filter at the formatter boundary; no full URL, query token or email address in logs. |
| Tenant M2M through tables (2026-11-15) | arch `tenant-m2m-through-unprotected` | Derive the classification from relation endpoints now (SA421). The database protection is a one-way schema change and waits for the migration release (MIG) so the tables migrate once; see Deferred and monitored. |
| Module names in core and kit (2026-11-17) | coherence `core-module-name-references`, arch `core-holds-module-vocabulary` | Audit option (c), hybrid: the restore gate becomes an explicit restore-request parameter (as `decisions.md` already says) and `module_architecture.md` is amended to agree; the purge-journal predicate becomes a capability its consumers declare through the existing registrar; storage imports and the backup-connection env names stay as listed rule 37 exceptions until storage exposes a capability. Env-var names are unchanged; the remainder is tracked under Deferred and monitored. |
| Recovery authority (2026-11-17, user decision) | arch `media-ownership-unmodeled` option 1, tech watch `lifecycle-lease-host-local` | Restore in Railway and locally and copy production to staging or local. Apply the union of the verified target, artifact, retained-report and reachable source histories so restores preserve known purges. The target lifecycle lease is a PostgreSQL advisory lock. SA339 still covers media identity and retention authority. |
| Database-loss recovery | [Disaster recovery policy](decisions-recovery.md#backup-artifact-format-f5--m10), arch `purge-history-shares-database-fate` | Restore takes priority. The explicit, typed lost-source acknowledgement permits restore with the purge history that survives. After total loss, data purged after the available recovery point may return. Per-purge storage is optional. Recovery plans use frequent backups plus captures after completed organization purges. |
| Interrupted restore | [Interrupted restore recovery](decisions-recovery.md#backup-artifact-format-f5--m10), tech `restore-marker-wedges-deploy-after-failed-pg-restore` | Operator-run diagnostics reconcile proved-safe outcomes. Unresolved outcomes keep deployment blocked. |
| Public forms notifications | [Notifications Contract](decisions.md#notifications-contract), coherence `post-commit-send-failure-status` | Keep best-effort delivery and the API status behavior. The page says the submission was saved and whether the submitter needs to act. |
| Restore retry discharge (2026-11-19, team answer) | tech `restore-retry-cannot-clear-after-unresolved-attempt` | A fully successful restore under the lease discharges earlier unresolved attempts: it records them `superseded`, bound to an earlier `started_at` and the held lease generation. `quickscale_orgs_reconcile_restore --clear` keeps refusing them. |
| Restore-attempt outcome vocabulary (2026-11-19, user decision) | arch watch `restore-attempt-outcome-untyped`, arch hand-off | One outcome constant in code; the column stays a plain `CharField` with no migration. Typed choices wait for MIG. |
| Public list tie-break (2026-11-19, user decision) | tech `public-list-pagination-non-unique-order`, tech hand-off | Not fixed: publish timestamps carry sub-second precision. Revisit if a seed or bulk import writes equal timestamps; then add `-pk` in the two page views (no migration). |
| Rule 17 preview (2026-11-19, user decision) | coherence gap 60, question 12 | A read-only default run that reports what the write flag would remove satisfies rule 17; the checker flags a flag-selected write mode with neither a read-only default nor `--dry-run`. The report keeps exit 0. |
| DR state directory name (2026-11-19, user decision) | coherence `core-module-name-references`, gap 61 | Now: rule 37 reads path-segment literals and lists the three `.quickscale/backups/` sites as exceptions. Later: move DR state to a core-owned directory (SA478, Out of scope). |
| Recovery lifecycle (2026-11-19, user decision) | arch `recovery-lifecycle-protocol-unowned` option 3 + first step | No erasure obligation is recorded. Delete the legacy lease branches and retired journal write API and freeze the hook set by guard. D10 settles the account case: restores use the backup’s account data and keep organization-purge replay; the former SA483 per-account report returns only on a concrete requirement. |
| Operator access (2026-11-19, user decision) | arch `operator-authority-multi-path` option 2 + option 3 | Only the platform owner uses `/admin`. Scope activation requires the existing owner authorization in SaaS; outside that owner-only mode, any existing permitted staff path also requires membership. Each switch is audited; the SaaS staff check fails on non-superuser staff. D10 confirms owner-only access for both sites. The `operator_scope` seam is a watch. |
| Background work (2026-11-19, user decision) | arch `async-work-has-no-owner` option 3 | Accept the single service. Serve a maintenance 503 while the replay marker is set. D4 uses exclusive CLI or one-off-job restores with traffic drained for M5. The application maintenance response lands after release. Django 6 Tasks (DB backend) is the watch's promotion path. |
| Privilege mode (2026-11-19, user decision) | arch `privilege-mode-multi-decider` option 1 | One `runtime` decider and one privileged-command set; role sync moves to predeploy; the web launcher strips `DATABASE_URL` before starting the server. |
| Generated-project upgrades (2026-11-19, user decision) | arch `upgrade-path-manual-ledger` option 1 + retirement | DB URL/role selection, launcher env checks, dev-proxy routes and env-name reads move behind package calls (one line in the user file). Under D14, retire eligible checks older than the migrated v0.90 baseline after proving that baseline’s direct upgrade. A merge updater is a watch. |
| Parity gates (2026-11-19, user decision) | arch `parity-gates-instead-of-single-source` options 1 + 2 | Derive instead of pin wherever wave F touches a copy; one cleanup task (SA490); the "remove a copy" rule in Rules. |
| Media privacy (2026-11-19, user decision) | arch red flag (public media URLs) | D10 confirms both sites use public assets only for this rollout. Revisit signed URLs or a public/private storage split when a site plans its first private upload. The required generated lockfile closes the separate lockfile red flag. |
| Env-var naming (ENV) | naming plan G3, G4 | (1) Every QuickScale-defined variable uses `QS_`; `QUICKSCALE_*` is retired. (2) Database names use `_DB_`, never `_DATABASE_` (URLs are `*_DB_URL`). (3) Module variables are `QS_<MODULE>_*`, module name as in its package. (4) Only platform-provided names are exempt; today only `DATABASE_URL`. No fallback reads of old names. Repo-internal names (tooling env vars, shell and private constants) use `_QS_*` (2026-11-07). |
| Migration hazard placement (2026-11-29, user decision) | [project migration procedure](project_migration_procedure.md) | Keep all seven deferred slices after release; no slice moves before migration. Each hazard keeps its recorded avoiding workflow: (1) reconcile experto's desired state and regenerate wiring first, verify the new modules' routes and migrations, and preserve the pending recovery; (2) verify effective Auth routes and rendered metadata on the migrated fixture, keep both sites' direct allauth mounts, and escalate any alias the canonical resolver cannot support; (3) drain traffic and use exclusive maintenance for restore drills, with no live restore without a supported route and proved artifact and target; (4) use apply or update on a clean committed checkout, avoid removal, settle a pending journal or recovery instead of discarding it, and check apply/deploy admission or the recovery record rather than `quickscale status` for a pending apply recovery; (5) inspect effective forms field definitions and reserved names after seeding, adopt `/forms/api/contact/submit/`, and exercise the contact POST; (6) verify adoption witnesses and package proof at the owning seam and record any stale witness; (7) treat any restore as an operator-gated step with a chosen supported route and a proved artifact and target, and do not use the routed command as a fixture shortcut. |
| Migration recipient and swap (2026-12-05, user decision) | [project migration procedure](project_migration_procedure.md#1-binding-rules) | Every migration builds a fresh recipient from the candidate in `~/code/<site>-v<release>`; the donor stays read-only. After the maintainer approves Phase 4 the agent swaps: donor renamed to `~/code/<site>-pre-v<release>` as an untouched backup, recipient renamed to `~/code/<site>`, the donor's history fetched from the backup and merged into the recipient's own repository (`-s ours --allow-unrelated-histories`, never a moved `.git`, so `quickscale update` keeps its subtree evidence), and `quickscale update` proven on the result. Module-only upkeep afterwards stays the in-place Maintenance route. experto-ai-web moves into a recipient inside SA599. |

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
| D2 (A) · Project recovery | Apply, update, remove and deploy share locked admission against unfinished work. Each operation keeps its own recovery record and continuation rules. Reaffirmed 2026-12-13 (user decision): no shared recovery record. |
| D3 (A) · Forward restore | Use an empty replacement or prove the existing target compatible before any destructive step. Refuse incompatible targets before replacing data. |
| D4 (A) · Restore execution | Drain ordinary traffic for M5. An operator runs the restore through the CLI or a scoped one-off job. Confirm previous writers have terminated before retrying. Automatic writer fencing is not planned (Operating Scale, 2026-12-18). |
| D5 (B) · Backup retention | Narrowed 2026-12-18 by Operating Scale: operator guidance, not an enforced boundary. Suspend scheduled retention and do not prune or change pins while a restore runs; the shipped exclusive catalog boundary stays. Concurrent per-artifact claims are outside the adopted design. |
| D6 (A) · Release promotion | Build once, install and verify the exact distribution files, confirm those files on TestPyPI, then promote them to PyPI. Preserve the documented manual production-only path with exact-file verification and its existing approval. |
| D7 (A) · Anonymous Auth metadata | Serve titles and explicit noindex for anonymous sign-in, sign-up and account recovery. |
| D8 (A) · Readiness | Check the prerequisites for the configured service, including the database cache table when that backend is selected. Process liveness remains independent. |
| D9 (A) · Billing dashboard | Wire both existing controls. Open the Stripe portal for management and allow direct cancellation in QuickScale with the existing permission and confirmation rules. |
| D10 · Site policy | Both sites use owner-only admin and public assets only. Expiring links and separate private storage are future options if a private-media use case appears. Restore account data as held in the available backup, with no maximum data-loss window required and no account-erasure replay requirement. Continue replaying verified organization-purge history under the existing policy. |
| D11 (A) · Notifications disable | Preserve configured provider settings while disabling QuickScale sends. |
| D12 (A) · Bodyless JSON actions | Accept an absent body and validate supplied content through the shared JSON policy before mutation. |
| D13 (A) · CLI exit codes | Return 1 for underlying command failure and preserve the original status in redacted diagnostics. Reserve 2 for QuickScale usage errors. |
| D14 (C) · Direct upgrade floor | Support direct upgrades from the migrated v0.90 baseline only. Document the intermediate migration or adoption path for older projects, including v0.89. Keep historical adoption evidence as readable legacy ids (narrowed by [decisions.md § Contract Step Identity](decisions-upgrades.md#contract-step-identity)) and retire only obsolete active checks after proving the supported path. |
| D15 (A) · Apply checkpoints | Keep existing persisted IDs. The operator-run CLI's named stages re-observe their prerequisites when resumed, with no second workflow ledger. |
| D16 · Release scope (2026-12-18) | Require audit repairs and prerequisites for v0.91. Exploratory work is optional. This sets the release scope. D1 still determines how sites receive a change. |
| D17 · Combined restore (2026-12-18) | Keep catalog-backed database replacement in the combined CLI. Reuse verified relinking and stop for manual reconciliation if completion cannot be proved. Exported reports retain their independent route. |
| D18 · Module selection (2026-12-18) | Support `quickscale plan --add blog` inside a project and keep `quickscale plan --add` for interactive selection. Both lead to the same plan and separate apply. |

## Schedule and parallel execution

Work integrates into local `v91`. Follow the existing `develop` handoff for authorized remote verification.
The two migrated sites are the baseline. “Before publication” includes rehearsal before any further
site adoption. Deliver sealed modules through update, packages through the supported upgrade and
user-owned changes through reviewed site patches. No ticket authorizes a live operation.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| QST82 | Establish journal-independent installed proof | 1 | — | Required |
| QST102 | Bound DR execute command complexity | 3 | — | Required |
| QST105 | Compact Railway project and deploy entrypoints | 3 | QST102 | Required |
| QST83 | Establish declaration compatibility and marker identity | 4 | QST82 | Required |
| QST84 | Implement installed-module evidence | 4 | QST83 | Required |
| QST85 | Unify installed-module applicability | 4 | QST84 | Required |
| QST86 | Implement verified package-call evidence | 4 | QST85 | Required |
| QST87 | Implement managed-region evidence | 4 | QST86 | Required |
| QST88 | Prepare structured-evidence gate shapes and identity | 4 | QST87 | Required |
| QST64 | Activate structured evidence after gate/runtime parity | 4 | QST88 | Required |
| QST112 | Dockerfile frontend regions and copy successor | 3 | QST64 | Required |
| QST113 | Compose frontend region and install successor | 3 | QST64, QST112 | Required |
| QST81 | Withhold fresh sealed-module credit until proof | 3 | QST64 | Required |
| QST19 | Restore hosted and publish vintage verification | 4 | QST64 | Required |
| QST47 | Guard ordinary settings reads in Blog and Billing | 2 | QST64, QST81 | Required |
| QST60 | Move Storage inventory transaction scope into support | 3 | QST64, QST81 | Required |
| QST76 | Compact staged vintage gate core | 4 | QST19 | Required |
| QST97 | Replace Blog routable-slug witness | 2 | QST64, QST81, QST47 | Required |
| QST67 | Check build integrations at owned boundaries | 3 | QST112, QST113 | Required |
| QST98 | Compact step-class vintage gate core | 4 | QST76 | Required |
| QST58 | Normalize Analytics and Auth flags | 2 | QST47 | Required |
| QST99 | Compact emission vintage gate core | 4 | QST98 | Required |
| QST106 | Bound Apply state and admission owners | 3 | QST81, QST105 | Required |
| QST89 | Normalize Backups flags | 2 | QST58 | Required |
| QST75 | Normalize CRM and Forms flags | 2 | QST89 | Required |
| QST90 | Normalize Listings and Notifications flags | 2 | QST75 | Required |
| QST65 | Pilot Forms module successor | 1 | QST64, QST75, QST81 | Required |
| QST59 | Normalize Orgs and Social scalar reads | 2 | QST90 | Required |
| QST91 | Normalize Storage scalar reads | 2 | QST59, QST60 | Required |
| QST92 | Activate universal scalar reader enforcement | 2 | QST91 | Required |
| QST93 | Issue Social and Notifications successors | 1 | QST65, QST92 | Required |
| QST94 | Issue Analytics and Orgs successors | 1 | QST93 | Required |
| QST95 | Issue Backups successors | 1 | QST94 | Required |
| QST96 | Issue Billing and Blog successors | 1 | QST95 | Required |
| QST100 | Issue remaining Forms successor | 1 | QST96 | Required |
| QST114 | Deliver analytics reader as managed asset | 1 | QST81, QST98, QST106, QST113 | Required |
| QST115 | Compose CSP behind package call | 1 | QST114, QST100, QST64, QST81 | Required |
| QST109 | Bound Blog and Listings publication helpers | 2 | QST64, QST81, QST97, QST96 | Required |
| QST66 | Prove the browser actually consumes analytics configuration | 1 | QST100, QST114, QST115, QST113 | Required |
| QST110 | Compact Blog service owner | 2 | QST109 | Required |
| QST107 | Compact Apply context owner | 1 | QST106 | Required |
| QST111 | Bound Orgs publication marker complexity | 2 | QST110, QST94 | Required |
| QST108 | Compact contract vintage owners | 1 | QST85, QST81, QST107, QST100, QST66 | Required |
| QST71 | Verify the combined v0.91 candidate | 1 | QST112, QST113, QST82, QST83, QST84, QST85, QST86, QST87, QST88, QST64, QST81, QST47, QST97, QST60, QST19, QST58, QST89, QST67, QST76, QST98, QST99, QST75, QST90, QST59, QST91, QST92, QST65, QST93, QST94, QST95, QST96, QST100, QST114, QST115, QST66, QST102, QST105, QST106, QST107, QST108, QST109, QST110, QST111 | Required |
| QST72 | Continue the architecture audit | 1 | QST71 | Optional |
| QST74 | Continue the coherence audit | 2 | QST71 | Optional |
| QST73 | Continue the technical audit | 3 | QST71 | Optional |
| QST29 | Evaluate three-way merging of site-owned files | 4 | QST71 | Optional |

A dash means no open prerequisite. Each wave is a feasible set of concurrent deliveries, with no global barrier.
Run one delivery per track, skip blocked work only after reordering and syncing, and serialize merges.
Track 1 and Track 3 preserve their active deliveries. Track 2's browser-evidence plan is reviewed, with its slices QST114 and QST115 queued on Track 1, while the archived settings checkpoint waits; Track 4 proceeds to QST83; the build-evidence plan is reviewed and its slices are scheduled on Track 3. The reviewed structured-evidence design is linked from the slice tickets. Each separately scheduled planning cycle delivers a reviewed plan, with explicit implementation slices linked from the corresponding ticket before implementation starts.
Run shared validation on the merged baseline.

### Track board

| Track | Before migration | Before publication | After release |
|---|---|---|---|
| 1 | — | QST82 → QST65 → QST93 → QST94 → QST95 → QST96 → QST100 → QST114 → QST115 → QST66 → QST107 → QST108 → QST71 | QST72 |
| 2 | — | QST47 → QST97 → QST58 → QST89 → QST75 → QST90 → QST59 → QST91 → QST92 → QST109 → QST110 → QST111 | QST74 |
| 3 | — | QST102 → QST105 → QST81 → QST60 → QST112 → QST113 → QST67 → QST106 | QST73 |
| 4 | — | QST83 → QST84 → QST85 → QST86 → QST87 → QST88 → QST64 → QST19 → QST76 → QST98 → QST99 | QST29 |

```text
         Before migration                Before publication     After release
Track 1: — ► QST82 → QST65 … QST71 ► QST72
Track 2: — ► QST47 → QST97 … QST111 ► QST74
Track 3: — ► QST102 → QST105 … QST106 ► QST73
Track 4: — ► QST83 → QST84 … QST99 ► QST29
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | QST82 | in progress in `quickscale-wt-track1` (dirty tree) | yes: resume note `61136074ecdb68c250cac9e69cc17427168c0cc3` | task + vintage + focused fixtures + sealed Forms/journal-removal controls | after a clean review of `588a16924dd95d2e5f51b4ec5a3ca533df9e929f..HEAD`, serialized queue | — |
| 2 | QST47 | in progress in `quickscale-wt-track2` (dirty tree) | no: parked checkpoint `archive/QST47-settings`, deferred until QST64 lands (see QST47 body) | task + `make check-module-conventions` + Blog/Billing settings tests | clean review in queue | QST64, QST81 |
| 3 | QST102 | in progress in `quickscale-wt-track3` (dirty tree) | yes: no open dependency | task + DR command suite + `make quality` | clean review in queue | — |
| 4 | QST83 | no: QST82 | — | task + vintage + focused reader/gate fixtures | clean review in queue | QST82 |

The state cells describe eligibility. Recheck Git status and gates after each handoff. A parked
checkpoint reserves its track until its commits are preserved on an archive branch and the track
is clean on the integration baseline. Restart the parked delivery's review from the merged
prerequisite changes before resuming it.

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| QST82 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 1 | — | B |
| QST102 | confirmed baseline quality gate | 2-full | 3 | — | B |
| QST105 | confirmed baseline quality gate | 2-full | 3 | QST102 | C |
| QST83 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST82 | D |
| QST84 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST83 | E |
| QST85 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST84 | F |
| QST86 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST85 | G |
| QST87 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST86 | H |
| QST88 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST87 | I |
| QST64 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST88 | J |
| QST112 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · gaps 94 | 2-full | 3 | QST64 | M |
| QST113 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · gaps 94 | 2-full | 3 | QST64, QST112 | N |
| QST81 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 3 | QST64 | K |
| QST19 | arch `upgrade-path-manual-ledger`, coherence `vintage-check-discovery` · gaps 100 | 2-full | 4 | QST64 | K |
| QST47 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST64, QST81 | L |
| QST60 | coherence `command-off-refusal-and-atomic` · gaps 99 | 2-full | 3 | QST64, QST81 | L |
| QST76 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST19 | L |
| QST97 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 2 | QST64, QST81, QST47 | M |
| QST67 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · gaps 94 | 2-full | 3 | QST112, QST113 | O |
| QST98 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST76 | M |
| QST58 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST47 | N |
| QST99 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST98 | N |
| QST106 | confirmed baseline quality gate | 2-full | 3 | QST81, QST105 | P |
| QST89 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST58 | O |
| QST75 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST89 | P |
| QST90 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST75 | Q |
| QST65 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST64, QST75, QST81 | Q |
| QST59 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST90 | R |
| QST91 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST59, QST60 | S |
| QST92 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST91 | T |
| QST93 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST65, QST92 | U |
| QST94 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST93 | V |
| QST95 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST94 | W |
| QST96 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST95 | X |
| QST100 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST96 | Y |
| QST114 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · gaps 94, 90 | 2-full | 1 | QST81, QST98, QST106, QST113 | Z |
| QST115 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · gaps 94, 90 | 2-full | 1 | QST114, QST100, QST64, QST81 | AA |
| QST109 | confirmed baseline quality gate | 2-full | 2 | QST64, QST81, QST97, QST96 | Y |
| QST66 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · gaps 94, 90 | 2-full | 1 | QST100, QST114, QST115, QST113 | AB |
| QST110 | confirmed baseline quality gate | 2-full | 2 | QST109 | Z |
| QST107 | confirmed baseline quality gate | 2-full | 1 | QST106 | AC |
| QST111 | confirmed baseline quality gate | 2-full | 2 | QST110, QST94 | AA |
| QST108 | confirmed baseline quality gate | 2-full | 1 | QST85, QST81, QST107, QST100, QST66 | AD |
| QST71 | v0.91 release decision and validation policy | 2-full | 1 | QST112, QST113, QST82, QST83, QST84, QST85, QST86, QST87, QST88, QST64, QST81, QST47, QST97, QST60, QST19, QST58, QST89, QST67, QST76, QST98, QST99, QST75, QST90, QST59, QST91, QST92, QST65, QST93, QST94, QST95, QST96, QST100, QST114, QST115, QST66, QST102, QST105, QST106, QST107, QST108, QST109, QST110, QST111 | AE |
| QST72 | partial audit continuation under §3c | 2-full | 1 | QST71 | AF |
| QST74 | partial audit continuation under §3c | 2-full | 2 | QST71 | AF |
| QST73 | partial audit continuation under §3c | 2-full | 3 | QST71 | AF |
| QST29 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST71 | AF |

Railway submission and project identity converge on deploy,
while backup retention, DR reporting and public pages use distinct fixtures. Apply, update and
deploy share the dual reader. The local gate and installed proof meet before enforcing new
obligations. The design for structured evidence can be reviewed during the installed proof work;
implementation waits for that merged proof. Manifest and module-vintage compaction preserves
existing gate behavior before new obligations are enforced. Hosted binding restoration still
follows QST64, and the final compaction checks the combined reduction after QST19.
The Storage inventory command fix uses the new scoped delivery proof and precedes the final
settings sweep so Storage changes are serialized. Build integration uses structured host evidence
and a reviewed plan. The browser delivery retains its module-successor prerequisite. The confirmed baseline quality repairs are required deliveries, scheduled against shared owners and structured evidence where module changes require it. QST71 joins
every required delivery. The optional passes use that fixed candidate. These are the complete
task dependencies.

### Ownership and merge coordination

- Track 1 owns project identity consumers, adoption writers, installed proof and release closeout.
  Track 3 owns `_state.py` and the apply tests. QST63 proved sealed delivery inside the journaled Forms update finalization, and QST82 supplies the journal-independent proof for Track 4’s evidence slices. The proof lives at a core-owned seam callable by the CLI without a core-to-CLI dependency. Track 1 then issues successors starting with QST65.
  QST114, QST115 and QST66 follow the reviewed browser-evidence plan from the structured-evidence design.
- Track 2 owns baseline repairs, the project resolver, public pages and module conventions.
  Track 1 owns `_context.py`.
  The consolidated readers in `_vintage_manifest.py` and `_vintage_module_vintages.py` keep
  their gate interfaces and semantics stable after QST78. The final settings sweep feeds QST65.
- Track 3 owns manual staging, retention, recovery commands and apply retries.
  Keep publication fixtures separate from Track 4’s hosted workflows. Use the shared provider
  outcome rules in the implementation contract's step-14 paragraph. QST60 owns the Storage command/support and command convention
  guard, including a scoped Storage delivery declaration. QST112 and QST113 own the build templates
  and their zone check after QST64, and QST67 proves the built image. QST81 gates every
  sealed declaration at the fresh-project credit writer before QST47, QST60 or QST65 ships one.
- Track 4 owns Railway, module selection and guides, CI and vintage gates, Social
  savepoints, and the optional three-way merge study. Track 1 owns `deployment_commands.py`.
  The [reviewed structured-evidence design](../planning/structured-evidence.md) governs the ordered evidence slices. QST76, QST98 and QST99 own staged, class and emission compaction after QST19.
  Plan blocks are distinct roadmap edits serialized at merge.
- Track N uses `wt-trackN` at `../quickscale-wt-trackN` for N from 1 through 4. Keep databases,
  fake remotes, build output, ports, Compose projects and browser profiles isolated. Never read a
  sibling's mutable output. Use merged fixtures and serialize shared integration checks.
- Resolve newly discovered write overlaps before dispatch. Serialize append-only declaration
  entries, generated docs, audit notes, board edits and CHANGELOG lines at merge. Track 1 reconciles
  shared records at closeout. Retire delivered rows and incoming references in both tables together.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v91`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively. When a ticket retires a slice, its commits stay on
an `archive/<id>-<slice>` branch, and only then may the track checkout move to the integration branch.
The same handoff applies when a whole delivery is parked by user triage: preserve its checkpoint
and review base, record the archive reference in its body, and resume the full delta from that
checkpoint. Merge the integration branch `v91` into the track checkout and resolve there. Explicitly record the remaining authorized review-cycle budget before dispatch; if exhausted, obtain recorded triage first. Recheck
prerequisites and write ownership, run the roadmap consistency suite and the task's focused checks.
Merge only the reviewed delivery through the serialized queue, then update the track states.

## Work

Files identify the starting ownership. Read the matching audit evidence and inspect current callers
before editing. Every task includes focused regression tests, guard and guidance updates, a changelog
line and audit reconciliation. Planning-only tickets close with the approved Plan block and roadmap
controls; the corresponding implementation delivers the tests, guidance and changelog.
Delete delivered bodies and schedule rows at merge. New IDs use QST.
Track 2 maintains the roadmap tool. Emitted ID cleanup stays with N11.

**Baseline quality controls.** `make quality` on the integration baseline identified 13 blocking complexity functions, 12 oversized production files, two unused admin parameters and one duplicate slug save block. Independent extraction repairs address four complexity findings; the subsequent scan confirms nine remaining complexity findings and 22 total blocking findings after moving artifact metadata and integrity reads to their existing owner (the report and completeness owners are now below 800 lines). QST102 and QST105–QST111 own the remaining confirmed quality failures, with module source changes gated by QST64 and QST81. Reproduce each finding on its merged prerequisite and record the per-slice gate evidence. The Blog active-content test retains its failing witness until QST97 replaces it; this known baseline failure cannot be credited as green release evidence. Reproduce the baseline failure on the merged prerequisite and record it with the gate result; existing closure and user-triage rules apply if a named gate remains red.

**Adoption during delivery.** Before QST64, satisfy the existing vintage gate with scoped structured
evidence. Preserve per-module coverage and the ban on fresh embedded text checks. If no existing
proof fits, separate that declaration and hold its merge for QST64. Re-evaluate the list of
successors against the merged release file. Keep the user action separate from installed proof.
See [ownership rules](decisions-upgrades.md#ownership-zones-and-contract-seams).

**Gate key.** Run `make check-change T=<path-or-node>` for each correction. Task means
`make check-task`. Vintage adds `make check-project-contract-vintage`. Release means
`make check-release` and the authorized hosted verification under the validation policy.
Roadmap controls are the commands in References. Infrastructure changes always invoke the release
policy. The default threat model in Rules applies throughout.

### Track 1 — Identity, upgrade evidence and release verification

- [x] **QST49 — Finish update adoption and reject stale finalization. Tier 2-full, Track 1.**

- [x] **QST50 — Finish deploy admission and confirmation. Tier 2-full, Track 1.**

- [x] **QST31 — Record outstanding installed module vintages. Tier 2-full, Track 1.**

- [x] **QST63 — Prove installed module delivery before credit. Tier 2-full, Track 1.**

- [ ] **QST65 — Pilot Forms module successor. Tier 2-full, Track 1.**
  Before publication. **Scope** Issue the Forms public-page metadata successor (order 248); keep custom form actions explicit; inventory module-only orders 230–238, 241, 242, 245 and 247–249 by actual applicable module for subsequent batches; reserve mixed 244 for analytics.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** On both migrated shapes stale, absent, interrupted and sealed cases obey proof; internal rename needs no host predicate, old aliases remain readable and repeat writes identical. Record order-to-module map and remaining slice ownership.
  **Dependencies** QST64, QST75, QST81.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST66 — Prove the browser actually consumes analytics configuration. Tier 2-full, Track 1.**
  Before publication. **Scope** Final activation slice under the [reviewed browser-evidence plan](../planning/browser-evidence-plan.md): QST114 and QST115 deliver the managed reader and the CSP composer (QST115 issuing successors A/C/D); this ticket adds the stale-pair trigger, issues successor B2 and proves browser consumption.
  **Files** `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analytics.ts`, `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`, `quickscale_core/src/quickscale_core/generator/generator.py`, `quickscale_cli/src/quickscale_cli/commands/_context.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/tests/test_generated_csp.py`, `quickscale_ui/tests/test_generated_csp_browser.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`, `quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py`, `CHANGELOG.md`.
  **Acceptance** Render a custom shell and both migrated builds. An old build-time reader, missing DOM consumer or absent import stays pending even with correct settings. A working browser reads the configured host with CSP intact. Overrides survive. A deleted overrides file stays pending on B2 (which carries the overrides-export witness unchanged) even with pristine managed files. A recorded pair later lost or stale regenerates on plain no-delta `apply` through the stale-pair trigger added here. Script-tag and Vite-entry presence stay witnessed by the preserved `sa390`/order-126 readings; a stale built bundle alone is proved by the browser lane, not the ledger.
  **Dependencies** QST100, QST114, QST115, QST113.
  **Sizing** Final slice only: stale-pair trigger and B2 successor-declaration step, then browser-proof step, each green before the next, revalidating the plan against the merged QST64/QST81 interfaces first and serialized after build QST113 on the shared `generator.py`; split the proof lane as its own ticket before substantive implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + generated-project lane and browser CSP tests.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · guard 94, 90

- [ ] **QST71 — Verify the combined v0.91 candidate. Tier 2-full, Track 1.**
  Before publication. **Scope** Reconcile required merges, audit IDs and guard evidence. Refresh both migrated shapes and fresh installed wheel on one candidate. Record remaining watches, adoption actions and operator gates.
  **Files** `docs/technical/roadmap.md`, `CHANGELOG.md`, `docs/planning/post-release-update-evidence.md`.
  **Acceptance** All other required rows have evidence, including the two site plans. Re-run update twice, roles, routes, generated browser journeys, isolated DR recovery and simulated exact-file promotion. Record candidate SHA and green hosted run. No automatic publish or deployment.
  **Dependencies** All required rows listed in the schedule.
  **Sizing** Cross-environment verification on a fixed tree, without production effects.
  **Gate** Release + roadmap controls, module seals and installed candidate checks.
  why → v0.91 release decision and validation policy

- [ ] **QST82 — Establish journal-independent installed proof. Tier 2-full, Track 1.**
  Before publication. **Scope** Implement the Step 0 prerequisite in the [reviewed design](../planning/structured-evidence.md), rechecking A1–A8 with the merged QST63 interface.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_module_update_seal.py`, `quickscale_cli/src/quickscale_cli/commands/_module_update_finalize.py`, `quickscale_core/src/quickscale_core/contracts/adoption_verification.py`, `quickscale_cli/tests/commands/test_module_update_ownership.py`
  **Acceptance** Expose a core-owned proof callable by CLI without a core-to-CLI import. Persist or derive receipt from ModuleState version/commit/branch; use closed enumerated managed exceptions shared by writers and readers. Prove complete installed content on a clean committed project after journal removal without writes, accept LF and CRLF, reject stale/edited and genuinely older seals, preserve manual host actions and record the existing acknowledgement class and supported operator recovery.
  **Dependencies** Independent.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures + sealed Forms update and journal-removal controls.
  **Progress** Checkpoint `61136074ecdb68c250cac9e69cc17427168c0cc3` on `wt-track1`, not merged, green: focused sealed/ownership suites pass (82 passed); full gate incomplete (pre-existing blog witness + core conftest failures identical on base, cli workers crashed under parallel load, vintage passes). Two Adaptive cycles ended without a clean round.
  **Closure criteria** (1) Install binding across merges: preservation evidence derives from the actual receipt installation's ancestry, so an unrelated merge or a merge importing the receipt from another branch cannot authorize a pin edited after install, while genuine install images still prove. (2) Readable-deletion classification: a successfully read absent module prefix (worktree or staged, including an empty directory and a staged subtree object that cannot be read) is distinguished — absent is divergence naming both sides' mismatches, unreadable stays local-unreadable.
  **User triage (2026-12-22)** Keep both closure criteria for one further cycle: bind preservation to the actual receipt installation across merges, and classify readable deletions per side with both sides' mismatches named. No split, deferral or drop.
  **Resume** Read `git log -1 61136074ecdb68c250cac9e69cc17427168c0cc3` first. The next delivery reviews `588a16924dd95d2e5f51b4ec5a3ca533df9e929f..HEAD` as one delta, checkpoint included.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST93 — Issue Social and Notifications successors. Tier 2-full, Track 1.**
  Before publication. **Scope** Apply the Forms proof to Social and Notifications module-only orders 230, 231, 235 and 236; verify applicability and preserve any already delivered successor.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Each replaced predicate has immutable predecessor and explicit supersedes; stale and absent controls, sealed delivery and idempotent update pass on both migrated shapes. Custom host actions remain separate.
  **Dependencies** QST65, QST92.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST94 — Issue Analytics and Orgs successors. Tier 2-full, Track 1.**
  Before publication. **Scope** Apply the Forms proof to Analytics and Orgs module-only orders 232, 237 and 238; verify applicability and preserve any already delivered successor.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Each replaced predicate has immutable predecessor and explicit supersedes; stale and absent controls, sealed delivery and idempotent update pass on both migrated shapes. Custom host actions remain separate.
  **Dependencies** QST93.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST95 — Issue Backups successors. Tier 2-full, Track 1.**
  Before publication. **Scope** Apply the Forms proof to Backups module-only orders 233, 241, 242 and 245; verify applicability and preserve any already delivered successor.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Each replaced predicate has immutable predecessor and explicit supersedes; stale and absent controls, sealed delivery and idempotent update pass on both migrated shapes. Custom host actions remain separate.
  **Dependencies** QST94.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST96 — Issue Billing and Blog successors. Tier 2-full, Track 1.**
  Before publication. **Scope** Apply the Forms proof to Billing and Blog module-only orders 234 and 247; verify applicability and preserve any already delivered successor.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Each replaced predicate has immutable predecessor and explicit supersedes; stale and absent controls, sealed delivery and idempotent update pass on both migrated shapes. Custom host actions remain separate.
  **Dependencies** QST95.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST100 — Issue remaining Forms successor. Tier 2-full, Track 1.**
  Before publication. **Scope** Apply pilot proof to Forms signed-time-token screening (order 249), preserving explicit host actions.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`.
  **Acceptance** Explicit supersedes keeps predecessor readable; stale and absent controls, sealed delivery and idempotent update pass on both migrated shapes.
  **Dependencies** QST96.
  **Sizing** One module and one successor.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST114 — Deliver analytics reader as managed asset. Tier 2-full, Track 1.**
  Before publication. **Scope** Deliver the managed reader mechanism in the [reviewed browser-evidence plan](../planning/browser-evidence-plan.md): emit the shipped implementation from its theme template source and manage its declaration pair, ship `frontend/src/analytics.ts` as the managed shim host import with the user-owned overrides file as the custom options surface, register the pair and the shim for managed tracking and regeneration and their destinations as managed in the vintage classifier, issue the manual successor for order 246 plus its managed-class companion in the same change, and reconcile orders 203/206/244 adoption prose plus the migration procedure's analytics sequence to the plan's one hand-create-first order by prose-only amendments with predicates byte-identical. Refused shim or declaration bytes stay untouched and unrecorded — capture records pair/shim paths only at candidate-shipped byte equality and otherwise excludes and pops at the funnel and apply's duplicate capture, resume-safe across an interrupted staged apply — until adoption.
  **Files** `quickscale_core/src/quickscale_core/project_state_hashes.py`, `scripts/_vintage_classes.py`, `quickscale_cli/src/quickscale_cli/utils/module_wiring_manager.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analytics.ts`, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/quickscaleAnalytics.ts.j2`, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analyticsOverrides.ts`, `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_core/src/quickscale_core/apply/steps/wiring.py`, `quickscale_cli/src/quickscale_cli/commands/_context.py`, `quickscale_cli/src/quickscale_cli/commands/_module_update_io.py`, `quickscale_cli/src/quickscale_cli/commands/_remove_plan.py`, `quickscale_cli/src/quickscale_cli/commands/_steps_stages.py`, `quickscale_cli/src/quickscale_cli/commands/_steps.py`, `quickscale_core/tests/test_react_theme_integration.py`, `quickscale_cli/tests/test_apply_command_extended.py`, `quickscale_devtools/src/quickscale_devtools/website_migration/constants.py`, `quickscale_core/tests/fixtures/emission_manifests.json`, `docs/technical/generated_file_ownership.md`, `docs/technical/project_migration_procedure.md`, `docs/technical/user_manual.md`, `docs/technical/generated_project_structure.md`.
  **Acceptance** Fresh generation records both managed hashes and apply/update regenerates shipped bytes, reporting a local edit as drift; first cutover replaces the declaration and shim only from known shipped bytes and refuses unknown bytes untouched and unrecorded (no managed hash entry, no drift baseline, pair recorded in the same run, registry parity green), with existing projects hand-creating the overrides file from the shipped template carrying the shipped export the manual successor's `contains` witness checks (custom option values pass; missing file or missing export refuses at admission) and hand-adopting the shipped shim before the first recording run, as part of the complete applicable pre-run commit (every order 203/206/240/244/250 non-deferable edit in the same clean tree including `.railway/railway.py` created when absent and one accepted order-240 Dockerfile copy alternative while order 240 is active — conforming build regions before admission once build successors are active in the candidate — pin proof current); the positive control replaces the shipped v0.90 declaration form, builds the generated project and proves a custom overrides option survives, alongside the distinct unknown-shim refusal control; the existing Apply regressions that prepend custom bytes to `analytics.ts` move that customization to the overrides file and keep asserting successful regeneration around it; a module-free v0.90 legacy project carrying the complete pre-run commit regenerates the pair on plain no-delta `apply` through pending-mechanical B1 routing exit 0 with the manual successor recorded (no bypass flags), and the refusal variants assert per command, per path and per route (shim-only: `apply` post-write refusal exit nonzero — staged route cursor rolled back to wiring with pair hashes only persisted, adoption-only route (no staged cursor) persisting the companion — `update` exit 0 with manual successor outstanding; declaration-only: both exit 0 with manual/companion recorded and declaration unrecorded until its hand-adoption rerun records its hash — module-free no-delta `apply` reaching capture through the unrecorded-managed refresh trigger added here, literal control asserting hash persists and credits unchanged), each shim variant followed by an adoption rerun recording the shim hash and manual token; removing analytics leaves the inert pair tracked and the build green; the hardcoded Vite entry and bundle output name are unchanged with the build control proving the bundle is emitted; the manual successor and managed companion together pass the staged vintage gate over every emitted destination in the same change, orders 203/206/244 predicates stay byte-identical while their prose sequences this cutover, and a no-preseed window fixture executes the plan sequence literally (complete pre-run commit → recording run exit 0 records companion, order 244 and manual successor → rebuild; refusal variant per command → adopt shim → rerun records), plus interrupted staged-`apply` fixtures (interrupt after wiring, retry with wiring skipped and refused shim still byte-identical and unrecorded, post-write refusal rolls cursor back to wiring, adoption rerun re-runs wiring and capture asserting both shim hash and manual successor token persisted; and interrupt after capture with adoption before retry, where the resume-time currency check re-runs capture before recording).
  **Dependencies** QST81, QST98, QST106, QST113.
  **Sizing** Authorized exception to the slice-size boundary (user decision 2026-12-21): writer, capture and resume plumbing are one refusal invariant that cannot merge independently without baselining refused bytes; shared-production-file serialization is enforced by the QST81, QST98 and QST106 dependencies (`_state.py` and `_vintage_classes.py` ordering, not merge-only coordination) plus the QST113 dependency serializing the shared declaration and guidance files after the build slices, and the classifier addition is a literal destination-set entry. The stale-pair refresh trigger is allocated to QST66, not deferred to discovery. In-place declaration amendments against other declaration tickets serialize at merge (rebase), as append-only additions already do; no ordering edges are added for them (user triage 2026-12-21).
  **Gate** Task + vintage + generated-project lane + managed-file/drift, emission-fixture and legacy-declaration positive/refusal controls.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · guard 94, 90

- [ ] **QST115 — Compose CSP behind package call. Tier 2-full, Track 1.**
  Before publication. **Scope** Compose CSP behind a package call in the [reviewed browser-evidence plan](../planning/browser-evidence-plan.md): add the facade composer, replace the raw settings sequence with one call while retaining the media and kit call lines, issue the activated-kind successors for order 244 and for the two legacy witnesses the composer form cannot preserve, retire the hand-reconstructed policy test helpers, and own the prose-only guidance transition (orders 203/206 and `project_migration_procedure.md`) from QST114's raw-sequence window instructions to the composer order, remaining predicates byte-identical.
  **Files** `quickscale_core/src/quickscale_core/runtime/_csp.py`, `quickscale_core/src/quickscale_core/runtime/settings.py`, `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/tests/test_runtime_settings_facade.py`, `quickscale_core/tests/test_generated_csp.py`, `quickscale_ui/tests/test_generated_csp_browser.py`, `quickscale_core/tests/fixtures/emission_manifests.json`, `docs/technical/design_system.md`, `docs/technical/project_migration_procedure.md`.
  **Acceptance** Booted headers are directive-identical across US/EU/self-hosted/disabled/blank-host/no-analytics shapes; the kit hash remains the only inline-script allowance and the `CSP_POLICY` report-only downgrade is preserved; blank origins never raise at import; contributed origins survive; no test hand-copies the assembly; the composer form passes successor A and the `sa377c`/`sa496` successors and the preserved `sa379c`/`sa392b`/`sa415`/`sa390` witnesses on the supported migrated shape with historical credits unchanged and staged/range plus reader acceptance; a migrated-shape intermediate control completes plain `update` adopting the composer by hand edits first, without falsely crediting order 244; v0.90 first-cutover fixtures with no pre-seeded pair prove both bundle cases (absent Docker bundle completing plain apply/update; stale bundle completing the same recording run followed by a local rebuild before deploy, freshness asserted by build/browser control not a step target), with the complete applicable pre-run commit present before admission (hand-created overrides carrying the shipped export, hand-adopted shim, composer/shell edits replacing — never conflated with — the raw order-244 sequence, every applicable order 203/206/240/250 edit, pin proof current), no bypass flags, canonical run exit 0 following the transitioned published guidance literally, and the refusal variants asserted per command, per path and per route (shim-only `apply` post-write refusal — adoption-only companion persisted, staged pair hashes only with staged cursor rollback — / `update` outstanding; declaration-only exit 0 both commands with declaration unrecorded until its adoption rerun through QST114's unrecorded-managed refresh trigger) until the adoption reruns; the exact-manifest gate is green.
  **Dependencies** QST114, QST100, QST64, QST81.
  **Sizing** One composer mechanism slice behind the existing facade; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + generated-project lane incl. the non-skipped `-m browser` CSP run + booted header controls, facade unit table, exact-manifest, intermediate-upgrade and first-cutover controls.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · guard 94, 90

- [ ] **QST107 — Compact Apply context owner. Tier 2-full, Track 1.**
  Before publication. **Scope** Compact context and preserve facade exports; verify adoption and apply intent outcomes.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_context.py`.
  **Baseline evidence** `_context.py` 824 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST106.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + Apply recovery suite + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST108 — Compact contract vintage owners. Tier 2-full, Track 1.**
  Before publication. **Scope** Split large recorder and support responsibilities with stable imports and preserved evidence/credit behavior.
  **Files** `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`.
  **Baseline evidence** `contract_vintage.py` 932 lines and `_contract_vintage_support.py` 896 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST85, QST81, QST107, QST100, QST66.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + vintage acceptance and dual-reader suites + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST72 — Continue the architecture audit. Tier 2-full, Track 1.**
  After release. **Scope** Recheck the 34 isolated patches and merge context, real capacity evidence and rendered keyboard/focus behavior. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/arch-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 2 — Project setup, public pages and module conventions

- [x] **QST78 — Compact manifest and module-vintage gate readers. Tier 2-full, Track 2.**

- [ ] **QST47 — Guard ordinary settings reads in Blog and Billing. Tier 2-full, Track 2.**
  Before publication. **Scope** Reuse snapshot scalar detection in the ordinary-reader guard. Enable it first for Blog and Billing. Remove redundant casts around flags and upload limits.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/_settings_snapshots.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/blog/src/quickscale_modules_blog/services.py`, `quickscale_modules/blog/src/quickscale_modules_blog/checks.py`, `quickscale_modules/billing/src/quickscale_modules_billing/_settings.py`, `quickscale_modules/billing/src/quickscale_modules_billing/apps.py`.
  **Acceptance** Reproduce the 22 sites on the audit basis. Reject wrapped manifest scalars, accept direct values, derived operations and tuple copies. Keep startup rejection, upload limits and service types.
  **Dependencies** QST64, QST81 (scoped seal evidence for the Blog/Billing declarations, gated at the fresh writer).
  **Sizing** Remaining work (evidence form per triage, declaration, close-out, re-review of `afec8a10c..HEAD`) fits one Tier 2-full dispatch once triage lands.
  **Gate** Task + `make check-module-conventions` and Blog/Billing settings tests.
  **Progress** Checkpoint `5cee45bc5ad63f82eb1c76e33047485f2b7cda65` created on `wt-track2`, not merged, red: project-contract-vintage staged gate (EXIT=1); focused checks green (`test_settings.py` 30 passed, `make check-module-conventions` pass, Blog/Billing focused settings tests pass). No compliant bounded evidence form exists pre-QST63/QST64: `contains`/`python_ast_contains` on embedded source fail the ownership decision, `sha256` also rejects CRLF checkouts, and manifest/TOML seam modes pass only on unchanged keys (a stale embed satisfies them). User triage (2026-12-21): defer whole delivery until QST64 lands scoped seal evidence; checkpoint stays unmerged and is preserved on `archive/QST47-settings` after Track 2's QST78 delivery.
  **Closure criteria** Ship only with scoped delivery evidence satisfying both the ownership decision and the vintage gate and accepting both Git checkout representations, or with a recorded user-triage exception naming the accepted evidence form. Preserve the ownership of QST62/QST63/QST64 and recheck all required gates; then close per the done form (body/row/edges retired, sync, CHANGELOG line, audit census to 15 sites in 10 modules).
  **Resume** Recheck recorded cycle history; one further cycle is authorized by the recorded deferral triage after prerequisites merge. Read `git log -1 5cee45bc5ad63f82eb1c76e33047485f2b7cda65` first. Restore the checkpoint from `archive/QST47-settings`, merge the current integration baseline and review `afec8a10cd435bd1de522fce2e13deabd3a3408a..HEAD` as one delta, checkpoint included.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST58 — Normalize Analytics and Auth flags. Tier 2-full, Track 2.**
  Before publication. **Scope** Extend tested scalar rule to Analytics and Auth; normalize enabled readers.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/analytics/src/quickscale_modules_analytics/services.py`, `quickscale_modules/auth/src/quickscale_modules_auth/services.py`
  **Acceptance** Invalid configuration fails startup, direct typed reads preserve behavior, reintroduced cast fails guard.
  **Dependencies** QST47.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST75 — Normalize CRM and Forms flags. Tier 2-full, Track 2.**
  Before publication. **Scope** Extend ordinary scalar checks to CRM and Forms and remove enabled wrappers.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/crm/src/quickscale_modules_crm/services.py`, `quickscale_modules/forms/src/quickscale_modules_forms/services.py`
  **Acceptance** Both enabled and disabled service behavior is preserved; wrapped boolean fails guard.
  **Dependencies** QST89.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST59 — Normalize Orgs and Social scalar reads. Tier 2-full, Track 2.**
  Before publication. **Scope** Normalize remaining Orgs and Social ordinary scalar and URL reads.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/orgs/src/quickscale_modules_orgs/services.py`, `quickscale_modules/social/src/quickscale_modules_social/services.py`
  **Acceptance** Typed values, immutable sequences and Social snapshot controls stay intact; wrapped scalar fails scoped guard.
  **Dependencies** QST90.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [x] **QST80 — Plan browser analytics and CSP ownership. Tier 2-full, Track 2.**

- [ ] **QST97 — Replace Blog routable-slug witness. Tier 2-full, Track 2.**
  Before publication. **Scope** Issue an explicit successor for `blog-routable-slugs`; preserve original declaration and separate any host override action.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/tests/test_contract_vintage_enforcement.py`
  **Acceptance** Shipped chained return expression is covered by sealed installed proof; stale and older seals fail, explicit supersedes retires historical AST predicate, and current-output test validates active obligations while recorded IDs remain readable.
  **Dependencies** QST64, QST81, QST47.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures + Blog route regression.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST89 — Normalize Backups flags. Tier 2-full, Track 2.**
  Before publication. **Scope** Extend scalar rule to Backups readers and startup check.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/backups/src/quickscale_modules_backups/services.py`, `quickscale_modules/backups/src/quickscale_modules_backups/checks.py`
  **Acceptance** Direct typed flags preserve startup validation; wrapped flag fails guard.
  **Dependencies** QST58.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST90 — Normalize Listings and Notifications flags. Tier 2-full, Track 2.**
  Before publication. **Scope** Extend ordinary scalar checks to Listings and Notifications.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/listings/src/quickscale_modules_listings/services.py`, `quickscale_modules/notifications/src/quickscale_modules_notifications/_settings.py`
  **Acceptance** Enabled and disabled behavior preserved; provider settings survive Notifications disablement; wrapped boolean fails guard.
  **Dependencies** QST75.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST91 — Normalize Storage scalar reads. Tier 2-full, Track 2.**
  Before publication. **Scope** Normalize Storage flags and URL reads after inventory changes.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`, `quickscale_modules/storage/src/quickscale_modules_storage/services.py`, `quickscale_modules/storage/src/quickscale_modules_storage/checks.py`
  **Acceptance** Typed values and startup validation remain intact; Storage inventory tests pass and wrapped scalar fails scoped guard.
  **Dependencies** QST59, QST60.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests + Storage inventory tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST92 — Activate universal scalar reader enforcement. Tier 2-full, Track 2.**
  Before publication. **Scope** Discover every shipped module by default and remove transitional scoping.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/rules_settings.py`
  **Acceptance** Reconcile all 22 original sites; a new module with wrapped flag fails; direct values and tuple copies pass; Blog/Social snapshot controls pass.
  **Dependencies** QST91.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-module-conventions` and affected module settings integration tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST109 — Bound Blog and Listings publication helpers. Tier 2-full, Track 2.**
  Before publication. **Scope** Repair duplicated slug save logic, excessive publication complexity and unused admin filter parameters under the established sealed-delivery contract; preserve the Django save/queryset behavior, append scoped successors when required.
  **Files** `quickscale_modules/blog/src/quickscale_modules_blog/models.py`, `quickscale_modules/listings/src/quickscale_modules_listings/models.py`, `quickscale_modules/blog/src/quickscale_modules_blog/admin.py`, `quickscale_modules/listings/src/quickscale_modules_listings/admin.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`
  **Baseline evidence** `Post.save` CC 28, `Post._require_routable_slug_for_publication` CC 25, `AbstractListing._require_routable_slug_for_publication` CC 30; Blog models 876 lines, two unused `model_admin` parameters, and duplicate Blog/Listings slug save block.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST64, QST81, QST97, QST96.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + Blog/Listings model and admin integration tests + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST110 — Compact Blog service owner. Tier 2-full, Track 2.**
  Before publication. **Scope** Separate service responsibilities without changing ordinary reader behavior; deliver scoped seal evidence under QST64/QST81 where required.
  **Files** `quickscale_modules/blog/src/quickscale_modules_blog/services.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`
  **Baseline evidence** Blog `services.py` 811 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST109.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + Blog module suite + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST111 — Bound Orgs publication marker complexity. Tier 2-full, Track 2.**
  Before publication. **Scope** Separate public marker transitions; retain publication state and transaction behavior; deliver scoped seal evidence where required under QST64/QST81.
  **Files** `quickscale_modules/orgs/src/quickscale_modules_orgs/_publication_state.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`
  **Baseline evidence** `_apply_publication_markers` CC 22.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST110, QST94.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + vintage + Orgs publication integration suite + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST74 — Continue the coherence audit. Tier 2-full, Track 2.**
  After release. **Scope** Recheck partial population/aspect pairs and prior unverified items. Compare generated output with the installed wheel and record unavailable remote evidence. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/coherence-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 3 — Publishing, recovery and apply retries

- [x] **QST41 — Reconcile routed restore before issuing a receipt. Tier 2-full, Track 3.**

- [x] **QST51 — Preserve unapplied options after a partial embed. Tier 2-full, Track 3.**

- [x] **QST52 — Use provider link state for requested Apply deploys. Tier 2-full, Track 3.**

- [ ] **QST81 — Withhold fresh sealed-module credit until proof. Tier 2-full, Track 3.**
  Before publication. **Scope** Gate the fresh-project snapshot writer (`_fresh_adoption_tokens`) so a fresh ledger never stamps a `sealed_module` successor token from the embed alone: withhold sealed-step tokens until the adopted proof evaluates them, preserving today's fresh stamping for every other step class.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/tests/test_apply_command_extended.py`, `docs/technical/user_manual.md`, `docs/technical/plan-apply-system.md`, `quickscale_core/src/quickscale_core/data/project_contract.yml`.
  **Acceptance** Two fixtures assert the token ledger, `contract_version` and `project_contract` at each stage. Lifecycle: a project generated without the module earns no sealed credit and its completion scalar is not held back by the absent module's step (the scalar may complete the successor release with the step inapplicable); later embedding the module unproved on the normal apply/update path leaves the step pending while the persisted scalar stays unchanged at its recorded value — monotonic, never lowered; the proved embed then records the step. First provision: a fresh `apply --split-ref` embed of a pre-seal branch stamps no `sealed_module` successor credit, the step stays pending on read, and the initial persisted `contract_version` stays below the successor's release (derived from actual credits by the fresh writer) while `project_contract` records the generation release; the fixture asserts the actual command outcome at each transition (including any unfinished-Apply admission state a refused post-write gate leaves behind) and completes to the proved embed only through the supported route the merged interface defines — retry/update where admission allows it, else the A8-classified acknowledgement or explicit recovery path named by the fixture, never by asserting ledger snapshots alone — whereupon the embed records and the scalar advances. Non-sealed fresh tokens are unchanged. The user manual's fresh-snapshot account, the Plan/Apply state reference's fresh-stamping paragraphs and the declaration header's fresh-stamp sentences move with this change. No sealed declaration lands in QST47, QST60 or QST65 before these controls pass.
  **Dependencies** QST64.
  **Lifecycle and recovery controls** Assert public command outcomes and admission state at each transition, including interruption and retry; use the QST82 acknowledgement classification and documented operator recovery, never a journal-derived receipt or a manual ledger edit.
  **Sizing** One writer boundary behind the QST64 reader kind; queued on Track 3 after QST105 and serialized against QST52's `_state.py` work.
  **Gate** Task + vintage + fresh-apply split-ref and sealed-embed fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST60 — Move Storage inventory transaction scope into support. Tier 2-full, Track 3.**
  Before publication. **Scope** Extract the provider-present transaction context into a sibling support module. Scan the entire public command file for inline atomic blocks.
  **Files** `quickscale_modules/storage/src/quickscale_modules_storage/management/commands/quickscale_storage_media_inventory.py`, `scripts/module_conventions/_package_commands.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_modules/storage/tests/test_media_inventory.py`.
  **Acceptance** Reject hidden helper transactions. Accept delegated scope. Preserve disabled and provider-absent behavior, preview, output and promotion rollback. Bind the changed Storage module with scoped seal evidence that rejects a stale embed.
  **Dependencies** QST64, QST81 (scoped Storage delivery evidence, gated at the fresh writer).
  **Sizing** Trace transaction lifetime and command discovery.
  **Gate** Task + vintage + Storage inventory and convention controls.
  why → coherence `command-off-refusal-and-atomic` · guard 99

- [ ] **QST67 — Check build integrations at owned boundaries. Tier 2-full, Track 3.**
  Before publication. **Scope** Prove the QST112/QST113 build regions in a real Docker build per the [reviewed build plan](../planning/build-evidence-plan.md): build the generated image, serve a nested frontend/public asset, and exercise unattended install recovery where supported. A defect found here is repaired in the owning slice.
  **Files** `quickscale_core/tests/test_e2e_full_workflow.py`, `quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py`.
  **Acceptance** A nested `frontend/public/` asset is served from the built image; the frontend-builder install retry loop continues after a stubbed first-attempt failure; both migrated shapes run real region sync with explicit per-shape assertions (listings sentinel byte-identical outside the copy region; blog shape filled region, no sentinel assumption).
  **Dependencies** QST112, QST113.
  **Sizing** Final proof slice of the reviewed build plan; template and declaration changes belong to QST112/QST113 and return there under that slice's gate.
  **Gate** Task + vintage + generated-project Docker build and Compose tests.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · guard 94

- [ ] **QST112 — Dockerfile frontend regions and copy successor. Tier 2-full, Track 3.**
  Before publication. **Scope** Move frontend install and whole-output copy policy into core-owned managed regions in the Dockerfile per the [reviewed build plan](../planning/build-evidence-plan.md); issue `frontend-whole-output-region` (supersedes order 240) and `dockerfile-frontend-install-region` as marked `managed_region` steps after Step 0 revalidation.
  **Files** `quickscale_core/src/quickscale_core/generator/project_blocks.py`, `quickscale_core/src/quickscale_core/generator/generator.py`, `quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/tests/test_project_blocks.py`, `quickscale_core/tests/test_contract_adoption_checks.py`, `scripts/test_contract_step_zones.py`, `quickscale_core/tests/fixtures/emission_manifests.json`, `docs/technical/generated_project_structure.md`, `docs/technical/generated_file_ownership.md`.
  **Acceptance** Fresh generation and CLI sync render the install and copy regions byte-identically; commented or outside-region copy/install and a legacy `images`-only copy fail the successors while historical order 240 keeps its reading; custom surrounding lines pass and survive sync; a markerless Dockerfile stays untouched and a half pair refuses; emission manifests regenerated; CRLF line endings survive a changed region body on unchanged lines; a nonconforming adopted body refuses at preflight and the conforming body records.
  **Dependencies** QST64.
  **Sizing** One independently reviewable slice; split before substantive edits if discovery exceeds the slice boundary (plan stop rule).
  **Gate** Task with generated-project lane + vintage + focused region, adoption and zone suites + E2E warm-build node (Docker daemon prerequisite).
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · guard 94

- [ ] **QST113 — Compose frontend region and install successor. Tier 2-full, Track 3.**
  Before publication. **Scope** Move the Compose frontend install command into a core-owned managed region per the [reviewed build plan](../planning/build-evidence-plan.md); issue `compose-frontend-install-region` as a marked `managed_region` step after Step 0 revalidation, recording the absent Compose 250 successor basis in its adoption prose.
  **Files** `quickscale_core/src/quickscale_core/generator/project_blocks.py`, `quickscale_core/src/quickscale_core/generator/generator.py`, `quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/tests/test_project_blocks.py`, `quickscale_core/tests/test_contract_adoption_checks.py`, `scripts/test_contract_step_zones.py`, `quickscale_core/tests/fixtures/emission_manifests.json`, `docs/technical/generated_project_structure.md`, `docs/technical/generated_file_ownership.md`.
  **Acceptance** Fresh generation and CLI sync render the frontend install region byte-identically with the current command text preserved; a commented command, an outside-region command or a removed `--config.fetch-retries=5` fails the successor; custom surrounding Compose passes and survives sync; the backend module-environment region renders unchanged; the QST112 CRLF and adoption-route controls pass on this surface.
  **Dependencies** QST64, QST112.
  **Sizing** One independently reviewable slice; serialized after QST112 on `project_blocks.py`, `generator.py` and the declaration file.
  **Gate** Task with generated-project lane + vintage + focused region, adoption and zone suites + E2E Compose-configuration node (Docker daemon prerequisite).
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · guard 94

- [ ] **QST102 — Bound DR execute command complexity. Tier 2-full, Track 3.**
  Before publication. **Scope** Split the execute command by existing report, admission, and execution boundaries; preserve routed restore and receipt semantics and CLI patch surfaces.
  **Files** `quickscale_cli/src/quickscale_cli/commands/dr_commands.py`.
  **Baseline evidence** `execute` CC 119; `dr_commands.py` 1,156 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** Independent.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + DR command suite + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST105 — Compact Railway project and deploy entrypoints. Tier 2-full, Track 3.**
  Before publication. **Scope** Split provider project handling and deploy command flow; preserve public command and patch surfaces, exact outcomes and no-write refusal controls.
  **Files** `quickscale_cli/src/quickscale_cli/utils/_railway_project.py`, `quickscale_cli/src/quickscale_cli/commands/deployment_commands.py`.
  **Baseline evidence** `railway` CC 26; `_railway_project.py` 870 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST102.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + Railway project and deployment command suites + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST106 — Bound Apply state and admission owners. Tier 2-full, Track 3.**
  Before publication. **Scope** Separate snapshot assembly and locked apply gate stages preserving fresh credit, resumed intent and partial embed semantics.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/src/quickscale_cli/commands/_steps_lock.py`.
  **Baseline evidence** `_build_project_state_snapshot` CC 21 and `_run_locked_apply_gates` CC 27; `_state.py` 834 lines.
  **Acceptance** Reproduce the named quality findings against the merged prerequisite; each touched production Python file stays below 800 lines, named functions below CC 21, no new blocking duplication or dead code, with the named behavior regression controls passing. Re-run the quality gate and retain any unrelated failing controls pending their own tickets.
  **Dependencies** QST81, QST105.
  **Sizing** One bounded owner change; split before implementation if discovery exceeds the slice-size boundary.
  **Gate** Task + Apply recovery, fresh credit and state tests + `make quality`.
  why → confirmed baseline quality gate

- [ ] **QST73 — Continue the technical audit. Tier 2-full, Track 3.**
  After release. **Scope** Continue recovery, lifecycle, service and pipeline variants in bounded subsystem batches with isolated failure fixtures. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/tech-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 4 — Railway, module selection and validation gates

- [x] **QST54 — Isolate missing Social relations inside tenant transactions. Tier 2-full, Track 4.**

- [x] **QST62 — Replace the local vintage history walk. Tier 2-full, Track 4.**

- [x] **QST77 — Plan the structured evidence contract. Tier 2-full, Track 4.**

- [ ] **QST64 — Activate structured evidence after gate/runtime parity. Tier 2-full, Track 4.**
  Before publication. **Scope** Complete fresh-only rejection and module coverage, staged/range integration and runtime policy parity using the [reviewed design](../planning/structured-evidence.md).
  **Files** `scripts/_vintage_classes.py`, `scripts/check_project_contract_vintage.py`, `scripts/_vintage_staged.py`, `quickscale_core/src/quickscale_core/contracts/adoption_checks.py`, `quickscale_core/src/quickscale_core/manifest/loader_contract_steps.py`, `scripts/test_check_project_contract_vintage.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Same fixture corpus gives identical runtime and staged/range verdicts, including inherited merge declarations, floor range, grandfathered Billing, new unmarked and malformed IDs, wrong module coverage, stale/older seals, absent-module controls, live package calls and managed regions. Reject incomplete supersession; preserve historical credits and pending order. Validate Blog/Billing and Storage consumer fixtures only; activate kinds only after parity; sealed successors remain blocked by QST81.
  **Dependencies** QST88.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures + zone and negative declaration fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST19 — Restore hosted and publish vintage verification. Tier 2-full, Track 4.**
  Before publication. **Scope** Restore hosted and publish bindings for the diff gate and sync the registry projections. Preserve both local modes.
  **Files** `scripts/gate_registry.json`, `.github/workflows/verify.yml`, `scripts/gates.mk`, `scripts/test_gate_parity.py`, `docs/technical/validation_policy.md`, `docs/technical/release_gates_policy.md`.
  **Acceptance** The job gates test and publish. Verify current guide claims and parity, record hosted run ID and duration and check generated files for drift.
  **Hosted bindings** After the local gate passes, restore the job.
  (a) In `scripts/gate_registry.json`, set `required_contexts` back to
  `["local-serial", "local-parallel", "hosted", "publish"]`. Restore `bindings.ci_job:
  "project-contract-vintage-gate"`. Restore `hosted`: `order: 8`, `display_name: "Project Contract
  Vintage Gate (SA207)"`, a `check_step_name` that describes the new check, and `full_history`
  set: the diff gate needs connected history through the floor tag and the selected base
  (merge-base and the ancestry-bounded sweep), so a tags-only shallow fetch is not sufficient.
  Restore `publish`: `order: 6`,
  `step_name: "Run project contract vintage gate"`. Update `description`, `help` and
  `makefile_help` for the diff rule.
  (b) `scripts/sync_ci_gate_jobs.py --write` does not add a missing job: it fails with "unsupported
  hosted job set". Hand-add the `project-contract-vintage-gate` job to
  `.github/workflows/verify.yml` before `check-gate-suites`, copying the shape from `81948d637`.
  Add it back to the `test` job's `needs` list after `commit-testimony-gate`, and keep a
  `timeout-minutes` (5 is ample for a sub-minute gate). Then run
  `poetry run python scripts/sync_ci_gate_jobs.py --write` and `--check`, and commit the
  regenerated `scripts/gates.mk` and `docs/technical/validation_policy.md`.
  (c) Verify QST62 retired the 1200 s history test.
  (d) The commit touches `.github/workflows/` and `scripts/gate_registry.json`, so its message
  must carry a `vNN` reference (`check_commit_testimony.py`).
  **Dependencies** QST64.
  **Sizing** Trace registry generation, tags and hosted job ordering.
  **Gate** Release + `make check-project-contract-vintage` and `poetry run python scripts/sync_ci_gate_jobs.py --check`.
  why → arch `upgrade-path-manual-ledger`, coherence `vintage-check-discovery` · guard 100

- [ ] **QST76 — Compact staged vintage gate core. Tier 2-full, Track 4.**
  Before publication. **Scope** Compact staged mode after QST78; keep inherited merge checks and every staged refusal.
  **Files** `scripts/_vintage_staged.py`
  **Acceptance** Staged fixtures and timed floor range green; record production line count against 4,875 baseline.
  **Dependencies** QST19.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-project-contract-vintage`.
  why → arch `upgrade-path-manual-ledger`

- [x] **QST70 — Rehearse site adoption of the Railway configuration. Tier 2-full, Track 4.**

- [x] **QST79 — Plan owned build integration boundaries. Tier 2-full, Track 4.**

- [ ] **QST83 — Establish declaration compatibility and marker identity. Tier 2-full, Track 4.**
  Before publication. **Scope** Implement the additive declaration schema and split-loader compatibility boundary in the [reviewed design](../planning/structured-evidence.md). Keep all new evidence kinds inactive.
  **Files** `quickscale_core/src/quickscale_core/manifest/schema.py`, `quickscale_core/src/quickscale_core/manifest/loader_sections.py`, `quickscale_core/src/quickscale_core/manifest/_loader_contract_checks.py`, `quickscale_core/src/quickscale_core/manifest/loader_contract_steps.py`, `quickscale_core/src/quickscale_core/data/project_contract.yml`, `docs/technical/decisions-upgrades.md`
  **Acceptance** Fixed grandfathered set and introduction marker are validated at assembly; unmarked new IDs and zero/multiple modes refuse, historical IDs and aliases retain exact readings. Marker becomes immutable semantic identity at final activation; index header and ownership decisions reflect the additive schema.
  **Dependencies** QST82.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST84 — Implement installed-module evidence. Tier 2-full, Track 4.**
  Before publication. **Scope** Add the scoped sealed-module reader adapter using QST82 proof and the [reviewed design](../planning/structured-evidence.md); exercise only synthetic declarations until final parity.
  **Files** `quickscale_core/src/quickscale_core/contracts/adoption_checks.py`, `quickscale_core/src/quickscale_core/contracts/_adoption_modes.py`, `quickscale_core/src/quickscale_core/contracts/_adoption_contains.py`, `quickscale_core/tests/test_contract_adoption_checks.py`
  **Acceptance** Exact required module, nonoptional target, seal at or above obligation minimum; reject stale, unknown exceptions, wrong module and older intact seal; unchanged helper rename succeeds on LF and CRLF.
  **Dependencies** QST83.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST85 — Unify installed-module applicability. Tier 2-full, Track 4.**
  Before publication. **Scope** Implement the shared applicability rule and all CLI consumers in the [reviewed design](../planning/structured-evidence.md).
  **Files** `quickscale_core/src/quickscale_core/contracts/adoption_verification.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_enforce.py`, `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`
  **Acceptance** Absent module is neither recordable nor pending-blocking in public pending, admission, automatic or confirmed recording; an eligible installed vintage is still recorded, and later unproved embed becomes pending while persisted scalar remains monotonic.
  **Dependencies** QST84.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST86 — Implement verified package-call evidence. Tier 2-full, Track 4.**
  Before publication. **Scope** Implement the structural Python/package and template call predicate in the [reviewed design](../planning/structured-evidence.md).
  **Files** `quickscale_core/src/quickscale_core/contracts/_adoption_modes.py`, `quickscale_core/src/quickscale_core/contracts/adoption_checks.py`, `quickscale_core/src/quickscale_core/manifest/_loader_contract_checks.py`, `quickscale_core/tests/test_contract_adoption_checks.py`
  **Acceptance** Live named facade call or live qs_ui tag passes; comments, strings, dead branches, unrelated imports and raw settings sequences fail; package effective-pin proof requires no file target.
  **Dependencies** QST85.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST87 — Implement managed-region evidence. Tier 2-full, Track 4.**
  Before publication. **Scope** Implement the marker-paired managed-region predicate in the [reviewed design](../planning/structured-evidence.md).
  **Files** `quickscale_core/src/quickscale_core/contracts/_adoption_modes.py`, `quickscale_core/src/quickscale_core/contracts/adoption_checks.py`, `quickscale_core/src/quickscale_core/manifest/_loader_contract_checks.py`, `quickscale_core/tests/test_contract_adoption_checks.py`
  **Acceptance** Correct region body with custom surrounding code passes; commented commands, outside-marker commands and unmarked snippets fail; historical forms retain their readings.
  **Dependencies** QST86.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST88 — Prepare structured-evidence gate shapes and identity. Tier 2-full, Track 4.**
  Before publication. **Scope** Implement gate mode shape, marker projection and manifest aggregation from the [reviewed design](../planning/structured-evidence.md), with synthetic controls and activation deferred.
  **Files** `scripts/_vintage_check_modes.py`, `scripts/_vintage_identity.py`, `scripts/_vintage_manifest.py`, `scripts/contract_step_zones.py`, `scripts/test_check_project_contract_vintage.py`, `scripts/test_contract_step_zones.py`
  **Acceptance** Exactly one mode at every revision; marker is immutable even with prose_only; fixed index set and new modes are recognized and classified as seams/managed; malformed historical IDs refuse.
  **Dependencies** QST87.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + vintage + focused reader/gate fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · guard 90, 94

- [ ] **QST98 — Compact step-class vintage gate core. Tier 2-full, Track 4.**
  Before publication. **Scope** Compact class coverage, supersession and prose exception handling.
  **Files** `scripts/_vintage_classes.py`
  **Acceptance** Class and staged controls green, including new evidence coverage and immutable identities; record combined line count.
  **Dependencies** QST76.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-project-contract-vintage`.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST99 — Compact emission vintage gate core. Tier 2-full, Track 4.**
  Before publication. **Scope** Compact emission/runtime discovery and verify total reduction after all slices.
  **Files** `scripts/_vintage_emission.py`
  **Acceptance** Vintage suite, timed 0.90.0..HEAD range and staged fixtures green; total production gate code (entrypoint plus _vintage_*.py) at or below half 4,875 lines, or written approval of a changed measure.
  **Dependencies** QST98.
  **Sizing** One independently reviewable slice; apply the discovery and slice-size rules.
  **Gate** Task + `make check-project-contract-vintage`.
  why → arch `upgrade-path-manual-ledger`

- [x] **QST101 — Bound Railway service configuration complexity. Tier 2-full, Track 4.**

- [x] **QST103 — Compact DR restore owner. Tier 2-full, Track 4.**

- [ ] **QST29 — Evaluate three-way merging of site-owned files. Tier 2-full, Track 4.**
  After release. **Scope** Read-only study on bap-web, experto-ai-web and carau-web. Compare base template, new template and site copy after the delivery and analytics pilots.
  **Files** `docs/technical/roadmap.md`, `docs/technical/generated_file_ownership.md`.
  **Acceptance** Report clean-merge counts against current manual steps, conflicts and unavailable inputs. Compare Copier and a local merge, base provenance and overlap with website migration. Propose reversible slices for review. No writer or ownership change.
  **Dependencies** QST71.
  **Sizing** Cross-site evidence is needed before choosing an implementation.
  **Gate** Roadmap controls.
  why → arch `upgrade-path-manual-ledger`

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
| SA153 (f) | **Track 1.** Prepare the release handoff and tested deploy-revert path. The maintainer deploys and records the live journey in the site migration record (Tier 2-full). | SA153 (j) |
| SA154 | **Track 1.** Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 (j) |
| Template eject | **Track 1.** `quickscale eject <module> <template>` copies a module template into the project and records its version and hash (the copy command only: `quickscale status` already lists overrides and their upstream drift, and bap-web overrides Forms email templates by hand). Before promotion, define the allowed destination and explicit overwrite behavior (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | **Track 1.** [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. DRF stays and theme switching is refused permanently (2026-11-11). Assign the story ID when promoted; scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B). Plan the versioned handoff and choose dual-read or migration for existing lock, journal and record state. Prove mixed-version refusal and rollback, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with the backups-connection slice (former SA446) or the N5 backups rename |
| SA588 | **Track 3.** SA586 remainder (user decision 2026-11-27), outside SA586's two recorded helper windows: an interrupted FIFO quarantine whose marker is unreadable under an inherited default ACL is recoverable by plain retry or refused before the quarantine is left, with pre-lock inspection read-only; the locked permission recovery restores the original mode of any entry it cannot prove apply-owned, and foreign directory and marker cases keep their permissions (Tier 2-full). Also covers the same-uid replacement windows left after SA586 at the post-check path/name actions in `_generation_stale._marker_matches_at`, `_generation_stale_cleanup._revoke_marker_path`/`_revoke_marker_at`, `_generation_private._unlink_owned`, `_create_private_directory`, `_install_fifo_copy`, and the `.quickscale` merge and empty-target `rmdir` (outside the cooperative lock contract). | —; earlier on a reported unreadable quarantine or a supported host with default ACLs on project directories |
| SA626 | **Track 1.** Railway CDN for generated projects (raised 2026-12-11), two phases. **Phase 1, exploratory and user-decided (no product code):** enable Railway's per-service CDN caching (`railway cdn enable`, free, honors origin `s-maxage`/`max-age`, never caches `Set-Cookie`, `private`/`no-store` or `Vary: Cookie`) on one migrated site's non-production service and record `x-cache`/`age` for collected static files, the Vite island output under `static/frontend/`, public HTML, logged-in pages and htmx partials. Confirm or refute: WhiteNoise sends `max-age=60` for the Vite output because `production.py.j2` uses `CompressedStaticFilesStorage` and no `WHITENOISE_IMMUTABLE_FILE_TEST` is set; the edge keeps `Vary: HX-Request` apart, or htmx partials are not cacheable; query-string fragmentation and the default purge-HTML-on-deploy are acceptable. Then explain the options plainly and record the user's choice here: (A) operator docs only; (B) A plus a generated immutable-file test for Vite's hashed names; (C) B plus `quickscale deploy railway` enabling the CDN and its purge and HTML modes through the API; (D) Railway Websites as a separate static origin, expected to be rejected (cross-origin CORS and CSP, deploy ordering, a second service). **Phase 2:** deliver the chosen option with a project-contract step for existing projects and enable it on bap-web and experto-ai-web. Acceptance: after a deploy, hashed static files return `x-cache: HIT` with a long `max-age`; logged-in pages, htmx partials and responses that set cookies never return HIT; the CSP is unchanged (Tier 2-fast for phase 1; phase 2 tier set by the decision). | N11 |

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
| N7 | **Track 2.** `crm` + `forms`: package, label, constraints, 4 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance with negative cross-tenant writes and catalog parity, downstream parity. |
| N8 | **Track 2.** `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, provider key and downstream data parity. |
| N11 | **Track 1.** Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, remove SA487 in `vite.config.ts` and emitted text in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py`, SA391 in emitted text in `quickscale_core/src/quickscale_core/generator/island_entries.py`, SA377 in `e2e/public-pages.spec.ts`, and SA29 in `generator/templates/README.md.j2`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin. | — | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
| N12 | **Track 1.** Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make check-release`. |
| N13 | **Track 3.** Backup archives: inventory supported pre-rename archive vintages and decide which table mappings can be proved safe. Refuse unproved mappings before writing to the target. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | **Track 1.** Downstream bap-web/experto-ai-web: verify the v0.90 env baseline and refuse leftovers, then schema/table migration, backup and restore, republish/reseal, operator-gated. | N2, N3, N4, N5, N6, N7, N8, N11, N12, N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make check-release`. |

In this naming batch, durable-record changes are limited to the accepted table renames on the two sites
([naming-conventions.md](../planning/naming-conventions.md)), each with a backup rollback and parity check.

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Railway Python IaC stability | 4 | Python IaC (`.railway/railway.py`) leaves beta, or a beta change breaks the generated file. Update the generator and its contract step, then both sites. |
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA478 | Cut from the schedule 2026-12-18 under Operating Scale: the storage media-handle capability, orgs tombstone lookup, backups DR-policy connection and kit shell-fragment registration (former SA445, SA457, SA446, SA447; bodies at `03d529977`) change no behavior for an owner-operated site. Promote on a module author outside the first-party set, the N5 backups rename, MIG, or the earlier trigger each rule 37 exception names (a second media provider, purge consumer or shell-fragment module). SA478 (Out of scope) rides with the backups-connection slice or N5 after its dual-read or migration choice. Rule 37's string-form detector keeps the exception list from growing silently. |
| Forms proof-of-work check (former SA628; body at `03d529977`) | 2 | Cut 2026-12-18 under Operating Scale. Promote when a site still receives bot submissions with SA627's signed time token on; re-plan from the body (protocol, replay protection, difficulty, solver shipping). |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Operator concurrency and interruption hardening (arch `recovery-lifecycle-protocol-unowned`, `project-recovery-admission-procedural`; tech `dr-advisory-lock-loss-unfenced`, `backup-prune-races-rollback-pin`, `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | Retired 2026-12-18 under [decisions.md § Operating Scale](decisions.md#operating-scale); the four arch and tech findings are accepted as known limits, and `dr-advisory-lock-loss-unfenced` stays a tech-audit watch whose trigger (a purge starting mid-restore) is itself outside the model. Covers writer authority fencing (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`), a shared project recovery record (D2 stands), clearing unresolved restore attempts (the M5 runbook keeps deployment blocked and escalates), enforced exclusive prune/pin/restore (former SA524) and maintenance state through catalog replacement (former QST28; both bodies at `03d529977`). Promote only on the Operating Scale revisit trigger, as a user decision; re-plan from those bodies. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (former SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Project-target cross-command chain fixture (`project-target-identity-unbound` remainder) | 1 | Root, package and locked apply adoption are delivered; the finding stays open until one isolated fixture chains plan → status → apply → update → remove → deploy against the resolved root with a package-only edit, a pending parent journal and standalone YAML under the arch Finding 3 guard. Promote when a lifecycle command next changes root, journal or package selection. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment (bap-web, experto-ai-web, carau-web) so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only; carau-web processes files in the browser and stores no uploads. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Multi-language support in core and kit | 1 | Decided 2026-12-14: a browser-language suggestion banner, no geolocation or automatic redirect. Trigger: carau-web has one tool working in two languages. On promotion: confirm the proposed ownership and scope, then move `hreflang` alternates, the language switcher, the banner and `<html lang>` here, and settle the `Vary: Accept-Language` and kit-text gaps; adopt in experto-ai-web and bap-web after their 0.90 cutovers. Translating listings and blog posts is a separate, undesigned question. Plan: [shared-design-system.md](../planning/shared-design-system.md#multi-language-plan). |
| Coherence policy questions and companion leads | 1–4 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; the procedure's [port and configuration](project_migration_procedure.md#port-and-configuration) edge cases name the masking surfaces). |
| Release artifacts (arch `independently-rebuilt-release-candidates`) | 3 | Every planned slice landed (SA544–SA548, SA577, SA580), but the 0.90.0 TestPyPI upload failed because three projects did not exist there (`5faf619aa` added `make release-tag-check` for it), so the full build-once, TestPyPI-confirmed promotion has not yet run end to end. Close the finding when the v0.91 publication's Phase 7 closeout matches every release file on both indexes; promote to a task if it does not. |

- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- A no-op clear control that reruns the finalizer directly leaves a public retry regression unobserved. (found in SA508)
- The non-merge status readers split the human-readable ` -> ` rename separator; no QuickScale-produced path uses that spelling. (found in SA508)
- An absent module paired with a nested `pyproject.toml` target can lose the pin path; the combination is not established as produced by current compensation. (found in SA508)
- The secret-scanning gate reports a stale `generic-api-key` suppression for `quickscale_cli/tests/commands/test_publication_boundary_regressions.py`; the suppression is already stale on `v91` before this delivery. (found in SA595)
- Moved recovery and journal helpers are still called through their hub modules' re-exports in untouched caller files outside the removal, admission and update-resume paths; route them through their defining modules when those files are next owned. (found in SA631)
- Deploy confirmation with an unrelated step still pending does not refuse a stale recorded package proof when no lock repair runs, while the same proof with nothing pending refuses before any write; refuse stale recorded package proof before confirmation records adoption or Railway setup begins, preserving the plain acknowledgement bypass. (found in QST50)
- The coverage policy reports `_purge_authority_events.py`, `_purge_authority_files.py` and `_purge_authority_journal.py` below the per-file floor; the same percentages are present on `v91`. (found in QST7)
- The module-seal check reports backups, billing, crm, forms and orgs stale against the `0.90.0` tags; the module trees and split inputs are identical on `v91`. (found in QST7)
- Rerun one migrated-site fixture update against the published 0.91 seals on the canonical remote once the v0.91 publication pushes them; SA573 proves delivery from a locally sealed candidate only. (found in SA573)
- Both migrated sites still owe manual adoption of the current manual prerequisites
  `merged-ignore-and-redaction-resolution`, `posthog-frontend-sdk-refresh-2026-12`,
  `posthog-csp-from-configured-host` and `railway-python-service-settings` (the
  `.railway/railway.py` file itself, required before a plain update); a plain update requires their applicable user-owned
  witnesses first (embedded-module witnesses verify after the pull). The browser guidance
  in the informational `posthog-personless-anonymous-captures` step is separate unchecked
  adoption work: update records that step without a file witness, so its recording is not
  proof the reader and declaration were adopted. The historical sealed rehearsal proved
  only the first two outstanding under a flagged run, which did not block that delivery.
  (found in SA573)
- The theme analytics test mocks `posthog-js` and pins init arguments; no automated
  control observes real-SDK `$pageview` emission on first load or query-only navigation.
  (found in SA632)
- `quickscale status` reports legacy-config version drift (the `.quickscale/config.yml` mirror at the old module version vs `state.yml`) after a sealed update until the legacy mirror is refreshed, and superseded wheels stay tracked in `.quickscale/wheels` after a repin. (found in SA573)
- The generated core E2E harness failed once on a JavaScript error at `/accounts/login/` and passed alone on retry; the base `v91` core run passed alone. (found in QST7)
- `quickscale update` records `informational` contract steps (here the 2026-12-09 CI action pins and
  the React lockfile advisories) as adopted without any site file changing; both sites still had the
  old pins and lock until adopted by hand. Recording should say "acknowledged", or the step should
  carry a content check. (found in SA397)
- `make build` writes the build directory's absolute path into the `quickscale_cli` wheel's
  `quickscale-core` requirement, so a locally built CLI wheel's digest depends on where it was built
  and its bundle cannot be installed without `--no-deps`; the publish build rewrites the requirement.
  This likely explains the content-identical, byte-different CLI wheel in SA396 (a2). (found in SA397)
- `quickscale update --allow-local-changes` over an embedded module whose local edit equals an
  upstream change merged by subtree kept both copies: experto-ai-web's orgs `admin.py` gained a
  duplicate `_render_in_scope` definition with lint and tests still green; it was restored from
  the seal by hand. (found in SA397)
- `quickscale status` reports a project with a pending apply recovery as clean applied state; `quickscale apply` and `quickscale deploy railway` are the detecting boundaries. (found in SA579)
- The backups adapter reads its retained-report catalog before the engine's empty-target preflight, so a genuinely schema-empty replacement target fails closed; successful schema-empty support is a Track 3 follow-up deferred to the v91 owner. (found in SA448)
- The hashed media owner is not bound to the exact backend image reference through Apply's census handoff and dispatch; the child recomputes the owner and can differ after `QS_RESOURCE_PREFIX` injection. A CLI package fix, so D1 places it after release; deferred to v91 by the 2026-11-30 triage. (found in SA448)
- `quickscale status` and `quickscale apply` can choose different project targets for a symlinked YAML; status is read-only. Promote on a report of a wrong status target. (found in QST36)
- The retention classifier can accept a jointly inconsistent combination of local and remote sidecar copies (provenance and captured-media proofs are checked separately); needs a local/remote copy disagreement. Promote if a false complete is shown without a chained failure. (found in QST32)
- Media capture validation accepts captured entries with no recorded snapshot checksum and duplicate inventory paths on size and existence alone; the completeness classifier refuses both. (found in QST32)
- A catalog-write-failed fresh capture leaves its snapshot pending with the retained dump root and no linked artifact, so an expired row still refuses the prune owner preflight the way a metadata failure did before QST42; mark or skip that state when the catalog-write window is next owned. (found in QST42)
- The media-volume adoption guidance does not prove the recreation selects the inspected physical volume before removal; the step tells the operator to use the inspected volume and forbids `down -v`. Once released, a prose-only edit to that step carries the reviewed marker (Contract step identity); deferred to v91 by the 2026-11-30 triage. (found in SA448)
- On a host without an IPv6 default route, Docker Hub pulls of `docker/dockerfile:1` can pick an IPv6 address and fail `network is unreachable`, reddening the CLI E2E lane (`ci-e2e-6.log`). (found in SA597)
- A first `quickscale apply` whose Docker startup fails (here while the frontend container was still installing npm packages) leaves a stale `.quickscale/state.lock` and Compose `.pending` marker, and the retry then refuses re-attachment for lack of saved target evidence; the startup failure reason was also not kept in the captured log. (found in SA448)
- The orgs admin add form refuses an unselected Organization (`---------`) with a 403 "You cannot add records for the selected organization." instead of a field error; `_explicit_org_selection` treats an empty POST value as a malformed selection, contrary to `_explicit_org_from_request`'s docstring ("empty sources are skipped"). (found in SA448)
- `quickscale_backups_restore --snapshot-id` cannot restore into a different database whose catalog lacks the snapshot row, and `--file` is always refused; a cross-database restore today runs only through the DR adapter (`quickscale dr execute --database`). A fresh target also needs `QS_RUNTIME_DB_PASSWORD` for `predeploy.sh` to grant the runtime role. Document both in the restore runbook. (found in SA448)
- `quickscale manage <command>` reported "Container not running" against a healthy local stack, while `docker compose exec backend python manage.py …` worked. (found in SA448)
- Orgs' four-worker integration run can leave a worker database behind when a threaded test still holds a session at teardown; pytest-django reports the failed `DROP DATABASE` as a warning and the run passes. (found in SA614)
- The `quickscale apply --split-ref` override resolves remote branches only: a sealed `splits/<module>-module/<version>` tag passed to it is refused before embedding, so sealed tags must use the default version-tag path. Document the distinction between pre-seal branch overrides and sealed tags. (found in SA395)
- experto-ai-web's host make targets source `.env` with `set -a` after inheriting the shell, while Docker Compose gives the shell precedence, so a shell-exported `QS_DB_HOST_PORT` that differs from `.env` can publish one port while the fixture phases use another; the site's `.env` sets no port today. Deferred by the 2026-12-04 triage. (found in SA395)
- A project data migration that writes FORCE-RLS tenant rows must run inside `org_scope(...)`: the generated tenant-isolation lane builds its test database as the NOBYPASSRLS runtime role and refuses an unscoped insert, while privileged deploy migrations hide it (experto's `case_studies` seed, fixed in the site). Add the rule to organizations.md's non-request paths and the migration procedure's Phase 3 carry notes. (found in SA395)
- A hosted CI lane that loads experto-ai-web's built-asset pages and contact submit and fails on uncaught exceptions, console errors, CSP violations or non-200 scripts/stylesheets would catch production-policy breakage the local gates miss; queue it as its own site task after SA599. (found in SA599)
- The kit's vendored icon set has no `map-pin` or `clock`; the contact info cards use the closest `compass` and `bell` icons until the kit grows the two. (found in SA599)
- The deployed live build omits the design layer's Playfair `font-accent` value and the home hero's dark overlay gradient (its classes do not render); the migrated marketing pages match the live computed look (body font, raw hero image). Revisit when the site adopts those design-layer values. (found in SA599)
- `quickscale deploy railway` uploads a project whose target database records migrations under the pre-0.88 module labels (`quickscale_modules_<name>`), and the pre-deploy then fails with `InconsistentMigrationHistory`; a read of the target's `django_migrations` before upload could refuse and name the route (data carry or fresh schema). experto's production took a fresh schema. (found in SA395)
- A generated project's fresh database keeps Django's `example.com` Site, which the sitemap and allauth mail use; seeding the Site from `SITE_BASE_URL` would remove the manual Phase 5 step. (found in SA395)
- The website-migration tool refuses a project-owned app that has donor migrations but declares
  no models, whose donor migration graph does not compile or parse, whose cross-app edge
  (including a swappable edge) does not resolve in the recipient inventory, or whose edge uses
  an unsupported dynamic form; the experto `case_studies` app was carried by hand. Design that
  shape into the tool or keep it a recorded prompt step. (found in SA599)
- The fresh scaffold's generated backend tests absent from the pre-recipient site branch (performance budgets and public caching) are not carried, so the site suite keeps the branch's counts; reconcile them with slice (5)'s retirement work. (found in SA599)
- The generated-Dockerfile security gate still renders a full showcase_react project because `ProjectGenerator` assembles its template context inside `_generate_project`; a single-template render needs that context extracted first. (found in SA605)
- `quickscale_core/tests/test_e2e_full_workflow.py::TestDockerIntegration::test_backend_image_reuse_and_warm_build` can fail when a generated frontend container exits during `quickscale up --no-cache` under concurrent load; it passed alone in 387 s on the same tree. (found in SA611)
- `make check-fast` selects only the local check gates, so a UI-only change selects no gate even though the release-only `ui-snapshots` gate names `quickscale_ui/src/**`; work that needs that gate still runs `make ui-snapshots` or the release tier. (found in SA608)
- The bap-web donor carries the 0.90 package-owned production settings while it still pins quickscale-core 0.89.0, so its production-settings image build (the Dockerfile's `collectstatic` step) fails until the recipient pins the candidate in (a2); keep the donor read-only and do not build or run its production image before the swap. (found in SA396)
- The website-migration iterate run executes its blocking `makemigrations` step with the `.env.example` runtime-role URL, so a host without the declared `quickscale_runtime` role fails password authentication; create the role or export a working `QS_RUNTIME_DB_URL` before the run. (found in SA396)
- The website-migration handoff prompt lists a copy-into-the-existing-repository cutover instead of the procedure's folder swap; follow the procedure's swap and never the generated copy step. (found in SA396)
- The bap-web recipient's bare `poetry run pytest` fails before the suite at `CREATE DATABASE test_bap_web` because the host runtime role lacks CREATEDB; run the queued Phase 4 backend checks through the recipient's `make test-backend`/`QS_TEST_ENV` together with a database-creating test connection (the procedure's local-only setup or a dedicated role with CREATEDB). (found in SA396)
- A relative `scripts/test_e2e.sh` invocation fails before sourcing the lane helpers when `CDPATH` contains the repo root, because the script-directory lookup runs `cd` before `pwd`; the lookup predates SA612 and the retained lock path no longer depends on it. (found in SA612)
- A paired retry does not record a coverage failure discovered during its replay; the next full stage run records it. (found in SA615)
- `scripts/test_e2e_parallel.py::test_memory_guard_can_be_disabled` observed one active E2E lane instead of two under the full `make ci` static aggregate; it passed alone on the task tree and on `v90`. Harden the overlap wait or mark it load-sensitive. (found in SA615)
- The `sa391b-island-review` contract content check still names the retired SPA entry `frontend/src/main.tsx`; the migrated project resolves module-island dependencies through the surviving `frontend/src/alpine.ts` entry, so `quickscale status` keeps reporting the recorded step. (found in SA396)
- The failed-Alpine fallback detects a missing Alpine bundle, not a failed boot of a loaded bundle, so a failed boot script leaves the contact form cloaked and the mobile menu inert; a failed bundle load recovers. (found in SA396)
- Deleting `e2e.yml` removes the only `workflow_dispatch` entry point for a manual hosted E2E run;
  `verify.yml` is `workflow_call`-only and neither caller declares a dispatch trigger, so a manual
  rerun needs a dispatch caller or a separate small workflow. (found in SA625)
- `publish_procedure.md` Phase 4 trial-run fixture hardening, deferred by the 2026-12-11 triage: check
  namespace vacancy through the daemon (labelled containers and volumes, unreachable daemon fails),
  rebuild the fixture after a split repair after stopping and verifying its owned stack, and,
  optionally and never enforced, pin `manage` commands to the fixture's project. (found in SA624)
- Forms presets set `layout_hint` (`half_left`/`half_right`) and the schema exposes it, but the
  form page template never reads it, so fields always stack full-width. (found in SA531)
- The Forms retention backlog test matches the SQL batch limit as a substring (`LIMIT 2` also matches `LIMIT 200`); compare the numeric limit token instead. (found in SA532)
- The named-step guard test accepts unsigned and minus-prefixed decimal spellings only; an explicit unary plus would pass it. (found in SA514)
- CLI apply's locked runner still calls its stage groups in source order rather than iterating the registry; SA514 landed the named gates and checkpoints, not registry-driven dispatch. (found in SA514)
- Admin and model-form Blog image uploads (`Post.featured_image`, `AuthorProfile.avatar`) write their file before the row insert with no compensation when the insert fails; the same orphan class as the API upload service, for its own scoped task. (found in SA539)
- The release wheel long-description check renders with readme_renderer but inspects wheels only, not sdists; extend it to sdists. (found in QST22)
- The long-description check misjudges footnote edge cases: authored HTML fragment links in footnote continuations (incl. id= lookalikes in code text), and CommonMark-declared bodies parsed with GFM footnotes. (found in QST22)
- The split-ref refusal fixture seeds older branch heads in a local bare remote, but the CLI source-resolution path is not bound to that remote; bind the fixture remote if revisited. (found in SA570)
- The kit adoption check verifies both a module's present outer and nested `pyproject.toml` targets while dependency sync selects the nested one when both exist; align them on one precedence rule if a shipped split carries both. (found in SA570)
- A lock-free `DatabaseCache` lookup can still trigger Django's read-side cleanup of an expired legacy cache row after upgrade and delete a fresh replacement written under that key, costing one cache hit (never withdrawn data); user triage 2026-12-15 accepted this outside SA540's closure criteria. (found in SA540)
- The shipped contract declaration's header prose still describes package proof by the declared
  pin floor; the version-keyed declaration rewrite should restate it as the effective lockstep
  pin state (declared bounds, resolved lock, installed distributions). (found in SA571)
- The manual-continuation preview lists a fixed set of pending steps instead of deriving them
  from the stations that apply to the donor (app-less, no-history, carried), so it can show
  inapplicable steps or omit identity write targets; the live run still locks and completeness-
  checks before `migrate`. User triage 2026-12-17 deferred this out of SA618's closure. (found in SA618)
- Restoring an older valid local verification sidecar after a newer remote append overwrites the newer remote history on the next append, because the classifier accepts any readable reports list; recovery must restore the exact current generation. (found in SA525)
- The backups module integration run reports `_owner_probe.py` at 13% coverage, below the 80% per-file floor, identically on `v91`; its dedicated controls live in the core restore-boundary unit suite, outside the module-scoped coverage measurement. (found in SA525)
- The Railway adoption contract step's preview command omits `--json`, so an operator can accept a
  human-readable preview on a CLI whose structured response the deploy refuses after variable
  writes; point the step at Existing Services step 5's structured preview. (found in QST70)
- The recorded Railway route identity does not prove the database destination a restore
  actually used; track database destination proof separately from route identity. (found in QST38)
- Social's guide never names its orgs prerequisite, and the orgs, analytics and notifications
  guides carry no install recipe; add the prerequisite sentence and a named-or-picker recipe
  when those guides are next owned. (found in QST57)
- The immutable Blog routable-slug witness mismatches the shipped chained return statement; QST97 owns the successor after QST64 and QST81. (found in QST56)
- The copied public-pages detached-failure control matches a relative report-endpoint override as a substring instead of resolving it against the document base URL; resolve it if a project mounts the report view at a relative path. (found in QST45)
- Rule 3's scalar clause attributes only direct reads and same-scope simple aliases; cross-scope, receiver, walrus/container and multi-setting aliases of a manifest-typed read escape it, and no shipped Blog/Billing reader uses those shapes. (found in QST47)

**Additional activation watches.** Automated restore fencing, concurrent retention and
unattended multi-surface DR retry stay out of scope under Operating Scale (see the operator
concurrency row above). Existing scoped commands still report their actual outcome.

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder is the module-names watch and SA478.

**Coverage limits.** All three indexes are partial. QST72–QST74 resume §3c from the recorded
bases, preserving historical evidence and identifying the candidate separately. Capture service
measurements, browser results, remote approval and site evidence where available. Unavailable
evidence remains explicit. The 48 historical unverified coherence items retain that status.
The lists below include every non-complete active unit. Inert pairs remain in the index.

- QST72 · arch · sampled · `operability-cost-and-capacity`, `frontend-interaction-a11y`.
- QST72 · arch · partial · `delta-depth`.
- QST73 · tech · sampled · `I-correctness`, `II-concurrency`, `IV-resources-io`, `V-performance`, `VI-operability`, `VII-dependencies-pipeline`, `IX-data-handling`, `X-archetypes`, `subsystem-cli`, `subsystem-core`, `subsystem-modules`, `subsystem-ui`, `subsystem-release`, `matrix`, `previous-fix-variants-publication`, `previous-fix-variants-recovery`, `previous-fix-variants-environment`, `previous-fix-variants-browser`, `previous-fix-variants-events`, `previous-fix-variants-releases`, `variants-dr-env-copy-hides-follow-up`, `variants-railway-deploy-after-link-failure`, `variants-railway-upload-timeout-success`, `variants-empty-content-slug-breaks-index`, `variants-forms-required-field-no-answer`, `variants-forms-fractional-step`, `variants-backup-prune-incomplete-successor`, `variants-apply-partial-embed-advances-options`, `variants-apply-railway-marker-only`, `variants-blog-taxonomy-blank-links`, `variants-listings-sold-filter`, `variants-blog-rss-related-queries`, `variants-manual-release-member-test-env`, `variants-dr-plan-unavailable-ready`, `variants-backup-metadata-discards-readable-dump`, `variants-dr-resume-target-mismatch`, `variants-manual-testpypi-skipped-bytes`, `variants-social-missing-table-savepoint`, `variants-railway-summary-domain`, `variants-listings-filter-stale-head`, `variants-partial-save-publishes-markers`, `variants-hosted-e2e-chromium-cache`.
- QST73 · tech · blocked · `III-security`, `matrix-security`.
- QST73 · tech · partial · `VIII-tests`, `failure-scenarios`, `delta-read`, `fix-regression`, `test-diff`, `closure-reconciliation`, `variant-analysis`.
- QST74 · coherence · partial · `modules/B`, `modules/C`, `modules/D`, `modules/G`, `modules/M`, `modules/O`, `modules/R`, `modules/S`, `modules/T`, `modules/V`, `cli/D`, `cli/E`, `cli/J`, `cli/K`, `cli/O`, `cli/R`, `cli/T`, `django-commands/J`, `http/E`, `http/F`, `http/H`, `http/I`, `http/K`, `http/S`, `http/T`, `http/V`, `ui/A`, `ui/M`, `ui/O`, `ui/P`, `ui/Q`, `ui/R`, `generated/L`, `generated/O`, `generated/R`, `deployment/B`, `validation/M`, `validation/N`, `release/U`, `adoption/R`.
- QST74 · coherence · blocked · `generated/U`.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)
- [Ticket-ID exceptions](../planning/ticket-id-exceptions.md)

Changes to this schedule must pass
`poetry run python scripts/roadmap_tool.py check`,
`poetry run python scripts/roadmap_tool.py sync --check`,
`poetry run python scripts/roadmap_tool.py check-audits` and
`poetry run python scripts/roadmap_tool.py check-ids`;
the controls run as `poetry run pytest scripts/test_roadmap_tool.py -q -o addopts= --no-cov`.
Roadmap tool: `ready --base v91 [--json]` reports track readiness; a track is in progress while its
worktree has uncommitted changes or commits the base branch lacks, or its state row records
progress; `sync --base v91` writes the board.
