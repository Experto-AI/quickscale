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
- **Plan first.** A task marked **Plan first** must settle a design, contract or placement before
  code. It runs as two Adaptive cycles. The first is read-only: scouts gather the evidence and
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
  append-only step additions to the declaration's `contract_steps/<release>.yml` files are serialized at merge (rebase on `v91`
  first), not by dependency edges.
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
| QST46 | Restore baseline import and complexity gates | 2 | — | Required |
| QST34 | Bind manual staging and member tests to one build | 3 | — | Required |
| QST36 | Resolve one existing project before preflight | 2 | QST46 | Required |
| QST32 | Prove which recovery points must survive prune | 3 | QST46 | Required |
| QST30 | Finish the Railway IaC checkpoint review | 4 | QST46 | Required |
| QST18 | Resume the version-key writer checkpoint (C2) | 1 | QST36 | Required |
| QST43 | Make stock Forms answerable in a browser | 2 | — | Required |
| QST33 | Veto unsafe prune candidates | 3 | QST32 | Required |
| QST35 | Stop false Railway deployment success | 4 | QST30 | Required |
| QST37 | Reject package disagreement across lifecycle commands | 1 | QST18, QST35 | Required |
| QST44 | Keep Blog URLs and feeds usable with legacy data | 2 | — | Required |
| QST38 | Make DR plans and resumed receipts truthful | 3 | QST46 | Required |
| QST69 | Implement explicit module selection alongside the picker | 4 | QST36 | Required |
| QST48 | Finish apply adoption under the selected lock | 1 | QST18, QST37 | Required |
| QST45 | Protect Listings routes and synchronize filter metadata | 2 | — | Required |
| QST40 | Preserve admitted restore source identity | 3 | QST46 | Required |
| QST57 | Correct module installation and migration recipes | 4 | QST69 | Required |
| QST49 | Finish update adoption and reject stale finalization | 1 | QST48 | Required |
| QST47 | Guard ordinary settings reads in Blog and Billing | 2 | QST44 | Required |
| QST39 | Expose partial media sync to automation | 3 | QST38 | Required |
| QST55 | Require a working browser in release workflows | 4 | — | Required |
| QST50 | Finish deploy admission and confirmation | 1 | QST49 | Required |
| QST58 | Normalize Analytics, Auth and Backups flags | 2 | QST47 | Required |
| QST42 | Retain readable dumps on metadata failure | 3 | QST33, QST40 | Required |
| QST56 | Remove duplicate harness runs and derive provisioning counts | 4 | QST55 | Required |
| QST31 | Record outstanding installed module vintages | 1 | QST50 | Required |
| QST75 | Normalize CRM, Forms, Listings and Notifications flags | 2 | QST58, QST43, QST45 | Required |
| QST41 | Reconcile routed restore before issuing a receipt | 3 | QST40, QST38, QST42 | Required |
| QST68 | Publish reproducible gate guidance | 4 | QST56 | Required |
| QST63 | Prove installed module delivery before credit | 1 | QST31 | Required |
| QST54 | Isolate missing Social relations inside tenant transactions | 3 | — | Required |
| QST62 | Replace the local vintage history walk | 4 | QST50 | Required |
| QST59 | Complete scalar reader enforcement across all modules | 2 | QST75, QST54 | Required |
| QST51 | Preserve unapplied options after a partial embed | 3 | QST48 | Required |
| QST64 | Enforce structured evidence for new obligations | 4 | QST62, QST63 | Required |
| QST65 | Issue module successors without rewriting history | 1 | QST64, QST43, QST59 | Required |
| QST53 | Respect persisted publication state on partial saves | 2 | QST45, QST44 | Required |
| QST52 | Use provider link state for requested Apply deploys | 3 | QST51, QST35 | Required |
| QST19 | Restore hosted and publish vintage verification | 4 | QST64, QST68 | Required |
| QST66 | Prove the browser actually consumes analytics configuration | 1 | QST65 | Required |
| QST60 | Move Storage inventory transaction scope into support | 2 | QST59 | Required |
| QST70 | Rehearse site adoption of the Railway configuration | 4 | QST35 | Required |
| QST67 | Check build integrations at owned boundaries | 1 | QST66 | Required |
| QST61 | Check nested collection response shape | 2 | — | Required |
| QST71 | Verify the combined v0.91 candidate | 1 | QST46, QST36, QST30, QST18, QST32, QST35, QST37, QST33, QST38, QST48, QST34, QST39, QST49, QST43, QST40, QST50, QST44, QST42, QST31, QST45, QST41, QST62, QST69, QST47, QST63, QST55, QST58, QST51, QST56, QST54, QST64, QST57, QST75, QST52, QST68, QST59, QST65, QST53, QST19, QST60, QST66, QST61, QST67, QST70 | Required |
| QST72 | Continue the architecture audit | 1 | QST71 | Optional |
| QST74 | Continue the coherence audit | 2 | QST71 | Optional |
| QST73 | Continue the technical audit | 3 | QST71 | Optional |
| QST29 | Evaluate three-way merging of site-owned files | 4 | QST71 | Optional |

A dash means no open prerequisite. Each wave is a feasible set of concurrent deliveries, with no global barrier.
Run one delivery per track, skip blocked work only after reordering and syncing, and serialize merges.
Track 2 starts the baseline repairs while Track 3 tests manual publication against isolated indexes.
Run shared validation on the merged baseline. Tracks 1 and 4 retain their parked reviews.

### Track board

| Track | Before migration | Before publication | After release |
|---|---|---|---|
| 1 | — | QST18 → QST37 → QST48 → QST49 → QST50 → QST31 → QST63 → QST65 → QST66 → QST67 → QST71 | QST72 |
| 2 | — | QST46 → QST36 → QST43 → QST44 → QST45 → QST47 → QST58 → QST75 → QST59 → QST53 → QST60 → QST61 | QST74 |
| 3 | — | QST34 → QST32 → QST33 → QST38 → QST40 → QST39 → QST42 → QST41 → QST54 → QST51 → QST52 | QST73 |
| 4 | — | QST30 → QST35 → QST69 → QST57 → QST55 → QST56 → QST68 → QST62 → QST64 → QST19 → QST70 | QST29 |

