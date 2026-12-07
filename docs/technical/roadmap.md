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

The schedule reflects the confirmed audit decisions. Required **Before migration** and **Before
publication** work join at SA397. **After release** work lives in the
[v0.91 backlog](roadmap-v91.md), targets `v91` and can merge before SA397 only under the early
lane rule.

**Early post-release lane (`v91`).** An After release task with all prerequisites satisfied and no
dependency on SA397 can be delivered before publication. It merges into the `v91` integration
branch, never into `v90`, so the release candidate and SA448's verification stay unchanged. Merge
`v90` into `v91` after every `v90` merge, including SA395/SA396 fixes, and resolve conflicts
there. After SA397 closes publication and merges the release into `main`, merge `main` into `v91`.

**Two boards.** This file is the v0.90 board, edited on `v90` only; a `v90` → `v91` merge takes
`v90`'s side of it. `roadmap-v91.md` is the post-release board, edited on `v91` only (its copy on
`v90` is the split-time snapshot). A `v91` delivery records its closure, leads and board sync in
`roadmap-v91.md` on `v91`, with no commit on `v90`. Check the backlog with
`--roadmap docs/technical/roadmap-v91.md --upstream docs/technical/roadmap.md` so its edges to
SA397 and other release tickets resolve. A task with an SA397 prerequisite waits for
publication closeout. Track 1 runs the migration chain to SA397; early work resumes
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
| SA395 | Migrate experto-ai-web | 1 | — | Required |
| SA396 | Migrate bap-web | 1 | — | Required |
| SA397 | Release v0.90 | 1 | SA395, SA396 | Required |
| SA605 | Cache the verified Trivy download | 2 | — | Optional |
| SA609 | Stop `make ci` re-running its own harness suite serially | 2 | — | Optional |
| SA611 | Compare module seal trees without a subtree split | 3 | — | Optional |
| SA610 | Split the two unit test files that `loadfile` pins | 4 | — | Optional |
| SA612 | Split the pinned CLI E2E development-workflow class | 4 | — | Optional |
| SA608 | Add a change-aware `make check-fast` | 3 | — | Optional |
| SA613 | Overlap the `test-cov` phases | 2 | — | Optional |
| SA614 | Run the orgs integration suite on several workers | 4 | — | Optional |
| SA615 | Run the coverage and integration stages of `make ci` at once | 2 | SA613, SA614 | Optional |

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
| 1 | SA395 → SA396 | SA397 | — |
| 2 | SA605 → SA609 → SA613 → SA615 | — | — |
| 3 | SA611 → SA608 | — | — |
| 4 | SA610 → SA612 → SA614 | — | — |

