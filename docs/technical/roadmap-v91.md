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
| SA489 | Gate live serving on unfinished restore evidence | 3 | SA397, SA573 | Optional |
| SA514 | Use named apply descriptors for the remaining stages | 3 | SA397 | Optional |
| SA573 | Re-verify post-release update delivery on migrated vintages | 1 | SA397 | Optional |
| SA488 | Retire active checks older than the migrated v0.90 baseline | 1 | SA573, SA397 | Optional |
| SA521 | Publish local media replacements atomically | 3 | SA573, SA397 | Optional |
| SA522 | Separate artifact validation from restore ownership | 3 | SA573, SA397 | Optional |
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
| SA564 | Check post-redirect-get at its shared behavior boundary | 4 | SA531, SA397 | Optional |
| SA567 | Classify Social public pages in both runtime modes | 4 | SA397, SA573 | Optional |
| SA568 | Give account paths one effective owner | 2 | SA573, SA397 | Optional |
| SA527 | Scope profile saves to user-editable fields | 2 | SA573, SA568, SA397 | Optional |
| SA536 | Exclude anonymous Auth utility pages from search indexing | 2 | SA568, SA397 | Optional |
| SA569 | Retain provider configuration through module disable | 4 | SA541, SA397 | Optional |
| SA557 | Apply direct typed snapshot reads where rule 42 governs | 4 | SA569, SA397 | Optional |
| SA570 | Replace stale adoption witnesses without rewriting history | 1 | SA488, SA397 | Optional |
| SA571 | Validate adopted package proof against the effective pin | 1 | SA570, SA397 | Optional |
| SA574 | Verify a backend’s zero-send result is a delivery failure | 4 | SA569, SA397 | Optional |
| SA576 | Apply Forms public metadata through the packaged hook | 4 | SA397, SA573 | Optional |
| SA616 | Derive the PostHog CSP origins from the configured host, with no fallback | 4 | SA397, SA573 | Optional |
| QST17 | Upgrade the PostHog SDKs and clear dependency alerts | 4 | SA397 | Optional |
| SA617 | Ship the whole frontend build output in the production image | 1 | SA397 | Optional |
| SA618 | Keep a project app's applied migrations through the website migration | 1 | SA397 | Optional |
| QST18 | Key contract steps by release version | 1 | SA488, SA397 | Optional |
| QST19 | Replace the history-walking vintage gate with diff checks | 1 | QST18, SA397 | Optional |
| QST15 | Speed up module seal and status checks | 2 | SA397 | Optional |
| QST20 | Add one make target per validation tier | 2 | SA397 | Optional |
| QST21 | Point the intake and docs at the tier targets and delete `release-gate` | 2 | QST20 | Optional |
| QST9 | Enforce ticket-ID placement across the tree | 2 | SA397 | Optional |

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
| 1 | — | — | SA573 → SA488 → SA551 → SA552 → SA553 → SA570 → SA571 → SA617 → SA618 → QST18 → QST19 |
| 2 | — | — | QST9 → SA528 → SA529 → SA555 → SA568 → SA527 → SA536 → QST15 → QST20 → QST21 |
| 3 | — | — | SA489 → SA514 → SA521 → SA522 → SA519 → SA523 → SA524 → SA525 |
| 4 | — | — | QST17 → SA530 → SA531 → SA532 → SA533 → SA534 → SA535 → SA537 → SA538 → SA539 → SA540 → SA541 → SA554 → SA564 → SA567 → SA569 → SA557 → SA574 → SA576 → SA616 |

```text
         Before migration                Before publication     After release
Track 1: — ► — ► SA573 → SA488 … QST19
Track 2: — ► — ► QST9 → SA528 … QST21
Track 3: — ► — ► SA489 → SA514 … SA525
Track 4: — ► — ► QST17 → SA530 … SA616
Next ready work: none ready
```

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA573 | no: SA397 | no: waits for publication closeout | task tier | into `v91` after review, serialized queue | SA397 |
| 2 | QST9 | in progress in `quickscale-wt-track2` (10 commits ahead) | no: waits for publication closeout | task tier | into `v91` after review, serialized queue | SA397 |
| 3 | SA489 | no: SA397, SA573 | no: waits for publication closeout | task tier | into `v91` after review, serialized queue | SA397, SA573 |
| 4 | QST17 | no: SA397 | no: waits for SA397 | task tier | into `v91` after review, serialized queue | SA397 |

Track 2's early-lane work is complete; QST9 and later wait for SA397. Every `v90` merge after QST7's renames maps `scripts/`, `Makefile` and `.github/workflows/` changes onto the purpose-based paths and job names, then reruns gate parity and CI generation.
Track 3's early-lane work is complete; SA489 and later wait for SA397 and SA573. Track 4 waits for SA397 and SA573; until then its worktree runs v0.90 CI and test-speed tickets from [roadmap.md](roadmap.md) on `v90` (since 2026-12-07; Track 3 did too until SA614), and Track 4's SA530 WIP checkpoint (`ad03915a4`, no delta found) waits on `archive/sa530-wip-checkpoint`. Track 1 starts here after publication closeout.

### Audit integration and sizing

