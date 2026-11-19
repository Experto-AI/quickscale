Audited: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c (v90) · 2026-11-19 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

Snapshot basis: `48fced77` with a clean tree. No uncommitted or untracked inputs were read. The deliverable is excluded from the evidence. **Mode:** independent full pass from scratch. The invoker asked for a full review rather than a continuation, so this pass built its findings without reading the prior deliverable. Only then was the prior deliverable (`f7b918cc`) read: its open findings were re-verified and merged, its watch items were re-evaluated, and their IDs were kept wherever a finding maps onto them.

## Orientation summary

QuickScale is a Python/Django **code generator and CLI** (`quickscale_cli`, `quickscale_core`) that emits standalone Django SaaS projects. Behind it sit a **runtime library** (`quickscale_core.runtime`, the `quickscale_ui` kit) and **twelve first-party Django modules** (`quickscale_modules/*`). The modules are embedded into generated projects through git subtree, from immutable `splits/<module>-module/<version>` tags, and released in lockstep with core.

There are three deployment realities:
- **(A)** the maintainer toolchain and release pipeline;
- **(B)** the generator CLI on a developer machine, which writes `quickscale.yml` and `.quickscale/` state into the project;
- **(C)** generated projects in production: one Railway service plus PostgreSQL, with RLS multi-tenancy (orgs), a restricted runtime role plus a superuser role, and R2/S3 media.

**Persistence.**
- For (B): YAML state files.
- For (C): PostgreSQL. This includes dump-excluded restore-control tables, plus object storage and backup artifacts.

**Configuration axes.**
- 12 modules (any subset can be enabled);
- orgs mode (solo or SaaS);
- local or production settings;
- R2/S3 or local media;
- the restore enable flag.

**Data held:** credentials, personal data (users, form submissions, webhook payloads, notification messages) and billing data. No erasure or residency obligation is recorded; the DR policy chooses recoverability.

**Team and history.**
- One human author, plus AI-session-driven delivery. A track board schedules cold-context sessions (roadmap "Execution model").
- 6,365 commits since 2025-03-19. After filtering, 2,693 non-merge commits in the last 12 months are real and 1,560 (36.7%) are synthetic subtree splits. 89% of the real commits fall in the last 6 months.

**Growth direction (roadmap).**
- Wave E (SA473–SA475) on restore and purge.
- Re-audit SA476/SA477.
- SA448, a quality pass.
- **Migrating the two downstream sites** (SA395 experto-ai-web, SA396 bap-web).
- The v0.90 release (SA397).
- Then the MIG migration re-freeze under `qs_` labels and naming slices N2–N13.
- The extension model (`QS_<MODULE>_EXTENSION`), which only notifications uses so far.

**Stated vs actual.**
- `decisions.md` says VIEW-AS is "the sole path for operator" cross-tenant access (`decisions.md:177`). Three more write-capable paths exist (Finding 5).
- `_state.py:78` says apply "does not rewrite" `config.yml`. Embed writes it during apply (watchlist `module-tracking-relayed-through-legacy-config`).

**Scope:** the whole repository. The focus is (C) for trust and recovery, and (B)→(C) for the upgrade path.

### Declared architecture (from `decisions.md`, `module_architecture.md`, `module_conventions.md`)

1. `decisions.md` wins every conflict, and each topic has one owning document.
2. Modules → core only through the `quickscale_core.runtime` facade. Core never imports modules (rule 37, with listed exceptions).
3. Modules are layered downward, and orgs is used through its declared public surface.
4. Each module owns its namespace under one prefix rule (`quickscale_<module>_*`, `QS_<MODULE>_*`).
5. Fail-hard: misconfiguration raises `ImproperlyConfigured`.
6. Module migration history is frozen: changes append migrations, and MIG re-freezes once.
7. Generated files have declared ownership (managed, user-owned, or kit). Upgrades go through `quickscale apply` and the project contract.
8. VIEW-AS is the sole operator cross-tenant path. No tenant user has `is_staff` (`organizations.md:652`).
9. Backups are immutable. A restore re-applies the purge history, and a database loss is accepted through a typed acknowledgement.

### Quality scenarios

| # | Stimulus · conditions | Boundary | Required response · measure | Source | Competing quality |
|---|---|---|---|---|---|
| Q1 | An operator restores production from a backup (SA395/SA396 site moves, or after an incident) while the app keeps serving | (C) DB + media + purge history | No purge or erasure comes back; the restore completes or blocks deploy. Measure: 0 resurrected subjects; RTO **unknown** | roadmap "Recovery authority", DR policy | recoverability vs. erasure |
| Q2 | A generated project from vintage N is upgraded to core N+1 | (B)→(C) user-owned files | Every load-bearing change reaches the project. Measure: manual steps per release, files a user must hand-merge (target **unknown**) | `plan-apply-system.md`, roadmap SA395/SA396 | user ownership vs. upgradability |
| Q3 | A staff or support account, or a new slug route, touches tenant data | (C) orgs/RLS | No cross-tenant read or write without an audited operator decision. Measure: 0 unaudited write paths | `organizations.md`, `decisions.md` §VIEW-AS | operator convenience vs. isolation |

### Boundary map (critical path and its failure branch)

| From → to | Edge | Invariant owner | Assumption |
|---|---|---|---|
| `quickscale apply` → project files | build/config | core generator + `project_contract.yml` (manual steps) | the user adopts the manual steps by hand |
| request → `TenantMiddleware` → `org_scope` → RLS | authority | orgs (`current_org.py`, `_tenancy_rls.py`) | the runtime role lacks BYPASSRLS |
| Django admin → `TenantModelAdmin._org_db_context` | authority | orgs `admin.py` | staff = superuser (prose only) |
| boot `start.sh` → superuser `DATABASE_URL` → role sync | credential | template | superuser credential present in the serving env |
| admin restore → `on_commit` → `Popen manage.py` → dr_engine → `pg_restore` | call + shared DB | backups → core dr_engine → orgs hooks | the child outlives the request but not the container |
| dr_engine ↔ orgs purge history | 10-hook port | split across core and orgs | single registrant |
| `on_commit` → notification provider | external effect | notifications | in-process, no outbox |

### Measurements (filter: no merges, synthetic-split commits removed by tree shape, ≤30 files per commit, lockfiles/CHANGELOG/docs/*.md/tests/bin excluded; 12 months)

- **Churn × size top 5:** `project_contract.yml` 107×1,794 · `Makefile` 98×1,713 · `ci.yml` 49×989 · `gate_registry.json` 39×1,096 · `check_ci_locally.sh` 38×986. Four of the five are process or contract files. Product leaders: `apply_command.py` 79×409, `orgs/current_org.py` 30×867, `backups/services.py` 33×771, `dr_engine/_restore.py` 17×1,224.
- **Co-change (≥5 shared, degree ≥0.5):**
  - core `data` ↔ generator templates 74 (0.55)
  - Makefile ↔ scripts 61 (0.62)
  - workflows ↔ scripts 51 (0.61)
  - cli commands ↔ cli schema 0.90
  - cli commands ↔ core schema 0.88
  - cli commands ↔ core apply 0.77
  - blog ↔ listings 29 (0.67)

  18 modules co-change with ≥6 others; scripts with 24.
- **Fan-in (first-party, non-test):** `core.runtime` 96 importers (88 from modules) · `schema` 56 · `manifest` 51 · `contracts` 50. High churn with low fan-in: core `data` (135 commits, 11 importers), `dr_engine` (48, 6).
- **Fix density** (baseline 0.17): analytics 0.28 · scripts 0.25 · storage 0.24 · core generator 0.24 · cli commands 0.22. The fix regex under-counts `dr_engine`/purge, whose churn is protocol replacement.
- **Process vs product:** 62.3% of real commits touch no product source over 12 months, and 65.0% over the last 6 months. 591 of the last 6 months' process-only commits are roadmap commits.
- **Size growth (12 mo → 6 mo → HEAD):**
  - core src without templates: 754 → 1,743 → 46,370
  - `scripts/`: 1,703 → 5,128 → 115,502 (274 files; 58.8k of it tests), about **2×** all of core src
  - Makefile: none → 658 → 1,713
  - `ci.yml`: 131 → 218 → 989
  - `project_contract.yml`: none → none → 1,794
- **Ownership:** one author for every hotspot. AI sessions are the "second reader", which makes executable rules the only rules that scale (§5.XV).
- **Reverts:** 3 genuine reverts in 12 months. SA153 prerender/hydration was reverted and then removed: a capability written off.

### Commit delta since the prior pass (`f7b918cc..48fced77`, 5 commits)

- **Closeout:** `d697d8c5` SA479, "finalize restore on the verified lease session". It touches `_lock.py`, `_restore.py`, `purge_authority.py`, `_purge_authority_registration.py`, the new `orgs/_restore_lease.py` (196 lines) and `orgs/apps.py`, plus 11 lines in `project_contract.yml`. Its fix-regression audit is under Finding 1.
- **Housekeeping:** `9edef603`, `a6270202`, `6671ffb2`, `48fced77` (roadmap and audit docs).
- **Unlabeled-behavioral:** none.

### Coverage and residual risk

**Read in full (main agent and workers):**
- orgs `current_org.py`, `_current_org_priming.py`, `_tenancy_rls.py`, `middleware.py`, `managers.py`, `runtime_database.py`
- core `purge_authority.py` (runtime), `_purge_replay.py`, `purge_records.py`
- backups `_restore_gate.py`
- `generator.py`, `apply/executor.py`, `apply_command.py`
- `plan-apply-system.md`, `generated_file_ownership.md`

**Sampled:**
- `project_contract.yml` (census over all 141 steps)
- `dr_engine/*`
- backups `services.py`, `models.py`
- orgs `admin.py`, `checks.py`, `tenancy.py`, `_purge_support.py`, `_purge_history.py`
- notifications, billing, forms, social, blog, crm views and services
- settings and launcher templates
- governance scripts: `gate_registry.json`, `sync_ci_gate_jobs.py`, `module_conventions/*`, `test_gate_parity.py` head
- `ci.yml`, Makefile