```text
         Before migration                Before publication     After release
Track 1: — ► QST18 → QST37 … QST71 ► QST72
Track 2: — ► QST46 → QST36 … QST61 ► QST74
Track 3: — ► QST34 → QST32 … QST52 ► QST73
Track 4: — ► QST30 → QST35 … QST70 ► QST29
Next ready work: QST46 (Track 2), QST34 (Track 3)
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | QST18 | in progress; parked at 300ffd715 | resume after root and state handoff; 2026-12-18 triage kept F-009 only; last cycle | task + vintage + rollback review | clean review of b3b445a38..HEAD in queue | QST36 |
| 2 | QST46 | yes: no open dependency | yes, baseline reproduced | task + imports, quality and recovery tests | clean review in queue | — |
| 3 | QST34 | yes: no open dependency | yes, isolated staging fixtures | release + publish script tests | clean review in queue | — |
| 4 | QST30 | in progress; closeout b8c83b768 on wt-track4 | verify existing closeout against third triage and last-cycle limit | task + generated lane | after QST46 and clean review in queue | QST46 |

The state cells describe eligibility. Recheck Git status and gates after each handoff. A parked
checkpoint reserves its track. Restart its review from the merged prerequisite changes before resuming.

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| QST46 | QST18 and QST30 baseline failures on v91 | 2-full | 2 | — | A |
| QST34 | tech `manual-testpypi-skipped-bytes`, coherence `manual-testpypi-candidate`, tech `manual-release-member-test-env`, coherence `manual-release-test-environment` · gaps 80, 89 | 2-full | 3 | — | A |
| QST36 | arch `project-target-identity-unbound` | 2-full | 2 | QST46 | B |
| QST32 | tech `backup-prune-incomplete-successor` | 2-full | 3 | QST46 | B |
| QST30 | Railway Config as Code decision and third triage, 2026-12-18 | 2-full | 4 | QST46 | B |
| QST18 | arch `upgrade-path-manual-ledger` | 2-full | 1 | QST36 | C |
| QST43 | tech `forms-required-field-no-answer`, tech `forms-fractional-step`, coherence `forms-answerable-definitions`, coherence `forms-number-step` · gaps 85, 86 | 2-full | 2 | — | C |
| QST33 | tech `backup-prune-incomplete-successor` | 2-full | 3 | QST32 | C |
| QST35 | tech `railway-deploy-after-link-failure`, tech `railway-upload-timeout-success`, tech `railway-summary-domain`, coherence `railway-submission-outcome`, coherence `railway-domain-summary` · gaps 81, 95 | 2-full | 4 | QST30 | C |
| QST37 | arch `project-target-identity-unbound` | 2-full | 1 | QST18, QST35 | D |
| QST44 | tech `empty-content-slug-breaks-index`, tech `blog-taxonomy-blank-links`, tech `blog-rss-related-queries`, coherence `blog-taxonomy-linkability` · gaps 84 | 2-full | 2 | — | D |
| QST38 | tech `dr-env-copy-hides-follow-up`, tech `dr-plan-unavailable-ready`, tech `dr-resume-target-mismatch` | 2-full | 3 | QST46 | D |
| QST69 | coherence `module-plan-add-examples` · gaps 88 | 2-full | 4 | QST36 | D |
| QST48 | arch `upgrade-path-manual-ledger`, arch `project-target-identity-unbound` | 2-full | 1 | QST18, QST37 | E |
| QST45 | tech `empty-content-slug-breaks-index`, tech `listings-sold-filter`, tech `listings-filter-stale-head`, coherence `listings-filter-stale-head`, coherence `listings-filter-domain` · gaps 92, 93 | 2-full | 2 | — | E |
| QST40 | arch `dr-execute-receipts-after-effects` | 2-full | 3 | QST46 | E |
| QST57 | coherence `orgs-manual-route-mount`, coherence `module-plan-add-examples`, coherence `module-migration-guidance`, coherence `manual-orgs-prerequisites` · gaps 83, 88, 96, 97 | 2-full | 4 | QST69 | E |
| QST49 | arch `upgrade-path-manual-ledger` | 2-full | 1 | QST48 | F |
| QST47 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-full | 2 | QST44 | F |
| QST39 | coherence `command-failure-exit-contract` · gaps 82 | 2-fast | 3 | QST38 | F |
| QST55 | tech `hosted-e2e-chromium-cache`, coherence `release-browser-required` · gaps 91 | 2-full | 4 | — | F |
| QST50 | arch `upgrade-path-manual-ledger` | 2-full | 1 | QST49 | G |
| QST58 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-fast | 2 | QST47 | G |
| QST42 | tech `backup-metadata-discards-readable-dump` | 2-full | 3 | QST33, QST40 | G |
| QST56 | coherence `module-discovery-count-consumers`, coherence `hosted-harness-repeat` · gaps 98, 101 | 2-full | 4 | QST55 | G |
| QST31 | arch `upgrade-path-manual-ledger` | 2-full | 1 | QST50 | H |
| QST75 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-fast | 2 | QST58, QST43, QST45 | H |
| QST41 | arch `dr-execute-receipts-after-effects` | 2-full | 3 | QST40, QST38, QST42 | H |
| QST68 | coherence `vintage-check-discovery`, coherence `gate-suite-reproduction` · gaps 100, 102 | 2-fast | 4 | QST56 | H |
| QST63 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST31 | I |
| QST54 | tech `social-missing-table-savepoint` | 2-full | 3 | — | I |
| QST62 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST50 | I |
| QST59 | coherence `settings-reader-coercion-defaults` · gaps 52 | 2-fast | 2 | QST75, QST54 | J |
| QST51 | tech `apply-partial-embed-advances-options` | 2-full | 3 | QST48 | J |
| QST64 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks`, coherence `adoption-project-policy-checks` · gaps 90, 94 | 2-full | 4 | QST62, QST63 | J |
| QST65 | arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · gaps 90 | 2-full | 1 | QST64, QST43, QST59 | K |
| QST53 | tech `partial-save-publishes-markers` | 2-full | 2 | QST45, QST44 | K |
| QST52 | tech `apply-railway-marker-only`, coherence `railway-link-discovery` · gaps 87 | 2-full | 3 | QST51, QST35 | K |
| QST19 | arch `upgrade-path-manual-ledger`, coherence `vintage-check-discovery` · gaps 100 | 2-full | 4 | QST64, QST68 | K |
| QST66 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · gaps 94, 90 | 2-full | 1 | QST65 | L |
| QST60 | coherence `command-off-refusal-and-atomic` · gaps 99 | 2-full | 2 | QST59 | L |
| QST70 | QST30 downstream prerequisite for bap-web and experto-ai-web | 2-full | 4 | QST35 | L |
| QST67 | arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · gaps 94 | 2-full | 1 | QST66 | M |
| QST61 | coherence `http-api-shape` · gaps 77 | 2-full | 2 | — | M |
| QST71 | v0.91 release decision and validation policy | 2-full | 1 | QST46, QST36, QST30, QST18, QST32, QST35, QST37, QST33, QST38, QST48, QST34, QST39, QST49, QST43, QST40, QST50, QST44, QST42, QST31, QST45, QST41, QST62, QST69, QST47, QST63, QST55, QST58, QST51, QST56, QST54, QST64, QST57, QST75, QST52, QST68, QST59, QST65, QST53, QST19, QST60, QST66, QST61, QST67, QST70 | N |
| QST72 | partial audit continuation under §3c | 2-full | 1 | QST71 | O |
| QST74 | partial audit continuation under §3c | 2-full | 2 | QST71 | O |
| QST73 | partial audit continuation under §3c | 2-full | 3 | QST71 | O |
| QST29 | arch `upgrade-path-manual-ledger` | 2-full | 4 | QST71 | O |

The import and complexity repairs unblock both saved reviews. Resolve the project root before
integrating the parked writer. Railway submission and project identity then converge on deploy,
while backup retention, DR reporting and public pages use distinct fixtures. Apply, update and
deploy share the dual reader. The local gate and installed proof meet before enforcing new
obligations. CI projection changes follow the browser and harness work. QST71 joins every required
delivery. The optional passes use that fixed candidate. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns project identity consumers, adoption writers, installed proof and release closeout.
  Hand off `_state.py` and the apply tests to Track 3 after QST48. QST63 supplies the installed
  proof for Track 4’s QST64. Track 1 then issues successors starting with QST65.
- Track 2 owns baseline repairs, the project resolver, public pages and module conventions.
  Hand off `_state.py` and `_context.py` to Track 1 after QST46 and QST36 respectively.
  The final settings sweep waits for Track 3’s Social fix and feeds QST65.
- Track 3 owns manual staging, retention, recovery commands, Social savepoints and apply retries.
  Keep publication fixtures separate from Track 4’s hosted workflows. Use QST35’s provider
  outcome rules in QST52.
- Track 4 owns Railway, module selection and guides, CI and vintage gates, and the optional
  three-way merge study. Hand off `deployment_commands.py` to Track 1 after QST35. Verify the QST30
  branch closeout against the current board before merging. Retain the newer QST18 triage.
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
an `archive/<id>-<slice>` branch, and only then may the track checkout move to the integration branch. Merge the integration branch `v91` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
the roadmap consistency suite and the task's focused checks. Merge only the reviewed delivery through
the serialized queue, then update the track states.

## Work

Files identify the starting ownership. Read the matching audit evidence and inspect current callers
before editing. Every task includes focused regression tests, guard and guidance updates, a changelog
line and audit reconciliation. Delete delivered bodies and schedule rows at merge. New IDs use QST.
Track 2 maintains the roadmap tool. Emitted ID cleanup stays with N11.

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

- [ ] **QST18 — Resume the version-key writer checkpoint (C2). Tier 2-full, Track 1.**
  Before publication. **Scope** Resume the existing delta only. A0–C1 landed. Review all checkpoint files, including incidental C3 fixes, against the new root and refactored snapshot. Keep the approved plan in the v91 history at 63d17f3a3, roadmap line 338.
  **Files** `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/src/quickscale_cli/commands/_apply_evidence.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_tokens.py`, `quickscale_cli/src/quickscale_cli/commands/_context.py`, `docs/technical/user_manual.md`.
  **Acceptance** New adoptions use release keys. Preserve legacy union, monotonic contiguous completion and independent floor. A gap, membership change or failed witness cannot receive false credit. Rehearse both migrated shapes, 0.89 refusal, absent floor and interrupted repeat before publishing. Rollback stops at the dual reader.
  **Checkpoint** C2 `300ffd715` on
  `wt-track1`, not merged, red: pre-existing `check-split-facade-imports` and `quality`
  (4 critical complexity functions, `_state._build_project_state_snapshot` 24 unchanged);
  salvage `refs/salvage/QST18-20261218T1947`. Done: version-key writers, legacy union,
  monotonic `contract_version` with failed-proof holds, fresh/first-install/legacy-recovery
  keys, acknowledgement forwarding, dual-read no-delta completion, marker/scalar reporting,
  docs/regressions (green 142/150/30); Cycle 3 round 4 rollback-wording F-009 fixed in
  checkpoint, not independently reviewed; remaining C3a, C3b and C4 work is in QST48–QST50.
  **Closure criteria** (in order) (1) Independent review confirms the user-manual
  rollback paragraph restricts supported downgrade to the immediately preceding dual-read
  build and warns `0.90.0` and earlier CLIs cannot read release keys and scalar clearing
  does not make them. (2) Merge current `v91`, re-review `b3b445a38..HEAD` including
  the checkpoint, add one CHANGELOG C2 line at delivery, run `make check-task`,
  `make check-project-contract-vintage` and roadmap checks; merge back only clean.
  **Triage** (user, 2026-12-18) C2 ended Cycle 3 unclean, so it stopped for triage. Kept: the
  rollback-wording finding, closure criterion (1). F-011..F-014 were fixed and closed in Cycle 3
  round 4; nothing is deferred. The resume is the last cycle: merge when its review has no
  blocking finding; if it ends unclean, stop for triage again.
  **Resume** Read `git log -1 300ffd715` first. The next delivery reviews
  `b3b445a38..HEAD` as one delta, checkpoint included.
  **Dependencies** QST36.
  **Sizing** One saved writer delta and its existing regression suite. No independent reader rollout.
  **Gate** Task + vintage + roadmap checks.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST37 — Reject package disagreement across lifecycle commands. Tier 2-full, Track 1.**
  Before publication. **Scope** Reuse the resolved root and compare desired, recorded and selected package identity before delta, update, removal or deploy.
  **Files** `quickscale_core/src/quickscale_core/schema/delta.py`, `quickscale_cli/src/quickscale_cli/commands/_context_wiring.py`, `quickscale_cli/src/quickscale_cli/commands/_module_update_flow.py`, `quickscale_cli/src/quickscale_cli/commands/_remove_plan.py`, `quickscale_cli/src/quickscale_cli/commands/deployment_commands.py`.
  **Acceptance** A package-only edit cannot report a match. All commands select the same lock or refuse without effects. Repeat the migration fixture and retain standalone creation and normal plan output.
  **Dependencies** QST18, QST35.
  **Sizing** Resolve differences between config and applied identity without enabling package renames.
  **Gate** Task + cross-command target matrix.
  why → arch `project-target-identity-unbound`