```text
         Before migration                Before publication     After release
Track 1: SA395 → SA396 ► SA397 ► —
Track 2: SA605 → SA609 … SA615 ► — ► —
Track 3: SA611 → SA608 ► — ► —
Track 4: SA610 → SA612 … SA614 ► — ► —
Next ready work: SA395 (Track 1), SA605 (Track 2), SA610 (Track 4)
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA395 | yes: no open dependency | yes: SA395 (b) | when the maintainer records served pages, login, the contact POST, the tested revert result and the verified Railway settings for the candidate in its `CUTOVER.md` | after the deploy evidence closes the ticket, serialized queue | — |
| 2 | SA605 | yes: no open dependency | yes: SA605 | when a warm run skips every scanner download, a corrupted cached archive is refused and replaced, and the negative probes still fail closed | after a clean review of SA605, serialized queue | — |
| 3 | SA611 | in progress in `quickscale-wt-track3` (dirty tree) | yes: SA611 | when `make release-check-module-seals` takes under 10 s with unchanged exit codes and stale messages | after a clean review of SA611, serialized queue | — |
| 4 | SA610 | yes: no open dependency | yes: SA610 | when the split keeps 9918 passed and 27 skipped and no file sums above about 70 s | after a clean review of SA610, serialized queue | — |

Track 1's next item is SA395 (b), the maintainer-gated experto-ai-web deploy retry; SA396 follows it.

Track 2's next dispatch is SA605, the scanner download cache (Tier 2-fast), moved to the head because the per-run downloads failed three of four full `make ci` runs on 2026-12-07. Each Track 2 slice is self-contained: hand it to a fresh session with only its ticket. SA607 closed 2026-12-07: `make test-unit` runs its core, CLI and UI sections as concurrent worker pools through `scripts/run_unit_sections.sh`, with a per-section `COVERAGE_FILE`, `htmlcov_<section>/` reports, ordered log replay and the worker budget split across the sections; the measured unit lane fell from 414 s to 241 s, and focused or `PYTEST_XDIST_WORKERS=0` runs stay sequential. The slower lanes were measured on 2026-12-07 (24 cores, load under 7, 11–16 GB available): `make ci` stage by stage is about 13 minutes (harness prerequisite 55 s, static 203 s, coverage 382 s, integration 158 s) and its e2e stage another 24 minutes (1450 s), bound by one CLI E2E class that `--dist loadscope` pins to a single worker, while `make release-gate` spends 608 s of serial subtree splits on the seal check alone. A green end-to-end `make ci-e2e` took 1864 s (31 minutes, load 0.9 at start and 5.0 at the end): static 125 s, coverage 356 s, integration 144 s (orgs 141 s), e2e 1223 s (CLI lane 1221 s, Core 496 s), bypass-RLS 15 s. SA609–SA615 hold the measured fixes, cheap ones first; the full baseline and the re-measure procedure for after them are in [validation-lanes-baseline.md](../others/validation-lanes-baseline.md). `make quality` takes 28 s (complexity 11.3 s, duplication 10.7 s, dead code 2.6 s, large files 0.9 s) and already runs inside the static fan-out, so its analyzers get no ticket. SA604 closed 2026-12-07: `make check` starts every registry gate in the background through `scripts/run_check_gates.sh` while lint, typecheck and the unit lane run, replays the gate logs in registry order and reports every failing gate; `CHECK_PARALLEL=0` keeps the serial run. Its wall time fell from 788 s to 468 s, and the unit lane (core 176 s then cli 238 s, under load) is now the critical path, with the gate lane (scripts suite 119 s) finishing well before it. SA603 closed 2026-12-07: `make check` is green on `v90` again (the rule 37 deploy-preflight exception, the fresh-first Makefile identity rewrite, filelock 4.3.3 for the dependency scan) and its serial run fell from 21.3 to 13.1 minutes, because the quality gate's module discovery no longer walks `.git` and `.venv` four times per run (the scripts suite fell from 528 s to about 15 s for that file). Baseline per step after SA603: test-unit 414 s, check-dependency-vulnerabilities 96 s, check-project-contract-vintage, check-core-compat, check-module-conventions and check-security-negative-probes about 35 s each, check-secret-scanning 26 s, every other step under 15 s.

Site migrations stay serial.
Since 2026-12-07 Tracks 3 and 4 take Track 2's queued CI and test-speed tickets on `v90` (Track 3: SA611 → SA608, the seal check and `make check-fast`; Track 4: SA610 → SA612 → SA614, the test splits and the orgs workers), so their early post-release lane from the [v0.91 backlog](roadmap-v91.md) is paused; Track 4's SA530 WIP checkpoint is kept on `archive/sa530-wip-checkpoint`. SA615 waits for SA614 because both change `scripts/test_integration.sh`. SA606 was folded into SA608 as its part (a). Shared files (`Makefile`, `CHANGELOG.md`, `validation_policy.md`) merge through the serialized queue; timing acceptance runs record the load, since three lanes may run suites at once.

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
- Cross-track files follow explicit edges.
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

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full, Track 1.**
  **Scope:** step 15, the prompt-driven port of experto-ai-web (it predates the `>=0.88.0` source
  window). (a1) the applied state and (a2) the local port on `migrate/v0.90.0` are delivered.
  **Threat model:** interruption then a
  re-run of any fixture phase; actors are `make test-e2e`, the four scoped targets, the hosted CI
  e2e job and a direct Playwright run that passes the config guard; out of scope is a shell-exported
  `QS_DB_HOST_PORT` that differs from `.env` (deferred).
  (b) the maintainer
  pushes `migrate/v0.90.0` from the swapped `~/code/experto-ai-web` checkout (the pre-swap folder `~/code/experto-ai-web-pre-v0.90` is the code rollback point), opens and merges
  its pull request with auto-deploy off, and
  executes the gated deploy after rehearsing code and data rollback, using the contract's
  API-applied settings and cutover in `quickscale deploy railway` so the service no longer reads Config as Code;
  when the deploy prompts for a Config File clear, record the printed pre-clear path with the
  verified project/environment/service IDs before authorizing it, then the final readback
  (same-instance settings and the Config File value, including `None` when no path existed).
  **Status 2026-12-07:** the first Railway deploy to the develop service crash-looped on an empty
  `POSTHOG_API_KEY`; the fix (deploy refuses up front, the generated `predeploy.sh` runs a serving
  preflight) is on `v90`. `origin/develop` (`645c34e`) holds the migrated branch with that adoption
  (contract 188/188, `make check` green); local `develop` adds the `.dockerignore` and
  `make prod-local` adoptions (`06a1790`, `54e68c3`, `e140fff`), not pushed. Before retrying, the
  maintainer pushes `develop` and sets every credential the refusal names on the service, plus S3
  storage or `QS_ALLOW_LOCAL_MEDIA=1`, since production settings refuse container-local media.
  **Candidate and deploy evidence:** the site's a1/a2 baseline is the stamped `0.90.0` =
  `ed98fbd28` and the twelve `splits/<module>-module/0.90.0` seals; its checks compared the
  installed wheel hashes and each embedded module commit with the hashes and seal commits in
  SA397's candidate identity. The deploy retry adds the post-stamp serving-preflight fix
  (`abf9556a7`, which ships `quickscale_core.runtime.preflight`) through a core wheel rebuilt from
  `v90`; the retry also runs `quickscale deploy railway` from the fixed CLI (`abf9556a7`, or the
  restamped CLI) and records its version and hash, because that CLI carries the pre-upload
  vendor-credential refusal. The rebuilt core wheel is not the stamped core digest, so record its
  SHA-256 with the site evidence and verify the embedded module commits against the seals. Without
  the fixed CLI, no pre-upload refusal runs and the gap surfaces only in the pre-deploy; without
  the rebuilt core and adopted launcher, that pre-deploy cannot perform the serving preflight.
  The `c34c186a7` API-settings deployment and the `ed98fbd28` sealed override-free apply and live
  same-server cross-database rehearsal passed; their logs are host-local and the record text is in
  git history. Re-verify the installed wheel hashes and embedded module commits before starting traffic. The remaining deploy evidence is (b); pin the restamped wheel set once SA397 restamps and re-prove the affected checks.
  This must land before 2027-01-01. **Files:** the site checkout, its `CUTOVER.md` and any
  QuickScale fix with its tests. **Acceptance:** (b) the maintainer records served pages, login,
  the contact POST, the tested revert result and the verified Railway settings for the candidate
  in its `CUTOVER.md`. **Dependencies:** none. Every deploy
  retry is rehearsed locally with `make prod-local` first. **Sizing:** the deploy (b) is the
  remaining slice. **Gate:** the site's own checks; any
  QuickScale fix reruns the SA448 gates. why → design-system step 15

- [ ] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. bap-web is at 0.89.0, inside the supported source window, so the route is the
  **migration tool** (`make website-migrate-iterate`, which generates the recipient), not the prompt-driven port. Apply the confirmed
  D10 site policy and the generated ownership rules in [generated_file_ownership.md](generated_file_ownership.md#rules).
  The recipient builds from the candidate identity recorded in SA397 and its wheel hashes and
  seals; the post-stamp serving-preflight fix (`abf9556a7`) enters through a core wheel rebuilt
  from `v90` and the fixed CLI, or through the restamped wheel set and CLI once SA397 restamps.
  (a1) confirm the donor revision first: production runs
  `86ba951b`, and local `main` `2735f0ac` adds notifications module changes. The tool refuses the
  donor until its preflight passes, so adopt these steps in the donor: the Tailwind 4
  design layer (port search, gallery, contact questionnaire and logged-in screens), package-owned
  settings reads, and the four retired environment names in `settings/production.py` and
  `predeploy.sh`. (a1) closes when the tool's preflight accepts the donor and the donor's own
  checks pass; merge it then. (a2) run the tool into a fresh recipient `~/code/bap-web-v0.90` (the donor
  `~/code/bap-web` stays read-only), replacing
  the local 0.89.0 wheel and the seven develop path dependencies with the candidate pins and seal refs.
  `properties` stays project-owned on the kit partials, with `client_extensions/` and the
  forms/admin/social/shell/error overrides preserved, and `forms_seed_presets` re-expressed where
  the recipient launcher no longer carries it. **No SPA** (design-system step 15, as
  experto-ai-web's migration did): every public and logged-in page (home, properties with search and
  gallery, property detail, about, contact questionnaire, privacy, social pages, dashboard,
  profile, settings, orgs and the module pages) becomes a Django template on the kit partials
  under the one `base.html` header and footer, with Alpine or islands for interaction; the React
  Router shell, the SPA catch-all in `bap_web/urls.py` and the SPA page tests retire, the tests
  moving to Django view tests and Playwright checks. This is a planned slice of its own inside
  (a2), with its Plan block written before the code. Drop the static `/properties/` sitemap
  entry in this local slice and remove the site's `railway.json`. Once the pages are in their final shape, run the procedure's Phase 4 browser parity check
  against the live site with the site's existing harness (`frontend/e2e/parity/`), updated to
  experto-ai-web's reviewed parity shape, as an agent step; the maintainer only decides the differences it hands
  back. Keep the site's other existing
  browser checks (`frontend/e2e`) as they are: a disposable-database browser fixture like
  experto's is not part of this ticket; if the local proof needs one, copy the SA395 (a2) shape
  as its own slice. **Threat model:** interruption at any step; a rerun starts from a fresh
  recipient only after the publication check proves no rename occurred, and a published recipient
  is preserved and finished by hand; actors are the slice's own
  commands, the site's make targets and hosted CI; the maintainer's live actions in (b) and (c)
  follow their runbooks; out of scope are concurrent local runs and caller shells that override
  `.env`. (a3) after the maintainer approves the local proof, the agent does the procedure's
  [swap](project_migration_procedure.md#swap--after-phase-4): `~/code/bap-web` becomes the
  backup `~/code/bap-web-pre-v0.90`, the recipient becomes `~/code/bap-web` on
  `migrate/v0.90.0` with the donor's `main` (which holds the merged a1 adoption) fetched from the
  backup and merged (`-s ours --allow-unrelated-histories`), checks rerun, `quickscale status`
  shows no drift and a confirmed `quickscale update` passes its checks with a clean tree. (b) the
  maintainer pushes the migration branch from the swapped checkout and records the
  gated deploy, served pages and login, and the tested revert in its `CUTOVER.md`, deploying with
  the API-applied settings and cutover as in SA395 before 2027-01-01.
  (c) the maintainer approves exact identifiers for the 12 demo listings, reviews the cascade
  effects, proves recovery from the named artifact on a disposable target, deletes the approved
  records, and verifies on the live sitemap that their URLs are absent, recording the result in
  its `CUTOVER.md`. **Files:** the site port, handoff record, and any QuickScale fix with its
  tests. **Acceptance:** local proof as in SA395 (with the managed drift and module migration identities
  checked before updating in place of the recovery reconciliation), including the sitemap, the
  effective form definitions and reserved names after `forms_seed_presets`, the Analytics
  exclusions, the nested-allauth Auth routes, the project apps and overrides, every page served
  as a Django template with its content in the HTML under one header and footer, and the
  verified Railway settings, with the served sitemap checked after (c) against the removed demo
  listing URLs;
  the handoff records the deploy's printed pre-clear path and verified IDs when a clear is
  prompted, and the final readback (same-instance settings and the Config File value, including
  `None` when no path existed). The maintainer's
  handoff attests the 12 reviewed records are absent and the unrelated listing set is preserved.
  The [external verification decision](decisions.md#beta-site-external-verification-scope)
  assigns live actions and evidence to the maintainer.
  Follow the [project migration procedure](project_migration_procedure.md) and apply every item
  of its experto-ai-web lessons checklist; the ticket marks each item applied or not
  applicable, and any new lesson goes into the procedure.
  **Dependencies:** each slice after the previous. **Sizing:** donor adoption (a1), the
  tool run, page move and local proof (a2), the swap (a3), the deploy (b) and the deletion (c) are separate slices; each
  merges when it reviews clean, and each review covers only its own slice's delta.
  **Gate:** as SA395. why → design-system step 15

- [ ] **SA397 — Release v0.90. Tier 2-full, Track 1.**
  **Scope:** consume the final site evidence and the SA547/SA577 publication proof. Follow
  [publish Phases 6–7](publish_procedure.md#phase-6--publish) on `v90` using the stamped,
  sealed candidate recorded below. Bind both site handoffs to it and re-prove any affected
  behavior before publishing if its tracked tree or split refs change. Run the
  release-tier commands on the final tagged tree, verify the installed candidate and promote the
  retained bytes. After publication, run the Phase 7 closeout on the exact released files and
  merge the tagged history into `main` by merge or fast-forward. Merge `main` into `v91` and run
  its task-tier checks. Carry this file's open pending leads into the backlog's Deferred and
  monitored list, then replace `roadmap.md` on `v91` with `roadmap-v91.md`, renamed, so the
  backlog becomes the next release plan. Tag push, any reseal push, and package upload are operator-gated.
  <a id="v090-candidate-identity"></a>
  **Candidate identity (retired v0.90 record).** `0.90.0` =
  `ed98fbd28025593f3e78c5df25b752d79eae0010` on `v90`, local annotated tag (not pushed); the
  release tier passed on `7a3010c74` (unscoped `make ci-e2e`; its diff to the tip is docs-only)
  and on `ed98fbd28` (`make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1`). `make install` from a
  clean `ed98fbd28` checkout reproduced the same hashes on a rebuild for `quickscale`
  `a2993396266c5b478ef77c28f8a25dba0cfc2ce5536d8efcc105df60de2c9a41`, `quickscale_cli`
  `97b72951aa7d1e1271c2d33f1611ad6e15e09727edb49a4102a07c33a3267d31`, `quickscale_core`
  `e1d3fe2deaf75fbb12b9e23fafe0c04aa3c0d77372636ad46eb642f09f4d996a` and `quickscale_ui`
  `930f00b88090a259cf8d4b8f0756234cc711b953c5783da6d743b75fad379691`. The twelve seals
  `splits/<module>-module/0.90.0` resolve to analytics `265904c953ebf35dd94343f0f96d4c2a9ede37bf`,
  auth `f2a9796f602eb6f3e7e47dd6cbb9c43165dc6fb2`, backups `75943d83780be9790da93a8d1c054bb4b566433e`,
  billing `73690598fad6d8e6050ec41989320208cfcf9a08`, blog `853b0d630f2081547be12d0f732a714e1b8ec79c`,
  crm `22e328aeb5e50ad0520f7470dedacac84aa7d247`, forms `f4e8b4e93184f279d8392b71dcfb903b55881b4b`,
  listings `77a3cd2a5f400799602be43eb909f5ff09505bdc`, notifications `1974c79f2d62f8ebff09d4b2200eb179a6725748`,
  orgs `7f6d23533ba6789db7e65de23fb5cbbd890684af`, social `e65356cca8080c8dc0ff242602d3bc4260f9909e`
  and storage `553622115530fe5bae809ff99a3b5d696abc74a0`; the tag objects are in git history. A
  fresh all-module apply with no split-ref flag embedded each sealed commit at `ed98fbd28`; the
  `c34c186a7` Phase 4b deployment recorded the API-applied settings and both health probes, and
  the `ed98fbd28` handoff added the sealed override-free apply and the live same-server
  cross-database rehearsal. Their logs are host-local and the record text is in git history. The
  stamped tree predates the serving-preflight fix (`abf9556a7`). The restamped release candidate
  must ship `quickscale_core.runtime.preflight` and the CLI's pre-upload vendor-credential
  refusal: until the restamp, a site pins the core wheel rebuilt from `v90`, runs the fixed CLI,
  and records both the wheel SHA-256 and the CLI version/hash; after it, both sites pin the
  restamped wheel set and CLI and re-prove the affected checks. Bind both site handoffs to this
  identity before publication.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the actual tag candidate
  passes installed and generated behavior, the normal promotion verifies TestPyPI, and the Phase 7
  live closeout matches every expected release file on both indexes (PyPI alone only on the
  documented production-only route).
  **Dependencies:** SA395, SA396. **Sizing:** release mechanics only. **Gate:** release tier.
  **Audit** `independently-rebuilt-release-candidates`. why → finish-line goal 2

### Track 2 — Faster local gates

- [x] **SA603 — Restore a green `make check` and fix the gate-suite slowdown. Tier 2-fast, Track 2.**

- [x] **SA604 — Run the `make check` gates concurrently. Tier 2-fast, Track 2.**

- [x] **SA607 — Run the unit-test sections concurrently. Tier 2-fast, Track 2.**

- [ ] **SA605 — Cache the verified Trivy download. Tier 2-fast, Track 2.**
  **Scope:** `acquire_trivy()` (`scripts/_security_gates_trivy.py`) downloads the pinned v0.74.0
  tarball from GitHub into a throwaway temp dir on every run, verifies its sha256 and extracts it;
  `scripts/_security_gates_probes.py` downloads it again for the negative probes. Keep the verified
  archive under the user cache (for example `~/.cache/quickscale/tools/trivy-<version>/`) keyed by
  version and pinned sha256; re-verify the hash on every use and download only on a miss or
  mismatch. The Trivy invocations pass no `--cache-dir`, so the vulnerability database lives in the
  shared `~/.cache/trivy` (1.8 GB, refreshed about daily), and since SA604 the three Trivy users
  (`check-dependency-vulnerabilities`, `check-security-negative-probes`,
  `check-security-static-analysis`) run at the same time under `make check`: give them one explicit
  cache directory and make sure only one database refresh runs at a time (a lock or a pre-warm
  step). Measured 2026-12-07: the dependency gate took 96 s including a database refresh; it also
  renders a full `showcase_react` project only to scan its Dockerfile, so check whether the
  Dockerfile can be rendered alone. gitleaks (`scripts/check_secret_scanning.py`) and actionlint
  (`scripts/check_generated_workflow_lint.py`) download the same way; share the helper if it fits
  without new risk. **Files:** `scripts/_security_gates_trivy.py`, `scripts/_security_gates_probes.py`,
  `scripts/_security_gates_support.py`, `scripts/test_security_gates.py`. **Acceptance:** a warm
  `make check-dependency-vulnerabilities` skips the download; a corrupted cached archive is refused
  and replaced; `make check-security-negative-probes` still fails closed on every known-bad input.
  Measured again on 2026-12-07 under `make ci`: the download is the stage's single point of failure.
  One standalone fetch of the v0.74.0 tarball took 28.9 s; under the static fan-out
  `check-dependency-vulnerabilities` and `check-security-negative-probes` fetched it at once and both
  died on `scanner download failed: The read operation timed out` (`urlopen(..., timeout=
  _support.COMMAND_TIMEOUT)`, 180 s, `scripts/_security_gates_trivy.py:84`), failing two `make ci`
  runs after about 200 s; a third run failed the same way on a DNS blip for Trivy, gitleaks and
  actionlint together (`check-secret-scanning`, `check-generated-workflow-lint`), so cache all three.
  A warm `make ci` must pass with the network unplugged.
  **Threat model:** interruption at any step then a re-run (a partial download leaves only a
  temporary file the next run replaces; an interrupted refresh holds the lock until its child stops
  and leaves no fresh marker; every scan still fails closed). Actors are the concurrent
  `make check`/`make ci` gate processes named above and a re-run after interruption; out of scope:
  other users or machines sharing one cache, a cache writer, and a cold cache with the network down.
  **Plan**
  - **Files** `scripts/_security_gates_support.py` (shared verified-download helper), `scripts/_security_gates_trivy.py` (acquisition, database cache, reader/writer lock and refresh marker), `scripts/_security_gates_probes.py` (shared flags), `scripts/check_secret_scanning.py` and `scripts/check_generated_workflow_lint.py` (same helper), `scripts/test_security_gates.py`, `scripts/test_check_secret_scanning.py`, `scripts/test_check_generated_workflow_lint.py`, `docs/technical/validation_policy.md`, `CHANGELOG.md` and one CHANGELOG line.
  - **Archive cache:** cache each verified release archive under `${XDG_CACHE_HOME:-~/.cache}/quickscale/tools/<program>-<version>/`, keyed by version and pinned SHA-256 and re-verified on every use; on a miss or mismatch take an exclusive `flock`, re-check, remove the abandoned `.tmp` files for that archive left by an interrupted run, download over HTTPS to a fresh unique temporary file, verify and `os.replace` it; share the safe-member extraction, and fail closed with the supported-host message when POSIX locking is unavailable.
  - **Database cache:** pass one explicit `--cache-dir` (`.../quickscale/trivy`) plus `--skip-version-check --disable-telemetry` to every Trivy invocation; the vulnerability scans and probes additionally pass `--skip-db-update`, while the misconfiguration scan keeps `--skip-check-update` (`trivy config` has no vulnerability-database flags). Write a completion marker only after a successful `trivy fs --download-db-only --cache-dir <cache>` and a present `db/trivy.db`, treat it as fresh for 24 h, hold a shared `flock` on the cache lock from each scan's freshness check through the scan and pass that descriptor to the scan child (`pass_fds`) so the shared lock survives a killed gate until the Trivy child exits; the refresh takes the lock exclusively, re-checks freshness before deleting the marker so two stale callers share one completed refresh, deletes the marker only when a refresh is still needed, passes the lock descriptor to its own child (`pass_fds`) so a killed gate cannot release the lock while the child writes, verifies the database, and writes the marker.
  - **Other tools:** gitleaks and actionlint keep their pinned assets and version checks but use the shared archive helper; their duplicate download and extraction code is deleted.
  - **Tests:** a warm cache skips the download (download faked to fail); a corrupted cached archive is refused and replaced; a download interrupted mid-write then rerun publishes the verified archive and removes the abandoned partial; a download checksum mismatch fails closed; the cache is keyed by version; extraction rejects symlinks and traversal; a fresh marker skips the refresh while a stale or missing one refreshes once under the exclusive lock, a held shared lock blocks a refresh, a held refresh lock blocks a scan, a killed parent with an active refresh child does not release the lock or let a second refresh start, a killed scan parent with an active scan child keeps the shared lock and blocks a refresh until the child stops, two stale callers share one completed refresh, and a rerun after an interrupted refresh (marker absent) refreshes again; refresh and scanner infrastructure failures fail closed; every vulnerability scan and probe carries the shared cache directory and `--skip-db-update`, the config scan carries the cache directory with `--skip-check-update`, and Trivy carries `--skip-version-check --disable-telemetry`; the probes still observe every known-bad identity.
  - **Acceptance runs:** pre-warm the dependency environment, the three verified archives, the vulnerability database and the Docker images `make ci` uses (including the provisioned PostgreSQL image), then run the unscoped warm `make ci` with external network access denied for the CI tree, the Docker daemon and any delegated service and their forwarded traffic (a loopback-only namespace plus the daemon's own denial, or the host's offline mode), keeping required local connectivity; record the command and exit, and prove the denial at each denied layer -- an outbound request from the CI tree, an uncached image pull through the daemon, and an outbound request from the provisioned service's own network namespace all fail while the required local connectivity works -- or record the failed prerequisite and stop; additionally measure `make check-dependency-vulnerabilities` cold and warm (the warm run skips the download), run `make check-security-negative-probes`, and repeat the warm security gates with `HTTP(S)_PROXY` pointed at a closed port; if the host cannot deny that external access safely or a pre-existing stage outside this ticket's files needs it, record the evidence and stop for the user rather than weakening the acceptance.
  - **Stop conditions:** a corrupted or unverified archive is ever used, a refresh runs outside the lock or a scan reads across one, a probe can pass on a known-bad input, the warm `make ci` needs the network outside this ticket's files, the host cannot deny external network access for the Docker daemon, delegated services and their forwarded traffic, or the cache cannot be written on a supported host; the Dockerfile-alone render is out of scope because the generator builds its context inside `_generate_project`, recorded as a pending lead.
  **Dependencies:** none. **Sizing:** one acquisition helper. **Gate:** release tier (security
  gate). why → user request 2026-12-07

- [ ] **SA608 — Add a change-aware `make check-fast` for the inner loop. Tier 2-full, Track 3.**
  **Scope:** (a) Merge the duplicated git base-ref helpers first (formerly SA606, folded in
  2026-12-07 because this ticket is its only consumer): `scripts/check_commit_testimony.py`
  (`_event_base_ref`, `_select_base_ref`, `_resolve_commit`, `_range_base`, `_commit_paths`,
  `_staged_paths`) and `scripts/_vintage_git.py` (`_select_base_ref`, `_range_base`,
  `_commit_paths`, `_staged_paths`, `_is_ancestor`) hold two copies of the same logic keyed on
  different environment variables (`TESTIMONY_BASE_REF`, `PROJECT_VINTAGE_BASE_REF`). Move it into
  one private module under `scripts/` with the variable as a parameter, keep both gates' behaviour
  and messages unchanged (their suites, `scripts/test_check_commit_testimony.py` and
  `scripts/test_check_project_contract_vintage*.py`, pass unchanged), and add a working-tree
  changed-path helper (`git diff --name-only` against the index and HEAD, plus untracked files)
  that reports git failure distinctly from an empty change set. (b) Then a new target that runs lint, typecheck and unit tests for the touched sections only,
  plus the registry gates whose `trigger_inputs` path globs (`scripts/gate_registry.json`) match a
  changed path: working tree, index and commits since the merge base with the base branch, through
  the (a) helper. A change to the registry, the `Makefile`, `scripts/gates.mk` or any path no rule
  places runs every gate; no git or a detached head fails open to the full set. Print the skipped
  gates and why, and end with a note that the target does not replace `make check`. The registry's
  description says `trigger_inputs` never decide whether a gate runs: amend it to "never in `make
  check` or CI; `make check-fast` may skip a gate whose inputs did not change", and keep
  `scripts/sync_ci_gate_jobs.py` and `scripts/check_gate_parity.py` passing. Launch the selected
  gates through `scripts/run_check_gates.sh`. Wire it into Adaptive: in `adaptive.intake.yml`
  (`quality_gate_authority.gates`) the `change` tier runs `make check-fast QUIET=1` in place of
  `make lint` + `make typecheck` (keep the narrow pytest node line), and the `task` tier keeps
  `make check QUIET=1`, because a task never closes on a selection that trusts `trigger_inputs`
  to be complete; mirror the tier text in `docs/technical/validation_policy.md#validation-tiers`.
  **Files:** the two base-ref modules, the new helper and its tests, `Makefile` (`check-fast`, help under "Inner loop"), a selector script and its tests,
  the `scripts/gate_registry.json` description, `adaptive.intake.yml`,
  `docs/technical/validation_policy.md`. **Acceptance:** a docs-only change skips the heavy gates;
  a registry change runs every gate; the fail-open cases run every gate; a path → gates table test
  covers selection; the Adaptive `change` tier names `make check-fast` and the `task` tier still
  names `make check`; one base-ref implementation remains. **Dependencies:** none. **Sizing:** one
  extraction, one selector plus wiring.
  **Gate:** release tier. why → user request 2026-12-07