**Skipped:**
- the `website_migration` devtool internals (sized only)
- the `dr_engine` report, sidecar, metadata, remote and prune internals
- notifications channel internals
- the frontend kit and a11y (not re-examined; their inputs are untouched since `fbe6bda9`, so the prior pass's units are carried)

**Lens activation:**
- **Active:** I, II, III, IV, V, VII, IX, X, XI, XII, XIII, XV, XVI, XVIII, XIX, XX, XXI. Findings came from I, II, IV, V, X, XI, XII, XV, XVI, XVIII, XIX and XXI.
- **Inert:** XVII (no metered per-unit cost driver in the repo; Railway spend is out of view).
- **Unassessed:** XIV (no volume target exists; nothing was measured) and VI (sampled only: logging redaction was carried from the prior pass, and tracing was not examined).
- **Sampled:** VIII (architecture of the test commons only).
- **Archetypes:** code generator, CLI, library, multi-tenant, plugin host (modules).

**Out-of-repo, unverified:**
- Railway service settings: whether `DATABASE_URL` is withheld from the web service, and the restart policy.
- Who is granted `is_staff` in each production project.
- R2 bucket policy.
- The two downstream sites' own code.

**Runtime confirmation needed:**
- Restore duration vs. the 30-minute stale threshold.
- Railway's kill semantics for `Popen` children on redeploy.
- Whether a lease session can drop mid-purge under the platform's idle timeouts.

**Open leads:** none. All 34 worker cards were confirmed, merged, parked or killed (see the sections below).

## Enforcement census

| Invariant | Where enforced | Kind | Closed/open | Trend |
|---|---|---|---|---|
| Module → core only through the runtime facade | `check_module_core_imports.py`, import-linter CI job | gated | closed-world (imports); **blind to `import_module` strings** | 0 violations; facade `__all__` 95 → 148 in ~11 weeks |
| Core does not name modules (rule 37) | `RULE_37_ALLOWED_STRING_SITES` + exception tables | gated with an exception list | open (list) | **31 → 46 entries since 2026-10-15** (not monotonic-shrinking) |
| Tenant row isolation | PostgreSQL RLS policies + restricted runtime role + `org_scope` | structural | — | stable |
| Tenant context switch authority | public `set_current_org_id` + priming wrapper; the CI gate privatises only GUC primitives | convention | — | 3 raw callsites (blog, crm) |
| Operator cross-tenant access | VIEW-AS (audited INFO), DB `operator_access` (read-only), admin org selection, SaaS non-member superuser | **convention** (4 paths) | — | new paths since the decision was written |
| Privilege mode (superuser vs runtime role) | 8 deciders; 4 production copies of the privileged-command list + a parity test over 3 of them | gated (partial parity) | open | references 0 → 234 in 12 months |
| CSRF on state-changing entries | Django middleware + `csrf-exempt-gate` | structural + gated | closed | 0 exemptions |
| Stripe webhook idempotency | DB unique constraint on event id | structural | — | stable |
| Restore exclusion (one restore at a time) | PG advisory lifecycle lease; artifact CAS; replay marker | structural (lease) + 2 advisory records | — | **3 records, no shared owner** |
| Effect fencing for a stale lease holder | marker writes only (SA479); not at `pg_restore`, replay or purge commit | convention | — | improved at finalize this delta |
| Erasure survives restore | org purge: dump-excluded history + replay; **account anonymization: none** | structural for orgs / absent for accounts | — | 5 modules + forms have executors |
| Generated-project upgrade adoption | `project_contract.yml` steps + vintage gate (derived watched set) | gated (detection); adoption is **manual** (99/141) | closed (watched set) | 0 → 141 steps in 8 weeks |
| Emitted-file ownership | contract step class, website-migration taxonomy, managed-hash set, sa90 golden fixture | gated ×4, not derived from one another | — | 11 of 12 sampled template commits edited 2–3 stations |
| Gate inventory → CI jobs | `gate_registry.json` → `sync_ci_gate_jobs.py` generates stations | structural (derived) | closed | sound |
| Shared-name prefix | conventions rule (one prefix rule); accepts both `quickscale_<m>` and `qs_<m>` | gated | open (dual spelling) | rename unscheduled |
| Async external effects survive a process loss | none: `on_commit` in the request process | convention | — | 10 `on_commit` callsites; 3 `Popen` sites |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `recovery-lifecycle-protocol-unowned` | The destroy/restore lifecycle has no owning seam; each safety concern adds a hook, a record and a lock | now | High | L | two-way door |
| 2 | `upgrade-path-manual-ledger` | Generated projects upgrade through an append-only ledger of manual adoption steps over user-owned files | now | High | L | one-way door |
| 3 | `parity-gates-instead-of-single-source` | Copies are held honest by parity gates instead of being derived from one source | now | High | M | two-way door |
| 4 | `privilege-mode-multi-decider` | Database privilege mode is decided in 8 places, and the serving container holds the superuser credential | 6–18 months | High | M | two-way door |
| 5 | `operator-authority-multi-path` | Cross-tenant operator authority has 4 entry paths with different powers and audit | 6–18 months | Medium | M | two-way door |
| 6 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |
| 7 | `async-work-has-no-owner` | Long-running and external-effect work runs inside the web request process with no durable owner | now | Medium | M | two-way door |

Problem statements:
1. Org purge, account erasure, restore and capture each define their own records, locks and liveness. The protocol between them is co-owned by core `dr_engine` and orgs through a 10-hook port. Its store was replaced three times in two weeks, and it covers org purges but not account erasure.
2. Load-bearing behavior is emitted into user-owned frozen files and then changed by appending manual "compare and adopt" steps. Each template change mints a permanent step, and the two real sites upgrade through a second, regenerate-and-port tool.
3. The repository's dominant remediation pattern keeps duplicate declarations and adds a parity test or gate over them. `scripts/` is now twice the size of core, and 62% of commits touch no product code.
4. Superuser vs restricted-role selection is re-derived by settings, two templates, a boot guard, the DR engine, the CLI and devtools, with "none is a SSOT" written in the code. The serving container connects as superuser on every boot.
5. VIEW-AS is declared the sole operator path. The Django admin's client-supplied org selection, the SaaS superuser non-member path and the DB `operator_access` mode also grant cross-tenant scope, and their audit ranges from INFO to nothing.
6. Three tenant-to-tenant M2M through tables have no organization column, RLS or same-org constraint. They are detected, not protected (carried from the prior pass).
7. Restore, capture and prune run as unparented `Popen` children of a web worker, and notification sends happen in `on_commit` with no outbox. Work lifetime is tied to the web container, and nothing owns retry or completion.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c
snapshot_basis: "48fced7766ed8ad6ce94a8b7bf066c88efdd216c (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: generator-upgrade-build, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: trust-tenancy-security, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: state-recovery-lifecycle, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: structure-config-governance, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: measurements, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: 48fced7766ed8ad6ce94a8b7bf066c88efdd216c}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "carried; quickscale_ui untouched since basis"}
    - {id: frontend-interaction-a11y, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "carried; quickscale_ui untouched since basis"}
items:
  - {id: recovery-lifecycle-protocol-unowned, status: open, rank: 1, title: "The destroy/restore lifecycle has no owning seam", lenses: [I, IV, X, XVI, XVIII], horizon: now, confidence: High, size: L, reversibility: two-way door, depends_on: [], amplifies: [async-work-has-no-owner], anchors: [quickscale_core/src/quickscale_core/purge_authority.py, quickscale_core/src/quickscale_core/dr_engine/_restore.py, quickscale_core/src/quickscale_core/dr_engine/_lock.py, quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py, quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_support.py, quickscale_modules/backups/src/quickscale_modules_backups/services.py], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: upgrade-path-manual-ledger, status: open, rank: 2, title: "Generated projects upgrade through an append-only manual adoption ledger", lenses: [V, XIX, XII], horizon: now, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [parity-gates-instead-of-single-source], anchors: [quickscale_core/src/quickscale_core/data/project_contract.yml, quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2, quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2, quickscale_devtools/src], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: parity-gates-instead-of-single-source, status: open, rank: 3, title: "Copies held honest by parity gates instead of derived", lenses: [XV, XX, XII], horizon: now, confidence: High, size: M, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [scripts/test_gate_parity.py, scripts/gate_registry.json, quickscale_core/tests/test_privileged_command_contract.py, quickscale_core/src/quickscale_core/_dr_remote_storage.py, Makefile], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: privilege-mode-multi-decider, status: open, rank: 4, title: "Database privilege mode has 8 deciders; superuser in serving env", lenses: [II, XI, XII], horizon: 6-18 months, confidence: High, size: M, reversibility: two-way door, depends_on: [], amplifies: [operator-authority-multi-path], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/checks.py, quickscale_core/src/quickscale_core/runtime/settings.py, quickscale_core/src/quickscale_core/generator/templates/start.sh.j2, quickscale_core/src/quickscale_core/dr_engine/_connection.py], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: operator-authority-multi-path, status: open, rank: 5, title: "Cross-tenant operator authority has 4 entry paths", lenses: [II, XVIII], horizon: 6-18 months, confidence: Medium, size: M, reversibility: two-way door, depends_on: [], amplifies: [tenant-m2m-through-unprotected], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/admin.py, quickscale_modules/orgs/src/quickscale_modules_orgs/permissions.py, quickscale_modules/orgs/src/quickscale_modules_orgs/middleware.py, quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py], first_seen: 2026-11-04, last_verified: 2026-11-19}
  - {id: tenant-m2m-through-unprotected, status: open, rank: 6, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-19}
  - {id: async-work-has-no-owner, status: open, rank: 7, title: "Long-running and external-effect work has no durable owner", lenses: [XXI, IV, XVI], horizon: now, confidence: Medium, size: M, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/backups/src/quickscale_modules_backups/services.py, quickscale_modules/notifications/src/quickscale_modules_notifications/services.py], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: purge-history-shares-database-fate, status: accepted, title: "Purge records after the recovery point are lost with the database (DR policy)", last_verified: 2026-11-19}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-19}
  - {id: core-holds-module-vocabulary, status: watchlist, last_verified: 2026-11-19}
  - {id: module-tracking-relayed-through-legacy-config, status: watchlist, last_verified: 2026-11-19}
  - {id: apply-step-ids-persisted-positional, status: watchlist, last_verified: 2026-11-19}
  - {id: core-import-cycle-carriers, status: watchlist, last_verified: 2026-11-19}
  - {id: runtime-facade-surface-growth, status: watchlist, last_verified: 2026-11-19}
  - {id: backup-policy-restated, status: watchlist, last_verified: 2026-11-19}
  - {id: transport-store-retention-unowned, status: watchlist, last_verified: 2026-11-19}
  - {id: namespace-dual-spelling, status: watchlist, last_verified: 2026-11-19}
  - {id: env-replacement-parsed-from-prose, status: watchlist, last_verified: 2026-11-19}
  - {id: e2e-wheel-input-hand-list, status: watchlist, last_verified: 2026-11-19}
  - {id: history-table-sentinel-row, status: watchlist, last_verified: 2026-11-19}
  - {id: roster-guard-station-list-open, status: watchlist, last_verified: 2026-11-19}
  - {id: kit-bandit-suppressions-unbounded, status: watchlist, last_verified: 2026-11-19}
  - {id: kit-controls-no-describedby, status: watchlist, last_verified: 2026-11-19}
  - {id: kit-a11y-tests-not-in-ci, status: watchlist, last_verified: 2026-11-19}
  - {id: htmx-swap-live-focus-unowned, status: watchlist, last_verified: 2026-11-19}
  - {id: shell-slot-set-open, status: watchlist, last_verified: 2026-11-19}
  - {id: prose-only-marker-sticky, status: watchlist, last_verified: 2026-11-19}
  - {id: redaction-policy-three-copies, status: watchlist, last_verified: 2026-11-19}
  - {id: package-proof-reads-core-pin-only, status: watchlist, last_verified: 2026-11-19}
  - {id: managed-output-set-hand-enumerated, status: watchlist, last_verified: 2026-11-19}
  - {id: extension-mechanism-plurality, status: watchlist, last_verified: 2026-11-19}
  - {id: migration-release-unlisted-label-state, status: watchlist, last_verified: 2026-11-19}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist, last_verified: 2026-11-19}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-19}
  - {id: modules-english-only, status: watchlist, last_verified: 2026-11-19}
  - {id: ci-provisioning-hand-pins, status: watchlist, last_verified: 2026-11-19}
  - {id: trigger-inputs-legacy-name, status: watchlist, last_verified: 2026-11-19}
  - {id: subscription-status-single-writer, status: watchlist, last_verified: 2026-11-19}
  - {id: release-gate-version-blind, status: watchlist, last_verified: 2026-11-19}
  - {id: node-pin-duplication, status: watchlist, last_verified: 2026-11-19}
  - {id: tenant-removal-coverage, status: watchlist, last_verified: 2026-11-19}
  - {id: generator-autoescape-off, status: watchlist, last_verified: 2026-11-19}
  - {id: cli-prompt-guard-hand-list, status: watchlist, last_verified: 2026-11-19}
  - {id: postgres-image-pin-duplication, status: watchlist, last_verified: 2026-11-19}
  - {id: extension-setting-environment, status: watchlist, last_verified: 2026-11-19}
  - {id: package-step-pin-not-self-satisfying, status: watchlist, last_verified: 2026-11-19}
  - {id: test-settings-default-copies, status: watchlist, last_verified: 2026-11-19}
  - {id: public-page-contract-unenforced, status: watchlist, last_verified: 2026-11-19}
  - {id: restore-outcome-not-durable, status: watchlist, last_verified: 2026-11-19}
  - {id: recovery-point-cross-store, status: watchlist, last_verified: 2026-11-19}
  - {id: media-row-lifecycle-unowned, status: watchlist, last_verified: 2026-11-19}
  - {id: tenant-fk-equality-advisory, status: watchlist, last_verified: 2026-11-19}
  - {id: session-org-get-mutation, status: watchlist, last_verified: 2026-11-19}
  - {id: social-theme-template-coupling, status: watchlist, last_verified: 2026-11-19}
  - {id: kit-form-markup-two-sources, status: watchlist, last_verified: 2026-11-19}
  - {id: csp-module-templates-unguarded, status: watchlist, last_verified: 2026-11-19}
  - {id: never-public-prefix-table-drift, status: watchlist, last_verified: 2026-11-19}
  - {id: island-tri-contract-unlinked, status: watchlist, last_verified: 2026-11-19}
  - {id: island-consumer-path-hand-synced, status: watchlist, last_verified: 2026-11-19}
  - {id: dynamic-outputs-escape-vintage-watch, status: watchlist, last_verified: 2026-11-19}
  - {id: ui-contract-not-kit-surface-bound, status: watchlist, last_verified: 2026-11-19}
```

## Ranked findings

### Finding 1: The destroy/restore lifecycle has no owning seam; each safety concern adds a hook, a record and a lock

- **ID:** `recovery-lifecycle-protocol-unowned` · **Status:** open, **new**. It supersedes `preserved-table-migration-state-hand-coded` (prior Finding 2), `purge-port-hook-surface-growth` (its "ninth hook" trigger fired in SA479), `restore-attempt-outcome-untyped` and `two-filesystem-lock-implementations`.
- **Rank rationale:** High × High = **9**, Steep.
  - **Blast radius:** it decides whether purged or erased subjects come back, and whether deploy wedges.
  - **Likelihood:** SA395/SA396 restore production data now, and Wave E keeps editing this seam.
  - **Compounding:** the restore/purge core grew from 8,930 to 14,975 lines between 11-05 and 11-19, and orgs' restore/purge code grew from 1,710 to 3,965 lines in 3 days. The port went from 8 to 10 hooks in this delta.
- **Horizon & trigger:** **now**. It is forced under pressure by the first restore performed for a site migration, or by a second purge consumer (SA457) or the first account-erasure request.
- **Confidence:** High. Every mechanism was read and the hooks, writers and locks were censused. The falsification search is below.
- **Context dependence:** wrong-for-now, in reality (C). It becomes urgent with the first erasure obligation or the first non-orgs purge consumer.
- **Problem:** "data destroyed" and "data restored" are not one owned state machine. Every concern adds its own record, its own lock or liveness rule, and a hook across the core↔orgs boundary:
  - org purge history;
  - restore attempt evidence;
  - replay marker;
  - commit probe;
  - artifact `RESTORING` status;
  - capture lock;
  - account anonymization.

**Evidence (all newly established this pass and re-verified at HEAD):**
- **Port:**
  - `quickscale_core/src/quickscale_core/purge_authority.py:125-139`. `PurgeHistoryTable` has 10 hook fields (`read`, `reapply`, `prepare_restore`, `mark/clear_replay_pending`, `begin/finish/complete_restore_attempt`, `clear_on_lease`, `mark_on_lease`); it had 8 at `f7b918cc`.
  - The only registrant is `orgs/apps.py:366-383` (3 registration calls).
  - Core keeps a lease path and a legacy path for each marker hook: `dr_engine/_restore.py:798-800`, `# The non-PostgreSQL unit harness uses the legacy lease.`
- **Stores:**
  - The file journal was introduced on 11-06 (SA339) and the DB history on 11-17 (SA436); the journal was retired on 11-18 (SA444b).
  - About 1,800 lines of the retired journal (`_purge_authority_journal.py` 677, `_purge_authority_events.py` 450, `purge_records.py` 545, …) and its write API are still exported from the runtime facade (`runtime/purge_records.py:11-22`).
  - A fourth store, "Independent per-purge record", is already queued (roadmap "Deferred and monitored").
- **Two "restore in flight" records, never reconciled:**
  - `BackupArtifact.status=RESTORING`: claimed by CAS (`backups/services.py:289-318`), declared stale by a 30-minute wall clock (`services.py:705-708`), and stored in the database being replaced.
  - The orgs replay marker, attempt row and probe, which are dump-excluded.
  - The status field has **29 writers in 9 files** and no DB constraint (`backups/models.py:91-97`).
- **Locks:** 7 lock mechanisms with 4 staleness models (PID, mtime, PG session, wall clock). The capture lock is a local file (`_capture.py:513, 605`), and capture and prune do not take the lifecycle lease.
- **Fencing:**
  - SA479 verifies lease ownership only on the marker session (`dr_engine/_lock.py:283-286`).
  - `pg_restore` and `reapply_purge_history` run on other sessions.
  - The org purge takes the lease but never re-verifies it at commit (`orgs/_purge_support.py:186-230`). E006 (`orgs/checks.py:868-895`) detects the result after the fact.
