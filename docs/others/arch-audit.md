Audited: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f (v90) · 2026-11-18 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI and runtime library. Twelve first-party modules are embedded into generated projects by git subtree, and four distributions release in lockstep (`quickscale-core`, `quickscale-cli`, `quickscale`, `quickscale-ui`). Generated projects are Django/PostgreSQL 18 apps on the UI kit, documented as one Railway service plus PostgreSQL. There are two deployment realities: (A) the maintainer/release toolchain and (B) the generated application. In B, persistence is PostgreSQL rows (including the **backups catalog**, `BackupArtifact`/`BackupSnapshot` with capture metadata), local/S3 media, private backup storage, and the dump-excluded purge-history table `quickscale_orgs.OrganizationPurgeHistory`. Since SA452 that table also carries a restore-level replay-pending row. A target-database advisory lock excludes purge, restore and media sync from each other. The configuration axes are unchanged. This is a single-maintainer repository delivered as three parallel AI tracks. This pass is **SA458's architecture re-audit after wave C** (SA450–SA456). **Growth direction:** SA459 (schedule wave D) → SA448 → SA441 → SA395/SA396 (migrate experto-ai-web and bap-web onto the kit) → the unscheduled MIG release (downstream sites move by script or by backup-and-restore). Scope: the fix-regression audit of SA450–SA456, re-verification of every prior ID, and new commitments in the delta. Leaf business logic was sampled.

Method: a single agent did the whole pass with no sub-agents. Reading was concentrated on the restore decision, because that is where wave C changed the most product code. No separate cold verifier ran; the main agent re-read every ranked anchor at HEAD.

### Snapshot and evidence basis

HEAD is as in the header. The tree was clean at start and end, and no untracked input was read. The only repository write is this deliverable; the prior file's SHA-256 was `c907c6bfbf08fdef242299083ced2faa64fa40b6d19d8b5d2078c4f61a52309d`. After its audit, wave-C closeouts edited the prior file (post-delivery log lines for SA450–SA452). This pass re-verifies those claims rather than inheriting them. Nothing was run: no tests, generators, installs, migrations, services or network calls.

### Declared architecture

Unchanged from the prior pass, with these wave-C additions:
- A restore unions the target's history, the restored artifact's history, **every retained snapshot report of the same source** (SA451) and, for a reachable copy source, the source's current history.
- A lost source is acknowledged explicitly with `--source-lost <recorded name>` (SA450).
- A crash after `pg_restore` leaves a durable replay-pending marker, and the orgs system check refuses `check`/`migrate` until a retry clears it (SA452).
- A completed restore whose lock release fails reports completion with a warning (SA453).
- The retired-env refusal reads the module manifests' `retired_settings` messages and also runs in the CLI deploy preflight (SA454).
- The E2E trigger allowlist is gated against the wheel-build inputs (SA455).

### Quality scenarios

| Stimulus | Boundary | Required response / measure | Source · competing quality |
|---|---|---|---|
| Lose the production database; restore an older report into a replacement | Replacement DB, its (empty) catalog, backup storage | Purged organizations stay absent, or the restore refuses with a documented path; RPO/RTO unknown | `roadmap.md:75`, DR runbook · erasure vs. recoverability |
| Restore an older recovery point in place | Target history, target catalog | No purged organization returns | `roadmap.md:75` · erasure vs. availability |
| Crash between `pg_restore` and re-application | Preserved history table, deploy check | The next deploy refuses until a retry; target unknown for an already-serving replica | SA452 · availability vs. erasure |
| Migrate an SPA-era site onto the kit (SA395) | User-owned forms/templates | Forms keep accessible labels and errors | SA395 · speed vs. accessibility |

### Boundary map (changes since the prior pass)

