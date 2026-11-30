# QuickScale v0.91 Backlog

> Release plan: [roadmap.md](roadmap.md) (v0.90). Its Rules, Decisions locked, ownership and
> resuming a track apply here; the audit decisions D1–D15 are in
> [Audit decisions confirmed](roadmap.md#audit-decisions-confirmed).
>
> Edited on `v91` only; the copy on `v90` is the split-time snapshot. After SA397 publishes v0.90,
> this file replaces `roadmap.md` on `v91`.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Schedule and parallel execution

All work here is **After release**: it integrates into `v91` and merges before SA397 only under the
[early lane rule](roadmap.md#schedule-and-parallel-execution). Edges to release tickets (SA397,
SA476) resolve against `roadmap.md`. Check this file with
`roadmap_tool.py <command> --roadmap docs/technical/roadmap-v91.md --upstream docs/technical/roadmap.md`,
and pass `--base v91` to `ready` and `sync`.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA482 | Retire duplicate lifecycle write paths | 3 | SA476 | Optional |
| SA489 | Gate live serving on unfinished restore evidence | 3 | SA482, SA397 | Optional |
| SA490 | Retire redundant gate literals and expired tooling | 2 | QST7 | Optional |
| SA503 | Derive workspace lint, typing and environment checks from the roster | 2 | SA490 | Optional |
| SA504 | Route scoped module tests through the owned database profile | 2 | SA503 | Optional |
| SA508 | Recover update effects with durable ownership proof | 3 | — | Optional |
| SA514 | Use named apply descriptors for the remaining stages | 3 | SA508, SA397 | Optional |
| SA559 | Document removal’s retained data behavior | 3 | — | Optional |
| SA573 | Re-verify post-release update delivery on migrated vintages | 1 | SA397 | Optional |
| SA488 | Retire active checks older than the migrated v0.90 baseline | 1 | SA573, SA397 | Optional |
| SA521 | Publish local media replacements atomically | 3 | SA573, SA397 | Optional |
| SA522 | Separate artifact validation from restore ownership | 3 | SA573, SA482, SA397 | Optional |
| SA519 | Use a single owned outcome for scheduled snapshot capture | 3 | SA522, SA573, SA397 | Optional |
| SA523 | Rehearse exclusive backup maintenance and interrupted cleanup | 3 | SA522, SA397 | Optional |
| SA524 | Enforce exclusive maintenance for prune, pins and restore sources | 3 | SA523, SA573, SA397 | Optional |
| SA525 | Publish verification reports without losing history | 3 | SA522, SA573, SA397 | Optional |
| SA528 | Serialize invitation revoke and acceptance | 2 | SA573, SA397 | Optional |
| SA529 | Make organization slug promotion atomic | 2 | SA528, SA397 | Optional |
| SA530 | Validate Forms answers through the scalar field contract | 4 | SA397, SA573 | Optional |
| SA531 | Render Forms field feedback and required state through the kit | 4 | SA530, SA397 | Optional |
| SA532 | Bound Forms retention work by batch | 4 | SA530, SA573, SA397 | Optional |
| SA533 | Preserve analytics request policy in Forms adapters | 4 | SA530, SA397 | Optional |
| SA534 | Validate CRM nested notes before merging parent context | 4 | SA397, SA573 | Optional |
| SA535 | Classify the public Billing pricing page through the kit | 4 | SA573, SA397 | Optional |
| SA537 | Wire the Stripe portal and confirmed cancellation in Billing | 4 | SA535, SA397, SA573 | Optional |
| SA538 | Preserve Billing provider failure classification | 4 | SA537, SA397 | Optional |
| SA539 | Protect media writes when a Blog insert fails | 4 | SA397, SA573 | Optional |
| SA540 | Bind Social cache fill to publication generation | 4 | SA397, SA573 | Optional |
| SA541 | Prove disabled provider projections on a configured profile | 4 | SA397, SA573 | Optional |
| SA551 | Cache full-page and fragment responses by their actual variants | 1 | SA573, SA397 | Optional |
| SA552 | Use a bounded report decoder and dependable throttle | 1 | SA573, SA397 | Optional |
| SA553 | Bound discarded browser report work | 1 | SA552, SA397 | Optional |
| SA554 | Keep enhanced Blog taxonomy navigation and its metadata in sync | 4 | SA539, SA551, SA397 | Optional |
| SA555 | Use the kit controls for VIEW-AS | 2 | SA397, SA573 | Optional |
| SA564 | Check post-redirect-get at its shared behavior boundary | 4 | SA531, SA397, SA581 | Optional |
| SA567 | Classify Social public pages in both runtime modes | 4 | SA397, SA573 | Optional |
| SA568 | Give account paths one effective owner | 2 | SA573, SA397 | Optional |
| SA527 | Scope profile saves to user-editable fields | 2 | SA573, SA568, SA397 | Optional |
| SA536 | Exclude anonymous Auth utility pages from search indexing | 2 | SA568, SA397 | Optional |
| SA569 | Retain provider configuration through module disable | 4 | SA541, SA397 | Optional |
| SA557 | Apply direct typed snapshot reads where rule 42 governs | 4 | SA569, SA397, SA581 | Optional |
| SA570 | Replace stale adoption witnesses without rewriting history | 1 | SA488, SA397 | Optional |
| SA571 | Validate adopted package proof against the effective pin | 1 | SA570, SA397 | Optional |
| SA574 | Verify a backend’s zero-send result is a delivery failure | 4 | SA569, SA397 | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 4 | SA397, SA573 | Optional |
| SA581 | Retire the closed SA267 split-parity controls | 2 | SA490 | Optional |
| QST7 | Remove ticket IDs from scripts, Make, CI and gate data | 2 | SA397 | Optional |
| QST9 | Enforce ticket-ID placement across the tree | 2 | QST7, SA397 | Optional |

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
| 1 | — | — | SA573 → SA488 → SA551 → SA552 → SA553 → SA570 → SA571 |
| 2 | — | — | QST7 → SA490 → SA503 → SA504 → SA581 → QST9 → SA528 → SA529 → SA555 → SA568 → SA527 → SA536 |
| 3 | — | — | SA508 → SA559 → SA482 → SA489 → SA514 → SA521 → SA522 → SA519 → SA523 → SA524 → SA525 |
| 4 | — | — | SA530 → SA531 → SA532 → SA533 → SA534 → SA535 → SA537 → SA538 → SA539 → SA540 → SA541 → SA554 → SA564 → SA567 → SA569 → SA557 → SA574 → SA576 |

```text
         Before migration                Before publication     After release
Track 1: — ► — ► SA573 → SA488 … SA571
Track 2: — ► — ► QST7 → SA490 … SA536
Track 3: — ► — ► SA508 → SA559 … SA525
Track 4: — ► — ► SA530 → SA531 … SA576
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA573 | in progress in `quickscale-wt-track1` (12 commits ahead) | no: waits for publication closeout | task tier | into `v91` after review, serialized queue | SA397 |
| 2 | QST7 | no: SA397 | no: idle until SA397 (QST13 runs on `v90` first) | release tier | into `v91` after review, serialized queue | SA397 |
| 3 | SA508 | in progress in `quickscale-wt-track3` (dirty tree) | yes: second triage recorded (2026-11-30), final cycle | task tier | after a clean review of `09e807fd9..HEAD`, serialized queue | — |
| 4 | SA530 | in progress in `quickscale-wt-track4` (1 commits ahead) | no: waits for SA397 and SA573 | task tier | into `v91` after review, serialized queue | SA397, SA573 |

Track 3 runs SA508 in the early lane; Track 4 waits for SA397 and SA573.
Track 1 and Track 2 start here after publication closeout. SA564 and SA557 wait for SA581 because
all three change the module-convention tests.

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. The archive, schema and replay fence is a watch (writer authority fencing) under Deferred and monitored; SA482 removes the legacy lease branches. |
| `upgrade-path-manual-ledger` · Generated-project upgrades | Expire obsolete active predicates in SA488 and SA570 without altering historical IDs. SA476 and SA573 verify which downstream files receive the behavior. |
| `apply-step-ids-persisted-positional` · Apply checkpoint contract | SA511b delivered the live-target retry and migration-stage schema ownership. SA512 protects the effective module set; SA513 preserves provenance and reconciles a restart. SA514 moves the remaining stage consumers onto the same contract. |
| `project-recovery-admission-procedural` · Project recovery admission | SA508 adds update’s command-specific recovery evidence to the project lock owner; SA507 delivered removal’s durable record and admission. |

The `restore-source-evidence-unbound` watch stays under Deferred and monitored in `roadmap.md`. A named adjacent
finding can share the same task when it has the same owner and proof. SA478 keeps the three rule
37 exception retirements. Coherence `module-runtime-step-help-text` stays exempt: it predates the runtime-adoption rule.

SA531 consumes the fired `kit-form-markup-two-sources` watch and SA570 the fired
`ui-contract-not-kit-surface-bound` watch. Other watches follow their recorded triggers. Coherence gaps
without a demonstrated defect, unverified historical IDs, and source-only package concerns
remain verification scope with SA476 as applicable.

## Work

Paths are starting points, not permission for unbounded changes. See
[reading a task](roadmap.md#work) for finding slugs, rule numbers, gates and compact entries.
Close a task with `[x]`, collapse it to its title; a finding closes after its last slice, not its first.

### Track 1 — Generated frontend, guidance and org API

#### Post-release audit work

- [ ] **SA488 — Retire active checks older than the migrated v0.90 baseline. Tier 2-full, Track 1.**
  After release. **Scope** Set the direct-upgrade floor to the migrated v0.90 baseline and retire
  eligible older active predicates while preserving immutable history and existing adoption IDs.
  Document how older sites reach the migrated baseline through the existing migration or adoption
  path, including v0.89. Require a reason for any new manual step affecting a user-owned target.
  **Files** `project_contract.yml` schema/loader, `scripts/check_project_contract_vintage.py`,
  `scripts/_vintage_adoption.py`, upgrade guidance and focused tests.
  **Acceptance** Rerun SA573’s two migrated-v0.90 upgrade fixtures with the new floor in effect.
  A pre-floor fixture receives a clear intermediate-path instruction. Exercise that documented
  path from a representative v0.89 fixture. Current applicable checks still reject missing
  adoption and the historical evidence remains readable. **Decision** D14.
  **Dependencies** SA573, SA397. **Gate** Task tier and the vintage gate.
  why → arch `upgrade-path-manual-ledger`
  Record the exact baseline and the active predicates being retired, with the evidence owner
  for each. Keep the separate website-migration donor window under its existing policy.

- [ ] **SA573 — Re-verify post-release update delivery on migrated vintages. Tier 2-full, Track 1.**
  After release. **Ownership** disposable fixtures from both migration shapes and installed-version
  update proof. **Scope and acceptance** Apply the supported version upgrade and sealed update to
  both migrated v0.90 fixtures, using the site inventories in the [M5 intake rehearsal](../planning/beta-site-migration.md#candidate-fixture-rehearsal-v090) and a sealed candidate with
  an observable module or managed-output change. Verify the new behavior after a normal redeploy,
  compare user-owned files before and after, and run status for managed drift. Use these fixtures
  as the baseline for SA488 and the deferred site-facing batches. Flag any site edit that defeats
  the D1 delivery assumption.
  **Audit** `upgrade-path-manual-ledger` `public-page-seo-head` `auth-single-allauth-mount`. **Dependencies** SA397.
  Save the baseline and candidate SHAs, artifact provenance, redeploy and status commands,
  ownership comparisons and observed behavior. Dependent tasks reuse both fixture shapes and
  rerun the affected assertions against their own candidate when claiming D1 delivery.

- [ ] **SA551 — Cache full-page and fragment responses by their actual variants. Tier 2-fast, Track 1.**
  After release. **Ownership** kit htmx and cache helpers. **Scope and acceptance** Vary on every
  request field used for history selection and preserve explicit revalidation. Exercise full,
  fragment and restore responses and explicit no-cache.
  **Audit** T `ui-htmx-history-vary`,`ui-public-cache-overwrites-no-cache`. **Dependencies** SA573,
  SA397.

- [ ] **SA552 — Use a bounded report decoder and dependable throttle. Tier 2-full, Track 1.**
  After release. **Ownership** kit reporting parser and cache limiter. **Scope and acceptance**
  Bound parsing and treat unsupported structure as bad input. Use a real atomic budget in the
  supported fallback with backend-specific tests. Exercise concurrent no-Redis reports, Redis and
  valid shallow input.
  **Audit** T `ui-client-report-json-depth`,`ui-database-cache-throttle-count-race`. **Dependencies**
  SA573, SA397.
  Use the supported database-cache production profile alongside Redis. Preserve the configured
  budget and time window, and assert the concurrent accepted count and expected bad-input and
  throttled responses. Document the parser's supported shape and bound.

- [ ] **SA553 — Bound discarded browser report work. Tier 2-fast, Track 1.**
  After release. **Ownership** `quickscale_ui/src/quickscale_ui/reporting.py`. **Scope and acceptance** Apply the budget
  before normalizing a discarded report while preserving the accepted report format. Verify excess
  reports never reach normalization.
  **Audit** T `ui-report-normalizes-dropped-entries`. **Dependencies** SA552, SA397.

- [ ] **SA570 — Replace stale adoption witnesses without rewriting history. Tier 2-full, Track 1.**
  After release. **Ownership** adoption checks and module witness evidence. **Scope and acceptance**
  Keep prior IDs and their recorded evidence readable. Where the witness changes a check,
  target or class, issue a new ID under the locked identity rule and prove the transition for
  an already-adopted project. Use the active window and behavior witnesses to replace
  overlapping finalizer text checks without admitting a stale release, including the kit step that
  witnesses only `*KIT_APPS`. Exercise older installed fixtures and idempotent status.
  **Audit** `upgrade-path-manual-ledger` arch `ui-contract-not-kit-surface-bound`. **Dependencies** SA488, SA397.

- [ ] **SA571 — Validate adopted package proof against the effective pin. Tier 2-full, Track 1.**
  After release. **Ownership** package adoption classifier and status view. **Scope and acceptance**
  Re-adjudicate active package proof from the authoritative installed support and lock state. Test a
  supported upgrade, a downgraded package and a partial project install. Preserve recorded history.
  **Audit** A `package-proof-reads-core-pin-only`,`package-step-pin-not-self-satisfying`.
  **Dependencies** SA570, SA397.
  Define the proof from the declared version bounds, effective resolved lock entries, and
  installed distribution metadata for core and UI. Test a mismatch in each source and a missing
  distribution. An unsupported or incomplete install must leave current adoption proof unsatisfied.

### Track 2 — Module service, model behavior and convention gates

#### Post-release audit work

- [ ] **SA490 — Retire redundant gate literals and expired tooling. Tier 2-full, Track 2.**
  After release. **Scope** Delete the expired scope-guard tooling and its Makefile lines. Replace
  `EXPECTED_GATE_COUNT` with coverage of the registered gates against actual Make and CI
  consumers, using `gate_registry.json` as the source. Remove the superseded literal check. **Files** the SA117 scripts, `Makefile`, the gate
  registry tooling and generated CI. **Acceptance** Every remaining gate is in the registry; no
  hand-pinned gate count; the deleted tooling has no caller. **Dependencies** QST7 (it renames the SA117 files this task deletes). Consume the final promotion gate layout. **Sizing**
  Deletions plus one derived count. **Gate** Release tier (shared build and CI).
  why → arch `parity-gates-instead-of-single-source`

- [ ] **SA581 — Retire the closed SA267 split-parity controls. Tier 2-full, Track 2.**
  After release. **Ownership** the files in the purpose-based split-control inventory produced by QST7. Inventory
  `scripts/tests_module_conventions/*_parity.py` and top-level `*_parity.py` controls by
  diagnostic family and owning rule. **Scope and
  acceptance** For each control, confirm whether it pins a closed split (frozen pre-split
  diagnostics, private-helper import rules) or a live parity contract. Delete split
  controls once every diagnostic they pin is asserted by the rule's own behavior tests; move any
  uncovered case into those tests first. Keep live parity checks and give each kept file a
  one-line reason. The rules' own tests and the module-conventions suite pass. Record the before and after coverage command,
  per-rule branch baseline and retained file inventory. Branch coverage must not drop.
  **Sizing** Test-only deletions across about 21
  files (~8.4k lines), no production change; dispatch in two slices (module conventions, then
  top-level gates) if review load needs it. **Dependencies** SA490.
  **Gate** Task tier with the module-conventions suite
  and the gate-registry checks.
  why → arch `parity-gates-instead-of-single-source`; "Remove a copy, never only add a station"

- [ ] **SA503 — Derive workspace lint, typing and environment checks from the roster. Tier 2-full, Track 2.**
  After release. **Ownership** workspace roster and static-check dispatch. **Scope and acceptance**
  Discover eligible workspace members once and consume explicit owned exceptions. Prove a newly
  eligible package reaches each applicable gate and a deliberate exclusion is honored.
  **Audit** `workspace-static-roster-scope` `root-poetry-venv-scope`. **Dependencies** SA490.
  Use the root workspace membership and package manifest metadata to identify eligible
  members. List each exception with an owner and the lint, typing and environment checks it
  affects. Include a newly eligible package and one explicit exclusion in the same control.

- [ ] **SA504 — Route scoped module tests through the owned database profile. Tier 2-full, Track 2.**
  After release. **Ownership** Make scoped test dispatch and module integration runner. **Scope and
  acceptance** Delegate database scopes to the existing owned PostgreSQL and coverage runner. Prove
  a scoped test starts without an ambient database and focused pure checks stay light.
  **Audit** T `scoped-module-test-profile`. **Dependencies** SA503.
  List the database-backed scopes and pure targets with their Make invocations before
  editing dispatch. Run the selected PostgreSQL scope without an ambient database and verify
  the existing runner owns its setup and teardown.

- [ ] **SA555 — Use the kit controls for VIEW-AS. Tier 2-fast, Track 2.**
  After release. **Ownership** orgs VIEW-AS fragments and kit control templates. **Scope and
  acceptance** Keep the existing authorized form and method while using the kit control renderer.
  Verify keyboard semantics and role-based availability.
  **Audit** `orgs-view-as-kit-controls`. **Dependencies** SA397, SA573.

- [ ] **SA528 — Serialize invitation revoke and acceptance. Tier 2-full, Track 2.**
  After release. **Ownership** orgs invitation state transition. **Scope and acceptance** Use one
  locked invitation-state transition for both writers and keep authorization semantics and mail
  outcomes. Test mutually exclusive terminal outcomes and ordinary acceptance.
  **Audit** T `orgs-invite-revoke-accept-race`. **Dependencies** SA573, SA397.
  Check both race orders and assert only the winning transition changes state. Preserve the
  already-completed or unavailable invitation responses for the losing action.

- [ ] **SA529 — Make organization slug promotion atomic. Tier 2-full, Track 2.**
  After release. **Ownership** orgs promotion command and mutation helper. **Scope and acceptance**
  Keep preview read-only and apply the entire database set in one transaction. Inject failure after
  an earlier successful write and prove rollback and normal complete promotion.
  **Audit** T `orgs-promotion-atomicity`. **Dependencies** SA528, SA397.

- [ ] **SA568 — Give account paths one effective owner. Tier 2-full, Track 2.**
  After release. **Ownership** the Auth module manifest and URLconf, managed URL generation, and the standalone
  Auth setup instructions. **Scope and acceptance**
  Align mount priority around one canonical owner while preserving supported reverse names and
  aliases. Inspect effective nested paths with Auth enabled and disabled.
  **Audit** `auth-single-allauth-mount`. **Dependencies** SA573, SA397.
  Use direct allauth for its account routes and keep QuickScale's named namespace for its own
  routes. Inventory documented reverse names and the two site records. Escalate any required
  alias the canonical resolver cannot support before deleting it. Exercise duplicate-path
  rejection and valid distinct routes under a shared prefix.

- [ ] **SA527 — Scope profile saves to user-editable fields. Tier 2-full, Track 2.**
  After release. **Ownership** auth profile form and save path. **Scope and acceptance** Write only
  profile fields and preserve concurrent authoritative account changes. Exercise a stale form
  instance and normal profile refresh.
  **Audit** `auth-profile-stale-user-write`. **Dependencies** SA573, SA568, SA397.
  Use the profile form’s declared editable fields as the write set. Verify two saves from a
  stale form instance with an authoritative account field changed by a concurrent writer.

- [ ] **SA536 — Exclude anonymous Auth utility pages from search indexing. Tier 2-full, Track 2.**
  After release. **Ownership** auth templates and kit/auth metadata adapter.
  **Scope and acceptance** Serve titles and explicit noindex on anonymous sign-in, sign-up and
  recovery pages. Exercise the routes and verify public landing metadata and normal account
  navigation. **Decision** D7.
  **Audit** `public-page-seo-head`. **Dependencies** SA568, SA397.
  Enumerate sign-in, sign-up and each supported recovery route from the effective SA568 resolver.

#### Roadmap tooling and ticket-ID sweep

The board carries these tickets in Track 2's queues. Track 2 runs these `Optional` tickets in its
slack. Emitted ticket-ID cleanup is deferred to N11 without changing the vintage gate or adding an adoption step for comment-only changes. QST7 and QST9 wait for SA397. The optional sweep
does not gate publication. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. QST7 preserves behavior
and updates references required by file renames. Skip files another active delivery is changing, checking each track against its
integration branch and inspecting its working tree. QST9 sweeps the skipped files.

- [ ] **QST7 — Remove ticket IDs from scripts, Make, CI and gate data. Tier 2-full, Track 2.**
  After release. **Files** `scripts/gate_registry.json`, `scripts/sa117_scope.json`, the Makefile and `.github/workflows/`. **Scope** About 630 references under `scripts/`. Rename the
  `scripts/*sa117*` files and `scripts/sa117_scope.json` by purpose; drop `(SAnnn)` from CI job names at
  their source of truth (`scripts/gate_registry.json` and the CI generation check); rewrite
  `decision_ref` and rationale text in `scripts/security_suppressions.json` and
  `scripts/secret_scan_suppressions.json` after reading their validators. Record a purpose-based inventory for SA490 and SA581 before removing the old discovery
  markers. Update generated CI, every job-name consumer, affected callers and validator inputs
  with their renames. **Acceptance** The assigned files pass the ticket-ID rule, gate parity
  and CI generation checks. **Dependencies** SA397. **Gate** Release tier (shared CI and build
  infrastructure).

- [ ] **QST9 — Enforce ticket-ID placement across the tree. Tier 2-fast, Track 2.**
  After release. **Scope** Sweep the files QST4–QST8 skipped. Add
  `roadmap_tool.py check-ids` using the path and identity exceptions in Rules. Detect standalone
  IDs and IDs in names with underscore or hyphen separators, case-insensitively. Keep the
  self-test examples and immutable ID exceptions scoped to their explicit locations and values. Read the identity and emitted-text exceptions from [ticket-ID exceptions](../planning/ticket-id-exceptions.md). **Files** `scripts/roadmap_tool.py`, `docs/planning/ticket-id-exceptions.md`,
  `scripts/test_roadmap_tool.py`, the skipped files. The QST5-skipped lifecycle files are
  `quickscale_core/src/quickscale_core/apply/ledger.py`, `quickscale_cli/src/quickscale_cli/commands/{_state,_steps,_apply_intent}.py`,
  `quickscale_devtools/src/quickscale_devtools/website_migration/{constants,planning,verification_environment}.py`;
  emitted template and renderer text stays unchanged until N11. **Acceptance** The check passes on the tree and rejects an added
  uppercase, lowercase, or underscore-embedded ID. Accept a preserved adoption identity and
  reject the same spelling in unrelated prose. **Dependencies** QST7, SA397. **Gate** Task tier.

### Track 3 — Lifecycle, DR and CLI contracts

#### Post-release audit work

- [ ] **SA482 — Delete the legacy lease branches and the retired purge journal. Tier 2-full, Track 3.**
  After release. **Scope** Make the non-PostgreSQL unit harness take the lease and delete the
  non-lease marker branches in `dr_engine/_restore.py`. Remove retired journal writers
  from the runtime facade and delete write-only journal code. Preserve the one-shot read-only import for the
  journals older releases wrote. Use `quickscale_core.runtime.purge_authority` and orgs'
  `quickscale_orgs_import_journal_history` as compatibility boundaries. Inventory the
  purge/lifecycle registrar callbacks the audit counts and guard the approved set at ten or
  fewer hooks, with one path per hook. **Files** under `quickscale_core/src/quickscale_core/`:
  `dr_engine/_restore.py`, `runtime/__init__.py`, `runtime/purge_records.py`,
  `runtime/purge_authority.py`, `purge_records.py`, `_purge_authority_journal.py` (keep its
  read-only legacy reader) and `_purge_authority_events.py`; the purge registrar, the orgs
  journal import command, and their owning tests. **Acceptance**
  The restore flow always uses the lease. The facade exposes the one-shot read-only import
  and the restore and replay PostgreSQL suites pass. **Dependencies** SA476. **Sizing** Mostly deletion. **Gate** Task tier with the
  core DR and orgs PostgreSQL suites. why → arch `recovery-lifecycle-protocol-unowned`

- [ ] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**
  After release. **Scope** An orgs middleware returns 503 with a maintenance page while the replay marker is set
  (core stays module-neutral); the runbook says to restore from the CLI or a one-off job, not the web
  admin. **Files** an orgs middleware module, its registration, tests, the backups runbook. **Acceptance** Pages and readiness return 503 while the marker is set and recover after
  it clears. Ordinary requests perform at most one inexpensive marker read. **Dependencies** SA482 and SA397. Prove the maintenance response against an already-running process. M5 uses traffic isolation (D4). **Sizing** One middleware.
  **Gate** Task tier with the orgs PostgreSQL suite. why → arch `async-work-has-no-owner`
  Return 503 from `/ready/` while restore evidence blocks serving, and keep `/healthcheck/`
  independent under D8. Explicitly list middleware bypass paths and distinguish an absent
  marker from unavailable evidence. Bound the normal request path to one inexpensive marker
  read and exercise both endpoint outcomes during recovery.

- [x] **SA507 — Give removal a durable recovery record. Tier 2-full, Track 3.**

- [ ] **SA508 — Recover update effects with durable ownership proof. Tier 2-full, Track 3.**
  After release. **Ownership** update journal, ownership checks and finalization. **Scope and
  acceptance** Record intended digests before tracked replacement and recognize exact owned pre- or
  post-images on resume. Test legacy journals, partial mutation and later user edits. Keep manual
  reconciliation for unknown evidence. **Decision** D2.
  **Audit** `update-resume-fail-closed-wedges` `project-recovery-admission-procedural` D2. **Dependencies** —.
  Use preexisting authoritative evidence for legacy records that lack an intended digest,
  or refuse without clearing the journal. Enumerate clearable terminal states and preserve
  unknown or user-edited files until manual reconciliation.
  **Threat model.** Interruption at any step then a re-run; in scope: the operator continuing an update and the QuickScale mutators that admit under `.quickscale/state.lock` (apply, update, remove, deploy); non-QuickScale writers and filesystem or power failure inside a journal write are out of scope.
  **Progress.** Checkpoint `197551a23` on `wt-track3`, not merged; the change tier is green
  (lint, typecheck, 390 focused) and the task tier is red on two tests and the 89.96% CLI coverage
  floor. The 2026-11-30 triage's seven findings were delivered; the cycle-1 and cycle-2 reviews then
  delivered the structural ownership work, but the final confirmation round found the cross-path
  state intent and left the dangling module-root regression and closeout open. **Triage (user,
  2026-11-30, second):** (1) and (2) kept; (3) kept except
  `test_compose_namespace_recovery::test_startup_binding_survives_parent_exit_under_a_changed_namespace`,
  which also fails on `v91` at `339866cf4` and moves to a pending lead. This is the final cycle: it
  delivers only these criteria, and a new review finding blocks only under **Review convergence**
  (in the threat model, with a control that fails on the delivered tree); every other finding is a
  pending lead.
  **Closure criteria (blocking).** (1) The state intent digest is bound to `.quickscale/state.yml`
  only; a staged copy of the state at `.quickscale/config.yml` refuses and a public retry preserves
  the copy, HEAD, index and journal. (2) A dangling symlink at a deleted module root refuses through
  a checked-in public retry, leaving the link, HEAD, index and journal unchanged (the `lexists`
  checks are in place; the control is missing). (3) The task-tier gate passes apart from the
  pre-existing Compose namespace failure: update
  `test_module_config_extended::TestFacadePatchTargets::test_patched_entry_writer_flows_through_module_sync`
  for the new `on_prepare`/`on_publish`/`stage_dir` keywords and reach the 90% CLI coverage floor. (4) The task closes, its
  dependency edge is removed and the technical finding is marked resolved only once these controls
  pass; a blocked delivery keeps this advanced body and withholds the changelog entry.
  **Slices.** C (next): `_module_update_ownership.py` (bind `state_intent` to
  `.quickscale/state.yml`), `test_update_journal.py` and `test_module_update_ownership.py` (the
  copied-state refusal and the dangling module-root public retry), `test_module_config_extended.py`
  (the facade-patch expectation), coverage tests only if still below 90%, then **Docs and close**.
  D (pending leads, not this ticket): the non-merge status ` -> ` parser, the absent nested-pin path
  and the public no-op retry. A/B (delivered): the checkpoint's journal, conflict, ownership,
  wheel, set-commit and legacy-state work.
  **Resume.** Read `git log -1 197551a23` first. The next delivery reviews `09e807fd9..HEAD` as one
  delta, checkpoint included.
  **Plan** (delivered except **Docs and close**, withheld until the seven controls pass)
  - **Files:** `quickscale_cli/src/quickscale_cli/commands/_module_update_journal.py` (v3 closed schema with `phase` and `intents`, legacy v1/v2 readers, intent/phase helpers and the clear gate); `_module_update_ownership.py` (accept a recorded intended image for a tracking path's worktree and index and the exact intended dependency-repin module image, including a repinned worktree paired with an independently proved post-pull index; keep the existing baseline, target, recorded-output and target-with-baseline-`pyproject.toml`-pin rules for every other module); `_module_update.py` (phase transitions, intend-then-publish in `_finalize_update_set`, clear only through the complete proof); `_module_update_io.py` (staged publication of dependency entries, lockfile and managed wiring); `_module_update_target.py` (record an intent for every tracking path and dependency repin before its phase writes); `quickscale_core/src/quickscale_core/schema/_state_writer.py`, its `state_schema.py` save signature and the `ProjectStateManager.save_state` pass-through in `quickscale_core/src/quickscale_core/project_state_manager.py` (exact published state bytes exposed to the intent recorder before the atomic rename); the minimal prepare/publish seams in `quickscale_cli/src/quickscale_cli/utils/_dependency_sync_ops.py` and `module_wiring_manager.py`; `quickscale_cli/tests/commands/test_update_journal.py`, `test_update_wiring_regeneration.py`, `test_update_seal.py`, `test_module_update_ownership.py`, `test_operation_admission.py` and `test_update_local_changes.py`; `docs/technical/implementation_contract.md`, `decisions.md`, `user_manual.md`, `plan-apply-system.md`, `module_architecture.md`, both audits and one CHANGELOG line.
  - **Journal format:** v3 adds `phase` (`prepared`, `mutating`, `finishing`, `committed`) and `intents` (project-relative path to the planned `blob256:`/`tree256:` image); v1/v2 stay readable with no phase or intents and gain no new authority; an older reader refuses a v3 journal (fail closed), documented as the mixed-version limit. The journal stays recovery intent, never applied state.
  - **Intended images:** before each tracked replacement, compute the exact bytes or tree the transaction will publish, record its digest in `intents` under the held lock, then publish atomically; after publication record the post-write output digest as today. State builds its canonical payload and records the digest of the exact staged bytes before the rename; the dependency entries (including the module `pyproject.toml` repin) and managed wiring are prepared in a staged copy, and the module tree's intended digest is recorded before the repin publishes; the lockfile is refreshed in an isolated copy and its verified bytes published. A crash after the intent but before publication leaves the baseline live; a crash after publication but before the output receipt leaves the recorded intent live, so the resume can prove the transaction's own bytes in both windows.
  - **Resume:** a tracking path's worktree and index are each owned when the digest is the pre-update baseline, a recorded post-write output, a recorded intended image, or absent (the mid-restore state); a module tree's worktree is owned only by the exact baseline, the exact target, a recorded post-write output, the existing target-with-baseline-module-`pyproject.toml` pull exception, or the exact intended dependency-repin image recorded before that repin published, while its index may hold an independently proved post-pull image (the exact target or the target with the baseline pin) even when the worktree is the intended repin image; each side is checked against its own owned set, any other combination refuses, and unrelated module edits still refuse. Unknown or user-edited bytes refuse before any restoration and keep the journal; ignored files and region-outside edits stay refused as today. Pre-publication stages live under the journal's transaction-owned staging root (`.quickscale/update-staging/<journal-id>/` on the same filesystem, or a state-writer stage whose name carries that id); the retry treats every entry there, including an empty or partial stage, as the transaction's own, removes only that root after proving its name matches the journal id, and refuses any other file.
  - **Phases and terminal states:** `prepared` when the journal is written, `mutating` before the first pull, `finishing` before the first finalize write, and `committed` only immediately after a set commit that moved `HEAD`. One clear rule: clear after a just-completed set commit in this process, or when the resumed complete proof holds (every target/state/tree matches and the tree is clean). A successful no-op that skips the commit clears in-process without a `committed` record, so a crash before that clear re-runs the no-op; a lost `committed` write after a set commit clears through the complete proof; a `committed` record whose proof fails refuses and keeps the journal; a legacy v1/v2 journal clears only through the complete proof. `prepared`, `mutating` and `finishing` without the proof, and any unknown phase, never clear; every refusal keeps the journal and reports manual reconciliation.
  - **Tests — interruption:** inject a stop between each intent and its publication, and between each publication and its output receipt, at the state, dependency (including a module `pyproject.toml` repin that differs from both baseline and target), lockfile and wiring boundaries; prove the resume completes from the baseline, the recorded intended image or the transaction-owned stage, and that a control with an unrelated later edit still refuses. Include a real pull that preserves the baseline module pin, repins the dependency, and stops after publication but before the receipt and before `git add`: both resume checks accept the repinned worktree with the post-pull index, while a staged edit that differs from both refuses. Kill immediately after the transaction stage is created (empty stage), after it is written but before the rename, and at each phase boundary, and prove one coherent resumed set while a foreign file in `.quickscale/` still refuses.
  - **Tests — coverage:** legacy v1/v2 load, resume from baseline/target/recorded outputs, and refuse an unproven legacy state while keeping the journal; the clear controls (a lost `committed` write after the set commit, an unproved `committed` record, a proven legacy completion, and a crash after the no-op's finalize returns before its clear re-running rather than clearing on record); a forged/unknown phase or intent refuses; the closed-schema, duplicate-target, malformed-digest, ignored-file, region and committed/uncommitted/staged user-edit controls stay green; a later module edit after a dependency repin refuses; the existing real-pull target-with-baseline-`pyproject.toml`-pin resume control stays green; the combined repinned-worktree/post-pull-index acceptance and its staged-edit refusal stay green; apply, deploy and remove admission read the v3 journal through the existing loader.
  - **Docs and close:** document the intended image, phase vocabulary and manual-reconciliation rule in the update contract and operator guidance; record the tech finding 27 and arch finding 5 (update part) resolutions; close SA508 on the v91 board with one CHANGELOG line and remove its schedule row and dependency edges. Task tier full gate `make check QUIET=1` (no second CLI unit run); no generated-project lane or vintage gate; the release tier is deferred while v0.91 has other open items.
  - **Stop conditions:** a tracked replacement can publish without a durable intended-image record; any unowned or user-edited byte can be accepted; a journal clears without a just-completed set commit, a just-returned no-op finalize, or the complete proof, or a `committed` record clears while its proof fails; a pre-publication stage outside the journal-id staging root is accepted, or an empty/partial transaction stage is misread as operator work; a repinned worktree and its post-pull index are not both accepted when each matches its own owned set, or an unrelated staged edit is accepted; a prepare/publish seam cannot publish the planned image atomically within the slice; the change cannot land with its tests, docs, audit reconciliation and CHANGELOG together.

- [ ] **SA514 — Use named apply descriptors for the remaining stages. Tier 2-full, Track 3.**
  After release. **Plan first:** the planning cycle lists each remaining positional stage, its
  effect and the postcondition a successor needs; non-contained effects become their own tickets
  there, before any code. **Ownership** core apply step registry and CLI non-Docker orchestration. **Scope
  and acceptance** Move remaining positional dispatch onto the registry and declare how successors
  recover each necessary postcondition.
  Replay every previously supported persisted next ID. **Decision** D2, D15. **Audit** `apply-step-ids-persisted-positional`. **Dependencies** SA508, SA397.

- [ ] **SA559 — Document removal’s retained data behavior. Tier 2-fast, Track 3.**
  After release. **Ownership** CLI remove help and user manual. **Scope and acceptance** Describe
  the actual retained schema/data contract and verify current help, removed-app wiring and ordinary
  operators use the same words.
  **Audit** `cli-remove-keep-data-option-contract`. **Dependencies** —.

- [ ] **SA521 — Publish local media replacements atomically. Tier 2-full, Track 3.**
  After release. **Ownership** DR local media writer. **Scope and acceptance** Stage in the
  destination directory and replace only after verified complete copy. Test failed copy preserves
  the previous file and a complete transfer publishes exactly once.
  **Audit** `backup-local-media-copy-clobbers-destination`. **Dependencies** SA573, SA397.

- [ ] **SA522 — Separate artifact validation from restore ownership. Tier 2-full, Track 3.**
  After release. **Ownership** backups restore command and report/catalog status writer. **Scope and
  acceptance** Use a checked transition at the catalog owner. Keep validation and dry-run read-only
  for restore claims and refuse stale status writes. Prove a concurrent restore claim survives both
  operations.
  **Audit** T `backup-restore-dry-run-mutates-claim`,`backup-validation-overwrites-restore-claim`.
  **Dependencies** SA573, SA482, SA397.
  Document the checked status and allowed validation metadata at the catalog owner.
  A validator may record its own permitted evidence while preserving the active restore
  claim and its status. Test delayed validation and dry-run against the same claim.

- [ ] **SA519 — Use a single owned outcome for scheduled snapshot capture. Tier 2-full, Track 3.**
  After release. **Ownership** backups capture adapter and command outcome. **Scope and acceptance**
  Represent dump-only and full snapshot outcomes explicitly and propagate full-snapshot failure
  through the existing result. Prove the dump remains readable and the scheduler gets nonzero.
  **Audit** `backup-incomplete-capture-exits-success`. **Dependencies** SA522, SA573, SA397.
  Assert the scheduled command's result and output for successful dump-only and complete
  snapshots, and for a requested full snapshot whose media capture fails after its dump.

- [ ] **SA523 — Rehearse exclusive backup maintenance and interrupted cleanup. Tier 2-full, Track 3.**
  After release. **Ownership** existing lifecycle admission and scratch backup fixtures.
  **Scope and acceptance** Identify every prune, pin/unpin and restore-source entry point and the
  shared maintenance boundary that all participating processes can verify for the same
  backup catalog or store. Include a restore to another destination that uses the same source
  backup. Rehearse overlapping commands in separate processes and a failed remote deletion with
  fake storage. Prove the losing command makes no changes, a successful pin survives cleanup,
  and retry preserves the last recoverable copy. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA522, SA397.
  Deliver a scratch harness and a written handoff naming the canonical source identity
  and the command entry points. Record a refusal outcome for paths that cannot prove the
  same boundary, including cross-target restores that share the catalog.

- [ ] **SA524 — Enforce exclusive maintenance for prune, pins and restore sources. Tier 2-full, Track 3.**
  After release. **Ownership** shared lifecycle admission, DR prune, and backup catalog entry
  points. **Scope and acceptance** Apply SA523’s shared exclusive boundary to retention,
  pin/unpin and restore-source use. Recheck eligibility and existing pins while holding it; keep
  ownership until each operation has a known outcome. Refuse overlap and missing or ambiguous
  ownership. Use the existing failed-delete reconciliation path or stop while its result remains
  unproved. Verify all supported entry points, including scheduled retention, on a fixture catalog
  and fake storage. **Decision** D5.
  **Audit** `backup-prune-races-rollback-pin`. **Dependencies** SA523, SA573, SA397.
  List the supported entry points and their eligibility checks. Document the existing
  failed-delete recovery command and accepted evidence, or record an explicit refusal when
  the outcome or recoverable copy count cannot be proven.

- [ ] **SA525 — Publish verification reports without losing history. Tier 2-full, Track 3.**
  After release. **Ownership** DR report and sidecar writer. **Scope and acceptance** Serialize
  append at the shared writer and atomically publish the new report. Distinguish absent from
  unreadable evidence. Inject failure after staging and race two appends.
  **Audit** T `backup-verification-report-rewrite-truncates-sidecar`. **Dependencies** SA522, SA573,
  SA397.
  Use separate processes for the two appenders. Assert both entries survive and an
  unreadable existing report keeps its original bytes while the writer reports failure.

### Track 4 — Embedded module behavior

#### Post-release audit work

- [x] **SA558 — Normalize child failures and preserve their diagnostics. Tier 2-full, Track 4.**

- [x] **SA589 — Make the email redaction scan linear on long lines that contain an @. Tier 2-full, Track 4.**

- [x] **SA586 — Harden publication rollback against concurrent replacement. Tier 2-full, Track 4.**

- [x] **QST14 — Green the task tier on `v91`. Tier 2-fast, Track 4.**

- [ ] **SA530 — Validate Forms answers through the scalar field contract. Tier 2-full, Track 4.**
  After release. **Ownership** Forms field schema and HTML/JSON submission normalization. **Scope
  and acceptance** Make choice controls exclusive and reject multiple values, invalid typed values
  and internal-name collisions at their owner. Preserve boolean and legacy string payload shape.
  Exercise valid values through both entry points.
  **Audit** T
  `forms-option-checkbox-single-value`,`forms-reserved-honeypot-collides-with-field`,`forms-submit-typed-field-validation`. **Dependencies** SA397, SA573.
  Add rejecting controls for repeated values, invalid types, and newly configured
  internal-name collisions on both inputs. Rehearse existing choice-checkbox fields and
  existing reserved-name collisions, preserving stored strings. Record an owner-reviewed
  remediation for any existing config that would otherwise silently lose submissions.
  **Progress (2026-11-30):** no Track 4 delivery was in flight; the checkpoint `ad03915a4` on
  `wt-track4` is empty and not merged, green: QST14 task tier. SA530 is blocked by SA397 and SA573;
  the track worktree is clean at `f124d761f` and behind `v91` `b9b7022f2`.
  **Closure criteria:** the SA530 acceptance items above (exclusive choice controls, rejection of
  repeated/invalid/internal-name collisions on both inputs, preserved boolean/legacy payloads, the
  rehearsed existing choice-checkbox and reserved-name cases, and the owner-reviewed remediation).
  **Resume:** Read `git log -1 ad03915a4` first. The next delivery reviews `f124d761f..HEAD` as
  one delta, checkpoint included; it starts only after SA397 and SA573 land.

- [ ] **SA531 — Render Forms field feedback and required state through the kit. Tier 2-full, Track 4.**
  After release. **Ownership** Forms field template and kit control attributes. **Scope and
  acceptance** Share the help, error and required attributes with kit rendering. Exercise all
  configurable controls with keyboard, grouping and browser/server validation.
  **Audit** T `forms-configurable-fields-accessible-feedback` `forms-required-control-semantics` arch `kit-form-markup-two-sources`. **Dependencies** SA530, SA397.

- [ ] **SA532 — Bound Forms retention work by batch. Tier 2-fast, Track 4.**
  After release. **Ownership** Forms retention command helper. **Scope and acceptance** Use an owned
  scoped predicate and bounded batches with a read-only preview. Test backlog size, cutoff
  boundaries and unchanged protected records.
  **Audit** T `forms-retention-unbounded-pk-materialization`. **Dependencies** SA530, SA573, SA397.

- [ ] **SA533 — Preserve analytics request policy in Forms adapters. Tier 2-full, Track 4.**
  After release. **Ownership** Forms request adapter and analytics policy context. **Scope and
  acceptance** Preserve only policy inputs the analytics owner requires. Test excluded and eligible
  actors on both request paths while retaining public endpoint permission semantics.
  **Audit** T `analytics-request-policy-conformance`. **Dependencies** SA530, SA397.
  List the HTML service and JSON request-adapter entry points and the exclusion
  inputs the analytics service consumes. Use those same configured exclusions in both
  routes and keep optional analytics contexts supported.

- [ ] **SA534 — Validate CRM nested notes before merging parent context. Tier 2-fast, Track 4.**
  After release. **Ownership** CRM nested note actions and existing serializer boundary. **Scope and
  acceptance** Check both parsed bodies are objects before applying authoritative parent context.
  Reuse the normal validation response and verify authoritative parent and tenant scope are
  preserved.
  **Audit** T `api-nested-note-object-validation`. **Dependencies** SA397, SA573.

- [ ] **SA535 — Classify the public Billing pricing page through the kit. Tier 2-fast, Track 4.**
  After release. **Ownership** Billing pricing view and kit metadata contract. **Scope and
  acceptance** Supply canonical metadata to public pricing and prove the pageload and
  missing-context checks.
  **Audit** T `public-page-seo-head`. **Dependencies** SA573, SA397.

- [ ] **SA537 — Wire the Stripe portal and confirmed cancellation in Billing. Tier 2-full, Track 4.**
  After release. **Ownership** Billing templates and action views. **Scope and acceptance** Connect
  the portal control to the existing organization-scoped portal endpoint and the cancellation
  control to the existing cancellation flow with confirmation. Reuse permission, POST and CSRF
  behavior. Test both actions as a subscribed owner, denied roles and the unsubscribed view.
  **Decision** D9.
  **Audit** T `billing-dashboard-subscription-actions`. **Dependencies** SA535, SA397, SA573.

- [ ] **SA538 — Preserve Billing provider failure classification. Tier 2-fast, Track 4.**
  After release. **Ownership** Billing webhook ingress. **Scope and acceptance** Reuse the adapter
  error boundary. Test invalid input, transient provider failure and valid retry without changing
  signature handling or event idempotence.
  **Audit** T `billing-webhook-retry-error-class`. **Dependencies** SA537, SA397.

- [ ] **SA539 — Protect media writes when a Blog insert fails. Tier 2-full, Track 4.**
  After release. **Ownership** Blog upload service and storage allocation boundary. **Scope and
  acceptance** Use the generated object identity and compensate only a definitely failed insertion.
  Prove concurrent or pre-existing objects survive and retry remains safe.
  **Audit** T `blog-upload-orphan-on-row-save`. **Dependencies** SA397, SA573.
  Compensate only when the allocated identity is owned by the failed attempt and
  no durable or competing row can reference it. Retain ambiguous objects and cover a shared
  or pre-existing object in the failure regression.

- [ ] **SA540 — Bind Social cache fill to publication generation. Tier 2-full, Track 4.**
  After release. **Ownership** Social service cache and model invalidation boundary. **Scope and
  acceptance** Capture the cache generation before querying and reject an older generation after
  withdrawal. Exercise controlled concurrent fill and publication without changing authorization.
  **Audit** T `social-cache-stale-refill-after-unpublish`. **Dependencies** SA397, SA573.
  Prove a stale fill cannot publish after invalidation and a new fill using the
  current generation still caches. Exercise the cache backend semantics used by the fixture.

- [ ] **SA541 — Prove disabled provider projections on a configured profile. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications fixture and off-switch profile controls. **Scope and
  acceptance** Add a non-default valid profile and establish which setting keys and runtime delivery
  behavior belong to the switch contract before changing the provider adapter. **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA397, SA573.
  Close with a passing characterization and an evidence matrix of configured
  on/off keys, including `ANYMAIL`, and delivery behavior. Record the current mismatch and
  hand the rejecting regression for the corrected invariant to SA569.

- [ ] **SA554 — Keep enhanced Blog taxonomy navigation and its metadata in sync. Tier 2-full, Track 4.**
  After release. **Ownership** Blog taxonomy routes and links. **Scope and acceptance** Use full
  navigation where current partial swaps cannot update the complete head through the shared
  contract. Prove JS-on, JS-off and history loads agree with direct load.
  **Audit** T `blog-taxonomy-navigation-head`. **Dependencies** SA539, SA551, SA397.

- [ ] **SA564 — Check post-redirect-get at its shared behavior boundary. Tier 2-full, Track 4.**
  After release. **Ownership** module convention tests and successful HTML POST cases. **Scope and
  acceptance** Discover eligible HTML POST successes, accept redirects, reject rendering directly
  after success and retain deliberate error responses.
  **Audit** `post-redirect-get`. **Dependencies** SA531, SA397, SA581.
  List eligible HTML command paths, how each indicates successful persistence, and
  intentional direct-response exceptions. Include an accepted redirect, an intended error,
  and a rejecting direct render after confirmed success.

- [ ] **SA567 — Classify Social public pages in both runtime modes. Tier 2-full, Track 4.**
  After release. **Ownership** Social active and inactive public views. **Scope and acceptance** Use
  the shared metadata contract for preview and runtime public surfaces. Compare active and inactive
  views against direct serving.
  **Audit** T `public-page-seo-head`. **Dependencies** SA397, SA573.
  Enumerate the inactive views, previews and enabled runtime routes from the actual
  URLconfs. Record each as public or explicitly noindex under the kit policy and verify
  rendered results in both modes.

- [ ] **SA569 — Retain provider configuration through module disable. Tier 2-full, Track 4.**
  After release. **Ownership** Notifications adapter and enabled-state profile controls. **Scope and
  acceptance** Preserve configured provider settings when the module is disabled. Verify the
  live-provider configuration survives the switch and prove the disabled module refuses sending.
  **Decision** D11.
  **Audit** `module-enabled-switch` D11. **Dependencies** SA541, SA397.

- [ ] **SA557 — Apply direct typed snapshot reads where rule 42 governs. Tier 2-full, Track 4.**
  After release. **Ownership** owned module snapshot producers and rule 42 scanner. **Scope and
  acceptance** Verify typed accessors already guarantee values before removing redundant casts. Test
  annotated reads, invalid inputs and a rejecting wrapped-read control.
  **Audit** `module-snapshot-scalar-coercion`. **Dependencies** SA569, SA397, SA581.
  Inventory the affected Rule 42 producers and existing typed accessor guarantees.
  Exercise accepted direct reads, rejected wrapped reads and unchanged invalid-input behavior.

- [ ] **SA574 — Verify a backend’s zero-send result is a delivery failure. Tier 2-fast, Track 4.**
  After release. **Ownership** Notifications Django delivery adapter and dispatch tests. **Scope and
  acceptance** Propagate failure through the existing state owner. Test zero, positive without a
  provider identifier and disabled service.
  **Audit** T `notifications-zero-send-marked-sent`. **Dependencies** SA569, SA397.

- [ ] **SA576 — Apply Forms public metadata through the packaged hook. Tier 2-full, Track 4.**
  After release. **Ownership** Forms public page view. **Scope and acceptance** Reuse the starter
  metadata contract and prove canonical and missing-context behavior on declared public routes.
  **Audit** T `public-page-seo-head`. **Dependencies** SA397, SA573.
  Enumerate declared public routes and cover unpublished, preview, or tokenized access
  where present. The kit must classify these before choosing whether to emit a public canonical.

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
| SA153 (f) | **Track 1.** Prepare the release handoff and tested deploy-revert path. The maintainer deploys and records the live journey in the site playbook (Tier 2-full). | SA153 (j) |
| SA154 | **Track 1.** Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 (j) |
| Template eject | **Track 1.** `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift. Before promotion, define the allowed destination and explicit overwrite behavior (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | **Track 1.** [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. DRF stays and theme switching is refused permanently (2026-11-11). Assign the story ID when promoted; scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
| SA445 | **Track 3.** Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released; earlier on a second media provider |
| SA446 | **Track 3.** Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35; all three connection names, coherence 2026-11-18); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released; earlier on the N5 backups rename |
| SA447 | **Track 1.** Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B). Plan the versioned handoff and choose dual-read or migration for existing lock, journal and record state. Prove mixed-version refusal and rollback, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
| SA457 | **Track 3.** Coherence `core-module-name-references` remainder: orgs declares its tombstone lookup through the purge-history registrar (`register_purge_history_table`); `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception (Tier 2-full). | v0.90 released; earlier on a second purge consumer |
| SA587 | **Track 3.** Retired SA511b slice B (user decision 2026-11-27): an automated serial Docker/PostgreSQL restart drill (the per-node E2E namespace itself landed in SA511b slice C), the daemon-clock comparison fix and the replacement-claim narrowing recorded as SA511b leads, and any hardening against a competing apply on one project namespace. The unreviewed starting point is `archive/sa511b-b` (`a8aa1685b`); its open findings were SA511b's former closure criteria (10)–(21). Write the threat model and decide the concurrent-apply actor before dispatch (Tier 2-full). | v0.90 released; earlier if concurrent applies on one namespace become supported |
| SA588 | **Track 4.** SA586 remainder (user decision 2026-11-27), outside SA586's two recorded helper windows: an interrupted FIFO quarantine whose marker is unreadable under an inherited default ACL is recoverable by plain retry or refused before the quarantine is left, with pre-lock inspection read-only; the locked permission recovery restores the original mode of any entry it cannot prove apply-owned, and foreign directory and marker cases keep their permissions (Tier 2-full). Also covers the same-uid replacement windows left after SA586 at the post-check path/name actions in `_generation_stale._marker_matches_at`, `_generation_stale_cleanup._revoke_marker_path`/`_revoke_marker_at`, `_generation_private._unlink_owned`, `_create_private_directory`, `_install_fifo_copy`, and the `.quickscale` merge and empty-target `rmdir` (outside the cooperative lock contract). | —; earlier on a reported unreadable quarantine or a supported host with default ACLs on project directories |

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
| N12 | **Track 1.** Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make ci-e2e`. |
| N13 | **Track 3.** Backup archives: inventory supported pre-rename archive vintages and decide which table mappings can be proved safe. Refuse unproved mappings before writing to the target. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | **Track 1.** Downstream bap-web/experto-ai-web: verify the v0.90 env baseline and refuse leftovers, then schema/table migration, backup and restore, republish/reseal, operator-gated. | N2, N3, N4, N5, N6, N7, N8, N11, N12, N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make release-gate`. |

In this naming batch, durable-record changes are limited to the accepted table renames on the two sites
([naming-conventions.md](../planning/naming-conventions.md)), each with a backup rollback and parity check.

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA445/SA446/SA457/SA478, 1 for SA447 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457); SA478 rides with SA446 or N5. Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Writer authority fencing (arch `recovery-lifecycle-protocol-unowned`, tech `dr-advisory-lock-loss-unfenced`) | 3 | Demoted from the schedule on 2026-11-29 (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`). Promote on a second web replica, a recorded erasure obligation, a restore incident with a live stale writer, or a real recovery that must clear an unresolved attempt. Then: plan the target-bound writer contract from the guarded restore boundary and `dr_engine/_lock.py`; prove on isolated PostgreSQL that a paused or disconnected archive writer cannot commit after authority transfers; extend the contract to forward migration and replay with the same proof; integrate behind one explicitly selected isolated maintenance path. Activation needs a separate D4 risk decision. |
| Storage-backed snapshot history | 3 | Optional if a concrete deployment needs a shorter recovery window and existing captures do not meet it. First add backward-compatible sidecar metadata and round-trip controls (Tier 2-full). Then validate same-source storage evidence and compare it in an empty-target drill (Tier 2-full). Review provenance, retention and legacy artifacts before relying on that evidence. |
| Independent per-purge record | 3 | Promote discovery when a real erasure obligation requires protection between captures. Inventory backup-store access, delivery failure policy and retention (Tier 2-full, read-only). Prove idempotent immutable writes and reads against isolated storage (Tier 2-full). Production authority, purge completion and restore cutover require a separate decision with recovery evidence. |
| Core subject-destruction ledger (arch `recovery-lifecycle-protocol-unowned` option 1) | 3 | A recorded account-erasure obligation, or a second purge consumer (SA457). One core-owned dump-excluded ledger for org purges and account erasure; modules declare tables, subject key and re-apply as data. Lands with MIG so its schema migrates once. Revisit the former SA483 subject-level reporting proposal only if there is a concrete account recovery or erasure obligation. |
| Operator authority seam (arch `operator-authority-multi-path` option 1) | 2 | A support, agency or client staff requirement (anyone besides the platform owner in `/admin`), or the orgs extension migration. One `operator_scope(actor, org, mode, reason)` for admin, VIEW-AS, non-member superuser pages and `operator_access`, one org-precedence resolver, one audit record per entry. Any delegated role needs an approved replacement for the owner-only check and isolated membership, authority and audit tests. |
| Durable background work (arch `async-work-has-no-owner` options 1–2) | 3 | A second web replica, an observed lost or duplicated notification, or a second module with deferred external effects. Adopt Django 6 Tasks with the database backend and an optional `db_worker` service; DR operations and notifications enqueue. |
| Generated-project merge updater (arch `upgrade-path-manual-ledger`) | 1 | A third generated project, or more than 20 manual contract steps in one release after SA488. A `copier update`-style three-way merge for user-owned files that could also replace the `website_migration` port tool. |

- External volume aliases declared only by a disabled Compose profile are outside the effective model used by `down --volumes`; a managed and external alias sharing a physical name is not protected until that profile is active. (found in SA509)
- The publish shell scanner treats an escaped-whitespace boundary before a continuation as a comment boundary, and the injected-step continuation tests leave the original smoke step as a second retired invocation, so a synthetic scanner miss is unproven; add that boundary and isolate the injected step when the scanner is next owned. (found in SA544)
- The apply-intent mismatch diagnostic should distinguish restoring the original intent for an untouched pre-start checkpoint from verifying saved target evidence after startup. (found in SA511b)
- A hard-killed pytest worker leaves its per-node Docker resources outside the E2E runner's lane-scope cleanup; a rerun in the same lane scope pre-cleans it, and an operator can remove the exact labelled scope with the runner's --cleanup-scope. (found in SA511b)

- A no-op clear control that reruns the finalizer directly leaves a public retry regression unobserved. (found in SA508)
- The non-merge status readers split the human-readable ` -> ` rename separator; no QuickScale-produced path uses that spelling. (found in SA508)
- An absent module paired with a nested `pyproject.toml` target can lose the pin path; the combination is not established as produced by current compensation. (found in SA508)
- `test_compose_namespace_recovery::test_startup_binding_survives_parent_exit_under_a_changed_namespace` fails on `v91` (`339866cf4`) with a `click.Abort` from `_finalize._abort_after_post_embed_failure`, independent of the SA508 delta. (found in SA508)

**Additional activation watches.** Promote automated restore fencing only through the writer
authority fencing watch, with successful archive, migration and replay drills and separate
production approval. D5 selects exclusive maintenance. Revisit concurrent retention only if a
concrete operational need arises after SA523–SA524. Keep unattended multi-surface DR retry out of
scope until a supported retry, a new destination or observed partial progress calls for
target-bound receipts. Existing scoped commands still report their actual outcome.

**Audit-side watches.** The [architecture](../others/arch-audit.md),
[technical](../others/tech-audit.md) and [coherence](../others/coherence-audit.md) audits retain
watchlist entries and their promotion triggers. The module-name remainder maps to SA445–SA447 and
SA457 above.

## References

- [Release plan](roadmap.md), [Decisions](decisions.md), [Ticket-ID exceptions](../planning/ticket-id-exceptions.md)

Changes to this schedule must pass, from a `v91` checkout,
`poetry run python scripts/roadmap_tool.py check --roadmap docs/technical/roadmap-v91.md --upstream docs/technical/roadmap.md`,
the same with `sync --check` and `check-audits`; `ready --base v91` reports track readiness and
`sync --base v91` writes the board.
