Audited: c0fbb0d5 (v90) · 2026-11-18 · working tree dirty (only the companion `docs/others/arch-audit.md` and this audit's own deliverable) · repository public · prompt: deep-technical-audit v9 · run: complete

Source snapshot: HEAD `c0fbb0d5`. The staged diff is empty. Excluding both audit deliverables, the unstaged source diff is empty, and there are no untracked inputs. The snapshot did not drift during the pass. The same-snapshot orientation artifact from the prior pass (`fbe6bda9`) was read as a lead and then re-derived for the delta. No private companion was needed, because the one open finding is not an exploitable security defect.

## Orientation summary

**What QuickScale is.** A Python 3.14 / Django 6 code generator with a CLI, a runtime library (including `dr_engine`), a first-party UI kit and twelve embedded Django modules. Nothing about the archetype changed in this delta.

**Deployment realities.** Unchanged:
- (a) the developer CLI and the maintainer release toolchain;
- (b) the generated applications: Django, PostgreSQL 18 with FORCE RLS, multi-tenant orgs, Railway in production and Docker in development.

**Visibility.** The repository is public, and there is no `SECURITY.md`.

**New entry points this pass:**
- `--source-lost SOURCE_DATABASE` on `quickscale_backups_restore` and on `quickscale dr execute --database` (SA450);
- `requires_system_checks = []` on the restore and DR-bridge commands, so both run while the new deploy-blocking check is red;
- the orgs system check `check_purge_history_reconciled` (E005/E006), which runs in `manage.py check` and in the pre-deploy `migrate`;
- the Railway deploy preflight, which now applies the startup env guard to the live variable map (SA454).

**Crown jewels.** Unchanged: tenant data, credentials and keys, billing payloads, media, database and media backups, the database purge history (now also carrying the replay-pending marker), local project files and the release pipeline.

**Configuration axes, new this pass:**
- a source declared vs acknowledged lost;
- a retained-report catalog that is empty vs populated;
- a forward restore (`post_restore`) vs an exact restore;
- a PostgreSQL vs a file lifecycle lease when the release fails.

**Declared oracles checked:**
- A destructive restore MUST union the target's, the artifact's, every same-source retained report's and the source's history, and MUST refuse on an unreadable retained report (`module_architecture.md:157-174`, SA451).
- The source-lost acknowledgement MUST name the recorded source database, MUST skip the source read, MUST ignore a declared URL and MUST NOT be implied by another flag (SA450).
- A durable replay-pending marker is written before `pg_restore` and cleared only after a complete re-apply; the orgs check blocks deploys while it is set (SA452, orgs README).
- A release-only lock failure reports the completed restore (SA453).
- The env guard, the manifests and the deploy preflight agree (SA454).

**Data sensitivity.** Unchanged. The marker row holds the nil organization UUID, a fixed purge UUID and a timestamp.

**Guarantees and platforms.** Unchanged: Django 6.0.x and PostgreSQL 18. `pg_restore --single-transaction` runs at `primitives.py:397`, and a transaction-mode pooler is unsupported.

**Rerun delta.** `fbe6bda9..c0fbb0d5` has 14 non-merge commits and 8 merges, touching 85 files (+5.1k/−1.0k). About 1.6k lines of that are production code.
- Behavioural commits: SA450 through SA456. All are review-tracked (roadmap entry plus CHANGELOG).
- Housekeeping: five roadmap rebalances, `a7a1292f`, and SA452's matrix reconciliation `c9762799`.
- The merges only integrate track branches; none carries hand resolutions in production code.
- Several delivery commits (SA450, SA452–SA455) edited this deliverable under the old `fbe6bda9` header to mark their own closures. This pass treated those edits as claims and verified each one in code.
- No unreviewed behavioural commit was found.

### Coverage and residual risk

- **Delegation.** None. The delta was small enough to read serially in full; the ledger is in the session scratchpad.
- **Read in full:**
  - the production diffs of `_restore.py`, `_purge_replay.py`, `_lock.py`, `_cross_database.py`, `_report.py`, `recovery.py`, `adapter.py`, `persistence.py` (core and backups) and `purge_authority.py`;
  - orgs `_purge_history.py`, `models.py`, migration 0004, `apps.py` and `checks.py:741-890`;
  - `_env_retirement.py`, `settings.py`, `_deploy_service_config.py` and `deployment_commands.py`;
  - `dr_commands.py`, `_dr_adapter.py` and both backups commands;
  - the `e2e.yml`, `gate_registry.json` and rule-37 deltas.
- **Sampled:** `check_gate_parity.py`, and the test bodies (through their diffs and removed-assertion grep).
- **Skipped:** every module with no production delta (CRM, billing, auth, notifications, social, forms, blog, the UI kit), plus live PostgreSQL, Docker, Railway, CI and CVE feeds.
- **Tools.** No scanner was re-run, because the pipeline delta is six path-filter lines and a JSON list.
- **Empirical checks:**
  - `poetry run pytest` on `test_dr_engine_restore_purge_replay.py`, `test_dr_engine_lock.py`, `test_env_retirement_contract.py` and `test_purge_history_registry.py`: **132 passed**. The coverage threshold failure is expected for a partial run, and no tracked file changed.
  - No PostgreSQL-backed test ran.
- **Category activation:** `active: I–X · inert: X mobile/desktop, GraphQL/RPC, data-stream, ML/LLM, firmware, native/FFI · archetypes: generator, CLI, library, service, multi-tenant, deploy-config · produced: VI`.
- **Sibling sweep:**
  - Every reader of the purge-history table was checked for the new nil-UUID marker row: the ORM reader (`_purge_history.py:148`), the source and routed-media reader (`_cross_database.py:654-686`), the capture path (through the ORM reader), the check (`checks.py:856`) and the purge writer (`_purge_support.py`). All of them filter it or never read it.
  - Every command that must run while E005 is red was checked: the restore command, the DR bridge, and the post-restore `migrate --skip-checks`.
- **Variant analysis.**
  - SA452's pattern is "durable state written before a destructive step". Its sibling question is "who clears it when the destructive step itself fails?", and that produced F16.
  - SA453's pattern was checked on the file-lease path too: a body failure re-raises the original error, and a release-only failure raises `BackupLockReleaseError`.
  - SA451's retained-report reader was checked against an alias host. A mismatched identity makes the restore cross-database, and that path fails closed.
- **Fix-regression pass:**
  - SA452 adds a marker that no non-destructive path can clear (F16). Its fallback replay can run on an older schema (watchlist).
  - SA450 compares only the database name (watchlist).
  - SA451, SA453, SA454 and SA455 are verified with no new failure mode.
- **Test-diff pass.** No test got weaker.
  - The four removed assertions were replaced by stricter equivalents: the `--skip-checks` argv, the pattern-and-retired-name pair, and `metadata_updates` in the persistence call.
  - The eight added lines matching "skip" are test names, not `skip` markers.
- **Chains.** F16 combined with `dr-advisory-lock-zombie-session` can wedge deploys while the lock is still held. No pairing raises the severity.
- **Failure scenarios (§3b):**
  - Interrupted between steps: SA452 is verified for a death after `pg_restore`; a death *in* `pg_restore` produced F16.
  - Committed, reply lost: if a `pg_restore` commit acknowledgement is lost, keeping the marker is the right fail-closed call; F16 asks only for a non-destructive clear path.
  - Versions differ: migration 0004 is recorded only when the preserved table already has the column (`_purge_history.py:122-127`). Verified.
  - Authority withdrawn: no delta.
  - Live interleavings were not run.
- **What this silence does not license.** No claim about live `pg_restore` interruption on Railway, about how Railway handles a pre-deploy `migrate` blocked by E005, about the unread modules, or about dependency advisories.

## Machine-readable index

```yaml
schema: tech-audit/v7
audited: c0fbb0d5
run: complete
continuation:
  units:
    - {id: I-correctness, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: II-concurrency, state: complete, runs_sampled: 0, last_basis: c0fbb0d5, note: "marker vs lease, release-only failure"}
    - {id: III-security, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: IV-resources, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: V-performance, state: sampled, runs_sampled: 4, last_basis: c0fbb0d5, note: "justified: delta adds no hot path; the retained-report scan runs once per restore"}
    - {id: VI-error-handling, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: VII-dependencies-pipeline, state: sampled, runs_sampled: 4, last_basis: c0fbb0d5, note: "justified: pipeline delta is path filters only; no CVE feed offline"}
    - {id: VIII-tests, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: IX-data-handling, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: X-archetypes, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: matrix, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: variant-analysis, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: closure-reconciliation, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: fix-regression, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: test-diff, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: watchlist-evaluation, state: complete, runs_sampled: 0, last_basis: c0fbb0d5}
    - {id: failure-scenarios, state: sampled, runs_sampled: 4, last_basis: c0fbb0d5, note: "justified: paper traces cover every SA452 step boundary; a live interruption needs a scratch PostgreSQL drill"}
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
  - {id: source-lost-name-only-confirmation, status: watchlist, last_verified: 2026-11-18}
  - {id: post-restore-failure-replays-on-old-schema, status: watchlist, last_verified: 2026-11-18}
```

## Summary table

Open: **S1 0 · S2 0 · S3 0 · S4 0**. The watchlist has **42** entries, and there are no accepted items.

No open findings.

## Findings

Finding numbers 1–15 are retired and stay reserved: F13 was withdrawn; F14 and F15 are resolved and verified this pass (see the reconciliation log). Numbering continues at 16.

### Finding 16 — `restore-marker-wedges-deploy-after-failed-pg-restore` (S3)

**Status: resolved by SA470 (2026-11-19); see the reconciliation log.** The text below records the pass's original evidence and options; the resolution and its controls are in the log entry.

- **Severity:** S3.
  - Rubric cell: Moderate × Rare is S4. It is raised one step because the only documented recovery is destructive: another full restore, or a hand edit the check's hint forbids.
  - Trigger: `pg_restore` exits non-zero after the marker was written (connection drop, disk full, a dump error under `--exit-on-error`).
  - Reality: the generated app. It violates no oracle. The orgs README lists only "a process death, a failed forward migration or an unreachable source" as marker-leaving cases.
- **Category:** VI (failure-path default), with a §4.I partial-failure angle.
- **Confidence:** High. The path was read end to end, and no clear path exists outside `clear_organization_purge_replay_pending`.
- **Location.**
  - `recovery.py:626-628`: `before_restore()` is called, then `runner(command, env=env)`.
  - `_restore.py:428-453`: the marker callback, and the `_execute_restore_for_resolved_source` call that sits outside the try at `:483`.
  - `_purge_history.py:176` (the marker writer) and `:219` (the only clearer).
  - `checks.py:849` (E005) and `:885` (E006).
- **Defect.** The marker is written immediately before `pg_restore`. When `pg_restore` exits non-zero, the server may have aborted the transaction (rolled back) or the acknowledgement may have been lost (possibly committed); either way the `BackupError` from `primitives.py:193-195` escapes `_run()` before the SA452 try block, so nothing clears the marker and the durable state does not prove which outcome occurred. E005 then fails `manage.py check` and the pre-deploy `migrate`. Two other effects:
  - In a cross-database restore, the marker writer has also upserted the source's history rows for organizations that are still live on the target, so E006 fires as well.
  - The check's hint ("Run the restore again… Do not delete the marker by hand") leaves a destructive restore as the only sanctioned way to unblock deploys.
- **Failure scenario (paper).**
  1. An operator runs `quickscale_backups_restore <id> --execute` against production during an incident.
  2. The validations pass and the marker row (nil UUID) is written.
  3. `pg_restore` loses its connection and exits non-zero. The command reports failure; the target may be unchanged or may have committed.
  4. The operator decides not to restore after all, and pushes a hotfix instead.
  - Result: the Railway pre-deploy `migrate` fails with `quickscale_orgs.E005` on every deploy, until a full destructive restore succeeds or someone deletes the row against the documented guidance.
- **Evidence.** `before_restore()` is followed by `runner(command, env=env)` (`recovery.py:626-628`). `_restore.py:483` wraps only the steps after `result.executed`. At this pass's basis, no test covered a failing runner after the marker was written: `test_marker_is_recorded_before_pg_restore`, `test_reapply_failure_leaves_the_marker_set` and `test_marker_failure_refuses_before_pg_restore` all assumed `pg_restore` succeeds or never starts. SA469 adds the runner-boundary control and the outcome matrix (see the reconciliation log).
- **Refutation.**
  - *"An ambiguous commit justifies keeping the marker."* It does: while the outcome is unproved, deployment must stay blocked and the marker must be retained. A non-zero `pg_restore` exit does not prove a rollback, so no other path may clear it until additive per-attempt evidence exists; none does until SA470.
  - *"The retry heals it."* Only by replacing the database.
  - *"`requires_system_checks = []` keeps the restore runnable."* True, but that does not help a deploy.
- **Fix.** Two parts:
  - Add a non-destructive clear path. For example, a `quickscale_orgs_clear_replay_marker` command, run under the lifecycle lease, that clears the marker only when a positive proof covers the attempt and an explicit operator action requests it; the E006 query alone is not that proof (see the SA469 evidence update below). Document it in the hint.
  - Record additive per-attempt evidence when the runner raises. That write feeds the operator action; it never clears the marker by itself.
  - **SA469 evidence update (2026-11-19).** The bounded clear path must not infer a safe rollback from a non-zero exit or from the absence of `E006`. The acceptance matrix in `quickscale_modules/orgs/tests/test_restore_replay_acceptance.py` proves a committed restore can leave the same `E005`-only state and no completion record as a rolled-back attempt, and that a cross-database marker write can raise `E006` without a commit. Bind the clear to additive per-attempt evidence (or an equivalent positive proof) under the target lease, keep `E005` while the outcome is unproved, require the explicit operator action the roadmap assigns to SA470, and leave the repair open for SA470. `docs/technical/decisions.md` §Interrupted restore recovery requires that positive proof.

  **Effort:** Small.
- **Fix files.** `_restore.py` (additive attempt evidence only; no automatic clear), orgs `_purge_history.py` plus a new management command, and the orgs README and check hint.
- **Verification.**
  - A test where the restore runner raises after `before_restore`: the marker must be clearable without a restore only with positive attempt proof, and the clear command must refuse while E006 holds and while the outcome is unproved.
  - An orgs test where E005 clears after the command runs on a proved-safe attempt.
- **Fix risk.** Clearing after an ambiguous commit would hide a real replaced database. Gate the clear on positive per-attempt evidence plus the replay invariants; the E006 query alone does not prove a rollback (SA469).
- **Detection signal.** The pre-deploy `migrate` fails with `quickscale_orgs.E005` right after a restore command that exited with "Command failed: pg_restore …".
- **Deliberate?** No sign of it. The README and the SA452 commit name only post-`pg_restore` failures. Age: SA452 `7c8bfacc` (this delta).

## Safeguard matrix

V = verified at the named layer; U = unverified (the missing evidence is named); N/A = inapplicable. Rows the delta did not touch keep their earlier basis.

| Population | Auth / scope | Input / authority | Exclusion / resource | Atomicity / errors |
|---|---|---|---|---|
| DR restore, in place | V privileged role (SA435) | V target history, retained reports (SA451) | V advisory lock (SA442); watch unfenced loss | V marker and re-apply after commit (SA452); release-only failure reported (SA453); V marker left by a failed `pg_restore` is reconciled by a proved-rollback clear (SA470) |
| DR restore, cross-db | V read-only source session | V source, retained reports, typed `--source-lost` (SA450); watch name-only match | V lock on target only | V refresh failure replays known history; a failed copy's imported E006 rows are refused by the reconciliation tool (SA470) |
| DR capture | V identity (SA407/SA443a) | V captured history (marker row filtered) | V creation lock | V migration identity |
| Media sync | V privileged role | V destination history (marker row filtered at `_cross_database.py:686`) | V lock; watch routed fallback | V effects proof required |
| Orgs purge | V exact confirmation | V database history sole authority | V advisory lock | V heal keeps completion time |
| Orgs deploy check (new) | N/A | V E005 marker / E006 live-purged | N/A | V proved-rollback clear path (SA470); unproved, stale and cross-database states refuse |
| Journal import | V operator-only | U legacy reader tests deleted (watch) | V lease check | V idempotent rerun |
| Startup env guard | N/A | V manifests, decouple search path, deploy preflight (SA454) | N/A | V names only, no values echoed |
| LOGGING handlers | N/A | U gate checks the filter name (watch) | N/A | V generated settings redact |
| Gates / CI / publish | V roster fails closed | U Bandit file-scope suppressions (watch) | N/A | V E2E path filter covers wheel inputs (SA455) |

## Fix order and batching

No fix batch remains open; SA470 resolved F16 on its own restore-path and orgs slice.

## Per-subsystem verdicts

- **DR engine:** produced F16. SA450, SA451, SA452 and SA453 are verified; F14 and F15 are resolved, and SA470 resolves F16.
- **Orgs purge history and checks:** read in full. They contribute to F16's clear path, now resolved (SA470); otherwise clean.
- **Runtime env guard and Railway preflight:** clean. All three SA454 S4s are verified closed.
- **Pipeline (`e2e.yml`, gate parity, rule 37):** clean. SA455 and SA456 are verified.
- **CRM, billing, auth, notifications, social, forms, blog, CLI (outside DR and deploy) and UI kit:** no production delta.

## Clean sweeps and rejected candidates

- **The marker row is re-applied as a purge of the nil UUID:** killed. All three readers filter it (`_purge_history.py:148`, `_cross_database.py:686`, `checks.py:856`), and capture reads through the ORM reader.
- **The marker write erases the target's `effects_completed_at`:** killed. `merge_purge_history` keeps the later non-null effects time.
- **The retained-report catalog is lost after `pg_restore`, so a retry misses newer reports:** killed. The marker writer persists every known record into the preserved history table before `pg_restore`.
- **A retained report under a host alias is silently excluded:** killed. The same alias makes the target cross-database, and that path fails closed.
- **E005 blocks the restore's own migrate or the retry:** killed. `--skip-checks` is passed (`adapter.py:381-405`), and `requires_system_checks = []` is set on both commands.
- **The `assert result is not None` after `BackupLockReleaseError` is stripped under `-O`:** rejected. The lease raises that error only after the body assigned `result`.
- **The deploy preflight refuses Railway-injected names:** killed. Only `QUICKSCALE_*`, unprefixed `RUNTIME_*` and marker-bearing `QS_*` names match, and `DATABASE_URL` is exempt.
- **Weakened tests:** none (see coverage).

## Structural smells

- **Restore is a multi-step, non-atomic sequence over a served database.** Carried. SA452 added durable detection and SA470 reconciled a proved-rollback failure; restore-then-swap remains the structural option.
- **The gate roster drives section lists but not recipes or path rewrites.** Carried.

## Tooling gaps

- **A fault test that fails the restore runner after the marker write.** It would have caught F16; SA469 adds it (`test_pg_restore_failure_after_the_marker_keeps_it_set`, plus the artifact-backed orgs control), and it stays as the regression guard.
- **A fresh-database, source-offline end-to-end DR drill.** Still open; SA451 covered the retained-report half.
- **A Bandit suppression `max_count` or line-hash key.** Carried.

## Watchlist and accepted trade-offs

No team-accepted items. "Not fired" means the mechanism remains and no trigger evidence was found in the `fbe6bda9..c0fbb0d5` delta, which touched only the DR restore path, orgs purge history and checks, the env guard and deploy preflight, and pipeline path filters.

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
| `backups-artifact-path-trust` | trusts a restored row's paths; `source_purge_history` in an artifact row now drives the re-apply, and malformed capture keys on the report path degrade to legacy in-place | a crafted row reaches the admin | not fired; surface grew again: a restored artifact's `metadata_json` now also receives `source_lost_acknowledgement`, and every retained report's `metadata_json` now feeds the restore union (SA451) |
| `media-sync-secrets-on-argv` | cloud secrets on argv; the bridge's `--dry-run` also prints its kwargs | a shared host or CI runner | not fired |
| `restore-lock-tmp-predictable` | an unconfigured process falls back to a `/tmp` lease | a supported run without project state | not fired |
| `log-redaction-email-regex-quadratic` | quadratic redaction (re-measured, unchanged); SA432 added no log site | tens of KB of request-controlled text logged | not fired |
| `update-resume-records-disk-not-writes` | the resume records disk digests, not written bytes | lost-edit report | not fired (no CLI delta) |
| `update-resume-fail-closed-wedges` | fail-closed resume wedges | users hit it | not fired |
| `kit-csrf-meta-render-time-decision` | the CSRF meta is decided at render time (fails safe) | a marked view with an htmx action outside a form | not fired |
| `tenant-m2m-mixed-through-unclassified` | a mixed M2M has no org column | a module adds one | not fired |
| `gate-recipes-not-roster-derived` | Make keeps one recipe block per section, unchecked against the roster; SA429/SA430 did not close it | a sixth workspace package | not fired (five sections) |
| `purge-authority-check-blocks-manage-commands` | the retired-name refusal now blocks every Django process, including the import (documented in the step) | an operator who cannot remove a platform-injected variable | carried; SA454 widened the refusal to the decouple search path and the Railway deploy preflight, which refuses before any remote mutation |
| `session-advisory-lock-pooling` | a transaction-mode pooler cannot hold a session lock; pooling is unsupported today (team answer, 2026-11-18) | pooler or PgBouncer support is added | not fired; it was missing from the prior index |
| `dr-advisory-lock-loss-unfenced` | the lock session can drop while writes on other connections continue; the loss is found only at unlock | a connection drop mid-restore while a purge starts | not fired; SA453 now reports a release-only failure as a warning, which does not change the unfenced-loss window |
| `dr-advisory-lock-zombie-session` | a dead holder keeps the lock until the server's TCP timeout; no keepalive or diagnostics | a host loss during an operation | not fired; no keepalive added |
| `dr-routed-media-sync-target-url-fallback` | with no target URL, a routed media sync uses the source's lock and history (documented refusal on Railway's private URL) | a supported route with no target URL | not fired (no media-sync delta) |
| `journal-import-legacy-reader-untested` | SA444b deleted the reader's fail-closed tests; an empty journal directory imports 0 and reports success | any install with a pre-release v90 journal | not fired (carried; no delta on its anchors) |
| `replay-tombstone-restore-time` | a tombstone recreated on re-apply gets the restore time; history keeps the true time | the tombstone time is used for a decision | not fired; the SA452 fallback replay recreates tombstones the same way |
| `bandit-file-keyed-suppression-absorbs-new-findings` | a file-scope suppression absorbs every future hit of its test ID in six kit files | a new `mark_safe` in a suppressed file | not fired (carried; no delta on its anchors) |
| `rule37-string-site-allowlist-file-wide` | SA440 allowlist entries are file-wide, with no orphan check | a second string-form identity in an allowed file | not fired (carried; no delta on its anchors) |
| `logging-redaction-gate-shape-only` | the SA432 check proves a filter *named* "redaction" and passes a no-op class or `from .x import LOGGING`; a `local.py` that inherits `LOGGING` reads as missing (a fail-closed wedge) | a project handler defined in an unprovable form | not fired (carried; no delta on its anchors) |
| `source-lost-name-only-confirmation` | the `--source-lost` acknowledgement compares only the recorded database `name`; on Railway every PostgreSQL database is named `railway`, so the typed value adds friction but no discrimination. The identity check has already proved the source is a different database, so nothing wrong is restored | a second lost-source mode that skips the identity comparison, or an automation that types the name | **new** |
| `post-restore-failure-replays-on-old-schema` | when `post_restore` (the forward migration) fails, the SA452 fallback re-applies the known purges against the recovery point's older schema, which the in-lease guard otherwise refuses; each org's re-apply is one transaction, so a mismatch rolls back and the marker stays set, and the migration error is demoted to a note on the replay error | a purge re-applier that is not atomic per organization, or a schema change that makes a partial purge commit | **new** |