| Architecture finding | Root change and delivery boundary |
|---|---|
| `recovery-lifecycle-protocol-unowned` · Recovery lifecycle | A writer must retain operation authority through its commit. The archive, schema and replay fence is a watch (writer authority fencing) under Deferred and monitored; SA482 removed the legacy lease branches and retired write APIs; the writer authority fencing watch remains. |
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
  both migrated v0.90 fixtures, using the site inventories in the [M5 intake rehearsal](../planning/migrations/v0.90-candidate.md#candidate-fixture-rehearsal-v090) and a sealed candidate with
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

- [ ] **SA617 — Ship the whole frontend build output in the production image. Tier 2-light, Track 1.**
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
  nor duplicates them). **Files** `quickscale_core/generator/templates/Dockerfile.j2`, the project
  contract step, generator and contract tests. **Acceptance** A generated showcase_react project
  with a file under `frontend/public/images/` builds a production image whose `staticfiles/`
  holds it, and `make prod-local` serves it 200; the experto-ai-web and bap-web Dockerfiles pass the
  contract check unchanged. **Dependencies** SA397. **Gate** Task tier and the vintage gate.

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
  `website_migration/project_apps_migration_carry.py`, `project_apps.py`, `project_apps_preflight.py`,
  the verification stack step that runs `makemigrations`, their tests,
  `project_migration_procedure.md`. **Acceptance** A fixture donor whose project app has an applied
  history (an initial migration on an older module migration, a `RunPython` data step and a later
  field change) migrates; a database built from the donor history migrates on the recipient, the
  upgraded schema equals a fresh install's (`pg_dump -s` diff empty) and `makemigrations --check`
  is clean; the bap-web donor reproduces the `ca50f40` shape. **Dependencies** SA397. **Gate** Task
  tier and the website-migration suite.

#### Version-keyed contract steps

User decision (2026-12-11): identify generated-project contract steps by the QuickScale release
that ships them (`major.minor.patch`), not by global step IDs whose uniqueness is enforced
by walking git history. This is how Angular `ng update`, Nx `migrate` and Copier track template
upgrades: the version is the identity, and released step files are append-only. Measured on
`v91` 2026-12-11: `project_contract.yml` declares 206 steps (`minimum` 0.89.0 ×79, 0.90.0 ×119,
0.91.0 ×8; classes manual 148, package 28, informational 27, managed 3); 4 module manifests carry
a `contract_vintage` block; the vintage gate, its helpers, tests and the CLI/core adoption code
are about 10,100 lines (`scripts/check_project_contract_vintage.py` plus `scripts/_vintage_*.py`
alone are about 4,100). Before the per-revision parse caches, the gate re-parsed the declaration's
whole history for every commit and ran for hours on 0.89..0.90. Every step already carries a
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
  idempotent. **Dependencies** SA488, SA397 (SA488 sets the v0.90 floor, so release files start at
  0.89.0 at most). **Gate** Task tier and the vintage gate.
  why → user decision 2026-12-11, `upgrade-path-manual-ledger`

- [ ] **QST19 — Replace the history-walking vintage gate with diff checks. Tier 2-full, Track 1.**
  After release. **Problem** `make check-project-contract-vintage` (`scripts/gates.mk`) checks
  every commit in the range against the declaration's full history so that no ID is ever reused,
  with merge, staged-index, exemption and identity handling spread over `scripts/_vintage_*.py`.
  Once QST18 makes the release version the identity, reuse is impossible by construction.
  **Scope** Replace the gate with two checks on the base...head diff only, no per-commit walk:
  (a) a release file for a published version (an existing `v<version>` tag) must not change,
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
  **v90 interim state (inherited when v90 merges into v91)** The 0.90.0 tag's Publish run and the
  main CI run stalled on this gate on 2026-12-11. For each commit in 0.89.0..0.90.0 (1828 commits)
  that touched `project_contract.yml`, `_historical_step_ids` re-parsed every past revision of the
  declaration (601 revisions of a 257 KB file, about 150k pure-Python YAML parses at 0.12 s each).
  Three v90 commits followed, and v91 must account for all three:
  (1) `8b8f1a4a6` caches the declared IDs per revision and the historical ID set per commit in
  `scripts/_vintage_manifest.py` (`_DECLARED_STEP_IDS_AT`, `_HISTORICAL_STEP_IDS`) and parses with
  libyaml (`_SAFE_LOADER`). The 0.89.0..0.90.0 range then took 11 min 47 s locally, still slow:
  the remaining cost is the per-commit, per-manifest `git log --full-history` calls in
  `_historical_manifest_ids` and `_module_declared_ids_at`. It also has two unrelated E2E flake
  fixes.
  (2) `81948d637` raises `test_repository_head_range_is_clean`
  (`scripts/test_check_project_contract_vintage.py`) from 600 s to 1200 s and added a 30-minute
  `timeout-minutes` to the hosted job, which commit (3) then removed with the job.
  (3) `c2b75d72c` takes the gate out of GitHub Actions. In `scripts/gate_registry.json`, entry
  `check-project-contract-vintage` now has `required_contexts: ["local-serial", "local-parallel"]`,
  with no `hosted` block, no `publish` block and no `bindings.ci_job`. The
  `project-contract-vintage-gate` job and its entry in the `test` job's `needs` list are gone from
  `.github/workflows/verify.yml`, which also stops it on the tag's Publish run (`publish.yml`
  reuses `verify.yml`). `docs/technical/validation_policy.md` was regenerated to match.
  `scripts/test_gate_parity.py::test_hosted_target_rename_projects_into_the_hosted_job` (formerly
  `test_vintage_target_rename_projects_into_the_hosted_job`) now uses `check-migration-freeze`.
  Until QST19 lands, the gate runs only through `make check-project-contract-vintage`, the local
  CI stage 6 and the staged pre-commit hook.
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
  `scripts/sync_ci_gate_jobs.py --check` is clean. **Dependencies** QST18, SA397. **Gate** Task
  tier and the replaced gate on `v91`, locally and on the hosted runner.
  why → the per-commit history walk ran for hours on 0.89..0.90 and was removed from hosted CI
  for the 0.90.0 release

