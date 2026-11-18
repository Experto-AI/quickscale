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
- A destructive restore MUST apply the union of the target's, the restored artifact's, every retained report's and the source's purge history. It MUST re-apply every recorded purge inside the same guarded operation, and it MUST refuse when the history records no database row for a purge (`module_architecture.md:155-167`).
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

Open: **S1 0 · S2 0 · S3 0 · S4 0**. All seven new findings are resolved after the re-run. The watchlist has **40** entries, and there are no accepted items.

| ID | Sev | Cat | Effort | Conf | Since |
|---|---|---|---|---|---|

## Findings

Finding numbers 1–12 are retired and stay reserved. Numbering continues at 13.

### Finding 13 — withdrawn

`legacy-tombstones-not-carried-into-purge-history` is withdrawn: every trigger depends on 0.89 tombstones or artifacts, and the team does not support upgrades from 0.89 (answer, 2026-11-18). The number stays reserved.

### Finding 15 — `dr-cross-db-restore-blocked-when-source-lost` (S2) — resolved

Resolved by SA450 after the re-run: a cross-database restore accepts an explicit, typed `--source-lost <recorded source database>` acknowledgement on the backups restore command and `quickscale dr execute --database`, applies the target's, the retained reports' and artifact's history without the source read, re-applies it after `pg_restore`, and warns that purges completed on the source after the newest retained capture cannot be re-applied. The backups command records the acknowledgement on the restored artifact's metadata, and the DR execute report stores it in the promotion-verification record. The normal copy path and the fail-closed refusal without the acknowledgement remain. The number stays reserved; the fix-regression evidence is in the reconciliation log.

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

- **`retired-env-guard-refuses-manifest-accepted-names` — resolved (SA454).** Every `*_env_var`
  pattern in the five manifests refuses the `^QUICKSCALE_` prefix and the `_DATABASE_` marker, so
  `plan` refuses a name the startup guard would refuse, and the guard reads the module manifests'
  `retired_settings` rename maps before the prefix rewrite (`QUICKSCALE_MODE` names
  `QS_ORGS_MODE`). The manifest-option conformance test cross-checks each pattern against the
  guard's own refusal and pins the accepting controls.
- **`retired-env-guard-reads-only-project-dotenv` — resolved (SA454).** The guard resolves the
  configuration file through decouple's `AutoConfig` search path from the settings package
  directory (`settings.ini` before `.env`; nearest directory first, then parents), so it reads the
  file decouple reads and no other.
- **`deploy-preflight-misses-guard-refused-vars` — resolved (SA454).** `quickscale deploy railway`
  calls the shared `require_no_retired_env_vars` on the live Railway variable map before its first
  remote mutation; the runtime-role names keep their rotation-specific message first, and every
  other retired name is refused with its replacement.
- **`restore-release-error-masks-completed-restore` — resolved (SA453).** The lifecycle lease
  raises a dedicated `BackupLockReleaseError` when its body completed and only the release
  failed; the restore wrapper converts it into a `lifecycle_lock_release_failed` warning on the
  completed result, so every warning the restore already carried survives and the backups restore
  command reports the completed restore and the replaced database without marking the artifact
  failed. A body failure still re-raises the original error with the release failure as a note,
  so a real restore failure still marks the artifact failed. Tests pin both directions and the
  release-only file-lease path.

## Safeguard matrix

V = verified at the named layer; U = unverified (the missing evidence is named); N/A = inapplicable. Rows the delta did not touch keep their 2026-11-15 and 2026-11-17 basis.

| Population | Auth / scope | Input / authority | Exclusion / resource | Atomicity / errors |
|---|---|---|---|---|
| DR restore, in place | V privileged role (SA435) | V target history, retained reports and tombstone corroboration (SA451) | V advisory lock (SA442); watch unfenced loss | V re-apply after commit; durable replay-pending marker and deploy-blocking check (SA452); a release-only failure reports completion (SA453) |
| DR restore, cross-db | V read-only source session | V source history and retained reports; F15 override delivered (SA450, SA451) | V lock on target only | V refresh failure replays the known history; marker retained (SA452); a release-only failure reports completion (SA453) |
| DR capture | V identity (SA407/SA443a) | V captured history and identity | V creation lock | V migration identity |
| Media sync | V privileged role | V destination tombstones and history | V lock; watch the routed fallback | V effects proof required |
| Orgs purge | V exact confirmation | V database history sole authority (SA444b) | V advisory lock | V heal keeps completion time (SA409) |
| Journal import | V operator-only command | U legacy reader tests deleted (watch) | V lease check | V idempotent rerun |
| Startup env guard | N/A | V every *_env_var pattern refuses prefix/marker names; decouple search path; deploy preflight refuses first (SA454) | N/A | V names only, no values echoed |
| LOGGING handlers | N/A | U the gate checks the filter name, not the class (watch) | N/A | V generated settings redact |
| Gates / CI / publish | V roster fails closed | U Bandit file-scope suppressions (watch) | N/A | V E2E path filter covers every wheel-build input (SA455) |

## Fix order and batching

- **Batch H (restore):**
  1. `dr-cross-db-restore-blocked-when-source-lost` (S2): **delivered by SA450** (typed `--source-lost`, capture-only history, warning and artifact record); the retained-report union was delivered by SA451.
  2. `restore-reapply-not-guaranteed-after-pg-restore`.

  Both touch the restore path, so land them in that order to avoid conflicts.