- **Erasure gap:**
  - Account anonymization executors exist in auth, billing, blog, notifications and orgs, plus forms' `anonymize_submissions`. For example, `billing/_anonymization.py:59-66` rewrites `WebhookEvent.payload`.
  - None of them leaves a dump-excluded record: `git grep -i anonymi -- quickscale_core/src/quickscale_core/dr_engine quickscale_core/src/quickscale_core/purge_authority.py` returns 0. A restore to a point before an anonymization silently restores the email and name.
- **Preserved-table migration state (carried prior Finding 2, re-verified):** `_purge_history.py:66-82` hand-lists `("quickscale_orgs", "0002_…")`, `0003`, `0004`, plus a column map. MIG will rewrite every one of those labels.

**Counter-evidence:**
- **Searched for:** a core state machine or transition table for artifacts (none); a DB `CheckConstraint` on status (none); a shared lease consulted by capture/prune (none); an account-erasure registry (none); a gate forbidding imports of the retired write API (none).
- **Found and credited:**
  - pg_restore `--single-transaction` (`primitives.py:400-406`), proven by `test_killed_restore_rolls_back_the_target_database`;
  - marker clears bound to a generation token (`purge_authority.py:581-595`);
  - E005/E006 deploy-blocking checks;
  - the advisory lease, which prevents a double restore;
  - the accepted DR policy (`purge-history-shares-database-fate`).

  These make each *individual* concern safe. The finding is that every one of them needed a new station.

**Why it compounds:**
- **Growth variables:**
  - restore-safety concerns. SA452 → SA469/SA470 → SA479 each added a hook, a record and a core branch.
  - personal-data-holding modules: each new executor is a new effect that a restore reverts.
  - purge consumers.
- **Manifestations:**
  - the hook port;
  - three store generations;
  - two in-flight records;
  - 7 locks;
  - preserved-table migration lists;
  - the account erasure gap;
  - unfenced effects.
- **Built on top:** orgs `_restore_reconciliation.py` (822 lines), `_purge_history.py` (769), `reconcile_restore` and `import_journal_history` commands, the backups admin actions, and the E005/E006 checks.

**Detection signal:**
- E005/E006 firing after a deploy.
- An artifact shown as RESTORING or stale while the lease is held.
- A user reporting that their erased account reappeared.
- To instrument: log a lease-ownership check at the purge commit and at the replay, and record restore duration against the 30-minute threshold.

**Steelman:** the protocol is deliberately incremental. Each SA closes a proven hole with tests (the drills are strong), and core must not name orgs, which forces a port. With no erasure obligation and one registrant, a unifying owner would be premature abstraction. **Do not fix if** after v0.90 the restore path freezes and no new purge consumer or erasure obligation appears.

**Correct shape:** one owner of a *subject-destruction ledger* (org purge **and** account erasure) and of the restore protocol state. One lease, fenced at every destructive effect. One "restore in flight" record that lives outside the restored relations. Module participation is declared as data: which tables, which subject key and how to re-apply. Modules do not implement protocol steps.

**Do-nothing cost (12 months):**
- Every Wave-like hardening adds roughly 1 hook, 1 record and about 200–800 lines in orgs, plus a core branch.
- MIG must hand-rewrite the migration-label lists.
- The first erasure request after a restore needs a manual data fix.
- Capture and prune races remain host-local.

**Options:**
1. **Core-owned lifecycle ledger.** Core owns one dump-excluded `qs_lifecycle` schema (subjects destroyed, restore attempts and marker, keyed by subject type). Modules register `(table, subject_key, reapply)` declaratively. Effort L; incremental (orgs first, then accounts); reversible. It removes most of the compounding, and spends coupling by putting more DR schema in core.
2. **Orgs-owned protocol, made explicit.** Accept that orgs owns the protocol. Rename the port to a single `RestoreParticipant` interface, delete the legacy lease branches and the retired journal, and add an account-erasure table in auth through the same interface. Effort M. It removes the dual branches and the gap, but keeps the cross-boundary state.
3. **Accept and document.** Freeze the hook set (a gate on hook count), record "account erasure is not restore-safe" in the DR policy, and contain it with a restore warning that lists erasures since the artifact time. Revocation trigger: the first erasure obligation, or SA457.

**Recommendation:** option 2 now (it fits v0.90 scope and settles the protocol), with option 1's ledger shape adopted for accounts when the first erasure obligation lands.
- **Size:** L
- **Reversibility:** two-way door. The dump-excluded schema is additive, and the retired journal deletion is recoverable from history.
- **Guard:**
  - an architecture test that `PurgeHistoryTable` has ≤ N hooks and exactly one code path per hook;
  - a gate that every module with an `*_anonymization.py` executor registers an erasure participant;
  - every destructive effect call takes a lease token argument (type-checked).
- **Acceptance check (source-supportable):**
  - 0 `legacy lease` branches;
  - the retired journal is absent from the facade;
  - a restore drill that erases an account after capture then restores, and still finds the account anonymized;
  - **(isolated experiment)** kill the purge's lease session mid-purge and confirm the restore is refused.
- **First step:** delete the non-lease marker branches (`_restore.py:658-684`, `783-806`) by making the unit harness use the lease, and remove the retired journal write API from the runtime facade.

### Finding 2: Generated projects upgrade through an append-only ledger of manual adoption steps over user-owned files

- **ID:** `upgrade-path-manual-ledger` · **Status:** open, **new**. It supersedes the watch item `adoption-ledger-per-commit`. The prior trigger was evaluated on growth, which was 132 → 140 there and is 141 now; this independent pass judges that it passes all four gates (see Steelman). The resolved IDs `generated-contract-adoption-unverified` and `kit-runtime-in-user-owned-files` stay resolved for their mechanisms (the vintage gate and the kit shell). This finding is the adjacent one: settings-level and launcher contracts are still user-owned.
- **Rank rationale:** High × High = **9**, Steep.
  - **Blast radius:** this is the only path by which core changes reach generated projects, so it blocks evolution of the whole (B)→(C) domain.
  - **Likelihood:** SA395/SA396 migrate two real sites now, and MIG plus N2–N13 will rename labels and packages.
  - **Compounding:** 0 → 141 steps in 8 weeks (`git log --diff-filter=A`: file created 2026-09-24).
- **Horizon & trigger:** **now**. The site migrations, then MIG.
- **Confidence:** High.
- **Context dependence:** wrong-for-now. Reality (B)→(C), with a growing number of generated projects.
- **Problem:** load-bearing runtime contracts are emitted as frozen code into user-owned files, so each template change becomes a permanent manual step every project must adopt by hand. There is no code path that can deliver it.

**Evidence (new this pass, re-verified):**
- **The ledger:** `quickscale_core/src/quickscale_core/data/project_contract.yml` holds 141 `- id:` steps:
  - 99 `class: manual`
  - 21 informational
  - 18 package
  - 3 managed

  No step is ever retired. SA394 minted a step for a one-line import reorder.
- **User-owned targets:** `settings/base.py` alone is the target of 27 checks. `production.py.j2:167` reads `QS_RUNTIME_DB_URL` inside a user-owned file.
- **The env rename (probe 2):** about 53 repo files (11 templates, ~19 product/script files, 23 tests), 5 commits and 541 file-changes. `QS_ORGS_MODE` was renamed twice in 6 weeks and is now in 60 files and 4 contract steps.
- **A second upgrade path:** the downstream sites use the `website_migration` devtool (about 13k lines), a regenerate-and-port tool.
- **Ownership is declared in 3–4 taxonomies,** none derived from another (contract step class, website-migration taxonomy, managed-hash set, sa90 golden fixture). In a sample of 12 template commits, 11 co-edited 2–3 of them.
- **Frozen user files hide drift:** the dev proxy in `vite.config.ts` hard-codes module routes and is already missing 5 declared mounts (analytics, billing, forms, notifications, orgs). Rule 7 scans only `.j2` files (`module_conventions/rules_routes.py:319`).

**Counter-evidence:**
- **Searched for:** a generic retirement mechanism for steps (none); a runtime-settings facade that would make steps unnecessary (it exists — SA206 `runtime/settings.py` — and covers security settings, not the DB URL selection or the launchers); a codemod or `apply` auto-adoption for manual steps (none; `managed` covers 3 steps).
- **Found and credited:** the vintage gate derives its watched set from the emission mapping, so drift is *detected* (sound). Managed marker regions let modules extend user-owned Makefile, CI and compose files.

**Why it compounds:**
- **Growth variables:** template changes (each mints a step), and generated projects (each pays every manual step).
- The co-change of core `data` with templates (74 shared commits, degree 0.55) is this cost in action.
- **Built on top:** `check_project_contract_vintage.py`, the website_migration tool, the contract gate, and both downstream sites' adoption logs.

**Detection signal:**
- Steps per release.
- Site-migration sessions spending most of their time on manual adoption (SA395/SA396 logs).
- Proxy and route mismatches such as the vite one.

**Steelman:** "you own the generated code" is the product promise (README, START_HERE). Manual steps respect user edits, and a managed-file approach would take that ownership away. With two downstream projects, hand adoption is cheap. **Do not fix if** the project count stays at about 2 and the template churn falls after v0.90.

**Correct shape:** anything whose correctness core must be able to change later lives behind a versioned runtime call or a managed region, never in frozen user code. Each emitted file has one ownership declaration from which every gate and taxonomy is derived, and manual steps are the exception, with a retirement rule.

**Do-nothing cost (12 months):**
- At the current rate, about 400 more steps.
- MIG and N2–N13 each mint dozens of manual steps for every site.
- The second (port) path keeps diverging from `apply`.

**Options:**
1. **Move load-bearing logic to the runtime.** Settings selection, the DB role, launcher env checks and route/proxy lists become `quickscale_core.runtime` calls or managed regions. The user file keeps a one-line call, as the kit shell did for templates. Effort M–L; incremental per contract. The competing quality it spends is user ownership.
2. **One ownership manifest.** Derive the step class, the migration taxonomy, the managed-hash set and the golden fixture from one per-file declaration in the emission mapping, and add step retirement (a step older than the oldest supported vintage is folded away). Effort M. It removes the parallel taxonomies, but not the manual adoption.
3. **Accept** the manual ledger as the product's upgrade UX, contained by the vintage gate. Revocation trigger: a third generated project, or more than 20 manual steps per release.

**Recommendation:** option 1 for the four hottest contract targets (settings DB URL/role, launchers, proxy routes, env names), plus option 2's retirement rule.
- **Size:** L
- **Reversibility:** one-way door. Moving a contract into the runtime commits consumers to a runtime API. Verify with a generated-project upgrade drill from the oldest supported vintage before closing.
- **Guard:**
  - a gate that fails when a contract step is added whose target is a user-owned file and whose diff changes behavior (not prose), unless it is marked `exception: reason`;
  - an ownership-manifest test that each taxonomy is generated from it.
- **Acceptance check:**
  - the manual steps minted per release fall to 0 for env/DB/launcher changes;
  - re-running probe 2 (renaming one env var) touches ≤ 5 files and mints no manual step.
- **First step:** move runtime DB URL selection out of `production.py.j2`/`local.py.j2` into a runtime call, since that also collapses two of Finding 4's deciders.

### Finding 3: Copies are held honest by parity gates instead of being derived from one source

- **ID:** `parity-gates-instead-of-single-source` · **Status:** open, **new**. The prior `process-ledgers-hand-synced` (resolved) dealt with process ledgers; this finding concerns product declarations and the gate fleet that pins them.
- **Rank rationale:** Medium × High = **6**, Steep.
  - **Blast radius:** one feature family, the development process, but it touches every change.
  - **Likelihood:** already firing.
  - **Compounding:** `scripts/` grew from 1,703 to 115,502 lines in 12 months, and `ci.yml` from 131 to 989.
- **Horizon:** now.
- **Confidence:** High.
- **Context dependence:** wrong-for-now. With a single author and AI sessions as the contributors, every gate is read and paid for by each cold session.
- **Problem:** when a fact has several declarations, the repository's default remedy is a gate or parity test that pins them equal, which the fix-regression rule treats as relocation. The gates then become the largest and fastest-growing code in the repository.

**Evidence:**
- **Privileged commands:** 4 production declarations of the privileged-command set, plus `quickscale_core/tests/test_privileged_command_contract.py:10`, which pins a fifth copy and covers 3 of the 4. `orgs/checks.py:141-143` says "Keep it aligned with the independent fail-closed declarations … none is a SSOT."
- **File ownership:** the 3–4 ownership taxonomies each have their own gate (Finding 2).
- **Backup policy:** the 12-field policy is restated across 9+ stations: 2 dataclass or protocol definitions, 2 copy-constructors, `module.yml`, `_settings`, models, admin and a migration.
- **Code moved to dodge a gate:** `quickscale_core/_dr_remote_storage.py:5-6` records that it was placed outside `dr_engine/` so that directory's AST gate "remains satisfiable". The code was relocated to pass a gate, and the gate was left unchanged.
- **Ticket-scoped tooling outliving its ticket:** SA117 scope-guard tooling is 8,371 lines plus 38 Makefile lines with 106 hand-listed paths, and the ticket is gone from the roadmap.
- **Measurements:** process-only commits are 62.3% over 12 months and 65.0% over 6 months. Four of the top five churn × size files are process files.

**Counter-evidence:**
- **Searched for:** a derived gate inventory, which exists and is sound (`gate_registry.json` → `sync_ci_gate_jobs.py` generates the CI stations); gate diagnostics, which are cheap (file:line plus a fix command); expiring suppressions, which exist.
- **The gate-addition probe** found 4 hand edits (checker, test, registry entry, `EXPECTED_GATE_COUNT` re-pin), 7 generated files, 2 conditional catalog edits and a vNN reference. That is moderate. The governance *machinery* is well built; the finding is what it is used for.