- [ ] **SA609 — Stop `make ci` re-running its own harness suite serially. Tier 1, Track 2.**
  **Scope:** `ci: test-ci-local-parallel` (`Makefile:1581`) runs
  `pytest scripts/test_ci_local_parallel.py -q` (`Makefile:873-874`) serially before every `make ci`,
  partial runs (`ONLY=`/`FROM=`) included: 42 tests, measured 55.5 s, 57.8 s and 52.5 s on
  2026-12-07 (load under 7), the slowest test 7.9 s. The static stage then runs the same file again
  inside `check-gate-suites` (`pytest scripts/ -p no:cacheprovider --no-cov -q -n auto --dist loadfile`,
  `Makefile:1221`). The static fan-out also starts `coverage-policy` (`make test-cov-policy`,
  `scripts/check_ci_locally.sh:820`, 36 s in the fan-out) and `worker-pool`
  (`make test-integration-worker-pool`, `scripts/check_ci_locally.sh:823`, 65 s), whose files
  (`scripts/test_ci_coverage_policy.py`, `scripts/test_integration_worker_pool.py`,
  `scripts/test_e2e_parallel.py`) `check-gate-suites` also runs, so each runs twice per `make ci`.
  Keep the self-test's purpose (the comment at `Makefile:870-872` describes it as the TP1 local-CI
  fan-out, signal-lifecycle and serial/post-static tests, safe as a prerequisite): either run the prerequisite with xdist (`-n auto --dist loadfile`) or drop it and
  the two duplicate static workers because `check-gate-suites` covers them; pick the one whose
  failure output stays as clear, and keep `make test-ci-local-parallel` as a standalone target.
  `ci-e2e` (`Makefile:1585`) has no such prerequisite; keep the two targets consistent.
  **Files:** `Makefile` (`ci`, `test-ci-local-parallel`), `scripts/check_ci_locally.sh` (static
  workers, help text), `scripts/test_ci_local_parallel.py` and `scripts/test_gate_parity.py` if they
  pin the worker list, `docs/technical/validation_policy.md`. **Acceptance:** `make ci ONLY=coverage`
  starts its stage within about 10 s instead of 55 s; each of the four suites runs once per `make ci`;
  a seeded failure in `scripts/test_ci_local_parallel.py` still fails `make ci`.
  **Dependencies:** none. **Sizing:** a prerequisite and two worker lines. **Gate:** `make check`
  and `make check-gate-suites`. why → user request 2026-12-07

