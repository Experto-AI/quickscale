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
| SA619 | Release-gate: split the core runtime settings module | 1 | — | Required |
| SA620 | Release-gate: split the orgs admin module | 1 | — | Required |
| SA621 | Release-gate: split decisions.md below its doc cap | 1 | — | Required |
| SA397 | Release v0.90 | 1 | SA619, SA620, SA621 | Required |

A dash means the task consumes no other open task. Table order adds no edges. SA619–SA621 are one
grouped v0.90 release-gate delivery: each ticket keeps its own focused gate and review, and the
group merges back once after the reviewed joined candidate passes the unmodified `make check`
([validation policy](validation_policy.md#candidate-review-and-integration)). Track N uses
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
| 1 | — | SA619 → SA620 → SA621 → SA397 | — |
| 2 | — | — | — |
| 3 | — | — | — |
| 4 | — | — | — |

```text
         Before migration                Before publication     After release
Track 1: — ► SA619 → SA620 … SA397 ► —
Track 2: — ► — ► —
Track 3: — ► — ► —
Track 4: — ► — ► —
Next ready work: SA619 (Track 1)
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA619 | yes: no open dependency | yes: SA619 (scope, files, acceptance and Tier set) | task tier: core facade tests + the file's quality result + vintage gate; joined `make check` before SA397 | as one grouped SA619–SA621 candidate, after clean reviews and the unmodified `make check` | — |
| 2 | — | no queued work | — | — | — | — |
| 3 | — | no queued work | — | — | — | — |
| 4 | — | no queued work | — | — | — | — |

Track 1's next items are SA619, SA620 and SA621, then SA397; Track 2 has no queued v90 work. The three release-gate prerequisites clear the pre-existing `make quality` and `decisions.md` doc-cap failures before the release mechanics, so SA397 stays publication only. The local `0.90.0` tag still resolves to `4e54bdc6e` while `v90` is `796c28a97`, so the candidate is restamped after the prerequisites land. SA396 closed on 2026-12-09 with bap-web live on `buenosairesproperties.com` (site `d0b63f0`; develop and production deployed through `quickscale deploy railway`, the revert tested on develop and the 12 demo listings deleted). The CLI byte-digest waiver from SA396 (a2) is recorded and SA397 keeps the release recheck. SA395 closed 2026-12-07 with experto-ai-web live in production.

SA615 closed 2026-12-09: `make ci` runs its coverage and integration stages concurrently after the static stage; the coverage phase owns the one backups run and hands its retained data to the integration stage, which rebuilds its module mean and per-file floor from it; the planner caps the integration fan-out, `CI_PARALLEL=0` keeps the serial order, and `make retry` replays the pair through the wrapper without touching the saved record when either stage's result is interrupted or missing. The user triage recorded the retry controls as met (a missing integration result exits 130) and kept the stage-group descendant-tracking finding as a deferred lead. The release-tier commands ran: `make ci` and `make ci CI_PARALLEL=0` are red only on the pre-existing quality gate (the parallel static aggregate also hit a load-sensitive E2E control that passes alone), the overlapped DB pair is green except the pre-existing `decisions.md` doc-cap test, and the serial DB pair is green with that test deselected. Each Track 2 slice is self-contained: hand it to a fresh session with only its ticket. SA615a closed 2026-12-08: `make retry` keeps one failure record per stage, replays a coverage failure and an integration failure together, keeps only the entries and stage fallbacks that still fail, clears what a green retry replayed, and leaves every saved record untouched with a nonzero exit when its selector bookkeeping cannot be read back. SA613 closed 2026-12-08: `make test-cov` runs its core + CLI, UI kit and backups measurement phases concurrently through `scripts/run_coverage_phases.sh`, each with its own `COVERAGE_FILE`, Phase 1 one worker fewer (the UI kit takes that worker; `auto` forces the UI kit serial), backups serial, and joins before the combine. SA609 closed 2026-12-08: `make ci` no longer repeats its harness suites; `check-gate-suites` runs all four once in the static stage, so the coverage stage starts about 4.5 s after invocation instead of after a 55 s prerequisite. SA607 closed 2026-12-07: `make test-unit` runs its core, CLI and UI sections as concurrent worker pools through `scripts/run_unit_sections.sh`, with a per-section `COVERAGE_FILE`, `htmlcov_<section>/` reports, ordered log replay and the worker budget split across the sections; the measured unit lane fell from 414 s to 241 s, and focused or `PYTEST_XDIST_WORKERS=0` runs stay sequential. The slower lanes were measured on 2026-12-07 (24 cores, load under 7, 11–16 GB available): `make ci` stage by stage is about 13 minutes (harness prerequisite 55 s, static 203 s, coverage 382 s, integration 158 s) and its e2e stage another 24 minutes (1450 s), bound by one CLI E2E class that `--dist loadscope` pins to a single worker, while `make release-gate` spends 608 s of serial subtree splits on the seal check alone. A green end-to-end `make ci-e2e` took 1864 s (31 minutes, load 0.9 at start and 5.0 at the end): static 125 s, coverage 356 s, integration 144 s (orgs 141 s), e2e 1223 s (CLI lane 1221 s, Core 496 s), bypass-RLS 15 s. SA615's timing re-measure is in [validation-lanes-baseline.md](../others/validation-lanes-baseline.md). `make quality` takes 28 s (complexity 11.3 s, duplication 10.7 s, dead code 2.6 s, large files 0.9 s) and already runs inside the static fan-out, so its analyzers get no ticket. SA604 closed 2026-12-07: `make check` starts every registry gate in the background through `scripts/run_check_gates.sh` while lint, typecheck and the unit lane run, replays the gate logs in registry order and reports every failing gate; `CHECK_PARALLEL=0` keeps the serial run. Its wall time fell from 788 s to 468 s, and the unit lane (core 176 s then cli 238 s, under load) is now the critical path, with the gate lane (scripts suite 119 s) finishing well before it. SA603 closed 2026-12-07: `make check` is green on `v90` again (the rule 37 deploy-preflight exception, the fresh-first Makefile identity rewrite, filelock 4.3.3 for the dependency scan) and its serial run fell from 21.3 to 13.1 minutes, because the quality gate's module discovery no longer walks `.git` and `.venv` four times per run (the scripts suite fell from 528 s to about 15 s for that file). Baseline per step after SA603: test-unit 414 s, check-dependency-vulnerabilities 96 s, check-project-contract-vintage, check-core-compat, check-module-conventions and check-security-negative-probes about 35 s each, check-secret-scanning 26 s, every other step under 15 s.

Site migrations stay serial.
Since 2026-12-07 Track 4 takes Track 2's queued CI and test-speed tickets on `v90` (SA612, the e2e class split, now closed; SA614 moved to Track 3 for the orgs workers and closed 2026-12-08), so its early post-release lane from the [v0.91 backlog](roadmap-v91.md) is paused; Track 4's SA530 WIP checkpoint is kept on `archive/sa530-wip-checkpoint`. SA615 closed on 2026-12-09; it changed `scripts/test_integration.sh`, `scripts/ci_handoff_retry.sh`, the coverage handoff and the retry wrapper. SA606 was folded into SA608 as its part (a). Shared files (`Makefile`, `CHANGELOG.md`, `validation_policy.md`) merge through the serialized queue; timing acceptance runs record the load, since three lanes may run suites at once.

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

- [ ] **SA619 — Release-gate: split the core runtime settings module below the quality cap. Tier 2-fast, Track 1.**
  **Scope:** Move a cohesive block out of `quickscale_core.runtime.settings` into a private sibling,
  re-export every public name through the facade, and add the package-class contract step the public
  runtime watch requires; behavior is unchanged. Candidate block: the correlation/redaction logging
  machinery. **Files:** `quickscale_core/src/quickscale_core/runtime/settings.py`,
  a new `quickscale_core/src/quickscale_core/runtime/_redaction.py`, the runtime tests that import the
  moved names, and `quickscale_core/src/quickscale_core/data/project_contract.yml`.
  **Acceptance:** `settings.py` is below 800 lines and the `make quality` report has no fail-column
  finding naming it (the other pre-existing file finding belongs to SA620); every name in `__all__`
  still imports from `quickscale_core.runtime.settings`; the facade and redaction tests pass; the
  vintage gate passes with the new package step; no generated-project file changes.
  **Dependencies:** independent of every other delivery (the contract append serializes at merge).
  **Sizing:** Tier 2-fast: known targets, one private sibling and one contract step, focused checks,
  no environment-sensitive prerequisites. **Gate:** focused task-tier evidence:
  `poetry run pytest quickscale_core/tests/test_runtime_settings_facade.py -q -o addopts= --no-cov`
  (the facade/redaction tests), the `make quality` report's file result,
  `make check-project-contract-vintage`. The joined tree after SA619–SA621 runs the unmodified
  `make check` before the final merge-back and before SA397; no gate is waived.
  why → v0.90 release gate; the pre-existing quality lead (found in SA615a)

- [ ] **SA620 — Release-gate: split the orgs admin module below the quality cap. Tier 2-full, Track 1.**
  **Scope:** Move the org-scope resolution helpers (explicit/retained selection, operator default and
  `_org_db_context`) out of `quickscale_modules_orgs.admin` into a private `_admin_scope.py` and
  import them through `admin.py`; keep `_render_in_scope` and `_record_admin_org_scope` defined in
  `admin.py` because the existing `orgs-admin-render-in-scope-v1` and `sa481-orgs-admin-scope-v1`
  content checks read them there. The public admin classes and forms keep their import paths, and
  behavior is unchanged. Add the manual contract step with its content
  target under `modules/orgs/`; the contract append is a serialized merge, not a dependency edge. The
  orgs split branch and its `0.90.0` seal become stale by design; SA397 republishes and reseals them
  after the restamp, under the maintainer's approval.
  **Files:** `quickscale_modules/orgs/src/quickscale_modules_orgs/admin.py`,
  a new `quickscale_modules/orgs/src/quickscale_modules_orgs/_admin_scope.py`,
  `quickscale_modules/orgs/tests/test_admin.py`,
  `quickscale_modules/orgs/tests/test_org_aware_admin.py`, and
  `quickscale_core/src/quickscale_core/data/project_contract.yml`.
  **Acceptance:** `admin.py` is below 800 lines and the `make quality` report has no fail-column
  finding naming it; every public admin class/form still imports from `quickscale_modules_orgs.admin`;
  the focused admin and RLS tests pass; the existing `orgs-admin-render-in-scope-v1` and
  `sa481-orgs-admin-scope-v1` checks and the new manual step all pass on a migrated project; the
  stale orgs split/seal state is recorded for SA397.
  **Threat model:** interruption then a re-run of the focused suites; actors are the admin requests,
  the RLS-scoped database and the maintainer's reseal; out of scope: concurrent schema changes.
  **Dependencies:** independent of every other delivery; SA397 depends on it, and the v91 post-release
  orgs work merges after this change. **Sizing:** Tier 2-full: bounded discovery of the admin module's
  public surface and RLS tests, one manual adoption step, and the operator-gated split reseal.
  **Gate:** focused task-tier evidence: `make test-integration MODULE=orgs`, the focused admin tests,
  the migrated-project content checks, the `make quality` report's file result,
  `make check-project-contract-vintage`. The joined tree after SA619–SA621 runs the unmodified
  `make check` before the final merge-back and before SA397; no gate is waived.
  why → v0.90 release gate; the pre-existing quality lead (found in SA615a)

- [ ] **SA621 — Release-gate: split the authoritative decisions document below its cap. Tier 2-full, Track 1.**
  **Scope:** Move one cohesive topic out of `docs/technical/decisions.md` into a new authoritative
  companion and leave a short pointer; candidate: the Test-Commons Ownership Rule (anchor
  `#test-commons-ownership`, no inbound references). Add the new document to the ownership map as
  **A** and to `docs/index.md`, and preserve every rule and its binding wording.
  **Files:** `docs/technical/decisions.md`, a new `docs/technical/decisions-test-commons.md`,
  `docs/index.md`, and `docs/technical/ai_hydration_topology.md` only if the include graph needs it.
  **Acceptance:** `decisions.md` is below 1000 lines; the moved rule keeps its MUST/MUST NOT wording;
  the ownership map lists the new **A** doc; `docs/index.md` indexes it; `test_doc_phrasing.py` passes;
  no anchor needs a redirect. **Dependencies:** independent of every other delivery. **Sizing:**
  Tier 2-full: bounded discovery of the section's inbound references and the docs index/hydration
  graph; the move is mechanical. **Gate:** focused task-tier evidence:
  `poetry run pytest quickscale_core/tests/test_doc_phrasing.py -q -o addopts= --no-cov` and the
  roadmap/docs checks. The joined tree after SA619–SA621 runs the unmodified `make check` before
  its merge-back and before SA397; no gate is waived.
  why → v0.90 release gate; the `decisions.md` doc-cap failure (found in SA615a)

#### Milestone M5 — real-world check (step 15)

The two site migrations are the last proof. **Fix until pass:** no step closes red. A site fault is
fixed in QuickScale with its test, never by a site-only workaround; the site changes only project-owned
code. After a QuickScale fix in SA395/SA396, rerun the SA448 gates. Every push, deploy, restore and
deletion is operator-gated.

- [x] **SA395 — Migrate experto-ai-web. Tier 2-full, Track 1.**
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
  **Closed 2026-12-07:** develop and production are live on the site's `41d6e3a` (CI green on
  `main`), deployed with `quickscale deploy railway`, then `main` fast-forwarded to it. The first
  production pre-deploy failed on a migration history recorded under the pre-0.88 module labels;
  the maintainer chose a fresh schema after a local `pg_dump`
  (`~/code/experto-ai-web-prod-export-2026-12-07/`), and the forms' `notify_emails` and the Site
  domain were restored. The site's `CUTOVER.md` (`45017b3`) records the readback, variables, served
  pages, login and a delivered contact notification; the maintainer waived the tested revert. The
  post-stamp fixes (`abf9556a7`, `84b6931e4`, `53f92d8f3`) reach the release through SA397's
  restamp and re-proof.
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

- [x] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. bap-web is at 0.89.0, inside the supported source window, so the route is the
  **migration tool** (`make website-migrate-iterate`, which generates the recipient), not the prompt-driven port. Apply the confirmed
  D10 site policy and the generated ownership rules in [generated_file_ownership.md](generated_file_ownership.md#rules).
  The recipient builds from the restamped candidate recorded in SA397 (`0.90.0` = `4e54bdc6e`,
  restamped 2026-12-07) with its wheel hashes and twelve seals, with no `--split-ref` override and
  no rebuilt wheel. That stamp already ships the serving-preflight fix (`abf9556a7`), the CLI's
  pre-upload vendor-credential refusal and the orgs admin-scope fix (`84b6931e4`; orgs was resealed
  at `afa467973`). Before the tool run in (a2), `make check-module-seals VERSION=0.90.0` must pass;
  if `v90` gains a module or package change that bap-web needs before then, restamp and reseal
  first, as in SA397.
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
  maintainer deploys from the swapped checkout with the API-applied settings and cutover as in
  SA395, before 2027-01-01, and records the gated deploy, served pages and login, and the tested
  revert in its `CUTOVER.md`. Order matters because bap-web's services still read its
  `railway.json`: the first deploy to each existing service (develop, then production) runs
  through `quickscale deploy railway` with the Railway CLI linked to that environment and the
  readback's environment ID checked, and the migration branch is pushed only after that, or with
  auto-deploy off, so a push never auto-deploys onto the stored settings. Before the production
  deploy, list production's `django_migrations` apps and rehearse `migrate` on a copy of the
  production database; the listing data must survive and (c) depends on it, so experto's
  fresh-schema fallback is not an option and any history mismatch stops for a planned data route.
  Live email: the donor's `quickscale.yml` already configures Notifications on Resend, and the
  tool regenerates the recipient from that file's module settings, so (a2) confirms the
  recipient's generated `settings/modules.py` uses the Resend backend (the console-mail fix
  `53f92d8f3` is in the stamp); (b) confirms `RESEND_API_KEY` on each service. Set the `django_site` domain on any database
  created fresh (a develop or rehearsal target); production keeps its existing database.
  (c) the maintainer approves exact identifiers for the 12 demo listings, reviews the cascade
  effects, proves recovery from the named artifact on a disposable target, deletes the approved
  records, and verifies on the live sitemap that their URLs are absent, recording the result in
  its `CUTOVER.md`. **Files:** the site port, handoff record, and any QuickScale fix with its
  tests. **Acceptance:** local proof as in SA395 (with the managed drift and module migration identities
  checked before updating in place of the recovery reconciliation), including the sitemap, the
  effective form definitions and reserved names after `forms_seed_presets`, the Analytics
  exclusions, the nested-allauth Auth routes, the project apps and overrides, every page served
  as a Django template with its content in the HTML under one header and footer, `make prod-local`
  on the recipient (the donor cannot build its production image), and the
  verified Railway settings, with the served sitemap checked after (c) against the removed demo
  listing URLs;
  the handoff records the deploy's printed pre-clear path and verified IDs when a clear is
  prompted, and the final readback (same-instance settings and the Config File value, including
  `None` when no path existed). The maintainer's
  handoff attests the 12 reviewed records are absent and the unrelated listing set is preserved.
  The [external verification decision](decisions.md#beta-site-external-verification-scope)
  assigns live actions and evidence to the maintainer.
  Follow the [project migration procedure](project_migration_procedure.md) and apply every item
  of its [checklist](project_migration_procedure.md#8-checklist); the ticket marks each item
  done or not applicable, and any new lesson edits the procedure's steps.
  **Dependencies:** each slice after the previous. **Sizing:** donor adoption (a1), the
  tool run, page move and local proof (a2), the swap (a3), the deploy (b) and the deletion (c) are separate slices; each
  merges when it reviews clean, and each review covers only its own slice's delta.
  **Gate:** as SA395. why → design-system step 15
  **Plan** (the deterministic tool run precedes this plan: `make check-module-seals VERSION=0.90.0`, then `make website-migrate-iterate DONOR=/home/victor/code/bap-web RECIPIENT=/home/victor/code/bap-web-v0.90 REPORT=<outside the recipient and promotion paths>` on candidate `0.90.0` = `4e54bdc6e`, no `--split-ref` override and no rebuilt wheel; a completed run proves only the scaffold and its report/`MIGRATION_PROMPT.md`, not page behavior and not the candidate identity: before the page move, verify the installed CLI/recipient wheel digests and applied module commits against SA397's candidate record (stop on mismatch or missing evidence, not as a pre-port page failure); the copied SPA is not runnable (`index.html` and its glue are not carried), a pre-port check failure is recorded rather than retried, and an interrupted run applies the publication check before any retry; the page move then runs in that recipient and the Phase 4 local proof closes (a2)):
  - **Files:** recipient `templates/{base,home,about,privacy,contact,404,500}.html`, `templates/properties/{list,detail}.html`, the manually carried admin/social/forms-email/shell/error overrides, `bap_web/{views,urls,public_listings,context_processors}.py`, `bap_web/settings/base.py`, `properties/{views,public_pages,urls}.py`, `client_extensions/`, `predeploy.sh` (or the deploy runbook);
    the contact Alpine behavior registered in the user-owned `frontend/vite.config.ts` build input (or a project island under `frontend/src/islands/`) and loaded from the contact template; site `tests/test_public_pages.py`, the manually carried and reconciled donor `tests/*.py`/fixtures (retargeting `tests/{test_sa153_baseline,test_example,test_forms_presets}.py`), `frontend/e2e/{home,public-pages}.spec.ts`, `frontend/e2e/parity/` with `frontend/playwright.parity.config.ts`, `frontend/package.json` (`test:parity`), `frontend/playwright.config.ts` (ordinary suite excludes `e2e/parity/**`, allowlists the read-only specs for the documented local command and hosted CI), the recipient CI e2e step (prove the same read-only collection; writable `auth-flows` stays in the fixture slice), `docs/`, `README.md`; deleted SPA `frontend/src/{App.tsx,main.tsx,renderQuickScaleRoot.tsx,quickscaleSeam.*,pages,components/{forms,home,layout,orgs,properties,seo,shared,social},hooks,lib,data,types,stores}` and their tests.
  - **Shell and public pages:** one `templates/base.html` on the kit (`{% qs_page_metadata %}`, `{% qs_head %}`, `{% qs_shell_head %}`, `{% qs_shell_scripts %}`, kit header/footer) carrying the BAP brand, the Inicio/Propiedades/Nosotros/Contacto nav (Propiedades hidden while listings are off) and the company/RGPD footer; `home`, `about`, `privacy` and the six-service `contact` questionnaire (one `project_context` + `gdpr_consent` schema, the `forms_seed_presets` slugs, CSRF POST to the module's server-rendered `/forms/<slug>/` page) move their copy from `frontend/src/pages/*` and `frontend/src/data/`; `properties/list` follows the kit htmx `partialdef` filter pattern with a kit-dialog gallery, and `properties/detail` reuses `properties/public_pages.py`'s published/System-org scope, price/spec formatting and OG image;
    preserve `PUBLIC_LISTINGS_ENABLED` in `settings/base.py` and use the candidate's enabled-module context as the one installed-and-enabled decision for nav, HTML routes, API and sitemap, with the default and installed-but-disabled states covered by direct list/detail requests; `forms_seed_presets` moves from `start.sh` to `predeploy.sh` or the deploy runbook because the recipient launcher no longer carries it.
  - **Views, routes and preservation:** merge the donor's public routes, `sitemap.xml`/`robots.txt` and module mount into the **candidate** `urls.py` (not the copied 0.89 one), preserving the candidate's cache-aware `/ready/` (`database_cache_table_missing`), the kit's `/csp-report/` mount and the admin; replace `react_shell_view`, `orgs_react_shell_view` and the `re_path(r".*", ...)` catch-all with the page `TemplateView`s (`PublicPageMixin`/`NoIndexPageMixin` + `build_seo`) and mount the marketing home at `/`, the logged-in dashboard/profile/settings at `/dashboard/`/`/profile/`/`/settings/`, and the auth/orgs/forms/listings/analytics module pages;
    every live spelling resolves (`/`, `/about`, `/contact`, `/privacidad`, `/properties` and `/properties/`, `/properties/<slug>` and `/properties/<slug>/`) with its existing canonical spelling and a 301 only from an alternate; drop the static `/properties/` sitemap entry; `railway.json` stays absent; cover the merged routes and the missing-cache readiness with tests.
  - **SPA retirement and tests:** delete the copied SPA sources, seam glue, `templates/index.html`/`public_summary.html` and their tests, keep `components/kit`, `design/`, `alpine.ts`, `analytics.ts`, `index.css` and the managed route/source/island files; retarget the SPA route/head/flag assertions to Django view tests: every page's content in the served HTML under the one header/footer, `seo` canonical/OG/robots/sitemap with listings on and off, the six contact presets and a real submission/CSRF, the effective admin/forms/social/error overrides, 404/500, and the route spellings;
    carry the donor's surviving test files and fixtures (import, catalog, admin parity, deployment, readiness, tenant isolation) and reconcile them with the candidate's generated tests instead of replacing them wholesale; reduce the frontend unit suite to the surviving asset/kit/analytics checks; keep `frontend/e2e/home.spec.ts` and the site's existing local-stack browser checks, add the ordinary public-page/link/CSP Playwright checks as a read-only spec set (the manual-stack command excludes the generated writable `auth-flows` specs, which run only on the separately scoped disposable fixture or are deferred to that slice), and reshape `frontend/e2e/parity/` to the reviewed recording/reporting/global setup/teardown/expected-difference/GET-only shape while keeping the six-service comparison and live menu/footer inventory, with its own config and `test:parity` script over the manual local stack (no `_e2e`/fixture guard or managed servers; SA395's disposable-database fixture is a separate slice); add a built-asset interaction check that loads the contact questionnaire and advances it without submitting, and the read-only filtered list, keeping real contact POST/CSRF coverage in the isolated Django tests; run `make check`, the read-only Playwright set, the parity run and `quickscale status`; update the recipient parity/runbook docs.
  - **Stop conditions:** a kit/module fault is fixed in QuickScale with its test and the SA448 gates rerun, or the pages ship and the fix is queued as a dependency without claiming closure; stop for a page whose content cannot be served without JS, a preset/schema or RLS-scope mismatch, an undeclared parity difference (the maintainer decides it), or a managed-file edit that `quickscale apply` does not regenerate.
  **Progress 2026-12-08:** (a1) closed on the donor's `main` at `a270a304` (Tailwind 4 design layer, package-owned settings reads, retired env names; the tool's preflight and the donor's checks passed). (a2) tool run 2026-12-08: `make check-module-seals VERSION=0.90.0` passed 12/12; `make website-migrate-iterate` regenerated `~/code/bap-web-v0.90` and wrote `MIGRATION_PROMPT.md` plus the report `/home/victor/code/qs-evidence/sa396/a2-migration-report-run2.json` (`status: ready`; the recipient's core/ui lock hashes and its seven applied module commits equal the SA397 record; `quickscale status` reports matching applied state). **CLI waiver (user, 2026-12-08):** the page move proceeds on the content-identical evidence — the host `quickscale_cli` wheel's 125 package files are byte-identical to tag `0.90.0` (host wheel `db6f15df4222d3d987d3796325b98401b93f644a5b32326101fcfdc851e4ccf6`, recorded `3a5108f92a14b699896f1dbec13a8b4ec6ebba8856c032eecc79228896bef381`, tag rebuild `a6343bd44e609c17ba28843d8683afcae6ddafc4c901d37916f9134af256a1ec`) — accepting the byte-digest mismatch for this slice; SA397 keeps the CLI byte-digest recheck for release. **Page move and Phase 4 local proof 2026-12-08 (a2) — delivered, review clean:** every public and logged-in page is a Django template on the kit; the SPA sources and unused frontend dependencies are retired; the carried donor tests and the new page/contact tests pass under `make check` (lint; 101 backend; 12 frontend), `make prod-local` passes (production image, role, preflight, migrations, cache, form presets, `/ready/` 200), the read-only chromium set passes 59 with 14 expected skips on the dev stack, the GET-only parity harness passes 10/10 with saved live/local/diff captures and per-page expected differences, the writable browser proof accepts one token-bearing contact submission and rejects one without the token (403), and the restricted-runtime-role catalog proof shows 12 listings and 6 featured (the production image served 12 through the restricted role). The five review criteria are closed: F-002 (one Forms config source — `quickscale.yml` and the managed `modules.py` both leave the JSON API off and the base.py override is gone; seven of eight recorded contract content checks pass, and `sa391b-island-review` stays deferred because it names the retired SPA entry `src/main.tsx` while the project resolves islands through `src/alpine.ts`); F-003 (the contact form posts natively to the module's CSRF-protected page; the browser proof covers acceptance and rejection); F-005 (the parity harness saves captures and declares each difference per page/check, with computed-style, link and image checks replacing the wholesale pixel waiver); F-006 (the read-only and parity collections and their listings-flag states are documented and consistent; the `/properties/` 404 guard and the shell's `qs-public-listings` state are tested); F-007 (README/OPERATIONS document seeding, the read-only/parity/CSRF commands, flag states and evidence locations, and the stale SPA prose is gone). Fixed from the same round: the installed-but-disabled catalog decision and its list/detail/API/sitemap test (F-001), the required email reply channel (F-004), the query-preserving catalog alternate (F-009), the missing-cache readiness test (F-010), and the starter-page naming (F-011); the board/state/progress consistency (F-008) is fixed by this record. The recipient a2 delta is committed on `master` at `9cf532a` above `13954e2`; the maintainer’s Phase 4 parity approval is pending; (a3) follows.
  **Salvage 2026-12-08 — visual layout repair:** the maintainer rejected the Phase 4 parity on the live layout, so the donor shell and page geometry are ported (fixed 80px header, full-bleed main, off-white footer, mobile drawer), the contact step-0 page matches the live picker/progress/sidebar with the shared form revealed after a service choice, the privacy list bullets and the kit mobile fit are restored, and the full-page parity fails above 1% with only the seeded listing-card and shared contact-schema masks; the checkpoint `b632151e` production image measures home/about/contact 0.000% and privacy 0.001–0.002% at 1280×720 and 390×844, and the final `f698ef8` image rerun keeps them. The a2 record stays as recorded. Delivered and review clean 2026-12-09: selecting a service scrolls the focused form under the fixed header and Cambiar servicio returns focus to the picker with the draft kept; the two read-only interaction tests and the failed-Alpine fallback test pass, and the full a2 gates pass on the final `f698ef8` production image (make check; make prod-local; the read-only set; the writable contact proof; the parity; the tenant lane; `quickscale status`). The recipient delta `9cf532a..f698ef8` is the reviewed salvage (checkpoint `b632151e` included).
  **Swap delivered 2026-12-09 (a3):** `~/code/bap-web` is the recipient on `migrate/v0.90.0` (`c26cc2e`; donor `main` merged `-s ours` as an ancestor at `4b87e9b`), and `~/code/bap-web-pre-v0.90` keeps the donor untouched at `956535a3`; `make check` (lint; 106 backend, 14 skipped, 2 deselected; 12 frontend) is green on the swapped checkout, `quickscale status` shows no drift, and the confirmed `quickscale update` passed, committing only refreshed `embedded_at` and `applied_at` stamps (`c26cc2e`). (b) the maintainer's deploy is next.
  **(b) develop deployed 2026-12-09** (agent, on the maintainer's request; record in the site's `CUTOVER.md` R0–R1, `d0b63f0`): a migrate rehearsal on a copy of the develop database failed with `InconsistentMigrationHistory` because the tool run had regenerated the project app's applied `properties/migrations/0001_initial.py`; the site restores the applied `0001` and adds `0004_propertylisting_slug_history` (`ca50f40`; upgraded schema equals a fresh install's). The five retired variables were re-set under their `QS_` names, `quickscale deploy railway` applied and read back the contract settings (Config File `None`), and the pushes `2735f0a..4b495da` to `develop` auto-deployed; `4b495da` also ships `frontend/public/images`, which the generated Dockerfile left out. Develop serves `4b495da` (pages, static images and security headers checked; the maintainer's contact submission delivered its email; `django_site` set). Production (b), the login check, the tested revert and (c) remain.
  **(b) production and (c) done 2026-12-09** (agent, on the maintainer's request; site `CUTOVER.md` R0–R3, `82c3c05`): production dumped, its history rehearsed on a copy (9 migrations; upgraded schema equals a fresh install's; listings and submissions kept), the five retired variables re-set under their `QS_` names, `quickscale deploy railway` applied and read back the contract settings (`93c7fadd`; Config File `None`), then `main` fast-forwarded `2735f0a..d0b63f0` and auto-deployed `2360a9bb`; `django_site` set to `buenosairesproperties.com`; served pages, images, sitemap and security headers checked on the custom domain. Develop login confirmed by the maintainer; the tested revert ran on develop (rollback to `4b495da` and forward, both serving). (c): the 12 catalog-seeded listings (with 48 images and 60 features) were deleted in one guarded transaction after a cascade review and a proven restore; agents, users, submissions, forms and organizations unchanged; the sitemap and listing URLs no longer serve them.
  **Closed 2026-12-09:** the maintainer confirmed production login and the contact POST (email delivered) and dropped the unused pre-v0.90 `bap_runtime` role on both databases. bap-web is live on `buenosairesproperties.com` at the site's `d0b63f0` (CI green on `main`), deployed with `quickscale deploy railway` and then `main` fast-forwarded; the site's `CUTOVER.md` (`8cafc93`) records the readbacks, variables, served pages, login, contact POST, the revert tested on develop and the (c) deletion. The two site fixes found in (b) are queued upstream in `roadmap-v91.md` (SA617 Dockerfile public output, SA618 applied project-app migrations), and the procedure carries the interim steps. SA397 consumes this evidence.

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
  **Candidate identity (retired v0.90 record).** Restamped 2026-12-07 so bap-web migrates on the
  post-stamp fixes: `0.90.0` = `4e54bdc6e0669502e85f01b24c21d83bbc166144` on `v90` (the orgs
  rejoin merge on top of the SA608 merge `56232315b`), local annotated tag (not pushed). `make check`
  passed on `dd3f37a28`; the SA608 merge after it changed tooling and docs only (no package source
  outside the `adaptive.rules.md` files). The release tier has **not** run on this stamp; it reruns
  here on the final tagged tree. Two `make build` runs from a clean checkout of the tag gave the same
  hashes: `quickscale` `a2993396266c5b478ef77c28f8a25dba0cfc2ce5536d8efcc105df60de2c9a41`
  (unchanged), `quickscale_cli` `3a5108f92a14b699896f1dbec13a8b4ec6ebba8856c032eecc79228896bef381`,
  `quickscale_core` `4f1edd7fae565f712021dc1d5e1f6308857b70da99fd2047cf502ce4eb92a70c` and
  `quickscale_ui` `930f00b88090a259cf8d4b8f0756234cc711b953c5783da6d743b75fad379691` (unchanged).
  The core wheel ships `quickscale_core.runtime.preflight` (`abf9556a7`) and the CLI the pre-upload
  vendor-credential refusal. The twelve seals `splits/<module>-module/0.90.0` resolve to analytics
  `265904c953ebf35dd94343f0f96d4c2a9ede37bf`, auth `f2a9796f602eb6f3e7e47dd6cbb9c43165dc6fb2`,
  backups `75943d83780be9790da93a8d1c054bb4b566433e`, billing
  `73690598fad6d8e6050ec41989320208cfcf9a08`, blog `853b0d630f2081547be12d0f732a714e1b8ec79c`,
  crm `22e328aeb5e50ad0520f7470dedacac84aa7d247`, forms `f4e8b4e93184f279d8392b71dcfb903b55881b4b`,
  listings `77a3cd2a5f400799602be43eb909f5ff09505bdc`, notifications
  `1974c79f2d62f8ebff09d4b2200eb179a6725748`, orgs `afa467973fb496140de1b7aadaccc1bcdf04f50b`
  (resealed 2026-12-07 for `84b6931e4`; the stale `7f6d23533` seal was deleted locally and on the
  remote), social `e65356cca8080c8dc0ff242602d3bc4260f9909e` and storage
  `553622115530fe5bae809ff99a3b5d696abc74a0`; `make check-module-seals VERSION=0.90.0` passed
  twelve of twelve after the reseal.
  **Previous stamp:** `ed98fbd28025593f3e78c5df25b752d79eae0010`, where the release tier passed
  (unscoped `make ci-e2e` on `7a3010c74` and `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on
  `ed98fbd28`), with `quickscale_cli` `97b72951aa7d1e1271c2d33f1611ad6e15e09727edb49a4102a07c33a3267d31`,
  `quickscale_core` `e1d3fe2deaf75fbb12b9e23fafe0c04aa3c0d77372636ad46eb642f09f4d996a` and the
  orgs seal `7f6d23533ba6789db7e65de23fb5cbbd890684af`. Its fresh all-module apply with no split-ref
  flag, the `c34c186a7` Phase 4b deployment (API-applied settings and both health probes) and the
  `ed98fbd28` sealed override-free apply and live same-server cross-database rehearsal passed;
  their logs are host-local and the record text is in git history. experto-ai-web is live on that
  stamp plus a core wheel rebuilt from `v90` and the fixed CLI; before publication it pins the
  restamped wheel set and CLI and re-proves the affected checks. Bind both site handoffs to the
  final stamp before publication, and restamp again (moving the local tag, republishing and
  resealing any changed module) if `v90` changes a package or module first.
  **Progress 2026-12-09 — release gate blocked by pre-existing findings.** The local `0.90.0`
  tag still resolves to `4e54bdc6e` while `v90` is `796c28a97` (68 commits, including the
  `quickscale_core` package-data change `b8f6fcbd3`), so the candidate is restamped after SA619,
  SA620 and SA621 land. `make quality` fails on `settings.py` (821 lines) and `orgs/admin.py`
  (810 lines), and `test_doc_phrasing` fails on `decisions.md` (1000 lines); the three prerequisite
  tasks own those fixes. The twelve `0.90.0` seals are fresh today; SA620 changes the orgs module,
  so follow the publish procedure's re-entry order: restamp the core tag; under the maintainer's
  approval, delete the stale local and remote `splits/orgs-module/0.90.0` seal tags (the seal tool
  refuses a moved tag); republish the orgs split branch and re-point the core tag after the rejoin;
  pass Phase 4a/4b against the branches before resealing; reseal the republished orgs split; verify
  the seals and the override-free candidate; run the release tier and the installed-candidate
  verification on the final tagged tree; then publish. The orgs deletion, republish and reseal are
  the maintainer's operator gate. The joined tree after SA619–SA621 must also pass the unmodified
  `make check` before the restamp; the per-task gates are focused evidence, not waivers.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the actual tag candidate
  passes installed and generated behavior, the normal promotion verifies TestPyPI, and the Phase 7
  live closeout matches every expected release file on both indexes (PyPI alone only on the
  documented production-only route).
  **Dependencies:** SA619, SA620, SA621 (SA395 and SA396 landed). **Sizing:** release mechanics only. **Gate:** release tier.
  **Audit** `independently-rebuilt-release-candidates`. why → finish-line goal 2

### Track 2 — Faster local gates

- [x] **SA603 — Restore a green `make check` and fix the gate-suite slowdown. Tier 2-fast, Track 2.**

- [x] **SA604 — Run the `make check` gates concurrently. Tier 2-fast, Track 2.**

- [x] **SA607 — Run the unit-test sections concurrently. Tier 2-fast, Track 2.**

- [x] **SA605 — Cache the verified Trivy download. Tier 2-fast, Track 2.**

- [x] **SA608 — Add a change-aware `make check-fast` for the inner loop. Tier 2-full, Track 3.**

- [x] **SA609 — Stop `make ci` re-running its own harness suite serially. Tier 1, Track 2.**

- [x] **SA610 — Split the two unit test files that `loadfile` pins. Tier 1, Track 4.**

- [x] **SA611 — Compare module seal trees without a subtree split. Tier 2-fast, Track 3.**

- [x] **SA612 — Split the pinned CLI E2E development-workflow class. Tier 2-fast, Track 4.**

- [x] **SA613 — Overlap the `test-cov` phases. Tier 2-fast, Track 2.**

- [x] **SA614 — Run the orgs integration suite on several workers. Tier 2-fast, Track 3.**

- [x] **SA615a — Record both stage failures for `make retry`. Tier 2-fast, Track 2.**

- [x] **SA615 — Run the coverage and integration stages of `make ci` at once. Tier 2-full, Track 2.**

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
- Orgs' four-worker integration run can leave a worker database behind when a threaded test still holds a session at teardown; pytest-django reports the failed `DROP DATABASE` as a warning and the run passes. (found in SA614)
- `make quality` fails on `quickscale_core/src/quickscale_core/runtime/settings.py` (821 lines) and `quickscale_modules/orgs/src/quickscale_modules_orgs/admin.py` (810 lines); SA619 and SA620 own the restores before SA397. (found in SA615a)
- `docs/technical/decisions.md` is at the 1000-line authoritative-doc cap; SA621 splits it before SA397. (found in SA615a)
- `quickscale_cli/tests/utils/test_compose_namespace_recovery.py::test_startup_binding_survives_parent_exit_under_a_changed_namespace` assumes port 8000 is free and fails while another project publishes it; make the fixture pick a free port or document the requirement. (found in SA615a)
- `scripts/test_ci_local_parallel.py::test_signals_in_serial_foreground_mode_do_not_use_worker_trap[TERM]` is flaky under load: it reported the lint worker alive after SIGTERM in the aggregate run and passed alone on retry; harden the death wait or mark it load-sensitive. (found in SA615a)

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
- Hosted CI still duplicates harness suites: `ci.yml` runs `make test-integration-worker-pool` and `make test-ci-local-parallel` in its `test` job, which depends on the separate `check-gate-suites` job, and `publish.yml` runs `make test-integration-worker-pool` after `make check-gate-suites` in the same job. (found in SA609)
- A relative `scripts/test_e2e.sh` invocation fails before sourcing the lane helpers when `CDPATH` contains the repo root, because the script-directory lookup runs `cd` before `pwd`; the lookup predates SA612 and the retained lock path no longer depends on it. (found in SA612)
- When an interrupted overlapped `make ci` stage's leader exits first, the cleanup tracks only the leader, so its descendant test processes can outlive the handler and lose their handoff and stage logs; track each stage's process group (`kill -- -PGID`, `pgrep -g`) and add an after-leader-exit control. Deferred by the 2026-12-08 triage. (found in SA615)
- A paired retry does not record a coverage failure discovered during its replay; the next full stage run records it. (found in SA615)
- An interrupted paired retry restores the pre-retry record; a concurrent writer during the retry is outside its supported actors. (found in SA615)
- `scripts/test_e2e_parallel.py::test_memory_guard_can_be_disabled` observed one active E2E lane instead of two under the full `make ci` static aggregate; it passed alone on the task tree and on `v90`. Harden the overlap wait or mark it load-sensitive. (found in SA615)
- The `sa391b-island-review` contract content check still names the retired SPA entry `frontend/src/main.tsx`; the migrated project resolves module-island dependencies through the surviving `frontend/src/alpine.ts` entry, so `quickscale status` keeps reporting the recorded step. (found in SA396)
- The failed-Alpine fallback detects a missing Alpine bundle, not a failed boot of a loaded bundle, so a failed boot script leaves the contact form cloaked and the mobile menu inert; a failed bundle load recovers. (found in SA396)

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
