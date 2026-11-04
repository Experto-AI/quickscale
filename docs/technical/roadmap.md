# QuickScale Development Roadmap

> **Related docs**: [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)

## Goal and finish line

0.89.0 is live and published; the tree is at 0.90.0. Content-verified contract adoption (SA336),
owner-aware media deletion (SA338), and the read-only media inventory (SA339 a) are complete.
The current implementation queue integrates the two open architecture findings, fifteen technical
findings, seven coherence items and nine open enforcement gaps from the three audits.
Required tickets below close the unconditional findings for 0.90.0. SA339 remains optional until
the first real upload or erasure; its production activation has a separate safety boundary below.
The property portal stays [deferred](#deferred-property-portal).

The scheduling table owns ticket-level functional dependencies and release requirements. The slice
table owns executable task sizes, tracks, readiness dependencies and earliest waves. Ticket bodies
own scope and acceptance. Completed history belongs in [CHANGELOG.md](../../CHANGELOG.md).
Audit references identify source findings, not evidence that their proposed checks have passed.

**Sizing.** Apply the Adaptive [operator guide](../../../adaptive/docs/guides/operator-guide.md#planning-and-implementation)
and its [canonical task classification](../../../adaptive/agents/Adaptive.agent.md#task-classification).
Tier 1 requires one low-risk concern within context fit (roughly 10,000 lines read, 2,000 lines
changed / 20 edit sites, five coupled elements). Medium risk excludes Tier 1. Tier 2-fast requires
known targets, settled choices, explicit acceptance and credible checks without environment-sensitive
prerequisites. Most queued work is Tier 2-full because callers, failure paths or PostgreSQL/browser/
Docker integration need discovery and planning. Tests, docs and generated output belong to the
behavior they deliver. Ticket umbrellas with multiple slices are not executable tasks; dispatch one
listed slice at a time. No executable Tier 3 task is queued.

Splitting cannot lower a named high risk by itself. Discovery precedes mutation if the failure
boundary is uncertain. Each slice must establish contained consequences, a reversible change and
credible verification before editing. A newly established serious data-loss, authorization or
uncertain disruptive-transition risk stops that slice for further decomposition; do not relabel it
Tier 2 or execute a Tier 3 remainder. SA339 explicitly separates additive preparation and isolated
validation from adoption of permanent deletion authority.

**Execution model.** Each task is handed to an AI session from a cold context. Sessions measure state
instead of trusting this planner. The human approves operator gates only: every push, tag push,
Railway change, restore, deletion and PyPI upload. The queue authorizes implementation planning;
production operations keep their existing gates.

## Schedule and parallel execution

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA342 | Make backup migration identity describe the captured schema | 3 | — | Required |
| SA343 | Use the privileged migration launcher after forward restore | 3 | — | Required |
| SA344 | Dispatch background restore only after commit | 2 | — | Required |
| SA345 | Restore tenant context through database failures | 2 | — | Required |
| SA346 | Remove embedded dependencies with rollback | 3 | — | Required |
| SA347 | Bind interrupted apply progress to immutable intent | 3 | — | Required |
| SA348 | Align SaaS creation and selection with the recorded policy | 2 | — | Required |
| SA349 | Paginate organizations and migrate every consumer together | 1 | SA348 | Required |
| SA350 | Make terminal CLI and batch outcomes truthful | 3 | — | Required |
| SA351 | Enforce publish membership for local and hosted gates | 1 | — | Required |
| SA352 | Preserve publication recovery files across retries and interrupts | 1 | — | Required |
| SA353 | Accept blank optional form fields | 1 | — | Required |
| SA354 | Bound CRM list queries and preserve contact recency | 2 | — | Required |
| SA355 | Validate blog and listing publication bounds | 2 | — | Required |
| SA356 | Keep social destinations and cached payloads current | 2 | — | Required |
| SA357 | Allow Compose to reconcile its own running backend | 3 | — | Required |
| SA358 | Correct module admission guidance and its review step | 1 | — | Required |
| SA359 | Close automated-prompt and documentation discovery gaps | 3 | SA350, SA358 | Required |
| SA360 | Preserve whitespace in PostgreSQL child-process passwords | 1 | — | Required |
| SA339 | Prepare independent purge authority and isolated restore reconciliation | 3 | — | Optional |

Track numbers map to worktrees: **1 = wt-track1**, **2 = wt-track2**, **3 = wt-track3**.
A ticket's track is its lead; cross-track slices have explicit ownership below.

### Audit integration — tiering, tracks and batches

| Task (slice) | Audit finding(s) | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA351 | coherence `publish-context-conformance`; gap 36 | 2-full | 1 | — | A |
| SA344 | tech `dr-restore-dispatch-before-commit` | 2-full | 2 | — | A |
| SA342 | tech `dr-capture-records-unapplied-migrations` | 2-full | 3 | — | A |
| SA352 | tech `publish-prepare-overwrites-recovery-backup` | 2-full | 1 | SA351 | B |
| SA345 | tech `orgs-contextvar-leak-on-db-error` | 2-full | 2 | SA344 | B |
| SA343 | tech `dr-forward-migrate-restricted-role` | 2-full | 3 | SA342 | B |
| SA353 | tech `optional-blank-form-fields` | 2-full | 1 | SA352 | C |
| SA348 (a) | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy`; tech `spa-org-selection-session-stale` | 2-full | 2 | SA345 | C |
| SA346 | tech `cli-remove-leaves-path-dependency` | 2-full | 3 | SA343 | C |
| SA358 | coherence `module-manifest-absence-guidance`; gap 39 | 1 | 1 | SA353 | D |
| SA348 (b) | coherence `saas-organization-creation-cardinality`; gap 41 | 2-full | 2 | SA348 (a) | D |
| SA347 (a) | arch `apply-resume-unbound-intent` — intent value and ledger | 2-full | 3 | SA346 | D |
| SA348 (c) | coherence `saas-workspace-selection-policy`; gap 40; tech `spa-org-selection-session-stale` | 2-full | 1 | SA358, SA348 (b) | E |
| SA354 (a) | tech `crm-list-n-plus-one` | 2-full | 2 | SA348 (b) | E |
| SA347 (b) | arch `apply-resume-unbound-intent` — pre-effect enforcement and recovery | 2-full | 3 | SA347 (a) | E |
| SA349 | coherence `http-api-shape`; gap 37 | 2-full | 1 | SA348 (c) | F |
| SA354 (b) | tech `crm-contact-timestamp-regresses` | 2-full | 2 | SA354 (a) | F |
| SA350 (a) | coherence `deploy-cancellation-exit-code`; gap 35 | 2-full | 3 | SA347 (b) | F |
| SA360 | tech `dr-password-whitespace-stripped` | 1 | 1 | SA349, SA343 | G |
| SA355 | tech `publication-model-bounds` | 2-full | 2 | SA354 (b) | G |
| SA350 (b) | coherence `command-failure-exit-contract`; gap 38 | 2-full | 3 | SA350 (a) | G |
| SA356 (a) | tech `social-save-update-fields-derived-state` | 2-full | 2 | SA355 | H |
| SA357 | tech `cli-up-rejects-own-running-port` | 2-full | 3 | SA350 (b) | H |
| SA356 (b) | tech `social-cache-bulk-invalidation` | 2-full | 2 | SA356 (a) | I |
| SA359 | coherence gaps 32 and 34 | 2-full | 3 | SA357, SA350, SA358 | I |
| SA339 (b1) | arch `media-ownership-unmodeled` — authority contract and isolated store | 2-full | 1 | SA360 | H* |
| SA339 (b2) | arch `media-ownership-unmodeled` — append intent before existing purge | 2-full | 2 | SA339 (b1), SA356 (b) | J* |
| SA339 (c1) | arch `media-ownership-unmodeled` — pre-restore refusal and dry-run plan | 2-full | 3 | SA339 (b2), SA359 | K* |
| SA339 (c2) | arch `media-ownership-unmodeled` — isolated replay/crash acceptance | 2-full | 3 | SA339 (c1), SA342, SA343, SA344, SA345, SA360 | L* |

The slice table is a dependency DAG: every listed predecessor must merge and pass its owning checks
before the slice starts. Dependencies within a track include queue/resource ordering; they do not
claim that independent defects share a root cause. Ticket-table dependencies are functional only.
For a ticket used as a predecessor, all its open slices must finish. SA348 (c) completes SA348;
SA347 (b), SA350 (b), SA354 (b) and SA356 (b) complete their respective umbrellas.

Waves A–I are earliest scheduling batches, not estimates of equal duration. Within a wave, different
tracks can run together once their own predecessors are satisfied; no global wait for unrelated
tracks is required. For example, A runs SA351 / SA344 / SA342 concurrently. B runs SA352 / SA345 /
SA343, with the two DR identity/role changes serialized on track 3 to protect shared fixtures.
An optional `*` wave can overlap required work on other tracks; an unactivated optional item never
blocks a required item. A failed prerequisite skips only its dependents; continue ready independent
work. There is one active delivery candidate per track and one serialized merge queue into `v90`.

### Track states

| Track | Next task | Can start | Can finish | Can merge |
|---|---|---|---|---|
| 1 | SA351 | yes | after registry/projection controls | after review and gates |
| 2 | SA344 | yes | after commit/rollback dispatch controls | after review and gates |
| 3 | SA342 | yes | after applied-schema capture controls | after review and gates |

### Ownership and merge coordination

- Track 1 owns generated theme/forms, publication scripts/workflows and registry projections,
  module-admission prose, the coordinated org pagination slice, and the isolated purge-store contract.
  SA360 temporarily owns `dr_engine/primitives.py` password handling after track 3's DR changes land.
- Track 2 owns module service/model behavior: backups dispatch, org context and creation, CRM,
  publication input validation, social state/cache and the purge-record writer.
- Track 3 owns apply ledger/orchestration, remove/up lifecycle, DR metadata/adapter/restore,
  CLI completion contracts, billing reconciliation completion, and prompt/doc discovery gates.
- **Join barriers:** SA348 (b) hands its creation/error contract to track 1's UI slice;
  SA348 (c) hands the settled org UI to SA349. SA339 (b1) hands a module-neutral port/schema to
  (b2); (b2) hands recorded-intent semantics to (c1). Do not consume files a sibling is changing.
- **Conflict surfaces:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `migration_upgrade_path.md`, `.github/workflows/`, convention/gate tests,
  and generated-project locks. Shared documentation, contract-vintage and release bookkeeping
  serialize at merge, even when implementation files are disjoint. SA348 and SA349 both own orgs
  manifests/API/theme at different times; SA350 (b) owns billing command tests only while track 2
  owns social tests. Inspect precise write sets before co-dispatch.
- PostgreSQL/browser/Docker checks use distinct databases, Compose projects and ports, or serialize
  the resource. Docker-heavy work follows the [execution policy](validation_policy.md#candidate-review-and-integration).
- Module migration history is frozen: schema changes append migrations. Every changed emitted or
  runtime contract is assessed against the vintage gate; include required adoption steps in its
  owning task, preserving user edits and lockstep consumers. Do not infer that every module-only
  change needs an emitted-file step.

### Resuming a track

Measure branch, divergence from `v90`, staged/untracked changes and any merge in progress. Preserve
work before reconciling: commit an explicit reviewed file list as a labeled WIP checkpoint; never
`git add .`, auto-drop a stash or reset/checkout destructively. Merge `v90` into the worktree,
resolve there, run the roadmap consistency suite and merge only the reviewed delivery through the
serialized queue.

## Work

All bodies inherit their slice-table tier, track, predecessors and wave. Each implementation plan
names its exact tests before mutation. Run the owning change/task gates in
[validation policy](validation_policy.md#validation-tiers); generator/contract changes also satisfy
its release/E2E triggers. The acceptance checks below are required future evidence, not recorded
passes. Include operator/user guidance and release notes when behavior changes. Close a linked
coherence gap with both rejecting and accepting controls; do not mark historical unverified items
resolved merely because these tasks pass.

### Track 1

- [ ] **SA351 — Enforce publish membership for local and hosted gates.**

  Own the gate registry/schema and generated publish projections. Enforce local + hosted ⇒ publish
  under the existing policy; add publish metadata for the app-declaration and gate-suite rows and
  regenerate projections through the established entrypoint. Accept valid single-context exceptions;
  reject an omitted publish context even when projections have been regenerated to match it.
  Acceptance: registry/schema controls, projection currency and gate suites pass; the exact tagged
  publish path contains both commands. Do not publish a release as part of this implementation.

- [ ] **SA352 — Preserve publication recovery files across retries and interrupts.**

  Own `scripts/prepare_publish.py`, `publish.sh` cleanup and prepare-publish regressions. Preserve or
  explicitly refuse an outstanding original backup; ensure failure/interrupt cleanup restores it.
  Acceptance: prepare twice then restore gives byte-identical original TOML; no-change prepare,
  failed build/upload simulation and interruption preserve recovery evidence and original local paths.
  Use temporary fixtures and mocked publication, with no package upload.

- [ ] **SA353 — Accept blank optional form fields.**

  Own `FormRenderer.tsx` schema/default handling and frontend tests. Normalize blanks or permit them
  for non-required typed fields without changing the server's string payload contract. Acceptance:
  untouched optional email, URL, min-length and regex text submit; required blanks and nonempty invalid
  values fail; valid values retain their types/payload. Prove submission reaches the API in a browser
  fixture as well as schema tests. Carry user-owned theme adoption guidance with the fix.

- [ ] **SA358 — Correct module admission guidance and its review step.**

  One low-risk documentation concern: correct `module_architecture.md`'s obsolete manifest-less
  promise and add the named linked-guide admission review to the contributor/module-contract guide.
  Acceptance: review valid-present, incomplete-present, absent-directory and historical-content cases
  against loader behavior and the extension checklist; mandatory manifest/adapter rules agree.
  No new loader fallback. Run doc checks; reuse existing loader negative controls as supporting evidence.

- [ ] **SA349 — Paginate organizations and migrate every consumer together.**

  One coordinated API-contract delivery after SA348, including orgs manifest/page-size setting,
  `PlainListPagination` subclass, deterministic ordering, `frontend_resources` types, generated hooks
  and every `useOrgs`/list/retained operator consumer. Discover/classify all twelve collection GETs
  and composite exceptions to close gap 37. Acceptance: disjoint bounded page arrays over an unchanged
  dataset, empty past-end page, no organization silently lost by clients, and valid composite/upload
  controls. Enumerate consumers and settle lockstep/manual adoption before mutation; deliver server,
  types, clients and contract step together. Do not release or roll back only half of the payload change.

- [ ] **SA360 — Preserve whitespace in PostgreSQL child-process passwords.**

  One low-risk local fix in `dr_engine/primitives.py` and its command-builder tests. Preserve the
  synthetic password value exactly in `PGPASSWORD` for dump and restore; retain normalization only
  where appropriate for nonsecret connection fields. Acceptance: leading/trailing whitespace survives
  both builders, ordinary/missing-password cases remain correct, and no secret value enters diagnostics.

### Track 2

- [x] **SA338 — Give uploaded media an owner and a purge deletion path.**

- [ ] **SA344 — Dispatch background restore only after commit.**

  Own backups `services.py` and dispatch regressions. Use `transaction.on_commit` for the existing
  authorized restore launch, with explicit callback spawn-failure state/logging; retain claim exclusion
  and all confirmation/privilege gates. No new durable worker protocol. Acceptance in disposable
  PostgreSQL: outer or nested-savepoint rollback launches no child; outer commit launches exactly one;
  spawn failure leaves a recoverable claim and a visible failure. Mock the destructive child; this
  slice changes dispatch ordering and does not execute a database restore.

- [ ] **SA345 — Restore tenant context through database failures.**

  Own orgs `current_org.py` and scope regressions. Put Python context reset in an outer `finally`
  covering setup, body, database cleanup and transaction exit. Plan nested transaction cleanup against
  the existing scope contract; do not alter authorization, managers or RLS policy. Acceptance on
  disposable PostgreSQL: setup/body/cleanup errors preserve the original error, prior/None/nested
  Python context and usable outer transaction; a later no-context query fails closed. Stop for further
  discovery if the fix requires changing tenant selection authority. Keep sensitive exploit detail
  out of public docs; the audit's high-level regression requirement is sufficient for this planner.

- [ ] **SA348 — Align SaaS creation and selection with the recorded policy.**

  Follow the existing one-organization/no-ordinary-switcher decision; a multi-organization product
  redesign is outside this ticket. This also resolves the technical session-staleness defect instead
  of preserving conflicting selection UI. Storage remains future-capable and existing memberships
  are preserved. Three bounded, ordered tasks:

  - (a) **Caller/data-policy discovery.** Read both creation transports, shared form/service,
    invitation/join/signup and operator paths; inspect fixture/current migration assumptions without
    altering live data. Produce the caller matrix, first-onboarding/error/session contract, a
    non-destructive existing-multiple-membership disposition and focused regression plan. Review
    acquisition paths without expanding this ticket into blanket membership/authorization changes.
  - (b) **First-creation invariant.** Enforce first-organization-only creation at the shared ordinary
    SaaS mutation boundary using a settled per-user concurrency mechanism; migrate both transport
    error handlers. Acceptance: first create works, existing-member second create adds no rows, two
    concurrent first creates produce one membership, and sanctioned operator behavior remains explicit.
    Exercise neighboring invitation/signup callers identified in (a); do not delete memberships or
    add a global user-membership uniqueness constraint.
  - (c) **Policy-aligned UI and session authority (Track 1).** Remove ordinary SaaS switch/create
    controls from both Sidebar/OrgSwitcher and OrgListPage while retaining first onboarding and
    separately sanctioned operator context. Any retained authorized selection uses full document
    navigation through the existing session-writing view. Acceptance: both ordinary entry surfaces
    match the policy; first selection without a session and retained A→B operator/legacy paths reach
    flat blog/listings/CRM with the selected session and content. Test actual document/backend behavior,
    not route changes alone. Include existing user-owned theme adoption instructions and valid
    onboarding/operator controls for gap 40. Unresolved existing-member selection must refuse clearly,
    never silently choose another tenant or rewrite memberships.

- [ ] **SA354 — Bound CRM list queries and preserve contact recency.**

  Two tasks serialize shared model/test resources; neither defect functionally depends on the other.

  - (a) **List query shape.** Own CRM serializers/querysets and query-count regressions. Preserve scoped
    prefetches when rebuilding querysets; annotate counts/membership and consume scoped cached tags.
    Acceptance: company/stage/contact/deal cases grow from 1 to 50 rows with bounded query counts;
    tags, owner membership and counts retain cross-tenant redaction.
  - (b) **Monotonic note recency.** Own `ContactNote.save` and interleaving tests. Conditional atomic
    update advances only a null/older timestamp. Acceptance: A(t1), B(t2), delayed A leaves max(t1,t2);
    editing an existing note preserves its current behavior. No unrelated CRM refactor.

- [ ] **SA355 — Validate blog and listing publication bounds.**

  One bounded validation class across blog/listings services and their API tests. Validate constrained
  titles, tags, featured alt, location and generated slugs before persistence. Acceptance: named
  200/201 and tag 50/51 boundaries yield valid success or shaped 400 field errors; generated slug
  limits are covered and duplicate-slug 409 remains unchanged. Reuse model-owned bounds rather than
  introducing a second unrelated validation vocabulary. No schema change or content rewrite.

- [ ] **SA356 — Keep social destinations and cached payloads current.**

  Two tasks serialize social model/admin tests; invalidation remains commit-aware.

  - (a) **Derived partial saves.** Extend `update_fields` only for derived values whose input is being
    persisted. Acceptance: change URL with `save(update_fields=['url'])`, reload and inspect public
    link/embed records; the new destination/provider metadata is current. Empty update_fields is a
    no-op and unrelated unsaved in-memory changes remain unsaved.
  - (b) **Bulk-delete invalidation.** Invalidate affected org cache keys on commit through the actual
    admin queryset deletion or a justified model signal. Acceptance: warm public payload, invoke
    Django's real bulk action, commit, then no deleted link/embed remains. Rollback retains valid
    cache semantics and another organization's cached content is unaffected.

### Track 3

- [x] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

- [ ] **SA342 — Make backup migration identity describe the captured schema.**

  Own DR `_metadata.py`, `_capture.py` and capture/compatibility tests. Prefer the bounded fail-closed
  pending-migration preflight over changing artifact identity semantics unless discovery proves it
  inadequate; cover module and host-owned apps, replacement/squashed migrations and the dump boundary.
  Acceptance on a scratch PostgreSQL project: installed/unapplied `0002` cannot produce an artifact
  falsely labeled as current schema; direct restore compatibility never accepts that mismatch. A
  fully migrated capture still works. Preserve existing artifacts/readers; no production restore or
  historical backup rewrite. Explain any newly refused pre-migration workflow to operators.

- [ ] **SA343 — Use the privileged migration launcher after forward restore.**

  Own `dr_engine/adapter.py`, launcher integration and adapter/role-separated recovery tests. Run
  forward migration in a fresh target-bound privileged command using the existing role selector,
  then check under the intended serving role. Never elevate Django's long-lived serving connection.
  Acceptance on disposable PostgreSQL: restore `0001`, apply additive `0002`, verify schema/checks
  and restricted serving role; child/migrate/check failures propagate with target identity and output
  preserved. Preserve all existing restore gates and lock handling; no production database operation.

- [ ] **SA346 — Remove embedded dependencies with rollback.**

  Own remove/dependency helpers and realistic applied-project tests. Resolve the module's package
  and managed path before deletion, snapshot pyproject/lock with the existing removal state, prune
  only the matching managed dependency and refresh the lock inside rollback handling. Acceptance:
  removed module has no dangling dependency, the remaining project resolves/builds, and injected lock
  failure restores config, applied state, dependency bytes and directory. Preserve required modules
  and user replacements pointing elsewhere. No general dependency reconciliation redesign.

- [ ] **SA347 — Bind interrupted apply progress to immutable intent.**

  Use the architecture audit's bounded immutable-intent option, not a new per-step workflow engine.
  Two tasks separate compatible metadata preparation from caller enforcement:

  - (a) **Intent value/ledger contract.** Own core apply ledger/types, canonicalization and schema tests.
    Discover all desired inputs and execution choices affecting the 16-step workflow; persist a
    canonical nonsecret digest distinct from applied state. Define same/mismatched/legacy intent,
    crash retention, completion cleanup and incompatible-reader refusal. Acceptance: semantically
    equivalent inputs compare equal; mutable option/module/execution-choice changes differ; no
    credentials are persisted. Land additive reader/writer support before enforcement.
  - (b) **Pre-effect resume enforcement.** Own CLI context/steps/finalization and end-to-end recovery
    fixtures. Use one gate before embedding or any skip/finalization. Refuse changed/unidentified
    intent with an explicit recover-original or checked fresh-plan path; do not auto-reset uncertain
    local/remote effects. Acceptance: interrupted-boundary tests for mutable option, added module and
    changed execution choice cannot reach suffix effects or success under old intent. Same-intent
    retries preserve state hashes, user edits, adoption IDs and late confirmation. Include legacy-ledger
    and downgrade refusal controls, and operator recovery guidance.

- [ ] **SA350 — Make terminal CLI and batch outcomes truthful.**

  Separate outcome families with their own controls; both follow existing rules.

  - (a) **Terminal cancellation.** Own push/deploy callbacks and CLI interaction tests. Terminal
    declines exit 1 across all six reviewed workflows; completed/no-op exits remain 0 and usage
    errors 2. Discover registered proceed gates with reviewed semantic cases, including optional
    decline-and-continue exceptions; replace contradictory zero-exit tests and document the scripting
    change. Use mocked remote effects; do not push or deploy.
  - (b) **Provider batch completion.** Own billing reconciliation command/tests/README. Retain later
    organization progress and the summary, then raise `CommandError` for actual operational errors.
    Acceptance: provider failure followed by successful work completes nonzero; genuine live/pending
    provider findings, no outstanding work, successful reconciliation and successful dry-run remain
    valid outcomes. Dry-run lookup failure is still failure. Inspect the two unknown forms helper
    boundaries before claiming all seventeen commands conform; report unrelated new defects separately.

- [ ] **SA357 — Allow Compose to reconcile its own running backend.**

  Own `development_commands.py`, `docker_utils.py` and up/apply lifecycle tests. Identify the same
  Compose project's port owner or let Compose perform conflict detection; retain clear refusal for
  an unrelated process. Acceptance in an isolated Compose project: running backend plus option-change
  apply and `up --build` reconcile successfully without manual stop; unrelated port occupancy fails
  clearly. Bound container inspection/failure handling and preserve other projects' containers/volumes.

- [ ] **SA359 — Close automated-prompt and documentation discovery gaps.**

  One repository discovery-gate delivery covering the two retained standalone gaps. Own
  `test_cli_non_interactive.py` discovery and documentation index/phrasing coverage. Derive the four
  automated command call trees or require reviewed prompt-owner registration; reject a newly
  introduced automated prompt outside coverage while accepting manifest defaults and explicitly
  scoped operator commands. Discover tracked content docs with documented directory/include exclusions;
  reject an orphan while accepting release archives and agent includes. Acceptance: negative fixtures
  fail without hand-editing another file list; current valid docs/prompts pass. Preserve A-only prose
  rules rather than applying authority-language checks to every audit/archive. Depend on settled
  cancellation semantics and corrected module guidance, and run convention/gate/doc suites.

- [ ] **SA339 — Prepare independent purge authority and isolated restore reconciliation.**

  Conditional architecture work; inventory (a) is complete. Immutable backups stay immutable; generic
  orphan deletion and pre-owner object migration remain out of scope. The original (b)/(c) umbrellas
  are split because permanent deletion authority and automatic replay together can create a Tier 3
  transition. Every task below has a bounded implementation surface; production adoption is excluded
  until its separate readiness decision. Do not treat isolated acceptance as proof of safe rollout.

  - [x] (a) Inventory report (Tier 2-full, Track 1).
  - [ ] (b1) **Independent authority contract and store (Track 1).** Define a module-neutral core port,
    append-only intent schema, pending/terminal/retry semantics and external-to-restored-DB adapter in
    isolated fixtures. Plan retention/access/restore independence and establishment of legacy history.
    Acceptance: pre-purge DB restore cannot erase the record; unavailable/corrupt storage fails closed;
    repeated writes are idempotent. No retention pruning, data conversion or live authority cutover.
  - [ ] (b2) **Purge writer integration (Track 2).** Bind orgs to that public port without importing
    `dr_engine` internals. Record approved intent before existing deletion; preserve reserved-org,
    provider-state, transaction and post-commit media guards. Acceptance with disposable rows/objects:
    failed write prevents purge, crash/pending intent is resumable, retries do not omit obligations.
    Keep the existing deletion scope and operator gate; no live purge or automatic history backfill.
    The durable store and purge writer are implemented in this delivery: a core-owned record at
    `<BASE_DIR>/.quickscale/backups/purge-records/` with provisional/committed state, written inside
    the purge transaction after the row deletes and before the commit boundary; a failed write,
    caller-owned outer transaction or disabled autocommit refuses the purge. The pre-delete intent
    ordering and the (b1)/(b2) boxes stay open until the slice-table prerequisites and the contract
    review land.
  - [ ] (c1) **Restore refusal barrier and dry-run replay plan (Track 3).** Preflight independent history
    before destructive restore and media sync; refuse missing/unknown/unreconciled authority for an
    affected recovery. Produce a discovered app-obligation replay plan with unrelated-org exclusions.
    Acceptance: no destructive primitive runs when preflight fails, bypass entry points are covered,
    and recovery readiness cannot be claimed with pending intents. This slice adds no deletion
    executor; refusal is a safe incremental outcome, not full replay completion.
  - [ ] (c2) **Isolated replay/crash acceptance (Track 3).** Connect the existing module-owned,
    idempotent purge executors through the port in disposable recovery fixtures; keep production replay
    disabled. Acceptance: backup → purge → DB restore → media sync leaves the purged org's rows and
    objects absent or refuses readiness; unrelated orgs survive. Crash mid-replay, unavailable history,
    and a newly discovered app obligation are covered. Validate local storage first; an isolated S3
    drill needs separate credentials/resource isolation and the existing operator gate.

  **Activation boundary:** before the first real upload/erasure requiring this guarantee, establish
  legacy history and retention authority, target/media identity, fail-closed coverage of every restore
  entry and a tested recovery path. Production replay/cutover is unscheduled. Reassess it using that
  evidence and decompose it further into contained Tier 1/2 tasks; if serious irreversible risk remains,
  it requires Tier 3 and cannot execute under this queue's Tier 1/2 constraint. Until activation,
  prohibit recovery that cannot prove preservation of recorded purges. SA339 is not complete merely
  because its preparatory slices land.

## Deferred constraints and references

The [architecture audit](../others/arch-audit.md), [technical audit](../others/tech-audit.md) and
[coherence audit](../others/coherence-audit.md) own deferred findings, watch notes, and their growth
triggers; items stay there until a trigger fires. Standing scope rules, presence contracts, and resource safeguards live
in [decisions](decisions.md) and
[validation policy](validation_policy.md#candidate-review-and-integration).

### Deferred — bap-web post-cutover follow-ups

Project-owned follow-ups; they are not QuickScale tickets.

- Omit the static `/properties/` sitemap entry while public listings are disabled; it currently
  serves a not-found page with HTTP 200.
- Delete the 12 demo listings from the production database (operator-gated).

<a id="deferred-property-portal"></a>

### Deferred — property portal (Track 1)

Not scheduled; re-add to the scheduling table on top of the deployed `bap-web` when it resumes.

**SA153 — Deliver the first property portal using project-owned extensions.**

Target `buenosairesproperties.com` with one React public property surface over a project-owned
JSON read API under the [extension contract](module-extension.md), building on the React pages
and `/api/properties/` the port carried over. No public API in `listings`, no generic property
behavior in generated projects. Module-coupled data on new pages comes through the generated managed
hooks, and project-owned tenant views
run in the generated isolation lane.

**Acceptance:** the served documents (per-request head and crawler summary), the sitemap and
robots views, and the search → detail → inquiry journey with organization isolation pass on the
deployed site, and the extension/tenant declarations pass in `manage.py check`.

**Slices:**
- (j) Close search → detail → inquiry gaps; test organization isolation
  under the restricted role and the extension declarations, with module data accessed through
  the managed hooks (Tier 2-full).
- (f) After (j), deploy and re-prove that journey on the live site
  with operator approval and a tested deploy-revert path (Tier 2-full).

**SA154 — Property-portal capabilities to promote when a project needs them (after SA153).**

Tier 1 inventory review only: promote reusable property/React pages, translations, maps,
saved searches, profiles, syndication, media, paid placement, cross-links or full-text search
only for a concrete consumer, with bounded acceptance, dependencies and a track. Otherwise
drop the item. Tenant schema changes use incremental migrations on the frozen history.

**Unscheduled — React-theme browser coverage (Track 1, Tier 2-full per ordered slice).**
When activated: (A) wire `pnpm test:e2e` into generated CI and prove the existing smoke;
(B) add named journeys with passing browser checks; (C) add a depth-capped link crawler with
bounded traversal tests; (D) run the journeys on Docker within the E2E budget. Each consumes
its predecessor; no open-ended full-site crawl.

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