## Questions that would change severity

1. After a restore that failed inside `pg_restore`, should the deploy stay blocked until a full restore succeeds? **Resolved by SA470:** deployment stays blocked unless the whole attempt chain is proved to have rolled back with a surviving probe; an unproved outcome keeps the marker and the retry path.

All five questions from the prior pass were answered on 2026-11-18; their effects are recorded in the prior log below.

## Coherence hand-offs

- The path-dependency rewrite differs across `publish.yml` (name-specific), `e2e.yml` and `install_global.sh` (generic regex), `_installed_wheel_venv.sh` (core only) and `prepare_publish.py` (its own map). The outputs are identical today, and the station guard exempts per-package workflow lines.
- Media sync reads the destination's tombstones and restore does not read the source's. With 0.89 upgrades unsupported, this is a divergence with no live defect.

## Reconciliation log

The `fbe6bda9` pass's log is preserved verbatim below this pass's entries. Earlier entries remain in git history at commit `68d55acb`.

- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **resolved** (SA470), verified in code:
  - The restore mints one attempt identity and records a target-database commit probe before the marker (`_restore.py`, `_purge_replay.py`). The probe is a migration-recorder row that the archive's `pg_restore --clean --single-transaction` replaces only when it commits; the host reads the archive TOC first (`primitives._archive_table_names`) and requires a **schema-qualified table definition** for the exact recorder relation, so a surviving probe is positive proof that the attempt did not commit and an absent, data-only, wrong-schema or unsupported probe is never treated as a rollback.
  - Orgs stores every attempt in the dump-excluded `OrganizationRestoreAttempt` table. A retry appends to the chain and never erases an earlier unresolved attempt; the finisher records a terminal outcome only from a confirmed probe. The evidence hooks never clear the marker.
  - `quickscale_orgs_reconcile_restore` is read-only by default and takes no lease; `--clear --attempt-id` takes the target lifecycle lease and requires a terminal `rolled_back` latest attempt whose probe survives, the same proof for every earlier attempt in the chain, an unchanged recorded history and a clear E006, then clears the marker and probes atomically. Non-terminal (including process-death) attempts, absent, unsupported or unreadable probes, stale attempts, cross-database attempts, live purged organizations and lease contention refuse without touching the marker or any purge record; the transition is idempotent. A target still at migration 0004 keeps the marker write and retry path: the evidence table is optional, and a successful restore clears the marker before the next `migrate` installs it.
  - Acceptance: the proved-rollback clear, the committed/stale/lease/E006/cross-database/unverified-archive refusals and the committed-then-rolled-back retry chain are in `quickscale_modules/orgs/tests/test_restore_replay_acceptance.py`; a real `pg_dump`/`pg_restore` drill proves the probe survives a transactional rollback and disappears on commit; the decision matrix is in `test_restore_reconciliation.py`; the begin-before-marker, failure-finish and success-no-finish controls are in `quickscale_core/tests/test_dr_engine_restore_purge_replay.py`. Total open drops to **0** (S1 0 · S2 0 · S3 0 · S4 0); the watchlist stays **42**.

- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **evidence established** (SA469); the repair remains open for SA470. The acceptance drives the real restore executor and command builder with a failing shell runner and asserts the marker exists before the `--single-transaction` command; it proves the identical marker and check state after a capture-derived write that rolls back and the same write that commits and removes its own catalog row, a post-restore failure that replays the known purge before reporting, a process stop after the commit that bypasses the fallback replay, a committed-but-unacknowledged restore whose `E006` persists until replay, and a failed cross-database attempt whose imported source rows raise `E006` for an already-live target organization. The tooling gap this pass named — a fault test that fails the restore runner after the marker write — is closed by `test_pg_restore_failure_after_the_marker_keeps_it_set`; the outcome matrix is in `test_restore_replay_acceptance.py`. Total open stays **1** (S3 1); the watchlist stays **42**.

- 2026-11-18 (audited `c0fbb0d5`) — **prior-deliverable integrity:** the file at this pass's start carried the `fbe6bda9` header but had been edited by the SA450, SA452, SA453, SA454 and SA455 delivery commits to mark their own closures. Each claim was verified in code below; none was taken from the changelog.
- 2026-11-18 — `restore-reapply-not-guaranteed-after-pg-restore` (F14): **resolved** (SA452 `7c8bfacc`), verified in code:
  - The marker is written before `pg_restore` (`recovery.py:626`).
  - The post-commit steps run inside a try that re-applies the known history before raising (`_restore.py:483-499`).
  - The marker is cleared only after a complete re-apply (`:509`).
  - E005 and E006 block `check` and `migrate`.
  - Fix-regression: produced F16 and the watchlist item `post-restore-failure-replays-on-old-schema`.