### Track 2 — Module service, model behavior and convention gates

#### Post-release audit work

- [x] **SA490 — Retire redundant gate literals and expired tooling. Tier 2-full, Track 2.**

- [x] **SA581 — Retire the closed SA267 split-parity controls. Tier 2-full, Track 2.**

- [x] **SA503 — Derive workspace lint, typing and environment checks from the roster. Tier 2-full, Track 2.**

- [x] **SA504 — Route scoped module tests through the owned database profile. Tier 2-full, Track 2.**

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

#### Release tooling

- [ ] **QST15 — Speed up module seal and status checks. Tier 2-full, Track 2.**
  After release. **Problem** Each module's `git subtree split --ignore-joins` takes about 70s
  (measured 2026-12-04 on the `0.90.0` candidate). `make seal-modules` splits all twelve modules
  serially to seal, then splits them again for its trailing status (about 28 minutes), and a later
  `make seal-status` repeats the pass. **Scope** (1) Run the per-module splits in parallel; the
  modules are independent. (2) Cache split SHAs keyed by source commit and module prefix, so the
  status pass inside `seal-modules` and later `seal-status`/`publish-module-status` runs on the
  same commit reuse them. (3) Read the split branches and seal tags with one `ls-remote` instead
  of two calls per module (small gain). Keep sealing fail-closed: a cached or batched value must
  never replace the post-push verification, and output stays in module order. **Files**
  `scripts/_publish_module_git.py`, `_publish_module_seal.py`, `_publish_module_status.py`, their
  tests (`scripts/test_publish_module*.py`) and the publish procedure if the commands change.
  **Acceptance** Split SHAs and seal states equal the serial uncached results; a cache entry for a
  different commit is not reused; `seal-modules` plus `seal-status` on an unchanged commit runs in a
  few minutes; the publish-module tests pass. **Dependencies** SA397 (QST7's purpose renames are
  on `v91`). **Sizing** Release tooling only. **Gate** Release tier (release-build
  tooling).
  why → Phase 5 seal took about 28 minutes on 0.90.0

#### Validation tier targets

Each validation tier gets one make target with the tier's name: `check-change`, `check-task` and
`check-release`. The tiers validate the tree only. Seal freshness is a publish step, not a
validation lane, and neither is the pre-tag check `make release-tag-check` (from `v90`), which asks
"may this commit be tagged now?". QST20 adds the targets. QST21 points the intake, the policy docs and the publish
procedure at them, then deletes `release-gate`. Repository gates keep their own targets: grouping
them is out of scope.

