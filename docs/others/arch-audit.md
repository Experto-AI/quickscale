Audited: f7b918cc6044433d9b2f0a047e52aea3971a802a (v90) · 2026-11-19 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI and runtime library. Twelve first-party modules are embedded into generated projects by git subtree, and four distributions release in lockstep. Generated projects are Django/PostgreSQL 18 apps on the UI kit, documented as one Railway service plus PostgreSQL. There are two deployment realities: (A) the maintainer/release toolchain and (B) the generated application. In B, persistence is PostgreSQL rows, local/S3 media and private backup storage. Since this delta there are **two dump-excluded orgs tables**: `OrganizationPurgeHistory` (with the restore-level replay-pending row) and the new `OrganizationRestoreAttempt` (SA470). A target-database advisory lock excludes purge, restore, media sync and now the operator reconcile/clear from each other. The configuration axes are unchanged. This is a single-maintainer repository delivered as three parallel AI tracks. This pass is **SA471, the architecture re-audit after wave D** (SA460–SA470). **Growth direction:** SA472 (schedule) → SA448 → SA395/SA396 (migrate experto-ai-web and bap-web) → SA397 release → the unscheduled MIG release (one new `0001_initial` per module under a `qs_` label; sites move by script or by backup-and-restore). Scope: the fix-regression audit of SA460–SA470, re-verification of every prior ID, and new commitments in the delta. Leaf business logic was sampled.

Method: a single agent did the whole pass with no sub-agents (the runtime offers them; the main agent chose not to delegate on a delta this size, so no cold verifier ran). The main agent re-read every ranked anchor at HEAD.

### Snapshot and evidence basis

HEAD is as in the header. The tree was clean at start, and no untracked input was read. The only repository write is this deliverable. Nothing was run: no tests, generators, installs, migrations, services or network calls.

### Declared architecture

Unchanged from the prior pass, with these wave-D additions:
- **Disaster recovery policy** (`decisions.md`, recorded 2026-11-18 in `6f6a50e1`): restoring after total database loss is the primary requirement. An acknowledged lost-source restore MAY bring back organizations purged after the recovery point; the operator MUST be told; a separate per-purge copy is optional; recovery plans MUST include a capture after each completed purge.
- **Interrupted restore recovery** (`decisions.md`): an operator-run tool MAY clear the replay marker under the lifecycle lease only when it proves a safe rollback or a full completion; ambiguous outcomes keep deployment blocked (SA469/SA470).
- Paged collections end their ordering on a unique key, enforced by a discovered contract test (SA465).
- A runtime change under a shipped module's `src/` needs contract-adoption evidence (SA463).

### Quality scenarios

| Stimulus | Boundary | Required response / measure | Source · competing quality |
|---|---|---|---|
| Lose the production database; restore an older report | Replacement DB, backup storage | Restore succeeds; the operator is told the window it cannot cover; RPO set by the plan's schedule | DR policy · recoverability over erasure (decided) |
| `pg_restore` exits non-zero after its transaction may have committed | Target DB, replay marker, attempt evidence | Deploy stays blocked until evidence proves rollback or completion; never cleared on ambiguity | Interrupted-restore policy, SA469 · availability vs. erasure |
| Restore an archive from before a dump-excluded table's migration | Preserved tables, restored `django_migrations` | Forward `migrate` neither re-creates a preserved table nor skips a missing one | SA452/SA470 · restore speed vs. schema correctness |
| MIG re-freeze of orgs migrations | Hand-coded migration names and the `quickscale_orgs` label | Restores of pre- and post-freeze archives still reconcile | naming plan · one-shot migration vs. restore compatibility |

### Boundary map (changes since the prior pass)

