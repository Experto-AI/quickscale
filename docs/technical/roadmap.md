# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` (2026-11-04). 0.89.0 closed
> the previous schedule; this schedule addresses the new findings only.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

0.89.0 is live and published; the tree is at 0.90.0. Content-verified contract adoption (SA336),
owner-aware media deletion (SA338), the read-only media inventory (SA339 a), publish-context gate
coverage (SA351), publication-recovery preservation (SA352) and first-organization-only SaaS
creation (SA348 b) are complete.

1. The two open architecture findings, ten technical findings, five coherence items and seven open
   enforcement gaps from the three audits are closed by the required tickets below.
2. SA339 remains optional until the first real upload or erasure; its production activation has a
   separate safety boundary (see [SA339](#track-3--lifecycle-dr-and-cli-contracts)).
3. Every open audit finding is a Tier 1/2 task below or a retained watch with a trigger.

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
  - **No Tier 3 is queued.** Ticket umbrellas with multiple slices are not executable tasks; dispatch
    one listed slice at a time. Tests, docs and generated output belong to the behavior they deliver.
- **Risk stop rule.** Splitting cannot lower a named high risk by itself. Discovery precedes mutation
  if the failure boundary is uncertain. Each slice must establish contained consequences, a reversible
  change and credible verification before editing. A newly established serious data-loss,
  authorization or uncertain disruptive-transition risk stops that slice for further decomposition;
  never relabel it Tier 2 or execute a Tier 3 remainder.
- **Never authorized by a ticket:** blind destructive conversion, rewriting frozen migration history,
  live purge/replay cutover, automatic history backfill, generic orphan deletion, or deletion of the
  only recoverable copy of data. Cleanup may delete only what it can prove it owns.
- **Slice size.** About 5 production files / 2 large modules. Each task names its files. Two tasks
  that share a production file run one after the other, even on different tracks.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload. The queue authorizes implementation
  planning; production operations keep their existing gates.
- **Closeout.** Run the owning change/task gates in [validation policy](validation_policy.md#validation-tiers)
  during work; generator/contract changes also satisfy its release/E2E triggers. Run the release gate
  (`make ci` or `make ci-e2e`, then `make release-gate`) once at release close, and on any task that
  touches shared build, CI or test infrastructure. A task's tests, docs, operator/user guidance, guard
  updates, audit reconciliation and one CHANGELOG line are part of that task.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. A multi-organization redesign is a new product decision. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation boundary. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |

**Global constraints:** every changed emitted or runtime contract is assessed against the vintage gate,
with required adoption steps in its owning task, preserving user edits and lockstep consumers. Do not
infer that every module-only change needs an emitted-file step. Close a linked coherence gap with both
rejecting and accepting controls; do not mark historical unverified items resolved because these pass.

**Seams kept:** `OrgCreateForm.save` as the shared creation boundary; the existing session-writing view
for organization selection; `dr_engine` internals behind a module-neutral port; module-owned idempotent
purge executors; Compose as the owner of its project's containers.

## Schedule and parallel execution

The scheduling table owns each ticket's track, dependencies and release requirement. The audit
integration table owns slice tiers, tracks, dependencies and waves. Task bodies own scope, files and
acceptance.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA347 | Bind interrupted apply progress to immutable intent | 3 | — | Required |
| SA348 | Align SaaS creation and selection with the recorded policy | 2 | — | Required |
| SA349 | Paginate organizations and migrate every consumer together | 1 | SA348 | Required |
| SA350 | Make terminal CLI and batch outcomes truthful | 3 | — | Required |
| SA353 | Accept blank optional form fields | 1 | — | Required |
| SA354 | Bound CRM list queries and preserve contact recency | 2 | — | Required |
| SA355 | Validate blog and listing publication bounds | 2 | — | Required |
| SA356 | Keep social destinations and cached payloads current | 2 | — | Required |
| SA357 | Allow Compose to reconcile its own running backend | 3 | — | Required |
| SA358 | Correct module admission guidance and its review step | 1 | — | Required |
| SA359 | Close automated-prompt and documentation discovery gaps | 3 | SA350, SA358 | Required |
| SA360 | Preserve whitespace in PostgreSQL child-process passwords | 1 | — | Required |
| SA361 | Verify and document the combined release | 1 | SA347, SA348, SA349, SA350, SA353, SA354, SA355, SA356, SA357, SA358, SA359, SA360 | Required |
| SA339 | Prepare independent purge authority and isolated restore reconciliation | 3 | — | Optional |

A dash means functionally independent of every other row. Table order adds no implicit edges. For a
ticket used as a predecessor, all its open slices must finish.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`. A ticket's track is its lead; cross-track slices have explicit ownership below.

```text
         C          D           E            F            G           H            I            J*     K*      L*     M
Track 1: SA353 ───► SA358 ────► SA348(c) ──► SA349 ─────► SA360 ────► SA339(b1)* ─────────────────────────────────► SA361
Track 2: ✓SA348(b) ──────────► ✓SA354(a) ──► SA354(b) ──► SA355 ────► SA356(a) ──► SA356(b) ──► SA339(b2)*
Track 3:                       SA347(b) ──► SA350(a) ──► SA350(b) ─► SA357 ─────► SA359 ─────────────── SA339(c1)* ► (c2)*
Next ready work: SA353 (track 1), SA354 (b) (track 2), SA347 (b) (track 3)
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are earliest scheduling batches, not equal-duration estimates or a global barrier. An optional
`*` wave can overlap required work on other tracks; an unactivated optional item never blocks a
required item. If a task blocks, skip only its dependents and continue with ready independent work.
Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA353 → SA358 → SA348 (c) → SA349 → SA360 → SA339 (b1)* → SA361 | SA348 (c) ← SA348 (b) ✓; SA360 ← track 3 DR changes; SA361 ← all required | SA359, SA339 (b2), SA339 (c2) | Orgs manifests/API/theme handed SA348 → SA349; `dr_engine/primitives.py` borrowed from track 3; owns roadmap/CHANGELOG at closeout |
| 2 | ✓ SA348 (b) → ✓ SA354 (a) → SA354 (b) → SA355 → SA356 (a) → SA356 (b) → SA339 (b2)* | SA339 (b2) ← SA339 (b1) | SA348 (c), SA339 (c1) | Social tests while SA350 (b) owns billing command tests |
| 3 | SA347 (b) → SA350 (a) → SA350 (b) → SA357 → SA359 → SA339 (c1)* → SA339 (c2)* | SA359 ← SA358; SA339 (c1) ← SA339 (b2); SA339 (c2) ← SA360 | SA360, SA361 | Convention/gate tests, `.github/workflows/` |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA353 | yes: no predecessors | yes | after optional-form schema and browser controls pass | after review, serialized queue | — |
| 2 | SA354 (b) | yes: SA354 (a) merged | yes | after note-recency interleaving controls pass | after review, serialized queue | — |
| 3 | SA347 (b) | yes: SA347 (a) merged | yes | after intent/ledger and recovery controls pass | after review, serialized queue | — |

Column meanings:
- **Can start:** every dependency is merged and the track has no active delivery.
- **Ready for handoff:** the task body is complete enough to give a cold session: scope, files,
  acceptance and Tier.
- **Can finish:** which checks must pass before the task counts as delivered.
- **Can merge:** reviewed, focused checks green, and its turn in the serialized queue.

These are scheduling states, not claims that checks passed. Recompute them after each merge.

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA353 | tech `optional-blank-form-fields` | 2-full | 1 | — | C |
| SA348 (a) ✓ | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy`; tech `spa-org-selection-session-stale` | 2-full | 2 | — | C |
| SA358 | coherence `module-manifest-absence-guidance`; gap 39 | 1 | 1 | SA353 | D |
| SA348 (b) ✓ | coherence `saas-organization-creation-cardinality`; gap 41 | 2-full | 2 | SA348 (a) | D |
| SA348 (c) | coherence `saas-workspace-selection-policy`; gap 40; tech `spa-org-selection-session-stale` | 2-full | 1 | SA358, SA348 (b) | E |
| SA354 (a) ✓ | tech `crm-list-n-plus-one` | 2-full | 2 | SA348 (b) | E |
| SA347 (b) | arch `apply-resume-unbound-intent` — pre-effect enforcement and recovery | 2-full | 3 | — | E |
| SA349 | coherence `http-api-shape`; gap 37 | 2-full | 1 | SA348 (c) | F |
| SA354 (b) | tech `crm-contact-timestamp-regresses` | 2-full | 2 | SA354 (a) | F |
| SA350 (a) | coherence `deploy-cancellation-exit-code`; gap 35 | 2-full | 3 | SA347 (b) | F |
| SA360 | tech `dr-password-whitespace-stripped` | 1 | 1 | SA349 | G |
| SA355 | tech `publication-model-bounds` | 2-full | 2 | SA354 (b) | G |
| SA350 (b) | coherence `command-failure-exit-contract`; gap 38 | 2-full | 3 | SA350 (a) | G |
| SA356 (a) | tech `social-save-update-fields-derived-state` | 2-full | 2 | SA355 | H |
| SA357 | tech `cli-up-rejects-own-running-port` | 2-full | 3 | SA350 (b) | H |
| SA356 (b) | tech `social-cache-bulk-invalidation` | 2-full | 2 | SA356 (a) | I |
| SA359 | coherence gaps 32 and 34 | 2-full | 3 | SA357, SA350, SA358 | I |
| SA339 (b1) | arch `media-ownership-unmodeled` — authority contract and isolated store | 2-full | 1 | SA360 | H* |
| SA339 (b2) | arch `media-ownership-unmodeled` — append intent before existing purge | 2-full | 2 | SA339 (b1), SA356 (b) | J* |
| SA339 (c1) | arch `media-ownership-unmodeled` — pre-restore refusal and dry-run plan | 2-full | 3 | SA339 (b2), SA359 | K* |
| SA339 (c2) | arch `media-ownership-unmodeled` — isolated replay/crash acceptance | 2-full | 3 | SA339 (c1), SA360 | L* |
| SA361 | release closeout; audit status reconciliation | 2-full | 1 | every required ticket | M |

The slice table is a dependency DAG: every listed predecessor must merge and pass its owning checks
before the slice starts. Dependencies within a track include queue/resource ordering; they do not claim
that independent defects share a root cause. Ticket-table dependencies are functional only. SA348 (c)
completes SA348; SA347 (b), SA350 (b), SA354 (b) and SA356 (b) complete their umbrellas. SA349 consumes
the settled org UI; SA359 consumes settled cancellation semantics and corrected module guidance; SA360
waits for track 3's DR changes; SA339 slices hand port/schema (b1 → b2) and recorded-intent semantics
(b2 → c1) forward. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: generated theme/forms, publication scripts/workflows and registry projections,
  module-admission prose, the coordinated org pagination slice, and the isolated purge-store contract.
  SA360 temporarily owns `dr_engine/primitives.py` password handling after track 3's DR changes land.
- Track 2 owns: module service/model behavior — backups dispatch, org context and creation, CRM,
  publication input validation, social state/cache and the purge-record writer.
- Track 3 owns: apply ledger/orchestration, remove/up lifecycle, DR metadata/adapter/restore, CLI
  completion contracts, billing reconciliation completion, and prompt/doc discovery gates.
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Join barriers:** SA348 (b) hands its creation/error contract to track 1's UI slice; SA348 (c) hands
  the settled org UI to SA349. SA339 (b1) hands a module-neutral port/schema to (b2); (b2) hands
  recorded-intent semantics to (c1). Do not consume files a sibling is changing.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `migration_upgrade_path.md`, `.github/workflows/`, convention/gate tests and
  generated-project locks. Shared documentation, contract-vintage and release bookkeeping serialize at
  merge even when implementation files are disjoint. SA348 and SA349 own orgs manifests/API/theme at
  different times; SA350 (b) owns billing command tests only while track 2 owns social tests. The
  closeout task SA361 owns shared guides, CHANGELOG, audit status, this roadmap and generated docs.
  Inspect precise write sets before co-dispatch.
- Parallel work requires disjoint write ownership and isolated mutable resources. PostgreSQL/browser/
  Docker checks use distinct databases, Compose projects and ports, or serialize the resource.
  Docker-heavy work follows the [execution policy](validation_policy.md#candidate-review-and-integration).
  Run shared integration and release checks after the join.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes, and any merge in progress. Preserve existing work: commit an explicit reviewed file
list as a labeled WIP checkpoint; never `git add .`, auto-drop a stash or reset/checkout destructively.
Merge `v90` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
the roadmap consistency suite and the task's focused checks. Merge only the reviewed delivery through
the serialized queue, then update the track states.

## Work

Paths are starting points, not permission for unbounded changes. Each implementation plan names its
exact tests before mutation. The acceptance checks below are required future evidence, not recorded
passes. Every task includes its regression tests, relevant guards, user/operator guidance, audit
reconciliation and one CHANGELOG line on delivery. Close a task with `[x]` and collapse it to its title;
a finding closes after its last slice, not its first.

### Track 1 — Generated frontend, guidance and org API

- [x] **SA351 — Enforce publish membership for local and hosted gates.**

- [x] **SA352 — Preserve publication recovery files across retries and interrupts.**

- [ ] **SA353 — Accept blank optional form fields. Tier 2-full; Track 1.**
  **Scope:** normalize blanks or permit them for non-required typed fields without changing the
  server's string payload contract; carry user-owned theme adoption guidance with the fix.
  **Files:** `FormRenderer.tsx` schema/default handling, its frontend tests, a browser fixture.
  **Acceptance:** untouched optional email, URL, min-length and regex text submit and reach the API in
  a browser fixture as well as schema tests. Negative controls catch required blanks and nonempty
  invalid values; positive controls keep valid values' types and payload.
  **Dependencies:** independent of every other delivery.
  **Sizing:** browser integration and generated-theme adoption need planning.
  why → tech `optional-blank-form-fields`

- [ ] **SA358 — Correct module admission guidance and its review step. Tier 1; Track 1.**
  **Scope:** correct the obsolete manifest-less promise and add the named linked-guide admission review
  to the contributor/module-contract guide. No new loader fallback.
  **Files:** `docs/technical/module_architecture.md`, the contributor/module-contract guide.
  **Acceptance:** valid-present, incomplete-present, absent-directory and historical-content cases are
  reviewed against loader behavior and the extension checklist; mandatory manifest/adapter rules agree.
  Doc checks pass; existing loader negative controls are supporting evidence.
  **Dependencies:** queued after SA353 (track order only).
  **Sizing:** one low-risk documentation concern.
  why → coherence `module-manifest-absence-guidance`; gap 39

- [ ] **SA349 — Paginate organizations and migrate every consumer together. Tier 2-full; Track 1.**
  **Scope:** one coordinated API-contract delivery: orgs manifest/page-size setting,
  `PlainListPagination` subclass, deterministic ordering, `frontend_resources` types, generated hooks
  and every `useOrgs`/list/retained operator consumer. Discover and classify all twelve collection GETs
  and composite exceptions. Enumerate consumers and settle lockstep/manual adoption before mutation;
  never release or roll back only half of the payload change.
  **Files:** orgs manifest and API views, `frontend_resources` types, generated hooks, consumers
  found in discovery.
  **Acceptance:** disjoint bounded page arrays over an unchanged dataset; empty past-end page; no
  organization silently lost by clients. Positive controls keep valid composite/upload endpoints.
  **Dependencies:** consumes SA348 (c)'s settled org UI.
  **Sizing:** server, types, clients and contract step must ship together.
  why → coherence `http-api-shape`; gap 37

- [ ] **SA360 — Preserve whitespace in PostgreSQL child-process passwords. Tier 1; Track 1.**
  **Scope:** preserve the password value exactly in `PGPASSWORD` for dump and restore; retain
  normalization only for nonsecret connection fields.
  **Files:** `dr_engine/primitives.py`, its command-builder tests.
  **Acceptance:** leading/trailing whitespace survives both builders. Positive controls keep
  ordinary/missing-password cases; no secret value enters diagnostics.
  **Dependencies:** after track 3's DR changes land (queued after SA349).
  **Sizing:** one low-risk local fix.
  why → tech `dr-password-whitespace-stripped`

- [ ] **SA361 — Verify and document the combined release. Tier 2-full; Track 1.**
  **Scope:** run the release gate once over the joined tree; reconcile audit status, CHANGELOG, this
  roadmap and generated docs. No new behavior.
  **Files:** `CHANGELOG.md`, `docs/technical/roadmap.md`, `docs/others/*-audit.md`.
  **Acceptance:** `make ci` (or `make ci-e2e` when triggered) and `make release-gate` pass; every
  required finding is closed or recorded as a watch with a trigger.
  **Dependencies:** every required ticket.
  **Sizing:** shared release infrastructure and bookkeeping.
  why → release closeout

### Track 2 — Module service and model behavior

- [x] **SA338 — Give uploaded media an owner and a purge deletion path.**

- [x] **SA344 — Dispatch background restore only after commit.**

- [x] **SA345 — Restore tenant context through database failures.**

- [ ] **SA348 — Align SaaS creation and selection with the recorded policy. Tier 2-full; Track 2.**
  **Scope:** follow the one-organization/no-ordinary-switcher decision and resolve the session-staleness
  defect instead of preserving conflicting selection UI. Three ordered slices:
  - [x] (a) **Caller/data-policy discovery.** Recorded in the
    [caller matrix and first-creation contract](../planning/saas-organization-policy-discovery.md).
  - [x] (b) **First-creation invariant.**
  - (c) **Policy-aligned UI and session authority (Track 1).** Remove ordinary SaaS switch/create
    controls from Sidebar/OrgSwitcher and OrgListPage while retaining first onboarding and separately
    sanctioned operator context. Any retained authorized selection uses full document navigation
    through the existing session-writing view.
  **Files:** Sidebar/OrgSwitcher, OrgListPage, their tests, theme adoption instructions.
  **Acceptance:** both ordinary entry surfaces match the policy; first selection without a session and
  retained A→B operator/legacy paths reach flat blog/listings/CRM with the selected session and content,
  tested through actual document/backend behavior, not route changes alone. Negative controls:
  unresolved existing-member selection refuses clearly, never silently chooses another tenant or
  rewrites memberships. Positive controls keep onboarding/operator paths for gap 40.
  **Dependencies:** (c) consumes (b)'s creation/error contract and SA358.
  **Sizing:** session/authorization behavior across browser and backend.
  why → coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy`; gaps 40, 41; tech `spa-org-selection-session-stale`

- [ ] **SA354 — Bound CRM list queries and preserve contact recency. Tier 2-full; Track 2.**
  **Scope:** two slices that serialize shared model/test resources; neither defect depends on the
  other. No unrelated CRM refactor.
  - [x] (a) **List query shape.** Preserve scoped prefetches when rebuilding querysets; annotate
    counts/membership and consume scoped cached tags.
  - (b) **Monotonic note recency.** A conditional atomic update in `ContactNote.save` advances only a
    null/older timestamp.
  **Files:** CRM serializers/querysets, `ContactNote` model, query-count and interleaving tests.
  **Acceptance:** (a) company/stage/contact/deal cases grow from 1 to 50 rows with bounded query counts;
  tags, owner membership and counts retain cross-tenant redaction. (b) A(t1), B(t2), delayed A leaves
  max(t1,t2); editing an existing note preserves its current behavior.
  **Dependencies:** (a) queued after SA348 (b); (b) after (a).
  **Sizing:** PostgreSQL query-shape and concurrency controls.
  why → tech `crm-list-n-plus-one`, `crm-contact-timestamp-regresses`

- [ ] **SA355 — Validate blog and listing publication bounds. Tier 2-full; Track 2.**
  **Scope:** validate constrained titles, tags, featured alt, location and generated slugs before
  persistence, reusing model-owned bounds. No schema change or content rewrite.
  **Files:** blog and listings services, their API tests.
  **Acceptance:** named 200/201 and tag 50/51 boundaries yield success or shaped 400 field errors;
  generated slug limits are covered. Positive control: duplicate-slug 409 remains unchanged.
  **Dependencies:** queued after SA354 (b).
  **Sizing:** one bounded validation class across two modules.
  why → tech `publication-model-bounds`

- [ ] **SA356 — Keep social destinations and cached payloads current. Tier 2-full; Track 2.**
  **Scope:** two slices that serialize social model/admin tests; invalidation remains commit-aware.
  - (a) **Derived partial saves.** Extend `update_fields` only for derived values whose input is being
    persisted.
  - (b) **Bulk-delete invalidation.** Invalidate affected org cache keys on commit through the actual
    admin queryset deletion or a justified model signal.
  **Files:** social models/admin, their tests.
  **Acceptance:** (a) `save(update_fields=['url'])`, reload and inspect public link/embed records: new
  destination/provider metadata is current; empty update_fields is a no-op and unrelated unsaved
  changes stay unsaved. (b) warm public payload, invoke Django's real bulk action, commit: no deleted
  link/embed remains; rollback retains valid cache semantics; another org's cache is unaffected.
  **Dependencies:** (a) queued after SA355; (b) after (a).
  **Sizing:** cache/transaction interaction.
  why → tech `social-save-update-fields-derived-state`, `social-cache-bulk-invalidation`

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

- [x] **SA342 — Make backup migration identity describe the captured schema.**

- [x] **SA343 — Use the privileged migration launcher after forward restore.**

- [x] **SA346 — Remove embedded dependencies with rollback.**

- [ ] **SA347 — Bind interrupted apply progress to immutable intent. Tier 2-full; Track 3.**
  **Scope:** the audit's bounded immutable-intent option.
  - [x] (a) **Intent value/ledger contract.** Delivered additively in core.
  - (b) **Pre-effect resume enforcement.** One gate before embedding or any skip/finalization, carrying
    the bound intent through every recovery-ledger rewrite. Refuse changed/unidentified intent with an
    explicit recover-original or checked fresh-plan path; never auto-reset uncertain effects.
  **Files:** CLI apply context/steps/finalization, end-to-end recovery fixtures, operator guidance.
  **Acceptance:** interrupted-boundary tests for mutable option, added module and changed execution
  choice cannot reach suffix effects or success under old intent. Positive controls: same-intent
  retries preserve state hashes, user edits, adoption IDs and late confirmation. Legacy-ledger and
  downgrade refusal controls included.
  **Dependencies:** independent of every other delivery.
  **Sizing:** interrupted-state recovery across local/remote effects.
  why → arch `apply-resume-unbound-intent`

- [ ] **SA350 — Make terminal CLI and batch outcomes truthful. Tier 2-full; Track 3.**
  **Scope:** separate outcome families with their own controls, following existing rules.
  - (a) **Terminal cancellation.** Discover registered proceed gates with reviewed semantic cases,
    including optional decline-and-continue exceptions; replace contradictory zero-exit tests and
    document the scripting change. Mocked remote effects only; never push or deploy.
  - (b) **Provider batch completion.** Retain later organization progress and the summary, then raise
    `CommandError` for actual operational errors. Inspect the two unknown forms helper boundaries
    before claiming all seventeen commands conform; report unrelated defects separately.
  **Files:** push/deploy callbacks, CLI interaction tests; billing reconciliation command, tests, README.
  **Acceptance:** (a) terminal declines exit 1 across all six reviewed workflows; completed/no-op exit
  0, usage errors 2. (b) provider failure followed by successful work completes nonzero; live/pending
  findings, no outstanding work, successful reconciliation and dry-run stay valid; dry-run lookup
  failure is still failure.
  **Dependencies:** (a) queued after SA347 (b); (b) after (a).
  **Sizing:** user-visible exit-code contract change.
  why → coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract`; gaps 35, 38

- [ ] **SA357 — Allow Compose to reconcile its own running backend. Tier 2-full; Track 3.**
  **Scope:** identify the same Compose project's port owner or let Compose perform conflict detection;
  retain clear refusal for an unrelated process. Bound container inspection/failure handling.
  **Files:** `development_commands.py`, `docker_utils.py`, up/apply lifecycle tests.
  **Acceptance:** in an isolated Compose project, running backend plus option-change apply and
  `up --build` reconcile without manual stop. Negative control: unrelated port occupancy fails clearly.
  Other projects' containers/volumes are preserved.
  **Dependencies:** queued after SA350 (b).
  **Sizing:** Docker integration.
  why → tech `cli-up-rejects-own-running-port`

- [ ] **SA359 — Close automated-prompt and documentation discovery gaps. Tier 2-full; Track 3.**
  **Scope:** derive the four automated command call trees or require reviewed prompt-owner
  registration; discover tracked content docs with documented directory/include exclusions. Preserve
  A-only prose rules rather than applying authority-language checks to every audit/archive.
  **Files:** `test_cli_non_interactive.py`, documentation index/phrasing tests.
  **Acceptance:** negative fixtures (a new automated prompt outside coverage, an orphan doc) fail
  without hand-editing another file list. Positive controls: manifest defaults, scoped operator
  commands, release archives, agent includes and current docs/prompts pass. Convention/gate/doc suites
  pass.
  **Dependencies:** consumes SA350's cancellation semantics and SA358's module guidance; queued after
  SA357.
  **Sizing:** repository discovery gates.
  why → coherence gaps 32, 34

- [ ] **SA339 — Prepare independent purge authority and isolated restore reconciliation. Tier 2-full per slice; Tracks 1–3.**
  **Scope:** conditional architecture work. Immutable backups stay immutable; generic orphan deletion
  and pre-owner object migration remain out of scope. Permanent deletion authority and automatic replay
  are split because together they can create a Tier 3 transition. Production adoption is excluded until
  its separate readiness decision; isolated acceptance is not proof of safe rollout.
  - [x] (a) Inventory report (Track 1).
  - [ ] (b1) **Independent authority contract and store (Track 1).** Module-neutral core port,
    append-only intent schema, pending/terminal/retry semantics and external-to-restored-DB adapter in
    isolated fixtures; plan retention/access/restore independence and legacy history. Acceptance:
    pre-purge DB restore cannot erase the record; unavailable/corrupt storage fails closed; repeated
    writes are idempotent. No retention pruning, data conversion or live cutover.
  - [ ] (b2) **Purge writer integration (Track 2).** Bind orgs to the public port without importing
    `dr_engine` internals; record approved intent before existing deletion; preserve reserved-org,
    provider-state, transaction and post-commit media guards. Acceptance with disposable rows/objects:
    failed write prevents purge, crash/pending intent is resumable, retries do not omit obligations.
    Current state: a core-owned record at `<BASE_DIR>/.quickscale/backups/purge-records/` with
    provisional/committed state is written inside the purge transaction after the row deletes and before
    commit; a failed write, caller-owned outer transaction or disabled autocommit refuses the purge. The
    pre-delete intent ordering and the (b1)/(b2) boxes stay open until their prerequisites and the
    contract review land.
  - [ ] (c1) **Restore refusal barrier and dry-run replay plan (Track 3).** Preflight independent history
    before destructive restore and media sync; refuse missing/unknown/unreconciled authority; produce a
    discovered app-obligation replay plan with unrelated-org exclusions. Acceptance: no destructive
    primitive runs when preflight fails, bypass entry points are covered, readiness cannot be claimed
    with pending intents. No deletion executor.
  - [ ] (c2) **Isolated replay/crash acceptance (Track 3).** Connect module-owned idempotent purge
    executors through the port in disposable fixtures; production replay stays disabled. Acceptance:
    backup → purge → DB restore → media sync leaves the purged org's rows and objects absent or refuses
    readiness; unrelated orgs survive; crash mid-replay, unavailable history and a new app obligation are
    covered. Local storage first; an isolated S3 drill needs separate credentials and the operator gate.
  **Files:** core purge port/store, orgs purge writer, DR restore preflight; named per slice in planning.
  **Acceptance:** per slice above.
  **Dependencies:** per the audit integration table.
  **Sizing:** each slice bounded; together they approach an irreversible transition.
  **Activation boundary:** before the first real upload/erasure requiring this guarantee, establish
  legacy history and retention authority, target/media identity, fail-closed coverage of every restore
  entry and a tested recovery path. Production replay/cutover is unscheduled; reassess with that
  evidence and decompose into contained Tier 1/2 tasks, or it requires Tier 3 and cannot execute under
  this queue. Until activation, prohibit recovery that cannot prove preservation of recorded purges.
  SA339 is not complete merely because its preparatory slices land.
  why → arch `media-ownership-unmodeled`

## Out of scope for this release

<a id="out-of-scope"></a>
<a id="deferred-property-portal"></a>

The property portal chain resumes on top of the deployed `bap-web` when that project resumes; re-add
it to the scheduling table then. Before it starts, settle the extension surface under the
[extension contract](module-extension.md): no public API in `listings` and no generic property behavior
in generated projects.

| Task | Scope | Depends on |
|---|---|---|
| SA153 (j) | Close search → detail → inquiry gaps on `buenosairesproperties.com` over a project-owned JSON read API; test organization isolation under the restricted role and extension declarations, with module data through managed hooks (Tier 2-full). Acceptance: served documents, sitemap/robots, journey with isolation, `manage.py check`. | bap-web resumption |
| SA153 (f) | Deploy and re-prove the journey on the live site with operator approval and a tested deploy-revert path (Tier 2-full). | SA153 (j) |
| SA154 | Tier 1 inventory: promote property/React pages, translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 |
| React-theme browser coverage | (A) wire `pnpm test:e2e` into generated CI; (B) named journeys; (C) depth-capped link crawler; (D) Docker run within the E2E budget. Each Tier 2-full, ordered. | activation |
| bap-web follow-ups | Project-owned, not QuickScale tickets: omit the static `/properties/` sitemap entry while listings are disabled (serves not-found with HTTP 200); delete the 12 demo production listings (operator-gated). | bap-web owner |

No slice migrates or deletes durable records. An irreversible transition stays outside the Tier 2 labels.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| SA339 production activation | 1–3 | First real upload/erasure requiring restore-surviving purge authority. Reassess against the activation boundary and decompose. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** standing scope rules, presence contracts and resource safeguards live in
[decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
The closeout task does not turn audit coverage limits into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