- [ ] **SA610 — Split the two unit test files that `loadfile` pins. Tier 1, Track 4.**
  **Scope:** every unit and coverage run uses `-n $(PYTEST_XDIST_WORKERS) --dist loadfile`
  (`Makefile:154`), which keeps a whole file on one worker. Measured on 2026-12-07 with
  `PYTEST_ADDOPTS=--durations=0` under `make ci ONLY=coverage` (13 workers, load under 7): the
  `test-cov` core+cli phase ran 9918 tests in 273.9 s, and per-file sums were
  `quickscale_cli/tests/test_website_migration_iterate.py` 265.0 s (174 timed tests, slowest
  3.6 s; 9716 lines, no classes) and `quickscale_core/tests/test_generator/test_templates.py`
  198.5 s (308 tests, slowest 4.1 s; 5054 lines, 30 classes). The next file is 66.9 s
  (`quickscale_core/tests/test_react_theme_integration.py`). So the first file is the whole phase,
  and the second becomes the bound once the first is split. The same files bound `make test-unit`
  (SA607's unit lane). Split each into themed files of about 60 s or less (shared helpers into a
  local module or `conftest.py`, not duplicated), as SA603 did for the quality-gate tests. Keep test
  ids findable: `scripts/test_focused_test_targets.py:213` and `:227` name the iterate tests, and
  `scripts/gate_registry.json:297` lists `test_generator/test_templates.py` in the
  `check-csrf-exempt` `trigger_inputs`, so add every new file there. **Files:** the two test files
  and their split successors, `scripts/gate_registry.json` (plus regenerated outputs it drives),
  `scripts/test_focused_test_targets.py` if a path moves. **Acceptance:** the same test count
  (9918 passed, 27 skipped in that phase); no file in either suite sums above about 70 s with
  `--durations=0`; the `make ci` coverage phase 1 and the `make test-unit` cli and core sections are
  clearly shorter (record before/after with load). **Dependencies:** none. **Sizing:** two test-file
  splits. **Gate:** `make check`. why → user request 2026-12-07

