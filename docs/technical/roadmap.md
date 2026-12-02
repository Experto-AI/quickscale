# QuickScale Development Roadmap

> Related docs: [v0.91 backlog](roadmap-v91.md) | [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `90fb85ef` (2026-11-20) — deep-architectural-audit v12
> (`arch-audit/v12`, run: complete), deep-technical-audit v9 (`tech-audit/v7`, run: complete),
> deep-coherence-audit v4 (`coherence-audit/v3`, run: partial). The schedule applies the D1 update cutoff.
>
> Open work only. This file is the v0.90 release plan; post-release work is the
> [v0.91 backlog](roadmap-v91.md). Closed work is one line in the CHANGELOG; evidence for each
> finding lives in the audits.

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

These rules, Decisions locked, ownership and resuming a track apply to both this plan and the
[v0.91 backlog](roadmap-v91.md).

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
  append-only step additions to `project_contract.yml` are serialized at merge (rebase on `v90`
  first), not by dependency edges.
- **Remove a copy, never only add a station.** A fix removes a duplicate or moves the fact to its
  owner. A new gate or parity test must retire or derive an existing copy, or name why generation is
  impossible. Ticket-scoped tooling carries an expiry and is deleted with its ticket.
- **Execution model.** Each task goes to an Adaptive-mini session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload, and triages a ticket that stops under
  **Review convergence**.
- **Closeout.** Each task closes at the gate its **Gate** line names, from the `change`/`task` tiers
  in [validation policy](validation_policy.md#validation-tiers); a generator-template change adds a
  generated-project lane, not the release tier. The release gate (`make ci` or `make ci-e2e`, then
  `make release-gate`) runs only in SA448 and SA397, and on a task that touches shared build,
  CI or test infrastructure. A task's tests, docs, operator/user guidance, guard updates, audit
  reconciliation and one CHANGELOG line are part of that task.
  A delivery's closure, leads and board sync go in its own merge commit; do not add standalone
  sync-board commits.
- **Ticket IDs.** Ticket IDs stay allowed only in the two roadmaps, the audits, `docs/planning/`, commit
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
| Migration hazard placement (2026-11-29, user decision) | [M5 intake rehearsal](../planning/beta-site-migration.md#candidate-fixture-rehearsal-v090) | Keep all seven deferred slices after release; no slice moves before migration. Each hazard keeps its recorded avoiding workflow: (1) reconcile experto's desired state and regenerate wiring first, verify the new modules' routes and migrations, and preserve the pending recovery; (2) verify effective Auth routes and rendered metadata on the migrated fixture, keep both sites' direct allauth mounts, and escalate any alias the canonical resolver cannot support; (3) drain traffic and use exclusive maintenance for restore drills, with no live restore without a supported route and proved artifact and target; (4) use apply or update on a clean committed checkout, avoid removal, settle a pending journal or recovery instead of discarding it, and check apply/deploy admission or the recovery record rather than `quickscale status` for a pending apply recovery; (5) inspect effective forms field definitions and reserved names after seeding, adopt `/forms/api/contact/submit/`, and exercise the contact POST; (6) verify adoption witnesses and package proof at the owning seam and record any stale witness; (7) treat any restore as an operator-gated step with a chosen supported route and a proved artifact and target, and do not use the routed command as a fixture shortcut. |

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
at SA448. Required **Before publication** work joins at SA397. **After release** work lives in the
[v0.91 backlog](roadmap-v91.md), targets `v91` and can merge before SA397 only under the early
lane rule.

**Early post-release lane (`v91`).** An After release task with all prerequisites satisfied and no
dependency on SA397 can be delivered before publication. It merges into the `v91` integration
branch, never into `v90`, so the release candidate and SA448's verification stay unchanged. Merge
`v90` into `v91` after every `v90` merge, including SA448/SA395/SA396 fixes, and resolve conflicts
there. After SA397 closes publication and merges the release into `main`, merge `main` into `v91`.

**Two boards.** This file is the v0.90 board, edited on `v90` only; a `v90` → `v91` merge takes
`v90`'s side of it. `roadmap-v91.md` is the post-release board, edited on `v91` only (its copy on
`v90` is the split-time snapshot). A `v91` delivery records its closure, leads and board sync in
`roadmap-v91.md` on `v91`, with no commit on `v90`. Check the backlog with
`--roadmap docs/technical/roadmap-v91.md --upstream docs/technical/roadmap.md` so its edges to
SA397, SA476 and other release tickets resolve. A task with an SA397 prerequisite waits for
publication closeout. Track 1 runs the migration chain from SA448 to SA397; early work resumes
only if that chain cannot start.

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
| SA448 | M5 quality check and fix iteration | 1 | SA596 | Required |
| SA395 | Migrate experto-ai-web | 1 | SA448, SA596 | Required |
| SA396 | Migrate bap-web | 1 | SA395 | Required |
| SA596 | Apply generated Railway service settings through the API | 1 | — | Required |
| SA397 | Release v0.90 | 1 | SA396 | Required |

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
| 1 | SA596 → SA448 → SA395 → SA396 | SA397 | — |
| 2 | — | — | — |
| 3 | — | — | — |
| 4 | — | — | — |

```text
         Before migration                Before publication     After release
Track 1: SA596 → SA448 … SA396 ► SA397 ► —
Track 2: — ► — ► —
Track 3: — ► — ► —
Track 4: — ► — ► —
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA596 | yes: plan reviewed 2026-12-02; deliver in `quickscale-wt-track1` | the live deploy proof is SA448 (c2), operator-gated | when the code, docs, contract and tests are green on the generated-project lane | into `v90` when green; then SA448 reruns its gates, restamps and runs (c2) | — |
| 2 | — | no queued work | — | — | — | — |
| 3 | — | no queued work | early lane: see `roadmap-v91.md` | — | — | — |
| 4 | — | no queued work | early lane: see `roadmap-v91.md` | — | — | — |

SA585 recorded all seven hazard placements, keeping every deferred protection after release.
SA476 recorded the integrated-candidate verification and its findings placement.
Track 2's release-red cleanup has landed on `v90`; SA596 runs first; SA448 then retries Phase 4b on the new deploy path as (c2) before the Phase 5 seal.
Site migrations stay serial.
Tracks 3 and 4 run the early post-release lane from the [v0.91 backlog](roadmap-v91.md).

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `privilege-mode-multi-decider` · Privileged database roles | Only the per-site serving recheck remains, as a watch under Deferred and monitored. |
| `independently-rebuilt-release-candidates` · Release artifacts | SA397's closeout check re-attests the released bytes on the tag. |

The other architecture findings map to post-release tasks in the
[v0.91 backlog](roadmap-v91.md#audit-integration-and-sizing).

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

### Ownership and merge coordination

- Track 1 owns generated templates, runtime launch and vintage contracts, kit internals, migration
  tooling, the runtime credential boundary and milestone/roadmap closeout. Track 2 owns orgs and auth
  module behavior, conventions and release/CI proof. Track 3 owns project operation admission, CLI
  apply and deploy workflow, and DR internals after release. Track 4 owns Forms, CRM, Billing, Blog,
  Social and Notifications module behavior. Track 2 also takes SA490 (gate registry); Track 4 takes
  SA586's deferred remainder SA588.
- Before concurrent dispatch, record concrete repo-relative write paths in the task or its Plan,
  including tests, templates, generated inputs, and shared configuration. Treat unproven overlap
  as discovery work until both owners can establish disjoint scopes or add a dependency.
- Cross-track files follow explicit edges. SA579 consumed the delivered island-output ownership
  inventory and the merged migration verification and promotion work.
- Queue one active delivery per track and serialize shared policy docs, CHANGELOG, audit reports,
  gate files and `project_contract.yml` appends during merge. If a task discovers a shared production
  file or reads a file another task is changing, add a dependency before running them concurrently.
  Run shared checks against the joined revision. See the
  [execution policy](validation_policy.md#candidate-review-and-integration).

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively. When a ticket retires a slice, its commits stay on
an `archive/<id>-<slice>` branch, and only then may the track checkout move to the integration branch. Merge the task's integration branch (`v90`, or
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

- [x] **SA476 — Verify the migration-bound audit fixes and place the findings. Tier 2-full, Track 1.**

#### Migration-bound audit work

- [x] **SA579 — Check both migration shapes at the update boundary. Tier 2-full, Track 1.**

- [x] **SA585 — Settle placement of deferred protections the migration needs. Tier 2-fast, Track 1.**

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA596 — Apply generated Railway service settings through the API. Tier 2-full, Track 1. Plan first.**
  **Scope:** Phase 4b (2026-12-02) found new Railway services cannot use Config as Code: the new
  service's `preDeployCommand` and readiness gate are null, so the runtime role is never created.
  Railway deprecated `railway.json`/`railway.toml`. New services refuse it, and existing services
  stop reading it on 2027-01-01. Decision (2026-12-02, option B): `quickscale deploy railway` sets
  the app service instance's start command, pre-deploy command, readiness path and timeout, and
  restart policy through Railway's public API (`serviceInstanceUpdate`, the call that fixed Phase
  4b). It reads the settings back, refuses to deploy on a mismatch, and only then deploys. The
  values come from the project contract, so QuickScale stays their single source. Stop generating
  `railway.json`. Add an idempotent cutover for an existing service: apply and verify the API
  settings, then clear the service's Config File path, so a migrated site never depends on the
  file. Railway's `.railway/railway.ts` IaC (option A, needs Node) and the Python
  `.railway/railway.py` variant (option C, beta) are a v0.91 watch. **Files**
  `quickscale_core/src/quickscale_core/generator/templates/railway.json.j2` (retired),
  `quickscale_cli/src/quickscale_cli/commands/_deploy_service_config.py`, `quickscale_cli/src/quickscale_cli/utils/_railway_cli.py`,
  `quickscale_cli/src/quickscale_cli/utils/_railway_project.py`, `docs/deployment/railway.md`, `docs/deployment/railway-config-as-code.md`,
  `docs/technical/generated_project_structure.md`, `quickscale_core/src/quickscale_core/data/project_contract.yml`,
  the website-migration planning that names `railway.json`, and their tests.
  **Acceptance:** a fresh project on a new Railway service runs the pre-deploy and `/ready/` gate with
  no manual settings (proved live by SA448 (c2)); rerunning the deploy changes no settings; the cutover on a service that has a
  Config File path leaves it cleared with the same settings live; the generated-project lane and
  contract checks pass. **Dependencies:** — (split out of SA448 slice (c)). **Gate:** task tier plus the generated-project
  lane; the maintainer runs the live Railway deploy. why → SA448 Phase 4b; Railway's 2027-01-01
  Config as Code cutoff.
  **Plan (2026-12-02).** Threat model: interruption at any step then a re-run; `deploy railway` holds the QuickScale lock and is the sole operator, so a concurrent Railway relink or second actor is out of scope. It strips inherited `RAILWAY_PROJECT_ID`, `RAILWAY_ENVIRONMENT_ID` and `RAILWAY_SERVICE_ID` from every Railway child, opens with an independent read of the checkout's unpinned link, then the settings step and upload are bound to the verified project/environment/service IDs (one link proof at the start; the held lock covers the rest of the run, so no per-write re-proof); it refuses when the provider's write would span another non-fork environment (the mutation's `environmentId` only confines a fork), applies the contract's values through `railway api`, reads them back, refuses a mismatch, then clears a non-null `railwayConfigFile`, rereads the same instance, and refuses unless both the settings match and the path is clear; a matching service is a no-op only when the path is already clear. The upload passes the verified IDs to `railway up`.
  **Values (all eight of the retired template, decided).** Applied and read back: `startCommand` `./start.sh`, `preDeployCommand` `["./predeploy.sh"]` (the schema type is `[String!]`), `healthcheckPath` `/ready/`, `healthcheckTimeout` 100, `restartPolicyType` `ON_FAILURE`, `restartPolicyMaxRetries` 10. Not set: `builder` and `dockerfilePath` (Railway detects the root `Dockerfile`; the delivery confirms the readback shows the Dockerfile builder and records it). `healthcheckType` exists in the schema: read it back and confirm it is the HTTP path check, or set it if the readback shows otherwise. Keep `Dockerfile.j2`'s `CMD ["./start.sh"]` (prose-only edits there).
  Any root `railway.json` or `railway.toml` in the uploaded tree refuses before any cutover write or upload (the file would override the stored settings); the site migrations remove it. The Apply `.railway` auto-deploy path is out of scope (CLI 5.x keeps links in its config and creates no `.railway` marker); queue its live-link/recovery alignment as a follow-up task.
  **Files:** `project_contract.yml` (+ typed `railway:` values), `manifest/{schema,loader_sections}.py`, `templates/railway.json.j2` (delete), new `utils/_railway_api.py`, `utils/_railway_project.py`, `utils/_railway_cli.py`,
  `commands/{_deploy_steps,_deploy_service_config,deployment_commands}.py`, `README.md.j2`, `OPERATIONS.md.j2`, `start.sh.j2`, `predeploy.sh.j2`, `Dockerfile.j2`, `docs/deployment/railway*.md`, `generated_project_structure.md`, `publish_procedure.md`,
  `website_migration/{constants,planning}.py`, `docs/planning/beta-site-migration.md` (file table), `docs/index.md`, `docs/technical/decisions.md`, `CHANGELOG.md`, and their tests.
  **Steps:** (1) typed contract block + loader validation; (2) `railway api` wrapper (project via the unpinned `railway status --json`, linked env via `railway environment list --json`, app service id via `service list --json`) with per-child environment support and mocked-`subprocess` tests;
  (3) (its own commit: a pre-existing bug) fix `_railway_cli.check_railway_cli_version` for the actual `railway X.Y.Z` output, raise the minimum to 5.77.1 (the release verified here to ship `railway api`), recheck after install/upgrade, and refuse an unverified/unsupported CLI before setup;
  (4) the settings step runs after the single opening link proof, uses `--skip-deploys` on every app-variable write before the final readback (including the DB-reference write; the Postgres service creation is not an app deployment), then apply → readback → refusal → clear → reread → refusal before `railway up` with the verified IDs;
  (5) delete the template and update the exact-manifest fixture and emitted prose; (6) update docs, website-migration detection and its rendered handoff (retain the readiness/media check, point to `deploy railway`), the playbook Step 10/checklist (merge cannot trigger the first migrated deployment before the gated `deploy railway`), the surviving SA395/SA396 acceptance and M5 handoff (record the non-null path with the verified IDs before authorizing the clear, then the same-instance after reading), the new `sa596-*` manual contract step (retire `sa321`) and the CHANGELOG.
  **Contract step:** the deleted user-owned `railway.json` forces a new `manual` step; its check targets the surviving `predeploy.sh` command the API pre-deploy setting names, and its adoption prose says to delete the project's root `railway.json` (and any `railway.toml`) and then run `deploy railway`, and the legacy-file refusal names the same fix;
  the remote settings are verified by the deploy's readback, not by the file check.
  **Retiring `sa321`.** The contract has no step-retirement mechanism (only module `retired_options` exist). Remove `sa321` from `project_contract.yml` and prove, with a test, that a project that recorded `sa321` shows no drift and no refusal for the absent id. If the status/apply code does treat it as drift, keep `sa321` with its `content_check` marked `optional` under a new id instead, and record the choice in `decisions.md`. Rollout: the new `sa596-*` id makes `deploy railway` refuse in existing projects until `quickscale update` (or the adoption confirmation) records it; the refusal text and the CHANGELOG bullet say so.
  **Tests:** core manifest/generator and the focused `TestGeneratedProjectRuntimeSmoke::test_generated_project_boots_through_start_sh_and_serves_healthcheck`; CLI railway/deploy/admission/facade (including the CLI-version, environment-scope, inherited-selector A-local/B-inherited, fresh Postgres provisioning, non-deploying DB-reference write, all-eight-values readback, legacy-file refusal message, recorded-`sa321` no-drift, stale-path no-op, failed-clear and interrupted-clear-before-final-readback cases);
  website-migration (including the rendered handoff); `roadmap_tool check`; `check-project-contract-vintage`; generated-project lane (`check-generated-deploy-posture`, `check-generated-project-automation`, `check-generated-workflow-lint`).
  **Stop conditions:** mocked `railway api` proves the opening link proof and inherited-selector stripping, the non-deploying app-variable writes (including fresh Postgres provisioning), apply/readback/refusal/clear/reread/no-op/failed-clear paths, the environment-scope and changed-link refusals, the legacy-file refusal and the CLI-version enforcement; the lane and vintage check are green;
  no live mutation here — the fresh proof stays in SA448 (c2), and the live Config File cutover is operator-gated in SA395/SA396, whose surviving acceptance and the M5 handoff require the same-instance non-null-before/cleared-after record; the Apply `.railway` alignment is the queued follow-up.

- [ ] **SA448 — Run the general quality check and fix iteration on the migration candidate. Tier 2-full, Track 1.**
  **Scope:** prepare publish
  Phases 1–5 in their documented order. The session runs Phases 1–4a; the Phase 4b Railway
  deploy and Phase 5 seal push are operator-gated. On the stamped candidate run `make ci-e2e`, then
  `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on the same bytes. Generate a project from the candidate with every module and walk its public and logged-in
  pages JS-off and JS-on. Drill in-place, cross-database and source-lost restores; the source-lost
  success drill uses a fresh no-data target with a prepared app catalog, and a genuinely schema-empty
  target is exercised as a safe refusal (the 2026-11-30 user decision). Fix migration blockers in QuickScale with their tests and rerun until both the gates and the base project pass (a fix past Tier 2 splits into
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
  **Slices.** Run in order; each runs as a normal task. On a failure in any slice, fix under SA448 with
  tests (a fix past Tier 2 splits into its own ticket first), rerun `make ci-e2e` and
  `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1`, restamp `0.90.0`, merge into `v90`, then
  follow the publish [re-entry loop](publish_procedure.md#re-entry-loop-for-phase-4a4b-defects)
  and retry the failed slice. The same defect surviving two passes stops for triage.
  - [x] (a) Local closeout (2026-12-02): `0.90.0` restamped to `f8a332724`, merged into `v90` as
    `429afe187`; serial `make ci-e2e` and `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1`
    passed on those bytes. Leads (1) and (2) stay under Deferred and monitored.
  - [x] (b) Phase 3 published all twelve split branches from rejoin HEAD `feeeb6212`
    (2026-12-02), re-pointed the local `0.90.0` tag, and `make publish-module-status`
    reports every branch up to date; Phase 4a reran against them with
    `--split-refs-from-branches` and passed. Assistant-run; each push human-approved.
  - [x] (c) Phase 4b deployed `m5bapp` from the Phase 4a project (2026-12-02). The new service's
    Config-as-Code deploy settings were null, so the pre-deploy role was missing; after applying
    them via the Railway API the fresh deployment ran the pre-deploy (role, migrations, cache
    table), served `/healthcheck/` and `/ready/` 200 and passed the route walk. The automated gap
    is SA596 (API settings, decided 2026-12-02); the project deletion was requested (scheduled).
  - [ ] (c2) Retry Phase 4b on the new path after SA596 lands, with its gates rerun and `0.90.0`
    restamped: deploy a fresh Phase 4a project to a new Railway service with `quickscale deploy railway`
    alone, with no manual service settings. Record the API settings read back, the pre-deploy log, `/healthcheck/` and `/ready/`, and
    the route walk. A failure is fixed in SA596's code with its test and redeployed until green;
    the project is deleted after the record. Operator-gated deploy.
  - [ ] (d) Phase 5 seal: `make seal-modules`, `make seal-status`, override-free
    `quickscale apply`. Operator-only per the publish procedure's automation boundary.
  - [ ] (e) Live cross-database rehearsal. The human approves each restore and its target.
  - [ ] (f) Record the stamped revision and sealed module refs, and hand off to SA395.
  **Dependencies:** SA596 (split out of slice (c); gates (c2) onward). **Sizing:** fixes past Tier 2 split out. **Gate:** release tier.
  why → M5 entry gate on the integrated migration candidate

- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full, Track 1.**
  **Scope:** step 15, smallest site first. Apply the confirmed D10 site policy and the generated ownership inventory in the [M5 intake rehearsal](../planning/beta-site-migration.md#candidate-fixture-rehearsal-v090). (a) port pages, logged-in screens and tokens to Tailwind 4
  locally using the [M5 candidate handoff](../planning/beta-site-migration.md#m5-candidate-and-operator-handoff).
  Prove the environment cutover and run the site's tests against the exact candidate pins and
  seal refs. Remove the site's `railway.json`. (b) the maintainer
  executes the gated deploy after rehearsing code and data rollback, using the SA596 API settings
  and cutover in `quickscale deploy railway` so the service no longer reads Config as Code; record
  the verified settings and the cleared Config File path. This must land before 2027-01-01. **Files:** the site port,
  handoff record, and any QuickScale fixes with their tests. **Acceptance:** local checks are green
  and the maintainer records served pages, login, the tested revert result and the verified Railway settings for the candidate. **Dependencies:** SA448, SA596; (b) after (a).
  **Sizing:** the deploy is its own slice. **Gate:** the site's own checks; any QuickScale fix
  reruns the SA448 gates. why → design-system step 15

- [ ] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. Apply the confirmed D10 site policy and the generated ownership inventory in the [M5 intake rehearsal](../planning/beta-site-migration.md#candidate-fixture-rehearsal-v090). (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. Drop the static `/properties/` sitemap
  entry in this local slice and remove the site's `railway.json`. (b) the maintainer records the
  gated deploy and tested revert, deploying with the SA596 API settings and cutover as in SA395
  before 2027-01-01.
  (c) the maintainer approves exact identifiers for the 12 demo listings, reviews the cascade
  effects, proves recovery from the named artifact on a disposable target, and deletes the
  approved records. **Files:** the site port, handoff record, and any QuickScale fix with its
  tests. **Acceptance:** local proof as in SA395, including the sitemap and the verified Railway settings. The maintainer's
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
  its task-tier checks. Carry this file's open pending leads into the backlog's Deferred and
  monitored list, then replace `roadmap.md` on `v91` with `roadmap-v91.md`, renamed, so the
  backlog becomes the next release plan. Tag push, any reseal push, and package upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the actual tag candidate
  passes installed and generated behavior, the normal promotion verifies TestPyPI, and the Phase 7
  live closeout matches every expected release file on both indexes (PyPI alone only on the
  documented production-only route).
  **Dependencies:** SA396. **Sizing:** release mechanics only. **Gate:** release tier.
  **Audit** `independently-rebuilt-release-candidates`. why → finish-line goal 2

### Track 2 — Module service, model behavior and convention gates

#### Migration-bound audit work

- [x] **QST13 — Green the release tier on the migration candidate. Tier 2-full, Track 2.**

- [x] **SA590 — Resolve the split-facade import gate's 35 breaches. Tier 2-full, Track 2.**

- [x] **SA591 — Green the module-conventions gate's template and command violations. Tier 2-full, Track 2.**

- [x] **SA592 — Green the quality gate's 20 fail-column findings. Tier 2-full, Track 2.**

- [x] **SA593 — Raise the per-file coverage floor on the 15 under-covered files. Tier 2-full, Track 2.**

- [x] **SA594 — Name the Tailwind 4 adoption step on a pre-Tailwind-4 donor. Tier 2-full, Track 2.**

### Track 3 — Lifecycle, DR and CLI contracts

#### Migration-bound audit work

- [x] **SA511b — Verify Docker retry and separate startup from migrations (SA511(b)). Tier 2-full, Track 3.**

- [x] **SA512 — Use the applied module set when embedding is skipped. Tier 2-full, Track 3.**

- [x] **SA513 — Preserve provenance and keep recovery files out of commits. Tier 2-full, Track 3.**

## Out of scope for this release

<a id="out-of-scope"></a>
<a id="deferred-property-portal"></a>

Deferred scope (the property portal, the module-name remainders, SA587, SA588 and the naming
migration slices N2–N15) is listed in the [v0.91 backlog](roadmap-v91.md#out-of-scope).

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

Post-release watches are in the [v0.91 backlog](roadmap-v91.md#deferred-and-monitored).

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Delivered on `v91` only (tech/coherence `extension-example-registration-idempotence`, coherence `generated-lockstep-floor-release-patch`, `release-wheel-dependency-rewrite-parity`, `starter-rendering-guides-current`, tech `e2e-wheel-transitive-input-trigger-gap`, `global-install-activation-loses-previous`, `secret-scan-acquisition-temp-leak`, `plan-custom-config-next-command`, coherence `forms-admin-anonymous-status-documentation`, `module-json-action-input-policy`, `cli-development-child-exit-contract`, `cli-container-failure-diagnostics`) | 1 | SA550, SA549, SA548, SA560, SA562, SA563, SA561, SA556, SA566, SA558, SA589 and SA586 landed on `v91`; the `v90` code and audit entries stay open until the release branches join. No `v90` dispatch or backport. Copied extension receivers require owner adoption. |
| Privilege-mode serving boundary residual (arch `privilege-mode-multi-decider`) | 1 | SA485 removes the inherited superuser URLs from the serving process and moves role provisioning to predeploy; recheck each migrated site's image and environment so no superuser URL remains in a serving-visible file or on the serving service, and keep maintenance work in a separate operator job. Promote to a task if a site cannot. |
| SA339 production activation and database-loss recovery (arch `purge-history-shares-database-fate`) | 3 | First real upload or erasure, an established erasure obligation, or a MIG move by restore. Confirm retention authority, media identity, backup cadence, post-purge captures and the tested recovery procedure. D10 accepts the available recovery point for both sites and confirms verified organization-purge replay. |
| Production local media (arch `production-local-media-flag`) | 1 | D10 confirms both sites serve public assets only. Revisit the local-media exception when a site plans uploads that change its deployment assumptions. A private upload triggers the signed-link or separate-storage decision before it ships. |
| Saved-report restore source (arch `restore-source-evidence-unbound`) | 3 | A replacement restore from a saved report/archive pair that was not exported together from one catalog capture. M5 drills use catalog-backed artifacts or a pair exported together. On promotion: pass the report fingerprint through both adapters to the archive materializer and refuse a mismatch before target effects (option 1, Tier 2-full). |
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; see the [M5 intake rehearsal](../planning/beta-site-migration.md#candidate-fixture-rehearsal-v090) and the [merged-candidate verification](../planning/beta-site-migration.md#merged-candidate-verification-sa476)). The `http-api-shape` coverage watch stays. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the writer authority fencing watch in the v0.91 backlog is promoted and its isolated proofs land. Until then the M5 runbook keeps deployment blocked and escalates. |

- `quickscale status` reports a project with a pending apply recovery as clean applied state; `quickscale apply` and `quickscale deploy railway` are the detecting boundaries. (found in SA579)
- The backups adapter reads its retained-report catalog before the engine's empty-target preflight, so a genuinely schema-empty replacement target fails closed; successful schema-empty support is a Track 3 follow-up deferred to the v91 owner. (found in SA448)
- The hashed media owner is not bound to the exact backend image reference through Apply's census handoff and dispatch; the child recomputes the owner and can differ after `QS_RESOURCE_PREFIX` injection. A CLI package fix, so D1 places it after release; deferred to v91 by the 2026-11-30 triage. (found in SA448)
- The media-volume adoption guidance does not prove the recreation selects the inspected physical volume before removal; the step tells the operator to use the inspected volume and forbids `down -v`. Once released, a prose-only edit to that step carries the reviewed marker (Contract step identity); deferred to v91 by the 2026-11-30 triage. (found in SA448)

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 in the [v0.91 backlog](roadmap-v91.md#out-of-scope).

**Coverage limits.** Units not `complete`: arch `operability-cost-and-capacity`,
`frontend-interaction-a11y` (sampled); tech III, V, VII, X (sampled); coherence modules
B C D G M O R S(pending) T V, cli D E J K O R T, django-commands J, http E F H I K S T V, ui A M O P
Q R, generated L O R, deployment B, validation M N, release U, adoption R. Continuation run: none
scheduled; the merged-candidate record covers the changed migration seams; release/U remote approval and provenance remain.
Hosted behavior and both site configurations need same-basis evidence.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)
- [v0.91 backlog](roadmap-v91.md), [Ticket-ID exceptions](../planning/ticket-id-exceptions.md)

Changes to this schedule must pass
`poetry run python scripts/roadmap_tool.py check` and
`poetry run python scripts/roadmap_tool.py sync --check`; audit links are checked with
`poetry run python scripts/roadmap_tool.py check-audits --upstream docs/technical/roadmap-v91.md`;
the controls run as `poetry run pytest scripts/test_roadmap_tool.py -q -o addopts= --no-cov`.
Roadmap tool: `ready [--json]` reports track readiness; a track is in progress while its worktree has
uncommitted changes or commits the base branch lacks, or its state row records progress;
`check-audits` checks audit and roadmap finding links; `sync` writes the board.