- **Batch I (env guard):** `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`. They share `_env_retirement.py`, and the preflight reuses the guard. **Delivered by SA454**: the manifests refuse the prefix and marker shapes at `plan`, the guard reads decouple's file and the module rename maps, and the deploy preflight applies the guard to the live variable map.
- **Batch J:** `restore-release-error-masks-completed-restore`. **Delivered by SA453**; it was independent.

Batches H–J can run in parallel.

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

- **A DR drill test that restores into a fresh database with the source offline.** It would have caught F15. Partially delivered by SA451: the orgs acceptance restores an older report into a target with no purge evidence while a newer retained report supplies the only purge record, and the source read is asserted off; the fresh-database/source-offline end-to-end drill remains open.
- **A fault-injection unit test that raises at each post-`pg_restore` step** and asserts the re-apply or the marker. It would have caught F14.
- **A manifest-option check that every `*_env_var` pattern excludes the names the SA434 guard refuses.** It would have caught the env-guard S4.
- **A release-only lock fault test.** It would have caught the lock-release S4: fail only the lifecycle release after a successful restore and assert the command reports completion with a warning and leaves the artifact restored. Delivered by SA453.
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
- 2026-11-18 (post-delivery) — `dr-cross-db-restore-blocked-when-source-lost`: **resolved** (SA450), verified in code and tests:
  - The backups restore command and `quickscale dr execute --database` accept `--source-lost SOURCE_DATABASE`; the value must exactly match the artifact's recorded source database name.
  - The override skips the source read, keeps the artifact's captured history, and the post-`pg_restore` refresh returns that same captured history instead of re-reading the lost source.
  - The restore report emits `source_lost_purges_not_reapplied`, the restored artifact's metadata records `source_lost_acknowledgement`, and the purge-replay warning names the source as acknowledged lost and unread rather than claiming it was read.
  - A mismatched name, a same-database restore, or an artifact with no capture identity refuses before any destructive step; a declared `QS_BACKUPS_SOURCE_DB_URL` is ignored, and `--allow-production` and `--yes` do not imply the acknowledgement.
  - Fix-regression: the normal copy path, the captured-history union and the fail-closed refusals are unchanged; the new tests cover the override, the refusal controls, the command and CLI forwarding, and the PostgreSQL dry-run acceptance.
  Total open is **6** (S2 0 · S3 1 · S4 5).
- 2026-11-18 — **post-delivery resolved (1):** `e2e-trigger-paths-omit-roster-inputs` **resolved** by SA455 — the generated E2E path filter now lists `scripts/workspace_packages.py`, `scripts/gate_registry.json`, `quickscale_cli/pyproject.toml`, `quickscale/pyproject.toml`, `VERSION` and `README.md`, and the gate-parity check derives or pins every wheel-build input and fails when the allowlist stops covering one (rejecting controls: each input removed alone). Total open is **4** (S1 0 · S2 0 · S3 0 · S4 4); the watchlist is **40**.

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
  Total open is **5** (S1 0 · S2 0 · S3 0 · S4 5); the watchlist is **40**.

- 2026-11-18 — `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`: **resolved** (SA454); SA458 re-verifies them independently:
  - every `*_env_var` pattern in backups, billing, notifications, storage and analytics refuses a name starting with `QUICKSCALE_` or containing `_DATABASE_`, so `plan` refuses the shape instead of rendering a read the startup guard refuses;
  - the guard reads the configuration file `python-decouple` reads (`settings.ini` before `.env`; nearest directory from the settings package upward, then parents) and consults each module manifest's `retired_settings` rename map before the prefix rewrite, so `QUICKSCALE_MODE` names `QS_ORGS_MODE` and a removed setting names its removal;
  - `quickscale deploy railway` applies the same refusal to the service's live Railway variable map before its first remote mutation, so a service with any retired name never reaches a variable write or a deploy;
  - rejecting and accepting controls: a `QUICKSCALE_*` or `QS_*_DATABASE_*` custom variable name is refused at plan while a genuinely custom name passes; the guard refuses a retired name in the file decouple reads and ignores a `.env` it does not read; the preflight refuses before the batch variable write and passes a current-name map.
  With SA455 landed too, total open is **1** (S1 0 · S2 0 · S3 0 · S4 1); the watchlist is **40**.

- 2026-11-18 — `restore-release-error-masks-completed-restore`: **resolved** (SA453); SA458 re-verifies it independently:
  - a release-only failure after the lease body completes raises `BackupLockReleaseError`, and a
    body failure still re-raises the original error with the release failure as a note;
  - the restore wrapper appends a `lifecycle_lock_release_failed` warning to the completed result
    instead of raising, so the restore's existing media and source-lost warnings survive; the
    backups restore command prints them with the completion message, leaves the artifact restored
    and does not write `failed`, while a restore failure still records `failed`;
  - the tests pin the advisory release-only path, the body-failure note, the file-lease release-only
    path, the preserved warnings, and the command's output for both warnings and a restored
    artifact.
  Total open is **0** (S1 0 · S2 0 · S3 0 · S4 0); the watchlist is **40**.