- [ ] **QST20 — Add one make target per validation tier. Tier 2-full, Track 2.**
  After release. **Problem** The tier commands are spread over several targets and flags.
  `adaptive.intake.yml` and the tier table in `validation_policy.md` list two commands for
  `change`, a choice of three for `task`, and two competing paths for `release`:
  `ci` or `ci-e2e`, then `release-gate` (optionally with `SKIP_STEPS_COVERED_BY_CI_E2E=1`), or
  `ci-github` followed by `retry`. The caller has to pick the right one, and the duplicated
  `release-gate` lanes are why the skip flag exists. **Scope**
  (1) `make check-change [T=<path-or-node>]` runs `make check-fast QUIET=1`. With `T=` it then
  runs `$(PYTHON) -m pytest <T> --tb=short -m "not e2e" -o addopts= --no-cov`. It runs nothing
  else.
  (2) `make check-task [SECTIONS=…] [MODULE=…]` works out what changed, like `check-fast`, but runs
  at task depth: the full `make test-unit -- --<section>` for each section touched (coverage on),
  and `make test-integration MODULE=<name>` for each module touched. Run `make check QUIET=1`
  instead of the separate unit runs when a gate's `trigger_inputs` match or the delta touches the
  registry, the `Makefile`, `scripts/gates.mk` or a path that maps to no section: `make check`
  already covers those unit runs. Reuse the planner in `scripts/check_fast.py` (`collect_changes`,
  `classify_paths`, `plan_selection`) with a task-depth mode; do not write a second planner. An
  explicit `SECTIONS=` or `MODULE=` replaces detection. Print the plan and the skipped work the way
  `check-fast` does.
  (3) `make check-release` runs the full `make ci-github` lane set plus the `release-gate` lanes
  that `ci-github` does not already run, added as `ci-github` lanes so that `make retry` replays
  them. Like `ci-github`, it refuses the scoping variables with exit 2.
  `release-gate` has four lanes of its own (Makefile on `v90`, 2026-12-12):
  - module seal freshness (`release-check-module-seals`). It does not move into
    `check-release` (see below).
  - `quickscale_core/tests/test_module_migration_topology.py`, which has no `e2e` mark. Confirm
    that `ci-github`'s coverage stage already runs it.
  - the generated-project proof
    `test_generated_project_runtime.py::TestGeneratedProjectRuntimeSmoke::test_all_module_initial_migrations_apply_from_embedded_sources`,
    which is `@pytest.mark.e2e`. Check whether the Core E2E lane in `scripts/test_e2e.sh`
    selects it.
  - `ui-snapshots`, which is already a `ci-github` lane.

  Add only the lanes that are not covered. **Validation and publication are separate:**
  `check-release` answers only "is this tree good?", so on the same bytes it gives the same
  verdict whether or not the version is stamped or tagged. Seal freshness answers "is the
  publication consistent?" and stays out of every validation tier. It remains a publish step:
  `make release-check-module-seals` in publish Phases 1 and 5 (QST21) and the tag-only
  `check-module-seals` step in hosted `verify.yml`. If `ci-github` runs the seal check locally
  when `HEAD` is a tag, `check-release` drops that lane. Measured on `0.90.0`, the seal check
  takes 608 s of `release-gate`'s roughly 39 minutes; QST15 speeds up the publish step itself.
  `release-tag-check` also stays out, and `check-release` never calls it: its verdict depends on the
  remote (a green hosted run on the exact commit, the seals, and the TestPyPI and PyPI projects),
  not only on the tree. Keep its name and its script; do not fold it into a `check-<tier>` target.
  (4) Add a "Validation tiers" group at the top of `make help` listing the three targets, and a
  "Release steps" group after it listing `release-check-module-seals` and `release-tag-check`. Keep
  `check-fast`, `check`, `ci`, `ci-e2e` and `ci-github` as they are: they are the parts the tier
  targets run and the commands for debugging one stage. **Files** `Makefile`,
  `scripts/check_fast.py` and `scripts/test_check_fast.py`, `scripts/ci_github.sh` and
  `scripts/test_ci_github.py`, `scripts/test_focused_test_targets.py`, and the help region if
  `scripts/_sync_ci_gate_help.py` generates it. **Acceptance**
  - Tests fix the command list of each target.
  - `check-task` on a change that touches only `quickscale_cli` runs only the CLI unit suite.
  - On a change to `quickscale_modules/blog` it runs only the blog integration suite.
  - On a `Makefile` change it runs `make check QUIET=1`.
  - `check-release` with any scoping variable or section flag exits 2.
  - `scripts/test_ci_github.py` fixes `check-release`'s lane list to the `ci-github` lanes plus
    the closeout lanes that were not covered.
  - A test proves that no tier target runs `release-tag-check` or `release-check-module-seals`.
  - `make check-gate-parity` and `make check-ci-gate-generation` are current.

  **Dependencies** SA397 (after release), and a v90 merge that carries `release-tag-check`
  (`scripts/release_tag_check.sh`, `scripts/check_index_projects.py` and their tests). `ci-github`, `scripts/ci_github.sh` and
  `scripts/test_ci_github.py` reached `v91` in the v90 merge of 2026-12-12. In that merge the
  `stale-venvs` lane runs `make check-workspace-environments`, and
  `scripts/ci_docker_build_test.sh` stages wheels through `prepare_publish.py`. **Gate** Release tier (`Makefile` and shared CI
  infrastructure): the new `make check-release`, then a green hosted `verify.yml` run.
  why → user decision 2026-12-12: one target per tier, named `check-<tier>`