**Why it compounds:**
- **Growth variable:** duplicated facts. Each fix adds a parity test instead of removing a copy, so the next change edits N copies **and** the gate.
- `Makefile` ↔ scripts (61 shared commits, 0.62) and workflows ↔ scripts (51, 0.61) are the coupling this creates.

**Detection signal:**
- The share of process-only commits per month (13% product in August 2026).
- The lines in `scripts/` against product source.
- Gate-count re-pins per release.

**Steelman:** with cold-context AI sessions, executable rules are the only rules that hold (§5.XV), and a parity test is the cheapest executable rule. The repository is deliberately governance-heavy. **Do not fix if** delivery speed is not a constraint.

**Correct shape:** a duplicated fact has one declaration that the others are *generated or imported* from. A parity gate is allowed only where generation is impossible, and the gate names the reason.

**Do-nothing cost:**
- `scripts/` keeps growing faster than the product.
- Each rename (MIG, N2–N13) also edits the parity tests.
- Every session reads more governance before shipping.

**Options:**
1. **A "derive, don't pin" pass** over the top parity tests. The privileged-command set moves into `runtime` and is imported by the guard, the CLI and devtools. The launcher reads it at generation. Effort M.
2. **A gate budget.** Each new gate must retire or derive one existing copy, and a ticket-scoped gate carries an expiry. Effort S. It contains growth but does not remove the copies.
3. **Accept** with a dashboard of the process-commit share. Revocation trigger: a quarter in which process commits exceed 60%. It is firing now.

**Recommendation:** options 1 and 2.
- **Size:** M
- **Reversibility:** two-way door
- **Guard:** a lint that flags a test whose only assertion is equality between two first-party constants ("parity test without a derivation exception"), and `EXPECTED_GATE_COUNT` replaced by the derived registry count.
- **Acceptance check:** the privileged-command set has one definition and the parity test is deleted; the SA117 tooling is removed or given an owner and an expiry; the process share over 3 months falls below 50%.
- **First step:** make `quickscale_core.runtime` export the privileged-command set and delete the three other declarations. This also serves Finding 4.

### Finding 4: Database privilege mode is decided in 8 places, and the serving container holds the superuser credential

- **ID:** `privilege-mode-multi-decider` · **Status:** open, **new**.
- **Rank rationale:** High × Medium = **6**, Linear.
  - **Blast radius:** a wrong decision bypasses RLS for every tenant.
  - **Likelihood:** the two site migrations and new DR children add privileged paths, and the values currently agree.
  - **Compounding:** linear. The command set has been stable at 2, but the number of deciders grows with each launcher or DR child.
- **Horizon & trigger:** **6–18 months**. A new privileged command (for example the MIG operator script, which needs DDL), a new launcher, or a site-specific start script.
- **Confidence:** High on the mechanism. Exposure is Medium.
- **Context dependence:** wrong-regardless for a multi-tenant RLS design. Reality (C).
- **Problem:** the switch from the RLS-bound runtime role to the BYPASSRLS superuser is an env flag consumed in-process by several independent deciders, and the superuser credential is always present in the serving env. Privilege separation therefore relies on every decider agreeing.

**Evidence (re-verified):**

The deciders:
1. `runtime/settings.py:673` (`resolve_runtime_database_url`)
2. `local.py.j2:159-162` (falls back to the superuser `DATABASE_URL`)
3. `orgs/checks.py:184` plus `_PRIVILEGED_COMMANDS` at `:145`
4. `predeploy.sh.j2:56,67`
5. `start.sh.j2:77`, `psycopg2.connect(os.environ["DATABASE_URL"])`, on every boot
6. `dr_engine/_connection.py:11-25` (`QS_BACKUPS_DB_URL`, then `DATABASE_URL`, in-process)
7. `dr_engine/adapter.py:384-395` (rewrites the child env to `QS_PRIVILEGED_COMMAND=migrate`)
8. CLI `development_commands.py:59` plus devtools `constants.py:532`

The literal `frozenset({"migrate", "createcachetable"})` appears 8 times repo-wide. `orgs/checks.py:215` skips the boot guard entirely when `QS_ALLOW_BYPASSRLS == "1"`. References to `PRIVILEGED_COMMAND` went from 0 to 234 in 12 months.

**Counter-evidence:**
- **Searched for:** a single owning resolver (no: the runtime resolver is one of 8); a runtime check that the process under `QS_PRIVILEGED_COMMAND=migrate` is actually `migrate` (none; launchers reject supplied argv only).
- **Found and credited:**
  - the production resolver refuses `QS_ALLOW_BYPASSRLS` while serving (`runtime/settings.py:729-738`);
  - a privileged command requires a blank runtime URL (`:707-712`);
  - the boot guard checks `pg_roles`.
- **Out of view:** whether Railway's web service could be configured without `DATABASE_URL`. The `start.sh` role sync requires it, so the template forces it. Confidence on exposure is therefore capped at Medium.

