Audited: f7b918cc (v90) · 2026-11-19 · working tree dirty (only the companion `docs/others/arch-audit.md` and this audit's own deliverable) · repository public · prompt: deep-technical-audit v9 · run: complete

Source snapshot: HEAD `f7b918cc`. The staged diff is empty. Excluding both audit deliverables, the unstaged source diff is empty, and there are no untracked inputs. The snapshot did not drift during the pass. No private companion was needed, because neither open finding is an exploitable security defect.

## Orientation summary

**What QuickScale is.** A Python 3.14 / Django 6 code generator with a CLI, a runtime library (including `dr_engine`), a first-party UI kit and twelve embedded Django modules. The archetype is unchanged.

**Deployment realities.** Unchanged:
- (a) the developer CLI and the maintainer release toolchain;
- (b) the generated applications: Django, PostgreSQL 18 with FORCE RLS, multi-tenant orgs, Railway in production and Docker in development.

**Visibility.** The repository is public, and there is no `SECURITY.md`.

**New entry points this pass:**
- `quickscale_orgs_reconcile_restore`, read-only by default, with `--clear --attempt-id` (SA470);
- the dump-excluded `OrganizationRestoreAttempt` table (migration 0005), written by every restore;
- the public form page's POST, which now answers with a 303 to `?receipt=<hex>` and sets a signed, per-receipt confirmation cookie (SA467).

**Crown jewels.** Unchanged. The purge history now also carries the restore-attempt chain and the commit probe.

**Configuration axes, new this pass:**
- a target at migration 0004 vs 0005 (with or without the evidence table);
- an archive TOC that does or does not carry a schema-qualified `django_migrations` table definition;
- a prior attempt that is rolled back, committed, unknown or unfinished.

**Declared oracles checked:**
- The marker is cleared only after a complete re-apply; an unproved outcome keeps deploys blocked (SA452, SA469, `decisions.md` §Interrupted restore recovery).
- A clear needs a proved-rollback chain, a surviving probe, unchanged history and a clear E006, all under the lease (SA470).
- Paged collections order on a unique key (SA465's ordering contract).
- Public form acceptance redirects and never carries submitted values in a URL (SA467).

**Data sensitivity.** Unchanged. The attempt rows hold UUIDs, timestamps, an outcome and a bounded error detail. The confirmation cookie holds only a form primary key.

**Guarantees and platforms.** Unchanged: Django 6.0.x and PostgreSQL 18, with `pg_restore --clean --if-exists --single-transaction`.

**Rerun delta.** `c0fbb0d5..f7b918cc` has 22 non-merge commits and 10 merges, touching 119 files (+13.5k/−1.7k). About 4.8k lines of that are production code.
- Behavioural commits: SA460–SA470. All are review-tracked (roadmap entry plus CHANGELOG).
- Housekeeping: seven roadmap rebalances and `6f6a50e1`.
- The merges only integrate track branches.
- SA469 and SA470 edited this deliverable under the old `c0fbb0d5` header to mark F16 resolved. This pass treated that as a claim and verified it in code.
- No unreviewed behavioural commit was found.

### Coverage and residual risk

- **Delegation.** Two workers ran on the same model.
  - Unit `sa470`: the restore-attempt evidence, the reconcile command, and the dr_engine and purge-authority deltas.
  - Unit `rest`: SA461–SA466, the SA463 vintage gate and its CI wiring, and the DR metadata, report and adapter deltas.
  - The main agent read the forms `FormPageView` diff and re-read every card it kept at its anchors.
  - The ledger is in the session scratchpad.
- **Read in full:**
  - `_reconciliation_clear.py`, migration 0005, and the production diffs of `_restore.py`, `_purge_replay.py`, `primitives.py`, `_lifecycle.py` and forms `views.py`;
  - `_vintage_module_runtime.py` and `_vintage_adoption.py`;
  - `_purge_history.py:262-365`, read by the main agent.
- **Read in large part:** `_restore_reconciliation.py:182-805` and the reconcile command.
- **Sampled:**
  - `purge_authority.py`, `_purge_authority_registration.py` and `_recorded_purge_registry.py` (registration wrappers);
  - the blog, listings, billing and orgs list views;
  - all test diffs.
- **Skipped:**
  - modules with no production delta;
  - the `_cross_database.py` delta, apart from its registration call sites;
  - live PostgreSQL, Railway, CI and CVE feeds.
- **Tools.** No scanner was re-run. The pipeline delta is a gate rename in `ci.yml` and a pre-commit `always_run`.
- **Empirical checks:**
  - `test_dr_engine_primitives.py`: 82 passed.
  - `generator/test_themes.py`: 27 passed.
  - `test_restore_reconciliation.py` was not run, because it needs PostgreSQL and no scratch server was available. F17 therefore rests on a paper trace.
- **Category activation:** `active: I–X · inert: X mobile/desktop, GraphQL/RPC, data-stream, ML/LLM, firmware, native/FFI · archetypes: generator, CLI, library, service, multi-tenant, deploy-config · produced: I, VI`.
- **Sibling sweep:**
  - SA465's unique-order rule was checked across every paged list view. The DRF views are covered; the template-paged public blog and listings lists are not (F18).
  - Every writer of the new attempt table was checked: begin, finish and complete in `_restore_reconciliation.py`, and the retire/delete in `_purge_history.py`.
- **Variant analysis.**
  - F16's pattern is "durable blocking state with no sanctioned clear for one reachable outcome". Applied to the attempt chain SA470 introduced, it produced F17.
  - SA465's pattern produced F18.
- **Fix-regression pass:**
  - SA470 is verified (see the reconciliation log), but it produced F17. Before SA470 a successful retry cleared the marker; now a committed, unknown or unfinished earlier attempt blocks that retry.
  - SA465, SA466 and SA467 add no new failure mode.
- **Test-diff pass:**
  - In `test_dr_engine_restore_purge_replay.py`, one `assert_called_once_with(())` became an argument-only check, so the call count is no longer asserted. No behaviour change hides behind it.
  - One path-depth relaxation (`> 3` to `>= 3`) is justified by the new `modules/<name>/` target.
  - The new real-archive test skips without `pg_dump`.
  - No `xfail` was added and no assertion was inverted.
- **Chains.** F17 combined with `dr-advisory-lock-zombie-session` is the same deploy wedge as before. No pairing raises the severity.
- **Failure scenarios (§3b):**
  - Interrupted between steps:
    - a death inside `pg_restore` leaves a `started` attempt that the reconcile command refuses and a retry cannot retire (F17);
    - a failure after commit leaves a `committed` attempt with the same result (F17);
    - a proved rollback is clearable, verified on paper.
  - Committed, reply lost: the probe disambiguates it. The probe name is a fresh uuid4 and is never in the archive. Verified.
  - Versions differ: a target at 0004 keeps the SA452 path (the evidence table is optional). Verified.
  - Live interleavings were not run.
- **What this silence does not license.** No claim about live `pg_restore` behaviour on Railway, about the PostgreSQL-only reconciliation tests (not run this pass), about the unread `_cross_database.py` delta, or about dependency advisories.

## Machine-readable index

```yaml
schema: tech-audit/v7
audited: f7b918cc
run: complete
continuation:
  units:
    - {id: I-correctness, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: II-concurrency, state: complete, runs_sampled: 0, last_basis: f7b918cc, note: "attempt chain vs lease and marker generation"}
    - {id: III-security, state: complete, runs_sampled: 0, last_basis: f7b918cc, note: "form receipt cookie and redirect"}
    - {id: IV-resources, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: V-performance, state: sampled, runs_sampled: 5, last_basis: f7b918cc, note: "justified: delta adds no hot path; the attempt-chain read is once per restore"}
    - {id: VI-error-handling, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: VII-dependencies-pipeline, state: sampled, runs_sampled: 5, last_basis: f7b918cc, note: "justified: pipeline delta is a gate rename and pre-commit always_run; no CVE feed offline"}
    - {id: VIII-tests, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: IX-data-handling, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: X-archetypes, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: matrix, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: variant-analysis, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: closure-reconciliation, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: fix-regression, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: test-diff, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: watchlist-evaluation, state: complete, runs_sampled: 0, last_basis: f7b918cc}
    - {id: failure-scenarios, state: sampled, runs_sampled: 5, last_basis: f7b918cc, note: "justified: paper traces cover every attempt outcome; a live interruption needs a scratch PostgreSQL drill"}
items:
  - {id: restore-retry-cannot-clear-after-unresolved-attempt, status: open, severity: S3, category: VI,
     title: "A committed, unknown or unfinished restore attempt blocks every later clear, including a successful retry",
     effort: Small, confidence: Medium, reality: generated-app,
     anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py, quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_reconciliation.py],
     fix_files: [quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py, quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_reconciliation.py, quickscale_modules/orgs/README.md],
     depends_on: [], chain: [], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: public-list-pagination-non-unique-order, status: open, severity: S4, category: I,
     title: "Public blog and listings pages order on timestamps with no pk tie-break",
     effort: Trivial, confidence: High, reality: generated-app,
     anchors: [quickscale_modules/blog/src/quickscale_modules_blog/models.py, quickscale_modules/listings/src/quickscale_modules_listings/models.py],
     depends_on: [], chain: [], first_seen: 2026-11-19, last_verified: 2026-11-19}
  - {id: apply-yes-auto-confirms-destructive-remote, status: watchlist, last_verified: 2026-11-19}
  - {id: orgs-role-mixin-checks-request-org, status: watchlist, last_verified: 2026-11-19}
  - {id: backups-upload-restore-by-model-permission, status: watchlist, last_verified: 2026-11-19}
  - {id: single-sync-worker-vendor-calls, status: watchlist, last_verified: 2026-11-19}
  - {id: social-config-error-served-200, status: watchlist, last_verified: 2026-11-19}
  - {id: account-deletion-hook-exception-text, status: watchlist, last_verified: 2026-11-19}
  - {id: deploy-existing-settings-module-never-corrected, status: watchlist, last_verified: 2026-11-19}
  - {id: orgs-provider-id-check-blocks-migrate, status: watchlist, last_verified: 2026-11-19}
  - {id: crm-stage-seed-lost-on-commit-failure, status: watchlist, last_verified: 2026-11-19}
  - {id: development-workflow-intermittent-root-500, status: watchlist, last_verified: 2026-11-19}
  - {id: core-e2e-poetry-cache-install-candidates, status: watchlist, last_verified: 2026-11-19}
  - {id: orgs-personal-membership-not-owner, status: watchlist, last_verified: 2026-11-19}
  - {id: orgs-purge-unclassified-models, status: watchlist, last_verified: 2026-11-19}
  - {id: tenant-admin-org-selector, status: watchlist, last_verified: 2026-11-19}
  - {id: billing-webhook-payload-retention, status: watchlist, last_verified: 2026-11-19}
  - {id: billing-provider-erasure, status: watchlist, last_verified: 2026-11-19}
  - {id: billing-refunds-disputes, status: watchlist, last_verified: 2026-11-19}
  - {id: auth-email-verification-none, status: watchlist, last_verified: 2026-11-19}
  - {id: auth-account-deletion-no-reauth, status: watchlist, last_verified: 2026-11-19}
  - {id: notifications-pre-signature-db-read, status: watchlist, last_verified: 2026-11-19}
  - {id: media-storage-orphans, status: watchlist, last_verified: 2026-11-19}
  - {id: backups-artifact-path-trust, status: watchlist, last_verified: 2026-11-19}
  - {id: media-sync-secrets-on-argv, status: watchlist, last_verified: 2026-11-19}
  - {id: restore-lock-tmp-predictable, status: watchlist, last_verified: 2026-11-19}
  - {id: log-redaction-email-regex-quadratic, status: watchlist, last_verified: 2026-11-19}
  - {id: update-resume-records-disk-not-writes, status: watchlist, last_verified: 2026-11-19}
  - {id: update-resume-fail-closed-wedges, status: watchlist, last_verified: 2026-11-19}
  - {id: kit-csrf-meta-render-time-decision, status: watchlist, last_verified: 2026-11-19}
  - {id: tenant-m2m-mixed-through-unclassified, status: watchlist, last_verified: 2026-11-19}
  - {id: gate-recipes-not-roster-derived, status: watchlist, last_verified: 2026-11-19}
  - {id: purge-authority-check-blocks-manage-commands, status: watchlist, last_verified: 2026-11-19}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-19}
  - {id: dr-advisory-lock-loss-unfenced, status: watchlist, last_verified: 2026-11-19}
  - {id: dr-advisory-lock-zombie-session, status: watchlist, last_verified: 2026-11-19}
  - {id: dr-routed-media-sync-target-url-fallback, status: watchlist, last_verified: 2026-11-19}
  - {id: journal-import-legacy-reader-untested, status: watchlist, last_verified: 2026-11-19}
  - {id: replay-tombstone-restore-time, status: watchlist, last_verified: 2026-11-19}
  - {id: bandit-file-keyed-suppression-absorbs-new-findings, status: watchlist, last_verified: 2026-11-19}
  - {id: rule37-string-site-allowlist-file-wide, status: watchlist, last_verified: 2026-11-19}
  - {id: logging-redaction-gate-shape-only, status: watchlist, last_verified: 2026-11-19}
  - {id: source-lost-name-only-confirmation, status: watchlist, last_verified: 2026-11-19}
  - {id: post-restore-failure-replays-on-old-schema, status: watchlist, last_verified: 2026-11-19}
  - {id: reconcile-probe-target-name-only, status: watchlist, last_verified: 2026-11-19}
```

## Summary table

Open: **S1 0 · S2 0 · S3 1 · S4 1**. The watchlist has **43** entries, and there are no accepted items.

| ID | Sev | Cat | Title | Effort | Conf | Since |
|---|---|---|---|---|---|---|
| `restore-retry-cannot-clear-after-unresolved-attempt` | S3 | VI | A committed, unknown or unfinished attempt blocks every later clear, including a successful retry | Small | Medium | new |
| `public-list-pagination-non-unique-order` | S4 | I | Public blog and listings pages order on timestamps with no pk tie-break | Trivial | High | new |

## Findings

Finding numbers 1–16 are retired and stay reserved. F16 was resolved by SA470 and verified this pass (see the reconciliation log). Numbering continues at 17.

### Finding 17 — `restore-retry-cannot-clear-after-unresolved-attempt` (S3)

- **Severity:** S3.
  - Rubric cell: High × Rare. Deploys are wedged with no sanctioned remedy.
  - Trigger: a restore attempt ends in one of three states:
    - `committed`: `pg_restore` committed, then the replay, the forward migration or the clear failed;
    - `unknown`: the probe is unsupported or unreadable;
    - unfinished (`finished_at` null): the process died inside the restore.
  - Reality: the generated app.
  - Oracle: it contradicts SA452's "the restore command … is exempt so a retry can clear the marker" and the orgs README promise that a retry heals an interrupted restore. It also leaves the recovery that `decisions.md` §Interrupted restore recovery requires unreachable.
- **Category:** VI (failure-path default), with a §4.I partial-failure angle.
- **Confidence:** Medium. The code path was read end to end. The PostgreSQL-backed acceptance suite was not run this pass.
- **Location.**
  - `quickscale_modules/orgs/src/quickscale_modules_orgs/_purge_history.py:326-342`: the clear refuses on an unfinished or unresolved earlier attempt.
  - `_restore_reconciliation.py:280-292`: the finisher records `committed` or `unknown`, and nothing ever moves those to a resolved state.
  - `_restore_reconciliation.py:566-600`: the reconcile command's outcome and chain blockers.
  - `dr_engine/_purge_replay.py:180-188`: the error text tells the operator to "keep the deploy blocked and escalate".
- **Defect.**
  - Only `rolled_back`, `completed` and `not_started` count as resolved, and `complete_restore_attempt` marks only the *current* attempt `completed`.
  - An earlier attempt that committed, ended unknown or died mid-run therefore stays unresolved forever. The table is dump-excluded, so a later `pg_restore --clean` does not drop it.
  - Every later clear refuses, whether from a fully successful retry restore or from `quickscale_orgs_reconcile_restore --clear`.
  - The marker therefore stays, and E005 blocks `manage.py check` and the pre-deploy `migrate` indefinitely.
  - A successful retry has already replaced the database and re-applied the full known history under the lease, so it discharges the earlier attempt's obligation. Refusing it protects no invariant.
- **Failure scenario (paper).**
  1. An operator runs `quickscale_backups_restore <id> --execute`. `pg_restore` commits, and then the forward migration fails. The fallback replay runs and the command fails. The finisher records the attempt as `committed`, and the marker stays.
  2. The operator fixes the migration and re-runs the same restore. `pg_restore`, the migration and the replay all succeed. The command calls `complete_restore_attempt(current)`, then `clear_replay_pending`.
  3. `_purge_history.py:333` sees the earlier `committed` row and raises "An earlier restore attempt has an unresolved outcome".
  4. The command reports a `BackupError` even though the database is correct.
  - Result: the marker is still set, `--clear` refuses on the same chain blocker (`test_reconcile_restore_refuses_a_retry_chain_after_a_committed_attempt` pins that refusal), and every deploy fails with `quickscale_orgs.E005` until someone deletes rows by hand.
  - A process death mid-restore (the original SA452 case) is worse: the unfinished row trips the "overlapping attempt" branch at `:327`, and an overlap is impossible while the retry holds the lease.
- **Evidence.**
  ```python
  if any(row[2] is None for row in prior):
      raise PurgeAuthorityError("An overlapping restore attempt has not completed; ...")
  if any(row[3] not in ("rolled_back", "completed", "not_started") for row in prior):
      raise PurgeAuthorityError("An earlier restore attempt has an unresolved outcome; ...")
  ```
- **Refutation.**
  - *"Keeping a committed attempt unresolved is deliberate fail-closed."* It is deliberate (the `_purge_replay.py` error text). But fail-closed must still leave a sanctioned exit, and the justification does not hold once a later restore under the same lease has replaced the database and replayed every record: that attempt *is* the positive proof the obligation is met.
  - *"The overlap branch guards against a concurrent restore."* The lifecycle lease already excludes one. Inside the lease, an unfinished row can only be a dead attempt.
  - No test asserts that a successful retry after a committed attempt clears the marker. The nearest test, `test_interrupted_restore_marker_blocks_the_check_until_a_retry_clears_it`, has no attempt rows.
- **Fix.**
  - In the successful-restore clear, which already holds the lease and runs after a complete replay, retire the earlier attempts that started before the current one. Do this for unresolved outcomes too (for example, record them as `superseded` by the completing attempt id) instead of refusing.
  - Keep the refusal in `quickscale_orgs_reconcile_restore --clear`, where no restore has proved the state.
  - Update the README and the `_purge_replay.py` message.

  **Effort:** Small.
- **Fix files.** `_purge_history.py`, `_restore_reconciliation.py` (a `superseded` outcome and the resolved set), the orgs README and `dr_engine/_purge_replay.py` (message).
- **Verification.** Acceptance tests that run a `committed` (and separately an unfinished) attempt, then a successful retry, and assert:
  - the marker is cleared;
  - E005 is clear;
  - the earlier attempt is recorded as superseded.

  Keep the reconcile-command refusal test unchanged.
- **Fix risk.** A restore that superseded an attempt it should not have would hide that attempt. Bind the supersede to `started_at` earlier than the completing attempt's and to the held lease generation, so a skewed late row keeps its evidence, as `:322-324` already does.
- **Detection signal.** The restore command ends with "the replay-pending marker could not be cleared: An earlier restore attempt has an unresolved outcome", followed by E005 on deploy.
- **Deliberate?** Partly: the error text names the outcome. Age: SA470 `978f6625` (this delta). It is a regression of the SA452 retry path.

### S4

- `public-list-pagination-non-unique-order` — `blog/models.py:482` and `listings/models.py:152` (`ordering = ["-published_at", "-created_at"]`), paged by the template views at `blog/views.py:363` and `listings/views.py:179`. Equal timestamps (a bulk import or seed) let PostgreSQL order a page boundary differently on each request, so `/blog/?page=N` can repeat one post and skip another. SA465 fixed the same flaw for the DRF collections only. **Fix:** append `"-pk"` to both `Meta.ordering` values (or to the view querysets), and add both views to the ordering-contract test.

## Safeguard matrix

V = verified at the named layer; U = unverified (the missing evidence is named); N/A = inapplicable. Rows the delta did not touch keep their earlier basis.

| Population | Auth / scope | Input / authority | Exclusion / resource | Atomicity / errors |
|---|---|---|---|---|
| DR restore, in place | V privileged role (SA435) | V target history, retained reports (SA451); V attempt evidence before marker (SA470) | V advisory lock (SA442); watch unfenced loss | V marker plus re-apply (SA452); V proved-rollback clear (SA470); **F17** a successful retry cannot retire an unresolved earlier attempt |
| DR restore, cross-db | V read-only source session | V source, retained reports, `--source-lost` (SA450) | V lock on target only | V cross-db attempts refused by the clear (SA470) |
| Reconcile command (new) | V operator-run management command | V attempt id must match the latest attempt; watch: target matched by database name only | V lifecycle lease on `--clear`; read-only default | V one transaction conditional on the marker generation |
| DR capture | V identity (SA407/SA443a) | V attempt table excluded via `--exclude-table` | V creation lock | V migration identity |
| Media sync | V privileged role | V destination history | V lock; watch routed fallback | V effects proof required |
| Orgs purge | V exact confirmation | V database history sole authority | V advisory lock | V heal keeps completion time |
| Public form page POST | V public by design (rule 19) | V service validation; V redirect to own path with `escape_leading_slashes` | V existing throttle and honeypot | V signed per-receipt cookie, 120 s, HttpOnly, Lax |
| Paged collections | N/A | V DRF ordering filter appends pk (SA465); **F18** template-paged blog and listings lack it | N/A | N/A |
| Startup env guard | N/A | V manifests, decouple search path, deploy preflight (SA454) | N/A | V names only |
| Gates / CI / publish | V roster fails closed | V vintage gate fails closed (SA463); U Bandit file-scope suppressions (watch) | N/A | V pre-commit `always_run` |

## Fix order and batching

The two findings are independent and can land in parallel:
- **F17** is an orgs restore-path change. It reuses the SA470 acceptance harness.
- **F18** is a two-line model ordering change plus the ordering-contract test.

## Per-subsystem verdicts

- **DR engine and orgs reconciliation:** F16 is resolved (SA470). The fix-regression pass produced F17.
- **Forms (SA466, SA467):** clean.
- **Blog, listings and CRM paging (SA465):** produced F18.
- **Social and blog settings (SA464):** clean. The startup check refuses a non-boolean value before the URLconf loads.
- **Generator admin templates (SA462):** clean. The theme tests pass, and `REACT_THEME_SHARED_DJANGO_TEMPLATES` is now referenced only by tests.
- **UI kit and module landmarks (SA461):** clean. Values are autoescaped and no `mark_safe` was added.
- **Vintage gate and CI (SA463):** clean. It fails closed on every parse and read error.
- **Billing, auth, notifications, storage and the CLI outside docs:** no production delta.

## Clean sweeps and rejected candidates

- **The probe row is restored from the archive, which would fake a commit:** killed. Each probe name is a fresh uuid4 written after capture.
- **A data-only or wrong-schema TOC entry is accepted as a probe-capable archive:** killed. A schema-qualified table definition is required.
- **The clear races a concurrent restore:** killed. The clear runs under the lease and re-checks the marker generation in its transaction.
- **The attempt table is captured and restored:** killed. `pg_dump --exclude-table` covers it.
- **The begin-evidence write fails open:** killed. When the table exists, a write failure refuses before `pg_restore`.
- **The read-only reconcile report exits 0 when the marker cannot be cleared:** rejected. It is an inspection command, and `--clear` refusals exit 1.
- **Form receipt cookie forgery or open redirect:** killed. The cookie is signed with `SECRET_KEY`, and the redirect is the request's own path with leading slashes escaped. The pre-existing `redirect_url` is an admin-set model field.
- **Vintage gate committer-date exemption (`_vintage_adoption.py:104-119`):** rejected. A backdated side-branch commit skips the adoption requirement, but the gate is a maintainer-honesty check in a trusted repository, and the exemption is deliberate.
- **The `assert_called_once_with` relaxation hides a double call:** rejected. The call site is single and unconditional.

## Structural smells

- **Restore is a multi-step, non-atomic sequence over a served database.** Carried. SA470 adds per-attempt evidence, and restore-then-swap remains the structural option.
- **The gate roster drives section lists but not recipes or path rewrites.** Carried.

## Tooling gaps

- **A retry-after-unresolved-attempt acceptance test.** It would have caught F17.
- **The ordering-contract test covers only DRF views.** Extending it to the template-paged `ListView`s would have caught F18.
- **A fresh-database, source-offline end-to-end DR drill.** Carried.
- **A Bandit suppression `max_count` or line-hash key.** Carried.

## Watchlist and accepted trade-offs

No team-accepted items. "Not fired" means the mechanism remains and no trigger evidence was found in the `c0fbb0d5..f7b918cc` delta, which touched the DR restore path, orgs reconciliation, forms, blog, social, CRM paging, the UI kit, the generator admin templates and the vintage gate.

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
| `source-lost-name-only-confirmation` | the `--source-lost` acknowledgement compares only the recorded database `name`; on Railway every PostgreSQL database is named `railway`, so the typed value adds friction but no discrimination. The identity check has already proved the source is a different database, so nothing wrong is restored | a second lost-source mode that skips the identity comparison, or an automation that types the name | not fired (no delta on its anchors) |
| `post-restore-failure-replays-on-old-schema` | when `post_restore` (the forward migration) fails, the SA452 fallback re-applies the known purges against the recovery point's older schema, which the in-lease guard otherwise refuses; each org's re-apply is one transaction, so a mismatch rolls back and the marker stays set, and the migration error is demoted to a note on the replay error | a purge re-applier that is not atomic per organization, or a schema change that makes a partial purge commit | not fired (no delta on its anchors) |
| `reconcile-probe-target-name-only` | the reconcile check compares only the recorded database name with the target, and passes when the recorded name is empty (`_restore_reconciliation.py:536-546`); the probe is read on the default alias while `pg_restore` runs on the privileged backup connection, so a false proof needs two same-named databases behind the two connections | a supported configuration whose default and backup connections reach different databases | **new** |

## Questions that would change severity

1. After a restore attempt commits and a later step fails, does a fully successful retry under the lease discharge the earlier attempt's obligation? **Answered yes by the team (2026-11-19).** F17 stays S3, and its fix (supersede earlier attempts on a successful retry, while keeping the reconcile-command refusal) is the sanctioned one.

The prior pass's question 1 was resolved by SA470.

## Coherence hand-offs

- Carried: the path-dependency rewrite differs across `publish.yml`, `e2e.yml`, `install_global.sh`, `_installed_wheel_venv.sh` and `prepare_publish.py`.
- Carried: media sync reads the destination's tombstones, and restore does not read the source's.
- New: paged collections order on a unique key through the DRF filter, while the template-paged `ListView`s rely on model `Meta.ordering`. F18 is the defect half; the divergence of mechanism is the coherence half.

## Reconciliation log

The `c0fbb0d5` pass's log is preserved verbatim below this pass's entries. Earlier entries remain in git history.

- 2026-11-19 (audited `f7b918cc`) — **prior-deliverable integrity:** the file at this pass's start carried the `c0fbb0d5` header but had been edited by the SA469 and SA470 delivery commits to mark F16 resolved. The claim was verified in code below.
- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **resolved** (SA470 `978f6625`), verified in code:
  - the attempt is minted before the marker;
  - the probe needs a schema-qualified TOC table definition;
  - `--exclude-table` covers the attempt table;
  - the clear runs under the lease, conditional on the marker generation, and only for a proved-rollback chain.

  Fix-regression: produced F17 (`restore-retry-cannot-clear-after-unresolved-attempt`) and the watchlist item `reconcile-probe-target-name-only`.
- 2026-11-19 — SA460–SA468: verified. SA465 produced the sibling F18. None of these commits closes an audit ID.
- 2026-11-19 — watchlist: **carried** (42), with no trigger fired.
- 2026-11-19 — **new open (2):** F17 (S3) and `public-list-pagination-non-unique-order` (S4).
- 2026-11-19 — **new watchlist (1):** `reconcile-probe-target-name-only`.
- 2026-11-19 — **counts:**
  - prior open: 0 (as edited post-delivery; 1 at its last full count);
  - still open: 0;
  - resolved this pass: 1 (F16);
  - regressed: 0;
  - withdrawn: 0;
  - new: 2.

  Total open is **2** (S3 1 · S4 1); the watchlist is **43**.
- 2026-11-19 — **team answer applied:** a successful retry discharges an earlier unresolved attempt. F17 is confirmed at S3 with its stated fix.

### Prior log (audited `c0fbb0d5`), preserved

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