- [ ] **QST21 — Point the intake and docs at the tier targets and delete `release-gate`. Tier 2-full, Track 2.**
  After release. **Scope**
  (1) In `adaptive.intake.yml`, cut `quality_gate_authority.gates` to one command per tier:
  `change: make check-change T=<path-or-node>`, `task: make check-task`, and
  `release: make check-release`, with a comment that the release tier is finished only by a
  green hosted `verify.yml` run on the release branch. Keep the comment that a wider tier is
  never run as a baseline, and the note that a roadmap task closes at `task` while its
  milestone owns `release`.
  (2) Rewrite the tier table and the tier selection rules in `validation_policy.md` to match the
  intake. In its command reference, describe `ci`, `ci-e2e` and `ci-github` as the parts the
  tier targets run, not as tier commands, and drop the two release paths that compete today.
  (3) In `publish_procedure.md`, §1.2, the Phase 1 pre-seal filter and the Phase 5 full gate
  become `make check-release`, the same command before and after the stamp. Delete the §1.2
  exception "exclude `release-gate` until stamped", because `check-release` never reads seals.
  Seal freshness becomes an explicit publish step rather than part of the gate: the Phase 1
  seal-state probe stays as written, and Phase 5 runs `make release-check-module-seals` after
  sealing and before the push. Phase 6 step 5 keeps `make release-tag-check` immediately before the
  tag is created, on the commit being tagged: it is what enforces "a green hosted run finishes the
  release tier" for that commit. List the order once: `check-release`, push, green hosted run,
  `release-tag-check`, tag. Correct `release_gates_policy.md` § Publish-Path Gate Coverage,
  which names `make release-gate` as a manual entry for seals. Keep
  `_QS_E2E_INTEGRATION_REF=<release-branch>` if `check-release` still reads it.
  (4) Delete the `release-gate` target, `SKIP_STEPS_COVERED_BY_CI_E2E` and the tests that fix
  them.
  (5) Change every other caller found by
  `git grep -nE 'release-gate|SKIP_STEPS_COVERED_BY_CI_E2E|make ci-e2e|make check-fast'`. On
  `v91`, 2026-12-12, before the v90 merge, that matched `docs/contrib/testing.md`, `docs/index.md`,
  `docs/technical/{ai_context,development,release_gates_policy,roadmap}.md`, the three
  package `adaptive.rules.md` files, `scripts/README.md`, `scripts/gate_registry.json`,
  `scripts/gates.mk`, `scripts/check_gate_parity.py`, `scripts/_sync_ci_gate_catalog.py`,
  `scripts/publish_module.py` and `_publish_module_publish.py` (and their tests), and
  `.vscode/tasks.json`. Re-run the grep: the v90 merge added the `ci-github` mentions. Leave `CHANGELOG.md`, `docs/releases/` and `docs/others/` as they are,
  because they record history.
  **Acceptance**
  - Outside the history files, the grep finds `release-gate` and the skip flag nowhere.
  - The intake lists one command per tier, and it agrees with the tier table in
    `validation_policy.md`.
  - The publish procedure names a single local validation command, `make check-release`. The only
    other checks it names are the publish steps `release-check-module-seals` and
    `release-tag-check`.
  - `make check-ci-gate-generation` is current.

  **Dependencies** QST20. **Gate** Release tier (`Makefile` change): `make check-release`, then
  a green hosted `verify.yml` run.
  why → user decision 2026-12-12: one target per tier, named `check-<tier>`

#### Roadmap tooling and ticket-ID sweep

The board carries QST9 in Track 2's queue. Track 2 runs this `Optional` ticket in its
slack. Emitted ticket-ID cleanup is deferred to N11 without changing the vintage gate or adding an adoption step for comment-only changes. QST9 waits for SA397. The optional sweep
does not gate publication. Track 2 also owns
`scripts/roadmap_tool.py`, its test and the roadmap's structure (not its task content). New tickets
use the `QST` prefix; `SA` tickets keep theirs until they close. QST9 adds the placement check
and sweeps the files another delivery skipped, checking each track against its
integration branch and inspecting its working tree.

- [x] **QST7 — Remove ticket IDs from scripts, Make, CI and gate data. Tier 2-full, Track 2.**

- [x] **QST16 — Sweep remaining ticket-ID prose under scripts. Tier 2-fast, Track 2.**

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
  reject the same spelling in unrelated prose. **Dependencies** SA397. **Gate** Task tier.

### Track 3 — Lifecycle, DR and CLI contracts

#### Post-release audit work

- [x] **SA482 — Delete the legacy lease branches and the retired purge journal. Tier 2-full, Track 3.**

- [x] **SA595 — Clear the pre-existing v91 CLI and purge-reader leads. Tier 2-fast, Track 3.**