- [ ] **QST48 — Finish apply adoption under the selected lock. Tier 2-full, Track 1.**
  Before publication. **Scope** Complete the remaining C3a preflight and record paths. Reuse the C2 completion predicate and carry confirmation through staged recovery retry.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_context_contract.py`, `quickscale_cli/src/quickscale_cli/commands/_context.py`, `quickscale_cli/src/quickscale_cli/commands/_steps_lock.py`, `quickscale_cli/src/quickscale_cli/commands/apply_command.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`.
  **Acceptance** Full and partial records agree before and after a resolved patch. Retry retains flags, rechecks applicable evidence and refuses stale intent without changing legacy tokens.
  **Dependencies** QST18, QST37.
  **Sizing** Discover residual callers after checkpoint integration.
  **Gate** Task + vintage + staged apply recovery.
  why → arch `upgrade-path-manual-ledger`, arch `project-target-identity-unbound`

- [ ] **QST49 — Finish update adoption and reject stale finalization. Tier 2-full, Track 1.**
  Before publication. **Scope** Finish C3b by rechecking applicable installed targets before locked publication, including plain update.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_module_update_flow.py`, `quickscale_cli/src/quickscale_cli/commands/_module_update_finalize.py`, `quickscale_cli/tests/commands/test_module_update_ownership.py`.
  **Acceptance** Stale targets or an interrupted journal cannot advance completion. Both migrated shapes converge to byte-identical repeat state with the contiguous-gap and new-membership fixtures.
  **Dependencies** QST48.
  **Sizing** Trace preflight, journal and retry together.
  **Gate** Task + vintage + update journal tests.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST50 — Finish deploy admission and confirmation. Tier 2-full, Track 1.**
  Before publication. **Scope** Complete C4 deploy admission, lock repair and confirmation through the dual reader. Close the version-key rollout without repeating the A2 changelog entry.
  **Files** `quickscale_cli/src/quickscale_cli/commands/deployment_commands.py`, `quickscale_cli/tests/commands/test_deployment_commands.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`.
  **Acceptance** Apply, update, deploy and status agree on ordered pending IDs. Known below-floor refuses before reads. Absent floor retains diagnostics. Two status runs preserve bytes and JSON. Repeat both migrated shapes and pre-floor controls.
  **Dependencies** QST49.
  **Sizing** Check final consumer parity after the Railway changes.
  **Gate** Task + vintage + deploy and migrated-shape probes.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST31 — Record outstanding installed module vintages. Tier 2-full, Track 1.**
  Before publication. **Scope** When the project is already recorded, let explicit confirmation handle the applicable outstanding installed module independently.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_reporting.py`, `quickscale_core/src/quickscale_core/contracts/adoption_verification.py`, `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`.
  **Acceptance** An uncredited module can be recorded with evidence or gets a refusal naming recovery. A scalar alone cannot clear it. A repeated confirmation is byte-identical.
  **Dependencies** QST50.
  **Sizing** Trace project and module predicates under the lock.
  **Gate** Task + vintage + confirmation tests.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST63 — Prove installed module delivery before credit. Tier 2-full, Track 1.**
  Before publication. **Scope** Compare final installed module content to the approved seal with enumerated managed exceptions. Pilot Forms in read-only proof mode. Separate module delivery from custom host actions.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_module_update_seal.py`, `quickscale_cli/src/quickscale_cli/commands/_module_update_finalize.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`, `quickscale_core/src/quickscale_core/contracts/adoption_verification.py`, `quickscale_cli/tests/commands/test_module_update_ownership.py`.
  **Acceptance** An unchanged sealed result proves delivery after an upstream helper rename. A stale local merge, unknown exception or edited file stays pending with upstream or override guidance. No token writes or host rewrites in this slice.
  **Dependencies** QST31.
  **Sizing** Trace seal material and final merge boundaries on both migrated shapes.
  **Gate** Task + vintage + sealed Forms update fixtures.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST65 — Issue module successors without rewriting history. Tier 2-full, Track 1.**
  Before publication. **Scope** Pilot one Forms successor then apply the same proof to module-only orders 230–238, 241, 242, 245 and 247–249 after checking actual applicability. Keep custom form actions explicit. Reserve mixed 244 for the analytics task.
  **Files** `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`, `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`.
  **Acceptance** On both migrated shapes exercise stale, absent, interrupted and sealed cases before enabling credit. Missing proof stays pending, an internal rename needs no new host predicate, existing aliases remain readable and repeat writes are identical.
  **Dependencies** QST64, QST43, QST59.
  **Sizing** One repeated declaration pattern behind a tested dual reader. Split any exceptional consumer before publication.
  **Gate** Task + vintage + migrated update and rollback probes.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-embedded-source-checks` · guard 90

- [ ] **QST66 — Prove the browser actually consumes analytics configuration. Tier 2-full, Track 1.**
  Before publication. **Scope** Move shared browser reading into a hash-tracked managed asset behind a stable host import. Put CSP policy behind the kit or package call. Supersede mixed 244 and the informational credit with separate delivery and consumer evidence.
  **Files** `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analytics.ts`, `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`, `quickscale_core/src/quickscale_core/generator/generator.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_core/tests/test_generated_csp.py`.
  **Acceptance** Render a custom shell and both migrated builds. An old build-time reader, missing DOM consumer or absent import stays pending even with correct settings. A working browser reads the configured host with CSP intact. Overrides survive.
  **Dependencies** QST65.
  **Sizing** Verify compiled output, host integration and the shared settings boundary.
  **Gate** Task + vintage + generated-project lane and browser CSP tests.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks`, coherence `adoption-embedded-source-checks` · guard 94, 90

