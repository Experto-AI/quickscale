# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `90fb85ef` (2026-11-20) — deep-architectural-audit v12
> (`arch-audit/v12`, run: complete), deep-technical-audit v9 (`tech-audit/v7`, run: complete),
> deep-coherence-audit v4 (`coherence-audit/v3`, run: partial). The schedule applies the D1 update cutoff.
>
> Open work only. This file is the v0.91 release plan; v0.90 was published as `0.90.0`
> (2026-12-12) and its post-release backlog became this plan. Closed work is one line in the
> CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. Deliver the post-release work below on `v91`. Every task is Optional until the user records the
   v0.91 contents under Decisions locked.
2. SA573's update-delivery evidence on the two migrated v0.90 sites is the baseline later tasks reuse.
3. SA339 stays on the watchlist until a real upload, erasure obligation or MIG move by restore
   requires a recovery decision.
4. Every open audit finding is a Tier 1/2 task below or a retained watch with a trigger.

**Invariants kept:** frozen module migration history (schema changes append migrations); immutable
backups; the server's string form-payload contract; the recorded one-organization/no-ordinary-switcher
SaaS policy; existing operator gates; user-owned theme edits preserved through adoption guidance.

**Not implied:** no release date, new schema conversion, live purge authority cutover or supported scale
commitment. Earlier verification (the 0.90.0 closeout) is history, not evidence for these fixes. Audit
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
    unmerged in the track worktree and records each open blocking finding (see **Review
    convergence**) in the task body as a closure criterion.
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
  append-only step additions to the declaration's `contract_steps/<release>.yml` files are serialized at merge (rebase on `v91`
  first), not by dependency edges.
- **Remove a copy, never only add a station.** A fix removes a duplicate or moves the fact to its
  owner. A new gate or parity test must retire or derive an existing copy, or name why generation is
  impossible. Ticket-scoped tooling carries an expiry and is deleted with its ticket.
- **Execution model.** Each task goes to an Adaptive-mini session that starts from a cold context. Sessions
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
- **Threat model.** A task whose code must survive interruption or concurrent use states one
  **Threat model** line in its scope: interruption at any step then a re-run, the other actors in
  scope (or none) and what is out of scope. Name every actor the ticket's acceptance or closure
  criteria already require. Adaptive-mini's review treats a scenario whose actor neither the ticket
  nor the repository's callers, configuration or supported platforms name as a known limit to
  document, not a blocker. Without the line, the task runs **Plan first**. Delivery never widens
  the line; adding an actor is a user decision recorded in the ticket.
- **Review convergence.** A review finding blocks only when it is a scenario inside the ticket's
  scope and **Threat model** and comes with a control that fails on the delivered tree. A finding
  about code the delivery added to answer an earlier finding blocks only on the same terms. Every
  other finding is a pending lead or a new deferred task, never a closure criterion. A ticket that
  ends two Adaptive-mini cycles without a clean round, counted across dispatches, salvages and
  resumes, stops: the next dispatch is the user's triage of each open finding (keep, defer or
  drop), never another review cycle before that triage. After the triage is recorded in the ticket, the ticket gets
  one more cycle for the kept findings; if that cycle also ends unclean, it stops for triage again.
  Merge each slice when it reviews clean instead of holding it for a later cumulative review.
- **Pending leads.** A non-blocking issue a task discovers is recorded under Deferred and monitored
  in the roadmap that holds the task, as `- <lead> (found in <ID>)`; it does not grow the task's scope.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation watch. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |
| bap-web properties (2026-11-12) | design-system § 7 Open | Stays a project-owned app on the kit partials, not moved into `listings`. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md), user decision | Package and label slices N2–N13 wait for the migration release after M5 and block nothing; the two sites get a second, mechanical pass for them (N15). |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Module extension model (2026-11-14) | [extension standardization](../planning/module-extension-standardization.md), user decision | Four surfaces: settings, templates, base classes, one behavior mechanism. Behavior goes through a per-module `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION`; events go through post-commit signals; provider swaps are a `get_backend()` method. Each `module.yml` declares `extension_surfaces`. Only notifications migrates now; other modules migrate when a real project needs the extension point. No hook registry. |
| Kit shell ownership (2026-11-15) | arch `kit-runtime-in-user-owned-files`, coherence `view-as-banner-coverage` | The kit owns the page-shell wiring through `{% qs_shell_head %}` / `{% qs_shell_scripts %}` and a `quickscale_ui.settings` import; user files keep one-line references. The shell renders the VIEW-AS banner once (guarded so it is inert without orgs); module bases stop including it. |
| Contract step identity (2026-11-15) | arch `contract-step-identity-unbound` | A semantic change to an adopted step's check, targets or class needs a new ID; prose-only edits carry an explicit reviewed marker. Existing IDs stay stable; reissue only where a replay proves a silent rewrite. Superseded in part (2026-12-16): identity is `<release>/<name>` per [decisions.md § Contract Step Identity](decisions.md#contract-step-identity); the new-step and prose-marker rules stand. |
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
| D14 (C) · Direct upgrade floor | Support direct upgrades from the migrated v0.90 baseline only. Document the intermediate migration or adoption path for older projects, including v0.89. Keep historical adoption evidence as readable legacy ids (narrowed by [decisions.md § Contract Step Identity](decisions.md#contract-step-identity)) and retire only obsolete active checks after proving the supported path. |
| D15 (A) · Apply checkpoints | Keep existing persisted IDs. The operator-run CLI's named stages re-observe their prerequisites when resumed, with no second workflow ledger. |

## Schedule and parallel execution

All work integrates into `v91`, the v0.91 release branch (local only; `develop` carries it to the
remote).

Use the installed [update contract](user_manual.md#what-quickscale-update-changes-and-what-stays-yours)
to place work. A compatible sealed module, package runtime called by the migrated site, or managed
output goes after release under D1, with the two migrated v0.90 site shapes covered by SA573. User-owned launchers, Dockerfile,
starter pages, settings, Vite entrypoints and site-owned overrides need a migration-time change
when they are affected. A separate tool release cannot fix an already-run migration, build or
publication. Upstream-only improvements that do not affect those operations go after release.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA523 | Rehearse exclusive backup maintenance and interrupted cleanup | 3 | — | Optional |
| SA524 | Enforce exclusive maintenance for prune, pins and restore sources | 3 | SA523 | Optional |
| SA525 | Publish verification reports without losing history | 3 | — | Optional |
| SA445 | Let storage declare its media-handle capability to the DR engine | 3 | — | Optional |
| SA457 | Let orgs declare its purge tombstone lookup through the registrar | 3 | — | Optional |
| SA446 | Pass the backup connection through the backups DR policy | 3 | — | Optional |
| SA554 | Keep enhanced Blog taxonomy navigation and its metadata in sync | 2 | — | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 2 | — | Optional |
| SA616 | Derive the PostHog CSP origins from the configured host, with no fallback | 4 | — | Optional |
| SA627 | Add an optional signed time token to Forms submissions | 2 | — | Optional |
| SA628 | Add an optional proof-of-work check to Forms submissions | 2 | SA627 | Optional |
| SA618 | Keep a project app's applied migrations through the website migration | 2 | — | Optional |
| QST18 | Key contract steps by release version | 1 | — | Optional |
| QST19 | Replace the history-walking vintage gate with diff checks | 1 | QST18 | Optional |
| SA447 | Let modules register shell fragments with the kit | 3 | SA457 | Optional |

A dash means the task consumes no other open task. Table order adds no edges. No track delivers in the main checkout. Track N uses
`../quickscale-wt-trackN`. Integrate all work into `v91`. The readiness tool reports the written queue head and its open dependencies.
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
| 2 | — | — | SA618 → SA554 → SA576 → SA627 → SA628 |
| 1 | — | — | QST18 → QST19 |
| 3 | — | — | SA523 → SA525 → SA524 → SA445 → SA457 → SA446 → SA447 |
| 4 | — | — | SA616 |

```text
         Before migration                Before publication     After release
Track 2: — ► — ► SA618 → SA554 … SA628
Track 1: — ► — ► QST18 → QST19
Track 3: — ► — ► SA523 → SA525 … SA447
Track 4: — ► — ► SA616
Next ready work: QST18 (Track 1), SA523 (Track 3)
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 2 | SA618 | in progress in `quickscale-wt-track2` (1 commits ahead) | yes: v0.90 is published | task tier | into `v91` after review, serialized queue | — |
| 1 | QST18 | yes: no open dependency | yes: no open dependency | task tier | into `v91` after review, serialized queue | — |
| 3 | SA523 | yes: no open dependency | yes: triage recorded 2026-12-16 | task tier | after a clean review of `1c904a78f..HEAD`, serialized queue | — |
| 4 | SA616 | in progress in `quickscale-wt-track4` (dirty tree) | yes: v0.90 is published | task tier | into `v91` after review, serialized queue | — |

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. The archive, schema and replay fence is the writer authority fencing watch under Deferred and monitored. |
| `upgrade-path-manual-ledger` · Generated-project upgrades | Expire obsolete active predicates in SA488 and SA570 without altering historical IDs; SA571 delivered the effective-pin proof; QST18–QST19 cover the remaining ledger work. |
| `project-recovery-admission-procedural` · Project recovery admission | Each command keeps its own durable record (D2); the remainder is the shared project recovery record watch. |
| `privilege-mode-multi-decider` · Privileged database roles | Only the per-site serving recheck remains, as a watch under Deferred and monitored. |

The `restore-source-evidence-unbound` watch stays under Deferred and monitored. A named adjacent
finding can share the same task when it has the same owner and proof. SA478 keeps the three rule
37 exception retirements. Coherence `module-runtime-step-help-text` stays exempt: it predates the runtime-adoption rule.

SA570 consumes the fired `ui-contract-not-kit-surface-bound` watch. Other watches follow their
recorded triggers. Coherence gaps without a demonstrated defect, unverified historical IDs and
source-only package concerns remain verification scope.

Production database or storage risk is bounded by read-only checks, preflight refusal,
compatible behavior or scratch rehearsals. Archive, schema migration and replay fencing are
separate proofs; artifact deletion claims and delegation changes need further review before
production activation.

### Ownership and merge coordination

- Track 1 owns generated templates, runtime launch and vintage contracts, kit internals, migration
  tooling, the runtime credential boundary and milestone/roadmap closeout. Track 2 owns orgs and auth
  module behavior, conventions and release/CI proof, and since 2026-12-15 Forms and Blog behavior,
  the production image (SA617) and website-migration project apps (SA618). Track 3 owns project
  operation admission, CLI apply and deploy workflow, DR internals after release and the kit shell
  fragment seam (SA447). Track 4 owns CRM, Billing, Social, Notifications and Analytics behavior.
- Before concurrent dispatch, record concrete repo-relative write paths in the task or its Plan,
  including tests, templates, generated inputs, and shared configuration. Treat unproven overlap
  as discovery work until both owners can establish disjoint scopes or add a dependency.
- Cross-track files follow explicit edges.
- Queue one active delivery per track and serialize shared policy docs, CHANGELOG, audit reports,
  gate files and `contract_steps/*.yml` appends during merge. If a task discovers a shared production
  file or reads a file another task is changing, add a dependency before running them concurrently.
  Run shared checks against the joined revision. See the
  [execution policy](validation_policy.md#candidate-review-and-integration).

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v91`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively. When a ticket retires a slice, its commits stay on
an `archive/<id>-<slice>` branch, and only then may the track checkout move to the integration branch. Merge the integration branch `v91` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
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

#### Post-release audit work

- [x] **SA488 — Retire active checks older than the migrated v0.90 baseline. Tier 2-full, Track 1.**

- [x] **QST25 — Settle wheelhouse-free update recovery at both crash points. Tier 2-full, Track 1.**

- [x] **SA551 — Cache full-page and fragment responses by their actual variants. Tier 2-full, Track 1.**

- [x] **SA552 — Use a bounded report decoder and dependable throttle. Tier 2-full, Track 1.**

- [x] **SA553 — Bound discarded browser report work. Tier 2-fast, Track 1.**

- [x] **SA570 — Replace stale adoption witnesses without rewriting history. Tier 2-full, Track 1.**

- [x] **QST27 — Bound contract steps to declared ownership zones. Tier 2-fast, Track 1.**

- [x] **SA571 — Validate adopted package proof against the effective pin. Tier 2-full, Track 1.**

- [x] **SA630 — Record a newly added module's adoption step at install. Tier 2-full, Track 1.**

#### Version-keyed contract steps

User decision (2026-12-11): identify generated-project contract steps by the QuickScale release
that ships them (`major.minor.patch`), not by global step IDs whose uniqueness is enforced
by walking git history; released step files are append-only. Measured on `v91` 2026-12-11: `project_contract.yml` declares 206 steps (`minimum` 0.89.0 ×79, 0.90.0 ×119,
0.91.0 ×8; classes manual 148, package 28, informational 27, managed 3); 4 module manifests carry
a `contract_vintage` block; the vintage gate, its helpers, tests and the CLI/core adoption code
are about 10,100 lines (`scripts/check_project_contract_vintage.py` plus `scripts/_vintage_*.py`
alone are about 4,100). Every step already carries a
`minimum` release, so the version already exists next to each ID. Closing QST18 supersedes the
"Contract step identity" row of Decisions locked in [roadmap.md](roadmap.md) and narrows D14's
"keep historical adoption evidence" to readable legacy IDs. Record that change in
`decisions.md`. SA570 landed before QST18; QST18 carries the replacement steps into the 0.91.0
release file.

- [ ] **QST18 — Key contract steps by release version. Tier 2-full, Track 1. Plan first.**
  After release. **Problem** A project's adoption state is a list of step IDs
  (`.quickscale/state.yml` `project.adopted_contract_steps`), and every step needs a globally
  unique ID that no earlier revision used. Keeping that guarantee is what makes the vintage gate
  large and slow. **Slices** (dispatch one at a time; each keeps the old readers working):
  (A) **Release files.** Split the declaration into one append-only file per release,
  `quickscale_core/src/quickscale_core/data/contract_steps/<major.minor.patch>.yml`. A step's
  identity is `<release>/<name>`, unique only inside its file (bare names stay globally
  unique until QST19). The `*_since` boundary keys and
  `railway` stay in a small index file. Fold the module `contract_vintage` blocks into the same
  files, tagged with their module (modules pin in lockstep with core). **Files**
  `quickscale_core/src/quickscale_core/data/project_contract.yml`, `quickscale_core/src/quickscale_core/manifest/loader.py`,
  `quickscale_core/src/quickscale_core/manifest/schema.py`, the four module manifests and their bundled
  snapshots, `docs/technical/decisions.md`; steps other tracks append (SA616, SA617) merge serialized before
  it. **Acceptance** The loaded step set equals today's steps plus the module vintages, in order.
  (B) **Contract version** (the state transition). Add `contract_version` to the project state: the
  release up to which every applicable step is adopted. Pending steps are those in release files
  after it, up to the installed QuickScale version, filtered by the project's modules; per-step
  records stay only for partly adopted releases. The installed pin alone never advances it: manual
  steps still need their checks or the operator's confirmation. Legacy state gets the highest
  release whose steps it fully recorded, mapping old IDs through each step's `minimum`; old IDs stay
  readable as aliases and nothing rewrites recorded history. **Files**
  `quickscale_core/src/quickscale_core/schema/state_schema.py`, `quickscale_core/src/quickscale_core/project_state_manager.py`,
  `quickscale_core/src/quickscale_core/contracts/adoption_verification.py`. **Acceptance** A legacy
  state file upgrades without losing an ID; bumping only the installed pin leaves manual steps
  pending; a partly adopted release stays pending with the missing steps named.
  (C) **Readers.** Move `apply`, `update`, `status`, `deploy railway` and
  `--confirm-contract-adoption` to the version-keyed reader. **Files**
  `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `quickscale_cli/src/quickscale_cli/commands/_contract_vintage_support.py`,
  `quickscale_cli/src/quickscale_cli/commands/_state.py`, `quickscale_cli/src/quickscale_cli/commands/_status_diagnostics.py`.
  **Acceptance** Fixtures generated at 0.89 and 0.90 (reuse SA573's migrated fixtures) show the same
  pending steps through the old and new readers; `status` is idempotent.
  Each slice carries its focused tests. Leave the vintage gate in place; QST19 replaces it.
  **Dependencies** none (the 0.90.0 floor is landed, so release files start at 0.89.0 at most).
  **Gate** Task tier and the vintage gate.
  why → user decision 2026-12-11, `upgrade-path-manual-ledger`
  **Plan** (planning cycle 2026-12-16, no product code; implement one slice at a time, A→B→C, from this block, each keeping old readers working and leaving the vintage gate's rules to QST19). **Measured at `6ec870f31`:** the declaration has 7 top-level keys (`direct_upgrade_floor "0.90.0"`, four `*_since`, `railway`, `steps`) and 237 steps — `minimum` 0.89.0×79/0.90.0×119/0.91.0×39, classes manual×179/package×28/informational×27/managed×3 — in 17 `minimum` runs (interleaved, not grouped), plus 4 module `contract_vintage` blocks (backups/social `0.87.0`, billing/orgs `0.89.0`); the 206-step count above is stale, and SA570's replacement steps are already among the 0.91.0 entries. No user decision is outstanding: layout, identity, state semantics and reader parity are fixed by the slices above, and the settlements below are their engineering reading. **Threat model (for B–C):** interruption at any apply/update/state-write step then a re-run; cooperating commands serialize on `.quickscale/state.lock`, an editor changing `quickscale.yml`/state during a run is out of scope (operating procedure, not proved by the lock) and no other actor is admitted; a kill after a state write must re-run to the same bytes or refuse before mutation, and never advance `contract_version` past an unverified applicable step. **Settled order and layout (A):** `project_contract.yml` stays the index at the same path (`direct_upgrade_floor`, the four `*_since`, `railway`); `steps` move to `data/contract_steps/<release>.yml` loaded ascending (0.87.0 module-only, 0.89.0 including the billing/orgs module entries, 0.90.0, 0.91.0), each project step's filename release equalling its `minimum` and carrying a unique `order` integer (0–240 in the delivered move; the planning snapshot measured 0–236 — derive the next order from the current files at append time; the split-path loader refuses missing/duplicate order and sorts by it, the legacy inline path synthesizes order from file position), so storage is release-grouped but loaded and rendered order is today's exactly — diagnostics and status display render in input order, and the A0/A1 controls assert identical ordered pending output, not only set equality. The retained gate's step-body comparison excludes `order` (exactly as it excludes `prose_only`) when hashing a step across layouts: a move that only relocates a step and adds its order passes identity, a real body edit still fails it, and any change to `order` values fails the ordered-digest control. Before the move, capture a canonical digest of every ordered step tuple plus the 4 module tuples, counts, `railway`, floor and `*_since`; after the move assert ordered equality against it, with a negative reorder/edit control. Module entries carry no project order and are exposed after the project steps, sorted by (release, module). **Settled identity (A, consumed by B–C):** release files keep the legacy `id:` value as the step name in A; loaded `ProjectContractStep.id` stays the legacy string so old readers, state and tests work unchanged, and the loader derives additive (defaulted) version keys `<release>/<name>` for project steps and `<release>/<module>/<name>` for module-tagged entries; a bare legacy name qualifies as an alias only when unique across all release files — the loader builds that alias map and refuses duplicate legacy names through A–C, so a legacy record can credit only that one step; recorded-token resolution (B's core helper, used by every C reader) credits a step iff the token is its version key or a qualifying bare alias, C writers record new adoptions by version key while preserving legacy tokens already in state by union, a `supersedes` value resolves first by exact version key then by qualifying alias (an ambiguous bare value refuses), and the resolved target is additionally exposed in an additive `supersedes_version_keys` field while the loaded legacy `supersedes` values stay byte-identical for pre-C readers — the shipped supersession fixture (`sa473-orgs-restore-finalizer-order` and its `-v2` successor stay retired at the floor) asserts the same active list in A1 and in C, and same-name reuse across releases stays refused until QST19 replaces the history-walking gate, which subtracts bare historical ids — a same-name/two-release control at the resolver level proves a bare legacy record never credits the second step. **Settled module vintages (A):** entries keep only their current semantics (`module`, legacy name, `minimum` = file release, `manual_adoption_steps`), validated by the existing contract-vintage parser, never converted into manual project steps and never subjected to direct-upgrade-floor retirement; the loader exposes them additively on the vintage object and synthesizes `manifest.contract_vintage` for shipped/bundled copies of the four modules (parity control against the embedded block), while project-embedded manifests still carrying a block parse exactly as today. The retained gate compares module vintages by logical `(module, legacy name)` identity aggregated across manifests and release files at each revision, so a byte-equivalent move (same minimum and adoption steps) is neither a removal nor a new step, while a changed or dropped logical tuple fails the existing manifest-identity/removal checks in staged, per-commit and merge-resolution modes. The four source blocks are then removed and snapshots regenerated by `sync_module_manifests.py` (never hand-edited). **Settled legacy path (A):** a declaration path with inline `steps:` (historical 0.89.0/0.90.0 tags, temp fixtures, the acceptance probe) parses exactly as today; an index without `steps` loads its sibling `contract_steps/`. **Step 1 — slices A0→A1→A2 in that order (A0 first executable).** Files `quickscale_core/src/quickscale_core/data/project_contract.yml` (index + header restated to the effective lockstep pin state; that restate landed in A1) and new `.../data/contract_steps/{0.87.0,0.89.0,0.90.0,0.91.0}.yml`; `quickscale_core/src/quickscale_core/manifest/{loader.py,loader_sections.py,schema.py}`; `quickscale_core/pyproject.toml` (add `src/quickscale_core/data/contract_steps/*.yml` to the include list and extend the wheel/sdist presence check past bundled manifests); A0 (4 production files: `loader.py`, `loader_sections.py`, `schema.py`, `pyproject.toml`) adds only the dual-path loader, additive fields (`order`, version keys, `supersedes_version_keys`, module exposure) and the packaging include — no shipped data or gate change, the single file still loads through the legacy path, and the split path is proved on a synthetic temp-layout fixture; A1 (0 production files: the index, the 4 release files, and gate/tooling files `scripts/_vintage_manifest.py` aggregation plus the project-side `DECLARATION_PATH` predicates in `scripts/_vintage_staged.py`, `scripts/_vintage_identity.py`, `scripts/_vintage_merge.py` and `scripts/check_project_contract_vintage.py` (any index or release-file path counts as a declaration change for watched-change, identity, class, collision and merge checks), `scripts/contract_step_zones.py`, `scripts/module_conventions/_env_names.py`, `.pre-commit-config.yaml` (vintage hook path filter widened to the index and `contract_steps/*.yml`, gate policy unchanged), `docs/planning/ticket-id-exceptions.md` and the raw-read harness test — no other sub-slice touches those paths for project-side purposes) moves the shipped project steps and updates every reader that breaks on the index losing `steps`, leaving the 4 module manifest blocks as the module-vintage source of truth (no module entries in release files yet), and is green only when the loaded ordered project-step list, the split-layout vintage gate for project steps, and wheel presence all pass with old CLI readers untouched; the 4 module manifests above are A2's files; `docs/technical/decisions.md` (A1; new entry: release version is the identity, superseding the Decisions-locked Contract-step-identity row and narrowing D14 — neither row is in `decisions.md` today, both live in this file); split-aware readers with gate rules unchanged: `scripts/_vintage_manifest.py` aggregation (index + release files per revision, inline steps for legacy revisions, any index/release path counts as a declaration change; consumers in `scripts/check_project_contract_vintage.py`, `_vintage_identity.py`, `_vintage_adoption.py`, `_vintage_staged.py`, `_vintage_merge.py`, `_vintage_classes.py`), `scripts/contract_step_zones.py` (aggregated loader steps, not a raw index read), `scripts/module_conventions/_env_names.py` (exempt `contract_steps/*.yml`), `docs/planning/ticket-id-exceptions.md` (moved-id path inventory), the raw-read test in `quickscale_core/tests/test_generator/test_generated_project_test_harness.py`, and every doc stating one namespace or the single file (`publish_procedure.md`, `module_architecture.md`, `versioning.md`, declaration header) found by grep sweep. A0 tests: loader digest/ordered-equality/duplicate-per-file/duplicate-order/legacy-inline controls on synthetic split fixtures against the shipped single file. A1 tests: shipped ordered equality, split-layout vintage-gate fixtures including the move-only pass and real-body-edit fail above, zones/env-name/ticket-id checks on the new paths, release-file-only controls through staged, per-commit and merge-resolution paths (a valid new step confined to `contract_steps/0.91.0.yml` passes the watched-change gate with no index edit; a body edit there without a new step fails), an actual-hook fixture (a release-file-only body edit invokes the installed pre-commit hook and is rejected), staged smoke, wheel presence. **Slice A2 — module folding (only after A1 lands).** A2 owns the remaining Step-1 files not in A1: the module entries in `0.87.0.yml`/`0.89.0.yml`, synthesis in `loader_sections.py` over A0's additive exposure field, the 4 manifest removals with regenerated snapshots, the gate consumers for the logical `(module, name)` comparison above (`_vintage_identity.py`, `_vintage_adoption.py`, `_vintage_merge.py`, `_vintage_classes.py`, `check_project_contract_vintage.py`, and the module-mode half of `_vintage_staged.py` — the project-side path predicates in those same files are A1's above, and A2 adds only the module-mode comparison after A1), the module entries in the release files, and doc statements about manifest `contract_vintage` blocks (the Step-1 doc sweep's project-split half is A1's; `contract_step_zones.py`, `_env_names.py`, `ticket-id-exceptions.md` and the raw-read harness test are A1's alone). A2 tests: synthesis parity for all four modules against their embedded blocks, gate controls proving a byte-equivalent module move passes while a dropped or changed tuple fails in staged, per-commit and merge-resolution modes, and the zones/env-name/ticket-id checks on the new paths. **Step 2 — slice B, contract version.** Files `quickscale_core/src/quickscale_core/schema/state_schema.py` (additive nullable `contract_version`, dotted-or-`None` validation, emitted only when set; parsing stays pure), `quickscale_core/src/quickscale_core/project_state_manager.py` (carry it through materialization, which today drops unknown project fields), `quickscale_core/src/quickscale_core/contracts/adoption_verification.py` (version-keyed helpers). Derive legacy `contract_version` in memory on read, never in `parse_state_document` and never by rewriting on load: the applicable set mirrors today's readers exactly (active window `minimum >=` floor with superseded retired at/after the floor, module entries only for installed modules, existing `requires_modules`/check applicability unchanged). `project_contract` stays the independent floor discriminator — never derived from or replaced by `contract_version`, which is the completion scalar only: a known below-floor value still refuses in enforce/deploy before witness reads, a missing value stays unknown with today's all-steps diagnostic window, and status/enforce preserve the legacy `(active count, below_floor)` diagnostic window while derivation uses the at-floor applicable window. A release is fully recorded only when every applicable step in it has its legacy alias recorded; walk applicable releases ascending from the floor and stop at the first incomplete one — the derived version is the last contiguous fully recorded release (`None` if the first applicable release is incomplete), never the highest individually complete release, so completeness at 0.91.0 cannot hide a missing 0.90.0 manual step. Pending is never only “releases after `contract_version`”, and recorded tokens exclude an obligation on both sides of the scalar: pending is every applicable step up to the installed version not credited by a recorded token, in later releases or at/below the scalar — including module vintages for currently installed modules (a module installed after its vintage release was passed still surfaces its vintage), with recorded module-scoped witnesses rechecked independently exactly as today — so membership changes surface older obligations without lowering the stored version, and a locked publish reloads membership/state before writing; the gap fixture (only `sa486-tenant-isolation-lane-v3` missing) returns exactly that one step. The stored version never decreases on a write and never advances on the installed pin alone; a partly adopted release stays pending with the missing steps named. Persist only on the next locked write, include `contract_version` in the `already_recorded` byte-equality check, and keep `adopted_contract_steps` union/legacy IDs untouched. Tests: state round-trip and materialization, fresh 0.90 ledger omitting pre-floor/superseded ids deriving 0.90.0, floor parity (known pre-floor `0.89.0`, absent and partial at-floor `0.90.0` states keep today's diagnostic counts and refusals, deploy refusing before witness reads), partial-release, contiguous-gap (a fully recorded 0.91.0 cannot hide a missing 0.90.0 manual step) and pin-only controls, a membership-change case (a module installed after its vintage release: the vintage surfaces as pending, the stored version is unchanged, and a locked republish after the membership change records it without losing other obligations), and kill-after-write re-run to identical bytes. **Step 3 — slice C in four ordered sub-slices (dual-read boundary first).** Files `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py`, `_contract_vintage_support.py` (the version-keyed pending reader behind `check_contract_vintage`), `_contract_vintage_enforce.py`, `_status_diagnostics.py`, `_state.py`, `_apply_evidence.py`, `_context_contract.py`, `_context.py`, `_steps_lock.py`, `apply_command.py`, `_module_update_flow.py`, `_module_update_finalize.py`, `deployment_commands.py`. Sub-slice ownership, sequential and each green before the next: C1 owns `_contract_vintage_support.py`, `_contract_vintage_enforce.py`, `_status_diagnostics.py` plus facade re-exports in `contract_vintage.py`, and lands dual-read recorded-token resolution (qualifying legacy alias or version key, from B) in every pending reader and in the recorder-side token reads in `contract_vintage.py` (`_automatic_recorded_ids`, the recorded sets in `_automatic_adoption`/`_confirmed_adoption`, the `already_recorded` save decision) — boundary: C1 changes no write format (writers still record legacy tokens), and before any version-key write exists a C1 control feeds synthetic C2-style version-key state through the recorder and requires a byte-identical already-recorded retry (or explicit refusal before mutation), so reverting C2 alone after it lands stays safe; reverting past C1 once version-key writes exist is not a supported rollback unit; C2 owns the writer functions in `contract_vintage.py`, `_state.py` and `_apply_evidence.py` (new adoptions recorded by version key, legacy tokens preserved by union, fresh stamp sets `contract_version`); C3a owns `_context_contract.py`, `_context.py`, `_steps_lock.py` and `apply_command.py` (apply preflight, pending predicates, record paths), C3b owns `_module_update_flow.py` and `_module_update_finalize.py` (update preflight and finalize), and C4 owns `deployment_commands.py` (admission, lock-repair proof, confirm). Each runs its owning suite — status/enforce parity for C1, adoption recording and idempotency for C2, apply predicates for C3a, update journal/finalize for C3b, deploy admission/confirm for C4 — and a writer sub-slice reverting alone is safe because C1 dual-reads legacy and version-key tokens on both reader and recorder sides. Pending/completion/writers move to `contract_version` plus per-step records for partly adopted releases, while status JSON/text output keeps legacy ids (aliases resolved for display), adopted-list union and monotonic versions are preserved, deploy floor refusal stays before witness reads, fresh-state stamping sets `contract_version`, and `status` stays read-only down to identical state bytes. Fixtures: parameterize the SA573 migrated-shape factory and the acceptance probe's pre-floor project to 0.89.0 and 0.90.0 baselines (recording applicable module vintage ids for the modules each shape installs, which today's factory omits) and assert old-vs-new pending output is equal as an ordered list (ids, classes, minimums, counts and order), including the membership-change and contiguous-gap cases above, `status --json` twice is byte-identical, and apply/update/deploy/`--confirm-contract-adoption` block and record the same steps. **Closeout (in C4, the last sub-slice):** mark this ticket `[x]`, delete its body and schedule row, drop QST19's dependency edge on it, one CHANGELOG line, declared roadmap checks; QST19's dependency on QST18 stands until A1–C4 have all landed. **Precondition/serialization:** re-measure counts and rebase on `v91` at A start; SA616/SA617 steps landed by then fold into `0.91.0.yml` at merge (serialized, never duplicated), and if still unlanded their appends rebase into that file. **Tests/gates per slice:** the focused loader/state/CLI suites named above, `make check-change T=<path-or-node>` per correction, task tier plus `make check-project-contract-vintage` (this ticket's Gate), and `roadmap_tool.py check|sync --check|check-audits|check-ids` on roadmap edits. **Stop** if the digest differs beyond the settled order; if a consumer is found to depend on global interleaving or legacy-id uniqueness beyond inventoried tests; if module synthesis needs a new public runtime API, schema or migration; if B cannot reproduce today's pending sets on the 0.89.0/0.90.0 fixtures or C would change status output or state bytes; or if a slice exceeds the slice size — then deliver the next ordered green sub-slice above (A0 is loader/schema/packaging only against the still-single shipped file, A1 is the data move plus project gate/tooling readers with module blocks still in manifests, and C1–C4 are each independently revertible behind the reader-and-recorder dual-read boundary) and queue the rest as a dependent slice, never a second source of truth.
  **Progress** Slice A0 landed: dual-path loader (inline legacy synthesized order,
  split `contract_steps/*.yml` sorted by declared order with filename/minimum and
  duplicate refusals), additive order/version keys and resolved
  `supersedes_version_keys`, module-vintage exposure, packaging include. Slice A1
  landed: shipped steps moved verbatim into `contract_steps/{0.89.0,0.90.0,0.91.0}.yml`
  with global `order` behind the index, vintage gate/zones/env/ticket-id readers
  split-aware (move-only passes, body edits fail), identity entry in `decisions.md`;
  the loaded ordered step list is unchanged. Next: A2 (module folding), then B and C.

- [ ] **QST19 — Replace the history-walking vintage gate with diff checks. Tier 2-full, Track 1.**
  After release. **Problem** `make check-project-contract-vintage` (`scripts/gates.mk`) checks
  every commit in the range against the declaration's full history so that no ID is ever reused,
  with merge, staged-index, exemption and identity handling spread over `scripts/_vintage_*.py`.
  Once QST18 makes the release version the identity, reuse is impossible by construction.
  **Scope** Replace the gate with two checks on the base...head diff only, no per-commit walk:
  (a) a release file for a published version (an existing release tag such as `0.90.0`; release
  tags carry no `v` prefix) must not change,
  except prose edits that carry the existing reviewed marker; only the release in progress (the
  `pyproject` version) may change. (b) If the diff touches a template in the generator's emission
  mapping, a public `quickscale_core.runtime` module or the generator package's emitted file set,
  the release-in-progress file must also change. Keep the emission-mapping derivation
  (`_vintage_emission.py`) and the runtime-module detection (`_vintage_module_runtime.py`). Delete
  the ID-history, merge, staged and identity helpers, and re-home or delete
  `project_contract_vintage_exceptions.json` with its test. Keep the make target name
  `check-project-contract-vintage`, so local callers don't change. **History floor** No generated
  project predates 0.90 (SA488 sets the v0.90 floor), so the new gate reads nothing older than the
  `0.90.0` tag: no full-history checkout, no walk back past 0.90, and no ID-reuse check against
  revisions before it. Released files are judged against the published tags from `0.90.0` on.
  **Current state** 0.89.0..0.90.0 took 11 min 47 s in the per-commit `git log --full-history`
  calls; `81948d637` raised `test_repository_head_range_is_clean` to 1200 s. `c2b75d72c` took the gate out of
  GitHub Actions: its `scripts/gate_registry.json` entry has `required_contexts: ["local-serial",
  "local-parallel"]` and no `hosted`, `publish` or `bindings.ci_job`; the
  `project-contract-vintage-gate` job and its `test` `needs` entry are gone from
  `.github/workflows/verify.yml` (so also from the tag's Publish run), and
  `scripts/test_gate_parity.py::test_hosted_target_rename_projects_into_the_hosted_job` uses
  `check-migration-freeze`. Until QST19 lands, the gate runs only through
  `make check-project-contract-vintage`, local CI stage 6 and the staged pre-commit hook.
  **Re-enable in hosted CI (part of this ticket)** Once the new gate is in place:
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
  (c) Delete or rewrite `test_repository_head_range_is_clean` and its 1200 s bound: the diff gate
  needs no long-range guard.
  (d) The commit touches `.github/workflows/` and `scripts/gate_registry.json`, so its message
  must carry a `vNN` reference (`check_commit_testimony.py`).
  **Files** `scripts/check_project_contract_vintage.py`, `scripts/_vintage_*.py`,
  `scripts/test_check_project_contract_vintage*.py`, `scripts/gates.mk`,
  `scripts/gate_registry.json`, `.github/workflows/verify.yml`, `scripts/test_gate_parity.py`,
  `docs/technical/validation_policy.md`, `docs/technical/release_gates_policy.md`.
  **Acceptance** The new gate fails a fixture branch that changes an emitted template without
  touching the release-in-progress file, and one that edits a released file, and passes the same
  branch once the step is added. It passes on the 0.90..`v91` range in under a minute (state the
  measured time) and reads no revision older than `0.90.0`. The gate code shrinks by at least half
  (state the before and after line counts). The `Project Contract Vintage Gate (SA207)` job runs
  again on a `v91` branch push in GitHub Actions and passes there (state the run ID and duration).
  `scripts/sync_ci_gate_jobs.py --check` is clean. **Dependencies** QST18. **Gate** Release
  tier (it changes CI and gate infrastructure) and the replaced gate on `v91`, locally and hosted.
  why → the per-commit history walk ran for hours on 0.89..0.90 and was removed from hosted CI
  for the 0.90.0 release

### Track 2 — Module service, model behavior and convention gates

#### Post-release audit work

- [x] **SA564 — Check post-redirect-get at its shared behavior boundary. Tier 2-full, Track 2.**

- [x] **SA631 — Clear the pre-existing failures of the full local gates. Tier 2-full, Track 2.**

- [x] **SA617 — Ship the whole frontend build output in the production image. Tier 2-full, Track 2.**

- [ ] **SA618 — Keep a project app's applied migrations through the website migration. Tier 2-full, Track 2. Plan first.**
  After release. **Problem** (measured 2026-12-09 on bap-web develop): the website migration
  regenerates every project-owned app's migrations with `makemigrations` and carries only the
  operations the autodetector cannot rebuild into renamed appended files
  (`website_migration/project_apps_migration_carry.py`, `NNNN_carried_<suffix>`). A deployed
  database that already applied the donor's files cannot follow the new graph: bap-web's
  regenerated `properties/0001_initial` depended on `quickscale_orgs.0005`, so `migrate` stopped
  with `InconsistentMigrationHistory`; the model changes folded into that `0001` (`ever_published`,
  `slug_history`, the `ListingImageField` `featured_image`) would never reach an existing database;
  and the renamed carries re-ran their data operations, harmless there only because they were
  idempotent. bap-web restored the applied `0001` and moved the changes into
  `0004_propertylisting_slug_history` by hand (`ca50f40`). Phase 4's "migrations from the retained
  volume" did not catch it because the recipient volume was itself built from the regenerated graph.
  **Scope** For a project app with donor migrations, carry the donor's migration files byte for byte
  (names, dependencies, operations) and let `makemigrations` add only a delta migration for model
  changes; keep regeneration for apps without migrations. Fail closed when a donor migration cannot
  be carried or the delta needs a manual decision (renames, non-null fields without defaults).
  Remove the procedure's interim manual check once the tool covers it. **Files**
  `quickscale_devtools/src/quickscale_devtools/website_migration/project_apps_migration_carry.py`, `quickscale_devtools/src/quickscale_devtools/website_migration/project_apps.py`,
  `quickscale_devtools/src/quickscale_devtools/website_migration/project_apps_preflight.py`, the verification stack step that runs `makemigrations`, their tests,
  `docs/technical/project_migration_procedure.md`. **Acceptance** A fixture donor whose project app has an applied
  history (an initial migration on an older module migration, a `RunPython` data step and a later
  field change) migrates; a database built from the donor history migrates on the recipient, the
  upgraded schema equals a fresh install's (`pg_dump -s` diff empty) and `makemigrations --check`
  is clean; the bap-web donor reproduces the `ca50f40` shape. **Dependencies** none. **Gate** Task
  tier and the website-migration suite. why → measured defect on bap-web
  **Plan** (planning cycle 2026-12-16, no product code; the implementation cycle dispatches from this block alone). **Measured today:** `_copy_project_app` prunes every donor app's `migrations/` (`project_apps_ops.py:132-162`); the verification stack runs one `makemigrations <labels>` spec immediately before `migrate` and its post-run hook then appends AST-re-rendered non-autodetector operations as `NNNN_carried_<suffix>` chained to the regenerated terminal (`preflight.py:286-299`, `execution_verification.py:223-226`, `project_apps_migration_carry.py:180-268,368-428`), with same-app-only literal dependencies (`project_apps_migration_analysis.py:617-645`); preflight compiles only copied Python, which today skips `migrations`, and has no rename/non-null-without-default refusal (`project_apps_preflight.py:35-59`); the `makemigrations` subprocess sets no stdin, so a prompt-inducing delta inherits the terminal and can wait for or accept input until the 600 s timeout (`execution_verification.py:47-83`). **Threat model (implementation):** interruption at any copy/carry/makemigrations step then a re-run — on the fresh-first route donor app copies restart wholesale (the recipient app tree is removed and recopied, so a kill during copy leaves only an unexecuted partial tree and blocks every later step) and a delta written before a kill is discarded with that tree and regenerated on retry (its timestamped filename may differ; the donor migration bytes, the graph and the applied operations must not), while the in-place `BASELINE=1` route splits by what the interruption touched: its clean-tree guard (`preflight.py:448-454`) is preserved and still allows untracked files, so an interruption that changed tracked files (registration writes) makes a bare same-command retry refuse before mutation with the manual route below as its only continuation, whereas an interruption during app copy that leaves only untracked output (tracked tree unchanged) passes the guard and the same command re-runs, recopies the partial app tree wholesale under the lock and proceeds; and a surviving `makemigrations` writer from a killed parent keeps the recipient promotion lock held (step 4), so a tool retry waits at that lock — the existing blocking contract (`recipient_promotion.py:120-149`) — until the writer terminates and then re-reads state before it recopies, while manual continuation acquires the same lock before any completeness or graph verification and holds it through `migrate`; one operator runs one website migration at a time and no concurrent actor is admitted; a kill must never leave a recipient that reaches `migrate` with incomplete or altered donor history, and the procedure's manual/hand continuation (its resume cases) is bound to the same completeness check — every expected donor migration path exists in the recipient byte-equal to the donor's, no unexpected migration files are present, and the only permitted extra is the single generated delta chained from the carried leaf where verification already ran `makemigrations` — before `migrate`. **Settled order:** (1) for apps WITH donor migrations, stop pruning `migrations/` in `_project_app_copy_ignore`/`_copy_project_app` so donor migration files (names, dependencies, operations) are copied byte-for-byte at copy time, before `makemigrations`; apps WITHOUT migrations keep today's regeneration unchanged. (2) Validation splits in two phases because the recipient does not exist yet at donor-only preflight (`regeneration.py:764`): donor-only preflight (before any mutation) checks that carried donor migration files compile and parse and classifies every dependency edge form — literal `(app, name)` tuples and `migrations.swappable_dependency(settings.<MODEL>)` are supported forms, every other dynamic form is explicitly refused as manual; recipient-bound proof then runs in the fresh-first plan/execution path after the recipient is generated and donor apps are copied and registered, before `makemigrations`: it builds the recipient migration inventory from the recipient's installed apps (module migrations plus carried donor apps, via the recipient's migration loader/graph) and refuses any donor edge whose target app or migration is absent there, resolving a swappable edge to its target app's first migration only when that app is installed in the recipient. Cross-app edges are allowed when they resolve in that inventory and refused when they do not; the same-app-only rule and the no-models-with-carried-operations refusal (`project_apps_preflight.py:53-58`) are retired or re-scoped for carried-history apps, while a model-less app declaring migrations but no models still refuses, because nothing can delta against it; the recipient-bound inventory helper also provides the completeness check the procedure's manual continuation runs before a hand carry proceeds to `migrate`: every expected donor migration path exists in the recipient byte-equal to the donor's, no unexpected migration files are present, and the only permitted extra is that single generated delta where verification already ran `makemigrations`. Manual recovery then also proves the recipient models match the final migration graph before `migrate` — completing any missing delta under the same lock through step 4's fail-closed `makemigrations` and requiring `makemigrations --check` clean — because donor-byte equality and a valid graph alone do not prove a required delta exists. (3) Retire the selective-reconstruction station (remove a copy, never only add a station): delete the post-`makemigrations` carry hook with `_execute_carry_project_app_migrations`, `_render_carried_migration` and `_carried_operation_elements`, and the `_AUTODETECTOR_OPERATION_NAMES` filtering they alone use; keep only the dependency-graph inspection the new preflight needs, and update the `project_apps.py`/`__init__.py` facade exports that re-exported the deleted names. (4) `makemigrations <labels>` then generates only the delta onto the carried leaf (the bap-web shape: applied `0001`, carried `RunPython`, later field migration, model changes landing in a new appended migration and never folded into `0001`); run it fail-closed with stdin forced to `DEVNULL` and explicitly WITHOUT Django's `--no-input` (the non-interactive questioner auto-answers manual decisions — rename defaults to No, which would write a destructive remove/add, and not-null alteration defaults to NOT_PROVIDED — so it can never be the refusal mode) so rename and non-null prompts hit EOF and error instead of consuming terminal input, and any such failure or multiple-leaf conflict refuses before `migrate` with the manual-decision reason named and no delta file written; the real `makemigrations` command (not a stub) is exercised for the rename, non-null-addition and nullable-to-non-null fixtures, asserting that named refusal, no delta file and no `migrate`; the verification subprocess also inherits the recipient promotion lock fd (`pass_fds`, the `_run_iterate_apply` precedent at `regeneration.py:272-293`, plumbing the `execution.py:732` lock_fd through the verification runner) so a parent-only kill cannot release the recipient while its `makemigrations` child still writes — a tool retry then waits at the promotion lock (the existing blocking `LOCK_EX` contract, not a new refusal) until the writer terminates, re-reads recipient state after acquiring it and only then recopies, while manual continuation must acquire the same lock before any carry, completeness or graph verification and hold it through `migrate`, so verification always observes the final files the writer published. (5) Update every executed and written description of the copy: the executed copy report and docstring (`execution.py:353-368`, today "Copied donor project-owned apps without migrations"), the planned-action text (`planning.py:149-164`), `docs/technical/project_migration_procedure.md` (delete the interim manual check at lines 308-311 and checklist line 689, amend the file-classification row at line 230 to copied-with-migrations plus an appended delta, reword the refused-app guidance at lines 196-199 and checklist line 681 so a cross-app dependency refuses only when it does not resolve in the recipient inventory while resolvable edges including swappable ones are carried; the retained-volume proofs at lines 307 and 688 stay, and specify the matching retry/manual/stop cases in the recovery section (lines 265-290) and checklist (line 685) — fresh-first wholesale retry, `BASELINE=1` untracked-only same-command retry, tracked-dirty manual-only continuation — preserving the existing never-rerun-earlier-mutations and no-blind-rerun rules for a published or uncertain iterate recipient), and the whole ownership rule at `docs/technical/generated_file_ownership.md:133-154`, so plan text, completed report and refusal guidance agree on both regimes (with-history apps copied byte-for-byte plus delta; without-history apps regenerated), and explicitly retire or rebind the generated handoff's carried-operations section (`handoff_prompt.py:181-198`, keyed on the retired `carry-project-app-migration-operations` step slug): rebound to the copy step's donor-carry-plus-delta inventory, with the rendered format version and its snapshot updated if the rendered contract changes. **Files** `quickscale_devtools/src/quickscale_devtools/website_migration/project_apps_ops.py`, `project_apps_preflight.py`, `project_apps_migration_carry.py`, `project_apps_migration_analysis.py`, `execution_verification.py`, `planning.py`, `execution.py`, `project_apps.py`, `__init__.py` (all under that package), `quickscale_devtools/src/quickscale_devtools/handoff_prompt.py` and its snapshot tests, `quickscale_cli/tests/test_website_migration_project_apps.py`, `quickscale_cli/tests/test_website_migration_facade_surface.py`, `scripts/_website_migration_smoke_cases.py`, `docs/technical/project_migration_procedure.md`, `docs/technical/generated_file_ownership.md`, `docs/technical/roadmap.md`, `CHANGELOG.md` (one line at delivery). **Tests (acceptance controls):** split today's opposite expectations into the two regimes — with-history apps carry byte-for-byte and `makemigrations` adds only a delta, without-history apps still regenerate (updating `test_website_migration_project_apps.py:242-246,1241-1262,1374-2072`, turning the external-dependency block at `:1490-1519` into resolve-allowed/refuse-unresolved cases, and the smoke `_case_project_apps` at `scripts/_website_migration_smoke_cases.py:422-474`); add fail-closed fixtures for uncompilable donor graphs, unresolved recipient-bound edges and unsupported dynamic edge forms, a resolvable `swappable_dependency` edge that is carried (the `quickscale_modules/orgs/tests/project_tenant_app/migrations/0001_initial.py:103` shape) and the same edge unresolved refused — donor-only preflight classifying the form as supported and deferring resolution in both cases, recipient-bound execution carrying the resolvable edge and refusing the unresolved one before `makemigrations` — rename/non-null-without-default deltas refused by the real command as settled in step 4, interruption controls that fail during donor copy and after the delta is written — asserting no `migrate` ran in either case and that a retry reaches the threat model's declared outcome (donor migration bytes equal, exactly one delta leaf, `makemigrations --check` clean) — a parent-only-kill control with a writer-pending `makemigrations` stub asserting the tool retry waits at the promotion lock with no recopy while the writer lives, proceeds to exactly one delta after the writer exits and re-reads state after acquiring the lock, and that manual continuation makes no carry mutation and starts no completeness or graph verification until it acquires the same lock, then verifies the writer's final files after acquisition, a public-entry-point `BASELINE=1` pair of controls — an early-copy kill leaving only untracked output whose same-command re-run passes the guard, recopies the partial app and completes, and a post-registration/post-delta kill whose bare retry refuses at the clean-tree guard while the documented manual continuation (under the lock, completeness-checked) proceeds to `migrate` — a manual-continuation control that omits an otherwise unreferenced donor leaf migration and verifies the completeness check refuses before `migrate`, and a tracked-dirty no-report control (kill after registration, before delta generation) asserting manual recovery completes the missing delta under the lock and proves `makemigrations --check` clean before `migrate`; add the real-PostgreSQL acceptance the current stubbed suite lacks — a donor fixture (initial migration on an older module migration, a `RunPython` step, a later field change) applied to a database, then migrated on the recipient without `InconsistentMigrationHistory` and without re-running carried data operations, the upgraded schema equal to a fresh install's (`pg_dump -s` diff empty under a normalizing helper the test adds), `makemigrations --check` clean, and the applied-`0001`-plus-delta shape reproducing bap-web `ca50f40` — in a new module `quickscale_cli/tests/test_website_migration_project_apps_postgres.py` marked `integration` (so the DB-free unit lanes at `Makefile:613,619` deselect it and unit tests stay database-free), provisioned by a module-local session fixture following the `quickscale_core/tests/conftest.py:460-495` pattern (pytest-docker against `quickscale_core/tests/docker-compose.test.yml`, uniquely named donor and recipient databases, `pg_dump` from the same PostgreSQL server) and run at delivery by the named invocation `poetry run pytest quickscale_cli/tests/test_website_migration_project_apps_postgres.py -q -o addopts= --no-cov -m integration` alongside `make check-task` — under that named invocation the fixture fails rather than skips when Docker/PostgreSQL/`pg_dump` is unavailable, so the acceptance control cannot pass by omission (the shimmed smoke gate never substitutes for it). **Stop conditions:** if donor-only preflight cannot compile, parse and classify a donor graph without loading it as Django migrations (loading is donor-only-prohibited; the recipient loader is explicitly allowed after copy and registration for the recipient-bound proof), or a prompt-inducing delta reaches `migrate` or hangs, or the DB acceptance cannot run under its named invocation, stop and re-plan that step rather than widening the carry rules; renames needing a decision and non-null fields without defaults stay manual through the procedure's refused-app hand-carry path, never guessed.
  **Progress** (2026-12-17 salvage): implementation checkpoint `5cdf79069` on `wt-track2`
  (29 files, not merged; snapshot `refs/salvage/SA618-20261217T1526`); focused suites, smoke,
  and named PostgreSQL green; change-tier red only on the hook's duplicate-test finding and
  three pre-existing quality-complexity findings proven identical on this base.
  **Closure criteria** (user triage 2026-12-17: four kept, one deferred; one cycle for kept):
  - Kept: truncated top-level page files refuse by name like nested ones, preserving genuine pages.
  - Kept: utility preservation checks the exact `frontend/src/<utility>` replay roots.
  - Kept: history-free control is one definition asserting generation + forbidden-discovery tripwire.
  - Kept: recovery classification uses post-failure proof or explicit conditional text everywhere.
  - Deferred to Pending: preview/pending derivation from applicable live stations.
  **Review rule:** the re-review blocks only on correctness or safety defects in the kept fixes;
  any new or broader finding becomes a Pending lead, not another cycle.
  **Resume:** read `git log -1 5cdf79069` first. The next delivery reviews
  `60f3a2ef9..HEAD` as one delta, checkpoint included.

- [ ] **SA554 — Keep enhanced Blog taxonomy navigation and its metadata in sync. Tier 2-full, Track 2.**
  After release. **Ownership** Blog taxonomy routes and links. **Scope and acceptance** Use full
  navigation where current partial swaps cannot update the complete head through the shared
  contract. Prove JS-on, JS-off and history loads agree with direct load.
  **Audit** T `blog-taxonomy-navigation-head`. **Dependencies** none. **Files** `quickscale_modules/blog/src/quickscale_modules_blog/views.py`, `quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/_post_card.html`, `quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/tag_list.html`.

- [ ] **SA576 — Apply Forms public metadata through the packaged hook. Tier 2-full, Track 2.**
  After release. **Ownership** Forms public page view. **Scope and acceptance** Reuse the starter
  metadata contract and prove canonical and missing-context behavior on declared public routes.
  **Audit** T `public-page-seo-head`. **Dependencies** none. **Files** `quickscale_modules/forms/src/quickscale_modules_forms/views.py`, `quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html`.
  Enumerate declared public routes and cover unpublished, preview, or tokenized access
  where present. The kit must classify these before choosing whether to emit a public canonical.

- [ ] **SA627 — Add an optional signed time token to Forms submissions. Tier 2-full, Track 2.**
  After release. **Problem** (raised 2026-12-14, experto-ai-web's contact form is spammed by bots):
  the honeypot (`_hp_name`) is Forms' only bot check besides the submit throttle, and it misses
  scripts that post straight to the submit API, since leaving the field out passes. Content
  heuristics and third-party CAPTCHAs (Turnstile, hCaptcha) were discarded (user decision
  2026-12-14); this ticket and SA628 are the chosen checks. **Scope** A new per-form option, off
  by default behind a module setting like `spam_protection_enabled`: the server issues a token
  signed with `django.core.signing` (salted with the form and its organization) that carries its
  issue time; the form schema API (`FormSchemaAPIView`, next to the honeypot marker the serializer
  adds) and `form_page.html` hand it out, and the submit service checks it. A submission whose
  token is missing, invalid, for another form, younger than a minimum age (about 3 s) or older
  than a maximum age (about 1 h) is stored with `is_spam=True` and answered with the normal success
  response, the same way the honeypot treats a filled trap. Both ages are module options with
  manifest validation. No database table and no third-party service. **Threat model** Actors: a
  bot that posts straight to the submit API and a bot that fills the rendered page; a re-run is a
  new submission with no state to recover. Out of scope: replaying one valid token many times
  within its lifetime (the submit throttle bounds it) and bots running a full browser that waits.
  **Files** (starting points) `quickscale_modules/forms/module.yml`,
  `quickscale_modules/forms/src/quickscale_modules_forms/{models,services,serializers,views}.py`,
  `quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html`,
  their tests and the module README. **Acceptance** With the option on: a direct API post without
  a token, a forged or other-form token, a submission under the minimum age and one past the
  maximum age are each stored as spam and get the normal success response; a valid token
  submitted in the window is accepted. With the option off, behavior is unchanged. The README shows
  how a site-owned frontend (experto-ai-web's and bap-web's Alpine contact forms) fetches the token
  and sends it back; adopting it on those sites is site work recorded at delivery.
  **Dependencies** none. **Gate** Task tier with the forms module suite. why → user decision 2026-12-14

- [ ] **SA628 — Add an optional proof-of-work check to Forms submissions. Tier 2-full, Track 2. Plan first.**
  After release. **Problem** As SA627: bots that post to the Forms submit API. A proof-of-work
  check makes each submission cost the sender CPU time, with no third party and no visible
  challenge. **Slices** (dispatch one at a time):
  (a) **Plan and decide**: a read-only Adaptive-mini cycle that writes a **Plan** block into this
  ticket and stops for the user's decision; no code. Present each option plainly with its
  trade-offs and a recommendation, and settle: (i) the protocol: the open ALTCHA format with its
  server library as a dependency, or a small in-module SHA-256 challenge; (ii) how a solved
  challenge is kept from being replayed (a signed expiry alone, or a used-challenge record in the
  cache) and what happens without a shared cache; (iii) the difficulty and the target solve time on a
  low-end phone; (iv) how the browser solver ships: a module static script for `form_page.html`
  and a packaged helper that site-owned frontends (experto-ai-web's and bap-web's Alpine contact
  forms) call before submitting; (v) accessibility and what a browser without JavaScript sees;
  (vi) how it combines with SA627's token and the honeypot (independent per-form options, failures
  stored as spam with the normal success response). A choice the user makes is recorded in the
  ticket with its date.
  (b) **Implement** the decided plan, off by default per form.
  **Files** (starting points) `quickscale_modules/forms/module.yml`,
  `quickscale_modules/forms/src/quickscale_modules_forms/{models,services,serializers,views}.py`,
  `quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html`,
  a new module static solver script, their tests and the module README.
  **Acceptance** With the option on, a submission without a valid solved challenge, or with a
  replayed one, is stored as spam and gets the normal success response; a solved challenge is
  accepted once. With the option off, behavior is unchanged. Tests cover the server check and the
  browser solver.
  **Dependencies** SA627 (same Forms files). **Gate** Task tier with the forms module suite. why → user decision 2026-12-14

#### Roadmap tooling and ticket-ID sweep

Emitted ticket-ID cleanup
stays deferred to N11 without changing the vintage gate or adding an adoption step for
comment-only changes. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. Each track is checked
against its integration branch and by inspecting its working tree.

### Track 3 — Lifecycle, DR and CLI contracts

#### Post-release audit work

- [ ] **SA523 — Rehearse exclusive backup maintenance and interrupted cleanup. Tier 2-full, Track 3.**
  After release. **Ownership** existing lifecycle admission and scratch backup fixtures.
  **Scope and acceptance** Identify every prune, pin/unpin and restore-source entry point and the
  shared maintenance boundary that all participating processes can verify for the same
  backup catalog or store. Include a restore to another destination that uses the same source
  backup. Rehearse overlapping commands in separate processes and a failed remote deletion with
  fake storage. Prove the losing command makes no changes, a successful pin survives cleanup,
  and retry preserves the last recoverable copy. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** none.
  **Gate:** task tier — focused core/backups tests and rehearsal, `make test-integration MODULE=backups`, `make test-unit -- --core`, `make check QUIET=1` (including the `project-contract-vintage` hook).
  Deliver a scratch harness and a written handoff naming the canonical source identity
  and the command entry points. Record a refusal outcome for paths that cannot prove the
  same boundary, including cross-target restores that share the catalog.
  **Threat model:** interruption at any step then a re-run, including a prune interrupted after a partial remote deletion; overlapping prune, pin/unpin and restore-source commands in separate processes against one backup catalog or store, including a restore to another destination using the same source backup and a cross-target restore that shares the catalog. Out of scope: concurrent per-artifact claims (D5 does not adopt them), and processes that address a different catalog/store and cannot prove the same boundary (they refuse with a recorded outcome rather than coordinating).
  **Plan status:** Steps 1–6 implemented in checkpoint `28ae8e6f575799eb0b19324209f0030f7eab201b` (built on `651c143c92ea3f2e55b7b7969a402d848de75d33`); remaining-delivery fixes implemented in checkpoint `7af8a9f09b2adea2a2efaa727e290dbebd538fbc` on `wt-track3`; **Step 7 — delivery reconciliation (in progress):** probe deadlines, vintage supersession, file-path tombstone admission and the pending-snapshot fallback are implemented; catalog-rewind preservation is split out of this ticket (see Decision).
  **Decision (2026-12-16, user triage — split off):** catalog replacement rewinding maintenance state (an in-place restore of an older point resurrects retired points, drops pins set after that point, or resurrects committed unpins) is out of SA523's scope. SA523 closes on the delta already built; neither durable preservation (needs a schema/evidence change, past this plan's stop condition) nor refusal semantics (would refuse most in-place restores of an older point) is chosen now. At closeout, create one follow-up ticket (Track 3, Optional, after release, depends on nothing in flight) that carries the two catalog-rewind closure criteria recorded below, the former slice B rehearsals (interrupted prune → cleanup retry → in-place restore; routed own-pin and absent-from-archive pin; interruption between database replacement and replay), the checkpoint facts (`RestoreAttempt` has no field for pin state; routed DR pins the selected snapshot before execute and the adapter restores by file path, so selected-pin identity must come from catalog state) and the rejected approaches (any-tombstone refusal; in-memory-only pin replay), and that ticket starts with the preservation-versus-refusal design choice. The SA523 runbook handoff states the known limitation plainly: after an in-place restore, re-check rollback pins and do not rely on catalog retirement state for points captured after the restored one. Review of this delta treats the catalog-rewind gap as known and out of scope; the partial pin capture/reapply and pending-only tombstone guards already in the delta stay only if they are correct as far as they go, and are otherwise removed rather than extended.
  **Plan** (steps 1–6 implemented in checkpoint `d9f9a5a5ff6444812cd7ee9db641335377f4a5fe`; remaining-delivery fixes in checkpoint `7af8a9f09b2adea2a2efaa727e290dbebd538fbc`; Slice A next, then step 7 closeout; original plan retained). **Files** `quickscale_core/src/quickscale_core/dr_engine/_lock.py`, `quickscale_core/src/quickscale_core/dr_engine/_prune.py`, `quickscale_core/src/quickscale_core/dr_engine/_report.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_core/tests/test_dr_engine_lock.py`, `quickscale_core/tests/test_dr_engine_orchestration.py`, `quickscale_core/tests/test_dr_engine_orchestration_a2b.py`, `quickscale_core/tests/test_dr_engine_orchestration_a3.py`, `quickscale_modules/backups/tests/test_maintenance_rehearsal.py` (new scratch harness), `quickscale_modules/backups/tests/test_services.py`, `docs/deployment/railway-operations.md`, `quickscale_modules/backups/README.md`, `docs/technical/module_architecture.md`, `docs/technical/roadmap.md`, `docs/others/tech-audit.md`, `CHANGELOG.md`. **Step 1 — shared boundary and canonical identity.** Reuse the existing lifecycle admission rather than adding a second lock: the shared maintenance boundary for one backup catalog/store is the single session-level PostgreSQL advisory lock in the catalog database under the existing `quickscale.lifecycle` namespace/keyed by database name (existing file-lease fallback and live legacy-lease refusal for non-PostgreSQL), so prune, pin/unpin, restore, purge and media sync all contend on it. Add a catalog-maintenance lease constructor in `_lock.py` that resolves the canonical catalog identity from the default connection settings using the existing normalized non-secret identity (`engine`, lowercased `host`, defaulted `port`, `name`, matching the artifact `source_database_identity` rules), refuses with a fixed `BackupConfigurationError` when that identity is missing or ambiguous, opens the direct session from the default catalog connection settings (not a privileged maintenance credential, keeping prune allowed in the serving admin dispatch), and preserves the busy refusal outcome (extend its wording to name backup maintenance and update bounded tests). The canonical source identity of an artifact remains its recorded `source_database_identity`, verified by the existing identity/declared-source rules; the catalog identity is the boundary key. **Step 2 — prune.** In `_prune.py`, `prune_expired_backups` acquires the boundary before its retained-recovery and pin/eligibility reads and holds it through every deletion and catalog status write for both real and dry-run runs (dry-run still writes nothing), so a pin or restore that completed first is observed and a losing prune is refused before any read-dependent change; split direct `delete_artifact_files` (admin/service deletion) to take the boundary while the prune loop uses an internal already-held helper so no nested lease is taken. **Step 3 — pin/unpin.** In `_report.py`, `set_backup_snapshot_rollback_pin` and `clear_backup_snapshot_rollback_pin` acquire the boundary around the snapshot read, validation and save; a pin that wins before prune is visible inside prune's boundary and survives cleanup, a pin that loses to a held boundary is refused with no row, pin-field or file change, and pinning after deletion keeps the existing deleted refusal. **Step 4 — restore source use.** In `_restore.py`, a non-dry-run `restore_backup_source` acquires the boundary before resolving or materializing the source and holds it through execution and artifact metadata persistence, threading the held lease into `_execute_restore_for_resolved_source` (keeping inner acquisition for callers that enter there directly, such as admin uploads, and moving it ahead of source validation and the stable-archive copy); dry-run keeps its documented no-lease path and the existing `BackupLockReleaseError` warning contract is preserved. Recorded `source_database_identity` plus catalog identity and the existing `QS_BACKUPS_SOURCE_DB_URL` or source-lost proof remain the source boundary proof: a cross-target restore sharing the catalog holds the same catalog boundary and a loser is refused busy with no changes, while a path whose source or catalog identity cannot be proven (missing/malformed recorded identity, mismatched declaration, missing canonical catalog identity) refuses before any destructive step with that refusal outcome recorded. **Step 5 — scratch rehearsal harness.** Add `quickscale_modules/backups/tests/test_maintenance_rehearsal.py` as a PostgreSQL integration harness that creates scratch databases (reusing the drill-environment/`_run_django` helpers from `test_restore_drill.py` or a shared scratch helper) and runs real `quickscale_backups_prune`, `quickscale_backups_pin` and `quickscale_backups_restore` commands in separate child processes with deterministic marker/DB synchronization (no sleeps) and a fake remote deleter injected in the prune child (patching the S3 delete key path to record attempted keys and fail a chosen key): (a) a prune paused inside fake remote deletion while holding the boundary overlaps a pin command in another process — pin exits with the busy refusal and leaves snapshot rows, pin fields, local files and remote objects unchanged, then the released prune completes; (b) an expired pinned snapshot plus an expired unpinned snapshot — a successful pin command runs before prune, prune deletes only the unpinned point and keeps the pinned snapshot, dump, files and checksum; (c) a failed remote deletion after earlier keys/progress — prune exits nonzero without marking the affected snapshot deleted, keeps the newest complete snapshot and its dump bytes/checksum readable, and a retry under the boundary deletes the expired point while preserving that last recoverable copy; (d) overlapping restore-source commands and a cross-target restore sharing the catalog — an overlapping command is refused with no target or catalog change, a cross-target restore using the same source backup contends on the same catalog boundary, and an unprovable source/catalog path refuses before mutation with the unchanged target recorded as the refusal outcome. **Step 6 — written handoff.** In `docs/deployment/railway-operations.md`, add the maintenance-boundary handoff naming the canonical source identity (artifact `source_database_identity` and normalized catalog database identity), the shared boundary and its lock/lease semantics, every prune, pin/unpin and restore-source entry point with its eligibility checks and boundary ownership (management commands, admin views/actions/background dispatch, CLI DR capture/execute/media/pin path, adapter functions, post-capture prune, scheduled retention, direct admin/service artifact deletion, and cross-target copy/saved-report/source-lost restores), the refusal outcomes for paths that cannot prove the same boundary including cross-target restores that share the catalog, the D5 exclusive-maintenance model (no per-artifact claims), and the rehearsal command `make test-integration MODULE=backups K=maintenance_rehearsal`; add a behavior pointer in `quickscale_modules/backups/README.md` and one invariant bullet in `docs/technical/module_architecture.md` without duplicating the operator sequence. **Step 7 — delivery reconciliation.** Keep audit `backup-prune-races-rollback-pin` open for the enforcement slice and add a **Progress** reconciliation-log entry without changing open counts; add one v0.91 `CHANGELOG.md` bullet (no ticket id, observable behavior, at most two sentences); close SA523 `[x]`, collapse it to its title, delete its body, remove its schedule row and SA524's dependency edge on it, run the declared sync and roadmap checks, and run the task-tier gate. **Tests** core unit controls for canonical catalog identity normalization and missing/ambiguous refusal, catalog lease contention with `lifecycle_lease` and across host spellings, prune/pin/restore boundary acquisition and busy refusal (adjusting bounded pure-mock orchestration tests to inject the boundary), no nested lease on orphan deletion, dry-run preservation and the restore release-warning contract; the new scratch harness scenarios above prove loser-no-change, pin-survives-cleanup, failed-remote-delete retry preserving the last recoverable copy and cross-target refusal outcomes through real commands; keep `test_dr_engine_lock`, the orchestration suites, `test_lifecycle_advisory_lock`, `test_maintenance_boundary`, `test_services`, `test_persistence`, `test_restore_command`, `test_restore_drill`, the backups integration suite (`make test-integration MODULE=backups`), core unit tests (`make test-unit -- --core` or the focused owning suite), `make check QUIET=1`, and the declared roadmap commands/tests green. **Stop** if the boundary needs a schema migration, new dependency or new public CLI/API contract; if an existing supported restore path (saved-report, source-lost or cross-database copy) would become a refusal beyond the recorded boundary/identity refusals instead of keeping its current contract; if the rehearsal needs Docker/e2e or a non-PostgreSQL server rather than the backups PostgreSQL integration profile; if the harness can pass only through a boundary stub instead of the real command entry points; or if the work exceeds the slice size or adds an actor beyond the threat model above.
  **Decision (2026-12-16, user triage — Slice A findings):** (1) legacy 5432-sentinel corroborate-or-refuse — dropped. Real projects start their backups at this version, and current capture records the effective port (`PORT`, then `PGPORT`, then 5432), so a recorded 5432 is an accurate port and the blank-versus-explicit ambiguity exists only for captures from earlier code, which no project holds. Slice A removes the legacy special case in `_source_boundary_settings` (`_restore_boundary.py`) so a recorded 5432 takes the same `_proven_same_database` path as any other port, and corrects the `_proven_same_database` docstring in `_cross_database.py` that still says capture fills a blank port with 5432. (2) `_lock.py` trim — kept. (3) `PGPORT` test isolation — kept.
  **Remaining delivery** Slice A implemented in this dispatch (`v91` sync conflict unioned by user authorization; checkpoint folded; sentinel removed, `_lock.py` under 800 lines, `PGPORT` isolated): the closure criteria below are met in the delta. Slice B (depends on A): clean whole-delta review of `1c904a78ff988f5a85080623f6e38037ba1e81dc..HEAD` (checkpoint included), the task-tier gate, and Step 7 closeout including creating the QST28 follow-up ticket named in the Decision; the project-contract adoption step for the staged backups runtime changes is already declared in the delta.
  **Progress** checkpoint `7af8a9f09b2adea2a2efaa727e290dbebd538fbc` on `wt-track3`, not merged, green: `make check-change QUIET=1` exit 0 on the checkpoint tree; commit hooks red: project-contract-vintage (committed `--no-verify` per salvage template, folded on resume). The referenced dispatch ran two cycles (nine review rounds, none clean) plus this salvage; the full task-tier gate has not run. The QST28 follow-up ticket is created at closeout (Slice B), not before. Resumed 2026-12-17: checkpoint folded onto `v91`; Slice A implemented with its controls; the vintage adoption step is already declared in the delta.
  **Closure criteria** (the probe-deadline, vintage-step, file-path tombstone and pending-snapshot fallback items from the earlier triage are implemented in the delta and still need the clean whole-delta review):
  - The legacy 5432-sentinel special case is removed from `_source_boundary_settings`: a recorded 5432 is treated as the effective capture port like any other, with a focused control, and the `_proven_same_database` docstring matches current capture.
  - `quickscale_core/src/quickscale_core/dr_engine/_lock.py` is brought back under the quality gate's 800-line ceiling without changing the gate.
  - The canonical-identity test isolates its `PGPORT` environment explicitly, covering both the unset default and an explicit override.
  **Moved to the follow-up ticket** (not SA523 closure criteria):
  - After an interrupted prune, a cleanup retry and an in-place restore of a later point, the retired point remains ineligible for pin, restore-source admission and retention, and the later point remains recoverable; a refusal instead must unblock once cleanup completes and name a verified alternative route.
  - Rollback pins survive catalog replacement durably: a pin set after the restored point was captured (including the routed restore's own required pin and a pin on a newer point absent from the archive) remains effective after the restore and after an interruption between database replacement and pin replay, and a committed unpin is not resurrected by the archive.
  **Resume** Read `git log -1 7af8a9f09b2adea2a2efaa727e290dbebd538fbc` first. The next delivery reviews `1c904a78ff988f5a85080623f6e38037ba1e81dc..HEAD` as one delta, checkpoint included. The user's triage is recorded (Decision: split off); the Slice A triage is recorded (Decision: Slice A findings); Slice A is implemented, so the next dispatch is Slice B. **Sizing** Tier 2-full remainder: Slice B is whole-delta review confirmation, gate and closeout.
- [ ] **SA524 — Enforce exclusive maintenance for prune, pins and restore sources. Tier 2-full, Track 3.**
  After release. **Ownership** shared lifecycle admission, DR prune, and backup catalog entry
  points. **Scope and acceptance** Apply SA523’s shared exclusive boundary to retention,
  pin/unpin and restore-source use. Recheck eligibility and existing pins while holding it; keep
  ownership until each operation has a known outcome. Refuse overlap and missing or ambiguous
  ownership. Use the existing failed-delete reconciliation path or stop while its result remains
  unproved. Verify all supported entry points, including scheduled retention, on a fixture catalog
  and fake storage. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA523.
  List the supported entry points and their eligibility checks. Document the existing
  failed-delete recovery command and accepted evidence, or record an explicit refusal when
  the outcome or recoverable copy count cannot be proven.

- [ ] **SA525 — Publish verification reports without losing history. Tier 2-full, Track 3.**
  After release. **Ownership** DR report and sidecar writer. **Scope and acceptance** Serialize
  append at the shared writer and atomically publish the new report. Distinguish absent from
  unreadable evidence. Inject failure after staging and race two appends.
  **Audit** T `backup-verification-report-rewrite-truncates-sidecar`. **Dependencies** none.
  Use separate processes for the two appenders. Assert both entries survive and an
  unreadable existing report keeps its original bytes while the writer reports failure.

- [ ] **SA445 — Let storage declare its media-handle capability to the DR engine. Tier 2-full, Track 3.**
  After release. **Files** `quickscale_core/src/quickscale_core/dr_engine/_media_transfer.py`, `quickscale_core/src/quickscale_core/dr_engine/_metadata.py`,
  `quickscale_core/src/quickscale_core/dr_engine/_sidecar.py`, `quickscale_modules/storage/src/quickscale_modules_storage/apps.py`, `scripts/module_conventions/rules_identity.py`.
  **Scope and acceptance** Coherence option (a) remainder: storage registers the capability; `dr_engine` stops importing storage by name; drop that rule 37 exception. The detector passes without the storage entry; backups media capture and restore are unchanged.
  **Dependencies** none. why → coherence `core-module-name-references`, arch `core-holds-module-vocabulary`

- [ ] **SA457 — Let orgs declare its purge tombstone lookup through the registrar. Tier 2-full, Track 3.**
  After release. **Files** `quickscale_core/src/quickscale_core/dr_engine/_purge_barrier.py`, `quickscale_core/src/quickscale_core/purge_authority.py`,
  `quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py`, `scripts/module_conventions/rules_identity.py`, `quickscale_core/tests/test_dr_engine_purge_barrier.py`.
  **Scope and acceptance** Orgs declares its tombstone lookup through `register_purge_history_table`; `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception. Restore purge-barrier plans are unchanged with orgs enabled and absent.
  **Dependencies** none. why → coherence `core-module-name-references`

- [ ] **SA446 — Pass the backup connection through the backups DR policy. Tier 2-full, Track 3.**
  After release. **Scope and acceptance** Backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35); operator env names are unchanged; drop those exceptions. **Slices** (A) policy field and the first readers: **Files** `quickscale_modules/backups/src/quickscale_modules_backups/persistence.py`, `quickscale_core/src/quickscale_core/dr_engine/persistence.py`, `quickscale_core/src/quickscale_core/dr_engine/_primitives.py`, `quickscale_core/src/quickscale_core/dr_engine/_connection.py`, `quickscale_core/src/quickscale_core/dr_engine/adapter.py`;
  (B) remaining readers and the exceptions: `quickscale_core/src/quickscale_core/dr_engine/_cross_database.py`, `quickscale_core/src/quickscale_core/dr_engine/_source_history.py`, `quickscale_core/src/quickscale_core/dr_engine/_lock.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py`, `scripts/module_conventions/rules_identity.py`.
  **Dependencies** none (after SA523–SA525 on the restore command). why → coherence `core-module-name-references`

- [ ] **SA447 — Let modules register shell fragments with the kit. Tier 2-full, Track 3.**
  After release. **Scope and acceptance** Coherence option (a) remainder: modules register shell
  fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop
  that rule 37 exception. The banner renders once with orgs and nothing without; the detector passes
  without the `_shell.py` entry. **Files** `quickscale_ui/src/quickscale_ui/templatetags/_shell.py`,
  `quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py`, `scripts/module_conventions/rules_identity.py`,
  `quickscale_ui/tests/test_shell.py`. **Dependencies** SA457 (same orgs `apps.py`); the
  `rules_identity.py` exception edits merge serialized with SA445 and SA446. why → coherence `core-module-name-references`

### Track 4 — Embedded module behavior

#### Post-release audit work

- [x] **SA541 — Prove disabled provider projections on a configured profile. Tier 2-full, Track 4.**

- [x] **SA567 — Classify Social public pages in both runtime modes. Tier 2-full, Track 4.**

- [x] **SA569 — Retain provider configuration through module disable. Tier 2-full, Track 4.**

- [x] **SA557 — Apply direct typed snapshot reads where rule 42 governs. Tier 2-full, Track 4.**

- [x] **SA574 — Verify a backend’s zero-send result is a delivery failure. Tier 2-full, Track 4.**

- [ ] **SA616 — Derive the PostHog CSP origins from the configured host, with no fallback. Tier 2-full, Track 4. Plan first.**
  After release. **Problem** (measured 2026-12-08, when experto-ai-web moved to the PostHog EU
  cloud): (1) The generated Content Security Policy blocks browser analytics in every region.
  `settings/base.py.j2:310-326` allows only `'self'` plus the kit hash in `script-src` and only
  `'self'` in `connect-src`. The analytics module adds no origins, yet the generated
  `base.html.j2:75` loads `analytics.js` on every page. In production, where the policy is
  enforced, the browser blocks posthog-js calls to the ingestion host and the scripts it loads
  lazily from the `*-assets` host. Only server-side `capture_event` arrives. The template comment
  (`base.py.j2:304`) leaves the origins as a manual edit, so experto-ai-web hand-wrote the US hosts,
  and switching to EU needed a code change and a deploy (experto-ai-web `d3fef19`), not just
  `POSTHOG_HOST`. (2) The host resolution falls back silently, against the
  [fail-hard principle](decisions.md#fail-hard-principle). The `posthog_host` option in
  `quickscale_modules/analytics/module.yml` defaults to `https://us.i.posthog.com` as the "fallback
  … when the host env var is blank". `_settings.py` `resolve_posthog_host()` returns the override,
  else that fallback. The generated `themes/showcase_react/src/analytics.ts:3` hard-codes
  `POSTHOG_DEFAULT_HOST`. `quickscale_cli/.../commands/_finalize.py:220-229` prints
  `app.posthog.com` links and "leave blank to fall back". A blank host with an EU key silently sends
  events to the US host, which rejects them. (3) Two sources for the browser key and host: the
  generated `analytics.ts` reads the build-time `VITE_POSTHOG_KEY` and `VITE_POSTHOG_HOST`, apart
  from the server's `POSTHOG_*` values, and so ignores the server's `exclude_debug` and
  `exclude_staff` policy. experto-ai-web replaced it with the server-rendered
  `quickscale-analytics` JSON block that `analytics_public_config_json` fills.
  (4) The production image is built without `VITE_POSTHOG_KEY`, so every migrated showcase_react
  site ships browser analytics dead until hand-fixed (bap-web production, 2026-12-09); bap-web
  `4dc1e59` carries experto-ai-web's server JSON block and derives the CSP origins from `POSTHOG_HOST`.
  The migration procedure (Phase 4 item 4, Phase 5 item 13, module environment variables) checks
  the browser path as the interim step.
  **PostHog docs** (read 2026-12-08: `posthog.com/docs/advanced/content-security-policy`,
  `/advanced/proxy`, `/libraries/js`, `/libraries/js/config`, `/libraries/python`,
  `/libraries/django`): the CSP page recommends `https://*.posthog.com` in `script-src` and
  `connect-src`, plus `worker-src 'self' blob: data:` for session replay. It advises against
  stricter lists because "the exact subdomains may change". Behind a reverse proxy, only the
  proxy's own domain is needed, with `ui_host` set to the PostHog app host. SDK conformance gaps
  found in the same review (the QST17 upgrade removed `capture_event`'s `TypeError` retry, which
  could not work on the `capture(event, **kwargs)` signature of SDK 6 and later, and moved the
  module to the Python SDK 8.x): server-side anonymous IDs (`anonymous:<hex>`) create person profiles; the docs
  mark such events personless (`process_person_profile: False`). The browser `posthog.init` omits
  the recommended `defaults` snapshot, and `capture_pageview: true` records only the first load, not
  client-side React route changes (`'history_change'`). The docs now cover the Python SDK 8.x, which the
  module now pins. Verified fine: the client is built in `ready()` (gunicorn does not preload), and
  the SDK registers its own exit flush (verified on 8.x).
  **Plan** (planning cycle 2026-12-16, no product code; slice (b) implements only after the user records decisions (i)–(viii) below with a date, and this block records no decision for the user). **Measured corrections to the starting points above:** the server fallback today is env override (`POSTHOG_HOST`, blank falls through) > the `quickscale.yml` `posthog_host` option > the manifest US default (`_settings.py:53-58`, `module.yml:42-48`), so an explicitly blank option is already refused at the manifest boundary while a blank env value silently uses the option/default; a live empty key already fails startup (`checks.py` E003, malformed host E004, both skipped when disabled or DEBUG-excluded); and `quickscale_core/src/quickscale_core/apply/steps/env_sync.py:139-151` plus the analytics README repeat the fallback the ticket's file list did not name. **Threat model (for slice (b)):** interruption at any apply/update step then a re-run the project-operation lock serializes cooperating QuickScale commands but cannot prevent an editor saving `quickscale.yml`/env during an apply, so independent edits are excluded by the operating procedure, not by the lock (no new actor is admitted); out of scope: PostHog server-side availability (vendor behaviour, not configuration). **Decisions needed from the user** — each option below is open until recorded here: (i) **Who owns the CSP origins.** (A, recommended) An analytics-owned derived-origins helper (new, beside `_settings.py`) that the generated `settings/base.py.j2` composes into `script-src`/`connect-src`, reading the projected `QS_ANALYTICS_*` settings lazily at settings-import time so an env-only host change needs no re-apply, and returning no origins when analytics is disabled (disabled analytics keeps its settings, so the helper must check `QS_ANALYTICS_ENABLED` itself); the helper is total at settings-import time — a blank or unmappable host yields no origins there and never raises, because the credential-free production image build imports settings during `collectstatic` (the Dockerfile runs it with `QS_SKIP_MODULE_CHECKS=all`, which exempts app checks, not settings import), so the refusal lives only at the live startup boundary in (ii); trade-off: the generated settings import an embedded module helper, a placement slice (b) must prove with a generated-settings control before anything else lands. (B) A generic module CSP-source surface in `settings/modules.py`: generation-time rendering cannot compute origins from a runtime env host, so this still needs a runtime helper reading a generic mapping — more machinery (manifest derivation, wiring, loader rules) for a second consumer that does not exist yet; name it only if a second CSP-needing module is queued now. (C) Analytics middleware extending the header: module middleware is appended after Django's CSP middleware (`base.py.j2:120,140`), so its response phase runs before that middleware writes the header; reject unless slice (b) proves Django 6.0.11 behaviour otherwise with a focused control. The storage `PUBLIC_MEDIA_URL` → `img-src` projection (`_media_csp.py`) is the precedent for composing a module-derived exact origin in `base.py.j2`, not for a generic surface. (ii) **One required host source, no default.** (A, recommended) Both existing sources with one precedence and no default: a non-blank `POSTHOG_HOST` env value, else the `quickscale.yml` `posthog_host` value, else startup refusal E004 when analytics is live (the E003 pattern, preserving the disabled/DEBUG-excluded early return); the manifest loader requires every option to declare a non-null default (`loader_options.py:442-457`), so 'no host configured' is represented as `default: ''` with the option pattern explicitly allowing blank-as-unset (deleting the key fails manifest loading before any runtime precedence exists; removing the option outright is a schema change to flag as a prerequisite, not a Step-1 edit); the US default and every "leave blank to fall back" text are removed (`module.yml`, `env_sync.py`, `_finalize.py`, README), and plan/configurator for an enabled analytics without either source refuses or takes an explicit value instead of writing the US default — slice (b) must name which. (B) Env-var only: cleanest single source and matches how both migrated sites already run, but every project carrying only the option must migrate it to env through the adoption step. (C) `quickscale.yml` only: makes the committed desired state authoritative, but a per-deployment region switch (the measured EU move) then needs a code/deploy change again, which is the defect being fixed. (iii) **Assets origin.** (A, recommended) Deterministic derivation: a cloud host `<region>.i.posthog.com` (single-label region) maps to `<region>-assets.i.posthog.com`; any other valid http(s) host (self-hosted, reverse proxy) serves assets from itself; shapes it cannot map (userinfo, non-empty path beyond `/`, query, fragment, invalid port/host) refuse at startup beside E004. `script-src` gains the assets origin and `connect-src` the ingestion origin (once when they coincide). (B) A second required setting `posthog_assets_host`: explicit where derivation is surprising, but two settings can disagree and every cloud user must fill both. (iv) **Missing host in the browser.** Remove `POSTHOG_DEFAULT_HOST`; with the server-JSON source (vii) the bundle initialises only from a present, `enabled` block, stays off when the block says disabled/absent (analytics off is a configuration, not an error), and throws loudly when a block claims enabled with a blank/malformed host (unreachable after the (ii) startup refusal; the `decisions.md` "JS fails loudly" rule, not a silent skip). (v) **Adoption path.** One new manual contract step, fresh ID, `minimum: "0.91.0"`, `requires_modules: [analytics]` with a non-optional `modules/analytics/` target for the changed runtime seam, and positive checks that the derived-origin composition exists in `{package}/settings/base.py`, the server JSON block exists in `templates/base.html`, and `frontend/src/analytics.ts` carries a witness string only the new reader contains (the loud enabled-but-hostless failure message from (iv) — both migrated sites' current bundles already consume the server JSON block yet still fall back with `|| POSTHOG_DEFAULT_HOST`, so a JSON-block witness alone passes on today's defective bundles; the US-default absence itself is proven by shipped-source tests in Step 3, not by this step, the gate having no absence check); Step 5's fixtures therefore include a rejecting control shaped like both sites' current bundles and an accepting control after browser adoption, and until that witness passes on a site its browser adoption stays explicitly pending operator verification, not proven by the step; its adoption text tells the operator to delete hand-written PostHog origins (`POSTHOG_CSP_ORIGINS` and the experto-ai-web block) and to move any fallback-only `posthog_host` value per (ii). The vintage gate has no absence check, so the step proves the new seam present and cannot prove the hand-written origins removed — if proving removal is required, stop (see Stop). The step appends serialized with SA617/QST18 edits to the declaration (into QST18's `contract_steps/0.91.0.yml` release file), and existing steps `posthog-frontend-sdk-refresh-2026-12` / `analytics-blank-distinct-id-never-captures` keep their checks (the bundle file stays loaded by `base.html`, so `sa390-spa-retirement`'s witness also stays true). (vi) **Wildcard vs exact origins.** (A, recommended) Exact derived origins per (iii): they satisfy the ticket's acceptance tests, keep the strict `'self'` + kit-hash posture the generated-CSP tests pin, and switching region is an env change once derived. (B) `https://*.posthog.com` in `script-src`/`connect-src` per PostHog's docs: covers both clouds with no derivation, but grants every PostHog subdomain, still needs the host origin added for self-hosted/proxy, and loosens the pinned generated policy for projects that never enable analytics-adjacent traffic. (vii) **One browser config source.** (A, recommended) Server JSON: fresh `base.html.j2` emits the `analytics_public_config_json` block (the tag already escapes `<`/`>`/`&` and applies `exclude_debug`/`exclude_staff` per request) only when analytics is among the generated modules, through a seam proved absent-safe when the module is later removed (`quickscale remove analytics` deletes the tag library while the user-owned `base.html` remains; a `{% load %}` left there fails template compilation even inside `{% if %}`, so Step 3 must either land a rendering seam with a generated/adopted-then-removed page-render control proving pages still render with analytics gone, or stop and ship the explicit pre-removal adoption requirement — delete the block lines before removal, in the adoption/removal text — with the same removed-module control proving that documented path), `analytics.ts` parses that block instead of `VITE_POSTHOG_*`, and `VITE_*` leaves `env_sync.py`, `vite-env.d.ts` and the finalize text; this also removes the build-time-key dead-in-production defect because the production image needs no build arg. (B) Build-time `VITE_*` kept: needs new Dockerfile/compose build-arg plumbing to reach production at all, cannot enforce staff/debug exclusion, and cannot satisfy the ticket's acceptance as written (changing only the configured host changes the served CSP header and the browser config) — a bundle built for US still sends to US after a runtime switch to EU — so B is selectable only with a user-approved acceptance change replacing 'configured host' with 'host at build time'; Steps 3 and 5 are written for (A) and conditional on the selected source, and under (A) the control is same-build: build once, flip only the runtime host US→EU, and both the served CSP and the browser config follow with no rebuild. Adding analytics later to an existing project adopts the block through the (v) step's text (user-owned `base.html`). (viii) **SDK conformance gaps.** (A, recommended) Split them into their own queued task depending on this one: personless anonymous events (`process_person_profile: False`), the `defaults` snapshot and `history_change` pageviews then change without growing this slice past its size, though they touch the same files later and so run sequentially. (B) Keep them here: the browser half rides the `analytics.ts` edit, but the server half widens `services.py` controls and mixes vendor-conformance behaviour into a CSP/host delivery. **Files** (slice (b) write paths, rechecked at implementation) `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/{src/analytics.ts,src/vite-env.d.ts,src/posthog-js.d.ts,templates/base.html.j2,README.md}`, `quickscale_core/src/quickscale_core/apply/steps/env_sync.py`, `quickscale_modules/analytics/module.yml`, `quickscale_modules/analytics/src/quickscale_modules_analytics/{_settings,checks,services}.py` plus the new CSP helper module, `quickscale_cli/src/quickscale_cli/commands/_finalize.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`, `quickscale_modules/analytics/README.md`, `docs/technical/{generated_project_structure,frontend,project_migration_procedure}.md`, `CHANGELOG.md`, and the pinning tests/fixtures (`test_generated_csp.py`, analytics `test_{apps,services,adapter,templatetags}.py`, CLI analytics parity/manifest/finalize/env-example tests, `test_react_theme_integration.py`, `tests/fixtures/emission_manifests.json` hashes regenerated for every emitted path the chosen branch changes (`frontend/src/analytics.ts`, `frontend/src/vite-env.d.ts`, `templates/base.html`, `{package}/settings/base.py`, and `frontend/src/posthog-js.d.ts` when the chosen branch changes it, e.g. typing the `defaults` option under (viii)(B), in all variants), `tests/fixtures/adapter_settings/analytics.txt`). **Step 1 — host source and refusals first:** replace the manifest US-host default value with the `''` unset sentinel (the key itself stays, per (ii)), redefine precedence per (ii), extend the startup check to refuse a blank/unmappable live host (naming the source that was actually consulted), delete every fallback text, and prove with controls conditional on the recorded (ii) choice — the hosts each source accepts are passing controls only under (A) dual-source; under a single-source (B) or (C) choice, a project setting only the retired source refusing at live startup is the passing control and the surviving-source-only project passes: a blank env no longer reaches the US host, neither source refuses at live startup but still starts when disabled/DEBUG-excluded. **Step 2 — derived CSP origins:** add the (i)/(iii) helper, compose it in `base.py.j2` (local settings keep report-only inheritance), and prove exact header origins for US, EU, self-hosted and proxy hosts, no origins when disabled, and the unchanged no-analytics policy, plus the paired image controls: an analytics-enabled production build with no runtime host collects static successfully, and real serving startup with that same missing host refuses. **Step 3 — browser source:** emit the JSON block per (vii), rewire `analytics.ts` per (iv) (including the `defaults`/`history_change` choice only if (viii)(B) was chosen), add a frontend unit control for the resolver, and regenerate the emission fixtures. **Step 4 — operator surfaces:** `_finalize.py`, `env_sync.py`, the analytics README, the generated `showcase_react/README.md` (whose development section currently instructs `VITE_POSTHOG_KEY`), and the three docs above say required-host/no-fallback in one voice. **Step 5 — adoption step:** append the (v) step serialized at merge, with vintage fixtures proving both migrated sites' shapes pass once adopted, a missing seam refuses, and the current JSON-reader-plus-fallback bundle shape refuses. **Step 6 — closeout:** task-tier gate with the analytics suite and generated-project lane, the vintage gate, one CHANGELOG line, and this ticket's closeout edits. If Steps 1–5 exceed the slice size (~5 production files / 2 large modules), split after Step 2 only as a standalone first slice that also ships Step 5's adoption step narrowed to the settings/CSP seam and the host-source migration, with its own compatibility controls (a project retaining its user-owned `settings/base.py` gets the manual composition adoption on the `sa496` precedent, and updating the module alone changes nothing there until adopted; a legacy project relying on the old US default — valid key, no env host, no explicit YAML host — must set an explicit host in the source surviving the recorded (ii) choice (both sources only under (ii)(A)) as an adoption step before the cutover takes effect, proven by a legacy-default upgrade control that refuses at live startup naming the missing explicit host until it is set in that source and then passes (under a single-source choice, setting only the retired source still refuses), while a disabled legacy project still starts on the `''` sentinel); the browser source (Step 3), its witness half of Step 5, and Step 4's browser-specific guidance (the generated README's `VITE_POSTHOG_KEY` section and browser docs) are the deferred remainder, stated as such so no dispatch claims browser adoption from the first slice; Step 4's runtime-host guidance is NOT deferred — the `_finalize.py` and `env_sync.py` host lines (including interpolated resolved-host text, which under the `''` sentinel must never advertise a fallback to an empty value) ship in the first slice with Step 1 and its text controls, and count toward that slice's size stop **Tests** exact-origin header assertions per host shape and disabled; E004 controls for blank env+option, unmappable shapes and the consulted-source message; `resolve_posthog_host` precedence controls; template-tag escaping/policy controls reused as-is; finalize/env-example text controls; generated-settings import control for the helper placement; emission-manifest parity; vintage adoption fixtures. **Stop** if any of (i)–(viii) has no dated user decision in this ticket; if the helper placement needs a new public `quickscale_core.runtime` API or a schema/migration change instead of the decided surface; if Django's CSP middleware behaviour contradicts Step 2's composition assumption; if the adoption step must prove hand-written origins absent (no absence check exists); if QST18's file layout lands first and the step cannot be appended serialized; or if the work exceeds the slice size after the Step-2 split.
  **Decisions** (user, 2026-12-16, checked against experto-ai-web `d3fef19` and bap-web `4dc1e59`,
  the two sites that hand-fixed this; where this record and the Plan differ, this record wins):
  (i) A: analytics-owned helper composed in `base.py.j2`, on the storage `media_csp_img_sources`
  precedent both sites already use. (ii) C, revised the same day from env-only: `quickscale.yml` only, the module convention
  (non-secret settings in `quickscale.yml`, as storage `bucket_name`/`endpoint_url`/`region_name`
  and notifications `sender_email`/`resend_domain`, which both sites already set; secrets only in
  env). `posthog_host` keeps its key with a `''` default (storage `endpoint_url` precedent) and
  loses the US default; the `posthog_host_env_var` option and the env override go (a project still
  setting it fails loudly as an unknown option); `quickscale plan`/`apply` refuses an enabled
  analytics block with a blank host, and live startup keeps E004 as the backstop. A region switch
  is a `quickscale.yml` edit, apply and deploy. (iii) A, derived assets
  origin, but both origins go in both `script-src` and `connect-src`, the shape both sites run in
  production; the stricter split is unproven. (iv) Delete `POSTHOG_DEFAULT_HOST` and the `||`
  fallback; no extra browser error path (the plan and startup refusals cover it). (v) One manual adoption step,
  simplified: check the helper composition in `settings/base.py` and the JSON block in
  `templates/base.html`; no witness string; the text tells operators to delete hand-written
  origins and the `analytics.ts` fallback and to move `POSTHOG_HOST` into `posthog_host`. (vi) A, exact origins. (vii) A, server JSON block;
  no removal-safety seam: the removal text says to delete the block before
  `quickscale remove analytics`. (viii) A, split into a queued task after this one. **Site
  state:** both sites set Railway `POSTHOG_HOST=https://eu.i.posthog.com` (bap-web confirmed by the
  user 2026-12-16); adoption moves it into each site's `quickscale.yml`.
  **Slices** (dispatch one at a time):
  (a) **Plan and decide**: a read-only Adaptive-mini cycle that writes a **Plan** block into this
  ticket and stops for the user's decision; no code. Present each option plainly with its
  trade-offs and a recommendation, and settle: (i) who owns the CSP origins: an analytics-owned
  source the generated policy composes (a generic module CSP-source surface in
  `settings/modules.py`), analytics-owned middleware that extends the header, or another owner the
  evidence shows; (ii) one required source for the host, with no default: the environment
  variable, the `quickscale.yml` value, or both with a defined precedence. A live runtime with a
  blank or invalid host fails startup, like the empty key does now (`checks.py`), and the
  `posthog_host` fallback option is retired or redefined; (iii) the assets origin: a
  deterministic rule from the host (cloud `<region>.i.posthog.com` → `<region>-assets.i.posthog.com`;
  self-hosted and reverse proxies serve assets from the host itself) that refuses shapes it cannot
  map, or a second required setting; (iv) the browser side: remove `POSTHOG_DEFAULT_HOST` and
  decide how a missing host surfaces (no silent skip, consistent with the frontend rule in
  `decisions.md`); (v) the adoption path for existing projects: a step in the shipping release
  file (`contract_steps/0.91.0.yml`) that removes hand-written PostHog origins (experto-ai-web
  `settings/base.py:331-340`, bap-web's `POSTHOG_CSP_ORIGINS` in `settings/base.py`), recognises
  both sites' server JSON block and
  `analytics.ts`, and drops the retired option, plus the CLI finalize text; (vi) the documented wildcard against
  exact derived origins (the wildcard covers both clouds but not self-hosting or a proxy); (vii)
  one browser config source, server JSON or build-time `VITE_*`; (viii) whether the remaining SDK conformance
  gaps above stay in this ticket or become their own, within the slice size. A choice the user
  makes is recorded in the ticket with its date.
  (b) **Implement** the decided plan.
  **Files** (starting points) `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`,
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analytics.ts`,
  `quickscale_modules/analytics/module.yml`, `quickscale_modules/analytics/src/quickscale_modules_analytics/{_settings,checks,services}.py`,
  `quickscale_cli/src/quickscale_cli/commands/_finalize.py`, `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`.
  **Acceptance** Changing only the configured host (US, EU or self-hosted) changes the served CSP
  header and the browser config, with no code edit. With analytics live, a blank or unmappable host
  fails startup. No US default remains in the module manifest, runtime, generated frontend or CLI
  output. A disabled analytics module adds no origins. Tests assert the exact origins in the header
  for each host shape and the refusals.
  **Dependencies** none. **Gate** Task tier with the analytics module suite and a
  generated-project lane. why → measured defect on experto-ai-web and bap-web

- [x] **SA629 — Remove analytics' dependency on orgs. Tier 2-full, Track 4.**

## Out of scope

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
| Template eject | **Track 1.** `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift. Before promotion, define the allowed destination and explicit overwrite behavior (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | **Track 1.** [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. DRF stays and theme switching is refused permanently (2026-11-11). Assign the story ID when promoted; scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B). Plan the versioned handoff and choose dual-read or migration for existing lock, journal and record state. Prove mixed-version refusal and rollback, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
| SA587 | **Track 3.** Retired SA511b slice B (user decision 2026-11-27): an automated serial Docker/PostgreSQL restart drill (the per-node E2E namespace itself landed in SA511b slice C), the daemon-clock comparison fix and the replacement-claim narrowing recorded as SA511b leads, and any hardening against a competing apply on one project namespace. The unreviewed starting point is `archive/sa511b-b` (`a8aa1685b`); its open findings were SA511b's former closure criteria (10)–(21). Write the threat model and decide the concurrent-apply actor before dispatch (Tier 2-full). | v0.90 released; earlier if concurrent applies on one namespace become supported |
| SA588 | **Track 4.** SA586 remainder (user decision 2026-11-27), outside SA586's two recorded helper windows: an interrupted FIFO quarantine whose marker is unreadable under an inherited default ACL is recoverable by plain retry or refused before the quarantine is left, with pre-lock inspection read-only; the locked permission recovery restores the original mode of any entry it cannot prove apply-owned, and foreign directory and marker cases keep their permissions (Tier 2-full). Also covers the same-uid replacement windows left after SA586 at the post-check path/name actions in `_generation_stale._marker_matches_at`, `_generation_stale_cleanup._revoke_marker_path`/`_revoke_marker_at`, `_generation_private._unlink_owned`, `_create_private_directory`, `_install_fifo_copy`, and the `.quickscale` merge and empty-target `rmdir` (outside the cooperative lock contract). | —; earlier on a reported unreadable quarantine or a supported host with default ACLs on project directories |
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
| N7 | **Track 2.** `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance with negative cross-tenant writes and catalog parity, downstream parity. |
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
| Railway Infrastructure as Code (SA596 option C, then A) | 1 | SA596 sets Railway service settings through the public API because Config as Code is deprecated (2027-01-01 cutoff). Trigger: Railway's Python IaC (`.railway/railway.py`) leaves beta (option C, preferred: no Node toolchain), or the TypeScript `.railway/railway.ts` reference (option A) documents restart policy, Dockerfile path and builder, or Railway deprecates the API settings. On promotion: generate the IaC file from the project contract, apply it from `quickscale deploy railway` (`railway config apply`), retire the API path, and cut both migrated sites over. |
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA478 | SA445, SA446, SA447 and SA457 are scheduled. SA478 (Out of scope) rides with SA446 or N5 after its dual-read or migration choice. Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Writer authority fencing (arch `recovery-lifecycle-protocol-unowned`, tech `dr-advisory-lock-loss-unfenced`) | 3 | Demoted from the schedule on 2026-11-29 (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`). Promote on a second web replica, a recorded erasure obligation, a restore incident with a live stale writer, or a real recovery that must clear an unresolved attempt. Then: plan the target-bound writer contract from the guarded restore boundary and `dr_engine/_lock.py`; prove on isolated PostgreSQL that a paused or disconnected archive writer cannot commit after authority transfers; extend the contract to forward migration and replay with the same proof; integrate behind one explicitly selected isolated maintenance path. Activation needs a separate D4 risk decision. |
| Shared project recovery record (arch `project-recovery-admission-procedural` remainder; SA507 and SA508 delivered each command's durable record) | 3 | D2 reaffirmed 2026-12-13 (user decision). Revisit only on a recovery incident, as a new user decision. Apply, update and removal keep their own durable records and continuation rules under the shared operation lock. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Generated-project merge updater (arch `upgrade-path-manual-ledger`) | 1 | A third generated project, or more than 20 manual contract steps in one release after SA488. A `copier update`-style three-way merge for user-owned files that could also replace the `website_migration` port tool. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Multi-language support in core and kit | 1 | Decided 2026-12-14: a browser-language suggestion banner, no geolocation or automatic redirect. Trigger: carau-web has one tool working in two languages. On promotion: confirm the proposed ownership and scope, then move `hreflang` alternates, the language switcher, the banner and `<html lang>` here, and settle the `Vary: Accept-Language` and kit-text gaps; adopt in experto-ai-web and bap-web after their 0.90 cutovers. Translating listings and blog posts is a separate, undesigned question. Plan: [shared-design-system.md](../planning/shared-design-system.md#multi-language-plan). |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; the procedure's [port and configuration](project_migration_procedure.md#port-and-configuration) edge cases name the masking surfaces). The `http-api-shape` coverage watch stays. |
| Release artifacts (arch `independently-rebuilt-release-candidates`) | 2 | Every planned slice landed (SA544–SA548, SA577, SA580), but the 0.90.0 TestPyPI upload failed because three projects did not exist there (`5faf619aa` added `make release-tag-check` for it), so the full build-once, TestPyPI-confirmed promotion has not yet run end to end. Close the finding when the v0.91 publication's Phase 7 closeout matches every release file on both indexes; promote to a task if it does not. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the writer authority fencing watch below is promoted and its isolated proofs land. Until then the M5 runbook keeps deployment blocked and escalates. |

- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- A hard-killed pytest worker leaves its per-node Docker resources outside the E2E runner's lane-scope cleanup; a rerun in the same lane scope pre-cleans it, and an operator can remove the exact labelled scope with the runner's --cleanup-scope. (found in SA511b)
- A no-op clear control that reruns the finalizer directly leaves a public retry regression unobserved. (found in SA508)
- The non-merge status readers split the human-readable ` -> ` rename separator; no QuickScale-produced path uses that spelling. (found in SA508)
- An absent module paired with a nested `pyproject.toml` target can lose the pin path; the combination is not established as produced by current compensation. (found in SA508)
- The secret-scanning gate reports a stale `generic-api-key` suppression for `quickscale_cli/tests/commands/test_publication_boundary_regressions.py`; the suppression is already stale on `v91` before this delivery. (found in SA595)
- Moved recovery and journal helpers are still called through their hub modules' re-exports in untouched caller files outside the removal, admission and update-resume paths; route them through their defining modules when those files are next owned. (found in SA631)
- The coverage policy reports `_purge_authority_events.py`, `_purge_authority_files.py` and `_purge_authority_journal.py` below the per-file floor; the same percentages are present on `v91`. (found in QST7)
- The module-seal check reports backups, billing, crm, forms and orgs stale against the `0.90.0` tags; the module trees and split inputs are identical on `v91`. (found in QST7)
- Rerun one migrated-site fixture update against the published 0.91 seals on the canonical remote once the v0.91 publication pushes them; SA573 proves delivery from a locally sealed candidate only. (found in SA573)
- Both migrated sites still owe manual adoption of the `merged-ignore-and-redaction-resolution` and `posthog-frontend-sdk-refresh-2026-12` contract steps; a sealed update records the other 0.91 steps and names these two as outstanding. (found in SA573)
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
- The website-migration tool refuses a project-owned app whose migration depends on another app or that declares no models; the experto `case_studies` app was carried by hand. Design that shape into the tool or keep it a recorded prompt step. (found in SA599)
- The fresh scaffold's generated backend tests absent from the pre-recipient site branch (performance budgets and public caching) are not carried, so the site suite keeps the branch's counts; reconcile them with slice (5)'s retirement work. (found in SA599)
- The generated-Dockerfile security gate still renders a full showcase_react project because `ProjectGenerator` assembles its template context inside `_generate_project`; a single-template render needs that context extracted first. (found in SA605)
- `quickscale_core/tests/test_e2e_full_workflow.py::TestDockerIntegration::test_backend_image_reuse_and_warm_build` can fail when a generated frontend container exits during `quickscale up --no-cache` under concurrent load; it passed alone in 387 s on the same tree. (found in SA611)
- `make check-fast` selects only the local check gates, so a UI-only change selects no gate even though the release-only `ui-snapshots` gate names `quickscale_ui/src/**`; work that needs that gate still runs `make ui-snapshots` or the release tier. (found in SA608)
- The bap-web donor carries the 0.90 package-owned production settings while it still pins quickscale-core 0.89.0, so its production-settings image build (the Dockerfile's `collectstatic` step) fails until the recipient pins the candidate in (a2); keep the donor read-only and do not build or run its production image before the swap. (found in SA396)
- The website-migration iterate run executes its blocking `makemigrations` step with the `.env.example` runtime-role URL, so a host without the declared `quickscale_runtime` role fails password authentication; create the role or export a working `QS_RUNTIME_DB_URL` before the run. (found in SA396)
- The website-migration handoff prompt lists a copy-into-the-existing-repository cutover instead of the procedure's folder swap; follow the procedure's swap and never the generated copy step. (found in SA396)
- The bap-web recipient's bare `poetry run pytest` fails before the suite at `CREATE DATABASE test_bap_web` because the host runtime role lacks CREATEDB; run the queued Phase 4 backend checks through the recipient's `make test-backend`/`QS_TEST_ENV` together with a database-creating test connection (the procedure's local-only setup or a dedicated role with CREATEDB). (found in SA396)
- `quickscale apply` run from a recipient folder whose name differs from the project slug generates a nested `<slug>/` project instead of applying in place; the migration relies on the iterate regeneration, and a desired-state change in the recipient needs the project-folder-name path or a supported in-place route. (found in SA396)
- Hosted CI still duplicates harness suites: `verify.yml` runs `make test-integration-worker-pool` and `make test-ci-local-parallel` in its `test` job, which depends on the separate `check-gate-suites` job. (found in SA609)
- A relative `scripts/test_e2e.sh` invocation fails before sourcing the lane helpers when `CDPATH` contains the repo root, because the script-directory lookup runs `cd` before `pwd`; the lookup predates SA612 and the retained lock path no longer depends on it. (found in SA612)
- When an interrupted overlapped `make ci` stage's leader exits first, the cleanup tracks only the leader, so its descendant test processes can outlive the handler and lose their handoff and stage logs; track each stage's process group (`kill -- -PGID`, `pgrep -g`) and add an after-leader-exit control. Deferred by the 2026-12-08 triage. (found in SA615)
- A paired retry does not record a coverage failure discovered during its replay; the next full stage run records it. (found in SA615)
- An interrupted paired retry restores the pre-retry record; a concurrent writer during the retry is outside its supported actors. (found in SA615)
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
- The orgs throttle-inventory test pins the Forms `submit_public_form` resolver call at
  `services.py:228`, while the scalar-field delivery moved it to line 254; the pin fails
  identically on `v91` until the owning orgs test is updated. (found in SA529)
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
- Plain `quickscale update` does not recheck recorded module-target drift at finalization; exercise a sealed fixture and check recorded module targets before publishing update success if that path is supported. (found in SA570)
- A lock-free `DatabaseCache` lookup can still trigger Django's read-side cleanup of an expired legacy cache row after upgrade and delete a fresh replacement written under that key, costing one cache hit (never withdrawn data); user triage 2026-12-15 accepted this outside SA540's closure criteria. (found in SA540)
- The missing-table cache fallbacks in `list_published_social_links` and `list_published_social_embeds` classify a genuinely missing relation inside the partition-lock transaction without rolling back to a savepoint first, so a public builder called inside an outer `org_scope()` transaction raises `InternalError` on savepoint release instead of returning an empty payload; this predates SA540. (found in SA540)
- The tenant-table registry does not list ClientReportBudget; `test_registry_covers_all_concrete_qs_models` fails identically on `v91`. (found in SA523)
- The shipped contract declaration's header prose still describes package proof by the declared
  pin floor; the version-keyed declaration rewrite should restate it as the effective lockstep
  pin state (declared bounds, resolved lock, installed distributions). (found in SA571)
- The frontend whole-output copy witness reads literal `COPY` text, so a commented-out copy
  line can satisfy adoption while the image still omits the public file; an instruction-aware
  Dockerfile witness would close it. (found in SA617)
- The quality gate's three pre-existing CC>=21 findings (`_build_project_state_snapshot` 24, `_parse_ledger` 22, `ApplyExecutor.checkpoint_step` 21) fail identically on `v91` and are outside SA618's delta. (found in SA618)
- The manual-continuation preview lists a fixed set of pending steps instead of deriving them
  from the stations that apply to the donor (app-less, no-history, carried), so it can show
  inapplicable steps or omit identity write targets; the live run still locks and completeness-
  checks before `migrate`. User triage 2026-12-17 deferred this out of SA618's closure. (found in SA618)

**Additional activation watches.** Promote automated restore fencing only through the writer
authority fencing watch, with successful archive, migration and replay drills and separate
production approval. D5 selects exclusive maintenance. Revisit concurrent retention only if a
concrete operational need arises after SA523–SA524. Keep unattended multi-surface DR retry out of
scope until a supported retry, a new destination or observed partial progress calls for
target-bound receipts. Existing scoped commands still report their actual outcome.

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447,
SA457 and SA478.

**Coverage limits.** Units not `complete`: arch `operability-cost-and-capacity`,
`frontend-interaction-a11y` (sampled); tech III, V, VII, X (sampled); coherence modules
B C D G M O R S(pending) T V, cli D E J K O R T, django-commands J, http E F H I K S T V, ui A M O P
Q R, generated L O R, deployment B, validation M N, release U, adoption R. Continuation run: none
scheduled; the merged-candidate verification covers the changed migration seams; release/U remote approval and provenance remain.
Hosted behavior and both site configurations need same-basis evidence.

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
