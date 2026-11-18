Audited: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f (v90) · 2026-11-18 · working tree dirty (only the companion `docs/others/arch-audit.md` and this audit's own deliverable) · repository public · prompt: deep-technical-audit v9 · run: complete

Source snapshot: HEAD `fbe6bda9`. The staged diff is empty. The unstaged source diff, excluding both audit deliverables, is empty (SHA-256 `e3b0c442…b855`). There are no untracked inputs, and the snapshot did not drift during the pass. A same-snapshot orientation artifact was written to the session scratchpad, outside the repository. No private companion was needed, because no open finding is an exploitable security defect.

## Orientation summary

**What QuickScale is.** A Python 3.14 / Django 6 code generator. It ships with a CLI, a runtime library (including `dr_engine`), a first-party UI kit, and a monorepo of twelve embedded Django modules. The orientation is unchanged from the prior pass, except for the database-only purge history (SA436/SA444b) and the cross-database restore (SA443).

**Deployment realities (two):**
- (a) the developer CLI and the maintainer release toolchain;
- (b) the generated applications: Django, PostgreSQL 18 with FORCE RLS, multi-tenant orgs, Railway production and Docker development.

**Visibility.** The repository is public, and there is no `SECURITY.md`.

**Entry points.** Unchanged from the prior pass. New this pass:
- the `quickscale_orgs_import_journal_history` command;
- cross-database restore through `QS_BACKUPS_SOURCE_DB_URL`;
- the startup refusal of retired environment variables, which runs inside every generated Django process.

**Crown jewels.** Tenant data, credentials and keys, billing payloads, media, full database and media backups, the database purge history (the sole erasure authority since SA444b), local project files, and the release pipeline.

**Configuration axes.** The prior axes, plus:
- same-database vs cross-database restore;
- an artifact captured before vs after SA443a;
- an install upgraded from 0.89 (tombstones only) vs a fresh 0.90 install;
- custom `*_env_var` names in `quickscale.yml`.

**Released baseline.** The newest release is 0.89.0. It ships `OrganizationTombstone` and the purge command, but no file journal, no purge history and no lifecycle file lease. The file journal and the file lease existed only on unreleased v90 commits.

**Declared oracles checked:**
- A destructive restore MUST apply the union of the target's, the artifact's and the source's purge history. It MUST re-apply every recorded purge inside the same guarded operation, and it MUST refuse when the history records no database row for a purge (`module_architecture.md:155-167`).
- Purge history in the target database is the sole authority (SA444b).
- Lifecycle exclusion is a target-database session advisory lock (SA442).
- Every retired `QUICKSCALE_*` or unprefixed `RUNTIME_*` name is refused at startup (SA434, ENV rules 1–4).
- Every `LOGGING` handler lists redaction (SA432).
- The workspace roster drives the CI, install and publish stations (SA429/SA430).
- Bandit suppressions are keyed by file and test ID (SA431).

**Data sensitivity.** Unchanged. The purge history holds organization IDs and timestamps only.

**Guarantees and platforms:**
- Django 6.0.x and PostgreSQL 18.
- A single-transaction `pg_restore`, followed by separate migrate and re-apply steps.
- A session advisory lock held over a direct connection. A transaction-mode pooler is unsupported.

**Rerun delta:** `68d55acb..fbe6bda9` has 40 non-merge commits and 26 merges; it touches 143 files, with about +13.4k/−6.4k lines, of which about 10.7k are test lines.
- Every behavioural commit is review-tracked (SA429–SA444b).
- Roadmap and audit commits are housekeeping. `bcb54af8` (a roadmap commit) also rewrote all three audit deliverables, and the prior deliverable carried post-delivery edits citing SA442 and SA444b under its `68d55acb` header.
- `236ba3f6` ("SA448 — … refine purge history handling") touches only the roadmap.
- One merge carries resolutions of its own (`580bfc99`); its remerge diff resolves only the roadmap by hand.
- No unreviewed behavioural commit was found.

### Coverage and residual risk

- **Delegation.** Enumeration ran on four parallel workers: DR lifecycle, purge history and authority, runtime/generator/contract, and the release pipeline. They produced 29 cards. The main agent decided every fate and severity, and re-read both S3s and every S4 at its anchors (§1b).
- **Read in full (across workers):**
  - `dr_engine/_lock.py`, `_connection.py`, `_cross_database.py`, `purge_barrier.py`, `_purge_barrier.py`, `_purge_replay.py` and `_restore.py`;
  - `purge_authority.py`;
  - orgs `_purge_history.py`, migrations 0002/0003, the import command and `apps.py`;
  - `runtime/_env_retirement.py`;
  - backups `_restore_gate.py` and the adapter-call command;
  - `install_global.sh`;
  - every in-scope pipeline delta.
- **Sampled:**
  - `_capture.py`, `_metadata.py`, `_media.py`, `_report.py`, `adapter.py` and `recovery.py` (delta plus anchors);
  - `_purge_support.py` and the purge command;
  - `publish.sh` and `publish.yml`;
  - the Makefile recipe blocks;
  - the generated settings templates and `adoption_checks.py`;
  - test bodies, through their diffs and assertion counts.
- **Skipped:**
  - `_sidecar`, `_state`, `_prune`, `_remote`, `_paths`, `persistence` and `verification`, because the delta does not touch them;
  - live PostgreSQL, Docker, Railway, CI and CVE feeds.
- **Tools.** zizmor 1.30.1 ran offline over the workflows. It reported 59 hits, none on a line the delta added; the earlier cache-poisoning and template-injection leads stay pending. actionlint and shellcheck are not installed. `bash -n` passed on all three changed shell scripts.
- **Empirical checks:**
  - `redact_sensitive_text` on `"a."*n` took 0.011 s, 0.045 s and 0.18 s at n = 2000, 4000 and 8000. It is still quadratic and unchanged.
  - `require_no_retired_env_vars` was probed with a custom `QUICKSCALE_*` name. It refused, and named a `QS_*` replacement that no setting reads. A sentinel value was not echoed.
  - The pinned orgs 0002/0003 migration hashes match the files.
  - Two pipeline guard unit tests passed.
  - No PostgreSQL-backed test, migration or generator ran.
- **Category activation:** `active: I–X · inert: X mobile/desktop, GraphQL/RPC, data-stream, ML/LLM, firmware, native/FFI · archetypes: generator, CLI, library, service, multi-tenant, deploy-config · produced: I, II, VI, VII`.
- **Sibling sweep.** Every module manifest's `*_env_var` options were checked against the SA434 prefix rule (11 patterns in 5 modules). CRM, billing, auth, notifications, social, forms, blog, the CLI and the UI kit have no production delta.
- **Variant analysis:**
  - SA435's guarded resolver: no bare-resolver call remains.
  - SA437/SA443's media-sync path reads the destination's live tombstones (`_media.py:555`), but the restore path never reads the source's. That is the unfixed sibling behind `legacy-tombstones-not-carried-into-purge-history`.
  - SA434's prefix rule was compared with the manifests' option grammar, which produced `retired-env-guard-refuses-manifest-accepted-names`.
  - SA433: there is still one `DataError` mapping site, and it is closed.
- **Fix-regression pass:**
  - SA437 turned a restore refusal into a re-apply, which opened a new crash window (`restore-reapply-not-guaranteed-after-pg-restore`).
  - SA442 is verified, with the caveats on the watchlist (`dr-advisory-lock-loss-unfenced`, `dr-advisory-lock-zombie-session`).
  - SA444b is verified as the sole authority for production paths. The legacy reader is reached only by the import.
- **Test-diff pass.** No weakened test was found.
  - The 480-line shrink of `test_durable_purge_record.py` is mostly journal tests retired by design, with database-backed replacements.
  - The legacy reader's fail-closed tests were deleted while the reader still feeds the import (watchlist `journal-import-legacy-reader-untested`).
  - The replaced Bandit and CI-command tests are equivalent.
  - No skip or xfail was added.
- **Chains.** `legacy-tombstones-not-carried-into-purge-history` is the lead. It needs no partner, and no pairing raises a severity.
- **Failure scenarios (§3b):**
  - Interrupted between steps: produced `restore-reapply-not-guaranteed-after-pg-restore`.
  - Versions differ: an upgrade from 0.89 produced `legacy-tombstones-not-carried-into-purge-history`.
  - Old work resumes: a dropped lock session leaves the writes unfenced (watch).
  - Dependency unavailable: a lost source blocks a cross-database restore (watch, plus a question).
  - Authority withdrawn: the in-place barrier re-runs inside the lock (verified).
  - Live interleavings were not run.
- **What this silence does not license.** No claim about runtime lock behaviour on Railway or behind a pooler, live `pg_restore` interruption, CI cache poisoning, or dependency advisories.

## Machine-readable index

```yaml
schema: tech-audit/v7
audited: fbe6bda98e699f9d412b32154fd3c1b1b5934e5f
run: complete
continuation:
  units:
    - {id: I-correctness, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: II-concurrency, state: complete, runs_sampled: 0, last_basis: fbe6bda9, note: "advisory lock, re-apply ordering, cross-db refresh read"}
    - {id: III-security, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: IV-resources, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: V-performance, state: sampled, runs_sampled: 3, last_basis: fbe6bda9, note: "justified: delta adds no hot path; redaction regex re-measured, unchanged"}
    - {id: VI-error-handling, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: VII-dependencies-pipeline, state: sampled, runs_sampled: 3, last_basis: fbe6bda9, note: "justified: zizmor run offline, no delta-line hits; no CVE feed available offline"}
    - {id: VIII-tests, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: IX-data-handling, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: X-archetypes, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: matrix, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: variant-analysis, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: closure-reconciliation, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: fix-regression, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: test-diff, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: watchlist-evaluation, state: complete, runs_sampled: 0, last_basis: fbe6bda9}
    - {id: failure-scenarios, state: sampled, runs_sampled: 3, last_basis: fbe6bda9, note: "justified: paper traces found two S3s; live interruption needs a scratch PostgreSQL drill"}
items:
  - {id: dr-cross-db-restore-blocked-when-source-lost, status: open, severity: S2, category: VI, title: "Restore into a replacement database is refused when the source database is lost", effort: Small, confidence: High, reality: generated-app, anchors: [quickscale_core/src/quickscale_core/dr_engine/_cross_database.py], fix_files: [quickscale_core/src/quickscale_core/dr_engine/_cross_database.py, docs/deployment/railway-operations.md, docs/technical/module_architecture.md], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: retired-env-guard-refuses-manifest-accepted-names, status: open, severity: S4, category: VI, title: "Startup guard refuses custom QUICKSCALE_* names that manifests accept", effort: Small, confidence: High, reality: generated-app, anchors: [quickscale_core/src/quickscale_core/runtime/_env_retirement.py, quickscale_modules/backups/module.yml], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: retired-env-guard-reads-only-project-dotenv, status: open, severity: S4, category: VI, title: "Guard reads BASE_DIR/.env while decouple searches settings.ini and parents", effort: Small, confidence: Medium, reality: generated-app, anchors: [quickscale_core/src/quickscale_core/runtime/_env_retirement.py], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: deploy-preflight-misses-guard-refused-vars, status: open, severity: S4, category: VI, title: "Railway deploy preflight checks fewer names than the startup guard refuses", effort: Small, confidence: Medium, reality: cli, anchors: [quickscale_cli/src/quickscale_cli/commands/_deploy_service_config.py], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: restore-release-error-masks-completed-restore, status: open, severity: S4, category: VI, title: "Lock-release error after a completed restore marks the artifact FAILED", effort: Small, confidence: Medium, reality: generated-app, anchors: [quickscale_core/src/quickscale_core/dr_engine/_lock.py, quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: e2e-trigger-paths-omit-roster-inputs, status: open, severity: S4, category: VII, title: "E2E PR path filter omits the roster files its wheel build now reads", effort: Trivial, confidence: Medium, reality: release-toolchain, anchors: [.github/workflows/e2e.yml], depends_on: [], chain: [], first_seen: 2026-11-18, last_verified: 2026-11-18}
  - {id: apply-yes-auto-confirms-destructive-remote, status: watchlist, last_verified: 2026-11-18}
  - {id: orgs-role-mixin-checks-request-org, status: watchlist, last_verified: 2026-11-18}
  - {id: backups-upload-restore-by-model-permission, status: watchlist, last_verified: 2026-11-18}
  - {id: single-sync-worker-vendor-calls, status: watchlist, last_verified: 2026-11-18}
  - {id: social-config-error-served-200, status: watchlist, last_verified: 2026-11-18}
  - {id: account-deletion-hook-exception-text, status: watchlist, last_verified: 2026-11-18}
  - {id: deploy-existing-settings-module-never-corrected, status: watchlist, last_verified: 2026-11-18}
  - {id: orgs-provider-id-check-blocks-migrate, status: watchlist, last_verified: 2026-11-18}
  - {id: crm-stage-seed-lost-on-commit-failure, status: watchlist, last_verified: 2026-11-18}
  - {id: development-workflow-intermittent-root-500, status: watchlist, last_verified: 2026-11-18}
  - {id: core-e2e-poetry-cache-install-candidates, status: watchlist, last_verified: 2026-11-18}
  - {id: orgs-personal-membership-not-owner, status: watchlist, last_verified: 2026-11-18}
  - {id: orgs-purge-unclassified-models, status: watchlist, last_verified: 2026-11-18}
  - {id: tenant-admin-org-selector, status: watchlist, last_verified: 2026-11-18}
  - {id: billing-webhook-payload-retention, status: watchlist, last_verified: 2026-11-18}
  - {id: billing-provider-erasure, status: watchlist, last_verified: 2026-11-18}
  - {id: billing-refunds-disputes, status: watchlist, last_verified: 2026-11-18}
  - {id: auth-email-verification-none, status: watchlist, last_verified: 2026-11-18}
  - {id: auth-account-deletion-no-reauth, status: watchlist, last_verified: 2026-11-18}
  - {id: notifications-pre-signature-db-read, status: watchlist, last_verified: 2026-11-18}
  - {id: media-storage-orphans, status: watchlist, last_verified: 2026-11-18}
  - {id: backups-artifact-path-trust, status: watchlist, last_verified: 2026-11-18}
  - {id: media-sync-secrets-on-argv, status: watchlist, last_verified: 2026-11-18}
  - {id: restore-lock-tmp-predictable, status: watchlist, last_verified: 2026-11-18}
  - {id: log-redaction-email-regex-quadratic, status: watchlist, last_verified: 2026-11-18}
  - {id: update-resume-records-disk-not-writes, status: watchlist, last_verified: 2026-11-18}
  - {id: update-resume-fail-closed-wedges, status: watchlist, last_verified: 2026-11-18}
  - {id: kit-csrf-meta-render-time-decision, status: watchlist, last_verified: 2026-11-18}
  - {id: tenant-m2m-mixed-through-unclassified, status: watchlist, last_verified: 2026-11-18}
  - {id: gate-recipes-not-roster-derived, status: watchlist, last_verified: 2026-11-18}
  - {id: purge-authority-check-blocks-manage-commands, status: watchlist, last_verified: 2026-11-18}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-18}
  - {id: dr-advisory-lock-loss-unfenced, status: watchlist, last_verified: 2026-11-18}
  - {id: dr-advisory-lock-zombie-session, status: watchlist, last_verified: 2026-11-18}
  - {id: dr-routed-media-sync-target-url-fallback, status: watchlist, last_verified: 2026-11-18}
  - {id: journal-import-legacy-reader-untested, status: watchlist, last_verified: 2026-11-18}
  - {id: replay-tombstone-restore-time, status: watchlist, last_verified: 2026-11-18}
  - {id: bandit-file-keyed-suppression-absorbs-new-findings, status: watchlist, last_verified: 2026-11-18}
  - {id: rule37-string-site-allowlist-file-wide, status: watchlist, last_verified: 2026-11-18}
  - {id: logging-redaction-gate-shape-only, status: watchlist, last_verified: 2026-11-18}
```

## Summary table

Open: **S1 0 · S2 1 · S3 0 · S4 5**. All six remaining are new this pass, and none regressed. The watchlist has **40** entries, and there are no accepted items.

| ID | Sev | Cat | Effort | Conf | Since |
|---|---|---|---|---|---|
| `dr-cross-db-restore-blocked-when-source-lost` | S2 | VI | Small | High | new |
| `retired-env-guard-refuses-manifest-accepted-names` | S4 | VI | Small | High | new |
| `retired-env-guard-reads-only-project-dotenv` | S4 | VI | Small | Medium | new |
| `deploy-preflight-misses-guard-refused-vars` | S4 | VI | Small | Medium | new |
| `restore-release-error-masks-completed-restore` | S4 | VI | Small | Medium | new |
| `e2e-trigger-paths-omit-roster-inputs` | S4 | VII | Trivial | Medium | new |

## Findings

Finding numbers 1–12 are retired and stay reserved. Numbering continues at 13.

### Finding 13 — withdrawn

`legacy-tombstones-not-carried-into-purge-history` is withdrawn: every trigger depends on 0.89 tombstones or artifacts, and the team does not support upgrades from 0.89 (answer, 2026-11-18). The number stays reserved.

### Finding 15 — `dr-cross-db-restore-blocked-when-source-lost` (S2)

- **Severity:** S2.
  - Rubric cell: Critical impact × Rare reachability. Once the production database is lost, the system of record cannot be recovered through the supported path. The team ranks disaster recovery as critical and purge as important but not critical (answer, 2026-11-18).
  - Preconditions: none unverified; the refusal is unconditional.
  - Reality: the generated app.
  - The defect is the documented rule itself: "MUST refuse … when a cross-database source history is unreachable" (`module_architecture.md:155-167`; `railway-operations.md:89-95`).
- **Category:** VI (fail-closed safeguard with no recovery override).
- **Confidence:** High. The resolve path was read end to end, and the docs state the same behaviour.
- **Location:** `quickscale_core/src/quickscale_core/dr_engine/_cross_database.py:323-345` (`resolve_cross_database_history`), `:352-393` (`_read_only_source_cursor`).
- **Defect.** The restore compares the artifact's recorded source identity (name, host, port) with the target. A replacement database has a different host, so the restore is cross-database. It then requires `QS_BACKUPS_SOURCE_DB_URL`, and refuses when it is unset, unreachable, unreadable, or names another database. There is no override, so the source being lost always blocks the restore.
- **Failure scenario (paper).**
  1. Production PostgreSQL is destroyed.
  2. The operator provisions a new database (new host) and runs the restore of the latest artifact.
  3. With no source URL: "Restore blocked because the backup artifact was captured from database … Declare the source database's read-only connection".
  4. With the old URL declared: "the declared read-only source connection … is unreachable".
  - Result: no supported way to restore. Pointing the source URL at the empty new database fails the identity check.
- **Refutation.**
  - The artifact's captured purge history is applied in every mode, so only purges recorded after the capture are at risk without the source.
  - Re-using the old host is not possible on a replacement database.
  - `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` relaxes only the declared source check, which still needs a reachable source. It is not used for the target comparison.
  - None survived.
- **Fix.** Add an explicit, named override, for example `--source-lost` (or `QS_BACKUPS_SOURCE_LOST=1` plus a typed confirmation). It restores using the target's history plus the artifact's captured history, skips the source read, and prints and records in the restore report that purges completed on the source after the capture time cannot be re-applied. Document it in the DR runbook. **Effort:** Small.
- **Fix files:** `_cross_database.py`, the backups restore command and `quickscale dr execute`, `railway-operations.md` and `module_architecture.md`. **Depends on:** none.
- **Verification.** A test that restores a cross-database artifact with an unreachable source plus the override: it proceeds, applies the captured history, and the report carries the warning. A test that the same restore without the override still refuses.
- **Fix risk.** An override used casually on a prod → staging copy would skip the source's later purges. Keep the normal copy path unchanged, and require the override to be explicit, logged, and never implied by `--yes`.
- **Detection signal.** The refusal text above, at the worst possible moment. Nothing exercises it today; add a DR drill that restores into a fresh database with the source offline.
- **Deliberate?** Yes. The fail-closed rule is deliberate (SA443b `414cefd0`), but it is no longer defensible now that DR is ranked above purge.

### Finding 14 — `restore-reapply-not-guaranteed-after-pg-restore` (S3)

**Status:** resolved by SA452. The durable replay-pending marker, the re-apply-before-raise path and the orgs deploy-blocking check below are in code, and the fault-injection and live-organization tests pin them. The audit re-run (SA458) verifies the fix independently.

- **Severity:** S3.
  - Rubric cell: High × Rare. The trigger is a process death, a forward-migration failure, or a source re-read failure between the committed `pg_restore` and the re-apply.
  - Preconditions: none are speculative, because a failed migration or an unreachable source on an ordinary retry suffices.
  - Reality: the generated app.
  - It violates the oracle "MUST re-apply every recorded purge inside the same guarded operation".
- **Location.** `dr_engine/_restore.py:390-421`, in `_run()`: `prepare_recorded_purge_history()` (:394), then `post_restore()` (:399), then `cross_database_history.refresh()` (:408), then `reapply_recorded_purges(purge_history)` (:421).
- **Defect.** `pg_restore` commits in one transaction and the served database is replaced at that point. The re-apply comes later, and three earlier steps can raise first:
  - the forward migration;
  - the reconciliation of the history table;
  - in a cross-database restore, the source re-read. On a re-read failure, `BackupError` is raised *before* the purges already known (`first_decision.replay_history`) are re-applied.

  The re-apply itself runs one transaction per org. Nothing durable records "re-apply pending", nothing refuses at startup, and nothing checks for a live `Organization` whose ID is in `OrganizationPurgeHistory`. The only guard is the in-process error text "retry the restore before serving it".
- **Failure scenario (paper).**
  1. An in-place restore runs with a recovery point that predates purge P of org X.
  2. `pg_restore` commits.
  3. One of these happens: the declared source URL times out on the re-read; or `post_restore` migrate fails; or the Railway one-off job is killed.
  - Result: the command exits non-zero, and org X's data is live and served. A web replica that serves meanwhile shows it. The operator has to retry; the preserved history table makes a retry heal it.
- **Refutation.**
  - The lifecycle lock excludes a concurrent purge or media sync, but it does not stop serving.
  - The history table survives `pg_restore`, so the data needed to heal is present; only the trigger to heal is missing.
  - Before SA437 such a restore was refused outright, so the window is new in this delta.
- **Fix.**
  - On a refresh failure, re-apply `purge_history` before raising.
  - Write a durable "replay pending" marker into the preserved history table before `pg_restore`, and clear it after the re-apply.
  - Add an orgs system check (or readiness gate) that errors while a marker is present, or while a live org has a completed history row.

  **Effort:** Medium.
- **Fix files.** `_restore.py`, `_purge_replay.py`, orgs `_purge_history.py` / `apps.py` (the check).
- **Verification.**
  - A test where `refresh()` raises after `pg_restore`: the known purges must still be applied.
  - A test that seeds a history row plus a live org: the check must error.
- **Fix risk.** A startup check that errors would block a project whose history row is stale for a legitimate reason, such as an org re-created with the same UUID (unlikely). Make it a deploy-blocking check, not a request-time 500.
- **Detection signal.** The restore command's non-zero exit with "Retry the restore before serving it". Nothing durable records it after that.
- **Deliberate?** The error text shows the authors knew about the window. No durable guard was chosen. Age: SA437 `68c42828`.

### S4 findings

- **`retired-env-guard-refuses-manifest-accepted-names`.**
  - Location: `runtime/_env_retirement.py:84-90` (prefix rule) against `backups/module.yml:93-107` and the other `*_env_var` patterns in billing, notifications, storage and analytics.
  - Defect: the manifests accept any `[A-Z][A-Z0-9_]*` name and exclude only the old default. A custom `QUICKSCALE_S3_SECRET` (which sa372b says to "keep unchanged") or a `QS_*_DATABASE_*` name is therefore refused by every Django process. The advice names a `QS_*` name that no setting reads. The same prefix rewrite also gives wrong advice for `QUICKSCALE_MODE` (`QS_MODE`; orgs reads `QS_ORGS_MODE`).
  - Effect: the deploy fails at predeploy, and the old release keeps serving.
  - Fix: add `^QUICKSCALE_` and `_DATABASE_` to every `*_env_var` exclusion, so `plan` refuses up front. Also consult the module rename maps before the prefix rewrite.
- **`retired-env-guard-reads-only-project-dotenv`.**
  - Location: `runtime/_env_retirement.py:96-110`.
  - Defect: the guard reads `BASE_DIR/.env`, but the settings' `decouple.config` searches from `settings/` upward and prefers `settings.ini`. A retired name in a file decouple actually reads is missed, so its value is silently ignored. A `.env` decouple never reads can also trigger a refusal.
  - Fix: resolve the file through decouple's own `AutoConfig` search path.
- **`deploy-preflight-misses-guard-refused-vars`.**
  - Location: `quickscale_cli/.../_deploy_service_config.py:27-31, 66-89`.
  - Defect: `quickscale deploy railway` checks only three `RUNTIME_*` names, and only when they are non-empty and no `QS_RUNTIME_*` is present. The startup guard refuses any present retired name, so the deploy mutates Railway and pushes an image whose predeploy then fails.
  - Fix: call `require_no_retired_env_vars` on the Railway variable map in the preflight.
- **`restore-release-error-masks-completed-restore`.**
  - Location: `dr_engine/_lock.py:238-248`; `backups/.../quickscale_backups_restore.py:197-199`.
  - Defect: an advisory-lock release error after a successful restore raises. The command then marks the artifact FAILED and reports failure, without saying the database was already replaced. The orgs purge wrapper does say so (`_purge_support.py:219-229`).
  - Fix: on a release-only error, report success with a warning, or add a note that the restore completed.
- **`e2e-trigger-paths-omit-roster-inputs`.**
  - Location: `.github/workflows/e2e.yml:17-70` (the generated trigger region) against `:187`, which reads `scripts/workspace_packages.py`.
  - Defect: a PR that changes `workspace_packages.py`, `gate_registry.json`, `quickscale_cli/pyproject.toml` or `quickscale/pyproject.toml` does not run E2E, although the E2E wheel build reads them since SA430. A break first shows on a later PR or at the release tag.
  - Fix: add those paths to the generator of the trigger region. **Effort:** Trivial (quick win).

## Safeguard matrix

V = verified at the named layer; U = unverified (the missing evidence is named); N/A = inapplicable. Rows the delta did not touch keep their 2026-11-15 and 2026-11-17 basis.

| Population | Auth / scope | Input / authority | Exclusion / resource | Atomicity / errors |
|---|---|---|---|---|
| DR restore, in place | V privileged role (SA435) | V target history plus tombstone corroboration | V advisory lock (SA442); watch unfenced loss | **F14** re-apply after commit, no durable marker |
| DR restore, cross-db | V read-only source session | V source history; **F15** no override when the source is lost | V lock on target only | **F14** refresh failure skips the known re-apply |
| DR capture | V identity (SA407/SA443a) | V captured history and identity | V creation lock | V migration identity |
| Media sync | V privileged role | V destination tombstones and history | V lock; watch the routed fallback | V effects proof required |
| Orgs purge | V exact confirmation | V database history sole authority (SA444b) | V advisory lock | V heal keeps completion time (SA409) |
| Journal import | V operator-only command | U legacy reader tests deleted (watch) | V lease check | V idempotent rerun |
| Startup env guard | N/A | **S4 env-guard** prefix vs manifest grammar; wrong file | N/A | V names only, no values echoed |
| LOGGING handlers | N/A | U the gate checks the filter name, not the class (watch) | N/A | V generated settings redact |
| Gates / CI / publish | V roster fails closed | U Bandit file-scope suppressions (watch) | N/A | U E2E path filter (S4) |

## Fix order and batching

- **Batch H (restore):**
  1. `dr-cross-db-restore-blocked-when-source-lost` (S2): add the source-lost override and the runbook entry.
  2. `restore-reapply-not-guaranteed-after-pg-restore`.

  Both touch the restore path, so land them in that order to avoid conflicts.
- **Batch I (env guard):** `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`. They share `_env_retirement.py`, and the preflight should reuse the guard.
- **Batch J:** `restore-release-error-masks-completed-restore`. It is independent.
- **Batch K:** `e2e-trigger-paths-omit-roster-inputs`. It is an independent quick win.

Batches H–K can run in parallel.

## Per-subsystem verdicts

- **DR engine:** produced F14 and F15 (F13 withdrawn).
  - The SA435 and SA442 closures are verified.
  - The lock and cross-database edge cases are on the watchlist.
- **Orgs purge history:** clean. The unique constraints, the exclusion from `pg_dump`, the control-plane classification and the idempotent import were all verified.
- **Runtime / generator:** produced the three env-guard S4s.
  - SA432 holds for generated settings; the gate's weakness is on the watchlist.
  - SA433 is verified.
- **Pipeline:** produced the E2E S4. The roster stations agree today; their divergent path rewrites are handed off as coherence.
- **CRM, billing, auth, notifications, social, forms, blog, CLI and UI kit:** no production delta.

## Clean sweeps and rejected candidates

- **SA435 bare-resolver regression:** killed. The only bare calls are inside `resolve_guarded_backup_connection`.
- **SA434 error echoing a secret value:** killed. A sentinel probe printed names only.
- **History row deleted by purge, or overwritten by an older dump:** killed. The table is control-plane, has no RLS and no FK, is excluded from `pg_dump`, and has unique `organization_id` and `purge_id`.
- **`legacy file lease is one-directional during rolling upgrade`:** rejected. No release ever shipped the file lease (0.89.0 has only the creation lock and the restore advisory lock).
- **`check_release_published` accepts an empty release set:** rejected. The build step's empty-roster check aborts first, and module constraints still fail.
- **Coverage-list `$(…|tr)` without pipefail:** rejected. It affects coverage upload only, with no defect consequence.
- **zizmor's 59 hits:** none are on delta lines. The earlier leads stay pending, not findings.
- **Weakened tests:** none (see coverage).
- **Merge `580bfc99`:** only the roadmap was resolved by hand, and the contract loads 130 unique steps.

## Structural smells

- **Restore is a multi-step, non-atomic sequence over a served database.** `pg_restore`, migrate and re-apply run on separate connections, outside the lock session. F14 is the ticket-sized repair; a restore-then-swap (restore into a new database, then cut over) is the structural option.
- **The gate roster drives section lists but not recipes or path rewrites.** This is carried; see `gate-recipes-not-roster-derived` and the coherence hand-off.

## Tooling gaps

- **A DR drill test that restores into a fresh database with the source offline.** It would have caught F15.
- **A fault-injection unit test that raises at each post-`pg_restore` step** and asserts the re-apply or the marker. It would have caught F14.
- **A manifest-option check that every `*_env_var` pattern excludes the names the SA434 guard refuses.** It would have caught the env-guard S4.
- **A generated-trigger-region check that covers every file the E2E job reads.**
- **A Bandit suppression `max_count`, or a line-hash key**, so a new finding in a suppressed file is not absorbed.

## Watchlist and accepted trade-offs

No team-accepted items. "Not fired" means the mechanism remains and no trigger evidence was found.

| ID | Concern / why not a finding | Trigger | This pass |
|---|---|---|---|
| `apply-yes-auto-confirms-destructive-remote` | `--yes` takes destructive defaults | automation expecting only non-destructive prompts | not fired (no CLI delta) |
| `orgs-role-mixin-checks-request-org` | the mixin checks the request org, not the URL slug | a path that sets `request.org` for a non-superuser | not fired |
| `backups-upload-restore-by-model-permission` | upload restore by model permission plus env gate | permission granted to non-superuser staff | not fired |
| `single-sync-worker-vendor-calls` | one sync worker plus vendor latency | evidenced capacity exhaustion | not fired |
| `social-config-error-served-200` | config errors served as 200 | a new raise site | not fired |
| `account-deletion-hook-exception-text` | hook exception text is flashed | a documented host hook | not fired |
| `deploy-existing-settings-module-never-corrected` | deploy keeps an existing settings module | an old service fails to boot | not fired |
| `orgs-provider-id-check-blocks-migrate` | a conformance ERROR blocks migrate | a step not listing it | not fired |
| `crm-stage-seed-lost-on-commit-failure` | the stage seed is lost if `on_commit` fails | an org without stages | not fired |
| `development-workflow-intermittent-root-500` | unreproduced root 500 | recurrence with a traceback | not fired |
| `core-e2e-poetry-cache-install-candidates` | Poetry install-candidates failure | recurrence | not fired (cache step unchanged) |
| `orgs-personal-membership-not-owner` | any membership in a personal org is treated as personal | an invitee in a personal org | not fired |
| `orgs-purge-unclassified-models` | a plain `organization_id` model survives purge | a project adds one | not fired |
| `tenant-admin-org-selector` | the admin trusts a POST/GET org UUID | non-superuser staff | not fired |
| `billing-webhook-payload-retention` | full PII in webhook payloads | a retention policy | not fired |
| `billing-provider-erasure` | no provider-side erasure | a policy requires it | not fired |
| `billing-refunds-disputes` | refund and dispute events ignored | they enter the contract | not fired |
| `auth-email-verification-none` | no email verification | a capability granted on an email match | not fired |
| `auth-account-deletion-no-reauth` | deletion needs no re-authentication | the threat model requires it | not fired |
| `notifications-pre-signature-db-read` | settings read before the signature check | sustained abusive traffic | not fired |
| `media-storage-orphans` | direct row deletion orphans objects; a re-apply for orgs the archive already omits runs no media pass | an erasure obligation | not fired; surface noted |
| `backups-artifact-path-trust` | trusts a restored row's paths; `source_purge_history` in an artifact row now drives the re-apply, and malformed capture keys on the report path degrade to legacy in-place | a crafted row reaches the admin | not fired; surface grew |
| `media-sync-secrets-on-argv` | cloud secrets on argv; the bridge's `--dry-run` also prints its kwargs | a shared host or CI runner | not fired |
| `restore-lock-tmp-predictable` | an unconfigured process falls back to a `/tmp` lease | a supported run without project state | not fired |
| `log-redaction-email-regex-quadratic` | quadratic redaction (re-measured, unchanged); SA432 added no log site | tens of KB of request-controlled text logged | not fired |
| `update-resume-records-disk-not-writes` | the resume records disk digests, not written bytes | lost-edit report | not fired (no CLI delta) |
| `update-resume-fail-closed-wedges` | fail-closed resume wedges | users hit it | not fired |
| `kit-csrf-meta-render-time-decision` | the CSRF meta is decided at render time (fails safe) | a marked view with an htmx action outside a form | not fired |
| `tenant-m2m-mixed-through-unclassified` | a mixed M2M has no org column | a module adds one | not fired |
| `gate-recipes-not-roster-derived` | Make keeps one recipe block per section, unchecked against the roster; SA429/SA430 did not close it | a sixth workspace package | not fired (five sections) |
| `purge-authority-check-blocks-manage-commands` | the retired-name refusal now blocks every Django process, including the import (documented in the step) | an operator who cannot remove a platform-injected variable | carried; it was missing from the prior index |
| `session-advisory-lock-pooling` | a transaction-mode pooler cannot hold a session lock; pooling is unsupported today (team answer, 2026-11-18) | pooler or PgBouncer support is added | not fired; it was missing from the prior index |
| `dr-advisory-lock-loss-unfenced` | the lock session can drop while writes on other connections continue; the loss is found only at unlock | a connection drop mid-restore while a purge starts | **new** |
| `dr-advisory-lock-zombie-session` | a dead holder keeps the lock until the server's TCP timeout; no keepalive or diagnostics | a host loss during an operation | **new** |
| `dr-routed-media-sync-target-url-fallback` | with no target URL, a routed media sync uses the source's lock and history (documented refusal on Railway's private URL) | a supported route with no target URL | **new** |
| `journal-import-legacy-reader-untested` | SA444b deleted the reader's fail-closed tests; an empty journal directory imports 0 and reports success | any install with a pre-release v90 journal | **new** (no released journal exists) |
| `replay-tombstone-restore-time` | a tombstone recreated on re-apply gets the restore time; history keeps the true time | the tombstone time is used for a decision | **new** |
| `bandit-file-keyed-suppression-absorbs-new-findings` | a file-scope suppression absorbs every future hit of its test ID in six kit files | a new `mark_safe` in a suppressed file | **new** |
| `rule37-string-site-allowlist-file-wide` | SA440 allowlist entries are file-wide, with no orphan check | a second string-form identity in an allowed file | **new** |
| `logging-redaction-gate-shape-only` | the SA432 check proves a filter *named* "redaction" and passes a no-op class or `from .x import LOGGING`; a `local.py` that inherits `LOGGING` reads as missing (a fail-closed wedge) | a project handler defined in an unprovable form | **new** |