| Edge | Kind | Invariant owner | Assumption |
|---|---|---|---|
| DR engine → orgs attempt hooks (`begin`/`finish`/`complete_restore_attempt`) | durable shared state | orgs `_restore_reconciliation.py:212-318`, registered through core `register_purge_history_table` | Hooks are no-ops on a pre-0005 target (no table) |
| Commit probe | shared state in a table the archive replaces | orgs `_write_probe` → a `django_migrations` row under the reserved app `quickscale_restore_probe` | `pg_restore --clean --single-transaction` drops and recreates that table, so a surviving probe proves rollback; checked against the archive's table list first |
| Operator → `quickscale_orgs_reconcile_restore` | administrative path | orgs `reconcile_restore` + `_reconciliation_clear.py` under `lifecycle_operation_lease` | Clears only when the whole attempt chain is proven rolled back or completed |
| Preserved tables vs. restored recorder | schema state | `_purge_history.prepare_organization_purge_history_restore` | **Two stations:** a gated hand list for the history table and an inline, ungated block for the attempt table (Finding 2) |

**Critical path.** `quickscale_backups_restore <id> --confirm …`: resolve history → barrier decision → `begin_restore_attempt` (evidence row + probe) → mark replay pending → `pg_restore` in the lease → prepare preserved tables against the restored recorder → migrate → re-apply → `complete_restore_attempt` → clear marker and attempt chain → release lock.

**Failure branch.** `pg_restore` fails or the process dies: `finish_restore_attempt` classifies from the probe (`rolled_back` / `committed` / `unknown` / `not_started`); a process death leaves `started`, which the clear treats as a blocker. The deploy check (E005) refuses until a retry or the operator's proven clear. Walked in source; credited (Sound decision 1).

**Lifecycle transition.** An archive captured before 0005 restored into a target at 0005: the inline block keeps the recorder row because the preserved table survives. A future 0006 altering the attempt table has no station (Finding 2).

### Measurements and history

Filter: merges excluded; docs/CHANGELOG/roadmap/tests excluded from the product-code count. History for this delta is thin (22 commits), so churn and coupling rankings were not recomputed.
- **Delta** `c0fbb0d5..HEAD`: 22 non-merge commits and 10 merges. 13 change product or gate code; 9 are roadmap, audit or closeout housekeeping (≈41%).
- **Largest product additions:** orgs `_restore_reconciliation.py` +822, core `_restore.py` ±426, core `purge_authority.py` ±333, `_settings_defaults.py` +480 (gate), `_vintage_classes.py` ±351 (gate).
- **Census:** orgs migrations 4 → **5** (0005); dump-excluded tables 1 → **2**; preserved-table migration reconciliation stations 1 → **2** (1 gated); purge-history port hooks per registration 5 → **8** (one registrant, orgs); contract steps 132 → **140**; `prose_only` markers 14 → 14; `RULE_37_ALLOWED_STRING_SITES` unchanged; tenant M2M through tables 3, unchanged.

**Delta classification:** 13 closeouts (SA460–SA470, SA465 and SA466 in two commits each), each mapped to its roadmap slice, and 9 roadmap/audit housekeeping commits. `6f6a50e1` ("refactor: update roadmap …") also adds the binding DR and interrupted-restore policies to `decisions.md`; that is a policy change under a housekeeping-shaped message and is read in full here, since it moves Finding 1 of the prior pass to accepted. No other commit is unlabeled-behavioral.

### Coverage and residual risk

