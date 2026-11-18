Audited: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f (v90) · 2026-11-18 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI and runtime library with twelve first-party modules embedded into generated projects by git subtree, plus four lockstep distributions (`quickscale-core`, `quickscale-cli`, `quickscale`, `quickscale-ui`). Generated projects are Django/PostgreSQL 18 apps on the UI kit, documented as one Railway service plus PostgreSQL. Two deployment realities: (A) the maintainer/release toolchain and (B) the generated application. Persistence in A is local YAML generator state; in B it is PostgreSQL rows, local/S3 media, private backups and, since wave B, the **database purge-history table** (`quickscale_orgs.OrganizationPurgeHistory`), which every dump excludes and every capture copies into artifact metadata, plus a target-database PostgreSQL advisory lock for purge/restore/media-sync exclusion. Configuration axes are unchanged. Single-maintainer repository delivered as three parallel AI tracks. This pass is the re-audit after **wave B** (SA429–SA444b) at the request of the invoker. **Growth direction:** SA449 → SA448 → SA441 (quality checks), then SA395/SA396 (migrate experto-ai-web and bap-web onto the kit), then the unscheduled migration release (MIG: `qs_` labels, one new `0001_initial` per module; downstream sites move by script or backup-and-restore). Scope: fix-regression audit of every wave-B remediation, re-verification of every prior ID, new commitments in the delta, and the third (full) run of the kit interaction/accessibility unit. Leaf business logic is sampled.

Method: the main agent read the purge-history/DR seam itself; two parallel workers enumerated (kit interaction/accessibility; release stations, gates, contract ledger, measurements and delta classification). Gates, steelmen, ranks and statuses were decided centrally, and the main agent re-read every ranked anchor and the key worker anchors (`Makefile:1586-1592`, `ci.yml:823`, `publish.sh:251`, `test_workspace_packages.py:16`). No separate cold verifier ran. Scratch ledgers live outside the repository.

### Snapshot and evidence basis

HEAD as in the header; the tree was clean at start and end, no untracked input was read. The only repository write is this deliverable; the prior file's SHA-256 was `53db380e463600199964ea52e355f6e3acecb7f79a64e84b2a72cb283bef88b8`. The prior file had been edited after its audit by wave-B closeouts (its index carried `resolved` items, which the v12 index does not list); this pass regenerates it. No tests, generators, installs, migrations, services or network calls were run, apart from one throwaway Django form-render probe by the kit worker in scratch space.

### Declared architecture

Unchanged from the prior pass, with wave-B additions:
- the target-database purge-history table is the sole purge authority; core never names it and learns it through `register_purge_history_table` (reader, re-applier, pre-migration preparer) and `register_recorded_purge_table` (tombstones);
- "a purge is never undone by a restore": a restore re-applies the union of the target's history, the artifact's captured history and, for a cross-database restore, the source database's current history (`roadmap.md:75`, user decision 2026-11-17);
- every release station reads the workspace-roster export (SA429/SA430); kit Bandit suppressions are keyed by file and test ID (SA431);
- every generated LOGGING handler lists the redaction filter (SA432); retired env names refuse at settings load (SA434).

### Quality scenarios

| Stimulus | Boundary | Required response / measure | Source · competing quality |
|---|---|---|---|
| Restore an older recovery point in place or into a copy | Target history, artifact metadata, source DB | No purged organization returns; unreadable history refuses | `roadmap.md:75` · erasure continuity vs. availability |
| Lose the production database, restore from backup storage | Replacement DB, snapshot reports | Purged organizations stay absent, or the restore refuses with a documented path; RPO/RTO unknown | backups README/ops doc (no target) · erasure vs. recoverability |
| Migration release restores old archives into new labels | Migration recorder, dump-excluded table | Restore + migrate completes without hand edits | MIG decision · freeze vs. upgrade reach |
| Migrate an SPA-era site onto the kit (SA395) | User-owned forms/templates | Forms keep accessible labels/errors; target unknown | SA395 · speed vs. accessibility |

### Boundary map (changes since the prior pass)

| Edge | Kind | Invariant owner | Assumption |
|---|---|---|---|
| Purge → history row | shared state | orgs `_purge_support.py` (same transaction as deletion) | Row lives in the database it protects |
| Capture → artifact metadata | persisted payload | core `_metadata._collect_source_purge_history` | Copy is as of capture; purge triggers no capture |
| Restore → union → re-apply | authority/effect | core `_restore.py:316-470`, orgs `reapply_organization_purges` | Identity `(engine, host, port, name)` decides in-place vs. copy |
| pg_restore → preserved table → migrate | build/config | orgs `prepare_organization_purge_history_restore` | Hand list `_PURGE_HISTORY_MIGRATIONS` matches the table's migrations |
| Roster → release stations | build | `workspace_packages.py` export; guard over 8 listed stations | Stations outside the guard list are unchecked |