## Questions that would change severity

All five questions from this pass were answered on 2026-11-18:
1. Upgrades from 0.89 are not supported. Effect: F13 withdrawn; `dr-legacy-artifact-cross-db-silent-inplace` retired.
2. Disaster recovery into a replacement database must work, and is critical; purge is important but not critical. Effect: `dr-cross-db-requires-live-source` promoted to F15 (S2).
3. Databases are never shared across environments, but a production → staging copy must work. Effect: `dr-cross-db-identity-collision` retired; the copy is the reviewed cross-database path, and F14 applies to it.
4. PgBouncer and pooling are unsupported for now, and may come later. Effect: `session-advisory-lock-pooling` carried with that trigger.
5. Subpath mounting is not supported. Effect: `script-name-path-prefix-gaps` retired.

## Coherence hand-offs

- The path-dependency rewrite differs across `publish.yml` (name-specific), `e2e.yml` and `install_global.sh` (generic regex), `_installed_wheel_venv.sh` (core only) and `prepare_publish.py` (its own map). The outputs are identical today, and the station guard exempts per-package workflow lines.
- Media sync reads the destination's tombstones and restore does not read the source's. With 0.89 upgrades unsupported, this is a divergence with no live defect.

## Reconciliation log

The prior log is preserved verbatim below the 2026-11-18 entries for this pass. Earlier entries (2026-11-15 through 2026-11-17, audited `ce5933b7`) remain in git history at commit `68d55acb`.

