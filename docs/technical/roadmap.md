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
  append-only step additions to `project_contract.yml` are serialized at merge (rebase on `v91`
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
| D2 (A) · Project recovery | Apply, update, remove and deploy share locked admission against unfinished work. Each operation keeps its own recovery record and continuation rules. Reaffirmed 2026-12-13 (user decision): no shared recovery record is promoted with SA514's descriptor migration. |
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
| SA538 | Preserve Billing provider failure classification | 4 | — | Optional |
| SA540 | Bind Social cache fill to publication generation | 4 | — | Optional |
| SA541 | Prove disabled provider projections on a configured profile | 4 | — | Optional |
| SA554 | Keep enhanced Blog taxonomy navigation and its metadata in sync | 4 | — | Optional |
| SA564 | Check post-redirect-get at its shared behavior boundary | 4 | — | Optional |
| SA567 | Classify Social public pages in both runtime modes | 4 | — | Optional |
| SA527 | Scope profile saves to user-editable fields | 2 | — | Optional |
| SA536 | Exclude anonymous Auth utility pages from search indexing | 2 | — | Optional |
| SA569 | Retain provider configuration through module disable | 4 | SA541 | Optional |
| SA557 | Apply direct typed snapshot reads where rule 42 governs | 4 | SA569 | Optional |
| SA570 | Replace stale adoption witnesses without rewriting history | 1 | — | Optional |
| SA571 | Validate adopted package proof against the effective pin | 1 | SA570 | Optional |
| QST27 | Bound contract steps to declared ownership zones | 1 | — | Optional |
| SA574 | Verify a backend’s zero-send result is a delivery failure | 4 | SA569 | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 4 | — | Optional |
| SA616 | Derive the PostHog CSP origins from the configured host, with no fallback | 4 | — | Optional |
| SA627 | Add an optional signed time token to Forms submissions | 4 | — | Optional |
| SA628 | Add an optional proof-of-work check to Forms submissions | 4 | SA627 | Optional |
| SA617 | Ship the whole frontend build output in the production image | 1 | — | Optional |
| SA618 | Keep a project app's applied migrations through the website migration | 1 | — | Optional |
| QST18 | Key contract steps by release version | 1 | — | Optional |
| QST19 | Replace the history-walking vintage gate with diff checks | 1 | QST18 | Optional |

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
| 1 | — | — | SA570 → QST27 → SA571 → SA617 → SA618 → QST18 → QST19 |
| 2 | — | — | SA527 → SA536 |
| 3 | — | — | SA523 → SA525 → SA524 → SA445 → SA457 → SA446 |
| 4 | — | — | SA540 → SA538 → SA541 → SA554 → SA564 → SA567 → SA569 → SA557 → SA574 → SA576 → SA616 → SA627 → SA628 |

```text
         Before migration                Before publication     After release
Track 1: — ► — ► SA570 → QST27 … QST19
Track 2: — ► — ► SA527 → SA536
Track 3: — ► — ► SA523 → SA525 … SA446
Track 4: — ► — ► SA540 → SA538 … SA628
Next ready work: SA527 (Track 2)
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA570 | in progress in `quickscale-wt-track1` (uncommitted on `1ff8ca1e6`) | yes: triage recorded 2026-12-15 | task tier + vintage gate | after a clean review of the tree against `1ff8ca1e6`, serialized queue | — |
| 2 | SA527 | yes: no open dependency | yes: v0.90 is published | task tier | into `v91` after review, serialized queue | — |
| 3 | SA523 | in progress in `quickscale-wt-track3` (dirty tree) | yes: v0.90 is published | task tier | into `v91` after review, serialized queue | — |
| 4 | SA540 | in progress in `quickscale-wt-track4` (dirty tree) | yes: triage recorded 2026-12-15 | task tier | after a clean review of `65994de2a..HEAD`, serialized queue | — |


### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. The archive, schema and replay fence is the writer authority fencing watch under Deferred and monitored. |
| `upgrade-path-manual-ledger` · Generated-project upgrades | Expire obsolete active predicates in SA488 and SA570 without altering historical IDs. |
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
  module behavior, conventions and release/CI proof. Track 3 owns project operation admission, CLI
  apply and deploy workflow, and DR internals after release. Track 4 owns Forms, CRM, Billing, Blog,
  Social and Notifications module behavior.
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

- [ ] **SA570 — Replace stale adoption witnesses without rewriting history. Tier 2-full, Track 1.**
  After release. **Ownership** adoption checks and module witness evidence. **Scope and acceptance**
  Keep prior IDs and their recorded evidence readable. Where the witness changes a check,
  target or class, issue a new ID under the locked identity rule and prove the transition for
  an already-adopted project. Use the active window and behavior witnesses to replace
  overlapping finalizer text checks without admitting a stale release, including the kit step that
  witnesses only `*KIT_APPS`. Exercise older installed fixtures and idempotent status.
  **Audit** `upgrade-path-manual-ledger` arch `ui-contract-not-kit-surface-bound`. **Dependencies** none.
  **Progress** checkpoint `8423c39f8b61b488bfa67c7b00d47fdb8229e975`, kept on local branch `sa570-checkpoint`; on 2026-12-15 `wt-track1` was reset to `v91` `1ff8ca1e6` with the checkpoint's SA570 changes staged (25 files) and the post-triage deletion in progress unstaged. Checkpoint red: `make check-change T=quickscale_cli/tests/test_contract_witness_replacement.py` pre-existing base failures only (generator manifest parity 3, website-migration source versions 3, gate-suite environment/release-lane tests 2, Bandit B506 untouched `_remove_recovery.py`, website-migration smoke, quality 6 fail-column; focused tests 99 passed); two delivery cycles without a clean review round.
  **Triage (2026-12-15, user):** dropped both apply-preflight criteria (explicit-wheelhouse root-range and same-filename byte-conflict refusal before preparation; implicit-wheelhouse kit fallback) by removing the dependency prediction instead of extending it. Over-prediction is safe: a refusing sync aborts with the apply-recovery resume pointer, and the post-write adoption gate stops a plain run before the destructive phase, recording nothing. A review finding that the preflight does not predict a sync refusal is not a closure criterion. The split-ref fixture note stays a deferred lead.
  **Closure criteria**
  - Both apply preflights pass `declared_manifest_dependencies` of the apply modules' shipped manifests, gated only by whether the run reaches dependency sync; delete the wheelhouse, root-pyproject and embedded-manifest prediction from `_context_contract.py` and the tests that pin it.
  - Controls: a kit step deferred and recorded after real sync with `QS_LOCAL_WHEELHOUSE` unset; a refusing explicit wheelhouse aborts with a resume pointer and records nothing.
  **Resume** Read `git log -1 8423c39f8b61b488bfa67c7b00d47fdb8229e975` first. User triage recorded 2026-12-15; this is the one post-triage cycle. The next delivery reviews the `wt-track1` tree (staged and unstaged) against `1ff8ca1e6` as one delta. **Sizing** Tier 2-full; no split (checkpoint 25 files, 3,391 insertions/399 deletions; remaining work is a deletion in `_context_contract.py`, `apply_command.py` and `quickscale_cli/tests/test_contract_witness_replacement.py`); base is `v91` `1ff8ca1e6`, so the earlier base-sync merges `3e82f1204` and `6172f4083` are no longer on the branch (they remain in `sa570-checkpoint`).

- [ ] **QST27 — Bound contract steps to declared ownership zones. Tier 2-fast, Track 1.**
  After release. **Problem** 166 of 224 contract steps are manual, and 165 of those are `contains`
  text checks, often on QuickScale policy emitted into project-owned files (`{package}/settings/`,
  launchers, theme source) or on embedded module source. The
  [count to watch](project_migration_procedure.md#7-count-to-watch) targets zero.
  **Scope** Land the ownership-zones decision in `decisions.md`:
  - QuickScale-owned behavior lives in an installed package and needs no step.
  - QuickScale never rewrites project-owned code and checks it only where it wires a contract seam.
  - A contract seam has one check. It is a package API call, a schema-validated `quickscale.yml` key,
    a hash-tracked managed file or a marker-paired managed region (`project_blocks.py`). Name it
    "contract seam" to keep it apart from the test seam of §Split-Facade Seams.
  - A step checks that a seam exists, never the policy behind it. No new manual step carries
    QuickScale policy, and none text-checks embedded module source.
  - Embedded module trees (git-subtree copies) are QuickScale-owned and reach a project through
    `quickscale update`. A real local edit is upstreamed (`quickscale push --module`) or
    re-expressed in project-owned code, never kept as a divergent copy
    ([module divergence rule](project_migration_procedure.md#1-binding-rules)).
  - Theme scaffolding stays project-owned (§Themes — generator templates). Anything QuickScale
    needs from it ships as a managed seam file, like `frontend/src/quickscaleSeam.d.ts`. Manual
    theme adoption checks only the seam it wires.
  - Link the decision from §Generated-File Ownership, which classifies emitted files by migration
    path, not upgrade ownership.
  **Script** A script over `project_contract.yml` classifies each active step as
  package, contract seam, managed file or region, or project-owned, reports `informational` steps
  apart, and lists each policy-in-project-file step with the seam that would retire it. No step is
  retired here. **Files** `scripts/contract_step_zones.py` (new), `docs/technical/decisions.md`.
  **Dependencies** none.

- [ ] **SA571 — Validate adopted package proof against the effective pin. Tier 2-full, Track 1.**
  After release. **Ownership** package adoption classifier and status view. **Scope and acceptance**
  Re-adjudicate active package proof from the authoritative installed support and lock state. Test a
  supported upgrade, a downgraded package and a partial project install. Preserve recorded history.
  **Audit** A `package-proof-reads-core-pin-only`,`package-step-pin-not-self-satisfying`.
  **Dependencies** SA570.
  Define the proof from the declared version bounds, effective resolved lock entries, and
  installed distribution metadata for core and UI. Test a mismatch in each source and a missing
  distribution. An unsupported or incomplete install must leave current adoption proof unsatisfied.

- [ ] **SA617 — Ship the whole frontend build output in the production image. Tier 2-full, Track 1.**
  After release. **Problem** (measured 2026-12-09 on bap-web develop): the generated
  `Dockerfile.j2` (showcase_react block) copies only `static/frontend/assets`, `favicon.svg` and
  `.vite` from the `frontend-builder` stage. Vite copies everything under `frontend/public/` into
  that output root, so any other public file (images, extra icons, fonts, manifests) is missing from
  the production image and serves 404, while styles and scripts work. Two migrated sites hit it:
  experto-ai-web carries a hand-added `images` COPY line, and bap-web added the same line in
  `4b495da` after its logo and hero images 404ed on Railway. **Scope** Copy the whole build output
  directory in one step, so `frontend/public/` reaches `collectstatic` without a per-folder list,
  and give existing projects the change through the generated-project contract (a step that
  recognises the sites' hand-added lines as satisfying it, so `quickscale update` neither conflicts
  nor duplicates them). **Files** `quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2`,
  the project contract step, generator and contract tests. **Acceptance** A generated showcase_react project
  with a file under `frontend/public/images/` builds a production image whose `staticfiles/`
  holds it, and `make prod-local` serves it 200; the experto-ai-web and bap-web Dockerfiles pass the
  contract check unchanged. **Dependencies** none. **Gate** Task tier and the vintage gate.

- [ ] **SA618 — Keep a project app's applied migrations through the website migration. Tier 2-full, Track 1. Plan first.**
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
  tier and the website-migration suite.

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
`decisions.md`. If QST18 lands before SA570, rescope SA570's new-ID work to a new step in the
current release file.

- [ ] **QST18 — Key contract steps by release version. Tier 2-full, Track 1. Plan first.**
  After release. **Problem** A project's adoption state is a list of step IDs
  (`.quickscale/state.yml` `project.adopted_contract_steps`), and every step needs a globally
  unique ID that no earlier revision used. Keeping that guarantee is what makes the vintage gate
  large and slow. **Scope** (1) Split the declaration into one append-only file per release,
  `quickscale_core/src/quickscale_core/data/contract_steps/<major.minor.patch>.yml`. A step's
  identity is `<release>/<name>`, where the name is unique only inside its file. The top-level
  `*_since` boundary keys and `railway` stay in a small index file. (2) Fold the module
  `contract_vintage` blocks into the same release files, tagged with their module. Modules are
  pinned in lockstep with core. (3) Add `contract_version` to the project state: the release up to
  which every applicable step is adopted. Pending steps are those in release files after
  `contract_version`, up to the installed QuickScale version, filtered by the project's modules.
  Keep per-step records only for partly adopted releases. The installed pin alone never advances
  `contract_version`: manual steps still need their checks or the operator's confirmation, as today.
  (4) Read legacy state: a project with `adopted_contract_steps` gets `contract_version` set to the
  highest release whose steps it has fully recorded, mapping old IDs through each step's `minimum`.
  Keep old IDs readable as aliases; nothing rewrites recorded history. (5) Move `apply`, `update`,
  `status`, `deploy railway` and `--confirm-contract-adoption` to the version-keyed reader.
  **Files** `project_contract.yml` and its loader, `manifest/schema.py`,
  `schema/state_schema.py`, `project_state_manager.py`, `contracts/adoption_verification.py`,
  `quickscale_cli/.../commands/contract_vintage.py`, `_contract_vintage_support.py`, `_state.py`,
  `_status_diagnostics.py`, the four module manifests and their bundled snapshots, focused tests
  and `docs/technical/decisions.md`. Leave the vintage gate in place; QST19 replaces it.
  **Acceptance** The step set loaded from the release files equals today's 206 steps plus the
  module vintages, in the same order. A fixture generated at 0.89 and one at 0.90 (reuse SA573's
  migrated fixtures) show the same pending steps through the old reader and the new one. A legacy
  state file is upgraded without losing an ID. Bumping only the installed pin leaves manual steps
  pending. A partly adopted release stays pending with the missing steps named. `status` is
  idempotent. **Dependencies** none (the 0.90.0 floor is landed, so release files start at
  0.89.0 at most). **Gate** Task tier and the vintage gate.
  why → user decision 2026-12-11, `upgrade-path-manual-ledger`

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
  (c) Point the rename-projection parity test back at the vintage gate if you want it covered
  again, or leave it on `check-migration-freeze`.
  (d) Delete or rewrite `test_repository_head_range_is_clean` and its 1200 s bound: the diff gate
  needs no long-range guard.
  (e) The commit touches `.github/workflows/` and `scripts/gate_registry.json`, so its message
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
  `scripts/sync_ci_gate_jobs.py --check` is clean. **Dependencies** QST18. **Gate** Task
  tier and the replaced gate on `v91`, locally and on the hosted runner.
  why → the per-commit history walk ran for hours on 0.89..0.90 and was removed from hosted CI
  for the 0.90.0 release

### Track 2 — Module service, model behavior and convention gates

#### Post-release audit work

- [x] **SA555 — Use the kit controls for VIEW-AS. Tier 2-full, Track 2.**

- [x] **SA568 — Give account paths one effective owner. Tier 2-full, Track 2.**

- [ ] **SA527 — Scope profile saves to user-editable fields. Tier 2-full, Track 2.**
  After release. **Ownership** auth profile form and save path. **Scope and acceptance** Write only
  profile fields and preserve concurrent authoritative account changes. Exercise a stale form
  instance and normal profile refresh.
  **Audit** `auth-profile-stale-user-write`. **Dependencies** none.
  Use the profile form’s declared editable fields as the write set. Verify two saves from a
  stale form instance with an authoritative account field changed by a concurrent writer.
  **Threat model:** interruption at any step then a re-run (a profile save killed before or after its single SQL update leaves either the previous account row or only the declared profile fields changed; a retry rechecks the account at the write boundary and reapplies only the declared profile fields on an existing active row, otherwise making no write); concurrent actors are the authenticated account owner submitting the profile form and another writer changing authoritative account fields on the same User row (deactivation or anonymization, password reset, email or username change), plus two profile saves from stale form instances. Out of scope: concurrent edits to the same editable name fields (ordinary last-write-wins) and non-PostgreSQL storage.
  **Plan** (planning cycle, no product code). **Files** `quickscale_modules/auth/src/quickscale_modules_auth/forms.py`, `quickscale_modules/auth/src/quickscale_modules_auth/_profile_views.py`, `quickscale_modules/auth/tests/test_forms.py`, `quickscale_modules/auth/tests/test_views.py`, `quickscale_modules/auth/README.md`, plus delivery reconciliation `docs/others/tech-audit.md`, `docs/technical/roadmap.md` and `CHANGELOG.md`. **Step 1 — scoped profile write boundary.** In `forms.py` override `ProfileUpdateForm.save(commit=True)` so the write set is `list(self.Meta.fields)` (`first_name`, `last_name`): apply the validated form data, issue one SQL update on the model queryset filtered by `pk=self.instance.pk` and `is_active=True` setting only those declared model fields (no full-row `instance.save()`), reject with a non-field `ValidationError` and no write when the row is missing or no longer active, and refresh `self.instance` from the database; `commit=False`, the declared field set and the email exclusion stay unchanged. **Step 2 — view refusal.** In `_profile_views.py` save the form inside `ProfileUpdateView.form_valid`, turn a save `ValidationError` into a non-field form error and return `form_invalid` without a success message, and keep the success message and redirect only for a committed write; keep `ProfileView`, URL names and templates unchanged. **Step 3 — controls.** In `test_forms.py` prove the declared field set is the write set; a stale form instance saving on an active row after an authoritative concurrent change to the password hash, email or username writes only the declared name fields and preserves the changed fields, and two saves from stale form instances preserve that authoritative field; a plain deactivated row at the write boundary refuses with a `ValidationError` and no write while leaving the row unchanged; an anonymized row refuses with no write while keeping its entire scrubbed state (blank names, deleted address, unusable password and inactive state); a missing row refuses with no row created; and normal save and email exclusion still hold. Add persistence-boundary controls through the real form save and PostgreSQL: aborting the write before commit (a real transaction rollback after the save statement) leaves the row unchanged and a resubmission writes only the declared name fields on an active row, while a committed write whose response is lost followed by resubmission leaves only the permitted fields changed, and a resubmission after the account is deactivated makes no write. In `test_views.py` prove the profile POST and normal profile refresh show the saved names, a deactivated row between request load and write returns the form error with no name write or overwrite, and a controlled concurrent writer (PostgreSQL `transaction=True`, threads and `Event` coordination, the real view, form and database, no stubbed save) changing an active row's authoritative field while a stale profile save is paused preserves it through two saves. **Step 4 — guidance and delivery reconciliation.** In `README.md` state that profile edit writes only its declared name fields and refuses a deactivated account; reconcile `auth-profile-stale-user-write` in `docs/others/tech-audit.md` (items JSON status/last_verified/verification_basis, open severity totals, summary table, finding line and reconciliation log), add one v0.91 `CHANGELOG.md` bullet (no ticket id), close SA527 in `docs/technical/roadmap.md` (`- [x]`, collapse the body, remove its schedule row, no dependency edge to drop), run the declared roadmap sync/check/sync-check/check-audits/check-ids commands and their controls, and run the task-tier gate (`make check-task`) plus focused auth controls. **Stop** if the scoped write needs a schema migration, new dependency, public API/URL/template change, contract step or generated-project template edit; if a declared editable field cannot be mapped to a model column; if a control can pass only by stubbing the form write or view boundary instead of the real save path; if correctness needs an actor beyond the Threat model; or if the work exceeds the slice size.

- [ ] **SA536 — Exclude anonymous Auth utility pages from search indexing. Tier 2-full, Track 2.**
  After release. **Ownership** auth templates and kit/auth metadata adapter.
  **Scope and acceptance** Serve titles and explicit noindex on anonymous sign-in, sign-up and
  recovery pages. Exercise the routes and verify public landing metadata and normal account
  navigation. **Decision** D7.
  **Audit** `public-page-seo-head`. **Dependencies** none.
  Enumerate sign-in, sign-up and each supported recovery route from the effective Auth resolver.

#### Release tooling

- [x] **QST22 — Give each published package a PyPI-ready README. Tier 2-fast, Track 2.**

#### Validation tier targets

Each validation tier has one make target with the tier's name: `check-change`, `check-task` and
`check-release`. The tiers validate the tree only. Seal freshness is a publish step, not a
validation lane, and neither is the pre-tag check `make release-tag-check` (from `v90`), which asks
"may this commit be tagged now?". The intake, validation policy and publish procedure point at the
tier targets. Repository gates keep their own targets: grouping them is out of scope.

- [x] **QST20 — Add one make target per validation tier. Tier 2-full, Track 2.**

- [x] **QST21 — Point the intake and docs at the tier targets and retire the legacy closeout target. Tier 2-full, Track 2.**

#### Roadmap tooling and ticket-ID sweep

Emitted ticket-ID cleanup
stays deferred to N11 without changing the vintage gate or adding an adoption step for
comment-only changes. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. Each track is checked
against its integration branch and by inspecting its working tree.

### Track 3 — Lifecycle, DR and CLI contracts

#### Post-release audit work

- [x] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**

- [x] **SA514 — Use named apply descriptors for the remaining stages. Tier 2-full, Track 3.**

- [x] **QST23 — Recover ambiguous Railway deploy submission after interrupted apply. Tier 2-full, Track 3.**

- [x] **SA522 — Separate artifact validation from restore ownership. Tier 2-full, Track 3.**

- [x] **SA519 — Use a single owned outcome for scheduled snapshot capture. Tier 2-full, Track 3.**

- [ ] **SA523 — Rehearse exclusive backup maintenance and interrupted cleanup. Tier 2-full, Track 3.**
  After release. **Ownership** existing lifecycle admission and scratch backup fixtures.
  **Scope and acceptance** Identify every prune, pin/unpin and restore-source entry point and the
  shared maintenance boundary that all participating processes can verify for the same
  backup catalog or store. Include a restore to another destination that uses the same source
  backup. Rehearse overlapping commands in separate processes and a failed remote deletion with
  fake storage. Prove the losing command makes no changes, a successful pin survives cleanup,
  and retry preserves the last recoverable copy. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** none.
  Deliver a scratch harness and a written handoff naming the canonical source identity
  and the command entry points. Record a refusal outcome for paths that cannot prove the
  same boundary, including cross-target restores that share the catalog.
  **Threat model:** interruption at any step then a re-run, including a prune interrupted after a partial remote deletion; overlapping prune, pin/unpin and restore-source commands in separate processes against one backup catalog or store, including a restore to another destination using the same source backup and a cross-target restore that shares the catalog. Out of scope: concurrent per-artifact claims (D5 does not adopt them), and processes that address a different catalog/store and cannot prove the same boundary (they refuse with a recorded outcome rather than coordinating).
  **Plan** (planning cycle, no product code). **Files** `quickscale_core/src/quickscale_core/dr_engine/_lock.py`, `quickscale_core/src/quickscale_core/dr_engine/_prune.py`, `quickscale_core/src/quickscale_core/dr_engine/_report.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_core/tests/test_dr_engine_lock.py`, `quickscale_core/tests/test_dr_engine_orchestration.py`, `quickscale_core/tests/test_dr_engine_orchestration_a2b.py`, `quickscale_core/tests/test_dr_engine_orchestration_a3.py`, `quickscale_modules/backups/tests/test_maintenance_rehearsal.py` (new scratch harness), `quickscale_modules/backups/tests/test_services.py`, `docs/deployment/railway-operations.md`, `quickscale_modules/backups/README.md`, `docs/technical/module_architecture.md`, `docs/technical/roadmap.md`, `docs/others/tech-audit.md`, `CHANGELOG.md`. **Step 1 — shared boundary and canonical identity.** Reuse the existing lifecycle admission rather than adding a second lock: the shared maintenance boundary for one backup catalog/store is the single session-level PostgreSQL advisory lock in the catalog database under the existing `quickscale.lifecycle` namespace/keyed by database name (existing file-lease fallback and live legacy-lease refusal for non-PostgreSQL), so prune, pin/unpin, restore, purge and media sync all contend on it. Add a catalog-maintenance lease constructor in `_lock.py` that resolves the canonical catalog identity from the default connection settings using the existing normalized non-secret identity (`engine`, lowercased `host`, defaulted `port`, `name`, matching the artifact `source_database_identity` rules), refuses with a fixed `BackupConfigurationError` when that identity is missing or ambiguous, opens the direct session from the default catalog connection settings (not a privileged maintenance credential, keeping prune allowed in the serving admin dispatch), and preserves the busy refusal outcome (extend its wording to name backup maintenance and update bounded tests). The canonical source identity of an artifact remains its recorded `source_database_identity`, verified by the existing identity/declared-source rules; the catalog identity is the boundary key. **Step 2 — prune.** In `_prune.py`, `prune_expired_backups` acquires the boundary before its retained-recovery and pin/eligibility reads and holds it through every deletion and catalog status write for both real and dry-run runs (dry-run still writes nothing), so a pin or restore that completed first is observed and a losing prune is refused before any read-dependent change; split direct `delete_artifact_files` (admin/service deletion) to take the boundary while the prune loop uses an internal already-held helper so no nested lease is taken. **Step 3 — pin/unpin.** In `_report.py`, `set_backup_snapshot_rollback_pin` and `clear_backup_snapshot_rollback_pin` acquire the boundary around the snapshot read, validation and save; a pin that wins before prune is visible inside prune's boundary and survives cleanup, a pin that loses to a held boundary is refused with no row, pin-field or file change, and pinning after deletion keeps the existing deleted refusal. **Step 4 — restore source use.** In `_restore.py`, a non-dry-run `restore_backup_source` acquires the boundary before resolving or materializing the source and holds it through execution and artifact metadata persistence, threading the held lease into `_execute_restore_for_resolved_source` (keeping inner acquisition for callers that enter there directly, such as admin uploads, and moving it ahead of source validation and the stable-archive copy); dry-run keeps its documented no-lease path and the existing `BackupLockReleaseError` warning contract is preserved. Recorded `source_database_identity` plus catalog identity and the existing `QS_BACKUPS_SOURCE_DB_URL` or source-lost proof remain the source boundary proof: a cross-target restore sharing the catalog holds the same catalog boundary and a loser is refused busy with no changes, while a path whose source or catalog identity cannot be proven (missing/malformed recorded identity, mismatched declaration, missing canonical catalog identity) refuses before any destructive step with that refusal outcome recorded. **Step 5 — scratch rehearsal harness.** Add `quickscale_modules/backups/tests/test_maintenance_rehearsal.py` as a PostgreSQL integration harness that creates scratch databases (reusing the drill-environment/`_run_django` helpers from `test_restore_drill.py` or a shared scratch helper) and runs real `quickscale_backups_prune`, `quickscale_backups_pin` and `quickscale_backups_restore` commands in separate child processes with deterministic marker/DB synchronization (no sleeps) and a fake remote deleter injected in the prune child (patching the S3 delete key path to record attempted keys and fail a chosen key): (a) a prune paused inside fake remote deletion while holding the boundary overlaps a pin command in another process — pin exits with the busy refusal and leaves snapshot rows, pin fields, local files and remote objects unchanged, then the released prune completes; (b) an expired pinned snapshot plus an expired unpinned snapshot — a successful pin command runs before prune, prune deletes only the unpinned point and keeps the pinned snapshot, dump, files and checksum; (c) a failed remote deletion after earlier keys/progress — prune exits nonzero without marking the affected snapshot deleted, keeps the newest complete snapshot and its dump bytes/checksum readable, and a retry under the boundary deletes the expired point while preserving that last recoverable copy; (d) overlapping restore-source commands and a cross-target restore sharing the catalog — an overlapping command is refused with no target or catalog change, a cross-target restore using the same source backup contends on the same catalog boundary, and an unprovable source/catalog path refuses before mutation with the unchanged target recorded as the refusal outcome. **Step 6 — written handoff.** In `docs/deployment/railway-operations.md`, add the maintenance-boundary handoff naming the canonical source identity (artifact `source_database_identity` and normalized catalog database identity), the shared boundary and its lock/lease semantics, every prune, pin/unpin and restore-source entry point with its eligibility checks and boundary ownership (management commands, admin views/actions/background dispatch, CLI DR capture/execute/media/pin path, adapter functions, post-capture prune, scheduled retention, direct admin/service artifact deletion, and cross-target copy/saved-report/source-lost restores), the refusal outcomes for paths that cannot prove the same boundary including cross-target restores that share the catalog, the D5 exclusive-maintenance model (no per-artifact claims), and the rehearsal command `make test-integration MODULE=backups K=maintenance_rehearsal`; add a behavior pointer in `quickscale_modules/backups/README.md` and one invariant bullet in `docs/technical/module_architecture.md` without duplicating the operator sequence. **Step 7 — delivery reconciliation.** Keep audit `backup-prune-races-rollback-pin` open for the enforcement slice and add a **Progress** reconciliation-log entry without changing open counts; add one v0.91 `CHANGELOG.md` bullet (no ticket id, observable behavior, at most two sentences); close SA523 `[x]`, collapse it to its title, delete its body, remove its schedule row and SA524's dependency edge on it, run the declared sync and roadmap checks, and run the task-tier gate. **Tests** core unit controls for canonical catalog identity normalization and missing/ambiguous refusal, catalog lease contention with `lifecycle_lease` and across host spellings, prune/pin/restore boundary acquisition and busy refusal (adjusting bounded pure-mock orchestration tests to inject the boundary), no nested lease on orphan deletion, dry-run preservation and the restore release-warning contract; the new scratch harness scenarios above prove loser-no-change, pin-survives-cleanup, failed-remote-delete retry preserving the last recoverable copy and cross-target refusal outcomes through real commands; keep `test_dr_engine_lock`, the orchestration suites, `test_lifecycle_advisory_lock`, `test_maintenance_boundary`, `test_services`, `test_persistence`, `test_restore_command`, `test_restore_drill`, the backups integration suite (`make test-integration MODULE=backups`), core unit tests (`make test-unit -- --core` or the focused owning suite), `make check QUIET=1`, and the declared roadmap commands/tests green. **Stop** if the boundary needs a schema migration, new dependency or new public CLI/API contract; if an existing supported restore path (saved-report, source-lost or cross-database copy) would become a refusal beyond the recorded boundary/identity refusals instead of keeping its current contract; if the rehearsal needs Docker/e2e or a non-PostgreSQL server rather than the backups PostgreSQL integration profile; if the harness can pass only through a boundary stub instead of the real command entry points; or if the work exceeds the slice size or adds an actor beyond the threat model above.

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
  (B) remaining readers and the exceptions: `quickscale_core/src/quickscale_core/dr_engine/_cross_database.py`, `quickscale_core/src/quickscale_core/dr_engine/_lock.py`, `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py`, `scripts/module_conventions/rules_identity.py`.
  **Dependencies** none (after SA523–SA525 on the restore command). why → coherence `core-module-name-references`

### Track 4 — Embedded module behavior

#### Post-release audit work



- [x] **SA534 — Validate CRM nested notes before merging parent context. Tier 2-full, Track 4.**

- [x] **SA535 — Classify the public Billing pricing page through the kit. Tier 2-full, Track 4.**

- [x] **SA537 — Wire the Stripe portal and confirmed cancellation in Billing. Tier 2-full, Track 4.**

- [ ] **SA538 — Preserve Billing provider failure classification. Tier 2-full, Track 4.**
  After release. **Ownership** Billing webhook ingress. **Scope and acceptance** Reuse the adapter
  error boundary. Test invalid input, transient provider failure and valid retry without changing
  signature handling or event idempotence.
  **Audit** T `billing-webhook-retry-error-class`. **Dependencies** none.

- [x] **SA539 — Protect media writes when a Blog insert fails. Tier 2-full, Track 4.**

- [x] **QST26 — Complete deferred Blog media upload safety controls. Tier 2-full, Track 4.**

- [ ] **SA540 — Bind Social cache fill to publication generation. Tier 2-full, Track 4.**
  After release. **Ownership** Social service cache and model invalidation boundary. **Scope and
  acceptance** Capture the cache generation before querying and reject an older generation after
  withdrawal. Exercise controlled concurrent fill and publication without changing authorization.
  **Audit** T `social-cache-stale-refill-after-unpublish`. **Dependencies** none.
  Prove a stale fill cannot publish after invalidation and a new fill using the
  current generation still caches. Exercise the cache backend semantics used by the fixture.
  **Threat model:** interruption at any step then a re-run (a fill killed before or after its single cache write leaves either the previous entry or a complete current entry, and a retried publication write repeats its on-commit delete); concurrent actors are public cache-fill readers sharing the configured cache and database (threads or worker processes) and a publication-state write through `SocialLink`/`SocialEmbed` save or delete, admin bulk delete, or organization purge that commits and invalidates. Out of scope: a process crash between the database commit and the post-commit cache rotation with no later write to that partition (existing rule-21 timing, bounded by the cache TTL), and workers whose cache backend does not share state (generated production uses Redis or the database cache; `LocMemCache` is per-process).
  **Plan** (planning cycle, no product code). **Files** `quickscale_modules/social/src/quickscale_modules_social/_cache.py` (new helper), `quickscale_modules/social/src/quickscale_modules_social/services.py`, `quickscale_modules/social/src/quickscale_modules_social/models.py`, `quickscale_modules/social/src/quickscale_modules_social/apps.py`, `quickscale_modules/social/tests/test_services.py`, `quickscale_modules/social/tests/test_admin.py`, `quickscale_modules/social/tests/test_apps.py`, `quickscale_modules/social/tests/test_cache.py` (new), `quickscale_modules/social/README.md`, `docs/others/tech-audit.md`, `docs/technical/roadmap.md`, `CHANGELOG.md`. **Step 1 — single generation entry and transaction-scoped partition locks.** Add `_cache.py` as the single owner of Social's cache partition, entry, and serialization mechanics while leaving `SOCIAL_LINKS_CACHE_KEY`/`SOCIAL_EMBEDS_CACHE_KEY` in `_contracts.py` unchanged: move the org-aware partition key from `services._social_cache_key` (bare key without org context, `:org:<id>` with it); store one non-expiring cache entry per partition under that key (`timeout=None`) as `{"generation": <uuid4().hex>, "issued_at": <epoch seconds>, "records": <list>}`, so there is one cache write per fill, no separate pointer/payload keys to strand or split across mutations, and no backend-expired rows for DatabaseCache read-side cleanup to delete. TTL is enforced on read: an entry whose issue timestamp is older than `runtime_settings.cache_ttl_seconds` is a miss and is replaced under the lock. Add a partition-lock context manager in `_cache.py` that opens `transaction.atomic()` and takes a PostgreSQL transaction-scoped advisory lock (`pg_advisory_xact_lock`, sha256-derived signed 64-bit key over the partition key, mirroring repo advisory-lock helpers, no-op on non-PostgreSQL vendors since supported deployments are PostgreSQL; multi-partition callers acquire keys in sorted order), so the lock spans the atomic transaction and is released only after the cache write or delete commits and becomes visible, whether a fill runs inside `org_scope()`'s outer transaction (nested atomic holds the xact lock to outer commit) or in autocommit (our atomic commits the write before release). Every cache-mutating operation (fill store and invalidation delete) happens only under the partition lock; unlocked reads use `cache.get` on the non-expiring entry only and never write or delete. `read_entry(partition_key, ttl_seconds)` validates shape and TTL and returns records or None; `invalidate_partitions(partition_keys)` takes sorted locks and deletes only those keys (a single delete per partition, retry-safe on any backend; a kill before the delete leaves the old entry for a retry to remove, after it the entry is gone, and no old payload key can be stranded). `organization_cache_keys(organization_id)` returns the bare and org-scoped links/embeds keys as today for the rule-4 capability, and `QuickscaleSocialConfig.organization_cache_invalidation_hooks()` also declares social's own hook calling `services.invalidate_organization_cache(organization_id)`, which deletes bare and org-scoped keys under those partition locks, so the purge boundary serializes with fills and no pre-purge payload can remain reachable after purge completes (the orgs generic unlocked key clear may still run and only removes current entries, never a stale one). No new setting, schema migration, dependency or public API. **Step 2 — generation-captured service fills.** In `services.py`, update `list_published_social_links` and `list_published_social_embeds` to resolve the partition key, serve a valid unexpired entry on the lock-free fast path, and on miss, expiry or corruption acquire the partition lock, re-read the entry inside it (returning a now-valid hit without querying), capture a fresh `uuid4().hex` generation and issue timestamp before querying, query the DB, and write the single entry with `cache.set(partition_key, {"generation": ..., "issued_at": ..., "records": ...}, timeout=None)` while still holding the lock; materialize `SocialLinkRecord`/`SocialEmbedRecord` before storing as today. Preserve the missing-table empty fallback without a write, re-raise unrelated database faults, keep embed `resolution_error` sanitizing on hit and fresh records, and keep post-cache allowlist/embed-support filtering, page caps, public payload shapes and org scoping unchanged. Route `invalidate_social_cache()` through `invalidate_partitions` for the bare partitions (still unexported) and keep no duplicate key math in `services.py`. **Step 3 — commit-aware model/admin invalidation.** In `models.py`, have `BaseSocialItem.invalidate_cache_for_organizations` compute the deduped bare and affected-org partitions eagerly (keeping `save()` old/new-org capture, `delete()`, and admin bulk delete's pre-captured org ids) and register one `transaction.on_commit` callback that calls `invalidate_partitions` (sorted partition locks and key deletes); a rolled-back write leaves entries untouched, and cache or lock errors still propagate as today. `apps.py` adds the purge invalidation hook above. Do not change views, URLs, middleware, RLS, permissions or authorization. **Step 4 — controls.** Update the literal-key tests in `test_services.py` (single-entry envelope shapes, legacy/corrupt entries, TTL expiry through `issued_at` under overridden TTL, missing-table no-write, guardrail invalidation clears the entry, rollback; add DB markers where a fill takes the lock), `test_admin.py` (bulk-delete clears only the affected org partition while the other org's cached read still hits; rollback keeps both unchanged), `test_apps.py` (`organization_cache_keys` returns the payload keys and the invalidation-hook capability is declared), and keep the orgs purge capability tests (`test_purge_organization_clears_social_cache`, `test_purge_tombstone_retry_heals_social_cache`, `test_purge_cache_failure_happens_after_database_commit`) green. Add `test_cache.py` against the fixture's configured `LocMemCache` through Django's cache: lock-free reads never write or delete on missing, expired or invalid entries, locked fills write once with `timeout=None`, overwrite is visible across threads, legacy/corrupt/TTL-expired entries miss, lock contention/release and sorted multi-partition order hold, and `QS_SOCIAL_CACHE_TTL_SECONDS` governs read expiry. Add controlled concurrency controls in `test_services.py` with PostgreSQL `transaction=True`, threads and `Event`/`Barrier` coordination, real service entry points and the real fixture cache: (a) a fill holds the partition lock, pauses after the real DB read before its store, another connection withdraws the row and commits (on-commit invalidation waits on the lock) and a fresh read/fill waits; release the old fill; assert the old store precedes the invalidation delete, then the fresh fill caches the current entry and a subsequent read returns no withdrawn record and is a cache hit with no DB query; (b) LocMem capacity control: cache filled to configured capacity, a delayed reader that observed a missing or expired entry pauses before locking while a fresh fill warms the entry, the delayed reader resumes and rechecks under the lock and returns the warm hit with no write or cull and no Social query; add a PostgreSQL `DatabaseCache` control starting at `MAX_ENTRIES` with a temporary cache table where a fresh fill performs its single write and the next service call is a cache hit with no Social query, plus the delayed-reader variant proving no cull and no Social query; (c) replacement, expiry, transaction-visibility and interruption controls: seed a legacy/corrupt entry, pause a fill immediately before its single `cache.set` while holding the lock, commit withdrawal and start the fresh fill, resume the old fill, assert no fill-side `cache.delete`, invalidation and fresh fill complete in order, and the next read is a cache hit with no DB query; a real PostgreSQL `DatabaseCache` control using the real `org_scope()` outer transaction boundary with a fill paused between its store and outer commit while holding the xact lock, withdrawal commits while its invalidation waits, the outer transaction commits, invalidation deletes the old entry, the fresh fill persists and the next read hits without querying Social; a warmed current entry survives a delayed old-reader/expiry attempt without a Social query; an interruption-and-retry control around invalidation's single delete (killed before and after the delete) proves no old entry is stranded and a retry clears it; and a real `quickscale_orgs_purge_organization` control pausing a cold fill at its publication boundary while purge commits and runs its hooks, proving no pre-purge payload is reachable after purge completes and the next read queries fresh. **Step 5 — documentation and delivery reconciliation.** Update `quickscale_modules/social/README.md` with the single-entry key shape, `timeout=None` and timestamp TTL enforcement, transaction-scoped partition locks and commit-visibility ordering, commit-time invalidation and the purge hook, stale-fill refusal, and crash-window TTL limit; add one v0.91 `CHANGELOG.md` bullet (no ticket id, observable behavior, at most two sentences); mark `social-cache-stale-refill-after-unpublish` resolved in `docs/others/tech-audit.md` (items JSON status/last_verified/verification_basis, open severity totals, summary table, finding line and reconciliation log); close SA540 in `docs/technical/roadmap.md` (`- [x]`, collapse the body, remove its schedule row, no dependency edge to drop, sync the board); run the declared roadmap check/sync/audit-link/check-ids commands and their tests plus the task-tier gate (`make test-integration MODULE=social`, `make check QUIET=1`, focused social and orgs-purge controls, and `make check-fast QUIET=1` during corrections). **Stop** if the fix needs a schema migration, new dependency, new public setting/API/CLI contract, contract step or generated-project template change; if correctness relies on cache operations the fixture/production backends do not provide atomically beyond the transaction-scoped PostgreSQL advisory-lock boundary; if the purge boundary cannot run social's declared invalidation hook without changing another track's production code; if an existing supported caller writes social rows outside model/admin/org-purge paths and needs an edge; if a control can pass only by stubbing the service or cache boundary instead of the real entry points and fixture backend; if a change would alter authorization, views/URLs, payload shape, filtering order or org scoping; if the work exceeds the slice size (~5 production files/2 large modules); or if it adds an actor beyond the threat model above.
  **Triage (2026-12-15, user):** dropped the rollout-fence criterion (a lock-free `DatabaseCache` lookup's expired legacy-row cleanup deleting a fresh replacement after upgrade): outside the Threat model, since the worst case is one extra cache miss per partition during upgrade and never stale or withdrawn data. A versioned partition-key suffix (e.g. `:v2`) for the new entry is permitted but not required and needs no dedicated control; a review finding on this race is not a closure criterion.
  **Progress:** checkpoint `e521cdaabad2913c5b7571d8ec632e3cb2fadb08` on detached HEAD in `quickscale-wt-track4`, not merged, green: roadmap checks; planning cycle recorded, implementation steps 1–5 not started; 2 delivery cycles without a clean round; user triage recorded 2026-12-15 (criterion dropped), one remaining cycle.
  **Closure criteria:** Implement Plan steps 1–5 and their listed controls; re-review `65994de2a..HEAD` as one delta.
  **Resume:** Read `git log -1 e521cdaabad2913c5b7571d8ec632e3cb2fadb08` first. The next delivery reviews `65994de2a..HEAD` as one delta, checkpoint included.

- [ ] **SA541 — Prove disabled provider projections on a configured profile. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications fixture and off-switch profile controls. **Scope and
  acceptance** Add a non-default valid profile and establish which setting keys and runtime delivery
  behavior belong to the switch contract before changing the provider adapter. **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** none.
  Close with a passing characterization and an evidence matrix of configured
  on/off keys, including `ANYMAIL`, and delivery behavior. Record the current mismatch and
  hand the rejecting regression for the corrected invariant to SA569.

- [ ] **SA554 — Keep enhanced Blog taxonomy navigation and its metadata in sync. Tier 2-full, Track 4.**
  After release. **Ownership** Blog taxonomy routes and links. **Scope and acceptance** Use full
  navigation where current partial swaps cannot update the complete head through the shared
  contract. Prove JS-on, JS-off and history loads agree with direct load.
  **Audit** T `blog-taxonomy-navigation-head`. **Dependencies** none.

- [ ] **SA564 — Check post-redirect-get at its shared behavior boundary. Tier 2-full, Track 4.**
  After release. **Ownership** module convention tests and successful HTML POST cases. **Scope and
  acceptance** Discover eligible HTML POST successes, accept redirects, reject rendering directly
  after success and retain deliberate error responses.
  **Audit** `post-redirect-get`. **Dependencies** none.
  List eligible HTML command paths, how each indicates successful persistence, and
  intentional direct-response exceptions. Include an accepted redirect, an intended error,
  and a rejecting direct render after confirmed success.

- [ ] **SA567 — Classify Social public pages in both runtime modes. Tier 2-full, Track 4.**
  After release. **Ownership** Social active and inactive public views. **Scope and acceptance** Use
  the shared metadata contract for preview and runtime public surfaces. Compare active and inactive
  views against direct serving.
  **Audit** T `public-page-seo-head`. **Dependencies** none.
  Enumerate the inactive views, previews and enabled runtime routes from the actual
  URLconfs. Record each as public or explicitly noindex under the kit policy and verify
  rendered results in both modes.

- [ ] **SA569 — Retain provider configuration through module disable. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications adapter and enabled-state profile controls. **Scope and
  acceptance** Preserve configured provider settings when the module is disabled. Verify the
  live-provider configuration survives the switch and prove the disabled module refuses sending.
  **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA541.

- [ ] **SA557 — Apply direct typed snapshot reads where rule 42 governs. Tier 2-full, Track 4.**
  After release. **Ownership** owned module snapshot producers and rule 42 scanner. **Scope and
  acceptance** Verify typed accessors already guarantee values before removing redundant casts. Test
  annotated reads, invalid inputs and a rejecting wrapped-read control.
  **Audit** `module-snapshot-scalar-coercion`. **Dependencies** SA569.
  Inventory the affected Rule 42 producers and existing typed accessor guarantees.
  Exercise accepted direct reads, rejected wrapped reads and unchanged invalid-input behavior.

- [ ] **SA574 — Verify a backend’s zero-send result is a delivery failure. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications Django delivery adapter and dispatch tests. **Scope and
  acceptance** Propagate failure through the existing state owner. Test zero, positive without a
  provider identifier and disabled service.
  **Audit** T `notifications-zero-send-marked-sent`. **Dependencies** SA569.

- [ ] **SA576 — Apply Forms public metadata through the packaged hook. Tier 2-full, Track 4.**
  After release. **Ownership** Forms public page view. **Scope and acceptance** Reuse the starter
  metadata contract and prove canonical and missing-context behavior on declared public routes.
  **Audit** T `public-page-seo-head`. **Dependencies** none.
  Enumerate declared public routes and cover unpublished, preview, or tokenized access
  where present. The kit must classify these before choosing whether to emit a public canonical.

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
  `decisions.md`); (v) the adoption path for existing projects: a `project_contract.yml` step that
  removes hand-written PostHog origins (experto-ai-web `settings/base.py:331-340`, bap-web's
  `POSTHOG_CSP_ORIGINS` in `settings/base.py`), recognises both sites' server JSON block and
  `analytics.ts`, and drops the retired option, plus the CLI finalize text; (vi) shared files with SA569 and SA557 (both touch
  module settings) and the dependency edges they need; (vii) the documented wildcard against
  exact derived origins (the wildcard covers both clouds but not self-hosting or a proxy); (viii)
  one browser config source, server JSON or build-time `VITE_*`; (ix) whether the remaining SDK conformance
  gaps above stay in this ticket or become their own, within the slice size. A choice the user
  makes is recorded in the ticket with its date.
  (b) **Implement** the decided plan.
  **Files** (starting points) `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2`,
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/analytics.ts`,
  `quickscale_modules/analytics/module.yml`, `quickscale_modules/analytics/src/quickscale_modules_analytics/{_settings,checks,services}.py`,
  `quickscale_cli/src/quickscale_cli/commands/_finalize.py`, `quickscale_core/src/quickscale_core/data/project_contract.yml`.
  **Acceptance** Changing only the configured host (US, EU or self-hosted) changes the served CSP
  header and the browser config, with no code edit. With analytics live, a blank or unmappable host
  fails startup. No US default remains in the module manifest, runtime, generated frontend or CLI
  output. A disabled analytics module adds no origins. Tests assert the exact origins in the header
  for each host shape and the refusals.
  **Dependencies** none. **Gate** Task tier with the analytics module suite and a
  generated-project lane.

- [ ] **SA627 — Add an optional signed time token to Forms submissions. Tier 2-full, Track 4.**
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
  **Dependencies** none. **Gate** Task tier with the forms module suite.

- [ ] **SA628 — Add an optional proof-of-work check to Forms submissions. Tier 2-full, Track 4. Plan first.**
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
  **Dependencies** SA627 (same Forms files). **Gate** Task tier with the forms module suite.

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
| SA447 | **Track 1.** Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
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
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA478, 1 for SA447 | SA445, SA446 and SA457 are scheduled. SA447 (Out of scope) fired with the v0.90 release and joins Track 1 once that queue is free to edit; SA478 rides with SA446 or N5 after its dual-read or migration choice. Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Writer authority fencing (arch `recovery-lifecycle-protocol-unowned`, tech `dr-advisory-lock-loss-unfenced`) | 3 | Demoted from the schedule on 2026-11-29 (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`). Promote on a second web replica, a recorded erasure obligation, a restore incident with a live stale writer, or a real recovery that must clear an unresolved attempt. Then: plan the target-bound writer contract from the guarded restore boundary and `dr_engine/_lock.py`; prove on isolated PostgreSQL that a paused or disconnected archive writer cannot commit after authority transfers; extend the contract to forward migration and replay with the same proof; integrate behind one explicitly selected isolated maintenance path. Activation needs a separate D4 risk decision. |
| Shared project recovery record (arch `project-recovery-admission-procedural` remainder; SA507 and SA508 delivered each command's durable record) | 3 | D2 reaffirmed 2026-12-13 (user decision): not promoted with SA514. Revisit only on a recovery incident, as a new user decision. Apply, update and removal keep their own durable records and continuation rules under the shared operation lock. |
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
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; the procedure's [port and configuration](project_migration_procedure.md#port-and-configuration) edge cases name the masking surfaces). The `http-api-shape` coverage watch stays. |
| Release artifacts (arch `independently-rebuilt-release-candidates`) | 2 | Every planned slice landed (SA544–SA548, SA577, SA580), but the 0.90.0 TestPyPI upload failed because three projects did not exist there (`5faf619aa` added `make release-tag-check` for it), so the full build-once, TestPyPI-confirmed promotion has not yet run end to end. Close the finding when the v0.91 publication's Phase 7 closeout matches every release file on both indexes; promote to a task if it does not. |
| Unresolved restore attempts block recovery entries (tech `restore-retry-cannot-clear-after-unresolved-attempt`) | 3 | A real recovery needs to clear an attempt after the writer is proved stopped, or the writer authority fencing watch below is promoted and its isolated proofs land. Until then the M5 runbook keeps deployment blocked and escalates. |

- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- A hard-killed pytest worker leaves its per-node Docker resources outside the E2E runner's lane-scope cleanup; a rerun in the same lane scope pre-cleans it, and an operator can remove the exact labelled scope with the runner's --cleanup-scope. (found in SA511b)
- A no-op clear control that reruns the finalizer directly leaves a public retry regression unobserved. (found in SA508)
- The non-merge status readers split the human-readable ` -> ` rename separator; no QuickScale-produced path uses that spelling. (found in SA508)
- An absent module paired with a nested `pyproject.toml` target can lose the pin path; the combination is not established as produced by current compensation. (found in SA508)
- The security static-analysis gate reports an unsuppressed Bandit B506 on the strict YAML loader in `quickscale_cli/src/quickscale_cli/commands/_remove_recovery.py`; the same finding is present on `v91` before this delivery. (found in SA595)
- The secret-scanning gate reports a stale `generic-api-key` suppression for `quickscale_cli/tests/commands/test_publication_boundary_regressions.py`; the suppression is already stale on `v91` before this delivery. (found in SA595)
- The quality gate reports four fail-column findings: `_remove_recovery.py` at CC 66 and 1976 lines, `remove_command.py` at 1098 lines, and `development_commands.py` at 801 lines; the same counts are present on `v91`. (found in QST7)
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
- `test_immediate_children_preserve_status_and_cleanup[success]` in `scripts/test_provision_ci_postgres.py` can fail under the aggregate's load (`cannot verify the process group of a live child`, `~/qs-evidence/sa597/ci-e2e-4.log`) and passes alone; the fake `ps` window races `/bin/true`'s exit. (found in SA597)
- On a host without an IPv6 default route, Docker Hub pulls of `docker/dockerfile:1` can pick an IPv6 address and fail `network is unreachable`, reddening the CLI E2E lane (`ci-e2e-6.log`). (found in SA597)
- A first `quickscale apply` whose Docker startup fails (here while the frontend container was still installing npm packages) leaves a stale `.quickscale/state.lock` and Compose `.pending` marker, and the retry then refuses re-attachment for lack of saved target evidence; the startup failure reason was also not kept in the captured log. (found in SA448)
- The orgs admin add form refuses an unselected Organization (`---------`) with a 403 "You cannot add records for the selected organization." instead of a field error; `_explicit_org_selection` treats an empty POST value as a malformed selection, contrary to `_explicit_org_from_request`'s docstring ("empty sources are skipped"). (found in SA448)
- `quickscale_backups_restore --snapshot-id` cannot restore into a different database whose catalog lacks the snapshot row, and `--file` is always refused; a cross-database restore today runs only through the DR adapter (`quickscale dr execute --database`). A fresh target also needs `QS_RUNTIME_DB_PASSWORD` for `predeploy.sh` to grant the runtime role. Document both in the restore runbook. (found in SA448)
- `quickscale manage <command>` reported "Container not running" against a healthy local stack, while `docker compose exec backend python manage.py …` worked. (found in SA448)
- Orgs' four-worker integration run can leave a worker database behind when a threaded test still holds a session at teardown; pytest-django reports the failed `DROP DATABASE` as a warning and the run passes. (found in SA614)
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
- The website-migration supported source-version declaration still ends at 0.90.0 while the running release is 0.91.0, so its three window tests fail identically on `v91`. (found in QST25)
- The split-ref refusal fixture seeds older branch heads in a local bare remote, but the CLI source-resolution path is not bound to that remote; bind the fixture remote if revisited. (found in SA570)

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
