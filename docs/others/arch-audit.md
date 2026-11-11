Audited: e885a1077edcad4d4b931eca9f422d1fdddd8f0e (v90) · 2026-11-04 · working tree dirty · prompt: deep-architectural-audit v11

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI, runtime library, and workspace of twelve first-party modules. It emits standalone Django/PostgreSQL 18 projects with a React/TypeScript frontend; modules are embedded through git subtree, while generated theme files belong to the recipient project. There are two deployment realities: the maintainer/release toolchain and the generated application, documented as one Railway app service plus PostgreSQL, with Docker development. Generator state is local YAML; application state includes PostgreSQL rows, local/S3 media, provider state, and private backup artifacts. Supported axes include twelve module selections, solo/SaaS organization mode, local/cloud media, local/remote backups, console/Resend delivery, and runtime/operator database roles. This is a single-author repository with substantial integration history, not a distributed-service estate. The roadmap makes restore-aware deletion optional for 0.90.0 until the first real upload or erasure; the property portal and teams remain unscheduled. Scope is the generator-to-project lifecycle, module boundaries, tenancy, effects, and release/recovery paths; detailed leaf business behavior and the full frontend are sampled. The remaining consequential gap is deletion authority that a restore can rewind; apply progress is now bound to the desired intent being resumed.

This was an independent fresh investigation before the previous architecture report or companion hand-offs were read. Enumeration and cold verification were delegated; ranking and the four finding gates were decided centrally. Previous IDs were reconciled afterward, rather than used as the initial search plan.

### Snapshot and evidence basis

The header identifies HEAD; the fingerprint table below identifies the inspected local changes. Eight files were dirty initially. `quickscale_modules/orgs/README.md` and `docs/technical/module_conventions.md` also changed during inspection; their final contents/diffs were re-read. Relevant source fingerprints were stable at the final check. No untracked input was read. The only repository write made by this audit is this deliverable. Prior reports were inputs only after the independent pass; the prior architecture artifact's pre-write SHA-256 was `c9ee3823e01abb816fa9b16f5bbd02041f35781d00365c92ec2cdac1e2b77d51`.

| Inspected changed input | SHA-256 |
|---|---|
| `docs/technical/module_conventions.md` | `6806e38a7f14d86688abd72641e64e2355e4ae99438c7ea2f51c8d28ebb732a1` |
| `quickscale_core/src/quickscale_core/runtime/conventions.py` | `e4cc495fdd553e3f0029cfc0d06a022ed5dd8026e3b63512d208fcbb6effa7a4` |
| `quickscale_core/tests/test_runtime_conventions.py` | `4e8773dc9c525b0ed1b0157bf82cdd268ad853c9d4229df4dbbc46b2dacd70a5` |
| `quickscale_modules/orgs/README.md` | `ae93671f4e5efbecfb99a8af21c1acd908c23272297d3cf4b74c9e55a05ce5ba` |
| `quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py` | `6beefdababed61644b7c6131f0daa7e8d0b5d1cef5bde27703c0ac8e96d4c4ec` |
| `quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py` | `c8cf0efb198f06387525c34611e8f7add4304698fed20618d9866fda03cf1e7d` |
| `quickscale_modules/orgs/tests/test_operator_access.py` | `de406192f213a7b2871487fcff1eac6b4f8ad346fc94e26219174123b7cae5f3` |
| `quickscale_modules/storage/README.md` | `a286cf5fedcbad5a9d0293c51add7e56ef061b5ec5a33df9e35c0789f4700b8d` |
| `quickscale_modules/storage/src/quickscale_modules_storage/management/commands/quickscale_storage_media_inventory.py` | `04ec40f87b81bffe3531ff3164d0881e63b908e2375a14fadafcc94c1e154688` |
| `quickscale_modules/storage/tests/test_media_inventory.py` | `6cad678d5de0494d8e0f2ce7293b088ec522192af7608f9303714e922d04c869` |

Scratch evidence: `/tmp/quickscale-autopsy-v11/orientation.{md,yaml}`, `inputs.json`, `final-inputs.json`, `measure.py`, and per-unit ledgers. These are local working artifacts, not repository dependencies or committed evidence. Source citations below use repository-relative paths and inclusive line ranges; every ranked-finding anchor was reopened this pass. No tests, generators, gates, package installs, migrations, services, network calls, or recovery experiments were run. Measurement scripts read files/git; the YAML census imports only the already-installed parser.

### Declared architecture

Read README, the technical policy/implementation/module/organization/upgrade documents, roadmap, deployment operations, planning files, relevant release history, and module declarations. The load-bearing rules are:

- Desired state is `quickscale.yml`; `.quickscale/state.yml` is the sole applied-state owner. The recovery ledger records progress, and mutating commands serialize under the state lock. Apply promises incremental, idempotent convergence (`implementation_contract.md`, Plan/Apply Contract).
- Modules own options, adapters, capability declarations and managed contributions. Themes are one-time user-owned scaffolding; the versioned runtime facade carries upgradable executable behavior. Layer and facade gates constrain imports (`module_conventions.md`, rules 4/5/12/37; `decisions.md`, Split-Facade Seams).
- Immutable release tags identify embedded module content. Update preflights the entire set, records targets before pulling, resumes that set, and preserves frozen migration bytes (`decisions.md`, Module & Theme Architecture).
- Organization isolation combines marker-derived tenant membership, scoped managers, exact FORCE-RLS policies, a restricted runtime role and an eager role guard. Project-owned tenant models participate through the same markers (`decisions.md`, Multi-tenant SaaS Architecture).
- Purge is explicit, ordered and provider-state guarded; new media keys have owners and app-declared file-delete obligations. Backup v2 captures database and media; database restore and media sync are distinct operations (`decisions.md`, Backup Artifact Format; roadmap SA338/SA339).
- A derived gate registry feeds Make/local/hosted/publish stations. Generated-contract changes declare classified adoption steps; content checks prove manual adoption, deterministic writes prove managed regions, and package pins prove package-only changes.

There is no supplied incident/metrics export or numeric SLO/RPO/RTO. The pain record is source/history: repeated contract-adoption repairs, the SA338/339 deletion work, and the earlier prerender reversal (`7059b19e`, followed by `4bfbe7aa`). The latter has an explicit design rationale; it is not evidence the architecture defeated an attempted fix.

### Quality scenarios

| Stimulus | Conditions and boundary | Required response / measure | Source and competing quality |
|---|---|---|---|
| Apply a plan; process stops after wiring/hash capture | Existing project; local state, ledger, managed files, dependencies | Same-intent retry converges without losing hashes or user edits; changed intent must be rejected or replanned. Numeric recovery target unknown. | Implementation contract; `_steps.py`; retained recovery tests. Fast resume versus trustworthy convergence. |
| Tenant code runs without, or under the wrong, organization | Generated app with restricted PostgreSQL role | No cross-organization reads/writes; exact policies plus boot refusal. Zero unauthorized rows is the invariant, not a measured production result. | `organizations.md`; tenant/RLS source. Isolation versus operator convenience. |
| Restore a backup older than a completed purge; optionally sync media | Database and object store can represent different moments | Purged organization remains absent before recovery is declared usable; otherwise refuse. Retained deletion history must survive restore. RTO/RPO unknown. | Roadmap SA339(b,c); tombstone/restore code. Erasure continuity versus historical recovery availability. |
| Upgrade an existing project's runtime contract | User owns root/theme files; core/module versions change | Package-only fix needs no hand edit; failed manual content stays unrecorded; user edits outside markers survive. | Upgrade-path policy, SA336 acceptance-probe source. Ownership/compatibility versus automatic upgrade reach. |

### Boundary map and walkthroughs

| Components / edge | Kind | Invariant owner | Time / failure assumption |
|---|---|---|---|
| `main:cli` → config resolver → apply orchestration | Call/config | Manifest validator and CLI | Current desired config is valid; recovery binds its canonical intent and refuses a changed or unidentified one before any effect. |
| Apply → state lock → `StateManager` + `LedgerManager` | Shared files | State owner; progress owner is separate | Atomic file replacement and live-owner exclusion; no cross-store transaction is claimed. |
| Update → Git remote/tag → subtree → wiring/state | Network/build/state | Seal preflight and update journal | Exact target SHA retained through interruption; whole set finalized once. Remote availability remains required for unavailable objects. |
| Request → identity middleware → tenant context → ORM/PostgreSQL | Authority/call | Manager, RLS and runtime-role guard | Context reset in `finally`; privileged serving refused. Console-managed live roles remain unverified. |
| Purge → provider reconciliation → row transaction → media executor | Authority/external effect | Removal coordinator and organization lock | Tombstone retries post-commit media failures while current database history survives. |
| Backup/restore → privileged PostgreSQL tools; media sync → captured objects | Administrative effect | DR engine and artifact checks | Artifact compatibility/checksum is checked; deletion authority has no independent restore-surviving owner. Local restore lock shares fate with its host. |
| Module manifest/adapter → managed outputs/runtime → user-owned project | Build/config/public contract | Module declares; core renders; recipient owns surrounding files | Content/pin checks and region drift distinguish delivery mechanisms. |
| Release gates → wheel build → artifact upload → PyPI | Build/trust | Registry, shared builder, publication jobs | Actual release artifact is transferred unchanged; smoke wheels are separately built. External environment controls were not inspected. |