- [ ] **SA611 — Compare module seal trees without a subtree split. Tier 2-fast, Track 3.**
  **Scope:** `make release-check-module-seals` (`scripts/gates.mk:160`, the first step of
  `make release-gate` and the publish workflow's `check-module-seals`) took 608 s on 2026-12-07
  (load under 4). `_inspect` (`scripts/check_module_seals.py:80`) calls
  `_git._get_local_split_sha` (`scripts/_publish_module_git.py:120-135`, `git subtree split
  --prefix=<module> --ignore-joins`) once per module, serially, for 12 modules; one split of
  `quickscale_modules/storage` alone took 47.9 s. Freshness only compares trees
  (`_publish_module_status.py:136-142`: `split_tree_sha == tag_tree_sha`), and the split commit's
  tree is the prefix's tree at HEAD: measured, the storage split's tree and
  `git rev-parse HEAD:quickscale_modules/storage` are both `6da66870ae4d`. Read the current tree
  with `git rev-parse HEAD:<module path>` for the comparison; compute the subtree split only where
  a SHA must still be shown (the "current split" line, `check_module_seals.py:104`), for example
  only for a stale module, or drop that SHA from the message. Leave the publish flow's own split
  callers (`_publish_module_publish.py:116`, `:207`, `_publish_module_status.py:60`) unchanged.
  **Files:** `scripts/check_module_seals.py`, `scripts/_publish_module_status.py` if the inspection
  signature changes, `scripts/test_check_module_seals.py`, the docstring's freshness wording.
  **Acceptance:** the check takes under 10 s on this repository; exit codes 0/1/2 and the stale and
  branch-moved messages are unchanged; a test proves the HEAD-tree read equals the split tree and a
  seeded content change still reports **sealed but stale**. **Dependencies:** none. **Sizing:** one
  helper swap. **Gate:** release tier (publish gate). why → user request 2026-12-07

- [ ] **SA612 — Split the pinned CLI E2E development-workflow class. Tier 2-fast, Track 4.**
  **Scope:** `scripts/test_e2e.sh` runs each lane with `-n $E2E_XDIST_WORKERS --dist loadscope`
  (`scripts/test_e2e.sh:824`; the worker default is
  `min(nproc/2, MemAvailable_GiB/4, 4)`, `scripts/test_e2e.sh:172-189`, which gave 2 workers per lane
  at 11 GB available). `loadscope` keeps a class on one worker. Measured on 2026-12-07 (`make ci
  ONLY=e2e`, 1504 s wall including the 52 s `make ci` prerequisite): the Core lane passed 42 tests
  in 760.8 s and the CLI lane 57 tests in 1443.0 s, and the 11 tests of
  `TestDevelopmentCommandsE2E` (`quickscale_cli/tests/test_e2e_development_workflow.py:639`) sum to
  1418.4 s, so that one class is the whole CLI lane and the stage's critical path. A green
  `make ci-e2e` the same day with 3 workers per lane repeated it: CLI lane 1220.8 s, the class
  1193.2 s (10 timed tests), Core lane 495.9 s. Its slowest
  tests: `test_apply_with_docker_runs_migrations_in_container` 375 s,
  `test_option_change_apply_reconciles_running_backend` 260 s, `test_up_reconciles_own_running_backend`
  172 s, `test_full_development_workflow` 145 s, `test_up_down_lifecycle` 105 s,
  `test_up_with_build_flag` 104 s, three more about 76 s. The tests do not share class state: the
  `test_project` fixture is function-scoped (`:823`) and each node gets its own Docker namespace
  (`_node_resource_scope`, `:139`). Split the class into three or four classes (or files) balanced
  by measured time, keeping the autouse cleanup fixtures (`:780`, `:807`) on each. The other CLI
  lane file, `test_e2e_installed_wheel_lifecycle.py`, is one 396 s test, which becomes the floor.
  This is option P8 of [e2e-performance-analysis.md](../others/e2e-performance-analysis.md), which
  also suggests `--dist load` or `worksteal` instead of a split; check the Core lane's class-scoped
  fixtures before changing the lane-wide mode.
  **Files:** `quickscale_cli/tests/test_e2e_development_workflow.py` (and any split successor). **Acceptance:** with 2 workers per
  lane the CLI lane falls from 1443 s to about 1000 s or less and the e2e stage follows it (record
  workers and load); the same 57 CLI tests pass; no Docker resource is left behind (`make test-e2e`
  cleanup report). **Dependencies:** none. **Sizing:** one class split. **Gate:** `make test-e2e`.
  why → user request 2026-12-07

- [ ] **SA613 — Overlap the `test-cov` phases. Tier 2-fast, Track 2.**
  **Scope:** `make test-cov REQUIRE_BACKUPS_COVERAGE=1` (`Makefile:677`, called from
  `scripts/check_ci_locally.sh:918`) runs its phases one after another, although each already
  writes its own `COVERAGE_FILE` in one `mktemp -d` and Phase 3 combines them: so it needs no
  SA607 change to overlap. Measured on 2026-12-07 (`make ci ONLY=coverage`, 13 workers, load under
  7): Phase 1 core+cli (`Makefile:702`, one xdist pool over `$(TEST_DIRS)`) 274 s, Phase 1 UI
  (`:716`) 4 s, Phase 2 backups (`:761`, serial `-n 0` because worker database suffixes do not
  match the backup URL) 88 s, Phases 3–4 (combine, html, report, json, policy) about 10 s; 382 s in
  all. Run the UI and backups phases as background workers while Phase 1 runs (reuse
  `scripts/_qs_jobs.sh` for ordered log replay), give Phase 1 one worker fewer, join before
  Phase 3, and keep `record_failure` first-failure semantics, the missing-data checks and
  `REQUIRE_BACKUPS_COVERAGE`. The backups phase needs PostgreSQL; Phase 1 does not, so the overlap
  adds no database contention. Phase 1 runs core and cli tests marked `integration` too
  (`-m "not e2e"`), unlike `test-unit`. **Files:** `Makefile` (`test-cov`), possibly a small runner
  under `scripts/`, `scripts/test_ci_coverage_policy.py` (pins the recipe),
  `docs/technical/validation_policy.md`. **Acceptance:** the combined result is unchanged (TOTAL
  93%, equal-weight mean 93.91% on that commit); a failure in any phase still fails the target; the
  coverage stage takes about Phase 1 plus the combine, not the sum. **Dependencies:** none (after
  SA610 Phase 1 is shorter, so record both). **Sizing:** one recipe. **Gate:** release tier (shared
  coverage gate); run `make ci ONLY=coverage`. why → user request 2026-12-07

- [ ] **SA614 — Run the orgs integration suite on several workers. Tier 2-fast, Track 4.**
  **Scope:** `scripts/test_integration.sh` starts one background pytest per module (unbounded by
  default, `_QS_INTEGRATION_JOBS`, line ~469) with no xdist, so the largest module bounds the stage.
  Measured on 2026-12-07 (`make ci ONLY=integration`, load under 7): the module workers ran in
  158 s, and orgs alone took 151.1 s (1500 tests); the others: backups 99.7 s, billing 70.0 s,
  crm 64.8 s, blog 39.0 s, auth 25.5 s, forms 21.1 s, the rest under 15 s. The orgs time is
  spread thinly (147 s over 39 files, largest `tests/test_views.py` 21.7 s), so xdist with `-n 4
  --dist loadfile` should bring it near 40 s, making backups (which cannot use xdist: its settings
  pin the test database name, `quickscale_modules/backups/tests/settings.py:75`) the bound at about
  100 s. Orgs uses the default `test_<name>` database (`suite_database`,
  `quickscale_core/src/quickscale_core/testing/settings.py:73`), so pytest-django can suffix it per
  worker; prove that the restricted role (CREATEDB, NOBYPASSRLS) can create the worker databases
  and that RLS and GUC-priming tests stay honest per worker. Make the per-module worker count a
  declared, data-driven setting (not an orgs special case in the shell) and keep coverage
  combining per module (`COVERAGE_FILE` per worker, `:543`). **Files:**
  `scripts/test_integration.sh`, where the module's worker count is declared (its `pyproject.toml`
  or the module discovery data), `scripts/test_integration_worker_pool.py`, orgs `conftest.py` only
  if a fixture assumes one database. **Acceptance:** the orgs suite passes with 4 workers and its
  coverage (93.76%) is unchanged; the integration stage drops to about the backups time; one
  worker remains the default for every other module. **Dependencies:** none. **Sizing:** one
  per-module setting. **Gate:** `make test-integration`. why → user request 2026-12-07