- [ ] **QST67 — Check build integrations at owned boundaries. Tier 2-full, Track 1.**
  Before publication. **Scope** Move shared frontend copy and install policy into managed regions or helpers. Add successors for 240 and any landed Compose 250 equivalent. Check actual IDs first because the coherence working tree included an extra Compose patch.
  **Files** `quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2`, `quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `scripts/contract_step_zones.py`.
  **Acceptance** A commented copy or flag outside the region fails. A valid hook accepts custom surrounding code. Build and serve a nested public asset and exercise unattended install recovery where supported. If 250 is absent retain a rejecting fixture and record the basis.
  **Dependencies** QST66.
  **Sizing** Check ownership and rendered container behavior without replacing edited files.
  **Gate** Task + vintage + generated-project Docker build and Compose tests.
  why → arch `upgrade-path-manual-ledger`, coherence `adoption-project-policy-checks` · guard 94

- [ ] **QST71 — Verify the combined v0.91 candidate. Tier 2-full, Track 1.**
  Before publication. **Scope** Reconcile required merges, audit IDs and guard evidence. Refresh both migrated shapes and fresh installed wheel on one candidate. Record remaining watches, adoption actions and operator gates.
  **Files** `docs/technical/roadmap.md`, `CHANGELOG.md`, `docs/planning/post-release-update-evidence.md`.
  **Acceptance** All other required rows have evidence, including the two site plans. Re-run update twice, roles, routes, generated browser journeys, isolated DR recovery and simulated exact-file promotion. Record candidate SHA and green hosted run. No automatic publish or deployment.
  **Dependencies** All required rows listed in the schedule.
  **Sizing** Cross-environment verification on a fixed tree, without production effects.
  **Gate** Release + roadmap controls, module seals and installed candidate checks.
  why → v0.91 release decision and validation policy

- [ ] **QST72 — Continue the architecture audit. Tier 2-full, Track 1.**
  After release. **Scope** Recheck the 34 isolated patches and merge context, real capacity evidence and rendered keyboard/focus behavior. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/arch-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 2 — Project setup, public pages and module conventions

- [ ] **QST46 — Restore baseline import and complexity gates. Tier 2-full, Track 2.**
  Before publication. **Scope** Import BackupError and BackupStageError from _errors and _safe_failures directly. Extract sidecar classification from _capture_one_snapshot_sidecar without altering write order. Extract decision helpers from _build_project_state_snapshot, _parse_ledger and checkpoint_step on v91. Coordinate the _state.py handoff before resuming the parked writer.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/_adapter_post_restore.py`, `quickscale_core/src/quickscale_core/dr_engine/_sidecar.py`, `quickscale_core/tests/test_dr_engine_orchestration.py`, `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_core/src/quickscale_core/apply/ledger.py`, `quickscale_core/src/quickscale_core/apply/executor.py`, `quickscale_cli/tests/test_apply_command_extended.py`.
  **Acceptance** Both facade violations disappear, exception identity is unchanged and sidecar CC falls below 21. Cover append failure and successful capture. All four critical functions including the sidecar are below 21. Preserve serialized bytes, invalid-ledger refusals and checkpoint order. Reproduce the duplication scan on a supported runner and report any infrastructure failure separately.
  **Dependencies** Independent.
  **Sizing** Five production files share one failing task gate. Trace persistence and failure ordering before mechanical extractions.
  **Gate** Task + `make check-split-facade-imports`, `make quality`, sidecar and apply recovery controls.
  why → QST18 and QST30 baseline failures on v91

- [ ] **QST36 — Resolve one existing project before preflight. Tier 2-full, Track 2.**
  Before publication. **Scope** Share resolution beside the selected configuration across plan, status and raw/parsed apply. Recheck under the selected lock and refuse ambiguous roots or changed identity before any write.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_generation_target.py`, `quickscale_cli/src/quickscale_cli/commands/apply_support.py`, `quickscale_cli/src/quickscale_cli/commands/_context.py`, `quickscale_cli/src/quickscale_cli/commands/_plan_validation.py`, `quickscale_cli/src/quickscale_cli/commands/_status_context.py`.
  **Acceptance** Before and after the migration swap the version-suffixed parent owns the lock and journal. Test missing and occupied children, parent recovery, symlinks and explicit standalone creation. Never create an unintended child.
  **Dependencies** QST46.
  **Sizing** Trace path selection and refusal through CLI fixtures. No move or rename.
  **Gate** Task + plan/status/apply migration fixtures.
  why → arch `project-target-identity-unbound`

- [ ] **QST43 — Make stock Forms answerable in a browser. Tier 2-full, Track 2.**
  Before publication. **Scope** Expose options inline and validate active required choices at editor and model validation. Refuse required hidden fields without a stock value source in the stock editor. Set step="any" for unquantized numbers only.
  **Files** `quickscale_modules/forms/src/quickscale_modules_forms/admin.py`, `quickscale_modules/forms/src/quickscale_modules_forms/models.py`, `quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html`, `quickscale_modules/forms/tests/test_admin.py`, `quickscale_modules/forms/tests/test_scalar_field_contract.py`.
  **Acceptance** Exercise all eleven types. Reject blank-only choices, accept populated radio/select, false, drafts, optional hidden and host-supplied values. Submit -3.5 from blank and an integer through Chromium and POST. Reject out-of-range values and preserve currency steps. Document repair for existing definitions and overrides.
  **Threat model** Editors and public respondents.
  **Dependencies** Independent.
  **Sizing** Reconcile editor, model and browser validation.
  **Gate** Task + Forms admin, scalar and rendered submissions.
  why → tech `forms-required-field-no-answer`, tech `forms-fractional-step`, coherence `forms-answerable-definitions`, coherence `forms-number-step` · guard 85, 86

- [ ] **QST44 — Keep Blog URLs and feeds usable with legacy data. Tier 2-full, Track 2.**
  Before publication. **Scope** Reject publication when explicit and derived slugs both fail. Omit unroutable legacy posts from public URL producers, list them for manual repair and render unlinked taxonomy text. Join author/category and prefetch tags for RSS.
  **Files** `quickscale_modules/blog/src/quickscale_modules_blog/admin.py`, `quickscale_modules/blog/src/quickscale_modules_blog/views.py`, `quickscale_modules/blog/src/quickscale_modules_blog/_sitemap.py`, `quickscale_modules/blog/src/quickscale_modules_blog/feeds.py`, `quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/post_detail.html`, `quickscale_modules/blog/tests/test_views.py`.
  **Acceptance** Mixed fixtures keep index, detail, cards, feed and sitemap usable. Blank categories and tags have text but no locations. Preserve valid URLs and redirects. Compare related query counts at one and twenty populated posts.
  **Dependencies** Independent.
  **Sizing** Trace URL producers and ORM evaluation together.
  **Gate** Task + Blog views, sitemap and feed query tests.
  why → tech `empty-content-slug-breaks-index`, tech `blog-taxonomy-blank-links`, tech `blog-rss-related-queries`, coherence `blog-taxonomy-linkability` · guard 84

- [ ] **QST45 — Protect Listings routes and synchronize filter metadata. Tier 2-full, Track 2.**
  Before publication. **Scope** Reject unusable publication slugs, isolate legacy rows for manual repair and omit them from URL producers. Remove Sold from public choices. Update head metadata with enhanced results and history restoration.
  **Files** `quickscale_modules/listings/src/quickscale_modules_listings/admin.py`, `quickscale_modules/listings/src/quickscale_modules_listings/views.py`, `quickscale_modules/listings/src/quickscale_modules_listings/_sitemap.py`, `quickscale_modules/listings/src/quickscale_modules_listings/templates/quickscale_listings/listing_list.html`, `quickscale_modules/listings/tests/test_views.py`, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/public-pages.spec.ts`.
  **Acceptance** Mixed legacy data renders lists and sitemap, valid URLs stay stable. Every offered option has a visible match. Old sold queries expose nothing private. Compare robots and canonical with direct loads after filter, clear, back and forward without reloading. Check Blog as control.
  **Dependencies** Independent.
  **Sizing** Requires rendered history and visibility checks.
  **Gate** Task + Listings views, sitemap and public-pages browser spec.
  why → tech `empty-content-slug-breaks-index`, tech `listings-sold-filter`, tech `listings-filter-stale-head`, coherence `listings-filter-stale-head`, coherence `listings-filter-domain` · guard 92, 93

- [ ] **QST47 — Guard ordinary settings reads in Blog and Billing. Tier 2-full, Track 2.**
  Before publication. **Scope** Reuse snapshot scalar detection in the ordinary-reader guard. Enable it first for Blog and Billing. Remove redundant casts around flags and upload limits.
  **Files** `scripts/module_conventions/_settings_reads.py`, `scripts/module_conventions/_settings_snapshots.py`, `quickscale_modules/blog/src/quickscale_modules_blog/services.py`, `quickscale_modules/blog/src/quickscale_modules_blog/checks.py`, `quickscale_modules/billing/src/quickscale_modules_billing/_settings.py`, `quickscale_modules/billing/src/quickscale_modules_billing/apps.py`.
  **Acceptance** Reproduce the 22 sites on the audit basis. Reject wrapped manifest scalars, accept direct values, derived operations and tuple copies. Keep startup rejection, upload limits and service types.
  **Dependencies** QST44.
  **Sizing** Trace settings declarations and the existing snapshot rules before activation.
  **Gate** Task + `make check-module-conventions` and Blog/Billing settings tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST58 — Normalize Analytics, Auth and Backups flags. Tier 2-fast, Track 2.**
  Before publication. **Scope** Extend the tested scalar rule to Analytics, Auth and Backups. Normalize the enabled readers and Backups check.
  **Files** `scripts/module_conventions/_settings_reads.py`, `quickscale_modules/analytics/src/quickscale_modules_analytics/services.py`, `quickscale_modules/auth/src/quickscale_modules_auth/services.py`, `quickscale_modules/backups/src/quickscale_modules_backups/services.py`, `quickscale_modules/backups/src/quickscale_modules_backups/checks.py`.
  **Acceptance** Invalid configuration still fails startup. Direct reads preserve typed flags. A cast reintroduced in a service or startup check fails the guard.
  **Dependencies** QST47.
  **Sizing** Known mechanical edits behind the tested rule.
  **Gate** Task + `make check-module-conventions` and affected module tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST75 — Normalize CRM, Forms, Listings and Notifications flags. Tier 2-fast, Track 2.**
  Before publication. **Scope** Extend ordinary scalar checks to these four modules and remove their enabled-flag wrappers.
  **Files** `scripts/module_conventions/_settings_reads.py`, `quickscale_modules/crm/src/quickscale_modules_crm/services.py`, `quickscale_modules/forms/src/quickscale_modules_forms/services.py`, `quickscale_modules/listings/src/quickscale_modules_listings/services.py`, `quickscale_modules/notifications/src/quickscale_modules_notifications/_settings.py`.
  **Acceptance** Enabled and disabled configurations keep their service behavior. Provider settings survive Notifications disablement. A wrapped boolean fails the guard.
  **Dependencies** QST58, QST43, QST45.
  **Sizing** Same established predicate and known consumer tests.
  **Gate** Task + `make check-module-conventions` and module settings tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST59 — Complete scalar reader enforcement across all modules. Tier 2-fast, Track 2.**
  Before publication. **Scope** Finish Orgs, Social and Storage including URL reads. Discover every shipped module by default and remove transitional scoping.
  **Files** `scripts/module_conventions/_settings_reads.py`, `quickscale_modules/orgs/src/quickscale_modules_orgs/services.py`, `quickscale_modules/social/src/quickscale_modules_social/services.py`, `quickscale_modules/storage/src/quickscale_modules_storage/services.py`, `quickscale_modules/storage/src/quickscale_modules_storage/checks.py`.
  **Acceptance** Reconcile all 22 original sites against the current tree. A new module with a wrapped flag fails. Preserve typed values, immutable sequences and Blog/Social snapshot controls.
  **Dependencies** QST75, QST54.
  **Sizing** Repeated mechanical edits share a single tested predicate.
  **Gate** Task + `make check-module-conventions` and module settings tests.
  why → coherence `settings-reader-coercion-defaults` · guard 52