**Normal path:** existing-project `apply` parses desired state, checks contract vintage, acquires the lock, reloads authoritative state and computes the delta; it embeds additions, saves post-embed state, renders wiring, captures hashes, syncs environment/dependencies, then confirms migrations/deployment and finalizes. **Failure branch:** a stop after step 4 leaves state and a step-5 resume pointer. Same-intent recovery preserves the sole state owner; changed desired options are refused before that pointer is reused (Finding 2 resolved). There is no exactly-once claim for Railway deployment: a lost reply can cause a repeated deployment; no data-loss conclusion is inferred from that alone.

**Lifecycle transition:** backup capture stores a database dump and then a captured media set; atomic cross-store capture under concurrent writes is not established by this review. Organization purge commits rows plus tombstone, then runs idempotent file executors after commit; provider failure is surfaced and UUID retry repeats the effects. Restoring an older database removes the later tombstone and recreates the rows. A subsequent media sync restores captured objects independently; neither path consults deletion history outside the recovered database (Finding 1). Backup content integrity and restore-time deletion continuity are separate guarantees. No automatic workflow redrive was found on this purge path: the operator repeats it; SDK-internal retry budgets were not inventoried. Cross-host restore exclusion and restore-before-serving operational discipline need external confirmation.

### Measurements and history

Commands: `git log HEAD --no-merges -M --since=2025-11-04 --format=@@%H%x09%s --name-only`; scratch `measure.py` aggregates current sizes, absolute imports and module pairs. Exclude commits touching more than 30 paths, explicit bulk formatting/version/dependency sweeps, tests, generated migrations, vendored/build/cache/lock/process artifacts, roadmap/changelog/audit text. Product templates and operational gate scripts remain first-party. Renames are requested but historical path identity is not completely stitched; per-file counts are directional. Absolute importer counts exclude relative/dynamic imports. Fix-subject density is a heuristic, not defect causation. Subtree/split replay and worktree merges can inflate churn; ownership measures authorship, never unseen review.

- History: 5,841 reachable commits, 1,735 merges; oldest reachable date 2025-03-19. Twelve-month window: 3,929 nonmerge commits; 129 bulk and 12 explicit sweeps excluded; 958 commits contain retained source. Current measured population: 868 source/template/script/workflow paths, 187,292 lines. One author identity across measured seams; **reviewer participation cannot be inferred**.
- Churn × current lines leaders: `data/project_contract.yml` 60×818; hosted `ci.yml` 47×980; `check_ci_locally.sh` 38×985; `apply_command.py` 78×394; `generator.py` 34×770; `_module_update.py` 16×1,500. These direct inspection, not findings.
- Ten cross-module pairs meet ≥5 shared commits and degree ≥0.5. Examples: blog/listings 21 shared / min(62,31) = 0.677; DR/backups 15/min(28,55) = 0.536; CLI commands/core contracts 19/min(181,38) = 0.5. Expected seam changes are not themselves coupling defects.
- Absolute importer lower bounds × churn: runtime package initializer 65×19; org context 25×27; org models 38×11. Fix-subject densities: core utilities 10/23, CLI utilities 19/67, generator 37/186, DR 2/28. No personnel or quality judgment follows.
- Census: 12 modules; 12/12 register the generic startup settings check and expose services; 22 concrete tenant models (billing 4, blog 4, CRM 7, forms 4, listings 1, social 2); two abstract bases excluded. Media census: two module-owned org-purge executors; three organization image fields, one user-avatar field and embedded blog content. User avatars use account anonymization, and user-scoped editor objects are not implied to belong to org-prefix purge. Fifteen CLI top-level entries; 16 apply steps; 25 gate declarations across five contexts.
- YAML-aware contract census: **75 top-level steps / 138 nested `adoption_steps`**; classes 55 manual, 13 informational, 2 managed, 5 package. Four module-vintage instructions are a separate population. The prior architecture report's 124 counted double-quoted entries only and missed 11 single-quoted entries; its claim that 135 was unreproducible is withdrawn. The technical companion's correction is supported. YAML parsing also reproduces the historical 68/131 at `1edc5293` and 72/135 at the previous header `9b337c33`. At the twelve-month ancestor `14f9acc02352bde87ac08766c937e461b18c2c88`, these module/contract structures did not exist: 0→12 manifests, 0→75 contract steps, 0→22 tenant descendants reflects introduction, not a stable annual growth rate.

**Re-run delta:** previous header `9b337c332e0548509925ff3e37705691e1f09068` to HEAD contains **19 commits / 13 nonmerge**. The prior report already contains retrospective closeout edits for changes later than its header; its status prose is not a substitute for revision identity. Diffs were checked, including behavior hidden under gate/help descriptions. Classification: closeout behavior — `02b80146`, `c9a564d1`, `0a679d2b`, `d24481a2`, `e885a107` (adoption), `0ea080e9`, `2c8e6ce3`, `c363596c` (ownership/purge), `3a762dae` (inventory); closeout CLI guidance — `b83d8540`; housekeeping nonmerge — `65a25073`, `7c1c3e09`; `b068b28c` is documentation-only SA341 closeout; six merges integrate these changes (two housekeeping, four behavioral). Four generic merge integrations are classified **unlabeled-behavioral** from their first-parent diffs: `a9e8ec6e` (multi-target verification), `5dcd9d61` and `533ce0fc` (inventory into package/purge work), `3ce0a3a0` (package proof). Their behavior traces to labeled commits; remerge inspection found the storage export union at `533ce0fc` preserved both deletion and inventory. This does not imply missing review. Totals counting integrations: 11 closeout, 4 housekeeping, 4 unlabeled-behavioral; the table in the scratch delta ledger lists all 19. `c363596c` deserves explicit mention: its “satisfy gates” diff replaces a one-entry invalidation capability map with direct declared-hook access and gives missing media executors a specific `CommandError`; it was inspected as behavior. Local changes replace storage's org-specific import with a generic audited-read capability and related documentation/tests; they do not add deletion-history persistence.

### Coverage and residual risk