- [ ] **SA615 — Run the coverage and integration stages of `make ci` at once. Tier 2-full, Track 2.**
  **Scope:** after the static stage, `scripts/check_ci_locally.sh` runs coverage (`:918`) and
  integration (`:935`) strictly in sequence, 382 s + 158 s measured on 2026-12-07; both need the
  PostgreSQL that `provision_ci_postgres.sh run` owns for the whole script. Three things block a
  plain overlap. (1) The backups suite runs twice against one database: `test-cov` Phase 2 and the
  integration backups worker both use `QS_BACKUPS_DB_NAME` (exported with its `_QS_BACKUPS_DB_*`
  twin by `scripts/provision_ci_postgres.sh:244-260`), and the suite pins its test database to that
  name (`quickscale_modules/backups/tests/settings.py:75`), so concurrent runs would drop each
  other's database; they are also duplicate work (536 tests: 88 s in coverage, 100 s in
  integration). Remove the duplicate: let the integration backups worker also measure
  `--cov=quickscale_core` into a data file that `test-cov` combines, or give Phase 2 its own
  provisioned database. (2) `mark_stage_start` (`:205`) clears every `lastfailed` cache and
  `record_stage_failure` (`:217`) records one stage, so `make retry` must still see both stages'
  failures. (3) CPU: coverage uses `PYTEST_XDIST_WORKERS` (13 here) and integration up to 12 module
  processes on 24 cores; share the budget. Keep the serial order under `_QS_CI_PARALLEL=0`, keep
  the stop-at-first-failed-stage report readable, and keep e2e after both. **Files:**
  `scripts/check_ci_locally.sh`, `Makefile` (`test-cov`), `scripts/test_integration.sh`,
  `scripts/test_ci_local_parallel.py`, `docs/technical/validation_policy.md`. **Acceptance:** the
  backups suite runs once per `make ci`; coverage numbers and the integration mean (95.58%) are
  unchanged; the two stages finish in about the longer one's time; `make retry` replays failures
  from either stage; `CI_PARALLEL=0` keeps the old order. **Dependencies:** SA613. **Sizing:** one
  stage fan-out plus the backups dedupe. **Gate:** release tier (shared local gate); run `make ci`
  and `make ci CI_PARALLEL=0`. why → user request 2026-12-07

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
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; the procedure's [port and configuration](project_migration_procedure.md#port-and-configuration) edge cases name the masking surfaces). The `http-api-shape` coverage watch stays. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the writer authority fencing watch in the v0.91 backlog is promoted and its isolated proofs land. Until then the M5 runbook keeps deployment blocked and escalates. |