**Why it compounds:**
- **Growth variable:** privileged entry points (launchers, DR children, operator scripts, downstream sites' scripts). Each re-derives the mode.
- **Built on top:** predeploy, start, the backups subprocess env and the CLI dev commands.

**Detection signal:** the boot guard (E-code) firing in prod; a `pg_stat_activity` session from the web service using the superuser role outside boot. To instrument: log the role at the first connection.

**Steelman:** Railway gives one `DATABASE_URL`, and running the role sync at boot avoids a separate provisioning step. Several fail-closed checks are defence in depth. **Do not fix if** the platform cannot separate credentials per process.

**Correct shape:** one component decides the privilege mode, from the process identity rather than an inheritable env flag. The serving process never receives the superuser credential, and role provisioning runs only in predeploy.

**Do-nothing cost:**
- Each new privileged path adds a decider and a parity edit.
- One misplaced env flag on the web service runs it with BYPASSRLS.

**Options:**
1. **A runtime `privilege_mode()` owner** (imported by settings, guard, CLI, DR), with role sync moved from `start.sh` to `predeploy.sh`, and the web service's env stripped of the superuser URL by the launcher (`env -u`). Effort M; incremental.
2. **Separate credentials at the platform:** a `QS_ADMIN_DB_URL` present only in the predeploy/DR service, documented in the Railway deployment contract. Effort M. It needs out-of-repo configuration.
3. **Accept** with the parity test extended to all 4 stations. Revocation trigger: a fifth decider.

**Recommendation:** option 1.
- **Size:** M
- **Reversibility:** two-way door
- **Guard:** an architecture test that only `runtime` reads `QS_PRIVILEGED_COMMAND`/`QS_ALLOW_BYPASSRLS`, and a template test that `start.sh.j2` never references `DATABASE_URL` after the launcher strips it.
- **Acceptance check:** a generated project's web process has no superuser URL in `os.environ` (an isolated container experiment), and the deciders are 1.
- **First step:** move role sync from `start.sh.j2` to predeploy.

### Finding 5: Cross-tenant operator authority has 4 entry paths with different powers and audit

- **ID:** `operator-authority-multi-path` · **Status:** open, **new**. It supersedes the watch item `admin-tenant-authority` (its trigger, "delegated staff with relevant admin permissions", is not proven fired; this pass promotes on the structural root, which is wider than the admin, and on a stated-vs-actual contradiction with `decisions.md:177`).
- **Rank rationale:** High × Medium = **6**, Linear.
  - **Blast radius:** crosses the tenant boundary, with write.
  - **Likelihood:** real operations start with the site migrations, and support staff are plausible.
  - **Compounding:** linear. There are 19 `TenantModelAdmin` subclasses, and each new admin-registered tenant model and each new slug route widens it.
- **Horizon & trigger:** **6–18 months**. The first non-superuser staff or support account in a SaaS deployment, or a new slug route not in the middleware's segment list.
- **Confidence:** Medium. The mechanism is High, but who receives `is_staff` lives out of view.
- **Context dependence:** wrong-for-now. It becomes urgent with team growth or a support role.
- **Problem:** operator authority has no single owning seam:
  - VIEW-AS: superuser, audited at INFO, then DEBUG per request.
  - The DB `operator_access` mode: read-only at the policy.
  - **Django admin org selection:** `orgs/admin.py:180-247` takes `request.POST["organization"]` or `GET["organization__id__exact"]`, enters `org_scope` with read and write, and persists the selection into the same `ACTIVE_ORG_SESSION_KEY` the user middleware trusts, with **no membership or operator check**.
  - The SaaS middleware lets a superuser use a non-member org.

  Isolation for admin users rests on the prose rule "No tenant should ever have `is_staff=True`" (`organizations.md:652`).

**Evidence:**
- **Re-verified:**
  - `admin.py:190-192` and `240-241`;
  - `permissions.py:30-39`: `is_platform_operator` reads only `is_superuser`;
  - grep shows 0 `has_permission` overrides in `admin.py` and 0 custom `AdminSite`s in templates or modules;
  - 0 logger calls on the admin selection.
- **Related:** the role check and the action resolve the org with opposite precedence:
  - `resolve_request_org`: `request.org`, then slug;
  - `get_organization`: slug, then `request.org`.

  The 6 views that combine both are safe only because the middleware's hard-coded segment list (`members`, `settings`, `select`, `debug`) leaves `request.org` unset there.
- **Context switching:** `set_current_org_id` is a public, ungated tenant switch, called raw from blog and crm (3 callsites).
- **Contradicts:** `crm/tests/conftest.py:394-401` models a "Staff user who is an admin of Organization A", against `organizations.md:652`.

**Counter-evidence:**
- **Searched for:** a staff ⇒ superuser check, a gate, or an admin-site permission (none); RLS denying the write (no: `org_scope` matches the FOR ALL policy); an audit sink (absent for 2 of the 4 paths).
- **Found:** Django admin requires `is_staff` plus model permissions, and `make_same_org_validated_form` keeps related fields within one org.

**Why it compounds:**
- **Growth variables:** admin-registered tenant models (19), slug routes (each must be added to the segment list), and modules calling `set_current_org_id` directly.
- **Built on top:** every module admin, VIEW-AS, and the debug views.

**Detection signal:** today, none. Admin selections are not logged. To instrument: an audit event for every operator-path entry with actor, org and path.

**Steelman:** the operator is the project owner, a single superuser. Admin is an operator tool, and the docs forbid tenant staff. A unified authority layer is overhead for a one-operator product. **Do not fix if** staff will always equal superuser. Make that executable instead (option 3).

**Correct shape:** one `operator_scope(actor, org, mode, reason)` seam. Every cross-tenant entry goes through it, it decides read or write, it requires `is_platform_operator` (or membership), and it emits one audit record. The org-resolution precedence is defined once.

**Do-nothing cost:**
- Each new admin model and slug route inherits the gap.
- The first support hire with `is_staff` gets cross-tenant write with no audit trail.

**Options:**
1. **An `operator_scope` seam** used by the admin, VIEW-AS, the middleware non-member path and `operator_access`, with one precedence resolver. Effort M.
2. **A minimal admin check:** `_resolve_active_org_id` requires `is_platform_operator(request.user)` or membership, and audits. Effort S. It covers the widest hole but leaves the plurality.
3. **Accept** with an executable invariant: a system check that fails when any non-superuser has `is_staff` in SaaS mode. Revocation trigger: a support role requirement.

**Recommendation:** option 2 now, then option 1 at the extension-model migration of orgs.
- **Size:** M
- **Reversibility:** two-way door
- **Guard:** a test that enumerates every `org_scope`/`set_current_org_id` caller and fails on a caller outside the seam (closed-world).
- **Acceptance check:** a non-superuser staff member posting another org's UUID to the admin gets an empty queryset, and every operator entry writes one audit record.
- **First step:** add the operator/membership check and an audit record to `_resolve_active_org_id`.

### Finding 6: Tenant M2M through tables are unscoped

- **ID:** `tenant-m2m-through-unprotected` · **Status:** open, carried from the prior pass.
- **Independent-pass note:** this pass's trust sweep did not surface it, so it is merged from the prior deliverable per the invoker's instruction.
- **Anchors re-verified at HEAD:**
  - `crm/models.py:105` and `:198`: `ManyToManyField(Tag, …)`;
  - `blog/models.py:474`;
  - `orgs/tests/_tenant_table_registry.py:279-291`: 3 `PENDING_REMEDIATION` entries.
- **Delta:** `f7b918cc..HEAD` touched none of these.
- **Rank rationale:** the prior score is kept, Medium × Medium = **4**, Steep. The blast radius is cross-tenant only through a mis-scoped writer, since the endpoints are RLS-scoped.
- **Horizon:** 6–18 months, at MIG or a new tenant M2M.
- **Confidence:** High.
- **Problem, Counter-evidence, Steelman and Options** are unchanged from the prior pass (git `68d55acb:docs/others/arch-audit.md` Finding 3; `ce5933b7` Finding 6).
- **Preferred fix:** an explicit through model with organization scope, or a database same-org trigger, landed with MIG (roadmap "Tenant M2M through tables").
- **Size:** L · **Reversibility:** one-way door.
- **Guard:** an isolated cross-org insert fails at the database.
- **Acceptance check:** 0 `PENDING_REMEDIATION` through tables.
- **First step:** choose between the model and the trigger.
- **Interaction:** amplified by Finding 5, since an admin write path under the wrong org scope is the realistic writer.

### Finding 7: Long-running and external-effect work runs inside the web request process with no durable owner

- **ID:** `async-work-has-no-owner` · **Status:** open, **new**. It is related to the watch item `restore-outcome-not-durable` (the "already-serving replica" half), which stays carried.
- **Rank rationale:** Medium × Medium = **4**, Linear.
  - **Blast radius:** one subsystem family: DR operations and notifications.
  - **Likelihood:** restores run in the site migrations, and every Railway redeploy restarts the web container.
- **Horizon:** now.
- **Confidence:** Medium. Railway's kill semantics and the operator runbook need runtime confirmation.
- **Context dependence:** wrong-for-now. It becomes urgent with multiple replicas or longer restores.
- **Problem:** generated projects have no background-work tier, so work lifetime is tied to whichever web worker happened to start it:
  - admin restore, create and prune spawn `manage.py` via `subprocess.Popen` inside `transaction.on_commit` (`backups/services.py:553`, `594`, `631`, `664`);
  - notifications call the provider in `on_commit` (`notifications/services.py:147`) with no outbox sweeper and no provider idempotency key.

**Evidence:**
- Re-verified: 3 `Popen` sites and 10 `on_commit` callsites across modules.
- The generated templates have no Celery, RQ, Dramatiq or Huey (grep: 0 outside a pnpm lockfile).
- No serving gate reads the replay marker: E005 blocks only at `check`/`migrate` (`orgs/checks.py:756-762`).

**Counter-evidence:**
- `pg_restore --single-transaction` makes a killed restore roll back, which is proven by drills.
- The post-commit kill stays blocked (`test_process_stop_after_commit_bypasses_fallback_replay_and_stays_blocked`).
- Inbound provider events are idempotent.

So durability of the *database* is sound. The gap is ownership of the *work* (retry, completion, serving during the operation). A runbook might mandate maintenance mode; this was not found.

**Why it compounds:**
- **Growth variable:** modules with deferred external effects, each inventing on-commit delivery (notifications today; analytics, webhooks and forms notifications next).
- DB size lengthens the restore window that a deploy can kill.

**Detection signal:** notifications stuck in QUEUED; artifacts stuck RESTORING after a deploy.

**Steelman:** one Railway service and no worker keep the deployment simple (deployment contract). DR operations are rare and operator-driven.

**Correct shape:** durable work is recorded before it runs, owned by a process whose lifetime is independent of a request, and has retry and completion semantics. Serving is gated while the database is being replaced.

**Do-nothing cost:**
- Lost or duplicated notifications on deploy.
- A restore killed by a deploy leaves the app serving a blocked state until the next deploy.

**Options:**
1. **A DB-backed job table plus a `manage.py run_jobs` worker** (an optional second Railway service); DR operations and notifications enqueue. Effort M.
2. **Keep in-process, add durability:** an outbox row plus a sweeper command (cron) for notifications; DR operations run only from the CLI or a one-off Railway job, never from the web admin. Effort S–M.
3. **Accept** single-service simplicity, with a maintenance-mode middleware reading the replay marker. Revocation trigger: a second replica.

**Recommendation:** option 2.
- **Size:** M
- **Reversibility:** two-way door
- **Guard:** a gate forbidding `subprocess.Popen` and provider I/O inside `on_commit` in module source (closed-world AST check).
- **Acceptance check:** killing the web container mid-restore leaves the operation either finished by its owner or reported failed, and the app is not serving a half-restored database (isolated experiment).
- **First step:** move the admin restore dispatch to a one-off command the operator runs, and add a notifications outbox sweeper.

## Change-cost probe

1. **Add a new first-party module X** (settings, URLs, a migration, an env var):
   - At least **8 stations**: module tree, `MODULE_CATALOG`, `AUTHORITATIVE_MODULE_COUNT`, root pyproject/lock, `.vulture.toml`, `MODULE_LAYERS`, `migration_hashes.json`, split branch and seal.
   - **10** if the env var is a credential (`module_options` constants, the env_sync spec).
   - Up to **18** with public pages (5 frozen templates, the rule-7 allowlist, a contract step, the sa90 fixture), plus up to 18 test files that enumerate ≥10 modules.
   - **Verdict:** settings, URL and app wiring sail through the manifest-driven `modules.py`/`urls_modules.py`, which is sound. The extra stations are evidence for Findings 2 and 3 and for the watch item `core-holds-module-vocabulary`.
2. **Rename one core env var (`QS_RUNTIME_DB_URL`):** about **53 repo files** (11 templates, ~19 product/script files, 23 tests), new manual contract steps, a retirement-map entry, and every live Railway and `.env` environment. **Verdict:** finding evidence (Finding 2).
3. **Add one CI gate:** 4 hand edits, 7 generated files, 2 conditional catalog edits. **Verdict:** mostly derived, so exonerated. The cost is the count re-pin (Finding 3).
4. **Removal probe: retire the file purge journal** (already retired 11-18). About 1,800 lines and the facade exports remain one day later, because a one-shot importer depends on them. **Verdict:** subtractability is weak (Finding 1).

## Fix order and interactions

- **Finding 3's first step serves Finding 4's.** Making `runtime` the single owner of the privileged-command set is the first slice of both. Do them together.
- **Finding 2's first step serves Finding 4.** Moving DB URL selection out of the user-owned settings removes deciders 1 and 2, so do it before or with Finding 4's option 1.
- **Finding 5 amplifies Finding 6.** The admin path is the realistic mis-scoped writer for the through tables. Finding 5's option 2 (S) is independent and cheap, so do it first.
- **Finding 1 and Finding 7 interact.** Moving restore dispatch out of the web worker (Finding 7) simplifies the in-flight record question (Finding 1: one record outside the restored relations). Land Finding 1's step 1 (delete the legacy branches) first, since it shrinks the surface Finding 7 touches.
- **MIG** must land after Finding 1's preserved-table list is derived, and with Finding 6's fix. Otherwise MIG rewrites the hand lists and still has to change the M2M schema separately.
- **Independent and parallelizable:** Finding 5's option 2 and Finding 7's notifications outbox.

## Sound load-bearing decisions

1. **Manifest-driven wiring with immutable sealed module tags.**
   - Settings, URLs and apps come from module manifests through the managed `modules.py`/`urls_modules.py`.
   - The built wheel's bundled manifests are compared byte-for-byte with the sources.
   - Modules are pinned in lockstep, probed against the oldest claimed core, and embedded from identity-derived immutable tags.

   The tested artifact is the consumed artifact.
2. **The runtime facade as the only module → core edge:** 0 violations across 12 modules, enforced by a closed-world import gate. Keep it, and watch its surface (`runtime-facade-surface-growth`).
3. **RLS as the structural tenant boundary,** with a restricted runtime role, 0 `csrf_exempt` uses and 0 raw `SET LOCAL` outside orgs. Every one of the 74 module view classes is guarded except the deliberate public and webhook endpoints. Findings 4 and 5 must preserve it, not replace it.
4. **A single-transaction restore with a durable marker,** a commit probe, a generation-bound clear, the E005/E006 deploy blocks and the drills (SA452/SA469/SA470/SA479). Finding 1 must keep these guarantees while removing the duplicated stations.
5. **A derived gate inventory:** `gate_registry.json` generates its CI stations; failures print file:line plus the fix command; suppression ledgers expire. Finding 3 targets what the gates pin, not this machinery.

## Accepted commitments

- **`purge-history-shares-database-fate`**
  - **Containment:** the typed lost-source acknowledgement, the SA468 warning and `source_lost_acknowledgement` record, the runbook window, and event-driven capture.
  - **Revocation trigger:** a recorded erasure obligation, or a deployment needing a shorter window.
  - **This pass:** not fired. No obligation is recorded, though Finding 1's account-erasure gap would become urgent at the same trigger.
- **`production-local-media-flag`**
  - **Containment:** `QS_ALLOW_LOCAL_MEDIA` is intact.
  - **Revocation trigger:** the first real upload or a second media-bearing project.
  - **This pass:** not evidenced. The question is asked at SA395 intake.

## Watchlist

**New this pass:**
- **`module-tracking-relayed-through-legacy-config`**
  - What: during apply, embed writes `.quickscale/config.yml` (`_module_embed.py:200-207`), and `state.yml` is then filled from it (`_state.py:283-288`). `_state.py:78` says apply "does not rewrite it", and embed already returns `ModuleEmbedProvenance` with the same fields.
  - Why it doesn't qualify: `state.yml` stays the sole *owner*, so the resolved `apply-state-dual-owner` is not regressed. The cost is flat.
  - Trigger: a new tracked module field, or a drift report disagreeing with `state.yml`.
- **`apply-step-ids-persisted-positional`**
  - What: 16 step IDs persist in `apply-recovery.yml`. Steps 6–8 are module-named leftovers kept as recovery sentinels. The CLI sequences the steps with about 30 integer literals, and the generic executor has no production caller.
  - Trigger: a step insertion or removal.
- **`core-import-cycle-carriers`**
  - What: `utils`, `generator`, `project_state_hashes`, `manifest`, `contracts` and `schema` form one cycle, carried by 96 function-local imports in 30 files. There is no intra-core layering gate.
  - Trigger: the carrier count growing, or a second-package extraction.
- **`runtime-facade-surface-growth`**
  - What: `quickscale_core.runtime.__all__` grew 95 → 148 in about 11 weeks, with 88 importers and 43 commits to `__init__.py`. It also exports the retired purge-journal writers (Finding 1).
  - Trigger: `__all__` above 175, or a removal that breaks a module.
- **`backup-policy-restated`**
  - What: the 12-field policy is restated in 9+ stations, and the core `dr_engine` (11,970 lines) is 2.6× backups' source; 28 of 64 `dr_engine` commits also touch backups.
  - Trigger: a 13th policy field. Folded into Finding 3 as evidence.
- **`transport-store-retention-unowned`**
  - What: stored webhook payloads, notification messages and analytics events hold personal data with no retention owner. Only backups and forms have one.
  - Why it doesn't qualify: XVIII is not firing, since no obligation is recorded.
  - Trigger: a recorded privacy obligation.
- **`namespace-dual-spelling`**
  - What: the conformance check accepts both `quickscale_<m>` and `qs_<m>`. 0 product identity names use `qs_`, and the rename is deferred to the migration release.
  - Trigger: the first `qs_` name landing before N2–N13 are scheduled.

**Promoted or superseded this pass:**
- `admin-tenant-authority` → Finding 5
- `adoption-ledger-per-commit` → Finding 2
- `purge-port-hook-surface-growth` → Finding 1 (trigger fired: hooks 8 → 10 in SA479)
- `restore-attempt-outcome-untyped` and `two-filesystem-lock-implementations` → Finding 1

**Carried, with this pass's trigger evaluation:**
- **`core-holds-module-vocabulary`:** **growth, not promoted.**
  - Core names specific modules in 54 of 153 non-template `.py` files (social_manifest, `dr_engine`'s string import of storage, `module_options`, the env_sync `ENV_EXAMPLE_MODULE_SPECS` covering 5 modules).
  - The rule-37 exception tables grew 31 → 46 since 2026-10-15.
  - The reverse-import gate cannot see `import_module` strings.
  - Not promoted because the team recorded a decision (roadmap "Module names in core and kit", option (c), 2026-11-17) and the remainder is deferred. This is settled testimony until a new module lands with its own core exception.
- **`restore-outcome-not-durable`:** carried (the already-serving replica half); now also covered by Finding 7.
- **`recovery-point-cross-store`:** carried, and amplified by Finding 1 (no consistent cross-store recovery point is owned). Not fired.
- **`session-advisory-lock-pooling`:** not fired. SA479 adds verification on the lease session; no transaction pooler is in the source.
- **`migration-release-unlisted-label-state`:** amplified. It is now Finding 1's hand-coded label lists.
- **`history-table-sentinel-row`:** not fired. SA479's on-lease hooks read it inside orgs only.
- **Every other carried item:**
  - `env-replacement-parsed-from-prose`, `e2e-wheel-input-hand-list`, `roster-guard-station-list-open`, `kit-bandit-suppressions-unbounded`, `kit-controls-no-describedby`, `kit-a11y-tests-not-in-ci`
  - `htmx-swap-live-focus-unowned`, `shell-slot-set-open`, `prose-only-marker-sticky`, `redaction-policy-three-copies`, `package-proof-reads-core-pin-only`, `managed-output-set-hand-enumerated`
  - `extension-mechanism-plurality`, `manifest-dsl-vocabulary-growth`, `modules-english-only`, `ci-provisioning-hand-pins`, `trigger-inputs-legacy-name`, `subscription-status-single-writer`
  - `release-gate-version-blind`, `node-pin-duplication`, `tenant-removal-coverage`, `generator-autoescape-off`, `cli-prompt-guard-hand-list`, `postgres-image-pin-duplication`
  - `extension-setting-environment`, `package-step-pin-not-self-satisfying`, `test-settings-default-copies`, `public-page-contract-unenforced`, `media-row-lifecycle-unowned`, `tenant-fk-equality-advisory`
  - `session-org-get-mutation`, `social-theme-template-coupling`, `kit-form-markup-two-sources`, `csp-module-templates-unguarded`, `never-public-prefix-table-drift`, `island-tri-contract-unlinked`
  - `island-consumer-path-hand-synced`, `dynamic-outputs-escape-vintage-watch`, `ui-contract-not-kit-surface-bound`

  Evaluation: **not fired**. The `f7b918cc..HEAD` delta touched none of their seams; it touched only `dr_engine`, `purge_authority`, orgs restore-lease files and 11 contract lines. Their definitions and prior evaluations are in `git show 23603b79:docs/others/arch-audit.md`.

## Rejected candidates

- **Core intra-package import cycle as a finding** (`core-import-cycle-carriers`): parked as a watch item. Nothing outside core depends on core's internal layering, so it is not load-bearing today.
- **Reverse-gate claim mismatch** (`check_module_core_imports` "zero imports" vs `import_module` strings): a symptom of `core-holds-module-vocabulary`, not a separate root.
- **Post-commit callbacks have no tenant-context contract** (TRUST-06): killed for now. The 10 `on_commit` callsites were not shown to run without scope; Finding 7 covers the work-ownership root.
- **Purge-crash orphaned media** (STATE-11): killed. The purge command is idempotent on re-run, and media sync refuses on mismatch. This is a ticket for a standing detector.
- **Two "restore in flight" records as a standalone finding** (STATE-4): merged into Finding 1. The lease prevents a double restore, so on its own it is UI/operator-truth only.
- **Process share as a finding on its own** (S7): merged. The share is a measurement; Finding 3 is the structural root.
- **SA153 prerender revert:** a capability written off, but with no dependents. Not compounding.
- **Carried rejections from prior passes stand;** their killers have not changed.

## Questions that would change the ranking

- **Will any generated project grant `is_staff` to a non-superuser** (support, agency or client staff)? Yes promotes Finding 5 to High likelihood. "Never, and we'll make it a system check" demotes it to accepted with a guard.
- **Is an account-erasure (GDPR-style) obligation expected for experto-ai-web or bap-web?** Yes makes Finding 1's erasure gap urgent and fires `purge-history-shares-database-fate`'s revocation trigger.
- **Will there be more than about 3 generated projects within 12 months?** No weakens Finding 2's likelihood, and option 3 (accept) becomes reasonable.
- **Carried:** will MIG keep dump-excluded tables (now under Finding 1)? Does experto-ai-web store uploads (`production-local-media-flag`)?

## Red flags (out of scope — fix now)

- **A missing lockfile can ship.** `generator.py` only warns when `poetry lock` fails, and the generated `Dockerfile.j2` copies `poetry.lock*` as optional. A project can therefore build and deploy with unlocked dependency resolution.
- **Media is public by URL.** The storage default `querystring_auth=False` makes every stored object, including draft-post images, public to anyone with the URL. No tenant-private media exists yet, which is why this is a flag rather than a finding. It becomes urgent with the first private upload (SA339 watch).

## Coherence hand-offs

- The `vite.config.ts` dev proxy hard-codes module routes and misses 5 declared mounts; the rule-7 scan reads only `.j2` files (`rules_routes.py:319`).
- The `TenantMiddleware` docstring still says callers must set RLS context themselves, which the priming wrapper now does.
- The `runtime/purge_records.py:1-6` docstring says the purge command records through it, which contradicts `purge_authority.py:16-19`.
- The crm staff-org-admin fixture (`crm/tests/conftest.py:394-401`) contradicts `organizations.md:652`.
- `_generate_react_frontend` is a dead no-op in the generator.
- A checkpoint write failure in apply prints "Continuing anyway" while other apply failures are fatal.
- Carried from the prior pass:
  - `_ATTEMPT_OUTCOMES` vs `_RESOLVED_OUTCOMES` (now under Finding 1);
  - the history-table vs attempt-table recorder rules;
  - `auth.js` timer and `window.confirm`;
  - the inline-styled VIEW-AS banner;
  - the roster schema validated twice;
  - `reapply_organization_purges` driving private command methods;
  - `frontend_resources` parsed with no consumer.

## Reconciliation log


The historical entries below preserve the prior v11 audit trail. Their old counts, dates, and interim statuses are superseded by the dated current-pass entries afterward; they are not current-state assertions. The prior full text remains in git history.

- 2026-11-03 — `generated-contract-adoption-unverified`: **still-open**. SA336 a/b are a partial fix: classes and deterministic managed/region writes landed, but 70/72 steps remain non-mechanical, 0 steps declare a `content_check`, no runtime reads it, and `sa318`/`sa320c` remain bulk-confirmable. The fix relocated the compounding into the `content_check` declaration (shape-only) and the `applied_mechanical_step_classes` gate. Step count 68 → 72; classes 55/15/2/0.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partially resolved** (SA336 c1, c3). All 55 manual steps declare a check that adoption evaluates, and the tenant lane is refused when absent. Still open: informational auto-record, per-step flag behavior, region refresh, and the probe.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partial further** (SA336 c2). The two package-only steps (`sa334a`, `sa334b`) are classified `package` and record from the project's installed `quickscale-core` lockstep pin with no flag on apply/update; the other 13 informational steps change project files and still need the confirmation. Still open: per-step flag behavior, region refresh, and the probe (SA336 c4, d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **mechanism resolved, probe open** (SA336 c4). `apply`/`update` record every verified manual step and every informational step with no flag; the confirmation records only passing steps, may proceed for one invocation, and names each failing target; a no-delta `apply` refreshes a present managed region whose body drifted or has no recorded hash. Remaining: the acceptance probe (SA336 d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved** (SA336 d). The acceptance probe in `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py` runs the real `quickscale update` path with no `--confirm-contract-adoption` against an existing project pinned to 0.90.0: it records `sa334a-request-only-shell-routes` from the pin, leaves the managed URLconf and the user-owned views byte-identical, and resolves `/settings/`, `/profile/`, and the org-scoped shell paths through a project-owned request-only view. The control shows the retired 0.89.0 capturing pattern raises `TypeError`, and an unchanged manual target still blocks a plain run unrecorded. A live two-version update remains an isolated experiment; the step count and class census are unchanged. Finding count **1**; roadmap rank for the media finding is now **1**.
- 2026-11-03 — `cli-headless-gap`: **resolved** (SA335). One shared `--yes`/`--non-interactive` option, one `interaction` helper and 0/1/2 exit-code contract, E2E uses `--yes`, and the AST prompt guard covers the four commands. Fix-regression audit: mechanism removed, interactive default and `remove --force` preserved, no new structural commitment beyond the watchlist prompt-guard list.
- 2026-11-03 — `media-ownership-unmodeled`: **still-open**. No media code changed in the delta; SA338/SA339 are scheduled but not landed; no real uploads documented; the accepted local-media flag still holds the durability exception.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 a). New keys carry an org/user segment, all five media routes use storage's owner-aware builders, and a closed-world `FileField` conformance gate covers the shipped modules; old keys stay readable. Still open: SA338 (b) purge `DELETE_FILE` obligation and SA339 inventory, durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 b). Blog and listings declare a `DELETE_FILE` purge obligation and delete their owner-scoped objects after the row transaction commits; a failed object delete fails the command and is retried through the purge tombstone, and a conformance gate fails a tenant media model whose app declares no obligation. Still open: row/tenant deletion outside the purge, SA339 durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA339 a). The read-only `quickscale_storage_media_inventory` report lists local and S3-compatible keys with no file-field or text-field reference and pre-owner keys; it deletes nothing. Still open: SA339 (b) durable purge record and SA339 (c) restore re-application.
- 2026-11-03 — `production-local-media-flag`: **carried** (revocation trigger not fired; no real uploads; no second media-bearing project).
- 2026-11-03 — watchlist: all 15 prior items carried with trigger evaluations; new `cli-prompt-guard-hand-list` and `postgres-image-pin-duplication`; `deploy-railway-prompt-bound` rejected (no automation consumer) with a revival trigger.
- 2026-11-03 — prior `Questions`: answered/updated — no second project; SA336(c) is the next Track 3 slice; no real uploads; the backups engine is not installed on the live project (bap-web uses Railway recovery and local media); no erasure/export obligation is recorded.
- 2026-11-03 — prior `Red flags`: none existed; none found now.
- 2026-11-03 — roadmap rank labels: the roadmap still called `media-ownership-unmodeled` "rank 3"; with `cli-headless-gap` resolved this pass, the rank was **2**. The 2026-11-04 log entry below records the next re-rank to **1** after the contract finding resolved.
- 2026-11-03 — **count correction**: the prior audit's 68/131 and `migration_upgrade_path.md`'s 72/135 are not reproducible from `project_contract.yml`; the measured HEAD count is **72 steps / 124 nested adoption entries**. The step trend is unchanged; the docs should correct the nested count or name the counting method.
- 2026-11-03 — earlier resolved IDs (`generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and the rest of the prior report's log) remain resolved; no regression observed in the delta. The prior report's full log is in git history (`git show 1edc5293:docs/others/arch-audit.md`).
- 2026-11-03 — reconciliation counts: prior open findings **3**; resolved this pass **1** (`cli-headless-gap`); still-open **2**; regressed **0**; new findings **0**; accepted **1** carried; watchlist **15 carried + 2 new**; red flags **0**.

### Prior independent pass — 2026-11-04, e885a107 plus fingerprinted inputs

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
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b1). The module-neutral purge-authority port and append-only intent journal land with isolated fixtures for pending, terminal, retry, idempotent repeated writes, corrupt/unavailable storage, and legacy v1 read-through. The orgs purge writer still writes the existing v1 record until b2, and restore still neither reads nor replays either history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b2). The orgs purge writer records an approved intent in the append-only purge-authority journal before any destructive row delete and appends its terminal outcome at the commit boundary; a failed intent write refuses the purge before deletion, a crash leaves pending intent evidence, and a failed terminal mark may leave the intent pending or visible but not durably confirmed; the tombstone retry records and completes a new intent and retries the outstanding effects. The legacy v1 records stay readable and are no longer written. Restore still neither reads nor replays either history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 c1). The DR restore preflight reads the purge-authority journal, both legacy readers, the installed apps' `DELETE_FILE` obligations and live purge tombstones before a destructive restore or media sync. It refuses an unreadable or missing authority, a pending or provisional intent, a live purge with no independent record, or a recovery point at or before a completed purge, and reports a dry-run plan scoped to each affected organization's `org/<uuid-hex>/` prefix with every other organization excluded; no replay or deletion executor runs. A media sync also requires a durable file-effects completion before the recovery point, so a terminal alone does not clear a capture made before a failed delete's retry. The first capture creates the store only when no recovery point is retained, so a lost store stays a refusal. Replay acceptance (c2) remains, so the finding stays open.
- 2026-11-07 — `media-ownership-unmodeled`: **partially advanced** (SA339 c2). An isolated, disposable-fixture backup → purge → guarded restore/media-sync scenario proves a pre-purge recovery point refuses before any destructive step while a post-purge capture passes; the installed apps' module-owned idempotent `DELETE_FILE` executors run through the purge-authority port in test fixtures only. A newly installed app's obligation joins discovery without a hand-list; a crash mid-replay leaves the intent pending and a later terminal reconciles it; unavailable history refuses; unrelated organizations' rows and media survive. Production replay and cutover remain disabled, so the finding stays open.
- 2026-11-06 — `two-filesystem-lock-implementations`: **trigger fired** (SA339 b2). The purge-authority journal adds a third first-party filesystem lock owner for one organization's append publication. Disposition: retain three purpose-specific locks (state mutations, backup/restore exclusion, journal publication); a fourth implementation or a shared-abstraction need reopens consolidation. The 2026-11-04 entry remains historical.
- 2026-11-11 — v0.90 release reconciliation: no ranked, accepted or watchlist item changes status. `media-ownership-unmodeled` remains open with production replay disabled under the SA339 activation watch; `production-local-media-flag` remains accepted; the three-lock watch retains its recorded disposition. The release's env-var rename is reflected in the `backups-restore-gate-env-coupling` rejection, now naming `QS_BACKUPS_ALLOW_RESTORE`; resolved mechanisms were not re-audited and no new finding is asserted.

### Parallel pass — 2026-11-15, ce5933b7 (separate agent; merged by the pass below)

- 2026-11-15 — `media-ownership-unmodeled`: **resolved** (SA339 b1/b2/c1/c2; `f5f96b41`, `00de0d1d`, `cd1dd259` and the b1 port). The original mechanism — the only durable purge authority living inside the database an older restore rewinds — is removed: the intent journal is outside the database, restore and media sync run a refusal-only preflight before any destructive step/lock, and a pre-purge recovery point is refused. The purge retry/tombstone path remains idempotent. The fix minted a new lifecycle gap (no abort/adoption transition), reported as `purge-authority-lifecycle-gap`; production replay remains an activation watch, not a correctness requirement. Prior sound decisions (ordered purge, provider guards, captured-byte checks, media executors) preserved.
- 2026-11-15 — `apply-resume-unbound-intent`: **resolved remains verified** (SA347b). Canonical intent is bound before step 1 and changed/unidentified intent is refused before effects; no regression observed in the delta.
- 2026-11-15 — `generated-contract-adoption-unverified`: **resolved remains verified** (SA336). Content/pin proofs execute, failing manual checks cannot become adoption, and managed regions repair deterministically. The new `contract-step-identity-unbound` finding is a separate identity/evidence invariant; it does not reopen the SA336 verification mechanism.
- 2026-11-15 — `cli-headless-gap`: **resolved remains verified** (SA335/SA359). The shared option/helper and discovered-source prompt scan remain; the hand-list limitation is still `cli-prompt-guard-hand-list` (trigger not fired).
- 2026-11-15 — historical resolved IDs: `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and the earlier mechanisms listed in the prior log **remain resolved**; the v0.90 delta did not regress them. No fresh acceptance-probe was run for them.
- 2026-11-15 — `production-local-media-flag`: **accepted remains carried**. Source containment reverified; no revocation event evidenced; live first-upload/second-project trigger unverified. The new DR/purge findings do not accept it.
- 2026-11-15 — **new findings:** `contract-step-identity-unbound`, `log-redaction-absent`, `station-inventory-open-world`, `dr-route-transport-unbound`, `purge-authority-lifecycle-gap`, `tenant-m2m-through-unprotected`. All six passed the four §0 gates, a steelman, and cold verification.
- 2026-11-15 — **watchlist:** all 17 prior IDs carried with this pass's trigger evaluations (see Watchlist); 17 new IDs added: 11 primary (`public-page-contract-unenforced`, `media-row-lifecycle-unowned`, `extension-setting-environment`, `restore-outcome-not-durable`, `recovery-state-host-local`, `tenant-fk-equality-advisory`, `social-theme-template-coupling`, `kit-form-markup-two-sources`, `orgs-kit-dependency`, `recovery-point-cross-store`, `recovery-deletion-no-shared-exclusion`) and six below-cut (`csp-module-templates-unguarded`, `never-public-prefix-table-drift`, `island-tri-contract-unlinked`, `island-consumer-path-hand-synced`, `dynamic-outputs-escape-vintage-watch`, `ui-contract-not-kit-surface-bound`). No prior watch item was silently dropped.
- 2026-11-15 — prior accepted commitments: **1 carried** (no revocation); prior red flags: **none**; prior questions: no new operator answers, prior testimony remains dated.
- 2026-11-15 — reconciliation counts: prior live state **1 open** (`media-ownership-unmodeled`) → **1 resolved** this pass; **6 new findings**; **0 regressed**; **1 accepted carried**; **17 prior watchlist carried + 17 new**; **0 red flags**. Ranked total: **6**.
- 2026-11-15 — evidence corrections: the current YAML census is **119 top-level steps / 239 adoption instructions** (87 manual, 20 informational, 9 package, 3 managed); the prior 72-step figure was the `e885a107` snapshot. SA390's one-new-ID commit changed 31 existing checks and added 34 optional flags, not 21. The `v12` prompt's `snapshot_basis` is HEAD plus no dirty inputs; prior reports' header/closeout prose was not used as revision identity.

### Merged current pass — 2026-11-15, ce5933b7 (v12, clean tree)

The entries below supersede the parallel pass's statuses where they differ.

- 2026-11-15 — `media-ownership-unmodeled`: **still-open (fix relocated)**; the parallel pass's **resolved** status is overruled. SA339 b1–c2 put the independent journal at `BASE_DIR/.quickscale/backups/purge-authority/`, which is excluded from the image, has no volume on Railway, is recreated silently by `_journal_lock`, and is not the filesystem `quickscale dr` reads. Restore stays fail-closed while the live tombstone exists. Title narrowed to "Deletion authority has no durable home". Rank 3.
- 2026-11-15 — `contract-step-identity-unbound`: **new open** (rank 1; from the parallel pass, gate early-return and manifest-path contrast spot-verified).
- 2026-11-15 — `kit-runtime-in-user-owned-files`: **new open** (rank 2).
- 2026-11-15 — `log-redaction-absent`: **new open** (rank 3; from the parallel pass, reporter `href` and WARNING log plus forms recipient log spot-verified).
- 2026-11-15 — `package-roster-hand-enumerated`: **new open** (rank 4).
- 2026-11-16 — `package-roster-hand-enumerated`: **resolved by SA425**. One workspace-package roster in `scripts/gate_registry.json` now feeds the Make lanes, Bandit, the CSRF-exempt gate, coverage, the version tool and `quickscale check`; a removed root needs a named exclusion and the generated Make include is checked for currency.
- 2026-11-15 — `tenant-m2m-through-unprotected`: **new open** (rank 6; from the parallel pass, `EXCLUDED_REVIEWED` reason and the three pinned through tables spot-verified).
- 2026-11-15 — `process-ledgers-hand-synced`: **new open** (rank 7).
- 2026-11-15 — `station-inventory-open-world`: **superseded** (by `package-roster-hand-enumerated`; same root).
- 2026-11-15 — `purge-authority-lifecycle-gap`, `dr-route-transport-unbound`, `recovery-state-host-local`: **superseded** (merged into `media-ownership-unmodeled` as manifestations; `dr-route-transport-unbound` is not ranked).
- 2026-11-15 — `apply-resume-unbound-intent`: **resolved remains verified** (intent gate `_steps.py:108`; digest covers the new inputs; render-tool version residual detected by `quickscale check`).
- 2026-11-15 — `generated-contract-adoption-unverified`, `cli-headless-gap`, `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler` (after the SA362 split), `vendored-module-edits-undetected`, `tenant-admin-default-org`: **resolved remain verified**; no regression found.
- 2026-11-15 — `production-local-media-flag`: **accepted, carried** (containment holds as `QS_ALLOW_LOCAL_MEDIA`; live trigger unverified).
- 2026-11-15 — `seam-unversioned`: **retired** (SPA seam deleted by SA390; the parallel pass's carry is overruled).
- 2026-11-15 — `manifest-dsl-vocabulary-growth`: **trigger fired, carried** (the parallel pass's "not fired" is overruled) (`islands` serves one module; still fails the load-bearing/compounding gates; new trigger recorded).
- 2026-11-15 — `core-holds-module-vocabulary`, `session-advisory-lock-pooling`, `modules-english-only`, `two-filesystem-lock-implementations`, `ci-provisioning-hand-pins`, `trigger-inputs-legacy-name`, `subscription-status-single-writer`, `release-gate-version-blind`, `node-pin-duplication`, `tenant-removal-coverage`, `admin-tenant-authority`, `generator-autoescape-off`, `restore-lock-local-host`, `cli-prompt-guard-hand-list`, `postgres-image-pin-duplication`: **carried** (triggers not fired or unverified; evaluations in the Watchlist).
- 2026-11-15 — new watchlist: `adoption-ledger-per-commit`, `managed-output-set-hand-enumerated`, `extension-mechanism-plurality`, `env-retirement-no-generic-refusal`, `migration-release-unlisted-label-state`; plus 19 carried from the parallel pass (listed in the Watchlist; `recovery-state-host-local` merged into Finding 5).
- 2026-11-15 — prior red flags: none; none now. Prior questions: no operator answers supplied; carried in revised form.
- 2026-11-15 — evidence correction: contract counts at `e885a107` are 72/135 (55/13/2/2), not 75/138 (55/13/2/5).
- 2026-11-15 — reconciliation counts (merged): **1 still-open / 0 resolved / 0 regressed / 6 new**; 4 parallel-pass IDs superseded; 1 accepted carried; 16 prior watchlist carried + 24 new; 1 retired; 0 red flags. Ranked total: **7** (the cap).
- 2026-11-15 — `contract-step-identity-unbound`: **resolved** (SA412). The vintage gate now compares each existing step's semantic digest (class, content check with targets and optionality, package minimum) on ordinary commits, merge resolutions and the staged index; a changed evidence body needs a new id, a prose edit needs the explicit `prose_only: true` marker, and the rule applies from `step_identity_since` so earlier history stays exempt. The `1638d66a^..1638d66a` replay proved 31 silently rewritten steps (28 `optional` flips, two rewritten checks, three removed targets), all reissued with `-v2` ids; synthetic declaration-only rewrite, marker, boundary, staged, merge and reissued-id tests pin the behavior. Independent verification remains with SA427. Ranked total: **6 open** plus one resolved retained for the re-audit.
- 2026-11-16 — `process-ledgers-hand-synced`: **resolved** (SA426). `RETAINED_CLOSED_TICKETS` is removed and the closed set derives from the roadmap's checked entries; the three `== 96` module-setting pins derive from each shipped `module.yml`'s mutable settings declarations. Structural schedule/DAG/ID checks and the synthetic controls remain; a closing ticket adds no test-pin or count-literal edit and records one CHANGELOG line. Ranked total: **5 open** plus two resolved retained for the re-audit.
- 2026-11-17 — `orgs-kit-dependency`: **resolved** (SA422). orgs declares `quickscale-ui` in its manifest and Poetry dependency table; rule 39 scans a module's template tree for the `qs_ui` tag library and requires the dependency, with controls rejecting the old orgs shape and accepting the six peers. The focused module-conventions suite and live-tree check pass.
- 2026-11-16 — `tenant-m2m-through-unprotected`: **check slice landed** (SA421). Auto-created ManyToMany through tables between tenant models are derived from their relation endpoints and reported as `PENDING_REMEDIATION`; the conformance gate pins `crm.Contact_tags`, `crm.Deal_tags` and `blog.Post_tags` as the reviewed deferrals and fails a new tenant M2M, and `quickscale_orgs.W008` lists the derived tables. Database protection stays deferred to the migration release, so the finding remains open. Ranked total: **5 open** plus two resolved retained for the re-audit.
- 2026-11-17 — `media-ownership-unmodeled`: **partially advanced** (SA410, option 1). Production serving now requires `QS_PURGE_AUTHORITY_DIRECTORY` to name an absolute journal directory outside the application checkout; purge, capture, restore and media sync refuse an undeclared or container-local location, a normal system check reports it, and the adapter never recreates a missing store. The store is created only when no recovery point exists, so a lost journal refuses while naming the lost history. Production replay/cutover and the execution-location split (`quickscale dr` in the local backend container versus a Railway journal) stay in the SA339 watch, so the finding remains open. Ranked total: **5 open** plus two resolved retained for the re-audit.

### SA427 re-audit — 2026-11-17, 68d55acb (v12, clean tree)

- 2026-11-17 — `contract-step-identity-unbound`: **resolved, verified** (SA412). Fix-regression passed: semantic digest on commit, merge and staged paths; `step_identity_since` is one fixed boundary; 37 reissues. Residual minted: `prose-only-marker-sticky` (watchlist).
- 2026-11-17 — `kit-runtime-in-user-owned-files`: **resolved, verified** (SA415). Behavior inside the three kit slots ships with the pin (SA416 proved it with 0 project edits). Residual: `shell-slot-set-open` (watchlist; SA417 needed a new manual step for a new slot; `FORM_RENDERER`/`DJANGO_VITE` still literal).
- 2026-11-17 — `log-redaction-absent`: **resolved** (SA413). Redaction filter on every production handler; report allowlist, per-request cap, throttle; 45 module log sites census-clean. The prior document's "open" status is corrected. Residual: `redaction-policy-three-copies` (watchlist).
- 2026-11-17 — `package-roster-hand-enumerated`: **regressed / reopened, narrowed** (fix relocated). SA425 removed the mechanism for gates; 11 release-station sites across 9 stations still hand-list distributions, and SA425 minted 20 line-pinned kit Bandit suppressions (3 → 25). Rank 1.
- 2026-11-17 — `package-roster-hand-enumerated`: **partially advanced** (SA429). `scripts/workspace_packages.py` exports the coordinated-release list as shell or JSON from each roster entry's `release_order`; the publish workflow, published-release check, publish helper, publish script and installed-wheel provisioner read it, and a roster test rejects a literal list at a migrated station. `ci.yml`, `e2e.yml` and `install_global.sh` stay on the pending list for SA430, and the line-pinned kit suppressions wait for SA431, so the finding remains open.
- 2026-11-17 — `package-roster-hand-enumerated`: **advanced** (SA430). The hosted CI lanes and codecov list, the E2E wheelhouse and the global install build read the roster export; the roster guard's pending list is empty, leaving only the line-pinned kit suppressions (SA431) open.
- 2026-11-17 — `package-roster-hand-enumerated`: **resolved** (SA431). The `quickscale_ui` Bandit suppressions are keyed by file and Bandit test ID with a canonical file-scope fingerprint, the checker refuses a line-pinned kit entry, and a shifted kit line needs no re-pin. The release-station lists already read the roster export (SA429, SA430), so Finding 1 closes.
- 2026-11-17 — `process-ledgers-hand-synced`: **resolved, verified** (SA426). `RETAINED_CLOSED_TICKETS` deleted, count pins derived. Roadmap remains the shared coordination file (33/35 commits, 17/17 resolved merges) by design; rejected as a separate candidate.
- 2026-11-17 — `media-ownership-unmodeled`: **still-open** (SA410 partial; SA408 relocated). Silent store recreation removed; durability is now a path heuristic with no mount check, inert under DEBUG in the `quickscale dr` path; SA408's lease is a host-local file. Title retitled "Recovery authority lives on whichever host runs it". Rank 2.
- 2026-11-17 — `tenant-m2m-through-unprotected`: **still-open** (3 tables, detection only). Rank 3.
- 2026-11-17 — `production-local-media-flag`: **accepted, carried** (trigger unverified; SA395 approaching).
- 2026-11-17 — `orgs-kit-dependency`: resolved remains verified (SA422).
- 2026-11-17 — historical resolved IDs (`generated-contract-adoption-unverified`, `cli-headless-gap`, `apply-resume-unbound-intent`, `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`): **remain resolved**; SA411 strengthened the update seam (journal v2, closed keys) without touching seal/guard.
- 2026-11-17 — watchlist: all 42 prior items carried with evaluations; `ui-contract-not-kit-surface-bound` trigger fired (stays below cut); `recovery-deletion-no-shared-exclusion` partially addressed (same-host) with the cross-host remainder folded into `media-ownership-unmodeled`; `managed-output-set-hand-enumerated` improved 6 → 5 sites. New: `shell-slot-set-open`, `prose-only-marker-sticky`, `redaction-policy-three-copies`, `package-proof-reads-core-pin-only`. Retired: none.
- 2026-11-17 — prior red flags: none; none now. Prior questions: no operator answers supplied; carried in revised form.
- 2026-11-17 — reconciliation counts: prior live **3 open + 4 resolved-pending-verification** → **4 resolved verified** (contract identity, kit wiring, log redaction, process ledgers), **1 regressed** (package roster, narrowed), **2 still-open**, **0 new findings**; 1 accepted carried; 42 watchlist carried + 4 new; 0 red flags. Ranked total: **3**.
- 2026-11-17 — `env-retirement-no-generic-refusal`: **resolved** (SA434). Generated settings call `require_no_retired_env_vars(BASE_DIR)` from the runtime settings facade; the ENV rename map rewrites `QUICKSCALE_*` to `QS_*` and a QuickScale-owned `_DATABASE_` name to `_DB_`, with an explicit entry only for the backups URL family, whose two old spellings merge into one current name, and the unprefixed runtime-role names derived by the same prefix and marker rules. A leftover name in the environment or the project `.env` fails settings load and names its replacement; `DATABASE_URL` stays exempt, and a retired module setting stays with its module's own check.
- 2026-11-17 — `media-ownership-unmodeled`: **partially advanced** (SA437, in-place restore). A database restore reads the target's registered database purge history before `pg_restore` and re-applies every recorded purge through its owning module's registered re-applier inside the same lifecycle lease; a purge with no database history, a pending intent, or an unreadable history still refuses. Media sync keeps its refusal, and the lease remains host-local (SA442) with backup-carried history (SA443) and the file-journal retirement (SA444) still open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA442, database advisory lock). The purge/restore/media-sync exclusion is now a PostgreSQL session advisory lock on the target database, acquired over the direct privileged connection; a purge on one host blocks a restore on another, two host spellings of one database take one lock, and a file lease from an earlier release still blocks during the transition. `restore-lock-local-host` is resolved by the same change. The file purge journal remains, so the finding stays open for SA444.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA443a, capture-carried history). A capture reads the source database's registered purge history and stores every record with a non-secret source database identity in the artifact metadata; an unreadable history refuses the capture, and an artifact that records no capture-time state refuses reuse instead of being relabeled with resume-time values. The cross-database restore union (SA443b) and the file-journal retirement (SA444) remain open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA443b, cross-database restore union). A restore into a different database reads the target's, the artifact's and the source database's current purge history over a declared read-only source connection and re-applies the union; an unreachable, unreadable or unresolvable source history refuses before the target is replaced. The file-journal retirement (SA444a/b) remains open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **resolved** (SA444b). The file journal, its location check and `QS_PURGE_AUTHORITY_DIRECTORY`/`QS_ALLOW_LOCAL_PURGE_AUTHORITY` are retired; the generated settings refuse either retired name at startup, and an existing journal imports once through `quickscale_orgs_import_journal_history --directory`. The database purge-history table is the sole authority for restore and media sync, including a recorded file-effects completion, and the private legacy reader serves only the import. Ranked total: **1 open**.

### Wave-B re-audit — 2026-11-18, fbe6bda9 (v12, clean tree)

- 2026-11-18 — `media-ownership-unmodeled`: **resolved, verified** (SA436–SA444b). Fix-regression: the host-local mechanism is removed (no restore path reads a file journal; the retired names refuse at startup); fail-closed history reads and the advisory lease are preserved. The authority's failure domain moved into the target database, and that residual is reported as the new `purge-history-shares-database-fate`. The fix also minted a dump-excluded, migration-reconciled table (`history-table-migration-hand-list`).
- 2026-11-18 — `package-roster-hand-enumerated`: **resolved, verified** (SA429–SA431). The release path reads the roster export. The guard's own station list is hand-kept, and `make build`, `ci.yml:823` and `publish.sh:251` remain outside it, as do 3 wheel-rewrite rules across 5 stations. These do not mis-publish silently, so the finding is not reopened; they are tracked as `roster-guard-station-list-open`. SA431's unbounded file-scoped suppressions are tracked as `kit-bandit-suppressions-unbounded`.
- 2026-11-18 — `purge-history-shares-database-fate`: **new open** (rank 1).
- 2026-11-18 — `tenant-m2m-through-unprotected`: **still-open** (rank 2; anchors re-verified, no delta).
- 2026-11-18 — `production-local-media-flag`: **accepted, carried** (trigger not evidenced).
- 2026-11-18 — `env-retirement-no-generic-refusal`: **resolved remains verified** (SA434; 3 hand lists, 7 entries, flat).
- 2026-11-18 — `recovery-deletion-no-shared-exclusion`: **retired**. The lease half is resolved by SA442, the history half by the database history (SA444b); what is left is Finding 1.
- 2026-11-18 — `restore-lock-local-host`: resolved remains verified (SA442).
- 2026-11-18 — historical resolved IDs (`contract-step-identity-unbound`, `kit-runtime-in-user-owned-files`, `log-redaction-absent`, `process-ledgers-hand-synced`, `orgs-kit-dependency`, `generated-contract-adoption-unverified`, `cli-headless-gap`, `apply-resume-unbound-intent`, `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`): **remain resolved**; the delta did not touch their seams, except SA432, which hardened redaction.
- 2026-11-18 — watchlist: 41 prior items carried with evaluations (growth noted on `prose-only-marker-sticky` 3 → 9, `core-holds-module-vocabulary`, `redaction-policy-three-copies`; consequence widened on `restore-outcome-not-durable`); 1 retired; 6 new (`history-table-migration-hand-list`, `roster-guard-station-list-open`, `kit-bandit-suppressions-unbounded`, `kit-controls-no-describedby`, `kit-a11y-tests-not-in-ci`, `htmx-swap-live-focus-unowned`).
- 2026-11-18 — `frontend-interaction-a11y`: examined fully (third run); `runs_sampled` reset.
- 2026-11-18 — evidence corrections: the prior "adoption steps by class" were step-class counts (adoption entries at `68d55acb`: 209/30/10/3); the prior `quickscale_ui` importer count (59) was not reproducible (15 by the import-statement method); the prior index listed `resolved` items, which v12 keeps in this log only.
- 2026-11-18 — prior red flags: none; none now. Prior questions: the journal-volume question is obsolete; the N2-schedule question is retired with the roster finding; the uploads question is carried; two new questions added.
- 2026-11-18 — reconciliation counts: prior live **1 open + 2 resolved-pending-verification** → **2 resolved verified**, **1 still-open**, **0 regressed**, **1 new**; 1 accepted carried; 41 watchlist carried + 6 new, 1 retired; 0 red flags. Ranked total: **2**.
- 2026-11-18 (post-delivery) — `purge-history-shares-database-fate`: **partially advanced** (SA450). A cross-database restore now accepts an explicit, typed `--source-lost <recorded source database>` acknowledgement on the backups restore command and `quickscale dr execute --database`; the value must match the artifact's recorded source database name, the source read is skipped, the target's and artifact's history are applied, and the report states that purges completed on the source after the capture cannot be re-applied. A mismatched name, a same-database restore, or a missing capture identity refuses; a declared `QS_BACKUPS_SOURCE_DB_URL` is ignored, and the restored artifact's metadata records the acknowledgement. The retained-report union and its isolated drill remained SA451 at that point, so the finding stayed open at rank 1 and its detection signal was unchanged.
- 2026-11-18 (post-delivery) — `purge-history-shares-database-fate`: **partially advanced** (SA451). The restore decision now reads `source_purge_history` from every retained snapshot report whose recorded `(engine, host, port, name)` matches the restored artifact, unions those histories with the target's, the restored artifact's and, for a copy, the source's, and re-applies the union before and after `pg_restore`. An unreadable retained report refuses. The orgs acceptance drill restores an older report into a target with no history row or tombstone, and the newer report supplies the only purge record. The window narrows to purges completed after the newest retained capture; option 1 remains with the SA339 watch, so the finding stays open at rank 1 and its detection signal is unchanged.
- 2026-11-18 — `restore-outcome-not-durable`: **addressed** (SA452). The durable replay-pending marker and the orgs deploy-blocking check close the "nothing detects that" half; a replica already serving still needs the next deploy or restart.
- 2026-11-18 — watchlist: `history-table-migration-hand-list` trigger evaluated (SA452). Its appended `0004_organizationpurgehistory_replay_pending` is a history-table migration and joins the 3-entry hand list and its substring-scan test; the non-history-migration-between-history-migrations hazard did not fire. The hand-maintained list remains the watch.

### Wave-C re-audit (SA458) — 2026-11-18, c0fbb0d5 (v12, clean tree)

- 2026-11-18 — `purge-history-shares-database-fate`: **still-open; SA451 relocated, not narrowed.** The retained-report union reads the `default` (target) catalog (`_restore.py:374-381`, `_report.py:77-108`, backups `iter_retained_snapshots`). After a database loss that catalog holds no reports of the lost source, so the window remains "purges after the restored capture". The SA451 drill simulates a surviving catalog. The runbook's "newest retained capture" wording overstates the protection. SA450 is verified sound. Confidence Medium → High; rank 1 unchanged.
- 2026-11-18 — `tenant-m2m-through-unprotected`: **still-open** (no delta; rank 2).
- 2026-11-18 — `restore-outcome-not-durable`: **verified addressed** (SA452 marker + deploy check); carried for the already-serving-replica half.
- 2026-11-18 — `production-local-media-flag`: **accepted, carried** (trigger not evidenced).
- 2026-11-18 — watchlist: 3 new (`env-replacement-parsed-from-prose`, `e2e-wheel-input-hand-list`, `history-table-sentinel-row`); all carried items evaluated. Growth noted on `core-holds-module-vocabulary` (rule-37 string sites 10 → 12) and `prose-only-marker-sticky` (10 → 14). None fired.
- 2026-11-18 — the prior red flags and the resolved IDs remain as logged; the delta did not touch the resolved seams except DR, which was re-checked above.
- 2026-11-18 — questions: the volume-backup and erasure-obligation questions are carried, and both still move Finding 1. The uploads question is carried.
- 2026-11-18 — reconciliation counts: **2 still-open**, **0 resolved**, **0 regressed** (1 claimed narrowing reversed), **0 new findings**; 1 accepted carried; watchlist +3. Red flags: 0. Ranked total: **2**.

### Wave-D reconciliation — 2026-11-19

- 2026-11-19 — `purge-history-shares-database-fate`: **partially advanced** (SA468). The source-lost warning, the restored artifact's durable `source_lost_acknowledgement` record and the Railway operations runbook now name the window the restore cannot cover: the newest readable same-source retained capture when it was captured after the restored recovery point, otherwise the restored capture. A retained capture with a missing or unreadable time does not narrow the window. An isolated replacement-target drill restores into a migrated database with no retained report and reports the restored-capture limit; the surviving-catalog drill reports the narrowed window. Option 1 remains with the SA339 watch, so the finding stays open at rank 1.

### Wave-D re-audit (SA471) — 2026-11-19, f7b918cc (v12, clean tree)

- 2026-11-19 — `purge-history-shares-database-fate`: **accepted** (decision: `decisions.md` "Disaster recovery policy", added in `6f6a50e1`; roadmap "The recovery window documented by SA468 is accepted"). SA468 containment verified: the window warning, the durable `source_lost_acknowledgement` record, the runbook and the empty-target drill. Revocation trigger: a recorded erasure obligation, or a deployment needing a shorter window.
- 2026-11-19 — `tenant-m2m-through-unprotected`: **still-open** (no delta to the anchors; rank 1).
- 2026-11-19 — `preserved-table-migration-state-hand-coded`: **new open** (rank 2). It supersedes watchlist `history-table-migration-hand-list`, whose trigger fired in a new shape: SA470 added a second dump-excluded table with an ungated inline reconciliation for `0005`.
- 2026-11-19 — `history-table-migration-hand-list`: **superseded** (by `preserved-table-migration-state-hand-coded`).
- 2026-11-19 — `restore-outcome-not-durable`: **carried, further addressed** (SA469/SA470 proven-outcome clear); the already-serving-replica half remains.
- 2026-11-19 — `production-local-media-flag`: **accepted, carried** (trigger not evidenced).
- 2026-11-19 — watchlist: 2 new (`restore-attempt-outcome-untyped`, `purge-port-hook-surface-growth`); 1 superseded; all carried items evaluated. `migration-release-unlisted-label-state` amplified by the new finding. None fired.
- 2026-11-19 — fix-regression audit: SA469/SA470 removed the "a failed `pg_restore` wedges deploy with no safe exit" mechanism without relocating it: ambiguous outcomes still block, and fail-closed reads and the lease are preserved. It minted the second preserved table (Finding 2) and an untyped outcome field (watchlist). SA463 and SA465 add derived gates with no hand list. SA464 widens an open-world matcher. SA460–SA462, SA466 and SA467 are tickets and docs, with no structural commitment.
- 2026-11-19 — resolved IDs remain as logged; the delta did not touch their seams except DR, which was re-checked above. Prior red flags: none; none now.
- 2026-11-19 — questions: the erasure-obligation question was answered by the DR policy (no obligation; recoverability first) and the volume-backup question is retired; the uploads question is carried; one new MIG question.
- 2026-11-19 — reconciliation counts: **1 still-open**, **0 resolved**, **0 regressed**, **1 new**, **1 moved to accepted**; 2 accepted in total; watchlist +2, −1 superseded. Red flags: 0. Ranked total: **2**.

### Independent full pass — 2026-11-19, 48fced77 (v12, clean tree; built from scratch, then merged with the prior deliverable)

- 2026-11-19 — mode: the invoker asked for a full independent review. Four lens-group workers plus a measurement worker read the code cold, and the findings were judged before the prior deliverable was opened. The prior items were then re-verified and reconciled below.
- 2026-11-19 — fix-regression audit, `d697d8c5` SA479 (finalize restore on the verified lease session):
  - **Removed:** a lost lease is now detected at the marker clear, a fail-safe improvement.
  - **Relocated, not removed:** the hook-growth mechanism. The port grew 8 → 10 hooks (`clear_on_lease`, `mark_on_lease`), and core keeps a legacy-lease branch beside each.
  - **Minted:** `orgs/_restore_lease.py` (196 lines), a new orgs-side station.
  - Sound decisions are preserved. The parent root is open as `recovery-lifecycle-protocol-unowned`.
- 2026-11-19 — `tenant-m2m-through-unprotected`: **still-open** (anchors re-verified; not surfaced by the independent trust sweep and merged from the prior deliverable).
- 2026-11-19 — `preserved-table-migration-state-hand-coded`: **superseded** by `recovery-lifecycle-protocol-unowned` (shared root; `_purge_history.py:66-82` hand lists re-verified; SA473 option 2 remains its slice).
- 2026-11-19 — `recovery-lifecycle-protocol-unowned`: **new** (rank 1).
- 2026-11-19 — `upgrade-path-manual-ledger`: **new** (rank 2), **promoted** from `adoption-ledger-per-commit`. The watch item is superseded: its growth (140 → 141) continued, and the independent pass found the root passes the §0 gates.
- 2026-11-19 — `parity-gates-instead-of-single-source`: **new** (rank 3).
- 2026-11-19 — `privilege-mode-multi-decider`: **new** (rank 4).
- 2026-11-19 — `operator-authority-multi-path`: **new** (rank 5), **promoted** from `admin-tenant-authority`, which is superseded. The promotion rests on the wider root (4 paths) and on the contradiction with `decisions.md:177`; the original delegated-staff trigger remains unverified.
- 2026-11-19 — `async-work-has-no-owner`: **new** (rank 7).
- 2026-11-19 — `purge-port-hook-surface-growth`: **promoted** (trigger fired: a ninth and tenth hook in SA479). Superseded by `recovery-lifecycle-protocol-unowned`.
- 2026-11-19 — `restore-attempt-outcome-untyped`, `two-filesystem-lock-implementations`: **superseded** by `recovery-lifecycle-protocol-unowned`. Lock mechanisms are now censused at 7, with 4 staleness models.
- 2026-11-19 — `core-holds-module-vocabulary`: **carried** (growth; rule-37 exception tables 31 → 46 since 2026-10-15). Not promoted, because the team decision of 2026-11-17 (option (c)) stands.
- 2026-11-19 — `apply-state-dual-owner` (resolved): **resolved remains**, since `state.yml` is still the sole owner. The legacy-config relay is a new watch item, `module-tracking-relayed-through-legacy-config`.
- 2026-11-19 — new watchlist: `module-tracking-relayed-through-legacy-config`, `apply-step-ids-persisted-positional`, `core-import-cycle-carriers`, `runtime-facade-surface-growth`, `backup-policy-restated`, `transport-store-retention-unowned`, `namespace-dual-spelling`.
- 2026-11-19 — accepted: `purge-history-shares-database-fate` and `production-local-media-flag`, both with **revocation not fired**.
- 2026-11-19 — all other watch items: **carried**, trigger not fired; the delta did not touch their seams.
- 2026-11-19 — red flags: prior none. New: 2 (lockfile optional in the generated build; media public by URL).
- 2026-11-19 — reconciliation counts: **1 still-open**, **0 resolved**, **0 regressed**, **6 new** (2 by promotion), **1 superseded finding**, 4 watch items superseded or promoted, and 7 new watch items. Ranked total: **7**.
