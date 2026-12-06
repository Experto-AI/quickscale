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
| Migration hazard placement (2026-11-29, user decision) | [M5 intake rehearsal](../planning/migrations/v0.90-candidate.md#candidate-fixture-rehearsal-v090) | Keep all seven deferred slices after release; no slice moves before migration. Each hazard keeps its recorded avoiding workflow: (1) reconcile experto's desired state and regenerate wiring first, verify the new modules' routes and migrations, and preserve the pending recovery; (2) verify effective Auth routes and rendered metadata on the migrated fixture, keep both sites' direct allauth mounts, and escalate any alias the canonical resolver cannot support; (3) drain traffic and use exclusive maintenance for restore drills, with no live restore without a supported route and proved artifact and target; (4) use apply or update on a clean committed checkout, avoid removal, settle a pending journal or recovery instead of discarding it, and check apply/deploy admission or the recovery record rather than `quickscale status` for a pending apply recovery; (5) inspect effective forms field definitions and reserved names after seeding, adopt `/forms/api/contact/submit/`, and exercise the contact POST; (6) verify adoption witnesses and package proof at the owning seam and record any stale witness; (7) treat any restore as an operator-gated step with a chosen supported route and a proved artifact and target, and do not use the routed command as a fixture shortcut. |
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
| SA395 | Migrate experto-ai-web | 1 | SA599 | Required |
| SA599 | Refine experto-ai-web before bap-web | 1 | — | Required |
| SA601 | Keep nested node_modules out of generated image builds | 1 | — | Required |
| SA600 | Carry the experto-ai-web lessons into the migration procedure | 1 | SA599 | Required |
| SA396 | Migrate bap-web | 1 | SA600, SA601 | Required |
| SA397 | Release v0.90 | 1 | SA395, SA396 | Required |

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
| 1 | SA599 → SA601 → SA600 → SA395 → SA396 | SA397 | — |
| 2 | — | — | — |
| 3 | — | — | — |
| 4 | — | — | — |

```text
         Before migration                Before publication     After release
Track 1: SA599 → SA601 … SA396 ► SA397 ► —
Track 2: — ► — ► —
Track 3: — ► — ► —
Track 4: — ► — ► —
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA599 | in progress; slice (5) SPA retirement delivered 2026-12-06 at recipient `41a15ea`; review clean and site gate green (104 backend/25 frontend, 62 Chromium); the maintainer approved the local proof 2026-12-06; slice (6) swap is next | yes: slice (6) swap | when every page renders from Django templates under one header and footer, the blog-off link and sitemap check passes, and the site's `make check` and `make test-e2e` pass | after a clean review of slice (6), serialized queue | — |
| 2 | — | no queued work | — | — | — | — |
| 3 | — | no queued work | early lane: see `roadmap-v91.md` | — | — | — |
| 4 | — | no queued work | early lane: see `roadmap-v91.md` | — | — | — |

Track 1's next dispatch is SA599 slice (6), the swap; the maintainer approved the local proof on 2026-12-06 after the Phase 4 rerun in the recipient passed 2026-12-06 (fresh and retained-volume migrations, production launcher, Compose on non-default ports) and found SA601, the generated `.dockerignore` letting `frontend/node_modules` into local image builds; slice (5), the SPA retirement, is delivered 2026-12-06 at recipient `41a15ea`, reviewed clean with its site gate green (104 backend/25 frontend tests, 62 Chromium). The maintainer accepted slice (4)'s handed-back home-header difference on 2026-12-06. Slice (4) is delivered 2026-12-06: `make test-parity` ran in the recipient `~/code/experto-ai-web-v0.90` at `f4f82c71` and passed 13 tests with no unexpected difference — home, about, links and contact inside the 1% pixel bar at 1280×720 and 390×844 (max 0.032% at mobile contact), Services text/style-only, all six case-study redirects and both live-copy comparisons passing — and the recipient stayed green on `make check` (104 backend/43 frontend) and `make test-e2e` (59 Chromium). Slice (3r) is delivered: the 2026-12-05 user triage dropped the recovery-helper retry and handoff-pointer findings (ticket-scoped; SA600 deletes them), the review of `a23567e65..HEAD` stopped clean, and the generator's vintage hook carries its adoption step. The home header's legible navigation at scroll zero was the only handed-back difference and is accepted (maintainer, 2026-12-06): the full `header` region is masked for that recorded departure; with JavaScript on, the header menu-link and button text colors are checked at both viewports not to be white; without JavaScript, the desktop nav Contact link is checked for visibility and non-white color, and the mobile fallback links are checked for visibility and opacity (the mobile menu button is hidden by design).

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
  window). (a1) **delivered 2026-12-04** — seven-module applied state from the sealed refs; see the
  [SA395 handoff record](../planning/migrations/v0.90-candidate.md#sa395-handoff-record).
  (a2) **delivered 2026-12-04** — the local port on the site branch `migrate/v0.90.0` at `5534542`,
  reviewed clean with the site Gate green; see the
  [a2 record](../planning/migrations/v0.90-experto-ai-web.md#sa395-a2-local-port).
  **Threat model:** interruption then a
  re-run of any fixture phase; actors are `make test-e2e`, the four scoped targets, the hosted CI
  e2e job and a direct Playwright run that passes the config guard; out of scope is a shell-exported
  `QS_DB_HOST_PORT` that differs from `.env` (deferred).
  (b) the maintainer
  pushes `migrate/v0.90.0` from the swapped `~/code/experto-ai-web` checkout (SA599 slice 6; the
  pre-swap folder `~/code/experto-ai-web-pre-v0.90` is the code rollback point), opens and merges
  its pull request with auto-deploy off, and
  executes the gated deploy after rehearsing code and data rollback, using the contract's
  API-applied settings and cutover in `quickscale deploy railway` so the service no longer reads Config as Code;
  when the deploy prompts for a Config File clear, record the printed pre-clear path with the
  verified project/environment/service IDs before authorizing it, then the final readback
  (same-instance settings and the Config File value, including `None` when no path existed).
  This must land before 2027-01-01. **Files:** `docs/planning/migrations/v0.90-candidate.md` and any QuickScale fix
  with its tests. **Acceptance:** (b) the maintainer records served pages, login, the tested revert
  result and the verified Railway settings for the candidate. **Dependencies:** (b) after SA599
  slice 6. **Sizing:** the deploy (b) is the remaining slice. **Gate:** the site's own checks; any
  QuickScale fix reruns the SA448 gates. why → design-system step 15

- [ ] **SA599 — Refine experto-ai-web before bap-web. Tier 2-full, Track 1. Plan first.**
  **Scope:** finish the experto-ai-web port before the bap-web migration starts, so its fixes and
  findings feed SA600. Slices 1–3 ran in place on the site branch `migrate/v0.90.0`; under the
  2026-12-05 recipient-and-swap decision the rest runs in a fresh recipient
  (`~/code/experto-ai-web-v0.90`), and the ticket ends with the swap that SA395 (b) deploys from. (1) **One look for every page.** The
  [shared design system](../planning/shared-design-system.md) (step 15) makes every page a Django
  template on the kit partials, with Alpine or islands for interaction, so public and logged-in
  pages share one source and serve real HTML. The a2 port shares only the design tokens
  (`frontend/design/tokens.css`) and the one stylesheet entry: the marketing pages (home, about,
  services, case studies, contact, links, not-found) still render in the React SPA with their own
  header and footer (`frontend/src/components/layout/`), while the Django pages use the kit shell
  in `templates/base.html`. Move the marketing pages to project templates on the kit partials,
  keep one header and footer in `base.html`, carry the brand look (fonts, colors, type scale) in
  `tokens.css` and project-owned partials instead of SPA-only CSS, keep the contact form on
  `/forms/api/contact/submit/` (or the forms module's template route), retire the SPA catch-all,
  React Router shell and `spa.html`, and move the SPA's page tests to Django view tests and
  Playwright checks. **User decision (2026-12-04):** case studies become blog posts; their
  `/case-studies/` URLs redirect to the matching posts. (2) **Blog switch:** delivered 2026-12-04 on the site branch
  (`3f0d1b9`): `templates/spa.html` reports the blog from the kit's installed-and-enabled list
  (`enabled_modules`), the SPA header and `templates/base.html` show the Blog link only while
  `QS_BLOG_ENABLED` is on, with a Vitest and a Django test. The SPA half retires with (1).
  The static `/blog/` entry and the blog-post sitemap follow the same switch (slice (1),
  delivered 2026-12-05 at `8965462`). (3) **Visual check:** an automated browser parity check compares the migrated pages with
  the live site, as in the procedure's Phase 4; each difference is fixed in project-owned code, or in
  QuickScale with its test when the kit causes it, or handed to the maintainer to accept. **Files:** the site's templates, frontend,
  sitemaps and tests; any QuickScale fix with its test. **Acceptance:** every public and
  logged-in page renders from Django templates under one header and footer, with its content in
  the served HTML; the blog off leaves no link or sitemap entry pointing at `/blog/`; every
  recorded difference is fixed or explicitly accepted; the site's `make check` and
  `make test-e2e` pass; the recipient serves the same pages and passes the same checks as the
  branch it was built from; after the swap `~/code/experto-ai-web` is the recipient with the site
  history merged and `quickscale update` passes its checks with a clean tree. **Dependencies:** none; SA395 (a2) landed 2026-12-04. SA395 (b) deploys
  from the swapped checkout. **Sizing:** the plan, then the numbered slices in the Plan,
  one per dispatch in their order; slice 3 is one Tier 2-full dispatch, slice 3r one Tier 2-full,
  and slices 5 and 6 one Tier 2-fast each. **Gate:** as SA395. why → design-system step 15; user request 2026-12-04
  **Threat model:** interruption at any step then a re-run of the site's build and checks, including a re-run of the case-study data migration on the fixture and on deploy; actors are the site's make targets, the disposable browser fixture, `predeploy.sh` migrate and the parity harness reading the live site (GET only); out of scope are concurrent local runs and SA395 (b)'s deploy. Slices 3r and 6 add the
  recipient generation and the swap: interruption then a re-run of either, which checks its own
  result first; the donor stays read-only until the swap renames it.
  **Plan** (slices 1–4 ran in the `experto-ai-web` checkout on `migrate/v0.90.0`; from slice 3r on, implementation runs in the recipient `~/code/experto-ai-web-v0.90`, which becomes `~/code/experto-ai-web` at slice 6; each slice is one dispatch that merges on a clean review and is then marked `done` in the list below; the ticket-wide acceptance holds only after slice 5):
  - **Slices:** (1) blog switch — done; (2) document origin — done; (3) page move — done (site commits `074120e`..`bd25ca3`): (3a) shell + home, (3b) case-study data and (3c) remaining pages with the route contract, in that order inside one Tier 2-full dispatch (one delivery loop, a commit per part); (3r) fresh recipient — delivered at recipient `f4f82c71`, reviewed clean after the 2026-12-05 triage; (4) browser parity check — delivered 2026-12-06 in the recipient, one Tier 2-full adaptive-mini dispatch: 13 tests passed with no unexpected difference and the recorded home-header departure is the only hand-back; (5) SPA retirement — delivered 2026-12-06 at recipient `41a15ea`, Tier 2-fast: the SPA document, router pages/components, Vite entry and source glob retired, island/kit Vitest coverage and the header/footer browser checks added, README updated; reviewed clean with the site gate green (104 backend/25 frontend, 62 Chromium); (6) swap — next, Tier 2-fast; the maintainer approved the local proof 2026-12-06. Slices 1 and 2 changed 39 and 135 lines each, too little for a delivery loop of their own, so the former shell, data and pages slices are merged: together they stay within one Tier 2 context fit (about 8,000 lines read across the SPA source, site Python and templates, and tests). Each slice moves its affected assertions in the same commit as the behavior they exercise and exits with `make check` and `make test-e2e` green.
  - **Delivery:** the site's `make check` and the full Chromium `make test-e2e` suite are green on `fec74c5` (`make check`; 59 Chromium tests pass); the prior slice was green on `bd25ca3`; paired desktop/mobile screenshots of each converted page and its live counterpart are in `~/qs-evidence/sa599/`; slice (4) adds `make test-parity`, which replaces the manual evidence with the live comparison. The recipient run (4) passed 2026-12-06 with the same counts and no unexpected difference; the recorded home-header departure is the only hand-back.
  - **Files:** site `experto_ai_web/{urls,views,sitemaps,content}.py`, `experto_ai_web/settings/base.py` (one `INSTALLED_APPS` entry), new app `case_studies/{__init__,apps}.py` with `case_studies/migrations/{__init__,0001_seed_case_studies}.py`, new `templates/{home,about,services,links,contact}.html`, `templates/base.html`, `templates/404.html`, deleted `templates/spa.html`, `docs/hidden-pages-activation.md`, new `docs/spa-retirement-parity.md`, `README.md`; `frontend/{index.html,vite.config.ts,playwright.config.ts,vitest.config.ts,package.json,pnpm-lock.yaml}`, new `frontend/src/contact.ts`, deleted SPA `frontend/src/{App.tsx,main.tsx,pages,components/{home,layout,seo,shared},hooks,lib/externalLink.ts,data,types}` and SPA page tests, kept `components/kit`/`islands`/`alpine.ts`/`analytics.ts`/`src/test/analytics.test.ts`/`design`/`index.css`; `frontend/e2e/{home,journeys,forms,contact-live,auth-login,django-origin,responsive-smoke,link-checker}.spec.ts`; slice (4): `frontend/e2e/parity/{parity.spec.ts,pages.ts}`, `frontend/playwright.parity.config.ts`, `frontend/src/header.ts`, the marketing shell classes in `frontend/src/index.css` and `templates/base.html`, with a `test:parity` script in `frontend/package.json` and a `make test-parity` target; site `tests/test_project_{routes_and_views,sitemaps}.py`, `tests/test_example.py` and a case-study migration test; any QuickScale kit/module fix with its test.
  - **(1) Blog switch:** gate the project `/sitemap.xml`'s `/blog/` entry and `BlogPostSitemap` on `seam_module_flags(settings)["blog"]` (the `enabled_modules` source, not `INSTALLED_APPS` alone); prove the off state on the nav, the project sitemap and `/blog/sitemap.xml` — via the supported `quickscale.yml` disable + apply (which unmounts the module URLs) or a blog-module fix with its test if the setting-only state still exposes it — and add no link to a disabled destination. Independent of the SPA work.
  - **(2) Document origin, no page change:** Django already serves the SPA through `spa.html` on :8000, so this slice only switches `playwright.config.ts` `baseURL` to `http://localhost:8000` and the Vite webServer readiness to a surviving asset probe such as `/src/index.css`, moves the origin-sensitive assertions (the home spec, the Home-start/unknown-route journeys, the link-checker origin defaults), and pins the Vite proxy journeys (the auth-login and contact-live POSTs, the `django-origin.spec.ts` `/dashboard/`/`/blog/` GETs) to `http://localhost:5173`. Exit: `make test-e2e` green with every page still on the SPA. Delivered 2026-12-05 at `3de0187`: the suite's default origin is the Django document origin, the Vite-proxy journeys stay pinned to :5173, Vite emits absolute development asset URLs so the SPA's imported assets load under Django, and `docs/spa-retirement-parity.md` records the moved scenarios.
  - **(3a) Shell + home:** move the `siteContent.ts` copy into `content.py`; one `base.html` header/footer carrying the brand logo and tokens (`frontend/design/tokens.css`, project assets), with the Blog link from `enabled_modules` and Services/Case Studies gated by their settings and, for Case Studies, the blog being enabled; `home.html` Hero/Highlights/Stats as project markup composed from existing `qs_*` component tags and visible by default (no `.reveal` opacity trap), with `HomeView` supplying the one `build_seo` object and the base emitting `{% qs_head %}` once. The pages not yet moved stay on the SPA.
  - **(3b) Case-study data:** a data migration in the project-owned `case_studies` app creates or updates the two posts with stable slugs (`enterprise-support-copilot`, `vision-quality-automation`), published in the System org (looked up or created by its reserved slug `__system__`, since migrations see no custom manager methods), with the SPA's challenge/solution/outcomes/metric copy; it touches only those two slugs and its reverse is a no-op. `migrate` runs it on the e2e fixture and in `predeploy.sh`, so no seeder, operator step or guard is needed; its test proves both published System-org destinations and an idempotent re-run.
  - **(3c) Remaining pages:** `about`, `services` (200 with content in both flag states; flag off = no nav, noindex, robots disallow, no sitemap entry; flag on = nav, indexable, sitemap entry), `links` (preserve external `rel="noopener noreferrer"`), `contact` (the five `contact` preset fields on kit form tags, its project-owned Alpine component and registration in `frontend/src/contact.ts`/`frontend/src/alpine.ts` with its Vite entry, reading the rendered `{% csrf_token %}` and sending `X-CSRFToken` on the JSON submit to `/forms/api/contact/submit/`, and staying non-cacheable), each with its `build_seo` context; retarget `contact-live.spec.ts` to the converted page for the unmocked built-asset submission and keep a Vite-origin POST proxy check; remove the legacy `/case-studies/` sitemap entry and update `docs/hidden-pages-activation.md` with the redirect policy. Exit also includes paired desktop and mobile screenshots of each converted page and its live counterpart in `~/qs-evidence/sa599/` for slice 4.
  - **Route contract:** keep `/`, `/about/`, `/services/`, `/links/`, `/contact/` canonical and 301 each no-slash historical spelling to it; while the blog is enabled, `/case-studies/` and `/case-studies` 301 to `/blog/` and each spelling of the two known `/case-studies/<slug>` URLs 301s to `/blog/post/<slug>/` unconditionally (the blog view answers for availability); an unknown slug, or any `/case-studies/` URL with the blog off, is a real 404; tests hit the actual historical URLs, not only the new ones.
  - **(3r) Fresh recipient (user decision 2026-12-05):** build `~/code/experto-ai-web-v0.90` from the candidate pins and seal refs with the branch checkout at `fec74c5` as the read-only donor (slice 4 delivered early). The branch is now v0.90-shaped and inside the source window, so try the tool route first (`make website-migrate-iterate DONOR=/home/victor/code/experto-ai-web RECIPIENT=/home/victor/code/experto-ai-web-v0.90`, `REPORT` outside both; it generates the recipient from the donor's `quickscale.yml`); if its preflight refuses, generate with `quickscale plan` + `quickscale apply` (the seven-module desired state from a1) and carry the project-owned code by the procedure's file classification table: `case_studies/`, the `experto_ai_web/{urls,views,sitemaps,content}.py` and `settings/production.py` files, `templates/`, the project frontend sources, Playwright fixture and specs, `tests/`, `docs/` and the Makefile's site targets. Copy no `.git`, `.env`, `media/` or `poetry.lock`; record any gap the tool could not close in the recipient's `MIGRATION_PROMPT.md`, and any tool/generator fault as a QuickScale fix with its test. **Exit:** in the recipient, `quickscale status` shows the seven modules at the candidate with no drift, and the site's `make check` and `make test-e2e` are green with the same test counts as the branch at `fec74c5`; the branch stays untouched.
  - **(4) Browser parity check (user decision 2026-12-05):** apply the [procedure's](project_migration_procedure.md#phase-4--local-proof) browser parity check. **Delivered in the pre-recipient checkout (carried by (3r)); the recipient run passed 2026-12-06:** `make test-parity` passes 13 tests; home, about, links and contact are within the 1% pixel bar (max 0.032% at mobile contact; its residual is the two known contact-card icon substitutions plus a mobile header menu-glyph difference, all inside the 1% tolerance and not handed back), Services is text/style-only, the case-study redirects and live-copy comparison pass, and no unexpected difference remains. One expected difference is handed back: the home header keeps its navigation legible at scroll zero instead of the live white-on-white header; the full `header` region is masked for that recorded departure, the JS-on header control text colors are checked at both viewports, and the no-JS desktop Contact link (visibility and non-white color) and mobile fallback links (visibility and opacity) are checked (the mobile menu button is hidden by design). Copy the reviewed harness from bap-web (`frontend/e2e/parity/`, documented in `docs/sa300-parity-harness.md`) into the site's `frontend/e2e/parity/` with its `test:parity` script, and point it at the local Django stack and `https://experto.ai`. Pages: home, about, links and contact get the full pixel, text and style comparison at 1280×720 and 390×844 (≤1% of the page area at threshold 0.1). Expected differences: Services renders while its setting is off but stays out of the nav and noindex, so it is compared by text and style only; `/case-studies/` and the two case-study detail URLs redirect to the blog list and posts, so the check asserts the 301 targets and compares the post content with the live case-study copy instead of pixels. Live requests are GET only and never submit the live contact form. The agent fixes every unexpected difference in project-owned code (or in QuickScale with its test), reruns the harness, and records here the final summary and each difference it hands back. The maintainer accepts or rejects each handed-back difference before slice 5. **Accepted 2026-12-06:** the home-header departure (legible navigation at scroll zero instead of the live white-on-white header) is accepted; its masked region and header-legibility checks stay in the harness. **Exit:** the harness summary shows no unexpected difference left open; `make check` and `make test-e2e` green.
  - **(5) SPA retirement:** delete `spa.html`, `frontend/index.html`, the React Router pages/components and SPA-only deps per `sa390-spa-retirement`; drop the SPA Vite entry and source glob and retire the SPA-mount assertions while keeping the asset/island checks; keep `analytics.test.ts` and add island/kit Vitest coverage so `pnpm test:coverage` and `make check` stay meaningful; update `README.md` to name the Django page origin and the Vite asset/proxy roles.
  - **(6) Swap (user decision 2026-12-05):** after (5) and the maintainer's approval of the local proof, follow the procedure's [swap](project_migration_procedure.md#swap--after-phase-4): stop both local stacks, rename `~/code/experto-ai-web` to `~/code/experto-ai-web-pre-v0.90` (untouched backup, still holding the in-place branch `migrate/v0.90.0`), rename the recipient to `~/code/experto-ai-web`, add the backup as the `donor` remote and fetch it, create `migrate/v0.90.0` at the recipient head and merge `donor/migrate/v0.90.0` with `-s ours --allow-unrelated-histories` (that branch contains `main`, so slices 1–4 and the a1/a2 commits stay in the history), set `origin` to `https://github.com/VictorRocco/experto-ai-web` and remove the `donor` remote; rerun `make check` and `make test-e2e`, then `quickscale status` (no drift) and a confirmed `quickscale update`, which must pass its local-change, provenance and seal checks and leave a clean tree. No push: that is SA395 (b). **Exit:** the swapped checkout is green and `quickscale update` passes.
  - **Parity table:** every slice that deletes or materially changes a Vitest or E2E scenario adds its rows to the site's `docs/spa-retirement-parity.md` in the same commit, one row per scenario naming the equivalent assertion or the intentionally changed expectation.
  - **Tests:** Django view tests for every page (content in served HTML under one header/footer, `qs_head` metadata, Services matrix/flags/noindex), route-contract redirect/404 tests, sitemap both states; browser checks that key content and links are visible with JS off (rejecting zero computed opacity on the content and its ancestors); site `make check` and `make test-e2e` both run; any QuickScale fix reruns the SA448 gates; `quickscale status` reports no drift.
  - **Final acceptance:** after slice 5, no page is served by React Router or `spa.html`; every moved public URL has a direct 301 from each historical spelling (the specified blog-off/unknown-slug 404s remain); the blog off leaves no link or sitemap entry on either sitemap; every page's content is in the served HTML and visible with JS off; slice 4's recorded differences are resolved or accepted; no retired or materially changed SPA test lacks its parity row; no managed file is hand-edited.
  - **Stop conditions:** stop and hand back if a kit- or module-caused fault cannot be fixed here (deliver the pages, queue the fix as a dependency with its own ticket, and do not claim closure before it lands), if the data migration cannot publish both posts in the System org (then fall back to an idempotent command run from `predeploy.sh` and say so), or if slice 2's origin switch cannot keep the blog island and DEBUG assets working; report each open closure criterion plainly.
  **Progress (deliveries 2026-12-05/06):** slice (3r) delivered: the fresh recipient at `~/code/experto-ai-web-v0.90` is green at `f4f82c71` (seven modules at the candidate, 186/186 recorded steps, no drift; `make check` 104 backend/43 frontend; `make test-e2e` 59 Chromium; donor `fec74c5` untouched). The review re-ran `a23567e65..HEAD` as one delta and stopped clean, and the generated-project contract vintage hook carries a new adoption step for the pre-commit, pyproject and lint.sh templates. Slice (4) is delivered 2026-12-06: the recipient parity run passed 13 tests with no unexpected difference (the home-header departure was the only hand-back and the maintainer accepted it the same day), and the recipient's `make check` (104 backend/43 frontend) and `make test-e2e` (59 Chromium) stayed green; the run's report and logs are retained in `~/qs-evidence/sa599/slice4-2026-12-06/` (run artifacts `frontend/e2e/parity/artifacts/2026-12-06T10-06-45-417Z/`). Slice (5) is delivered 2026-12-06 at recipient `41a15ea`: the SPA document, router sources, Vite entry and source glob are retired, island/kit Vitest coverage and the header/footer browser checks replace the SPA page tests; the four-round review stopped clean on the final tree and the recipient's `make check` (104 backend/25 frontend) and `make test-e2e` (62 Chromium) pass. **Phase 4 rerun in the recipient (2026-12-06, `41a15ea`):** the a2 infrastructure proofs had run only on the pre-recipient branch, so they were repeated in the recipient: a fresh database (`migrate --noinput` 41 applied, `migrate --check` and `manage.py check` 0, expected `quickscale_orgs.W008`); a copy of the retained `experto-ai-web_postgres_data` volume, which the swapped checkout adopts (no migrations to apply, both checks 0; the original volume untouched); the production launcher (`predeploy.sh` 0, then `bash ./start.sh` serving `/ready/` and `/healthcheck/` 200 through the restricted runtime URL, pages 200 behind HTTPS); and Compose on `PORT=8001`/`QS_FRONTEND_HOST_PORT=5174` (predeploy in the backend container 0; `/ready/`, `/healthcheck/` and pages 200; through the Vite proxy `/dashboard/` and the built `alpine.js` 200; contact POST 201 with `no_recipients`, unknown field 400). The Compose image build fails on the stock `.dockerignore` (SA601); the Compose proof used the same Dockerfile with `**/node_modules` excluded. The recipient commits `start.sh` 100644 by generator design (the image `chmod`s it), so a host run uses `bash ./start.sh`. Evidence: `~/qs-evidence/sa599/phase4-2026-12-06/`.
  **Closure (user triage 2026-12-05):** drop (1) the recovery helper's applied-state retry fix and (2) the handoff single-source pointer: both live in ticket-scoped files SA600 deletes and the recipient they recover is delivered green, so neither is a closure criterion; their fixes stay in the checkpoint and merge with it.
  **Resume:** the next dispatch is slice (6), the swap: the maintainer approved the local proof on 2026-12-06 (slice (5)'s SPA retirement delivered, reviewed clean with its site gate green; the Phase 4 rerun in the recipient passed 2026-12-06 and found SA601, which the maintainer dispatches and which does not block the swap); the donor and `~/code/experto-ai-web` stay untouched until the swap renames them.

- [ ] **SA601 — Keep nested `node_modules` out of generated image builds. Tier 2-fast, Track 1.**
  **Scope:** found by SA599's Phase 4 rerun in the recipient (2026-12-06). The generated
  `.dockerignore` lists `node_modules/`, which Docker matches only at the context root, so a
  checkout with installed frontend dependencies sends `frontend/node_modules` into the build. The
  Dockerfile's `frontend-builder` stage installs, then `COPY . /app` lays the host tree over it;
  pnpm 11 sees the host store path and `pnpm run build` aborts with
  `ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY`, so `docker compose up --build` (and `quickscale up`)
  fails on every generated project once its frontend is installed. pnpm 10 projects did not hit it.
  `quickscale deploy railway` is unaffected: `railway up` follows `.gitignore`, where `node_modules/`
  matches at any depth. Fix the template to exclude `**/node_modules` (keep the root rule), record a
  project-contract adoption step for the U1 `.dockerignore` as SA494 did for local settings, and
  adopt it in experto-ai-web's working checkout (the recipient before SA599's swap,
  `~/code/experto-ai-web` after) with the site's own commit; bap-web's recipient picks it up from the
  fixed generator in SA396. **Files:** `quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2`,
  `quickscale_core/src/quickscale_core/data/project_contract.yml`,
  `quickscale_core/src/quickscale_core/contracts/adoption_checks.py`, the emission-manifest fixture,
  `quickscale_core/tests/test_contract_adoption_checks.py`,
  `quickscale_core/tests/test_generator/test_generated_project_release_artifacts.py`, CHANGELOG; the
  site's `.dockerignore`. **Acceptance:** a generated project with `frontend/node_modules` present
  builds its image (a test proves the nested directory is outside the build context); the adoption
  check passes for the fixed file and fails for the root-only rule; in experto-ai-web,
  `docker compose up --build` on `PORT=8001`/`QS_FRONTEND_HOST_PORT=5174` comes up healthy with
  the stock image name and `quickscale status` shows no drift. **Dependencies:** none.
  **Sizing:** one template line, one contract step and their tests. **Gate:** the SA448 gates.
  why → SA599 Phase 4 rerun 2026-12-06; evidence `~/qs-evidence/sa599/phase4-2026-12-06/`

- [ ] **SA600 — Carry the experto-ai-web lessons into the migration procedure. Tier 2-fast, Track 1.**
  **Scope:** every insight from SA395 and SA599 becomes a checklist item in the
  [project migration procedure](project_migration_procedure.md) that SA396 applies. Start from
  these and add what SA599 finds: (1) project-owned navigation, SPA config flags and sitemaps can
  hard-code a module's links and ignore its `enabled` switch; read module state from
  `enabled_modules`, never `INSTALLED_APPS`; (2) the local proof checks behavior only, so compare
  the migrated pages with the live site before the deploy (done 2026-12-05: Phase 4 browser parity
  with the live site, run by the agent); (3) Forms requires Analytics enabled at
  this candidate, so production needs a non-empty PostHog key; (4) a module's `enabled` switch is
  a `quickscale.yml` change plus apply and redeploy, not an environment variable; (5)
  `quickscale apply --split-ref` refuses sealed tags, which use the default version-tag path; (6)
  a shell-exported `QS_DB_HOST_PORT` overrides `.env` for Compose but not for the host make
  targets; (7) the disposable-database browser fixture shape from SA395 (a2); (8) a fresh restore
  target needs `QS_RUNTIME_DB_PASSWORD` for `predeploy.sh`; (9) shared tokens are not one look:
  the experto port kept its marketing SPA with its own header and footer, so check that every
  public page moves to the kit templates (design-system step 15); (10) every migration builds a
  fresh recipient and ends with the swap (done 2026-12-05: procedure §1 and the swap step; add
  what SA599 slices 3r and 6 find). Each item says what to check and
  where; an item that only concerns experto's prompt-driven port says so. Mine both v0.90
  migration records for any further lesson, move their still-needed handoff facts (candidate ref,
  seals, deploy evidence) into the SA395/SA396/SA397 tickets, delete `docs/planning/migrations/`
  and repoint every link; migrations keep lessons in the procedure, not logs. **Files:**
  `docs/technical/project_migration_procedure.md`, this roadmap, every doc linking the records. **Acceptance:** each listed insight is
  in the procedure's checklist or explicitly marked experto-only with the reason; no link targets
  the deleted records. **Dependencies:** SA599.
  **Sizing:** documentation only. **Gate:** the roadmap tool checks. why → user request 2026-12-04

- [ ] **SA396 — Migrate bap-web. Tier 2-full, Track 1.**
  **Scope:** step 15. bap-web is at 0.89.0, inside the supported source window, so the route is the
  **migration tool** (`make website-migrate-iterate`, which generates the recipient), not the prompt-driven port. Apply the confirmed
  D10 site policy, the generated ownership inventory in the [M5 intake rehearsal](../planning/migrations/v0.90-candidate.md#candidate-fixture-rehearsal-v090)
  and bap-web's row of its site-owned edits. (a1) confirm the donor revision first: production runs
  `86ba951b`, and local `main` `2735f0ac` adds notifications module changes. The tool refuses the
  donor until its preflight passes, so adopt these steps in the donor: the Tailwind 4
  design layer (port search, gallery, contact questionnaire and logged-in screens), package-owned
  settings reads, and the four retired environment names in `settings/production.py` and
  `predeploy.sh`. (a1) closes when the tool's preflight accepts the donor and the donor's own
  checks pass; merge it then. (a2) run the tool into a fresh recipient `~/code/bap-web-v0.90` (the donor
  `~/code/bap-web` stays read-only), replacing
  the local 0.89.0 wheel and the seven develop path dependencies with the candidate pins and seal refs.
  `properties` stays project-owned on the kit partials, with `client_extensions/` and the
  forms/admin/social/shell/error overrides preserved. **No SPA** (design-system step 15, as
  SA599 does for experto): every public and logged-in page (home, properties with search and
  gallery, property detail, about, contact questionnaire, privacy, social pages, dashboard,
  profile, settings, orgs and the module pages) becomes a Django template on the kit partials
  under the one `base.html` header and footer, with Alpine or islands for interaction; the React
  Router shell, the SPA catch-all in `bap_web/urls.py` and the SPA page tests retire, the tests
  moving to Django view tests and Playwright checks. This is a planned slice of its own inside
  (a2), with its Plan block written before the code. Drop the static `/properties/` sitemap
  entry in this local slice and remove the site's `railway.json`. Once the pages are in their final shape, run the procedure's Phase 4 browser parity check
  against the live site with the site's existing harness (`frontend/e2e/parity/`), updated to the
  reviewed SA599 (4) shape, as an agent step; the maintainer only decides the differences it hands
  back. Keep the site's other existing
  browser checks (`frontend/e2e`) as they are: a disposable-database browser fixture like
  experto's is not part of this ticket; if the local proof needs one, copy the SA395 (a2) shape
  as its own slice. **Threat model:** interruption at any step, then a
  re-run of the slice (the tool restarts from a fresh recipient); actors are the slice's own
  commands, the site's make targets and hosted CI; the maintainer's live actions in (b) and (c)
  follow their runbooks; out of scope are concurrent local runs and caller shells that override
  `.env`. (a3) after the maintainer approves the local proof, the agent does the procedure's
  [swap](project_migration_procedure.md#swap--after-phase-4): `~/code/bap-web` becomes the
  backup `~/code/bap-web-pre-v0.90`, the recipient becomes `~/code/bap-web` on
  `migrate/v0.90.0` with the donor's `main` (which holds the merged a1 adoption) fetched from the
  backup and merged (`-s ours --allow-unrelated-histories`), checks rerun, `quickscale status`
  shows no drift and a confirmed `quickscale update` passes its checks with a clean tree. (b) the
  maintainer pushes the migration branch from the swapped checkout and records the
  gated deploy and tested revert, deploying with the API-applied settings and cutover as in SA395
  before 2027-01-01.
  (c) the maintainer approves exact identifiers for the 12 demo listings, reviews the cascade
  effects, proves recovery from the named artifact on a disposable target, and deletes the
  approved records. **Files:** the site port, handoff record, and any QuickScale fix with its
  tests. **Acceptance:** local proof as in SA395 (with the managed drift and module migration identities
  checked before updating in place of the recovery reconciliation), including the sitemap, the
  effective form definitions and reserved names after `forms_seed_presets`, the Analytics
  exclusions, the nested-allauth Auth routes, the project apps and overrides, every page served
  as a Django template with its content in the HTML under one header and footer, and the
  verified Railway settings;
  the handoff records the deploy's printed pre-clear path and verified IDs when a clear is
  prompted, and the final readback (same-instance settings and the Config File value, including
  `None` when no path existed). The maintainer's
  handoff attests the 12 reviewed records are absent and the unrelated listing set is preserved.
  The [external verification decision](decisions.md#beta-site-external-verification-scope)
  assigns live actions and evidence to the maintainer.
  Follow the [project migration procedure](project_migration_procedure.md) and apply every item
  of its experto-ai-web lessons checklist (SA600); the ticket marks each item applied or not
  applicable, and any new lesson goes into the procedure.
  **Dependencies:** SA600, SA601; each slice after the previous. **Sizing:** donor adoption (a1), the
  tool run, page move and local proof (a2), the swap (a3), the deploy (b) and the deletion (c) are separate slices; each
  merges when it reviews clean, and each review covers only its own slice's delta.
  **Gate:** as SA395. why → design-system step 15

- [ ] **SA397 — Release v0.90. Tier 2-full, Track 1.**
  **Scope:** consume the final site evidence and the SA547/SA577 publication proof. Follow
  [publish Phases 6–7](publish_procedure.md#phase-6--publish) on `v90` using the stamped,
  sealed candidate from SA448. Bind both site handoffs to it and re-prove any affected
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
  **Dependencies:** SA395, SA396. **Sizing:** release mechanics only. **Gate:** release tier.
  **Audit** `independently-rebuilt-release-candidates`. why → finish-line goal 2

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
| Coherence policy questions and companion leads | 1–3 | Escalate the blog missing-org fallback and orgs confirmation policy before changing those user-visible behaviors (Track 2). Use SA557 for the scoped snapshot casts. Revisit contract `minimum` semantics before any historical pin sweep that would change compatibility (Track 1), and template translation scope when a localization consumer exists (Track 1). Validate remaining hand-offs at their owning seam before promotion, including first observed stuck backup dispatch or lost delivery (Tracks 3 and 2), a measured SDK latency breach (Track 2), and a site-owned override preventing the Billing and Forms fixes from reaching the site (the site ports; see the [M5 intake rehearsal](../planning/migrations/v0.90-candidate.md#candidate-fixture-rehearsal-v090) and the [merged-candidate verification](../planning/migrations/v0.90-candidate.md#merged-candidate-verification-sa476)). The `http-api-shape` coverage watch stays. |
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
- A hosted CI lane that loads experto-ai-web's built-asset pages and contact submit and fails on uncaught exceptions, console errors, CSP violations or non-200 scripts/stylesheets would catch production-policy breakage the local gates miss; queue it as its own site task after SA599. (found in SA599)
- The kit's vendored icon set has no `map-pin` or `clock`; the contact info cards use the closest `compass` and `bell` icons until the kit grows the two. (found in SA599)
- The deployed live build omits the design layer's Playfair `font-accent` value and the home hero's dark overlay gradient (its classes do not render); the migrated marketing pages match the live computed look (body font, raw hero image). Revisit when the site adopts those design-layer values. (found in SA599)
- The website-migration tool refuses a project-owned app whose migration depends on another app or that declares no models; the experto `case_studies` app was carried by hand. Design that shape into the tool or keep it a recorded prompt step. (found in SA599)
- The fresh scaffold's generated backend tests absent from the pre-recipient site branch (performance budgets and public caching) are not carried, so the site suite keeps the branch's counts; reconcile them with slice (5)'s retirement work. (found in SA599)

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