- [ ] **SA489 — Serve maintenance mode while a restore is unfinished. Tier 2-full, Track 3.**
  After release. **Scope** An orgs middleware returns 503 with a maintenance page while the replay marker is set
  (core stays module-neutral); the runbook says to restore from the CLI or a one-off job, not the web
  admin. **Files** an orgs middleware module, its registration, tests, the backups runbook. **Acceptance** Pages and readiness return 503 while the marker is set and recover after
  it clears. Ordinary requests perform at most one inexpensive marker read. **Dependencies** SA397, SA573 (the middleware reaches both migrated sites by module update; reuse SA573's fixtures for the D1 delivery claim). Prove the maintenance response against an already-running process. M5 uses traffic isolation (D4). **Sizing** One middleware.
  **Gate** Task tier with the orgs PostgreSQL suite. why → arch `async-work-has-no-owner`
  Return 503 from `/ready/` while restore evidence blocks serving, and keep `/healthcheck/`
  independent under D8. Explicitly list middleware bypass paths and distinguish an absent
  marker from unavailable evidence. Bound the normal request path to one inexpensive marker
  read and exercise both endpoint outcomes during recovery.

- [x] **SA507 — Give removal a durable recovery record. Tier 2-full, Track 3.**

- [x] **SA508 — Recover update effects with durable ownership proof. Tier 2-full, Track 3.**

- [ ] **SA514 — Use named apply descriptors for the remaining stages. Tier 2-full, Track 3.**
  After release. **Plan first:** the planning cycle lists each remaining positional stage, its
  effect and the postcondition a successor needs; non-contained effects become their own tickets
  there, before any code. **Ownership** core apply step registry and CLI non-Docker orchestration. **Scope
  and acceptance** Move remaining positional dispatch onto the registry and declare how successors
  recover each necessary postcondition.
  Replay every previously supported persisted next ID. **Decision** D2, D15. **Audit** `apply-step-ids-persisted-positional`. **Dependencies** SA397.

- [x] **SA559 — Document removal’s retained data behavior. Tier 2-fast, Track 3.**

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
  **Dependencies** SA573, SA397.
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

- [x] **SA601 — List template overrides in `quickscale status`. Tier 2-full, Track 3.**

### Track 4 — Embedded module behavior

#### Post-release audit work

- [x] **SA558 — Normalize child failures and preserve their diagnostics. Tier 2-full, Track 4.**

- [x] **SA589 — Make the email redaction scan linear on long lines that contain an @. Tier 2-full, Track 4.**

- [x] **SA586 — Harden publication rollback against concurrent replacement. Tier 2-full, Track 4.**

- [x] **QST14 — Green the task tier on `v91`. Tier 2-fast, Track 4.**

- [ ] **QST17 — Upgrade the PostHog SDKs and clear dependency alerts. Tier 2-fast, Track 4. Priority: queue head.**
  After release. **Problem** PostHog SDK Health (2026-12-11) flags both SDKs as outdated. The
  generated `showcase_react` frontend locks `posthog-js` 1.438.5 (`^1.407.7` in `package.json.j2`;
  latest 1.458.9), and that version sent more than 20% of the last week's web events. The analytics
  module caps `posthog = ">=7.33.0,<8.0.0"`, so deployed projects stay on 7.x (7.91.4 observed)
  while 8.16.1 is current. Separately, the push of `52cd593a5` reported 41 Dependabot alerts on
  `main` (7 high: undici, dompurify, cross-spawn, zod in the `showcase_react` lockfile; the rest are
  filelock in `poetry.lock`). `develop` already locks patched versions of all of them, so they
  should close when SA397 merges to `main`. **Scope** (1) Raise the `posthog-js` floor and
  refresh the `showcase_react` lockfile to the current 1.x release; keep `posthog-js.d.ts` in step
  with the options `analytics.ts` passes. (2) Move the module pin to `posthog = ">=8.16.1,<9.0.0"`
  and refresh `poetry.lock`. Per the 7.x→8.0 migration guide, the client must keep building with
  keyword arguments after `host` (it does in `services.py`), and the module must not use the
  removed `gzip`, `capture_mode` or `CaptureV1Error`, or `alias()` without a `distinct_id`. Record
  the 8.x defaults that change captured data: the Django middleware drops the query string from
  `$current_url` (8.9.0), reads `X-PostHog-*` tracing headers by default, and treats an empty
  `distinct_id` as missing. Decide whether the module keeps or opts out of each, and test the choice.
  (3) After SA397 merges to `main`, list the open Dependabot alerts
  (`gh api repos/Experto-AI/quickscale/dependabot/alerts?state=open`) and fix any that remain at
  their lockfile. (4) `quickscale update` moves existing projects to `posthog` 8.x through its
  `poetry lock` refresh, but never touches the user-owned `frontend/pnpm-lock.yaml` or
  `frontend/package.json`. Add a CHANGELOG upgrade note telling existing projects to run
  `pnpm update posthog-js` in `frontend/` and redeploy. **Files** `quickscale_modules/analytics/pyproject.toml`,
  `quickscale_modules/analytics/src/quickscale_modules_analytics/services.py`, `poetry.lock`,
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/package.json.j2`,
  its `pnpm-lock.yaml` and `src/posthog-js.d.ts`. Coordinate with SA616, which owns the PostHog CSP
  origins. **Acceptance** A generated project resolves `posthog-js` ≥ the current 1.x release and
  `posthog` 8.x; the analytics module tests and the generated frontend build and tests pass; capture
  with a configured key still sends one event with the expected distinct ID and properties; no
  Dependabot alert stays open on `main`; the CHANGELOG carries the existing-project web upgrade step. **Dependencies** SA397. **Gate** Task tier with the
  analytics module suite and the generated-frontend checks.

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
  **Audit** `post-redirect-get`. **Dependencies** SA531, SA397.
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
  **Audit** `module-snapshot-scalar-coercion`. **Dependencies** SA569, SA397.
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
  (4) **Measured 2026-12-09 on bap-web production** (after the SA396 cutover): no browser events
  at all. The production image is built without `VITE_POSTHOG_KEY`, so the served `analytics.js`
  carried no key and never called `posthog.init`. Setting `POSTHOG_API_KEY` in Railway and
  redeploying could not reach the browser, and the generated CSP would have blocked it anyway.
  Every migrated showcase_react site ships with browser analytics dead until it is hand-fixed.
  bap-web `4dc1e59` carries experto-ai-web's server JSON block and `analytics.ts`, and derives
  the CSP origins from `POSTHOG_HOST` (`<host>` plus `<region>-assets`, US when unset).
  The migration procedure (Phase 4 item 4, Phase 5 item 13, module environment variables) checks
  the browser path as the interim step.
  **PostHog docs** (read 2026-12-08: `posthog.com/docs/advanced/content-security-policy`,
  `/advanced/proxy`, `/libraries/js`, `/libraries/js/config`, `/libraries/python`,
  `/libraries/django`): the CSP page recommends `https://*.posthog.com` in `script-src` and
  `connect-src`, plus `worker-src 'self' blob: data:` for session replay. It advises against
  stricter lists because "the exact subdomains may change". Behind a reverse proxy, only the
  proxy's own domain is needed, with `ui_host` set to the PostHog app host. SDK conformance gaps
  found in the same review: `capture_event`'s `TypeError` retry `capture(distinct_id, event,
  payload)` cannot work on the `capture(event, **kwargs)` signature of SDK 6 and later, and it is
  itself a fallback. Server-side anonymous IDs (`anonymous:<hex>`) create person profiles; the docs
  mark such events personless (`process_person_profile: False`). The browser `posthog.init` omits
  the recommended `defaults` snapshot, and `capture_pageview: true` records only the first load, not
  client-side React route changes (`'history_change'`). The docs now cover the Python SDK 8.x; the
  module pins `<8`. Verified fine: the client is built in `ready()` (gunicorn does not preload), and
  SDK 7.91 registers its own exit flush.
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
  one browser config source, server JSON or build-time `VITE_*`; (ix) whether the SDK conformance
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
  **Dependencies** SA397, SA573. **Gate** Task tier with the analytics module suite and a
  generated-project lane.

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
| SA445 | **Track 3.** Option (a) remainder: storage declares a media-handle capability; `dr_engine` stops importing storage by name; drop that rule 37 exception (Tier 2-full). Acceptance: detector passes without the storage entry; backups media capture and restore unchanged. | v0.90 released; earlier on a second media provider |
| SA446 | **Track 3.** Option (a) remainder: backups passes `db_url` and `allow_host_alias` in its DR policy; core stops reading `QS_BACKUPS_DB_URL`, `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (rules 5/35; all three connection names, coherence 2026-11-18); env names unchanged for operators; drop those exceptions (Tier 2-full). | v0.90 released; earlier on the N5 backups rename |
| SA447 | **Track 1.** Option (a) remainder: modules register shell fragments with the kit; orgs registers the VIEW-AS banner and `_shell.py` stops naming orgs; drop that exception (arch lead `kit-shell-fragment-registration`; Tier 2-full). | v0.90 released; earlier on a second shell-fragment module |
| SA478 | **Track 3.** Move core DR state out of `.quickscale/backups/` into a core-owned directory (user decision 2026-11-19, option B). Plan the versioned handoff and choose dual-read or migration for existing lock, journal and record state. Prove mixed-version refusal and rollback, add an adoption step, drop the three rule 37 path-segment exceptions SA474 lists (Tier 2-full). | v0.90 released; with SA446 or the N5 backups rename |
| SA457 | **Track 3.** Coherence `core-module-name-references` remainder: orgs declares its tombstone lookup through the purge-history registrar (`register_purge_history_table`); `_purge_barrier.py` stops probing orgs by name; drop that rule 37 exception (Tier 2-full). | v0.90 released; earlier on a second purge consumer |
| SA587 | **Track 3.** Retired SA511b slice B (user decision 2026-11-27): an automated serial Docker/PostgreSQL restart drill (the per-node E2E namespace itself landed in SA511b slice C), the daemon-clock comparison fix and the replacement-claim narrowing recorded as SA511b leads, and any hardening against a competing apply on one project namespace. The unreviewed starting point is `archive/sa511b-b` (`a8aa1685b`); its open findings were SA511b's former closure criteria (10)–(21). Write the threat model and decide the concurrent-apply actor before dispatch (Tier 2-full). | v0.90 released; earlier if concurrent applies on one namespace become supported |
| SA588 | **Track 4.** SA586 remainder (user decision 2026-11-27), outside SA586's two recorded helper windows: an interrupted FIFO quarantine whose marker is unreadable under an inherited default ACL is recoverable by plain retry or refused before the quarantine is left, with pre-lock inspection read-only; the locked permission recovery restores the original mode of any entry it cannot prove apply-owned, and foreign directory and marker cases keep their permissions (Tier 2-full). Also covers the same-uid replacement windows left after SA586 at the post-check path/name actions in `_generation_stale._marker_matches_at`, `_generation_stale_cleanup._revoke_marker_path`/`_revoke_marker_at`, `_generation_private._unlink_owned`, `_create_private_directory`, `_install_fifo_copy`, and the `.quickscale` merge and empty-target `rmdir` (outside the cooperative lock contract). | —; earlier on a reported unreadable quarantine or a supported host with default ACLs on project directories |
| SA626 | **Track 1.** Railway CDN for generated projects (raised 2026-12-11), two phases. **Phase 1, exploratory and user-decided (no product code):** enable Railway's per-service CDN caching (`railway cdn enable`, free, honors origin `s-maxage`/`max-age`, never caches `Set-Cookie`, `private`/`no-store` or `Vary: Cookie`) on one migrated site's non-production service and record `x-cache`/`age` for collected static files, the Vite island output under `static/frontend/`, public HTML, logged-in pages and htmx partials. Confirm or refute: WhiteNoise sends `max-age=60` for the Vite output because `production.py.j2` uses `CompressedStaticFilesStorage` and no `WHITENOISE_IMMUTABLE_FILE_TEST` is set; the edge keeps `Vary: HX-Request` apart, or htmx partials are not cacheable; query-string fragmentation and the default purge-HTML-on-deploy are acceptable. Then explain the options plainly and record the user's choice here: (A) operator docs only; (B) A plus a generated immutable-file test for Vite's hashed names; (C) B plus `quickscale deploy railway` enabling the CDN and its purge and HTML modes through the API; (D) Railway Websites as a separate static origin, expected to be rejected (cross-origin CORS and CSP, deploy ordering, a second service). **Phase 2:** deliver the chosen option with a project-contract step for existing projects and enable it on bap-web and experto-ai-web. Acceptance: after a deploy, hashed static files return `x-cache: HIT` with a long `max-age`; logged-in pages, htmx partials and responses that set cookies never return HIT; the CSP is unchanged (Tier 2-light for phase 1; phase 2 tier set by the decision). | N11 |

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
| Railway Infrastructure as Code (SA596 option C, then A) | 1 | SA596 sets Railway service settings through the public API because Config as Code is deprecated (2027-01-01 cutoff). Trigger: Railway's Python IaC (`.railway/railway.py`) leaves beta (option C, preferred: no Node toolchain), or the TypeScript `.railway/railway.ts` reference (option A) documents restart policy, Dockerfile path and builder, or Railway deprecates the API settings. On promotion: generate the IaC file from the project contract, apply it from `quickscale deploy railway` (`railway config apply`), retire the API path, and cut both migrated sites over. |
| Module names left in core and kit (coherence `core-module-name-references` option (c) remainder; arch `core-holds-module-vocabulary`) | 3 for SA445/SA446/SA457/SA478, 1 for SA447 | Scheduled after the release as SA445–SA447 and SA457 (Out of scope), which complete option (a). Promote one earlier when its trigger fires: a second media provider (SA445), the N5 backups rename or a change to the backup env names (SA446), a second module needing a shell fragment (SA447), a second purge consumer (SA457); SA478 rides with SA446 or N5. Rule 37's string-form detector keeps the exception list from growing silently. |
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| Tenant M2M through-table protection (arch `tenant-m2m-through-unprotected`; SA421 landed) | 2 | MIG re-freeze or the first new tenant M2M. Start with a Tier 2-full inventory and isolated schema/test rehearsal covering CRM's two relations and blog's one. Compare explicit org-scoped through models with RLS against same-org triggers. Prove relation counts and allowed same-org writes before choosing. Stage compatible prep per module. Review the actual conversion separately once MIG's rollback and downstream parity are established. |
| Preserved-table migration derivation (arch `recovery-lifecycle-protocol-unowned`; formerly `preserved-table-migration-state-hand-coded` option 1) | 3 | MIG planning, or a third dump-excluded table. `register_dump_excluded_table` carries the model, its owning migrations are derived from the migration graph, and one preparer applies one rule; typed restore-attempt outcomes land in the same re-freeze. Acceptance: restore a pre-freeze archive into a post-freeze target. |
| Writer authority fencing (arch `recovery-lifecycle-protocol-unowned`, tech `dr-advisory-lock-loss-unfenced`) | 3 | Demoted from the schedule on 2026-11-29 (former SA583, SA491, SA584, SA518, SA578; bodies at `5c22f22ab`). Promote on a second web replica, a recorded erasure obligation, a restore incident with a live stale writer, or a real recovery that must clear an unresolved attempt. Then: plan the target-bound writer contract from the guarded restore boundary and `dr_engine/_lock.py`; prove on isolated PostgreSQL that a paused or disconnected archive writer cannot commit after authority transfers; extend the contract to forward migration and replay with the same proof; integrate behind one explicitly selected isolated maintenance path. Activation needs a separate D4 risk decision. |
| Shared project recovery record (arch `project-recovery-admission-procedural` remainder; SA507 and SA508 delivered each command's durable record) | 3 | Promote with SA514's descriptor migration, or earlier on a recovery incident that needs one record across apply, update and removal. Apply, update and removal keep their own durable records and continuation rules under the shared operation lock until then. |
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
- The security static-analysis gate reports an unsuppressed Bandit B506 on the strict YAML loader in `quickscale_cli/src/quickscale_cli/commands/_remove_recovery.py`; the same finding is present on `v91` before this delivery. (found in SA595)
- The secret-scanning gate reports a stale `generic-api-key` suppression for `quickscale_cli/tests/commands/test_publication_boundary_regressions.py`; the suppression is already stale on `v91` before this delivery. (found in SA595)
- The quality gate reports four fail-column findings: `_remove_recovery.py` at CC 66 and 1976 lines, `remove_command.py` at 1098 lines, and `development_commands.py` at 801 lines; the same counts are present on `v91`. (found in QST7)
- The coverage policy reports `_purge_authority_events.py`, `_purge_authority_files.py` and `_purge_authority_journal.py` below the per-file floor; the same percentages are present on `v91`. (found in QST7)
- The module-seal check reports backups, billing, crm, forms and orgs stale against the `0.90.0` tags; the module trees and split inputs are identical on `v91`. (found in QST7)
- The generated core E2E harness failed once on a JavaScript error at `/accounts/login/` and passed alone on retry; the base `v91` core run passed alone. (found in QST7)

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