- [ ] **QST53 — Respect persisted publication state on partial saves. Tier 2-full, Track 2.**
  Before publication. **Scope** Use persisted publication status when update_fields omits status. Keep real transitions and explicit field selections intact.
  **Files** `quickscale_modules/orgs/src/quickscale_modules_orgs/models.py`, `quickscale_modules/blog/tests/test_models.py`, `quickscale_modules/listings/tests/test_models.py`.
  **Acceptance** Price-only and excerpt-only saves with an unsaved status leave drafts without history and returning 404. Full publication and withdrawal still produce expected timestamps and 410.
  **Dependencies** QST45, QST44.
  **Sizing** Verify both subclasses and partial ORM writes.
  **Gate** Task + Orgs, Blog and Listings model tests.
  why → tech `partial-save-publishes-markers`

- [ ] **QST60 — Move Storage inventory transaction scope into support. Tier 2-full, Track 2.**
  Before publication. **Scope** Extract the provider-present transaction context into a sibling support module. Scan the entire public command file for inline atomic blocks.
  **Files** `quickscale_modules/storage/src/quickscale_modules_storage/management/commands/quickscale_storage_media_inventory.py`, `scripts/module_conventions/_package_commands.py`, `quickscale_modules/storage/tests/test_media_inventory.py`.
  **Acceptance** Reject hidden helper transactions. Accept delegated scope. Preserve disabled and provider-absent behavior, preview, output and promotion rollback.
  **Dependencies** QST59.
  **Sizing** Trace transaction lifetime and command discovery.
  **Gate** Task + Storage inventory and convention controls.
  why → coherence `command-off-refusal-and-atomic` · guard 99

- [ ] **QST61 — Check nested collection response shape. Tier 2-full, Track 2.**
  Before publication. **Scope** Discover router GET actions and enforce pagination for single-collection envelopes independently of ordering.
  **Files** `scripts/module_conventions/_routes_http_api_rules.py`, `quickscale_core/tests/test_collection_ordering_contract.py`.
  **Acceptance** Reject an ordered unpaged list envelope. Accept both current CRM actions and the composite Orgs document. No response format changes.
  **Dependencies** Independent.
  **Sizing** Discover router action shapes and distinguish composite documents.
  **Gate** Task + HTTP convention and collection tests.
  why → coherence `http-api-shape` · guard 77

- [ ] **QST74 — Continue the coherence audit. Tier 2-full, Track 2.**
  After release. **Scope** Recheck partial population/aspect pairs and prior unverified items. Compare generated output with the installed wheel and record unavailable remote evidence. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/coherence-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 3 — Publishing, recovery and apply retries

- [ ] **QST34 — Bind manual staging and member tests to one build. Tier 2-full, Track 3.**
  Before publication. **Scope** Capture the root Poetry interpreter before entering members. Reuse hosted manifest verification after manual test/full staging, including skipped uploads, before success or a production prompt.
  **Files** `scripts/publish.sh`, `scripts/test_publish_script.py`.
  **Acceptance** Trace interpreter, working directory and suite for Core, CLI and UI in a fresh shell. Fake indexes reject absent or changed same-name bytes, accept identical retries. Preserve D6 production-only checks and approval. No real uploads.
  **Dependencies** Independent.
  **Sizing** Trace shell branches and environment selection. Changes only narrow admission.
  **Gate** Release + isolated publish script tests.
  why → tech `manual-testpypi-skipped-bytes`, coherence `manual-testpypi-candidate`, tech `manual-release-member-test-env`, coherence `manual-release-test-environment` · guard 80, 89

- [ ] **QST32 — Prove which recovery points must survive prune. Tier 2-full, Track 3.**
  Before publication. **Scope** Add a read-only completeness classifier using restore prerequisites. Replay the two retention slots without touching deletion paths.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/_prune.py`, `quickscale_core/src/quickscale_core/dr_engine/_report.py`, `quickscale_modules/backups/src/quickscale_modules_backups/_persistence_snapshots.py`, `quickscale_modules/backups/tests/test_services.py`.
  **Acceptance** With complete A then newer B missing a verification sidecar, select A and protect B’s readable dump. Exercise remote read errors, missing media, no complete set and repaired B. Distinguish unknown from proven incomplete.
  **Dependencies** QST46.
  **Sizing** Storage adapters and later append failures need investigation in fixtures.
  **Gate** Task + Backups retention and fake remote tests.
  why → tech `backup-prune-incomplete-successor`

- [ ] **QST33 — Veto unsafe prune candidates. Tier 2-full, Track 3.**
  Before publication. **Scope** Apply the classifier as additional exclusions to preview and execution. Keep existing pins, lease, owner checks and live dump protection. Never expand the old deletion set.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/_prune.py`, `quickscale_modules/backups/tests/test_services.py`.
  **Acceptance** Compare old and new candidate sets. Unknown eligibility or no safe fallback blocks deletion. Preview and actual prune on disposable copies keep A and B’s dump through failure and retry. After repair normal expiry can resume.
  **Threat model** Scheduled pruning and an interrupted append under D5.
  **Dependencies** QST32.
  **Sizing** Only subtract candidates. Check both selection and final recheck with scheduled invocation.
  **Gate** Task + isolated retention integration.
  why → tech `backup-prune-incomplete-successor`

- [ ] **QST38 — Make DR plans and resumed receipts truthful. Tier 2-full, Track 3.**
  Before publication. **Scope** Bind carried results to snapshot, route and effective destination before effects. Derive saved and printed readiness from manifest availability and outstanding work.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_dr_env_sync.py`, `quickscale_cli/src/quickscale_cli/commands/dr_output.py`, `quickscale_cli/src/quickscale_cli/commands/_dr_report.py`, `quickscale_cli/src/quickscale_cli/commands/dr_commands.py`, `quickscale_cli/tests/commands/test_dr_commands.py`.
  **Acceptance** Unavailable never reads ready. Successful writes with conflicts or missing values name unresolved keys only and return manual_required with exit 0. Failed writes stay partial. Reject changed or unprovable targets. Matching retries reuse only completed phases without replay.
  **Dependencies** QST46.
  **Sizing** Trace phase selection and legacy receipts through planning and execution.
  **Gate** Task + DR CLI text, JSON and saved-report tests.
  why → tech `dr-env-copy-hides-follow-up`, tech `dr-plan-unavailable-ready`, tech `dr-resume-target-mismatch`

- [ ] **QST40 — Preserve admitted restore source identity. Tier 2-full, Track 3.**
  Before publication. **Scope** Carry the resolved catalog artifact out of admission as a distinct source from an exported report. Prove matching identity before handing off. Keep the replacement engine unchanged.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/adapter.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_cli/src/quickscale_cli/commands/_dr_adapter.py`, `quickscale_core/tests/test_dr_engine_orchestration.py`.
  **Acceptance** With a recording adapter, reject pending, mismatched and missing catalog artifacts before invocation. Keep explicit saved-report operation without a catalog. No fallback between modes.
  **Dependencies** QST46.
  **Sizing** Trace source lifetime through the adapter with no new replacement authority.
  **Gate** Task + restore admission and bridge tests.
  why → arch `dr-execute-receipts-after-effects`