- 2026-11-18 (audited `fbe6bda9`) — **prior-deliverable integrity:** the file at this pass's start carried the `68d55acb` header but had been edited after delivery by `bcb54af8` and the `3c7a3d90` merge (SA442/SA444b text). Two IDs named in its log (`purge-authority-check-blocks-manage-commands` and `session-advisory-lock-pooling`) were missing from its index and table; both are restored to the watchlist.
- 2026-11-18 — `lifecycle-lease-host-local`: stays **resolved** (SA442), verified in code. The advisory lock is real and contends across hosts, and a live legacy lease blocks. Its caveats are filed as `dr-advisory-lock-loss-unfenced` and `dr-advisory-lock-zombie-session`.
- 2026-11-18 — `dr-restore-target-identity-unchecked` and `listing-dataerror-misattributed-to-price`: stay **resolved** (SA435, SA433), re-verified at their current anchors.
- 2026-11-18 — `kit-report-sink-unthrottled-unredacted` and every earlier-resolved ID: **carried resolved**. The delta does not touch their anchors, except the logging blocks (SA432), which were read.
- 2026-11-18 — watchlist: **carried** (33), with no trigger fired. `backups-artifact-path-trust` and `media-storage-orphans` have a grown surface (noted); `purge-authority-check-blocks-manage-commands` changed form (the env-name refusal).
- 2026-11-18 — **new open (7):** `legacy-tombstones-not-carried-into-purge-history` (S3), `restore-reapply-not-guaranteed-after-pg-restore` (S3), `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv`, `deploy-preflight-misses-guard-refused-vars`, `restore-release-error-masks-completed-restore` and `e2e-trigger-paths-omit-roster-inputs` (all S4).
- 2026-11-18 — **new watchlist (11):** `dr-advisory-lock-loss-unfenced`, `dr-advisory-lock-zombie-session`, `dr-cross-db-requires-live-source`, `dr-cross-db-identity-collision`, `dr-legacy-artifact-cross-db-silent-inplace`, `dr-routed-media-sync-target-url-fallback`, `journal-import-legacy-reader-untested`, `replay-tombstone-restore-time`, `bandit-file-keyed-suppression-absorbs-new-findings`, `rule37-string-site-allowlist-file-wide` and `logging-redaction-gate-shape-only`.
- 2026-11-18 — **counts:**
  - prior open: 0;
  - still open: 0;
  - resolved this pass: 0;
  - regressed: 0;
  - withdrawn: 0;
  - new: 7.
  Total open is **7** (S3 2 · S4 5); the watchlist is **44**.