**Read in full:** `_restore_reconciliation.py:1-320` and its outcome vocabulary, `_purge_history.py:1-140` and `:280-330`, migration 0005, the `OrganizationRestoreAttempt` model, the history-migration scan test (`test_restore_replay_acceptance.py:1020-1036`), the `test_migrations.py` diff, the DR and interrupted-restore decisions, the roadmap's decision and deferred tables.
**Sampled:** `_purge_authority_registration.py`, `_recorded_purge_registry.py`, the SA463 `_vintage_module_runtime.py` header, the SA464 `_settings_defaults.py` header, the SA465 ordering contract header, the SA468 runbook lines, and the `source_lost_acknowledgement` record.
**Skipped:** SA467 form-view bodies, SA461/SA462 template edits, kit/frontend (no structural delta), and test bodies other than those named.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XV, XVI, XVIII, XIX, XX, XXI · inert: none · unassessed: XIV (no volume change), XVII live economics, live recovery evidence · archetypes: generator, CLI, library, trusted module host, monorepo, generated tenant service, server-rendered frontend · finding lenses: I, II, XIX.`

Out-of-repo unknowns: whether any live project installs the backups engine, and the env vars on the two sites. Claims needing runtime confirmation: that `pg_restore --clean --single-transaction` always replaces `django_migrations` under the exact relation the probe checks (SA469's drill covers this in an isolated database; not re-run here), and Django's behavior when a preserved table's migration is unrecorded (Finding 2). This pass does not establish incident frequency, and the units sampled here carry their prior `complete` state on unchanged inputs.

## Enforcement census

Rows unchanged from the prior pass are carried and not repeated: option shape, module import facade, Rule 37 detector, kit ↔ shell wiring, release-station lists, Bandit suppressions, tenant scope, logging redaction, advisory lock, applied state, step identity, kit semantics, retired env names, E2E triggers.

| Invariant | Where enforced | Kind | Trend since last pass |
|---|---|---|---|
| Purge authority after database loss | target-DB history, retained reports, acknowledgement; window reported to the operator (SA468) | structural while the database exists; **accepted** beyond it | Decision recorded; see Accepted commitments |
| Restore marker cleared only on a proven outcome | attempt chain + commit probe + lease-held clear (SA470) | structural | **New** |
| Dump exclusion of preserved tables | core `register_dump_excluded_table` registry → `pg_dump --exclude-table` | structural, derived | +1 table |
| Preserved table vs. restored migration state | `_PURGE_HISTORY_MIGRATIONS` (3) with a substring-scan test; **plus an inline 0005 block with no gate** | gated (open-world) + convention | **1 → 2 stations; the new one ungated** (Finding 2) |
| Paged collections order on a unique key | discovered contract test over shipped modules (SA465) | gated, closed-world | **New** |
| Module runtime changes carry adoption evidence | vintage gate over `quickscale_modules/*/src/` (SA463) | gated, derived | **New** |
| Module settings read without copied defaults | rule 3 AST matcher (SA464) | gated, open-world (documented limits) | Widened |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |
| 2 | `preserved-table-migration-state-hand-coded` | Dump-excluded tables are registered by name, but their migration state is reconciled by hand per table | 6–18 months | Medium | S | two-way door |

Problem statements:
1. Three tenant-to-tenant M2M through tables still have no organization column, RLS or same-org constraint; they are detected, not protected.
2. A restore preserves every dump-excluded table, but which migrations created or altered each one is hand-coded per table in `_purge_history.py`; the second table (SA470) got its own ungated inline station, and MIG will rewrite every name and label those stations hold.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: f7b918cc6044433d9b2f0a047e52aea3971a802a
snapshot_basis: "f7b918cc6044433d9b2f0a047e52aea3971a802a (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: delta-measure, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "SA461/SA462 template-only delta; carried"}
    - {id: frontend-interaction-a11y, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "carried; SA461 landmark fixes are tickets"}
    - {id: extension-config, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: state-trust-recovery, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: gates-build-release, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: lifecycle-recheck, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: f7b918cc6044433d9b2f0a047e52aea3971a802a}
items:
  - {id: tenant-m2m-through-unprotected, status: open, rank: 1, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-19}
  - {id: preserved-table-migration-state-hand-coded, status: open, rank: 2, title: "Dump-excluded tables' migration state is reconciled by hand per table", lenses: [I, XIX], horizon: 6-18 months, confidence: Medium, size: S, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py, quickscale_modules/orgs/tests/test_restore_replay_acceptance.py, quickscale_core/src/quickscale_core/purge_authority.py, quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py], first_seen: 2026-11-18, last_verified: 2026-11-19}
  - {id: purge-history-shares-database-fate, status: accepted, title: "Purge records after the recovery point are lost with the database (DR policy)", last_verified: 2026-11-19}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-19}
  - {id: restore-attempt-outcome-untyped, status: watchlist, last_verified: 2026-11-19}
  - {id: purge-port-hook-surface-growth, status: watchlist, last_verified: 2026-11-19}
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
  - {id: adoption-ledger-per-commit, status: watchlist, last_verified: 2026-11-19}
  - {id: managed-output-set-hand-enumerated, status: watchlist, last_verified: 2026-11-19}
  - {id: extension-mechanism-plurality, status: watchlist, last_verified: 2026-11-19}
  - {id: migration-release-unlisted-label-state, status: watchlist, last_verified: 2026-11-19}
  - {id: core-holds-module-vocabulary, status: watchlist, last_verified: 2026-11-19}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist, last_verified: 2026-11-19}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-19}
  - {id: modules-english-only, status: watchlist, last_verified: 2026-11-19}
  - {id: two-filesystem-lock-implementations, status: watchlist, last_verified: 2026-11-19}
  - {id: ci-provisioning-hand-pins, status: watchlist, last_verified: 2026-11-19}
  - {id: trigger-inputs-legacy-name, status: watchlist, last_verified: 2026-11-19}
  - {id: subscription-status-single-writer, status: watchlist, last_verified: 2026-11-19}
  - {id: release-gate-version-blind, status: watchlist, last_verified: 2026-11-19}
  - {id: node-pin-duplication, status: watchlist, last_verified: 2026-11-19}
  - {id: tenant-removal-coverage, status: watchlist, last_verified: 2026-11-19}
  - {id: admin-tenant-authority, status: watchlist, last_verified: 2026-11-19}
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

### Finding 1: Tenant M2M through tables are unscoped

**ID:** `tenant-m2m-through-unprotected` · **Status:** open, unchanged. Anchors re-verified: there is no diff to the `crm`/`blog` models or `tenancy.py` in `c0fbb0d5..HEAD`; crm still has 2 `ManyToManyField`s and blog has 1. The only registry change adds `OrganizationRestoreAttempt` as `EXCLUDED_REVIEWED` (control-plane), which is correct.

**Rank rationale:** Medium (2) × Medium (2) = **4**, Steep; it outranks Finding 2 on confidence (High). **Horizon:** 6–18 months, at MIG or a new tenant M2M. **Confidence:** High. **Context dependence:** wrong-for-now, generated application.

**Problem, Evidence, Counter-evidence, Steelman, Options:** unchanged; see git history `68d55acb:docs/others/arch-audit.md` (Finding 3) and `ce5933b7` (Finding 6). The preferred fix is still an explicit through model with organization scope, or a database same-org trigger, landed with MIG (roadmap "Deferred and monitored"). **Size:** L · **Reversibility:** one-way door · **Guard:** an isolated cross-org insert fails at the database · **Acceptance check:** the derived registry reports 0 `PENDING_REMEDIATION` through tables · **First step:** choose between the model and the trigger, and extend the derivation to explicit through models.

### Finding 2: Dump-excluded tables are registered by name, but their migration state is reconciled by hand per table

**ID:** `preserved-table-migration-state-hand-coded` · **Status:** open, **new** (promoted from the watchlist item `history-table-migration-hand-list`, which it supersedes; the trigger fired in a new shape, as a second preserved table).

**Rank rationale:** Medium blast radius (2: a restore that has already replaced the database fails its forward `migrate`, so deploy is blocked until a hand fix; no silent corruption is shown) × Medium likelihood (2: MIG rewrites every orgs migration name and the app label, and preserved tables grew 1 → 2 in one wave) = **4**, Linear. Confidence Medium, because the Django failure mode needs runtime confirmation.

**Horizon & trigger:** **6–18 months.** It fires under pressure at the MIG re-freeze (new `0001_initial` under a `qs_` label), or at the first migration that alters `OrganizationRestoreAttempt`. **Context dependence:** wrong-for-now (MIG plus the growing set of restore-preserved tables), in the generated application.

**Problem:** Core derives *which* tables survive a restore from a registry (`register_dump_excluded_table`), but not *which migrations own them*. So each preserved table's recorder reconciliation is hand-written in orgs, and the second one is not covered by the gate that covers the first.

**Evidence (newly established this pass):**
- `_purge_history.py:66-79`: `_PURGE_HISTORY_MIGRATIONS` hard-codes 3 `("quickscale_orgs", "000N_…")` pairs, and `_PURGE_HISTORY_MIGRATION_COLUMNS` maps one column migration by name.
- `_purge_history.py:122-140`: the attempt table gets a separate inline block with a literal `("quickscale_orgs", "0005_organizationrestoreattempt")`. It records the migration when the table is present and deletes the recorder row when it is absent. That is a different rule from the history table's (a column-aware, record-only rule).
- `test_restore_replay_acceptance.py:1020-1036`: the only gate scans migration sources for the substring `organizationpurgehistory`. A future `0006` that alters `OrganizationRestoreAttempt` matches neither the hand list nor the scan.
- `apps.py:340-377`: orgs registers both tables with `register_dump_excluded_table(name)`. The registry takes a table name only (`purge_authority.py:224-244`), so the station that excludes a table and the station that reconciles its schema state are separate and unlinked.
- Census: preserved tables 1 → 2, reconciled migrations 3 → 4, stations 1 → 2 (1 gated), all within `c0fbb0d5..HEAD`.

**Counter-evidence:** Searched for a derived link from registered table → owning migrations (none: the registry takes no migration argument and nothing walks the migration graph for the model), a gate over the 0005 block (only `test_migrations.py:161-182`, a behavior test of that one literal), and a generic preserved-table preparer in core (none; `prepare_restore` is an opaque per-module hook). Credited: dump exclusion itself is derived; both blocks fail closed on an introspection error; SA470's two-way recorder rule for 0005 is correct for a table that is only ever created.

**Why it compounds:** The growth variable is preserved tables × their migrations. Each one needs a model, a migration, a `register_dump_excluded_table` call, a hand entry or inline block in `_purge_history.py`, and a gate update that today exists for only one table. That is 5 stations, one gated. MIG multiplies it: every literal name and the label must change in step, and restores of archives from both sides of the freeze must still reconcile. Built on top: every restore path (in place, cross-database, DR execute, MIG move-by-restore) and the SA470 attempt chain.

**Detection signal:** a forward `migrate` after `pg_restore` failing with "relation already exists" or an `InconsistentMigrationHistory`, while E005 blocks deploy. No incidents are recorded.

**Steelman:** There are two tables and one owning module. The hand list is pinned by a test, and MIG will rewrite all of it once anyway, so a derivation now may be thrown away. Do not fix if MIG's plan drops dump-excluded tables, or if it freezes them into a single migration with an explicit rule.

**Correct shape:** For every table the dump excludes, the set of migrations that create or alter it is derived from one declaration, or from the migration graph, and the restore preparer applies one rule to all of them. A preserved table with no reconciliation rule fails a gate.

**Do-nothing cost:** Each new preserved table or column migration adds a hand station that may go ungated (as 0005 did). At MIG, a missed rename breaks the first move-by-restore after `pg_restore` has already replaced the target.

**Options:**
1. **Registration carries the owning migrations, and one generic preparer reconciles every registered table (S, preferred).** Extend `register_dump_excluded_table` with the model, derive its migrations by walking the orgs migration graph for operations on that model, and replace both blocks with one rule (record when present with the required columns, unrecord when absent). Guard: a test that every registered table has a derived, non-empty migration set. This spends a little generality in core; it is restore-path-only, so there is no new shared fate.
2. **Keep the hand lists, and widen the gate to every registered dump-excluded table (S).** The scan test iterates `registered_dump_excluded_tables()` and each model's lowercase name. This removes the ungated station but keeps the literals MIG must rewrite.
3. **Accept and document until MIG (S).** Record that MIG's re-freeze owns the rewrite, with a MIG-plan acceptance check that restores a pre-freeze archive into a post-freeze target. Revoke on any migration touching a preserved table before MIG.

**Recommendation:** Option 2 now (one test, no product-code risk), then option 1 as part of MIG planning, where the literals have to change anyway.
- **Size:** S · **Reversibility:** two-way door.
- **Guard:** the widened scan (option 2), or the derived-set test (option 1).
- **Acceptance check:** source-checkable: a synthetic `0006` altering `OrganizationRestoreAttempt` fails the gate. Runtime (isolated): restore a pre-0005 archive into a 0005 target and a 0005 archive into a pre-0005 target; forward `migrate` succeeds both ways.
- **First step:** make the scan test iterate the registered dump-excluded tables.

## Change-cost probe

**Add a column to `OrganizationRestoreAttempt` (plausible next SA470 follow-up).** Stations: `models.py`, a new `0006`, the inline block in `_purge_history.py:122-140` (it must become column-aware like the history rule), `_restore_reconciliation.py` readers, and tests. The scan gate does not notice a miss. **Verdict:** Finding 2 evidence (5 stations, 0 gated for the reconciliation step).

**Add a paged collection to a module (SA465 path).** The contract test discovers shipped views; the view must use `StableOrderingFilter` or an `order_by` ending on a unique key, or add a documented exception. That is 1–2 stations, gated. **Verdict:** exonerated.

**Change a shipped module's runtime behavior (SA463 path).** The vintage gate derives the module from the path and requires adoption evidence. **Verdict:** exonerated.

## Fix order and interactions

- Finding 2's option 2 is independent and can land in SA448. Its option 1 belongs in MIG planning, coordinated with `migration-release-unlisted-label-state` and Finding 1's MIG landing; both change orgs-adjacent migrations at the freeze.
- Finding 1 lands with MIG.
- The two are otherwise independent.

## Sound load-bearing decisions

1. **Proven-outcome marker clear** (SA469/SA470): additive per-attempt evidence in a dump-excluded table, a commit probe in the one table `pg_restore` is certain to replace, and a lease-held clear that refuses `started`, `committed`, `unknown`, any unresolved prior attempt, history drift or a live purged organization. Ambiguity keeps deploy blocked, as the decision requires.
2. **The durable replay-pending marker with a deploy-blocking check** (SA452): carried.
3. **Explicit, typed source-lost acknowledgement with a reported window** (SA450/SA468): never implied, it must match the recorded name, and the restore records the window it cannot cover.
4. **Derived dump exclusion** through a core registry: carried; Finding 2 extends it rather than replacing it.
5. **Discovered contract gates** for paging order (SA465) and module runtime adoption (SA463): closed-world over the shipped module tree, with no hand list.

## Accepted commitments

- **`purge-history-shares-database-fate`**: after total database loss, purges completed after the available recovery point may be undone. **Decision:** `decisions.md` "Disaster recovery policy" (added in `6f6a50e1`) and roadmap "Database-loss recovery" / "SA339 … The recovery window documented by SA468 is accepted." **Containment:** the typed acknowledgement, the SA468 warning plus the durable `source_lost_acknowledgement` record (`_restore.py:303`), the runbook's window statement and event-driven capture rule (`railway-operations.md:100`, `:215`), and the SA468 empty-target drill. **Revocation trigger:** a recorded erasure obligation, or a deployment needing a shorter window than its captures give (roadmap "Independent per-purge record" / "Storage-backed snapshot history"). **This pass:** not fired.
- **`production-local-media-flag`**: containment `QS_ALLOW_LOCAL_MEDIA` intact. Revocation trigger (a first real upload, or a second media-bearing project): **not evidenced**; the roadmap asks at SA395 intake.

## Watchlist

New this pass (wave D):
- **`restore-attempt-outcome-untyped`**: `OrganizationRestoreAttempt.outcome` is a free `CharField(32)` with no choices. The vocabulary lives in two frozensets that disagree (`_ATTEMPT_OUTCOMES` omits `completed`, which `_RESOLVED_OUTCOMES` and `complete_restore_attempt` use; `_restore_reconciliation.py:66-70`), and `_ATTEMPT_OUTCOMES` is read by nothing. Transitions are written in three hooks. It is one owner and flat today. Trigger: a second writer of `outcome` (an admin action, MIG export) or a new outcome value.
- **`purge-port-hook-surface-growth`**: `register_purge_history_table` grew from 5 to 8 hooks in this wave (`begin`/`finish`/`complete_restore_attempt`), each with its own validation in `_purge_authority_registration.py`. orgs is the only registrant, so it does not compound yet. Trigger: a second registrant (SA457's "second purge consumer"), or a ninth hook.

Promoted: `history-table-migration-hand-list` → Finding 2 (superseded).

Wave-D trigger evaluations on carried items:
- `history-table-sentinel-row`: **not fired, consumers grew inside orgs.** SA470's reconciliation reads the sentinel by `REPLAY_PENDING_ORGANIZATION_ID`, and the readers still filter it. No consumer outside orgs.
- `restore-outcome-not-durable`: **further addressed** (SA469/SA470 give the outcome durable evidence and a proven clear). Carried only for the already-serving-replica half.
- `core-holds-module-vocabulary`: **not fired.** `RULE_37_ALLOWED_STRING_SITES` is unchanged. The new core `_recorded_purge_registry.py` speaks "organization" as a registered column parameter (`organization_column`), not as an orgs name. The coherence audit's hand-off (widening to `dr_engine`) is carried here.
- `test-settings-default-copies`: **not fired;** SA464 widened rule 3's matcher to conditional fallbacks, with documented false-negative limits.
- `prose-only-marker-sticky`: not fired (14 → 14).
- `adoption-ledger-per-commit`: growth (132 → 140 top-level steps), not fired.
- `migration-release-unlisted-label-state`: **amplified** by Finding 2 (more hard-coded `quickscale_orgs` literals); not fired, since MIG is unscheduled.
- `two-filesystem-lock-implementations`, `session-advisory-lock-pooling`: not fired; the SA470 clear uses the existing advisory lease.
- Every other carried item: no delta touched its seam; not fired. The full carried list and its prior evaluations are in the prior deliverable (`git show f7b918cc:docs/others/arch-audit.md`, "Watchlist").

## Rejected candidates

- `restore-probe-in-django-migrations` (SA469): writing a probe row into Django's recorder looks like abuse of a framework table. It is killed by the steelman: it is the one relation every archive replaces inside the single transaction; the host checks the archive's table list first; the app label is reserved, and the clear removes validated probes. Any other relation would need to be added to every archive.
- `sa464-settings-matcher-open-world`: an open-world AST matcher with stated limits, and no shipped module uses the uncovered shapes. This is a gate quality issue, not a structural one; it stays under `test-settings-default-copies`.
- `sa467-prg-redirect`, `sa466-notification-status`: forms behavior fixes inside the existing view shape; tickets.
- `sa462-admin-template-single-source`: removes a duplicate. It is sound and mints no station.
- Carried rejections from prior passes stand; their killers have not changed.

## Questions that would change the ranking

- Will MIG keep dump-excluded tables, and will it freeze them into their own migration? "No preserved tables after MIG" demotes Finding 2 to the watchlist.
- Does experto-ai-web store uploads (`production-local-media-flag`)? Asked at SA395 intake.
- Prior question answered: "Is any erasure obligation attached to purge?" No obligation is recorded, and the DR policy now chooses recoverability. Effect: Finding 1 of the prior pass became accepted. The volume-backup question is retired as obsolete under that policy.

## Red flags (out of scope — fix now)

None.

## Coherence hand-offs

- `_ATTEMPT_OUTCOMES` and `_RESOLVED_OUTCOMES` disagree on `completed`, and the former has no reader (`_restore_reconciliation.py:66-70`).
- The history-table and attempt-table recorder rules differ (record-only and column-aware, versus two-way) for the same "preserved table" role (`_purge_history.py:66-140`). The structural root is Finding 2.
- Carried from the prior pass: `auth.js` timer and `window.confirm`; the inline-styled VIEW-AS banner; the roster schema validated twice; `reapply_organization_purges` driving private command methods; `frontend_resources` parsed with no consumer.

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