Full load-bearing functions/modules read: apply entry/ordinal runner and ledger/executor, update preflight/resume/finalization, wiring assembler/adapter registry, content-adoption checks/verification, tenant middleware/managers/RLS/operator scope, purge transaction/tombstone/file executor, media sync and restore locking, publish workflow and shared wheel build. Relevant tests were read as architectural evidence, not run. Sampled: other update IO/helper branches, the 12 module services/admins/routes, billing reservation/reconciliation, storage inventory/helpers, template/theme and deployment source, devtools migration path, remaining gate scripts and the top-20 hotspot functions. Skipped: exhaustive business-service and frontend review, live providers/databases/cloud accounts, full configuration matrix and runtime performance/recovery experiments.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XIV, XV, XVI, XVII, XVIII, XIX, XX, XXI · inert: none at generic source-scan level · unassessed: frontend interaction/accessibility archetype block; live enforcement/economics/recovery evidence · archetypes: generator, CLI, library, trusted in-process module host, monorepo, generated tenant service/frontend · finding lenses: I, IV, V, VII, XVI, XVIII, XIX, XXI.` ML, streaming, firmware and agentic-specific blocks do not match this product. The 4,096 syntactic module subsets (before dependency constraints), other mode/backend axes and their combinations are not exhaustively exercised; exact reachable/tested cell count is unknown.

Out-of-repository unknowns: current `bap-web` media, replica count, staff permissions, pooler mode, bucket versioning/retention/CDN expiry, provider-held personal-data deletion, Railway backup controls, second-project adoption, and independent operator deletion records. No outstanding investigation lead is represented as cleared; such context-dependent leads live below. Source establishes mechanisms, not incident frequency, throughput, legal compliance, actual PostgreSQL policies in production, or a proven restore time. No complete import-cycle graph or fully rename-stitched co-change graph was computed. Silence here is not a clean bill for uninspected runtime/configuration cells.

## Enforcement census

| Invariant | Owner / enforcement | Kind; gate scope | Change since previous artifact |
|---|---|---|---|
| Valid option shape and startup values | Manifest resolver → compiled settings schema → AppConfig check, 12/12 | structural shared validation; schema-gated | Stable; generic target/applicability schema grew, not module-specific validation copies. |
| Module dependency direction/public facade | Layer/import and split-facade checks | gated; closed for discovered distributions, explicit exceptions | Stable; six-provider social/core exception remains. |
| Setting/URL contribution ownership | `module_wiring.collect_wiring:220–324` rejects conflicts | structural | Stable. Managed payload files have a weaker last-writer merge, currently one producer. |
| Tenant query scope / row equality | TenantManager, FORCE RLS, composite FKs | structural, 22 enrolled models; marker-derived host apps | Stable; runtime state not inspected. |
| Runtime role and elevated commands | Eager boot guard; explicit command modes | structural fail-closed + closed-world parity gate over four stations | Stable; two sanctioned commands. |
| Cross-tenant inventory scope | Capability collector, one provider, transaction-local audited SELECT scope | structural command seam; declaration vocabulary gated | Dirty improvement; unavailable/disabled provider fails the report closed. |
| Removal obligations and upload ownership | App declarations/coordinator; discovered FileField conformance | structural coordinator + gated, closed over shipped tenant file fields | SA338 closes new-key and org-prefix deletion; host/custom fields and pre-owner objects need separate evidence. |
| Purges survive recovery | Independent authority port/store, purge-writer binding and refusal-only restore preflight exist; isolated replay/crash acceptance exists; production replay is disabled | convention/operator recovery | Partially advanced; isolated acceptance exists, no live replay authority. |
| Applied state and live writer exclusion | StateManager atomic replace, shared state lock | structural | Preserved SA317 single owner. |
| Resume certifies the current intent | Canonical intent digest bound before step 1; one CLI gate refuses a changed, legacy, or newer-format ledger | structural: digest + pre-effect gate | SA347 closed the gap; the discard path is explicit and rolls back nothing. |
| Update exact content/set | Seal tree, exact targets, journal, migration hashes | structural transaction intent + gated identities | Preserved; pending journal blocks apply/deploy. |
| Contract delivery/adoption | Derived emission watch, classes, content/pin checks, region repair | gated; closed inventory, declared witnesses rather than semantic proof | SA336 closure survives; 55 manual witnesses execute, package steps automatic. |
| Release/gate station membership | Registry-derived Make/CI/publish and wheel manifest inspection | gated; closed declared gate set | Stable; old count pins/literal platform versions remain bounded watch items. |
| CLI unattended behavior | Shared interaction helper in four commands; discovered CLI source/import scan | structural helper + source/import prompt discovery gate | Stable; operator deploy/push remain separate surfaces. |
| Restore artifact/exclusion | Migration/format/checksum validation; host-local live-descriptor lock | structural validation/exclusion on one host | Preserved SA322; no cross-host guarantee. |

## Summary table

| Rank | ID | Title | Horizon | Confidence | Size | Reversibility | Problem |
|---|---|---|---|---|---|---|---|
| 1 | `media-ownership-unmodeled` | Restore can erase deletion authority | 6–18 months | High | M | one-way door | Purge history is inside the database whose older recovery point can resurrect purged rows and media. |

## Machine-readable index

```yaml
schema: arch-audit/v11
audited: e885a1077edcad4d4b931eca9f422d1fdddd8f0e
snapshot_basis: "e885a1077edcad4d4b931eca9f422d1fdddd8f0e (v90); dirty inputs: docs/technical/module_conventions.md sha256:6806e38a7f14d86688abd72641e64e2355e4ae99438c7ea2f51c8d28ebb732a1; quickscale_core/src/quickscale_core/runtime/conventions.py sha256:e4cc495fdd553e3f0029cfc0d06a022ed5dd8026e3b63512d208fcbb6effa7a4; quickscale_core/tests/test_runtime_conventions.py sha256:4e8773dc9c525b0ed1b0157bf82cdd268ad853c9d4229df4dbbc46b2dacd70a5; quickscale_modules/orgs/README.md sha256:ae93671f4e5efbecfb99a8af21c1acd908c23272297d3cf4b74c9e55a05ce5ba; quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py sha256:6beefdababed61644b7c6131f0daa7e8d0b5d1cef5bde27703c0ac8e96d4c4ec; quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py sha256:c8cf0efb198f06387525c34611e8f7add4304698fed20618d9866fda03cf1e7d; quickscale_modules/orgs/tests/test_operator_access.py sha256:de406192f213a7b2871487fcff1eac6b4f8ad346fc94e26219174123b7cae5f3; quickscale_modules/storage/README.md sha256:a286cf5fedcbad5a9d0293c51add7e56ef061b5ec5a33df9e35c0789f4700b8d; quickscale_modules/storage/src/quickscale_modules_storage/management/commands/quickscale_storage_media_inventory.py sha256:04ec40f87b81bffe3531ff3164d0881e63b908e2375a14fadafcc94c1e154688; quickscale_modules/storage/tests/test_media_inventory.py sha256:6cad678d5de0494d8e0f2ce7293b088ec522192af7608f9303714e922d04c869; no untracked inputs read; deliverable excluded"
items:
  - {"id": "media-ownership-unmodeled", "status": "open", "rank": 1, "title": "Restore can erase deletion authority", "lenses": ["I", "IV", "XVI", "XVIII", "XIX"], "horizon": "6-18 months", "confidence": "High", "size": "M", "reversibility": "one-way door", "depends_on": [], "amplifies": [], "anchors": ["quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_support.py", "quickscale_core/src/quickscale_core/dr_engine/recovery.py", "quickscale_core/src/quickscale_core/dr_engine/_media.py"], "first_seen": "2026-11-02", "last_verified": "2026-11-04"}
  - {"id": "production-local-media-flag", "status": "accepted", "title": "Recorded local ephemeral production-media exception", "containment": "Explicit serving override required; prior operator acceptance retained as testimony", "revocation_trigger": "First real upload or second media-bearing project", "trigger_evaluation": "No revocation evidenced in repository; live trigger unverified", "first_seen": "2026-11-02", "last_verified": "2026-11-04"}
  - {"id": "core-holds-module-vocabulary", "status": "watchlist", "title": "Core retains bounded module vocabulary", "last_verified": "2026-11-04"}
  - {"id": "manifest-dsl-vocabulary-growth", "status": "watchlist", "title": "Manifest DSL growth", "last_verified": "2026-11-04"}
  - {"id": "session-advisory-lock-pooling", "status": "watchlist", "title": "Session advisory locks require affinity", "last_verified": "2026-11-04"}
  - {"id": "modules-english-only", "status": "watchlist", "title": "Module pages are English only", "last_verified": "2026-11-04"}
  - {"id": "two-filesystem-lock-implementations", "status": "watchlist", "title": "Three filesystem lock owners", "last_verified": "2026-11-06"}
  - {"id": "ci-provisioning-hand-pins", "status": "watchlist", "title": "CI provisioning pins module population", "last_verified": "2026-11-04"}
  - {"id": "trigger-inputs-legacy-name", "status": "watchlist", "title": "E2E trigger list must not become skip policy", "last_verified": "2026-11-04"}
  - {"id": "subscription-status-single-writer", "status": "watchlist", "title": "Subscription mutations remain billing-owned", "last_verified": "2026-11-04"}
  - {"id": "release-gate-version-blind", "status": "watchlist", "title": "Release version checks and TestPyPI allowance", "last_verified": "2026-11-04"}
  - {"id": "node-pin-duplication", "status": "watchlist", "title": "Repeated Node and pnpm literals", "last_verified": "2026-11-04"}
  - {"id": "tenant-removal-coverage", "status": "watchlist", "title": "Cross-store removal coverage", "last_verified": "2026-11-04"}
  - {"id": "admin-tenant-authority", "status": "watchlist", "title": "Explicit admin organization authority", "last_verified": "2026-11-04"}
  - {"id": "seam-unversioned", "status": "watchlist", "title": "Frontend seam has no negotiated version", "last_verified": "2026-11-04"}
  - {"id": "generator-autoescape-off", "status": "watchlist", "title": "Mixed source and HTML template escaping", "last_verified": "2026-11-04"}
  - {"id": "restore-lock-local-host", "status": "watchlist", "title": "Restore exclusion is host local", "last_verified": "2026-11-04"}
  - {"id": "cli-prompt-guard-hand-list", "status": "watchlist", "title": "CLI prompt gate coverage outside discovered sources", "last_verified": "2026-11-06"}
  - {"id": "postgres-image-pin-duplication", "status": "watchlist", "title": "Repeated PostgreSQL image literals", "last_verified": "2026-11-04"}