- 2026-11-18 — **team answers applied** (questions 1–5):
  - `legacy-tombstones-not-carried-into-purge-history`: **withdrawn**. Every trigger needs 0.89 data, and 0.89 upgrades are unsupported.
  - `dr-cross-db-requires-live-source`: **promoted** to `dr-cross-db-restore-blocked-when-source-lost` (S2), because DR is ranked critical.
  - `dr-cross-db-identity-collision`, `dr-legacy-artifact-cross-db-silent-inplace` and `script-name-path-prefix-gaps`: **retired**, because their triggers can no longer occur.
  - `session-advisory-lock-pooling`: **carried**, with the trigger "pooling support added".

  Total open is **7** (S2 1 · S3 1 · S4 5); the watchlist is **40**.

### Prior log (audited `68d55acb`), preserved


- 2026-11-17 — `kit-report-sink-unthrottled-unredacted`: **resolved** (SA413 `f8bbe6cb`, `868eee88`), verified in code:
  - the kit-field allowlist refuses unknown fields;
  - the CSP and Reporting API bodies are reduced to allowlists;
  - every field is bounded, and URLs become token-stripped paths;
  - one request logs at most 10 entries plus a summary line;
  - a per-user/IP throttle on the shared production cache answers 429;
  - the forms log records a recipient count;
  - generated logging adds `RedactionFilter`, the redacting JSON formatter for tracebacks, and `RedactingAdminEmailHandler`.
  The fix-regression pass found only the quadratic regex (new watch).