- 2026-11-18 — `dr-cross-db-restore-blocked-when-source-lost` (F15): **resolved** (SA450 `bb266c4d`), verified in code at `_cross_database.py:384-466`. The fix-regression pass produced the watchlist item `source-lost-name-only-confirmation`.
- 2026-11-18 — `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`: **resolved** (SA454 `ea32cc01`), verified at `_env_retirement.py:118-160` (manifest map, decouple `AutoConfig` search path) and `_deploy_service_config.py:70-103` (preflight before any remote mutation); the env-guard tests pass.
- 2026-11-18 — `restore-release-error-masks-completed-restore`: **resolved** (SA453 `c0fbb0d5`), verified on both lease paths (`_lock.py:210-227`, `:269-278`) and in the restore wrapper (`_restore.py:578-597`).
- 2026-11-18 — `e2e-trigger-paths-omit-roster-inputs`: **resolved** (SA455 `eab3d7a4`), verified: the `e2e.yml` paths and `gate_registry.json` trigger inputs agree.
- 2026-11-18 — SA451 (retained-report union) and SA456 (rule-37 site): verified; neither closes an audit ID.
- 2026-11-18 — watchlist: **carried** (40), with no trigger fired. `backups-artifact-path-trust` has a grown surface (noted).
- 2026-11-18 — **new open (1):** `restore-marker-wedges-deploy-after-failed-pg-restore` (S3).
- 2026-11-18 — **new watchlist (2):** `source-lost-name-only-confirmation` and `post-restore-failure-replays-on-old-schema`.
- 2026-11-18 — **counts:**
  - prior open: 4 (as edited post-delivery; 6 at its last full count);
  - still open: 0;
  - resolved this pass: 7 (F14, F15 and five S4s);
  - regressed: 0;
  - withdrawn: 0;
  - new: 1.

  Total open is **1** (S3 1); the watchlist is **42**.

### Prior log (audited `fbe6bda9`), preserved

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