- `quickscale status` reports a project with a pending apply recovery as clean applied state; `quickscale apply` and `quickscale deploy railway` are the detecting boundaries. (found in SA579)
- The backups adapter reads its retained-report catalog before the engine's empty-target preflight, so a genuinely schema-empty replacement target fails closed; successful schema-empty support is a Track 3 follow-up deferred to the v91 owner. (found in SA448)
- The hashed media owner is not bound to the exact backend image reference through Apply's census handoff and dispatch; the child recomputes the owner and can differ after `QS_RESOURCE_PREFIX` injection. A CLI package fix, so D1 places it after release; deferred to v91 by the 2026-11-30 triage. (found in SA448)
- The media-volume adoption guidance does not prove the recreation selects the inspected physical volume before removal; the step tells the operator to use the inspected volume and forbids `down -v`. Once released, a prose-only edit to that step carries the reviewed marker (Contract step identity); deferred to v91 by the 2026-11-30 triage. (found in SA448)
- `test_immediate_children_preserve_status_and_cleanup[success]` in `scripts/test_provision_ci_postgres.py` can fail under the aggregate's load (`cannot verify the process group of a live child`, `~/qs-evidence/sa597/ci-e2e-4.log`) and passes alone; the fake `ps` window races `/bin/true`'s exit. (found in SA597)
- On a host without an IPv6 default route, Docker Hub pulls of `docker/dockerfile:1` can pick an IPv6 address and fail `network is unreachable`, reddening the CLI E2E lane (`ci-e2e-6.log`). (found in SA597)
- A first `quickscale apply` whose Docker startup fails (here while the frontend container was still installing npm packages) leaves a stale `.quickscale/state.lock` and Compose `.pending` marker, and the retry then refuses re-attachment for lack of saved target evidence; the startup failure reason was also not kept in the captured log. (found in SA448)
- The orgs admin add form refuses an unselected Organization (`---------`) with a 403 "You cannot add records for the selected organization." instead of a field error; `_explicit_org_selection` treats an empty POST value as a malformed selection, contrary to `_explicit_org_from_request`'s docstring ("empty sources are skipped"). (found in SA448)
- `quickscale_backups_restore --snapshot-id` cannot restore into a different database whose catalog lacks the snapshot row, and `--file` is always refused; a cross-database restore today runs only through the DR adapter (`quickscale dr execute --database`). A fresh target also needs `QS_RUNTIME_DB_PASSWORD` for `predeploy.sh` to grant the runtime role. Document both in the restore runbook. (found in SA448)
- `quickscale manage <command>` reported "Container not running" against a healthy local stack, while `docker compose exec backend python manage.py …` worked. (found in SA448)