```

## Ranked findings

### Finding 1: Restore can erase deletion authority

**ID:** `media-ownership-unmodeled` · **Status:** open (retained original ID; narrowed root).

**Rank rationale:** High blast radius (3) × Medium likelihood (2) = **6**, Linear compounding. Recovery can recreate a whole purged organization; the supported purge/backup paths exist, but first real upload/erasure remains the roadmap activation condition and live use is unverified. Do not interpret this as a production incident or an immediate compliance finding.

**Horizon & trigger:** **6–18 months**; first real media-bearing purge/erasure with an older recoverable backup, or restoration of such a backup. SA339(b,c) is explicitly optional until upload/erasure, not an unconditional release blocker. **Confidence:** High for the source mechanism and enumerated consumers, independently cold-verified; production incidence unknown. **Context dependence:** wrong-for-now when real tenant erasure and recovery coexist, in the generated application. No new regulatory obligation is assumed.

**Problem:** The only durable authority for a completed organization purge belongs to the recovery domain that an older database restore rewinds.

**Evidence (all re-verified this pass):**

- `quickscale_modules/orgs/src/quickscale_modules_orgs/models.py:473–500`, `OrganizationTombstone`, describes itself as the “authoritative rerun guard.” `_purge_support.py:159–231`, `_execute_purge_transaction`, deletes organization/owned rows and creates this row inside the same database transaction:

  ```python
  OrganizationTombstone.objects.create(
      organization_id=org_id,
  )
  ```
- `quickscale_core/src/quickscale_core/purge_authority.py` provides the module-neutral authority port at `<BASE_DIR>/.quickscale/backups/purge-authority/`; `_purge_support.py` records approved intent before the first in-transaction delete, appends the deferred-file-effects completion, and marks it terminal, refusing a caller-owned outer transaction or disabled autocommit. A write failure refuses the purge before deletion, the intent survives a pre-purge database restore, and the legacy `purge-records/` records remain readable as terminal history. Restore now reads the journal in a refusal-only preflight that blocks a recovery point it cannot reconcile; an isolated replay/crash acceptance drives the module-owned idempotent executors through the port in disposable fixtures, and production playback remains disabled.
- `quickscale_core/src/quickscale_core/dr_engine/primitives.py:354–365` builds the destructive PostgreSQL restore; `recovery.py:939–975`, `_execute_restore_for_resolved_source`, validates, gates and executes it without independent purge history. `_restore.py:238–318` wraps it with compatibility data and the host-local lock.
- `_media.py:525–651`, `sync_backup_snapshot_media`, validates captured content then loops `for entry in inventory` at :607 and calls `_copy_media_item(...)` at :626–630. It has no purge filter; the preflight now refuses a recovery point that predates a purge before the copy loop, and the module-owned executors are exercised only by isolated acceptance; production replay remains disabled. Database restore alone resurrects rows; **media returns only if its separate sync is selected**.
- Census: **two** module file-delete obligations, blog `apps.py:53–55` and listings `apps.py:38–40`; **four** stored ImageFields (blog avatar/media asset/post image; listing image), plus blog embedded content. Three fields are organization-scoped; the avatar follows account anonymization. User-scoped Markdownx keys are not automatically org-purge obligations. Both local and S3 owner-prefix executors exist. The year-old ancestor has no module tree; no steady annual purge-volume trend is available.

**Counter-evidence:** Searched DR engine, runtime facade, backups module, CLI and operational scripts for purge/tombstone/replay participation. No restore replay or restore-time external deletion executor was found; the purge now records approved intent in the append-only authority journal outside the restored database, and restore reads it in a preflight that refuses an unreconciled recovery point but performs no replay; an isolated test-support harness drives the idempotent executors through the port in disposable fixtures only. The live purge is substantially fixed: `_purge_support.py` retries post-commit effects through the tombstone; the purge command runs declared file executors after commit, reports failures and supports retry. Owner-aware keys, file-field conformance and the read-only inventory are real safeguards. Artifact checksums, migration identity, confirmation, privileged-role checks and retention protect other properties. An external deletion ledger plus mandatory replay could contain this; whether one exists is an explicit operational question, not a claim of its absence everywhere.

**Why it compounds:** Growth variable = completed purges that must remain effective across retained historical recovery points. Each new purge adds deletion history that must outlive those points; new media-producing apps add effects the replay must discharge. Blog/listings, the 22 tenant models, project-owned tenant extensions, database restore entry points and both media backends already depend on this lifecycle. Restore currently cannot reconstruct the lost post-snapshot history from the restored database itself.

**Detection signal:** Compare completed purge IDs outside the target recovery point with rows/prefixes present after recovery; report unreconciled deletion count before readiness. No supplied incident record establishes this signal today. The inventory alone cannot distinguish a resurrected, referenced organization from an intentionally retained one.

**Steelman:** Immutable snapshots are supposed to preserve historical content. Rewriting every backup on every purge would spend recovery reliability and operator time. Keep snapshots immutable; if the product explicitly treats purges as reversible during recovery and operators maintain independent replay evidence, this can be acceptable. Current permanent-purge language and SA339's planned independent record/replay support retaining the finding, while the lack of confirmed uploads limits urgency.

**Correct shape:** Recovery must either prove that completed purges remain effective across database and media restoration, using authority outside the rewound state, or refuse that recovery before it becomes usable. Normal purge retries must remain idempotent and provider-state guarded.

**Do-nothing cost:** With no relevant live purges, little immediate operational cost. Over the next year, each real purge adds an external fact operators must reconstruct for every older recovery; a missed fact recreates tenant rows and potentially public media. Pre-owner keys and ordinary row-level orphan cleanup are separate bounded follow-ups, not proof this org-purge fix failed.

**Options:**

1. **Independent deletion-intent ledger plus mandatory replay barrier (M, preferred).** Record approved intent outside the restored database before irreversible deletion; use module-owned executors through a core recovery port. Restore/retry replays through database and media completion before declaring recovery ready. Incremental rollout: ledger new purges first, establish legacy history, then enforce the barrier. Risks: ledger availability can block purge/recovery; unknown/pending intent must have an explicit resumable outcome. Spends recovery availability for erasure continuity. One-way authority/retention commitment; does not rewrite immutable snapshots. A crash during replay resumes from durable intent.
2. **Restore eligibility floor tied to deletion epochs (M).** Persist a deletion watermark outside the database and reject snapshots older than the latest applicable purge; establish a post-purge recovery point before treating the operation as recoverable. Incremental with an initial watermark and explicit old-snapshot quarantine. Removes resurrection by refusal rather than replay, but spends historical recovery depth and can block recovery when a newer capture is unavailable. Watermark retention is a one-way commitment; failure must refuse, not silently fall back to an older snapshot.
3. **Accept with explicit operator containment (S to document/gate; not accepted by this audit).** For a demonstrably unused media/erasure path, prohibit pre-purge restore without an independently retained deletion list and replay checklist. Reversible policy, low implementation risk, but compounding remains operator-owned. First real erasure, additional operator/host, or missing deletion evidence revokes it. This cannot establish an automated guarantee.

**Recommendation:** Option 1 matches already-planned SA339(b,c) and the existing declaration/coordinator architecture; the b1 authority port/store, b2 purge-writer binding, c1 refusal barrier with its dry-run replay plan, and c2 isolated replay/crash acceptance are implemented; production replay authority remains unscheduled. Keep backup capture immutable and reuse app-owned idempotent executors. **Size:** M. **Reversibility:** **one-way door** once completed purges depend on the external record; verify retention, access/restore independence and replay before the first such purge. This replaces the prior report's overly broad two-way characterization.

**Guard:** A restore completion/readiness contract cannot succeed until all applicable deletion intents are reconciled; every discovered media purge obligation participates. Ledger write failure must block destructive purge. Test discovery of a new app obligation, rather than adding another hand-list.

**Acceptance check:** Source can establish the independent authority, mandatory barrier and idempotent callback ordering. Propose an isolated backup → purge → restore database → sync media scenario, including crash mid-replay and unavailable ledger: the purged org stays absent or recovery refuses; unrelated orgs remain unchanged. Preserve post-commit deletion, reserved-org refusal, provider reconciliation and immutable captured data. A cloud/S3 restore drill is runtime evidence to obtain, not an experiment performed here.

**First step:** Define the module-neutral durable deletion-intent port and its terminal/pending semantics before connecting the purge writer to it.

### Finding 2: Resume progress is not bound to desired intent

**ID:** `apply-resume-unbound-intent` · **Status:** resolved (SA347 b).

**Rank rationale:** Medium blast radius (2) × Medium likelihood (2) = **4**, Linear compounding. It affects one feature family—the CLI's project convergence—on a plausible interrupted-apply/configuration-edit path; no supplied incident proves frequency. **Horizon & trigger:** **now**; changing a legal mutable option or adding a module while an apply-recovery ledger exists. **Confidence:** High: full 16-step census, read writer/reader/callers and independently cold-verified counterexample. **Context dependence:** wrong-regardless for the supported recovery contract; deployment reality is the local CLI managing a generated project.

**Problem:** Apply certifies completed work by position in a previous run without identifying the desired configuration that made that work valid.

> **Historical evidence.** The evidence, counter-evidence and walkthrough below are the
> 2026-11-04 audited snapshot at `e885a107`, before SA347 b. The resolution entry and the
> enforcement row record the current pre-effect gate; read these paragraphs as the finding's
> original basis, not current behavior.

**Evidence (newly established, then rechecked):**

- `quickscale_core/src/quickscale_core/apply/ledger.py:100–102,266–305`, `ResumeCheckpoint`/`RecoveryLedger`, carries step IDs, a diagnostic Git tree and progress; at that audit snapshot there was no desired-intent identity. `apply/executor.py:69–77`, `resolve_resume_step`, resolves only the recorded recognized step ID.
- `quickscale_cli/src/quickscale_cli/commands/_context.py:400–469`, `_refresh_context_after_lock`, computes a fresh delta but retains recovery on ledger presence. Its `:170–222` gate forbids removal/immutable changes, not legal mutable edits or module additions during recovery.
- `_steps.py:615–625`, `_execute_apply_steps_locked`, implements the whole prefix decision as `return step_order >= first_step.order`. All **16 steps** were enumerated: embedding runs unconditionally; steps 2–16 are ordinal-gated. `_resume_post_embed_state:257–289` returns the old authoritative snapshot past step 2; `:317–360` skips completed wiring/hash steps.
- `_finalize.py:352–385` passes `state_snapshot=post_embed_state`; `_state.py:511–545` gives that snapshot precedence and clears recovery via finalization. `_steps.py:555–594` then displays completion. `analytics/module.yml:5–12` supplies a concrete mutable `enabled` option.

**Counter-evidence:** Searched CLI/core/scripts/tests for configuration/intent fingerprints, checkpoint invalidation, planner recovery restrictions and current-index comparison. None binds progress to desired input. Advisory locking and post-lock refresh correctly prevent concurrent state writers; release-adoption content checks verify release contracts, not the current option values. `quickscale_core/tests/fault_injection_harness.py:1–180` and `quickscale_cli/tests/test_apply_command_extended.py:6828–7017` prove valuable same-intent retries; their callback/context does not change on resume. A subsequent fresh apply can detect and repair an existing-option delta: this is **not** a claim of permanent undetectable drift. Implementation-version incompatibility was considered but no concrete cross-version consequence was established and is not part of this finding.

**Concrete failure walkthrough:** stop after step 4 with analytics enabled; change desired `analytics.enabled` to false; resume at step 5. Fresh delta sees the toggle, but snapshot/wiring remain from the earlier run. Later steps finish and print completion without applying the requested wiring. The next apply can repair it. If a module is added instead, unconditional embedding can occur while snapshot/wiring remain skipped; exact Git effects require an isolated regression, so that stronger outcome is not asserted as observed.

**Why it compounds:** Growth variable = configurable effects and input dependencies represented by the apply workflow, currently 16 steps and twelve selectable modules. Every new option or input-sensitive step inherits a requirement to decide whether an earlier run's prefix remains valid; there is no owning input/progress contract in which to express that dependency. Wiring, environment sync, dependency lock/install, Docker, migrations and deploy already sit downstream. More feature inputs expand the states that must be reconciled by each special-case retry workaround. The year-old tree has no comparable step registry; no reliable same-architecture annual rate is asserted.

**Detection signal:** An apply-complete event followed immediately by nonempty config delta, or desired options disagreeing with generated wiring after a resumed run. Proposed diagnostic fields: recovery intent ID versus invocation intent ID and the invalidation/replan decision. No supplied incident/metric confirms current frequency.

**Steelman:** Freezing inputs until a failed run completes makes an ordinal cursor cheap and predictable; current same-intent recovery tests support that use. Avoiding a full replay saves expensive Git/install/deploy work. Do not fix if input immutability is an explicit, enforced API precondition. A convention asking users to remember it does not enforce the shipped declarative convergence claim.

**Correct shape:** A completed prefix is reusable only for the intent whose inputs it certifies; a changed intent must be rejected, resumed separately, or invalidate the appropriate work before effects/final success. This must preserve the sole applied-state owner and user edits.

**Do-nothing cost:** Each newly configurable effect widens the interrupted-run matrix; operators encountering this path need an extra apply and must determine which output is current before trusting migration/deployment. Later fixes must cover more input-dependent stages. No estimate of incident counts or hours is supported.

**Options:**

1. **Immutable apply intent envelope (M, preferred).** Persist a canonical nonsecret desired-input digest and relevant execution choices as recovery intent, separately from applied state. Compare before embedding or suffix execution; reject mismatches with an explicit resume-original/replan path. Incremental schema rollout can refuse unidentified legacy cursors and offer a checked fresh plan. Low-to-medium migration risk, two-way metadata change; spends convenience to keep inexpensive same-intent resume. Failure/crash retains the bound envelope, and normal completion removes it.
2. **Per-step satisfaction/input dependencies (L).** Replace ordinal completion authority with recomputed satisfaction and invalidation based on each step's inputs and outputs. Land through a staged dual-check, preserving the old runner until it agrees. Higher implementation/verification risk, but changed intent can progress incrementally and future features declare dependencies once. Spends simplicity for selective rerun; irreversible effects need explicit reconciliation and cannot be inferred satisfied solely from local files.
3. **Reject any new intent until explicit abandonment (S–M).** Capture the original desired-file identity and enforce a strict frozen-input recovery API; an operator abandons progress and starts a fresh, reviewed apply when inputs change. Small seam, reversible policy, incremental. Removes accidental mixing but retains costly full replays and requires clear safe handling of already-performed effects. No automatic reset of an uncertain remote result.

**Recommendation:** Option 1 fits a local CLI and its existing update-journal precedent; a generic workflow engine is unnecessary. **Size:** M (ledger seam plus orchestrator/caller migration). **Reversibility:** **two-way door** for recovery metadata; no application-data transformation. A downgrade during an unfinished new-format operation must refuse or use its compatible reader, not silently ignore identity.

**Guard:** One pre-effect intent compatibility gate used by every resume path; architecture tests reject suffix execution/final success on mismatched or unidentified intent. Guard derives from the invocation input envelope, not a growing list of special-case modules.

**Acceptance check:** From source, no resume path can reach embedding/skipping/finalization before the intent decision. Propose isolated kill-after-each-boundary regressions with changed mutable option, added module and changed execution choice: either explicit refusal or convergence to the new intent; same-intent recovery still preserves state hashes, adoption IDs, user edits and late confirmation. Tests requiring real Git/Docker/provider effects remain proposed, not run.

**First step:** Introduce a canonical apply-intent value at context creation and compare it with the persisted recovery intent before `_embed_modules_for_apply`.

## Change-cost probe

Paper probes only; stations are authored/coordination points, not every generated output.

| Target | Actual stations, in order | Verdict |
|---|---|---|
| Resume after changing analytics enabled | `analytics/module.yml` establishes mutable input; desired `quickscale.yml`; `_context` recomputes delta; ledger/executor choose prior cursor; pre-effect intent gate refuses a changed ledger; `_steps` skips wiring; `_finalize` saves old snapshot | Finding 2 resolved: the pre-effect intent owner refuses a changed ledger before these stations run; same-intent recovery still resumes. |
| Package-only runtime correction | Owning runtime implementation; behavioral tests; `project_contract.yml` package step/minimum. Apply/update/status/deploy consume existing machinery. | Exonerated: no user file or gate-inventory edit. SA336 acceptance-probe source independently verifies the request-only route fix. |
| Add an ordinary module option | Module `module.yml` declaration and module-owned behavior/tests | Exonerated: resolver, settings schema, wiring and 12/12 generic startup checks enumerate it. No copied validation station. |
| Add a module-owned managed backend hook | Module manifest output declaration, module template/adapter and feature tests | Exonerated for common growth: managed-directory regeneration/hash discovery and prefix classification derive coverage. No new literal managed-path entry. |
| Add a shipped module with UI | Module tree; catalog/readiness entry; authoritative count; optional env-example spec; presentation seam rows; optional named Django-link table; layer map/docs; optional prompts. Bundled manifest is derived. | More than five authored stations, but inventories/layers are gated and host presentation is deliberate. Retain `core-holds-module-vocabulary` trigger; station count alone fails the finding gates today. |

**Fix-regression audit:** SA338 removed new-key ownership and live org-prefix cleanup gaps; it did not remove the restore-surviving-history mechanism. SA339 inventory adds diagnosis, b1 adds an isolated authority port/store, b2 binds the purge writer to it, c1 binds restore's refusal barrier and dry-run plan, and c2 binds isolated replay/crash acceptance; production replay remains unbound. SA336 c/d removes bulk unverified adoption: checks execute, all applicable targets matter, failing manual steps stay unrecorded, pin-proven package steps and verified steps record automatically, present regions refresh without a bulk flag. User-owned files outside markers and the single state owner survive. The original gate-copy worry remains bounded by derived scope/parity, not promoted as a relocated finding without a concrete growing cost.

## Fix order and interactions

The only remaining ranked fix is deletion authority (Finding 1); the apply-intent fix landed in CLI/core recovery metadata (Finding 2 resolved). Within Finding 1, durable intent semantics must precede restore enforcement; replay cannot depend on the database it is restoring. Restoring deletion history must not roll back the good live-purge retry behavior, and the resolved apply-intent seam must retain the single applied-state owner.

## Sound load-bearing decisions

1. **Restricted-role, marker-derived tenant isolation:** `orgs/managers.py`, `_tenancy_rls.py:17–48`, `checks.py` and eager AppConfig guard; 22 concrete models and host-app markers participate. Preserve fail-closed no-context queries, exact policies, transaction-local operator SELECT and context cleanup.
2. **Manifest-owned module configuration/contributions:** `module_wiring.py:220–324`, `manifest/entry_point.py:192–329`, and `runtime/conventions.py` validate, reject conflicting settings/URLs and publish a complete adapter set. Preserve ownership/discovery instead of moving module branches back into core.
3. **Immutable module identity and recoverable set updates:** `_module_update_seal.py:83–167`, `_module_update_journal.py:65–118`, `_module_update.py:764–944,1130–1310`; exact targets, migration identity and pending-journal refusal are real seams. Keep them.
4. **Single applied-state owner with atomic progress metadata:** `project_state_manager.py:109–193`, `apply/ledger.py`, `_steps.py:669–704`, `_state.py:511–545`. Recovery progress must remain distinct from applied state; hashes/user edits survive same-intent retries.
5. **Delivered contract proofs and immutable recovery captures:** `contracts/adoption_checks.py:142–234,386–481`, `adoption_verification.py`, managed-region hashes, and `_media.py:584–600`. Keep post-write content verification, pin proof, marker ownership and captured-byte checksum validation. These do not themselves prove desired-intent equality or deletion continuity.

## Accepted commitments

- **`production-local-media-flag`** — retain the team's recorded acceptance of local ephemeral production media in `bap-web`, with no re-argument. Containment reverified at `runtime/settings.py:368–410` and generated `settings/production.py.j2:184–196`: serving refuses local storage unless the explicit override is set. Provenance is the previous audit's settled operator testimony (preserved in history); its former roadmap quotation is no longer present. Revocation trigger: first real upload or second media-bearing project. **Evaluation: no revocation evidenced in repository changes; live trigger unverified**, not an assertion that it has not happened. Does not accept Finding 1.

## Watchlist

All **17** earlier IDs are retained because the invoker explicitly requested continuation of previously discovered issues after the fresh review. They are grouped into five families below rather than inventing new near-findings. No below-cut qualifying finding was dropped. “Unverified” means no trigger evidence was supplied; it does not certify that a runtime event did not happen.

1. **Module/configuration growth:** `core-holds-module-vocabulary` — 12 modules, six social providers and bounded core seam tables; thirteenth module/new module-named apply step trigger **not fired** (`module_discovery.py:48`, rule 37 exceptions). `manifest-dsl-vocabulary-growth` — single-module keyword trigger **not fired**; generic `targets`, `requires_modules`, `package_minimum` did grow and applicability serves orgs/billing/social, correcting earlier “no new keyword” prose. `ci-provisioning-hand-pins` — helper's `==12` remains; thirteenth-module trigger **not fired**. `modules-english-only` — English module policy remains (`module_conventions.md:428–430`); Spanish-module-page trigger **not fired**, portal deferred. All fail present growth/context pressure, not structural possibility.
2. **Gate and platform copies:** `trigger-inputs-legacy-name` — no gate-skip consumer, E2E allowlist only; skip trigger **not fired**. `release-gate-version-blind` — `VERSION` and both `_version.py` agree at 0.90.0; TestPyPI remains allow-failure at `publish.yml:357`; source-divergence trigger **not fired**, a TestPyPI-only failure is **runtime-unverified** (line 244 is Codecov, not another TestPyPI site). `node-pin-duplication` — six files agree on Node 24.22.1/pnpm 11.18.0; incomplete-bump trigger **not fired**. `postgres-image-pin-duplication` — helper/projection/workflows agree on 18.6; drift trigger **not fired**. `cli-prompt-guard-hand-list` — the scan discovers every CLI source and its reachable imports from the four automated roots, so a new direct prompt fails without a file-list edit; a dynamically constructed prompt or a new automated root remains the trigger (**not fired**); raw operator push/deploy prompts persist outside those roots. These are bounded gated copies absent measured drift/growth consequence.
3. **Work ownership and topology:** `two-filesystem-lock-implementations` — the purge-authority journal's per-organization `flock` is a third first-party filesystem lock owner, so the third-implementation trigger **fired**; the three owners are `advisory_lock.py` (state mutations), `dr_engine/_lock.py` (backup/restore exclusion) and `_purge_authority_journal.py` (one organization's journal publication). Disposition: retain three purpose-specific locks — each guards a distinct resource, and the new one is an internal append-serialization primitive — and reopen consolidation on a fourth implementation or a shared-abstraction need, not on the count alone. `restore-lock-local-host` — `_restore.py:49–81` derives target identity under local temporary storage; second host/replica/restore-runner trigger **unverified**, source default one replica. `session-advisory-lock-pooling` — billing `_locks.py:32–81` uses session locks; transaction/statement-multiplexed pooler trigger **unverified**, no pooler configured in source. Ordinary session-preserving pooling does not itself fire it. The restore and pooling watches fail established deployment pressure today; the lock-owner watch has fired and remains tracked with the disposition above.
4. **Authority and lifecycle:** `subscription-status-single-writer` — detected status writes stay within billing/Stripe; second provider/source writer trigger **not fired**, external SQL writers **unverified**. `tenant-removal-coverage` — five obligation owners, five anonymize handlers, eight declaration owners plus central org rows; first erasure/export obligation/request trigger **unverified**. Avatar deletion is one ephemeral post-commit callback (`blog/_anonymization.py:47–73`), covered here as bounded lifecycle follow-up; generic row orphan deletion is explicitly unscheduled. `admin-tenant-authority` — explicit admin org UUID remains accepted (`orgs/admin.py:180–246,302–350`); refined trigger is non-superuser staff **with relevant model/membership admin permission**, not merely staff status. That live trigger is **unverified**. Shared RLS validates selected scope, not the actor's choice.
5. **Frontend and rendering contracts:** `seam-unversioned` — producer/recipient validator still has no negotiated schema version; first skew incident trigger **unverified**, none supplied in repo. `generator-autoescape-off` — generator `Environment:399–407` is used for mixed source/HTML and disables automatic HTML escaping; HTML project-name input traces to validated slug (`:495–501,586–589`); hostile unvalidated HTML-input trigger **not fired** on inspected paths. New untrusted template/context inputs would reopen it. No live injection path established.

## Rejected candidates

- Procedural tenant isolation / implicit superuser serving — killed by scoped manager, exact FORCE RLS, eager role guard and generated isolation lane. Actual production settings still need verification.
- Privileged-command policy copies — four production declarations, two commands and a closed-world parity test (`test_privileged_command_contract.py:15–29` and cases). Deliberate fixed fail-closed cross-language contract; no new command/platform scheduled. Reopen only if that population grows.
- Runtime-private filenames bypass adoption — package implementation deliberately upgrades behind the facade; no stale emitted contract was found. Public-file watch precision alone is not a structural defect.
- Hermetic vintage ownership copies — 7 managed paths, one prefix, 3 region paths; equality gate derives expected values. Common new managed outputs require zero new gate copies. No present compounding mechanism beyond the retained growth watch.
- Missing general upgrade/adoption seam — killed by executing content witnesses, per-target checks, pin proof, deterministic region refresh and source of the real update acceptance probe. A text witness is not semantic equivalence, but that limit alone is not a new finding.
- Smoke/release wheel rebuild — actual publication artifacts are inspected and promoted unchanged; shared builder and immutable checkout contain separate smoke build. No growing consequence was established; environment protection remains external.
- Notification crash gaps — explicit best-effort post-commit delivery policy (`decisions.md:680–681`) holds; no promised durable worker or exactly-once effect. Adding an outbox is not justified by architecture preference alone.
- **`backups-restore-gate-env-coupling` (coherence hand-off)** — target-state ADR asks for explicit policy, actual recovery still centrally reads `QS_BACKUPS_ALLOW_RESTORE` (`recovery.py:628–638,939–946`). `allow_production` expresses intent rather than bypass. Both adapters share one consistent fail-closed gate; no new host/per-operation policy consumer demonstrates compounding today. ADR drift alone fails the load-bearing consequence gate; revisit if a second embedded host needs independently scoped policy.
- Managed output collision / avatar cleanup — first has one current producer (social's three managed files), second one external file-deletion executor. Last-writer collision and callback loss are bounded technical leads; a second conflicting producer or a durable personal-erasure requirement supplies a structural trigger. Avatar remains under the existing removal watch, not another ranked symptom.
- Unsupported scale/performance/cost claims — no measured live traffic, per-tenant budget pressure, shared-control-plane outage or retention bill supports a structural indictment. Source resource ownership includes media relay spooling with a 64-MiB in-memory rollover threshold and disk spill, cleanup on error, staged local publication and capture/restore checksum checks.

## Questions that would change the ranking

- **Media finding / accepted local storage / removal watch:** Have real uploads or erasures begun, is there a second media-bearing project, and is independent deletion evidence mandatory before an old restore serves traffic? An affirmative use/erasure answer moves Finding 1 to now and can revoke local-media acceptance; an enforced external ledger/replay can reduce immediate likelihood.
- **Deployment watches:** Do any live projects use multiple app/restore hosts, transaction-mode pooling, delegated staff with tenant-admin permissions, or unsupported frontend/core skew? Exact topology/permissions determine which retained watches promote. Prior claims of “no such live state” are historical testimony, not current verification.

## Red flags (out of scope — fix now)

None identified from inspected source. The previous report had none; no red flag is silently dropped. This is not a credential scan or a runtime exposure assessment.

## Coherence hand-offs

- Admin content scope uses an explicit admin selector while content routes use session authority; inspect sibling admin consistency under the operator/delegated-permission premise (`admin-tenant-authority`), without treating a coherent operator policy as a new structural root.
- Shared interaction applies to plan/apply/update/remove; raw prompts remain in module configuration and operator deploy/push. A consistent operator exception or a common interaction policy is a coherence question; the new-unlisted-prompt trigger remains in the watchlist.
- Adoption nested-count prose is inconsistent across historical reports; the correct YAML-aware count is 135. This pass corrects this deliverable and scratch orientation only; other documents/reports were not modified.

## Reconciliation log

The historical entries below are preserved verbatim as the previous artifact's audit trail. Their old counts, dates/header mismatches and interim statuses are superseded by the dated current-pass entries afterward; they are not current-state assertions.


- 2026-11-03 — `generated-contract-adoption-unverified`: **still-open**. SA336 a/b are a partial fix:
  classes and deterministic managed/region writes landed, but 70/72 steps remain non-mechanical, 0
  steps declare a `content_check`, no runtime reads it, and `sa318`/`sa320c` remain bulk-confirmable.
  The fix relocated the compounding into the `content_check` declaration (shape-only) and the
  `applied_mechanical_step_classes` gate. Step count 68 → 72; classes 55/15/2/0.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partially resolved** (SA336 c1, c3). All 55
  manual steps declare a check that adoption evaluates, and the tenant lane is refused when absent.
  Still open: informational auto-record, per-step flag behavior, region refresh, and the probe.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partial further** (SA336 c2). The two
  package-only steps (`sa334a`, `sa334b`) are classified `package` and record from the project's
  installed `quickscale-core` lockstep pin with no flag on apply/update; the other 13 informational
  steps change project files and still need the confirmation. Still open: per-step flag behavior,
  region refresh, and the probe (SA336 c4, d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **mechanism resolved, probe open** (SA336
  c4). `apply`/`update` record every verified manual step and every informational step with no flag;
  the confirmation records only passing steps, may proceed for one invocation, and names each
  failing target; a no-delta `apply` refreshes a present managed region whose body drifted or has no
  recorded hash. The status and apply region warnings now name the plain command. Remaining: the
  acceptance probe (SA336 d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved** (SA336 d). The acceptance probe
  in `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py` runs the real `quickscale
  update` path with no `--confirm-contract-adoption` against an existing project pinned to 0.90.0:
  it records `sa334a-request-only-shell-routes` from the pin, leaves the managed URLconf and the
  user-owned views byte-identical, and resolves `/settings/`, `/profile/`, and the org-scoped shell
  paths through a project-owned request-only view. The control shows the retired 0.89.0 capturing
  pattern raises `TypeError`, and an unchanged manual target still blocks a plain run unrecorded. A
  live two-version update remains an isolated experiment; the step count and class census are
  unchanged. Finding count **1**; roadmap rank for the media finding is now **1**.
- 2026-11-03 — `cli-headless-gap`: **resolved** (SA335). One shared `--yes`/`--non-interactive`
  option, one `interaction` helper and 0/1/2 exit-code contract, E2E uses `--yes`, and the AST prompt
  guard covers the four commands. Fix-regression audit: mechanism removed, interactive default and
  `remove --force` preserved, no new structural commitment beyond the watchlist prompt-guard list.
- 2026-11-03 — `media-ownership-unmodeled`: **still-open**. No media code changed in the delta;
  SA338/SA339 are scheduled but not landed; no real uploads documented; the accepted local-media flag
  still holds the durability exception.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 a). New keys carry an
  org/user segment, all five media routes use storage's owner-aware builders, and a closed-world
  `FileField` conformance gate covers the shipped modules; old keys stay readable. Still open:
  SA338 (b) purge `DELETE_FILE` obligation and SA339 inventory, durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 b). Blog and listings
  declare a `DELETE_FILE` purge obligation and delete their owner-scoped objects after the row
  transaction commits; a failed object delete fails the command and is retried through the purge
  tombstone, and a conformance gate fails a tenant media model whose app declares no obligation.
  Still open: row/tenant deletion outside the purge, SA339 durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA339 a). The read-only
  `quickscale_storage_media_inventory` report lists local and S3-compatible keys with no file-field
  or text-field reference and pre-owner keys; it deletes nothing. Still open: SA339 (b) durable
  purge record and SA339 (c) restore re-application.
- 2026-11-03 — `production-local-media-flag`: **carried** (revocation trigger not fired; no real
  uploads; no second media-bearing project).
- 2026-11-03 — watchlist: all 15 prior items carried with trigger evaluations; new
  `cli-prompt-guard-hand-list` and `postgres-image-pin-duplication`; `deploy-railway-prompt-bound`
  rejected (no automation consumer) with a revival trigger.
- 2026-11-03 — prior `Questions`: answered/updated — no second project; SA336(c) is the next Track 3
  slice; no real uploads; the backups engine is not installed on the live project (bap-web uses
  Railway recovery and local media); no erasure/export obligation is recorded.
- 2026-11-03 — prior `Red flags`: none existed; none found now.
- 2026-11-03 — roadmap rank labels: the roadmap still called `media-ownership-unmodeled` "rank 3";
  with `cli-headless-gap` resolved this pass, the rank was **2**. The 2026-11-04 log entry below
  records the next re-rank to **1** after the contract finding resolved.
- 2026-11-03 — **count correction**: the prior audit's 68/131 and `migration_upgrade_path.md`'s 72/135
  are not reproducible from `project_contract.yml`; the measured HEAD count is **72 steps / 124
  nested adoption entries**. The step trend is unchanged; the docs should correct the nested count or
  name the counting method.
- 2026-11-03 — earlier resolved IDs (`generated-file-ownership-unmodeled`,
  `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`,
  `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and
  the rest of the prior report's log) remain resolved; no regression observed in the delta. The prior
  report's full log is in git history (`git show 1edc5293:docs/others/arch-audit.md`).