**Critical path.** `quickscale_backups_restore --snapshot-id … --confirm …`: resolve cross-database history (`_cross_database.py:267`), first barrier decision, guarded connection, then inside the advisory lease: second decision, `pg_restore`, `prepare_recorded_purge_history`, forward migration, source re-read, `reapply_recorded_purges`, metadata persist.

**Failure branch.** (a) The process dies after `pg_restore` and before re-application: the preserved history row survives, the purged organization is back in the restored rows, and nothing at startup compares history with live organizations (consumers of `OrganizationPurgeHistory` are only the purge, the registration and the import). Re-running the restore repairs it. (b) The production database is lost: see Finding 1.

### Measurements and history

Filter: no merges, commits touching more than 30 files dropped, docs/CHANGELOG/roadmap/lockfiles/tests excluded from churn. One author identity; no subtree splits in the delta.
- **Delta** `68d55acb..HEAD` (since 2026-11-17 12:00): 44–45 non-merge commits (the worker counted one more, `9cef6d66`), 26 merges. 19–23 change product code; 21–22 are docs/roadmap only (≈48%).
- **Churn leaders (product code):** `dr_engine/_restore.py` (4 commits), `project_contract.yml` (4), `rules_identity.py`, `_metadata.py`, `adapter.py` (3 each). By lines: `_cross_database.py` +581 (new), `_purge_history.py` +561 (new), `purge_authority.py` +474, `purge_barrier.py` −392/+, `runtime/purge_authority.py` −314/+.
- **Contract ledger:** 126 → **130** top-level steps (6 new, 2 deleted, including `sa410-purge-authority-location` with no successor); step classes manual 91 → 92, informational 22, package 10 → 13, managed 3; adoption entries 252 → 258; reissued IDs 37 → 38; `prose_only` markers **3 → 9**. (Correction: the prior pass's "adoption steps by class" were step-class counts; adoption entries at `68d55acb` split 209/30/10/3.)
- **Exception lists:** Bandit suppressions 25 → **15** (SA431, file-scoped, unbounded match count); secret-scan 18 → 18; Rule 37 gained a sixth table `RULE_37_ALLOWED_STRING_SITES` (12 → 10 entries over the delta); retired-env map keeps 3 hand lists (7 entries).
- **Fan-in:** non-test files importing `quickscale_core.runtime` 77 → 79 (method differs from the prior 78); `runtime/` 3,832 → 3,946 lines. The prior `quickscale_ui` importer count (59) was not reproducible; the worker's method gives 15 → 15.
- **Census:** 22 tenant models; module migrations 16 → **18** (orgs `0002`, `0003`); 3 tenant M2M through tables, unprotected; 3 filesystem lock owners (`advisory_lock.py`, `dr_engine/_lock.py`, `_purge_authority_journal.py` kept for the legacy reader); 1 purge-history table and 1 tombstone table registered.

**Delta classification:** 19 closeout commits (SA429–SA444b; each mapped to its roadmap slice), 22 docs/roadmap housekeeping, 4 test-only. No unlabeled-behavioral commit: `236ba3f6` "SA448 — update release gate conditions…" touches only `roadmap.md`, and no "rebalance" commit touches code. SA439 (`register_purge_authority_check` capability) landed and was retired by SA444b within the delta; its contract step survives with `prose_only` prose.

### Coverage and residual risk

**Read in full:** `purge_authority.py`, `runtime/purge_authority.py`, `orgs/_purge_history.py`, `_cross_database.py` decision path (lines 1–345, 408–545), `_restore.py:290-470`, `purge_barrier.py:150-260`, the orgs registration in `apps.py`, the restore command's arguments; all 43 behavioural kit partials, the 9 form-renderer templates and the kit JS (worker); `workspace_packages.py`, `_gate_registry_packages.py`, `_env_retirement.py` (worker).

**Sampled:** `_lock.py` (pooler note), `_capture.py`/`_metadata.py` history serialisation, `_purge_support.py`, release workflows and scripts as diffs, `rules_identity.py`, `adoption_checks.py`, 98 templates by regex census at HEAD and 4 earlier revisions.

**Skipped:** DR internals unchanged since the prior pass (`_media.py` sync body, `_connection.py` guards), test bodies, icon/snapshot assets.

`frontend-interaction-a11y` was examined fully this pass (third run), so its `runs_sampled` resets.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XV, XVI, XVIII, XIX, XX, XXI · inert: none · unassessed: XIV (no volume change in delta), XVII live economics, live recovery evidence · archetypes: generator, CLI, library, trusted module host, monorepo, generated tenant service, server-rendered frontend (interaction examined fully) · finding lenses: I, XVI, XVIII.`

Out-of-repo unknowns: whether any live project installs the backups engine; whether operators rely on Railway volume backups for database loss; the replacement database's identity on Railway after a loss; env vars on the two sites; PyPI environment protections. Claims needing runtime confirmation: Django's `InconsistentMigrationHistory` behaviour on the interleaved-migration scenario (watchlist), focus loss after htmx swaps, and live-region announcement timing. Source establishes mechanisms, not incident frequency.

## Enforcement census

| Invariant | Where enforced | Kind | Trend since last pass |
|---|---|---|---|
| Option shape and startup values | resolver, schema, AppConfig checks (12 of 12) | structural | Stable |
| Retired settings, wiring fields and env vars refused | `retired_settings`; `_RETIRED_WIRING_FIELDS`; `_env_retirement.py` at settings load (3 hand lists, 7 entries) | structural | SA434 delivered |
| Module imports only the runtime facade | layer/import checks | gated, closed-world | Stable |
| Module names absent from core/kit | Rule 37 detector + 6 exception tables | gated, open-world detector | +1 table (SA440) |
| Kit ↔ shell wiring | kit tags inside 3 slots | structural within slots | Stable |
| Release-station distribution lists | roster export read by publish, CI, E2E, install; guard over 8 listed stations | gated, hand-listed station set | **SA429/SA430: was convention**; `make build`, `ci.yml:823`, `publish.sh:251` outside |
| Bandit suppressions | file + test ID entries | gated, unbounded per file | 25 → 15 (SA431) |
| Tenant scope and row equality | TenantManager, forced RLS, composite FKs, role guard | structural, 22 models | Stable |
| Tenant M2M through rows | derived classification; W008; pin (3) | gated detection only | Stable (Finding 2) |
| Logging and report redaction | `RedactionFilter` on every handler; SA432 adoption check; report allowlist | structural (3 policy copies) | SA432 gated the handler list |
| Purge authority | target-DB history table; dump exclusion; capture copy; restore union | structural while the database exists | **SA436–SA444b: was host-local journal** (Finding 1) |
| History table vs. restored migration state | `_PURGE_HISTORY_MIGRATIONS` hand list + substring-scan test | gated copy-pair | New (watchlist) |
| Purge / restore / media-sync exclusion | target-database advisory lock (SA442) | structural, cross-host | Stable; pooler caveat |
| Applied state, resume intent, update ownership | StateManager; intent digest; seal, journal v2, guard | structural | Stable |
| Adopted step identity | per-step semantic digest; reissue or `prose_only`; deleted IDs unchecked | gated per step | `prose_only` 3 → 9 |
| Kit semantics and keyboard behaviour | kit partials; form renderer `aria-describedby`/`aria-invalid`; Playwright + axe tests marked `browser`, run by no lane | structural in renderer; tests advisory | New row (watchlist) |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `purge-history-shares-database-fate` | Purge authority dies with the database it protects | 6–18 months | Medium | M | one-way door |
| 2 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |

Problem statements:
1. The only purge authority now lives in the target database. After losing that database, a restore into a same-identity replacement silently undoes every purge completed after the restored capture, and a restore into a different-identity replacement requires an explicit source-lost acknowledgement (SA450) that re-applies the captured history. SA451's retained-report union narrows both windows to purges completed after the newest retained capture, but cannot recover those.
2. Three tenant-to-tenant M2M through tables still have no organization column, RLS or same-org constraint; they are detected, not protected.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f
snapshot_basis: "fbe6bda98e699f9d412b32154fd3c1b1b5934e5f (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: delta-measure, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: frontend-interaction-a11y, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: extension-config, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: state-trust-recovery, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: gates-build-release, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: lifecycle-recheck, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f}
items:
  - {id: purge-history-shares-database-fate, status: open, rank: 1, title: "Purge authority dies with the database it protects", lenses: [I, XVI, XVIII], horizon: 6-18 months, confidence: Medium, size: M, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/src/quickscale_core/purge_authority.py, quickscale_core/src/quickscale_core/dr_engine/_cross_database.py, quickscale_core/src/quickscale_core/dr_engine/purge_barrier.py, quickscale_core/src/quickscale_core/dr_engine/_restore.py, quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: tenant-m2m-through-unprotected, status: open, rank: 2, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-18}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-18}
  - {id: history-table-migration-hand-list, status: watchlist, last_verified: 2026-11-18}
  - {id: roster-guard-station-list-open, status: watchlist, last_verified: 2026-11-18}
  - {id: kit-bandit-suppressions-unbounded, status: watchlist, last_verified: 2026-11-18}
  - {id: kit-controls-no-describedby, status: watchlist, last_verified: 2026-11-18}
  - {id: kit-a11y-tests-not-in-ci, status: watchlist, last_verified: 2026-11-18}
  - {id: htmx-swap-live-focus-unowned, status: watchlist, last_verified: 2026-11-18}
  - {id: shell-slot-set-open, status: watchlist, last_verified: 2026-11-18}
  - {id: prose-only-marker-sticky, status: watchlist, last_verified: 2026-11-18}
  - {id: redaction-policy-three-copies, status: watchlist, last_verified: 2026-11-18}
  - {id: package-proof-reads-core-pin-only, status: watchlist, last_verified: 2026-11-18}
  - {id: adoption-ledger-per-commit, status: watchlist, last_verified: 2026-11-18}
  - {id: managed-output-set-hand-enumerated, status: watchlist, last_verified: 2026-11-18}
  - {id: extension-mechanism-plurality, status: watchlist, last_verified: 2026-11-18}
  - {id: migration-release-unlisted-label-state, status: watchlist, last_verified: 2026-11-18}
  - {id: core-holds-module-vocabulary, status: watchlist, last_verified: 2026-11-18}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist, last_verified: 2026-11-18}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-18}
  - {id: modules-english-only, status: watchlist, last_verified: 2026-11-18}
  - {id: two-filesystem-lock-implementations, status: watchlist, last_verified: 2026-11-18}
  - {id: ci-provisioning-hand-pins, status: watchlist, last_verified: 2026-11-18}
  - {id: trigger-inputs-legacy-name, status: watchlist, last_verified: 2026-11-18}
  - {id: subscription-status-single-writer, status: watchlist, last_verified: 2026-11-18}
  - {id: release-gate-version-blind, status: watchlist, last_verified: 2026-11-18}
  - {id: node-pin-duplication, status: watchlist, last_verified: 2026-11-18}
  - {id: tenant-removal-coverage, status: watchlist, last_verified: 2026-11-18}
  - {id: admin-tenant-authority, status: watchlist, last_verified: 2026-11-18}
  - {id: generator-autoescape-off, status: watchlist, last_verified: 2026-11-18}
  - {id: cli-prompt-guard-hand-list, status: watchlist, last_verified: 2026-11-18}
  - {id: postgres-image-pin-duplication, status: watchlist, last_verified: 2026-11-18}
  - {id: extension-setting-environment, status: watchlist, last_verified: 2026-11-18}
  - {id: package-step-pin-not-self-satisfying, status: watchlist, last_verified: 2026-11-18}
  - {id: test-settings-default-copies, status: watchlist, last_verified: 2026-11-18}
  - {id: public-page-contract-unenforced, status: watchlist, last_verified: 2026-11-18}
  - {id: restore-outcome-not-durable, status: watchlist, last_verified: 2026-11-18}
  - {id: recovery-point-cross-store, status: watchlist, last_verified: 2026-11-18}
  - {id: media-row-lifecycle-unowned, status: watchlist, last_verified: 2026-11-18}
  - {id: tenant-fk-equality-advisory, status: watchlist, last_verified: 2026-11-18}
  - {id: session-org-get-mutation, status: watchlist, last_verified: 2026-11-18}
  - {id: social-theme-template-coupling, status: watchlist, last_verified: 2026-11-18}
  - {id: kit-form-markup-two-sources, status: watchlist, last_verified: 2026-11-18}
  - {id: csp-module-templates-unguarded, status: watchlist, last_verified: 2026-11-18}
  - {id: never-public-prefix-table-drift, status: watchlist, last_verified: 2026-11-18}
  - {id: island-tri-contract-unlinked, status: watchlist, last_verified: 2026-11-18}
  - {id: island-consumer-path-hand-synced, status: watchlist, last_verified: 2026-11-18}
  - {id: dynamic-outputs-escape-vintage-watch, status: watchlist, last_verified: 2026-11-18}
  - {id: ui-contract-not-kit-surface-bound, status: watchlist, last_verified: 2026-11-18}
```

## Ranked findings

### Finding 1: Purge authority dies with the database it protects

**ID:** `purge-history-shares-database-fate` · **Status:** open; the source-lost override half landed in SA450 and the retained-report union plus its drill landed in SA451. The remaining window is purges completed after the newest retained capture; option 1 waits on the SA339 activation watch. It is the residual of `media-ownership-unmodeled` after SA444b: the host-local mechanism is removed, and the authority's failure domain moved into the target database (see the fix-regression note).

**Rank rationale:** High blast radius (3: an erasure is silently undone, or disaster recovery is blocked) × Medium likelihood (2: the same trigger the prior pass used for the parent finding — the first real erasure on a backups-enabled project — plus a database loss) = **6**, Linear.

**Horizon & trigger:** **6–18 months.** Trigger: a real purge on a deployed project with the backups engine, followed by a database loss or a move to a new database (SA339 activation, or MIG's "move by backup and restore"). **Confidence:** Medium. The mechanism was read in code; whether operators use Railway volume backups for database loss, and what identity a replacement Railway database gets, are out of the repository. **Context dependence:** wrong-for-now (compliance/erasure obligation), in the generated application.

**Problem:** The design keeps the only purge authority in the database it protects. Out-of-database copies exist only as capture-time snapshots; SA451 makes a restore union every retained report of the same source, narrowing a database loss to purges completed after the newest capture, but it cannot recover those.

**Evidence (newly established this pass):**
- `purge_authority.py:1-17`: "The database purge-history table is the sole authority… Every dump excludes it, every capture carries its rows in the artifact metadata."
- `_cross_database.py:267-345` (`resolve_cross_database_history`): the identity `(engine, host, port, name)` decides. If it matches the artifact's recorded source, history = the target's table ∪ the captured history of the artifact and every retained report of that source (SA451). If it differs, the normal copy path requires `QS_BACKUPS_SOURCE_DB_URL` and reads the reachable source's current history, so a purge completed after the capture is re-applied; the explicit `--source-lost` acknowledgement (SA450) instead skips the source read, applies the captured history of the artifact and every retained report, and cannot recover a purge completed on the lost source after the newest retained capture. An unreadable retained report refuses.
- `purge_barrier.py:157-230`: the decision reads only the history and the live tombstones, both of which were in the lost database.
- The restore command has an explicit `--source-lost` acknowledgement (SA450); SA451's decision reads every retained snapshot report whose recorded `(engine, host, port, name)` matches the restored artifact and refuses an unreadable report, so it no longer reads only the artifact or snapshot it restores.
- `quickscale_orgs_purge_organization.py`: a purge triggers no capture, so the window is the whole capture interval after the newest retained capture.
- `roadmap.md:75` states the goal "without resurrecting a purged organization"; the DR runbook documents the source-lost recovery path (SA450) and the retained-report union (SA451).

**Counter-evidence:** Searched for an out-of-database purge record (the file journal is retired; `read_legacy_purge_journal` serves only the import), a cross-report history union, a lost-source override, a capture triggered by purge, and a startup check comparing history with live organizations: the override exists (SA450) and the cross-report union exists (SA451); the remaining gap is purges completed after the newest retained capture. Found and credited: in-place and copy restores are coherent while the source database exists, the source is re-read inside the lease, unreadable history refuses, and a restore of a pre-feature artifact with a declared source refuses. Out of view: Railway physical volume backups would restore the history table together with the data, which would make this path secondary.

**Fix-regression audit (of `media-ownership-unmodeled`):**
- (i) The host mechanism is removed: no restore path reads a file journal, and `QS_PURGE_AUTHORITY_DIRECTORY` refuses at startup. The authority's durability has moved from "whichever host's disk" to "the target database". That holds for rewinds, not for losing the database.
- (ii) Fail-closed refusal of unreadable history is preserved; the advisory lease is preserved.
- (iii) A new commitment was minted: a Django-managed table excluded from dumps, reconciled by a hand list (watchlist `history-table-migration-hand-list`).

**Why it compounds:** Growth variable = completed purges × retained recovery points older than the newest capture, plus each new restore entry (snapshot-id, admin, media sync, the MIG migration-by-restore) that inherits the "history is in the target" assumption. Moving the authority out of the database later means migrating every recorded row again, as SA444a just did in the other direction.

**Detection signal:** A history row whose organization exists, or a restore warning listing no replayed purges after a known erasure. Instrument: a startup or `check` warning for "history row present and organization present".

**Steelman:** The user chose B+C on 2026-11-17, deliberately, to drop the host-local journal. Losing the database loses every write since the last capture, so treating erasure the same way is a consistent RPO. Railway's own volume backups would cover database loss. Do not fix if no project runs the backups engine for disaster recovery, or if the documented recovery for database loss is the platform's physical backup.

**Correct shape:** Every completed purge is recorded somewhere that outlives the database it protects, and a restore that cannot prove it has the full set of completed purges refuses, with a documented operator path for a lost source.

**Do-nothing cost:** The first erasure followed by a database loss either undoes the erasure silently or blocks recovery outright. The MIG release, which moves sites by backup and restore, inherits the same assumption.

**Options:**
1. **Purge writes a record to the backup store (M, preferred).** At purge commit, append one immutable history object to the backups storage, the store that by definition outlives the database. Restore unions those objects with the target's and the artifact's history. Spends availability: a purge refuses while the store is unreachable.
2. **Restore unions every retained snapshot report (S).** Read the history captured in all retained reports, not just the restored one, and use the `--source-lost` acknowledgement for a different-identity replacement that requires the union and records the decision (the acknowledgement half landed in SA450; the retained-report union and its drill landed in SA451). This narrows the window to "purges since the newest capture"; it does not close it.
3. **Accept and document (S).** State an erasure RPO equal to the capture interval, trigger a capture after every purge, and name platform volume backups as the database-loss path. Revoke on a recorded erasure obligation.

**Recommendation:** Option 2 now: it is small, it reuses the reports and it fixes the blocked-DR branch. Add option 1 when SA339 activation schedules a real erasure.
- **Size:** M.
- **Reversibility:** one-way door once purges depend on the external record. Before it closes, verify that a restore into an empty database from the oldest retained report keeps every purged organization absent.
- **Guard:** a restore test with an empty target and two reports, where the purge is recorded only in the newer one.
- **Acceptance check:** source-checkable: the restore decision reads every retained report. The catalog-backed PostgreSQL drill landed in SA451; the isolated fresh-database experiment (purge, capture, drop the database, restore the pre-purge report into a fresh database; the organization stays absent) remains open.
- **First step:** make `resolve_cross_database_history` take the union of all retained reports' `source_purge_history`. Delivered in SA451.

### Finding 2: Tenant M2M through tables are unscoped

**ID:** `tenant-m2m-through-unprotected` · **Status:** open, unchanged; anchors re-verified this pass. The delta has no diff to `crm`/`blog` models or `tenancy.py`; `KNOWN_UNPROTECTED_TENANT_M2M` is still at `_tenant_table_registry.py:33`; 3 ManyToManyFields.

**Rank rationale:** Medium (2) × Medium (2) = **4**, Steep. **Horizon:** 6–18 months, at the migration release or a new tenant M2M. **Confidence:** High. **Context dependence:** wrong-for-now, generated application.

**Problem, Evidence, Counter-evidence, Steelman, Options:** unchanged from the prior pass (git history `68d55acb:docs/others/arch-audit.md`, Finding 3; full options in `ce5933b7`, Finding 6). The preferred fix is still an explicit through model with organization scope, or a database same-org trigger, landed with MIG. **Size:** L · **Reversibility:** one-way door · **Guard:** an isolated cross-org insert fails at the database · **First step:** choose between the model and the trigger, and extend the derivation to explicit through models.

## Change-cost probe

| Target | Stations | Verdict |
|---|---|---|
| Add a field to the purge-history row (as `effects_completed_at` did) | orgs model, migration, `_PURGE_HISTORY_MIGRATIONS`, orgs reader and re-applier; core `PurgeHistoryRecord`, merge rule, `_read_source_table` SQL with a per-version fallback, `_record_from_row`, capture serializer, `_recorded_history` parser, barrier plan, `migration_hashes.json`: about 12 stations, partly gated | Watchlist evidence (`history-table-migration-hand-list`, `core-holds-module-vocabulary`); the tolerant reader fails closed |
| SA395: hand-built forms on the kit control tags | each field hand-wires label, help and errors; the control tags cannot link descriptions | Watchlist `kit-controls-no-describedby` |
| Rename distributions (N2) | roster plus pyproject files; release path derived; `make build`, `ci.yml:823`, `publish.sh:251`, and 3 wheel-rewrite rules across 5 stations | Mostly exonerated; residual on watchlist `roster-guard-station-list-open` |
| Restore into a database lost with its source | explicit `--source-lost` path (SA450); a purge after the newest capture stays unrecoverable, and a same-identity replacement can still undo it silently | **Finding 1 evidence** |

## Fix order and interactions

- Finding 1 should land before SA339 activation and before MIG's move-by-restore. Coordinate with `history-table-migration-hand-list`, which MIG also triggers.
- Finding 2 lands with MIG; coordinate with `migration-release-unlisted-label-state`.
- The two findings are otherwise independent.

## Sound load-bearing decisions

1. **The purge-history union with fail-closed reads.** Unreadable, partial or one-key metadata refuses before any destructive step; the source is re-read inside the lease (`_restore.py:400-430`).
2. **The target-database advisory lock** (SA442) for purge, restore and media-sync exclusion across hosts.
3. **Release stations read one roster export** (SA429/SA430): the publish path follows the roster with no hand edit.
4. **The kit form renderer owns field semantics in one place**: `aria-invalid`, `aria-describedby` and `role=alert` errors (worker probe on Django 6.0.8). Screens hand-build no dialogs, menus, tabs or `onclick` handlers (0 of 98 templates).
5. **Per-step contract identity** (SA412) and **fail-closed update resume** (SA411), unchanged.

## Accepted commitments

- **`production-local-media-flag`**: containment `QS_ALLOW_LOCAL_MEDIA` intact. Revocation trigger (a first real upload or a second media-bearing project): **not evidenced in the repository**; SA395 is still ahead.

## Watchlist

New this pass:
- **`history-table-migration-hand-list`**: `_purge_history.py:57-97` records the history table's migrations as applied after `pg_restore`, from a hand list of 3 that a substring-scan test pins (`test_restore_replay_acceptance.py`). Two hazards. First, a non-history orgs migration placed between history migrations would get a later migration recorded while an earlier one stays unapplied, and Django refuses that history after `pg_restore` has already run (needs runtime confirmation). Second, the list hard-codes the `quickscale_orgs` label. Trigger evaluated for SA452: its appended `0004_organizationpurgehistory_replay_pending` is itself a history-table migration and joins the hand list and the scan test, so the "non-history migration between history migrations" hazard has not fired. Fails "compounding" today (3 entries, gated). Revisit at MIG planning, or if a non-history orgs migration is placed before `0004`.
- **`roster-guard-station-list-open`**: the roster guard scans a hand list of 8 stations (`test_workspace_packages.py:16`). Outside it: `Makefile:1586-1592` `build:`, `_sa117_lock_parse.py`, `_core_corpus.py`. Lists that escape the guard inside scanned files: `ci.yml:823` (no ui), `publish.sh:251` `PYTHONPATH` (no ui). The wheel path-dependency rewrite exists in 5 stations with 3 different rules, and SA430 added the E2E copy. The roster schema is validated twice. Trigger: N2 scheduled, or a fifth distribution.
- **`kit-bandit-suppressions-unbounded`**: SA431 file-plus-test-ID entries match any number of findings, so a new B308/B703 finding in the 6 kit files passes silently (25 → 15 entries; a new `KIT_PROJECT` special case). Trigger: a new kit finding absorbed by an existing entry.
- **`kit-controls-no-describedby`**: `qs_input`/`qs_select`/`qs_textarea`/`qs_checkbox`/`qs_radio` (`_controls.py:187-237`) take no description or error id. The forms module's hand-built fields (`form_page.html:45-90`) leave 4 help texts and 5 error loops unlinked, with no `aria-invalid` on the checkbox and radio branches. The Django renderer is correct. Trigger: SA395/SA396 build forms from the control tags.
- **`kit-a11y-tests-not-in-ci`**: Playwright keyboard and axe WCAG 2.2 AA tests exist but are marked `browser`, deselected in `pyproject.toml:63` and by all 3 Make lanes, and run by no workflow. The only CI axe check is one generated page, and it skips without data. Trigger: a kit dialog, dropdown or form change shipped without that check.
- **`htmx-swap-live-focus-unowned`**: the kit has no primitive for announcing or refocusing swapped content; 4 templates hand-add `aria-live` (0 → 4; blog wraps the whole page). Trigger: a fifth hand-added `aria-live`, or a focus-loss report.

Carried, with this pass's evaluations:
- **Contract and kit**
  - `prose-only-marker-sticky`: **growth, not fired.** Markers 3 → 9. SA439's step survives with `prose_only` prose after its capability was retired, and the gate does not flag deleted IDs (`sa410-purge-authority-location`). All steps affected are 0.90.0, unreleased.
  - `adoption-ledger-per-commit`: growth (126 → 130), not fired.
  - `shell-slot-set-open`, `package-proof-reads-core-pin-only`, `ui-contract-not-kit-surface-bound` (fired previously, still below cut), `dynamic-outputs-escape-vintage-watch`, `kit-form-markup-two-sources`, `csp-module-templates-unguarded`, `package-step-pin-not-self-satisfying`: not fired.
- **Module and configuration**
  - `redaction-policy-three-copies`: **not fired; hardened.** SA432's check fails when LOGGING is referenced outside its assignment, so the three settings copies are now locked in. The three pattern copies (core, `reporting.py`, `qs-errors.js`) still have no parity test.
  - `core-holds-module-vocabulary`: **growth, not fired.** Core's `_cross_database._read_source_table` hard-codes orgs's history column names in SQL, with a per-version fallback. Rule 37 gained `RULE_37_ALLOWED_STRING_SITES`.
  - `extension-mechanism-plurality`: not fired (SA439's registration landed and retired within the delta).
  - Not fired: `managed-output-set-hand-enumerated` (5), `manifest-dsl-vocabulary-growth`, `migration-release-unlisted-label-state` (also see `history-table-migration-hand-list`), `modules-english-only`, `extension-setting-environment`, `test-settings-default-copies`, `public-page-contract-unenforced`, `social-theme-template-coupling`, `island-tri-contract-unlinked`, `island-consumer-path-hand-synced`, `never-public-prefix-table-drift`, `generator-autoescape-off`.
- **Gates and platform:** `release-gate-version-blind` (0.90.0 everywhere), `trigger-inputs-legacy-name`, `node-pin-duplication`, `postgres-image-pin-duplication`, `ci-provisioning-hand-pins`, `cli-prompt-guard-hand-list`: not fired.
- **Recovery and authority**
  - `restore-outcome-not-durable`: **addressed** (SA452). A crash between `pg_restore` and the re-application now leaves a durable replay-pending marker in the preserved history table, and the orgs deploy-blocking check refuses `manage.py check` and the pre-deploy `migrate` until a retry clears it. A replica already serving is still stopped only by the next deploy or restart; the marker is the durable signal the watch asked for.
  - `two-filesystem-lock-implementations`: 3 owners (the journal lock remains in the legacy-reader module); not fired.
  - Not fired: `session-advisory-lock-pooling` (the lock documents the pooler restriction at `_lock.py:174`), `recovery-point-cross-store`, `media-row-lifecycle-unowned`, `tenant-fk-equality-advisory`, `session-org-get-mutation`, `subscription-status-single-writer`, `tenant-removal-coverage`, `admin-tenant-authority`.

## Rejected candidates

- `package-roster-relocated` (worker GR-01/02): the release path itself derives from the roster. The remaining sites are a dev build target, a hygiene check and a test path, so a miss is not a silent mis-publish. Kept as the watchlist item, not reopened.
- `sa438-restore-gate` (GR-10): moved into the backups module and still refuses by default; this is a passing control.
- `sa434-env-hand-lists` (GR-07): 7 entries in 3 lists, flat; the rest is derived.
- `kit-widgets-unconsumed` (a11y card 7): low use of dialog/dropdown/tabs is not a defect, since screens do not re-implement them.
- `dynamic-live-region-creation` (a11y card 6): latent (0 toast consumers), unverified at runtime; a ticket.
- Ticket-sized kit items: the unlabelled `qs_select` at `orgs/members.html:93`; no skip link (`base.html.j2:49`); the VIEW-AS banner not using the kit alert; `auth.js` removing kit messages on a fixed 5 s timer and using `window.confirm`. Handed to the companion audits below.

## Questions that would change the ranking

- Is database loss on a backups-enabled project recovered from Railway volume backups rather than the engine? "Yes, documented" demotes Finding 1 to accepted with option 3's containment.
- Is any erasure obligation (GDPR request handling, contract term) attached to `quickscale_orgs_purge_organization`? "Yes" raises Finding 1's likelihood to High.
- Does experto-ai-web store uploads (`production-local-media-flag`)?

## Red flags (out of scope — fix now)

None.

## Coherence hand-offs

- `auth.js:7-20` mutates the kit `#qs-messages` region on a timer and uses `window.confirm` where the kit offers `qs_dialog`; `qs-errors.js` puts a `role=alert` node inside a `role=status` region.
- The VIEW-AS banner (`_debug_banner.html:4-15`) is inline-styled markup beside the kit alert.
- The roster schema is validated in both `workspace_packages._ENTRY_KEYS` and `_gate_registry_packages._PACKAGE_KEYS`.
- `reapply_organization_purges` drives the purge command's private methods (`command._force`, `_execute_purge_transaction`) instead of a service function.
- `frontend_resources` is still parsed with no consumer (carried).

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