| Edge | Kind | Invariant owner | Assumption |
|---|---|---|---|
| Restore → retained-report union | authority read | core `_report.collect_retained_report_metadata` → backups `iter_retained_snapshots` | **Reads the Django `default` connection, which is the restore target** (`_restore.py:374-381`) |
| Restore → replay-pending marker | durable shared state | core `_purge_replay.mark_replay_pending` → orgs reserved-UUID row | The row is in the dump-excluded table, so it survives `pg_restore` |
| Marker / history vs. live orgs → deploy | check | orgs `check_purge_history_reconciled` (system check only) | `migrate` and `check` run system checks; a W009 "cannot inspect" result only warns |
| Manifest `retired_settings` → env refusal | config | `_env_retirement._MODULE_REPLACEMENT_PATTERN` | The replacement name is parsed from message prose |
| Wheel-build inputs → E2E allowlist | build | `check_gate_parity._E2E_WHEEL_BUILD_FILES` (4) plus roster pyprojects | The hand list matches what `e2e.yml` reads |

**Critical path.** `quickscale_backups_restore <id> --confirm … [--source-lost …]`: resolve cross-database history (target identity, artifact capture, retained reports from the target's catalog, then the source or the acknowledgement); barrier decision; mark replay pending; `pg_restore` inside the advisory lease; prepare history; migrate; re-apply; clear the marker; persist metadata; release the lock (SA453 warning on a release failure).

**Failure branch.** (a) A crash after `pg_restore` leaves the marker, and the next deploy's `migrate` refuses until a retry. This is credited. (b) Database loss: the replacement database's catalog holds none of the lost source's reports, so SA451 contributes nothing (see Finding 1).

### Measurements and history

Filter: merges excluded, docs/CHANGELOG/roadmap/tests excluded from the product-code count. History is thin for this delta (14 commits), so no churn or coupling ranking was recomputed.
- **Delta** `fbe6bda9..HEAD`: 14 non-merge commits and 8 merges. 8 commits change product code; 6 are roadmap/audit housekeeping (≈43%).
- **Product lines:** `_restore.py` ±260, `_env_retirement.py` ±216, `_cross_database.py` ±196, `purge_authority.py` ±186, orgs `checks.py` +178, `_purge_history.py` ±111.
- **Contract ledger:** 2 new top-level steps (including `sa453-restore-lock-release-completion`); `prose_only` occurrences **10 → 14**.
- **Exception lists:** `RULE_37_ALLOWED_STRING_SITES` **10 → 12**: SA456 added core reading backups' env names `QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS`. The retired-env explicit list is down to 2 entries plus the manifest-derived set (SA454).
- **Census:** module migrations 18 → **19** (orgs `0004`); `_PURGE_HISTORY_MIGRATIONS` 3 entries; tenant M2M through tables 3, unchanged (no diff to crm/blog models or `tenancy.py`).

**Delta classification:** 8 closeout commits (SA450, SA451, SA452 ×2, SA453, SA454, SA455, SA456), each mapped to its roadmap slice, and 6 roadmap/audit housekeeping commits. No commit is unlabeled-behavioral. One closeout's **claim** does not hold, though: SA451's "narrows the database-loss window" (see Finding 1).

### Coverage and residual risk

**Read in full:** `_cross_database.py:199-495`, `_report.collect_retained_report_metadata`, backups `iter_retained_snapshots`, `_restore.py:340-395`, the SA451 acceptance drill (`test_restore_replay_acceptance.py:618-730`), the orgs `checks.py` header, the source-lost runbook section, the restore command's arguments.
**Sampled:** the SA452 `_purge_replay.py` diff, the SA453 `_lock.py` diff, the `_env_retirement.py` header and SA454 file list, the SA455 `check_gate_parity.py` diff, the SA456 rule-37 entry.
**Skipped:** kit/frontend (no delta; `frontend-interaction-a11y` was complete last pass), test bodies other than the SA451 drill, and DR internals with no delta.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XV, XVI, XVIII, XIX, XX, XXI · inert: none · unassessed: XIV (no volume change), XVII live economics, live recovery evidence · archetypes: generator, CLI, library, trusted module host, monorepo, generated tenant service, server-rendered frontend · finding lenses: I, IV, XVI, XVIII.`

Out-of-repo unknowns: whether any live project installs the backups engine, whether operators recover a database loss from Railway volume backups, and env vars on the two sites. Claims needing runtime confirmation: Django's behavior on the interleaved-migration scenario (watchlist), and that the generated pre-deploy `migrate` runs the orgs system check against the live database. This pass does not establish incident frequency, and the units sampled here carry their prior `complete` state on an unchanged basis.

## Enforcement census

Rows unchanged from the prior pass are carried and not repeated: option shape, module import facade, Rule 37 detector, kit ↔ shell wiring, release-station lists, Bandit suppressions, tenant scope, logging redaction, advisory lock, applied state, step identity, and kit semantics.

| Invariant | Where enforced | Kind | Trend since last pass |
|---|---|---|---|
| Purge authority | target-DB history table; dump exclusion; capture copy; restore union incl. retained reports | structural while the database exists | SA451 added the retained union, **but its catalog shares the database's fate** (Finding 1) |
| Restore re-application completed | replay-pending marker + orgs system check at `check`/`migrate` | structural at deploy; warning (W009) if uninspectable | **New (SA452)**; was undetected |
| History row vs. live organization | the same check | structural at deploy | **New (SA452)**; closes the prior detection-signal ask |
| History table vs. restored migration state | `_PURGE_HISTORY_MIGRATIONS` (3) + substring-scan test | gated copy-pair | +1 entry (0004) |
| Retired env names refused | explicit list (2) + manifest `retired_settings` prose regex + prefix/marker rules, at settings load and CLI deploy preflight | structural; replacement parsed from prose, pinned by a conformance test | SA454: hand lists 3 → 1 |
| E2E triggers cover wheel inputs | `check_gate_parity` over `_E2E_WHEEL_BUILD_FILES` (4) + roster pyprojects | gated, hand-listed read set | **New (SA455)** |
| Module names absent from core | Rule 37 + 6 tables | gated, open-world | string sites 10 → 12 |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `purge-history-shares-database-fate` | Purge authority, and now its retained-report backstop, die with the database they protect | 6–18 months | High | M | one-way door |
| 2 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |

Problem statements:
1. Every copy of the purge record a restore reads lives in the database being protected: the history table, and since SA451 the retained-report catalog. A database loss therefore loses every purge completed after the *restored* capture, not after the newest capture as the prior pass and the runbook state.
2. Three tenant-to-tenant M2M through tables still have no organization column, RLS or same-org constraint; they are detected, not protected.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f
snapshot_basis: "c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: delta-measure, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "no delta; carried on unchanged inputs"}
    - {id: frontend-interaction-a11y, state: complete, runs_sampled: 0, last_basis: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f, note: "no delta; carried"}
    - {id: extension-config, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: state-trust-recovery, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: gates-build-release, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: lifecycle-recheck, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: c0fbb0d5b27fbb88f663e7edd0ebcc474c3b949f}
items:
  - {id: purge-history-shares-database-fate, status: open, rank: 1, title: "Purge authority and its retained-report backstop die with the database they protect", lenses: [I, IV, XVI, XVIII], horizon: 6-18 months, confidence: High, size: M, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/src/quickscale_core/dr_engine/_cross_database.py, quickscale_core/src/quickscale_core/dr_engine/_report.py, quickscale_core/src/quickscale_core/dr_engine/_restore.py, quickscale_modules/backups/src/quickscale_modules_backups/persistence.py, quickscale_modules/orgs/tests/test_restore_replay_acceptance.py, docs/deployment/railway-operations.md], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: tenant-m2m-through-unprotected, status: open, rank: 2, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-18}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-18}
  - {id: env-replacement-parsed-from-prose, status: watchlist, last_verified: 2026-11-18}
  - {id: e2e-wheel-input-hand-list, status: watchlist, last_verified: 2026-11-18}
  - {id: history-table-sentinel-row, status: watchlist, last_verified: 2026-11-18}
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

### Finding 1: Purge authority, and now its retained-report backstop, die with the database they protect

**ID:** `purge-history-shares-database-fate` · **Status:** open. **Fix-regression result for SA451: the mechanism was relocated, not narrowed.** SA450's acknowledgement is sound and is credited.

**Rank rationale:** High blast radius (3: an erasure is silently undone after a database loss) × Medium likelihood (2: a real purge on a backups-enabled project, then a database loss or a move by restore) = **6**, Linear. Confidence rises from Medium to **High**, because the catalog's location was read in code.

**Horizon & trigger:** **6–18 months.** The trigger is the first real erasure on a deployed project that runs the backups engine, followed by a database loss or MIG's move-by-restore. **Context dependence:** wrong-for-now (erasure obligation), in the generated application.

**Problem:** Every purge record a restore can consult lives in the database being protected. SA451's "every retained report" is read from the same database's catalog tables, so it is unavailable in exactly the scenario it was added for.

**Evidence (newly established this pass):**
- `_restore.py:374-381`: the decision passes `target_settings=django.db.connections["default"].settings_dict` and `retained_reports_loader=_report.collect_retained_report_metadata`.
- `_report.py:77-108`: the loader iterates `_persistence.iter_retained_snapshots()` and reads each `authoritative_dump.metadata_json`.
- `backups/persistence.py:530-…`: `iter_retained_snapshots` is a `BackupSnapshot.objects` ORM query on the default connection. No database router exists (no `DATABASE_ROUTERS` or `db_for_read` in backups or the generator templates), so the catalog lives in the restore target.
- Capture writes those rows in the database it captures, which is the source. A replacement database after a loss therefore has no rows for the lost source. On a copy restore, `_cross_database.py:216-218` skips the target's own reports by identity, so the union adds nothing.
- The SA451 drill (`test_restore_replay_acceptance.py:618-730`) relabels catalog rows *in the surviving target database* as `lost_source_db` and deletes only the history row and the tombstone. It proves the union when the catalog survives and the history does not, a state no real database loss produces.
- The runbook (`railway-operations.md`, "Restoring after the source database is lost") tells operators the acknowledgement "applies the target's and every retained report's purge history" and that only purges "after the newest retained capture" are lost. For a real database loss this overstates the protection.
- `_sidecar.py`: sidecar payloads in backup storage do not carry `source_purge_history`, so no out-of-database copy exists.

**Counter-evidence:** Searched for a database router or a separate catalog database (none), a storage-side copy of the history in sidecars (none), a catalog import step that rebuilds reports from storage before restore (none found; restore takes an artifact id or snapshot id, and the DR path passes a snapshot report read from the source while it was alive), and a purge-triggered capture (none). Credited: in-place rewinds are fully covered by the dump-excluded history table; copies with a reachable source re-read it inside the lease; SA450 refuses a mismatched name; SA452 now detects "history row present and organization present" at deploy. Out of view: Railway volume backups would restore the history table and the catalog together.

**Fix-regression audit (SA450–SA452 against this finding):**
- (i) SA450 removed the blocked-DR branch, so recovery is now possible with an explicit acknowledgement. SA451 **relocated** the residual: the backstop shares the database's failure domain, so the database-loss window is still "purges after the restored capture".
- (ii) Fail-closed reads and the lease are preserved; an unreadable retained report refuses.
- (iii) Two new commitments: a retained-catalog read that can block a restore on any malformed old report, and the SA452 sentinel row (watchlist `history-table-sentinel-row`).

**Why it compounds:** The growth variable is completed purges × recovery points older than the newest capture. It also grows with each restore entry that inherits "purge evidence is in the target": snapshot-id, DR execute, admin, media sync, and MIG's move-by-restore. Docs and drills now assert the narrower window, so operators will act on it.

**Detection signal:** SA452's `check_purge_history_reconciled` cannot fire after a database loss, because the history row is gone too. Instrument a post-restore warning when the restored artifact's source identity has no catalog rows in the target, meaning "retained union is empty by construction".

**Steelman:** The user chose to keep the authority in the database (decision of 2026-11-17), and a database loss loses every write since the last capture anyway. Treating erasure the same way is a consistent RPO, as long as it is stated as that RPO. Do not fix if database loss is documented as recovered by platform volume backups.

**Correct shape:** At least one record of every completed purge lives outside the database it protects. A restore that cannot reach such a record either refuses, or warns using the window it can actually prove.

**Do-nothing cost:** The first erasure followed by a database loss silently restores the purged organization. The operator has acknowledged a window the docs understate, and MIG inherits the same assumption.

**Options:**
1. **Purge writes an immutable record to backup storage (M, preferred).** The purge transaction's on-commit hook appends one history object to the backups storage target. Restore unions those objects with the target and the artifact. This spends availability: a purge refuses or queues while storage is unreachable. It removes the compounding.
2. **Carry `source_purge_history` in each snapshot's storage sidecar and read the sidecars, not the catalog (S–M).** This reuses SA451's union and makes it real for database loss. The window stays "purges since the newest capture", as SA451 intended.
3. **Accept and document (S).** Correct the runbook and the warning to "purges after the restored capture", trigger a capture after each purge, and name volume backups as the database-loss path. Revoke this on a recorded erasure obligation.

**Recommendation:** Option 3's doc correction now, because the runbook currently overstates the protection. Then option 2 before SA339 activation or MIG. Option 1 when a real erasure obligation is recorded.
- **Size:** M · **Reversibility:** one-way door once purges depend on the external record. Before it closes, verify a restore from the oldest storage object into an empty database.
- **Guard:** a drill that drops the database (or uses a second, empty database) and restores an older artifact with no catalog rows; the purged organization stays absent.
- **Acceptance check:** source-checkable: the union's inputs include a store that is not the `default` connection. Runtime: the isolated fresh-database drill above. That drill is still not run.
- **First step:** change the SA451 drill to restore into a second, empty database. It should fail today, which proves this finding.

### Finding 2: Tenant M2M through tables are unscoped

**ID:** `tenant-m2m-through-unprotected` · **Status:** open, unchanged. Anchors re-verified: there is no diff to `crm`/`blog` models or `tenancy.py` in `fbe6bda9..HEAD`; crm has 2 ManyToManyFields and blog has 1.

**Rank rationale:** Medium (2) × Medium (2) = **4**, Steep. **Horizon:** 6–18 months, at the migration release or a new tenant M2M. **Confidence:** High. **Context dependence:** wrong-for-now, generated application.

**Problem, Evidence, Counter-evidence, Steelman, Options:** unchanged; see git history `68d55acb:docs/others/arch-audit.md` (Finding 3) and `ce5933b7` (Finding 6). The preferred fix is still an explicit through model with organization scope, or a database same-org trigger, landed with MIG. **Size:** L · **Reversibility:** one-way door · **Guard:** an isolated cross-org insert fails at the database · **First step:** choose between the model and the trigger, and extend the derivation to explicit through models.

## Change-cost probe

**Restore into a replacement after a database loss (re-run).** It touches `_restore.py`, `_cross_database.py`, `_report.py` and backups persistence, and the catalog is empty by construction. **Verdict:** Finding 1 evidence, with the "narrowed" verdict reversed.

**Add a module-owned retired env name (SA454 path).** One `retired_settings` entry in `module.yml`, with the replacement in prose matching the regex, and the existing conformance test. There are 2 stations. **Verdict:** exonerated, with a residual on the watchlist (`env-replacement-parsed-from-prose`).

**Add a file the E2E wheel build reads (SA455 path).** Edit `e2e.yml`, `_E2E_WHEEL_BUILD_FILES`, and the trigger allowlist. The gate catches an allowlist gap, but not a hand-list miss. **Verdict:** watchlist (`e2e-wheel-input-hand-list`).

## Fix order and interactions

- Finding 1's doc correction is independent and immediate. Its option 2 or 1 should land before SA339 activation and before MIG's move-by-restore, coordinated with `history-table-migration-hand-list` and `history-table-sentinel-row`.
- Finding 2 lands with MIG; coordinate it with `migration-release-unlisted-label-state`.
- The two findings are otherwise independent.

## Sound load-bearing decisions

1. **The durable replay-pending marker with a deploy-blocking check** (SA452): a crash between `pg_restore` and re-application is now detected structurally at the next `migrate`/`check`. The same check flags a live organization that has a history row.
2. **Explicit, typed source-lost acknowledgement** (SA450): it is never implied by other flags, it must match the recorded name, and it is recorded on the artifact.
3. **Completion-preserving lock-release errors** (SA453): `BackupLockReleaseError` separates "effects committed, lock not released" from failure, so a retry does not repeat a restore.
4. **Fail-closed history reads and the target-database advisory lock**: carried.
5. **One retired-env refusal shared by settings load and the CLI deploy preflight** (SA454), now derived from the module manifests.

## Accepted commitments

- **`production-local-media-flag`**: the containment `QS_ALLOW_LOCAL_MEDIA` is intact. Revocation trigger (a first real upload, or a second media-bearing project): **not evidenced**; SA395 is still ahead.

## Watchlist

New this pass (wave C):
- **`env-replacement-parsed-from-prose`**: SA454 reads a module's replacement env name from its `retired_settings` message with `_MODULE_REPLACEMENT_PATTERN` (`_env_retirement.py`, "Use '…' instead"). A conformance test pins that one prose form. It is gated, and the explicit list has 2 entries, so it is flat today. Trigger: a second message form, or a module whose rename cannot be phrased that way.
- **`e2e-wheel-input-hand-list`**: SA455's gate checks the E2E allowlist against `_E2E_WHEEL_BUILD_FILES` (4 hand-listed files) plus the roster pyprojects. Nothing ties that list to what `e2e.yml` actually reads, so the hand-list pattern of `roster-guard-station-list-open` repeats one level up. Trigger: the wheel build reads a new file.
- **`history-table-sentinel-row`**: SA452 stores the restore-level replay-pending state as a reserved-organization-UUID row in `OrganizationPurgeHistory` (`_purge_history.py:77`). Every reader of the table must now skip a row that is not a purge. Trigger: a second consumer of the table (MIG export, SA339 reporting) that does not skip the sentinel.

Wave-C trigger evaluations on carried items:
- `restore-outcome-not-durable`: **mechanism addressed (SA452), carried** for the already-serving-replica half. Retire it once a restore also blocks a running process.
- `history-table-migration-hand-list`: not fired (0004 is a history migration; 3 entries).
- `core-holds-module-vocabulary`: **growth, not fired.** SA456 added core reading backups' env names (`RULE_37_ALLOWED_STRING_SITES` 10 → 12), triggered on SA446.
- `prose-only-marker-sticky`: **growth, not fired** (10 → 14 occurrences; all 0.90.0, unreleased).
- `roster-guard-station-list-open`, `trigger-inputs-legacy-name`: not fired. SA455 covers the E2E allowlist, but it does not cover the station list.
- `two-filesystem-lock-implementations`: not fired. SA453 changed release error handling only.
- Every other carried item below: no delta touched its seam; not fired.

New in the wave-B pass:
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
- `sa453-lock-release-masks-failure` (wave C): the body error path re-raises with a note, and only a post-completion release failure becomes `BackupLockReleaseError`. This is sound error classification, not a seam.
- `sa452-check-fail-open-w009`: an uninspectable state warns rather than errors, so the restore command that clears the marker can still run. The steelman holds, and the restore itself refuses on unreadable history.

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