- The Apply `.railway` auto-deploy path still keys on a `.railway` directory the Railway CLI no longer writes; align it with the deploy's link and recovery flow as a v0.91 task. (found in SA596)
- The `quickscale apply --split-ref` override resolves remote branches only: a sealed `splits/<module>-module/<version>` tag passed to it is refused before embedding, so sealed tags must use the default version-tag path. Document the distinction between pre-seal branch overrides and sealed tags. (found in SA395)
- experto-ai-web's host make targets source `.env` with `set -a` after inheriting the shell, while Docker Compose gives the shell precedence, so a shell-exported `QS_DB_HOST_PORT` that differs from `.env` can publish one port while the fixture phases use another; the site's `.env` sets no port today. Deferred by the 2026-12-04 triage. (found in SA395)
- A project data migration that writes FORCE-RLS tenant rows must run inside `org_scope(...)`: the generated tenant-isolation lane builds its test database as the NOBYPASSRLS runtime role and refuses an unscoped insert, while privileged deploy migrations hide it (experto's `case_studies` seed, fixed in the site). Add the rule to organizations.md's non-request paths and the migration procedure's Phase 3 carry notes. (found in SA395)
- A hosted CI lane that loads experto-ai-web's built-asset pages and contact submit and fails on uncaught exceptions, console errors, CSP violations or non-200 scripts/stylesheets would catch production-policy breakage the local gates miss; queue it as its own site task after SA599. (found in SA599)
- The kit's vendored icon set has no `map-pin` or `clock`; the contact info cards use the closest `compass` and `bell` icons until the kit grows the two. (found in SA599)
- The deployed live build omits the design layer's Playfair `font-accent` value and the home hero's dark overlay gradient (its classes do not render); the migrated marketing pages match the live computed look (body font, raw hero image). Revisit when the site adopts those design-layer values. (found in SA599)
- The website-migration tool refuses a project-owned app whose migration depends on another app or that declares no models; the experto `case_studies` app was carried by hand. Design that shape into the tool or keep it a recorded prompt step. (found in SA599)
- The fresh scaffold's generated backend tests absent from the pre-recipient site branch (performance budgets and public caching) are not carried, so the site suite keeps the branch's counts; reconcile them with slice (5)'s retirement work. (found in SA599)
- The generated-Dockerfile security gate still renders a full showcase_react project because `ProjectGenerator` assembles its template context inside `_generate_project`; a single-template render needs that context extracted first. (found in SA605)

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 in the [v0.91 backlog](roadmap-v91.md#out-of-scope).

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
- [v0.91 backlog](roadmap-v91.md), [Ticket-ID exceptions](../planning/ticket-id-exceptions.md)

Changes to this schedule must pass
`poetry run python scripts/roadmap_tool.py check` and
`poetry run python scripts/roadmap_tool.py sync --check`; audit links are checked with
`poetry run python scripts/roadmap_tool.py check-audits --upstream docs/technical/roadmap-v91.md`;
the controls run as `poetry run pytest scripts/test_roadmap_tool.py -q -o addopts= --no-cov`.
Roadmap tool: `ready [--json]` reports track readiness; a track is in progress while its worktree has
uncommitted changes or commits the base branch lacks, or its state row records progress;
`check-audits` checks audit and roadmap finding links; `sync` writes the board.