- 2026-11-17 — the following stay **resolved**, with closures re-verified in code at `68d55acb` and the fix-regression pass done:
  - `crm-update-full-row-clobbers-concurrent-fields` and `crm-protected-delete-500` (SA418);
  - `generated-vitest-collects-zero-tests` (SA414); its only runtime proof skips without node or pnpm, but the static include and guard hold;
  - `listing-publish-price-range-500`, `forms-submission-date-filter-500` and `publication-partial-save-derived-fields` (SA419);
  - `dr-backup-url-error-leaks-password` and `dr-capture-verifies-wrong-database` (SA407), with the restore sibling filed as a new finding;
  - `purge-restore-no-mutual-exclusion` (SA408);
  - `org-scope-restored-cleanup-masks-error` (SA420);
  - `purge-heal-advances-completion-time` (SA409);
  - `generated-htmx-csrf-http-only` (SA416);
  - `cli-update-resume-clobbers-later-work` (SA411);
  - `kit-version-lockstep-ungated` (SA425).
  None regressed.
- 2026-11-17 — the 18 earlier-resolved IDs and the v8 log IDs listed in the 2026-11-15 entries are carried unchanged. The delta does not touch their anchors except where SA407–SA411 extended the same files, and those extensions were read.
- 2026-11-17 — watchlist: **carried** (26), with no trigger fired. `restore-lock-tmp-predictable` is further narrowed by SA410.
- 2026-11-17 — **new open (2):** `dr-restore-target-identity-unchecked` (S3) and `listing-dataerror-misattributed-to-price` (S4).
- 2026-11-17 — **post-delivery resolved (1):** `dr-restore-target-identity-unchecked` **resolved** by SA435 — capture and restore resolve through `resolve_guarded_backup_connection`, which applies the identity guard on every operation (dry run included) and the privilege guard before execution; the post-restore migration reuses the restore's guarded connection instead of re-resolving it, and the auto-discovering AST guard rejects the pre-fix bare-resolver form while accepting capture and dry run. A restore targeting a second scratch database is refused before `pg_restore`, and the SA407 capture refusal remains.
- 2026-11-17 — **new watchlist (8):** `log-redaction-email-regex-quadratic`, `lifecycle-lease-host-local`, `purge-authority-check-blocks-manage-commands`, `update-resume-records-disk-not-writes`, `update-resume-fail-closed-wedges`, `kit-csrf-meta-render-time-decision`, `tenant-m2m-mixed-through-unclassified`, `gate-recipes-not-roster-derived`.
- 2026-11-17 — **counts:**
  - prior open: 1;
  - still open: 0;
  - resolved this pass: 1;
  - regressed: 0;
  - withdrawn: 0;
  - new: 2.
  Total open is **0** (S3 0 · S4 0); the watchlist is **34**.