- 2026-11-03 — reconciliation counts: prior open findings **3**; resolved this pass **1**
  (`cli-headless-gap`); still-open **2**; regressed **0**; new findings **0**; accepted **1** carried;
  watchlist **15 carried + 2 new**; red flags **0**.

### Current independent pass — 2026-11-04, e885a107 plus fingerprinted inputs

- 2026-11-04 — `media-ownership-unmodeled`: **still-open**. Fresh review independently confirms restored-away purge authority. SA338 owner keys/executors and SA339 inventory remove the live-purge gaps; history outside the restored DB and mandatory restore reconciliation remain absent. Original ID retained; unscheduled generic row-orphan deletion is scoped to the removal watch.
- 2026-11-04 — `media-ownership-unmodeled`: **partially advanced** (SA339 b groundwork). The b1 store and b2 purge writer are implemented: a provisional record under `.quickscale/backups/purge-records/` is written inside the top-level purge transaction and marked committed at the commit boundary, survives a pre-purge database restore, and refuses a failed write, caller-owned outer transaction or disabled autocommit. Restore still neither reads nor replays the record, so the finding stays open for (c1)/(c2); the slice checkboxes remain open pending the re-plan's prerequisites and contract review.
- 2026-11-04 — `apply-resume-unbound-intent`: **new open**. Changed desired intent reuses an old ordinal prefix; cold-verified across all 16 steps. Existing mutable-option drift can be repaired by another apply; no permanent-hidden-drift claim.
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved remains verified** (`02b80146`, `c9a564d1`, `0a679d2b`, `d24481a2`, `e885a107`). Read current checks and acceptance tests; no test executed. Mechanism removed rather than moved: pin-proven and content-proven steps record independently, failing manual checks cannot become adoption, and deterministic region repair preserves outside edits.
- 2026-11-04 — `cli-headless-gap`: **resolved remains verified** (SA335, `d126962f`). Shared option/helper and guarded four-command flow remain; hand-list limitation retains its separate watch ID.
- 2026-11-04 — `production-local-media-flag`: **accepted remains carried**. Prior operator testimony retained; source containment verified; no revocation event evidenced, but live first-upload/second-project trigger unverified. Former roadmap acceptance quotation is absent; no replacement decision invented.
- 2026-11-04 — `core-holds-module-vocabulary`: **carried** (trigger not fired: twelve modules and no new module-named apply step; flat six-provider social exception remains).
- 2026-11-04 — `manifest-dsl-vocabulary-growth`: **carried** (single-module keyword trigger not fired; generic adoption vocabulary did grow and serves multiple modules).
- 2026-11-04 — `session-advisory-lock-pooling`: **carried** (source has no transaction-mode pooler; actual pooler/affinity trigger unverified; ordinary session pooling alone does not fire it).
- 2026-11-04 — `modules-english-only`: **carried** (Spanish module-page trigger not fired; portal deferred and explicit English-only policy unchanged).
- 2026-11-04 — `two-filesystem-lock-implementations`: **carried** (third-implementation trigger not fired; exactly two source implementations verified).
- 2026-11-04 — `ci-provisioning-hand-pins`: **carried** (thirteenth-module trigger not fired; helper count pin remains twelve).
- 2026-11-04 — `trigger-inputs-legacy-name`: **carried** (gate-skip trigger not fired; only E2E allowlist/schema/projection consumers found).
- 2026-11-04 — `subscription-status-single-writer`: **carried** (second provider/source writer trigger not fired; external direct writers unverified).
- 2026-11-04 — `release-gate-version-blind`: **carried** (version mismatch trigger not fired at 0.90.0; TestPyPI-only failure trigger unverified; Codecov allowance is not TestPyPI).
- 2026-11-04 — `node-pin-duplication`: **carried** (incomplete-bump trigger not fired; six template/document stations agree).
- 2026-11-04 — `tenant-removal-coverage`: **carried** (request/obligation trigger unverified; five obligation owners and current avatar callback limit recorded).
- 2026-11-04 — `admin-tenant-authority`: **carried** (live trigger unverified; narrowed to delegated staff with relevant admin permissions, not every staff account).
- 2026-11-04 — `seam-unversioned`: **carried** (no skew incident supplied; live trigger unverified).
- 2026-11-04 — `generator-autoescape-off`: **carried** (unvalidated HTML-input trigger not fired on inspected paths; validated slug supplies checked HTML context).
- 2026-11-04 — `restore-lock-local-host`: **carried** (cross-host/second-instance trigger unverified; source lock remains container-local).
- 2026-11-04 — `cli-prompt-guard-hand-list`: **carried** (new-unlisted-prompt trigger not fired in delta; fifteen files hand-listed and operator exceptions remain).
- 2026-11-04 — `postgres-image-pin-duplication`: **carried** (drift/incomplete-bump trigger not fired; current stations agree on PostgreSQL 18.6).
- 2026-11-04 — `generated-file-ownership-unmodeled`: **resolved remains verified** (SA320 module-owned project blocks/managed outputs, generic admin hook and derived region contract still present; fixing history retained in earlier reports).
- 2026-11-04 — `generated-deploy-topology-unmodeled`: **resolved remains verified** (SA321 predeploy schema work, DB readiness and serving media guard preserved; fixing history retained in earlier reports).
- 2026-11-04 — `backup-restore-incoherent`: **resolved remains verified** (SA322 captured bytes/checksums, version/migration compatibility and same-host restore exclusion preserved; deletion-history continuity is the separately retained media root; fixing history retained in earlier reports).
- 2026-11-04 — `apply-state-dual-owner`: **resolved remains verified** (SA317 state.yml remains sole applied-state owner; new intent finding does not justify duplicating it; fixing history retained in earlier reports).
- 2026-11-04 — `module-upgrade-no-reconciler`: **resolved remains verified** (SA319 recorded exact target set and resumable single finalization preserved; fixing history retained in earlier reports).
- 2026-11-04 — `vendored-module-edits-undetected`: **resolved remains verified** (SA305 recorded-tree comparison, unverifiable-provenance refusal and explicit override preserved; fixing history retained in earlier reports).
- 2026-11-04 — `tenant-admin-default-org`: **resolved remains verified** (operator-only System/sole-org fallback and unresolved non-operator refusal remain; delegated-authority premise kept on watchlist; fixing history retained in earlier reports).
- 2026-11-04 — prior red flags: **none to reconcile; none identified now**. No supplied credential-scan or runtime evidence was invented.
- 2026-11-04 — previous questions: no new operator answers supplied; deployment assertions from prior prose remain dated testimony. Restore-aware deletion remains optional in current roadmap until real upload/erasure; no new schedule or external obligation inferred.
- 2026-11-04 — evidence corrections: actual YAML counts are 68/131 at `1edc5293`, 72/135 at `9b337c33` and HEAD; 124 was quote-sensitive undercount. Old assertions of no second reader are withdrawn: author counts cannot show review. Prior header was stale relative to retrospectively edited closeout prose. Current header/index/fingerprints identify this pass.
- 2026-11-04 — reconciliation counts against previous live state: **1 still-open / 0 newly resolved / 0 regressed / 1 new**; previously resolved contract/CLI and seven named historical mechanisms reverified; **1 accepted carried / 17 watchlist carried / 0 retired / 0 red flags**. Ranked total: 2.
- 2026-11-06 — `apply-resume-unbound-intent`: **resolved** (SA347 b). `quickscale apply` binds the canonical desired/execution digest to a fresh recovery ledger before step 1 and refuses a changed, legacy, or newer-format intent before embedding, provenance repair, skipping, or finalization; `--discard-recovery` is the explicit reviewed fresh-plan path and rolls back no local or remote effect. The enforcement row, summary and index are updated from source and the new gate/recovery tests, not an independent re-audit. Ranked total: **1**.
- 2026-11-06 — `cli-prompt-guard-hand-list`: **advanced** (SA359). The prompt scan walks every shipped CLI source and its reachable imports from the four automated command roots, and a synthetic new-import case proves a direct prompt is rejected without a file-list edit; the enforcement-row, index and watchlist prose are updated from source and tests, not an independent re-audit. Raw operator push/deploy prompts remain outside the automated roots; trigger not fired. Ranked total: **1**.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b1). The module-neutral
  purge-authority port and append-only intent journal land with isolated fixtures for pending,
  terminal, retry, idempotent repeated writes, corrupt/unavailable storage, and legacy v1
  read-through. The orgs purge writer still writes the existing v1 record until b2, and restore
  still neither reads nor replays either history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b2). The orgs purge
  writer records an approved intent in the append-only purge-authority journal before any
  destructive row delete and appends its terminal outcome at the commit boundary; a failed intent
  write refuses the purge before deletion, a crash leaves pending intent evidence, and a failed
  terminal mark may leave the intent pending or visible but not durably confirmed; the tombstone
  retry records and completes a new intent and retries the outstanding effects. The legacy v1
  records stay readable and are no longer written. Restore still neither reads nor replays either
  history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 c1). The DR restore
  preflight reads the purge-authority journal, both legacy readers, the installed apps'
  `DELETE_FILE` obligations and live purge tombstones before a destructive restore or media sync.
  It refuses an unreadable or missing authority, a pending or provisional intent, a live purge with
  no independent record, or a recovery point at or before a completed purge, and reports a
  dry-run plan scoped to each affected organization's `org/<uuid-hex>/` prefix with every other
  organization excluded; no replay or deletion executor runs. A media sync also requires a durable
  file-effects completion before the recovery point, so a terminal alone does not clear a
  capture made before a failed delete's retry. The first capture creates the store only when no
  recovery point is retained, so a lost store stays a refusal. Replay acceptance (c2) remains, so
  the finding stays open.