- [ ] **QST39 — Expose partial media sync to automation. Tier 2-fast, Track 3.**
  Before publication. **Scope** Map returned partial copies to command failure and explain how to inspect already copied files.
  **Files** `quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_sync_media.py`, `quickscale_modules/backups/tests/test_dr_management_commands.py`.
  **Acceptance** Feed CLI and Django the same missing-live-file adapter result. Require exit 1, one parseable JSON report and no success text. Complete copies and read-only previews still succeed.
  **Dependencies** QST38.
  **Sizing** Known adapter result and two fixed command controls.
  **Gate** Task + Django and CLI media command tests.
  why → coherence `command-failure-exit-contract` · guard 82

- [ ] **QST42 — Retain readable dumps on metadata failure. Tier 2-full, Track 3.**
  Before publication. **Scope** Route fresh and resumed migration-hash failures after a readable dump to existing uncataloged recovery guidance. Remove only the cleanup call for those bytes.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/_capture.py`, `quickscale_core/tests/test_dr_engine_orchestration.py`.
  **Acceptance** Verify the same path and hash survive failure and retry. Return failure, keep restore ineligible, explain manual cleanup and prove prune ignores the uncataloged copy.
  **Dependencies** QST33, QST40.
  **Sizing** Check both failure windows and retention interaction without granting cleanup rights.
  **Gate** Task + capture fault injection and retention tests.
  why → tech `backup-metadata-discards-readable-dump`

- [ ] **QST41 — Reconcile routed restore before issuing a receipt. Tier 2-full, Track 3.**
  Before publication. **Scope** Use the existing checked relink after catalog rewind, before verification append. Preserve evidence of completed or uncertain effects on failure and require manual reconciliation. No change to SQL, purge replay, writer admission or retry authority.
  **Files** `quickscale_core/src/quickscale_core/dr_engine/adapter.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_core/src/quickscale_core/dr_engine/_report.py`, `quickscale_cli/src/quickscale_cli/commands/dr_commands.py`, `quickscale_cli/tests/commands/test_dr_commands.py`.
  **Acceptance** In a disposable PostgreSQL drill capture then restore. Verify artifact identity, pins, replay result, one readable completion and resume without replacement. Inject failed relink, post-check, append and interruption. Never report success or suggest blind replay. Retest exported mode.
  **Dependencies** QST40, QST38, QST42.
  **Sizing** Integration spans the existing post-restore callback and receipt. Stop if it requires changing destructive operations.
  **Gate** Task + isolated Backups PostgreSQL drill and CLI resume tests.
  why → arch `dr-execute-receipts-after-effects`

- [ ] **QST54 — Isolate missing Social relations inside tenant transactions. Tier 2-full, Track 3.**
  Before publication. **Scope** Place each optional relation read in a nested savepoint. Classify missing-table errors after rollback and keep partition locking.
  **Files** `quickscale_modules/social/src/quickscale_modules_social/services.py`, `quickscale_modules/social/tests/test_services.py`.
  **Acceptance** Both builders return empty on cache miss inside org_scope with a missing table. A subsequent query succeeds. Other errors propagate and populated cache behavior holds.
  **Dependencies** Independent.
  **Sizing** Requires PostgreSQL transaction evidence.
  **Gate** Task + Social PostgreSQL integration.
  why → tech `social-missing-table-savepoint`

- [ ] **QST51 — Preserve unapplied options after a partial embed. Tier 2-full, Track 3.**
  Before publication. **Scope** Record only verified embed references on failure. Preserve previous options until wiring succeeds and keep the existing recovery path.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_steps.py`, `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/tests/test_apply_command_extended.py`.
  **Acceptance** Change Blog 10→20 then fail adding Listings after zero or one successful addition. Remove only the failed request. Next apply still wires 20 and a further run converges.
  **Dependencies** QST48.
  **Sizing** Partial state and recovery interact across stage boundaries.
  **Gate** Task + apply fault injection.
  why → tech `apply-partial-embed-advances-options`