- 2026-11-17 — `listing-dataerror-misattributed-to-price`: **resolved** (SA433), verified in code:
  - only a parsed price outside its column's bounds or a database error that names the column
    becomes a `price` field error;
  - every other `DataError` raises the module's generic `ListingPublishError` and logs the
    unexpected write failure;
  - the publish API answers an unattributed write error with its 500 `publish_failed` shape, while
    an out-of-range price still answers the shaped `price` field error.
  Total open after SA433 was **1** (S3 1 · S4 0); SA435 then resolved the S3, so the current total is **0** and the watchlist stays **34**.
- 2026-11-18 — `lifecycle-lease-host-local`: **resolved** (SA442). The lifecycle lease is a PostgreSQL session advisory lock on the target database, acquired over the direct privileged connection through the guarded resolver; purge, restore and media sync contend across hosts and two host spellings of one database take one lock, while a file lease from an earlier release still blocks during the transition. The `_lock.py` docstring no longer says "beside the journal". The `session-advisory-lock-pooling` watch remains: a transaction-mode pooler cannot hold a session advisory lock, so the lock connection must be direct. Watchlist **34 → 33**.

- 2026-11-18 — `restore-reapply-not-guaranteed-after-pg-restore`: **resolved** (SA452); SA458 re-verifies it independently:
  - a durable `replay_pending` marker is written to the preserved history rows immediately before
    `pg_restore` and cleared only after every recorded purge is re-applied;
  - a history-reconciliation, forward-migration or source re-read failure after `pg_restore`
    re-applies the already-known history before it raises, and the marker stays set if the process
    stops or the re-apply fails;
  - an orgs system check errors at `manage.py check` and the pre-deploy `migrate` while a marker is
    set or a live organization has a completed history row; the restore command and its forward
    migration are exempt so a retry can clear the marker.
  Total open is **6** (S1 0 · S2 1 · S3 0 · S4 5); the watchlist is **40**.