- 2026-11-07 — `media-ownership-unmodeled`: **partially advanced** (SA339 c2). An isolated,
  disposable-fixture backup → purge → guarded restore/media-sync scenario proves a pre-purge
  recovery point refuses before any destructive step while a post-purge capture passes; the
  installed apps' module-owned idempotent `DELETE_FILE` executors run through the purge-authority
  port in test fixtures only. A newly installed app's obligation joins discovery without a
  hand-list; a crash mid-replay leaves the intent pending and a later terminal reconciles it;
  unavailable history refuses; unrelated organizations' rows and media survive. Production replay
  and cutover remain disabled, so the finding stays open.
- 2026-11-06 — `two-filesystem-lock-implementations`: **trigger fired** (SA339 b2). The
  purge-authority journal adds a third first-party filesystem lock owner for one organization's
  append publication. Disposition: retain three purpose-specific locks (state mutations,
  backup/restore exclusion, journal publication); a fourth implementation or a shared-abstraction
  need reopens consolidation. The 2026-11-04 entry remains historical.
- 2026-11-11 — v0.90 release reconciliation: no ranked, accepted or watchlist item changes
  status. `media-ownership-unmodeled` remains open with production replay disabled under the SA339
  activation watch; `production-local-media-flag` remains accepted; the three-lock watch retains
  its recorded disposition. The release's env-var rename is reflected in the
  `backups-restore-gate-env-coupling` rejection, now naming `QS_BACKUPS_ALLOW_RESTORE`; resolved
  mechanisms were not re-audited and no new finding is asserted.