- [ ] **QST52 — Use provider link state for requested Apply deploys. Tier 2-full, Track 3.**
  Before publication. **Scope** Share provider status lookup at the actual output path across intent, execution and recovery. Separate confirmed absence from unknown and revalidate the approved environment.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_apply_intent.py`, `quickscale_cli/src/quickscale_cli/commands/_finalize.py`, `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/src/quickscale_cli/utils/_railway_cli.py`, `quickscale_cli/tests/test_apply_command_extended.py`.
  **Acceptance** Linked without a marker can deploy with consent. A stale marker cannot authorize submission. Offline, changed target and prior ambiguous submission stop with guidance. No lookup triggers an unrequested deploy.
  **Threat model** Provider status changes or delayed responses.
  **Dependencies** QST51, QST35.
  **Sizing** Trace consent and existing receipts across recovery.
  **Gate** Task + simulated Railway status matrix.
  why → tech `apply-railway-marker-only`, coherence `railway-link-discovery` · guard 87

- [ ] **QST73 — Continue the technical audit. Tier 2-full, Track 3.**
  After release. **Scope** Continue recovery, lifecycle, service and pipeline variants in bounded subsystem batches with isolated failure fixtures. Use §3c on the units listed under Coverage limits. One bounded continuation pass per dispatch.
  **Files** `docs/others/tech-audit.md`.
  **Acceptance** Record basis, evidence, remaining units and next cursor in the index. Reconcile new findings into sized tasks or triggered watches. Keep unsupported closure claims out.
  **Dependencies** QST71.
  **Sizing** Evidence-first review across subsystems. Each pass has one audit and a fixed evidence budget.
  **Gate** Roadmap controls + validate the updated index.
  why → partial audit continuation under §3c

### Track 4 — Railway, module selection and validation gates

- [ ] **QST30 — Finish the Railway IaC checkpoint review. Tier 2-full, Track 4.**
  Before publication. **Scope** Keep the third triage scope on `wt-track4`. Closeout commit `b8c83b768` is on that branch only. Confirm its review status and reconcile the branch’s closed row with this schedule at integration. The existing delta generates `.railway/railway.py`, runs plan before apply and retires API settings writes. Site adoption belongs to QST70.
  **Files** `quickscale_cli/src/quickscale_cli/commands/_deploy_service_config.py`, `docs/deployment/railway-config-as-code.md`, `docs/deployment/railway.md`, `quickscale_cli/tests/test_railway_manual_deploy_guidance.py`.
  **Acceptance** Preserve generated settings, refuse undeclared variable or volume loss and verify the two retained closure criteria below. No remote apply.
  **Progress** Checkpoint `308ebee2b64d4af03120140e980615a335416b14` on `wt-track4`, not merged, green at change tier (guidance suite 19 passed; `make check-change` exit 0; `make check-task` red only on pre-existing `v91` failures: split-facade dr_engine violations and offline smoke-interpreter provisioning, identical on `v91`). The three triage criteria from `46c4ce7e9` are implemented in the checkpoint delta; review stopped blocked after the post-triage cycle. The third user triage (2026-12-18) kept criterion (1) and only the combined write-plan-apply control of (2); this is the last cycle: merge when its review has no blocking finding.
  **Closure criteria** (1) Manual IaC apply prerequisite: the deploy guide's manual sequence requires the bootability checks (every enabled module's vendor credential present, media backend allowed) immediately before the apply step, linking the credential and media instructions. (2) Regression coverage: one combined write-plan-apply shell sequence control (rejecting and accepting). Dropped at triage: the Runtime Role and OPERATIONS positive controls and the bootability retry replay.
  **Resume** Inspect `308ebee2b`, `b8c83b768` and merge `636249903` first. Check the last cycle’s evidence for `93b0287909c7f53f56de9a3e6d21674e31f166b8..HEAD` as one delta, checkpoint included. If the last cycle ended unclean, stop for triage. Record findings outside the retained criteria separately.
  **Dependencies** QST46.
  **Sizing** One checkpoint review and shell control including the generated-project integration.
  **Gate** Task + generated-project lane and manual deploy guidance tests.
  why → Railway Config as Code decision and third triage, 2026-12-18

- [ ] **QST35 — Stop false Railway deployment success. Tier 2-full, Track 4.**
  Before publication. **Scope** Require confirmed database linkage before submission. Treat lost acknowledgement as unknown and direct the operator to provider history. Render each optional summary bullet from its own result.
  **Files** `quickscale_cli/src/quickscale_cli/commands/deployment_commands.py`, `quickscale_cli/src/quickscale_cli/commands/_deploy_service_config.py`, `quickscale_cli/tests/commands/test_deployment_commands.py`, `quickscale_cli/tests/commands/test_deployment_commands_extended.py`.
  **Acceptance** Failed link sends nothing. Both submitters exit 1 on timeout even with good readback, never auto-retry. Accept acknowledged detached submission. Exercise all domain and optional setup combinations with redacted guidance.
  **Threat model** Late provider replies and one interrupted submission.
  **Dependencies** QST30.
  **Sizing** Trace both callers after the IaC checkpoint and simulate provider outcomes.
  **Gate** Task + Railway command transcript tests.
  why → tech `railway-deploy-after-link-failure`, tech `railway-upload-timeout-success`, tech `railway-summary-domain`, coherence `railway-submission-outcome`, coherence `railway-domain-summary` · guard 81, 95

- [ ] **QST69 — Implement explicit module selection alongside the picker. Tier 2-full, Track 4.**
  Before publication. **Scope** Within an existing project bind a name after --add to module selection. Route named and interactive choices through the same dependency and configuration checks. Keep new-project slug syntax.
  **Files** `quickscale_cli/src/quickscale_cli/commands/plan_command.py`, `quickscale_cli/src/quickscale_cli/commands/_plan_add.py`, `quickscale_cli/src/quickscale_cli/commands/plan_selection.py`, `quickscale_cli/tests/test_plan_command.py`.
  **Acceptance** Named Blog and picker Blog produce equivalent plans. Unknown, extra or conflicting names fail before writes with usage guidance. Preserve configuration prompts and require separate apply.
  **Dependencies** QST36.
  **Sizing** Trace Click argument binding and mode selection.
  **Gate** Task + plan and selection tests.
  why → coherence `module-plan-add-examples` · guard 88

- [ ] **QST57 — Correct module installation and migration recipes. Tier 2-full, Track 4.**
  Before publication. **Scope** Document named selection and the picker in existing projects. Align decisions.md line 73 and all four broken recipes. Mount Orgs at `orgs/` in Auth, link CRM and Forms to Orgs prerequisites and use the schema-role launcher for Auth and Blog troubleshooting. Include copied-host remedies.
  **Files** `quickscale_modules/auth/README.md`, `quickscale_modules/blog/README.md`, `quickscale_modules/listings/README.md`, `quickscale_modules/crm/README.md`, `quickscale_modules/forms/README.md`, `quickscale_cli/tests/test_docs_command_parity.py`, `docs/technical/decisions.md`.
  **Acceptance** Scan inline and fenced recipes across all shipped guides. Reject ignored slugs, root shadowing, missing prerequisites and bare split-role migrate. Verify named selection, the picker, fresh wizard, both home routes and scoped migration examples.
  **Dependencies** QST69.
  **Sizing** Trace command binding and manifest branches across the manuals.
  **Gate** Task + CLI docs parity and URL resolution tests.
  why → coherence `orgs-manual-route-mount`, coherence `module-plan-add-examples`, coherence `module-migration-guidance`, coherence `manual-orgs-prerequisites` · guard 83, 88, 96, 97

- [ ] **QST55 — Require a working browser in release workflows. Tier 2-full, Track 4.**
  Before publication. **Scope** Share one resolved Chromium location and required-launch setting across both hosted callers and local release. Remove the literal tilde override after measuring paths.
  **Files** `.github/workflows/verify.yml`, `scripts/test_e2e.sh`, `scripts/ci_github.sh`, `scripts/test_ci_github.py`.
  **Acceptance** Capture cold paths and install decisions. A simulated launch failure after successful install fails all three release invocations. Working launches and optional local skips still pass.
  **Dependencies** Independent.
  **Sizing** Cold cache and runner environment determine the result.
  **Gate** Release + workflow parity and launch controls.
  why → tech `hosted-e2e-chromium-cache`, coherence `release-browser-required` · guard 91

- [ ] **QST56 — Remove duplicate harness runs and derive provisioning counts. Tier 2-full, Track 4.**
  Before publication. **Scope** Expand suite membership through job dependencies. Remove redundant standalone runs and mappings while preserving focused targets. Consume the approved module roster in provisioning.
  **Files** `.github/workflows/verify.yml`, `scripts/provision_ci_postgres.sh`, `scripts/test_ci_github.py`, `Makefile`, `scripts/gate_registry.json`.
  **Acceptance** Each of the three harnesses runs once per equivalent context. Distinct configurations remain explicit. Both shell consumers accept an approved extra member and reject missing, duplicate or unsorted entries. Preserve standalone shim validation.
  **Dependencies** QST55.
  **Sizing** Trace CI projections, aggregate targets and fixture installation.
  **Gate** Release + gate parity and provisioning harnesses.
  why → coherence `module-discovery-count-consumers`, coherence `hosted-harness-repeat` · guard 98, 101

- [ ] **QST68 — Publish reproducible gate guidance. Tier 2-fast, Track 4.**
  Before publication. **Scope** Derive context membership from the registry and link exact reproduction to owning Make targets. Remove prose job totals and stale expansions.
  **Files** `scripts/README.md`, `docs/technical/validation_policy.md`, `scripts/_sync_ci_gate_docs.py`, `scripts/test_gate_parity.py`.
  **Acceptance** Reject premature hosted vintage claims and serial recipes missing workers or loadfile distribution. Accept current local-only vintage and target links. Regeneration is clean.
  **Dependencies** QST56.
  **Sizing** Known guide projections with explicit positive and negative checks.
  **Gate** Task + guide sync and gate parity tests.
  why → coherence `vintage-check-discovery`, coherence `gate-suite-reproduction` · guard 100, 102

- [ ] **QST62 — Replace the local vintage history walk. Tier 2-full, Track 4.**
  Before publication. **Scope** Use the base-to-head diff and published tags from 0.90.0. Preserve staged checks, emission/runtime discovery, module coverage, supersession, reviewed prose exceptions and alias ambiguity refusals. Remove redundant history helpers and reconcile exceptions.
  **Files** `scripts/check_project_contract_vintage.py`, `scripts/_vintage_classes.py`, `scripts/_vintage_identity.py`, `scripts/_vintage_staged.py`, `scripts/test_check_project_contract_vintage.py`.
  **Acceptance** Reject released edits, changed emissions without an applicable current step and cross-release false credits. Accept a valid current step. Read nothing before 0.90.0. Measure 0.90.0..v91 under one minute and at least halve gate code.
  **Dependencies** QST50.
  **Sizing** Reconcile history and staged inputs while retaining coverage.
  **Gate** Task + make check-project-contract-vintage and staged/merge fixtures.
  why → arch `upgrade-path-manual-ledger`

- [ ] **QST64 — Enforce structured evidence for new obligations. Tier 2-full, Track 4.**
  Before publication. **Scope** Teach the gate and reader to distinguish installed evidence, host actions and managed boundaries. Inspect every alternative. Grandfather historical predicates until an explicit successor exists.
  **Files** `scripts/_vintage_classes.py`, `scripts/contract_step_zones.py`, `quickscale_core/src/quickscale_core/contracts/_adoption_contains.py`, `quickscale_core/src/quickscale_core/data/project_contract.yml`, `scripts/test_check_project_contract_vintage.py`.
  **Acceptance** Reject fresh embedded substring tests, raw settings sequences, commented commands and unmarked policy snippets. Accept scoped seal evidence, a verified kit call or managed region. A changed module without coverage still fails.
  **Dependencies** QST62, QST63.
  **Sizing** Trace declaration validation and reader parity before issuing successors.
  **Gate** Task + vintage + zone and negative declaration fixtures.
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
  only if the diff check needs the release tags. Fetching tags is enough, so prefer a tags-only
  fetch over a full-history checkout. Restore `publish`: `order: 6`,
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
  **Dependencies** QST64, QST68.
  **Sizing** Trace registry generation, tags and hosted job ordering.
  **Gate** Release + `make check-project-contract-vintage` and `poetry run python scripts/sync_ci_gate_jobs.py --check`.
  why → arch `upgrade-path-manual-ledger`, coherence `vintage-check-discovery` · guard 100

- [ ] **QST70 — Rehearse site adoption of the Railway configuration. Tier 2-full, Track 4.**
  Before publication. **Scope** Prepare separate reviewed patches for bap-web and experto-ai-web from their own repositories. Verify SDK, generated service declaration, absence of competing root configs and documented rollback. Keep original files recoverable.
  **Files** `docs/deployment/railway-config-as-code.md`, `docs/deployment/railway.md`, `docs/technical/project_migration_procedure.md`.
  **Acceptance** Record plan parity per site and adoption evidence on the site branches. Block on unexpected variables, volumes or inherited Config File scope. Remote clearing and same-target verification remain operator steps at first deploy.
  **Dependencies** QST35.
  **Sizing** Two site configurations need inspection. No live cutover or resource removal.
  **Gate** Task + generated-project lane and offline site configuration comparisons.
  why → QST30 downstream prerequisite for bap-web and experto-ai-web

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
| Railway Python IaC stability (QST30) | 4 | Python IaC (`.railway/railway.py`) leaves beta, or a beta change breaks the generated file. Update the generator and its contract step, then both sites. |
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA478 | Cut from the schedule 2026-12-18 under Operating Scale: the storage media-handle capability, orgs tombstone lookup, backups DR-policy connection and kit shell-fragment registration (former SA445, SA457, SA446, SA447; bodies at `03d529977`) change no behavior for an owner-operated site. Promote on a module author outside the first-party set, the N5 backups rename, MIG, or the earlier trigger each rule 37 exception names (a second media provider, purge consumer or shell-fragment module). SA478 (Out of scope) rides with the backups-connection slice or N5 after its dual-read or migration choice. Rule 37's string-form detector keeps the exception list from growing silently. |
| Forms proof-of-work check (former SA628; body at `03d529977`) | 2 | Cut 2026-12-18 under Operating Scale. Promote when a site still receives bot submissions with SA627's signed time token on; re-plan from the body (protocol, replay protection, difficulty, solver shipping). |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Operator concurrency and interruption hardening (arch `recovery-lifecycle-protocol-unowned`, `project-recovery-admission-procedural`; tech `dr-advisory-lock-loss-unfenced`, `backup-prune-races-rollback-pin`, `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | Retired 2026-12-18 under [decisions.md § Operating Scale](decisions.md#operating-scale); the four arch and tech findings are accepted as known limits, and `dr-advisory-lock-loss-unfenced` stays a tech-audit watch whose trigger (a purge starting mid-restore) is itself outside the model. Covers writer authority fencing (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`), a shared project recovery record (D2 stands), clearing unresolved restore attempts (the M5 runbook keeps deployment blocked and escalates), enforced exclusive prune/pin/restore (former SA524) and maintenance state through catalog replacement (former QST28; both bodies at `03d529977`). Promote only on the Operating Scale revisit trigger, as a user decision; re-plan from those bodies. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (former SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment (bap-web, experto-ai-web, carau-web) so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only; carau-web processes files in the browser and stores no uploads. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Multi-language support in core and kit | 1 | Decided 2026-12-14: a browser-language suggestion banner, no geolocation or automatic redirect. Trigger: carau-web has one tool working in two languages. On promotion: confirm the proposed ownership and scope, then move `hreflang` alternates, the language switcher, the banner and `<html lang>` here, and settle the `Vary: Accept-Language` and kit-text gaps; adopt in experto-ai-web and bap-web after their 0.90 cutovers. Translating listings and blog posts is a separate, undesigned question. Plan: [shared-design-system.md](../planning/shared-design-system.md#multi-language-plan). |
| Coherence policy questions and companion leads | 1–4 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; the procedure's [port and configuration](project_migration_procedure.md#port-and-configuration) edge cases name the masking surfaces). The `http-api-shape` coverage watch stays. |
| Release artifacts (arch `independently-rebuilt-release-candidates`) | 3 | Every planned slice landed (SA544–SA548, SA577, SA580), but the 0.90.0 TestPyPI upload failed because three projects did not exist there (`5faf619aa` added `make release-tag-check` for it), so the full build-once, TestPyPI-confirmed promotion has not yet run end to end. Close the finding when the v0.91 publication's Phase 7 closeout matches every release file on both indexes; promote to a task if it does not. |

- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- A no-op clear control that reruns the finalizer directly leaves a public retry regression unobserved. (found in SA508)
- The non-merge status readers split the human-readable ` -> ` rename separator; no QuickScale-produced path uses that spelling. (found in SA508)
- An absent module paired with a nested `pyproject.toml` target can lose the pin path; the combination is not established as produced by current compensation. (found in SA508)
- The secret-scanning gate reports a stale `generic-api-key` suppression for `quickscale_cli/tests/commands/test_publication_boundary_regressions.py`; the suppression is already stale on `v91` before this delivery. (found in SA595)
- Moved recovery and journal helpers are still called through their hub modules' re-exports in untouched caller files outside the removal, admission and update-resume paths; route them through their defining modules when those files are next owned. (found in SA631)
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
- The media-volume adoption guidance does not prove the recreation selects the inspected physical volume before removal; the step tells the operator to use the inspected volume and forbids `down -v`. Once released, a prose-only edit to that step carries the reviewed marker (Contract step identity); deferred to v91 by the 2026-11-30 triage. (found in SA448)
- On a host without an IPv6 default route, Docker Hub pulls of `docker/dockerfile:1` can pick an IPv6 address and fail `network is unreachable`, reddening the CLI E2E lane (`ci-e2e-6.log`). (found in SA597)
- A first `quickscale apply` whose Docker startup fails (here while the frontend container was still installing npm packages) leaves a stale `.quickscale/state.lock` and Compose `.pending` marker, and the retry then refuses re-attachment for lack of saved target evidence; the startup failure reason was also not kept in the captured log. (found in SA448)
- The orgs admin add form refuses an unselected Organization (`---------`) with a 403 "You cannot add records for the selected organization." instead of a field error; `_explicit_org_selection` treats an empty POST value as a malformed selection, contrary to `_explicit_org_from_request`'s docstring ("empty sources are skipped"). (found in SA448)
- `quickscale_backups_restore --snapshot-id` cannot restore into a different database whose catalog lacks the snapshot row, and `--file` is always refused; a cross-database restore today runs only through the DR adapter (`quickscale dr execute --database`). A fresh target also needs `QS_RUNTIME_DB_PASSWORD` for `predeploy.sh` to grant the runtime role. Document both in the restore runbook. (found in SA448)
- `quickscale manage <command>` reported "Container not running" against a healthy local stack, while `docker compose exec backend python manage.py …` worked. (found in SA448)
- Orgs' four-worker integration run can leave a worker database behind when a threaded test still holds a session at teardown; pytest-django reports the failed `DROP DATABASE` as a warning and the run passes. (found in SA614)
- The Apply `.railway` auto-deploy path still keys on a `.railway` directory the Railway CLI no longer writes; align it with the deploy's link and recovery flow as a v0.91 task. (found in SA596)
- The `quickscale apply --split-ref` override resolves remote branches only: a sealed `splits/<module>-module/<version>` tag passed to it is refused before embedding, so sealed tags must use the default version-tag path. Document the distinction between pre-seal branch overrides and sealed tags. (found in SA395)
- experto-ai-web's host make targets source `.env` with `set -a` after inheriting the shell, while Docker Compose gives the shell precedence, so a shell-exported `QS_DB_HOST_PORT` that differs from `.env` can publish one port while the fixture phases use another; the site's `.env` sets no port today. Deferred by the 2026-12-04 triage. (found in SA395)
- A project data migration that writes FORCE-RLS tenant rows must run inside `org_scope(...)`: the generated tenant-isolation lane builds its test database as the NOBYPASSRLS runtime role and refuses an unscoped insert, while privileged deploy migrations hide it (experto's `case_studies` seed, fixed in the site). Add the rule to organizations.md's non-request paths and the migration procedure's Phase 3 carry notes. (found in SA395)
- A hosted CI lane that loads experto-ai-web's built-asset pages and contact submit and fails on uncaught exceptions, console errors, CSP violations or non-200 scripts/stylesheets would catch production-policy breakage the local gates miss; queue it as its own site task after SA599. (found in SA599)
- The kit's vendored icon set has no `map-pin` or `clock`; the contact info cards use the closest `compass` and `bell` icons until the kit grows the two. (found in SA599)
- The deployed live build omits the design layer's Playfair `font-accent` value and the home hero's dark overlay gradient (its classes do not render); the migrated marketing pages match the live computed look (body font, raw hero image). Revisit when the site adopts those design-layer values. (found in SA599)
- `quickscale deploy railway` uploads a project whose target database records migrations under the pre-0.88 module labels (`quickscale_modules_<name>`), and the pre-deploy then fails with `InconsistentMigrationHistory`; a read of the target's `django_migrations` before upload could refuse and name the route (data carry or fresh schema). experto's production took a fresh schema. (found in SA395)
- On a Railway service that serves only a custom domain, the deploy cannot generate a `*.up.railway.app` domain, warns, leaves `ALLOWED_HOSTS` unchanged, and its summary still lists "Public domain generated". (found in SA395)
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
- The tenant-table registry does not list ClientReportBudget; `test_registry_covers_all_concrete_qs_models` fails identically on `v91`. (found in SA523)
- The shipped contract declaration's header prose still describes package proof by the declared
  pin floor; the version-keyed declaration rewrite should restate it as the effective lockstep
  pin state (declared bounds, resolved lock, installed distributions). (found in SA571)
- The manual-continuation preview lists a fixed set of pending steps instead of deriving them
  from the stations that apply to the donor (app-less, no-history, carried), so it can show
  inapplicable steps or omit identity write targets; the live run still locks and completeness-
  checks before `migrate`. User triage 2026-12-17 deferred this out of SA618's closure. (found in SA618)
- Restoring an older valid local verification sidecar after a newer remote append overwrites the newer remote history on the next append, because the classifier accepts any readable reports list; recovery must restore the exact current generation. (found in SA525)
- The backups module integration run reports `_owner_probe.py` at 13% coverage, below the 80% per-file floor, identically on `v91`; its dedicated controls live in the core restore-boundary unit suite, outside the module-scoped coverage measurement. (found in SA525)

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
