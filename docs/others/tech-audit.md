Audited: 68d55acb62c451a7e372ee5e50e086adf34cefd2 (v90) · 2026-11-17 · working tree dirty (only the companion `docs/others/arch-audit.md` and this audit's own deliverable) · repository public · prompt: deep-technical-audit v9 · run: complete

Source snapshot: HEAD `68d55acb`. The staged diff is empty. The unstaged source diff, excluding both audit deliverables, is empty (SHA-256 `e3b0c442…b855`). There are no untracked inputs. No same-snapshot orientation artifact existed, because the companion architecture pass at `68d55acb` left none on disk. The prior orientation (`/tmp/quickscale-tech-v9/orientation.md`, at `ce5933b7`) was used as a lead only, and its facts were re-checked against the delta. Scratch ledgers are in the session scratchpad, outside the repository. No private companion was needed: no open finding is an exploitable security defect.

## Orientation summary

**What QuickScale is.** A Python 3.14 / Django 6 code generator, plus a CLI, a runtime library, a first-party UI kit (`quickscale_ui`), and a monorepo of twelve embedded Django modules.

**Deployment realities (two):**
- (a) the developer CLI and the maintainer release toolchain;
- (b) the generated applications: templates-first Django on the UI kit, with htmx, React islands, PostgreSQL 18 with FORCE RLS, and Railway production or Docker development.

**Visibility.** The repository is public, and there is no `SECURITY.md`.

**Entry points:**
- CLI plan/apply/update/remove/up/deploy/DR;
- generated HTTP routes (public module pages, org/account/admin, htmx fragments, islands);
- the kit's CSP/client-report endpoint;
- Stripe/Resend webhooks;
- management commands;
- CI/publish.

**Actors.** Anonymous visitors, org members/admins/owners, operators, host-library consumers, and release maintainers.

**Crown jewels.** Tenant data, credentials and keys, billing payloads, uploaded media, full database/media backups, the purge-authority journal, local project files, and the release pipeline.

**Configuration axes:**
- the module selection;
- solo vs SaaS;
- local vs S3 media;
- local vs remote backups;
- the Redis vs database cache;
- `QS_PURGE_AUTHORITY_DIRECTORY` and `QS_ALLOW_LOCAL_PURGE_AUTHORITY` (new in SA410);
- `QS_BACKUPS_ALLOW_DB_HOST_ALIAS`;
- `CSRF_COOKIE_HTTPONLY` (on in production).

**Tooling baseline.** ruff, mypy, Bandit, gitleaks, and the gate registry. `quickscale_ui` now joins every section (SA425).

**Scope.** The whole delta since `ce5933b7`, re-verification of every prior closure, and a trigger check on every watchlist item.

**Declared oracles checked:**
- The public cache stores only anonymous, session-free, CSRF-free responses.
- The client-report sink is bounded and redacted, and generated logs redact tokens, query strings and email addresses (SA413).
- `QS_BACKUPS_DB_URL` must name the default database; a different host or port needs `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` (answered question 2 of the prior pass).
- Purge, restore and media sync share one lifecycle lease and re-run the purge preflight inside it (SA408).
- The purge journal must live at a declared durable location (SA410).
- A changed contract step gets a new ID, and adopted IDs are bound to their evidence (SA412).
- An update resume never restores over later operator work (SA411).
- The tenant M2M through-table classification is derived, not hand-listed (SA421).
- The orgs-scope cleanup preserves the original error (SA420).

**Data sensitivity.** The previous pass's line still holds. The kit report sink now keeps only allowlisted, token-stripped fields, and the forms log records a recipient count instead of addresses.

**Guarantees and platforms.** Unchanged from the previous pass: Django 6.0.x, PostgreSQL 18, single-transaction restore, and same-host filesystem leases. Cross-host coordination is outside the supported path (answered question 3).

**Measurements.** In re-run mode the delta replaces the churn ranking.

**Rerun delta:** `ce5933b7..68d55acb` has 35 non-merge commits, about 227 non-doc files and +11.3k/−1.7k lines.
- Nearly every commit is review-tracked: SA407–SA426 fixes the prior pass's findings and the companions' hand-offs.
- `3b3ab136` ("Update roadmap and tests…") touches only the roadmap, the audit docs and the roadmap-consistency test, so it is housekeeping.
- 17 merges carry resolutions of their own. They were read with `--cc`: they touch only CHANGELOG, roadmap and audit docs, plus union additions of contract steps (`17106cca`, `e7981a76`, `26aa523d`).
- No unreviewed behavioural commit was found.

### Coverage and residual risk

- **Delegation.** Enumeration ran on four parallel workers: update-resume (SA411); purge/DR lifecycle (SA407–410); kit shell (SA415–417, SA422–424); and contract, gates and modules (SA412, SA414, SA418–421, SA425–426). Every severity, status and kill was decided by the main agent. Both new open findings were re-read by the main agent at their anchors (§1b).
- **Read in full:**
  - the fix diffs of all 35 commits and their test hunks;
  - `quickscale_ui/reporting.py`, `cache.py` and `templatetags/_shell.py`;
  - the redaction section of `runtime/settings.py`;
  - `dr_engine/_lock.py` and `runtime/purge_authority.py`;
  - the update-journal, ownership and target modules;
  - `scripts/_vintage_identity.py` and `_gate_registry_packages.py`.
- **Sampled:**
  - `_restore.py`, `_media.py`, `_connection.py` and `_metadata.py`;
  - the orgs purge support and command;
  - the CRM, listings and forms services;
  - the orgs tenancy and checks modules;
  - the Makefile and CI;
  - the generated settings and base template.
- **Skipped (runtime/external):**
  - live PostgreSQL, Docker, Railway, browser and CI runs;
  - CVE feeds;
  - multi-host topology.
- **Tools.** No new scanner run. The prior zizmor leads remain pending: the delta changed only the section flags in `ci.yml` and `publish.yml`.
- **Empirical checks:**
  - The production redaction function `redact_sensitive_text` was timed on synthetic input with no `@`. It took 0.18 s at 16 KB and 2.88 s at 64 KB, so its cost grows quadratically with input length (watchlist `log-redaction-email-regex-quadratic`).
  - The same shape was reproduced with standalone copies of the patterns.
  - No test, service, migration or generator was run.
- **Category activation:** `active: I–X · inert: X mobile/desktop, GraphQL/RPC, data-stream, ML/LLM, firmware, native/FFI · archetypes: generator, CLI, library, frontend, service/webhook, multi-tenant, deploy-config · produced: I, IX`.
- **Variant analysis.** The SA407 identity check was searched for siblings. It is wired into capture only, and restore is the unfixed sibling (`dr-restore-target-identity-unchecked`). The SA419 DataError mapping was searched too; listings is the only site that maps a bare `DataError` to one field (`listing-dataerror-misattributed-to-price`).
- **Fix-regression pass.** Every fix was read adversarially. Survivors are fail-closed wedges and latent cells, recorded as watch items. None is a fail-open regression.
- **Test-diff pass:**
  - No weakened test was found.
  - The `test_media_purge.py` inversion in `d4a9ef14` matches the new SA409 semantics.
  - The global `QS_ALLOW_LOCAL_PURGE_AUTHORITY=1` in the backups test settings (`1f0ecc9f`) leaves the production refusal covered by `test_purge_authority_location.py`.
  - The removed literal-hash, banner and `spa_routes` asserts each have a structural replacement or went away with the retired field.
- **Chains.** `dr-restore-target-identity-unchecked` combined with `lifecycle-lease-host-local` gives no worse outcome than the first alone, since both concern the operator's restore target. No other pairing raises a severity.
- **Failure scenarios (§3b):**
  - Interrupted between steps: the SA411 resume fails closed (`update-resume-fail-closed-wedges`).
  - Old work resumes: the SA408 lease is held by flock, and its owner-token release was verified clean.
  - Authority withdrawn: the purge barrier is re-run inside the lease.
  - Versions differ: a v1 update journal from the old CLI wedges the resume (watch), and the SA412 `-v2` step renames need re-adoption (documented).
  - Not run: cross-host runtime interleavings.
- **What this silence does not license.** No claim about runtime concurrency on a live database, cross-container lease behaviour on Railway, CI cache poisoning, or dependency advisories.

## Machine-readable index

```yaml
schema: tech-audit/v7
audited: 68d55acb62c451a7e372ee5e50e086adf34cefd2
run: complete
continuation:
  units:
    - {id: I-correctness, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: II-concurrency, state: complete, runs_sampled: 0, last_basis: 68d55acb, note: "lease/flock and resume ownership read"}
    - {id: III-security, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: IV-resources, state: complete, runs_sampled: 0, last_basis: 68d55acb, note: "delta is fix-scoped; promoted from sampled — no unread resource path in the delta"}
    - {id: V-performance, state: sampled, runs_sampled: 2, last_basis: 68d55acb, note: "justified: delta adds no hot path except the redaction regex, measured"}
    - {id: VI-error-handling, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: VII-dependencies-pipeline, state: sampled, runs_sampled: 2, last_basis: 68d55acb, note: "justified: workflows changed only section flags; zizmor leads carried pending; no CVE feed available"}
    - {id: VIII-tests, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: IX-data-handling, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: X-archetypes, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: matrix, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: variant-analysis, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: closure-reconciliation, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: fix-regression, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: test-diff, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: watchlist-evaluation, state: complete, runs_sampled: 0, last_basis: 68d55acb}
    - {id: failure-scenarios, state: sampled, runs_sampled: 2, last_basis: 68d55acb, note: "justified: paper traces only; live interleavings need a scratch PostgreSQL drill"}
items:
  - {id: dr-restore-target-identity-unchecked, status: open, severity: S3, category: I, title: "Restore writes the privileged URL's database without the SA407 identity check", effort: Trivial, confidence: High, reality: generated-application, anchors: [quickscale_core/src/quickscale_core/dr_engine/_restore.py], fix_files: [quickscale_core/src/quickscale_core/dr_engine/_restore.py, quickscale_core/src/quickscale_core/dr_engine/_connection.py], depends_on: [], chain: [], first_seen: 2026-11-17, last_verified: 2026-11-17}
  - {id: listing-dataerror-misattributed-to-price, status: open, severity: S4, category: VI, title: "Any DataError on listing publish is reported as a price-range error", effort: Trivial, confidence: High, reality: generated-application, anchors: [quickscale_modules/listings/src/quickscale_modules_listings/services.py], depends_on: [], chain: [], first_seen: 2026-11-17, last_verified: 2026-11-17}
  - {id: apply-yes-auto-confirms-destructive-remote, status: watchlist, last_verified: 2026-11-17}
  - {id: orgs-role-mixin-checks-request-org, status: watchlist, last_verified: 2026-11-17}
  - {id: backups-upload-restore-by-model-permission, status: watchlist, last_verified: 2026-11-17}
  - {id: single-sync-worker-vendor-calls, status: watchlist, last_verified: 2026-11-17}
  - {id: social-config-error-served-200, status: watchlist, last_verified: 2026-11-17}
  - {id: account-deletion-hook-exception-text, status: watchlist, last_verified: 2026-11-17}
  - {id: deploy-existing-settings-module-never-corrected, status: watchlist, last_verified: 2026-11-17}
  - {id: orgs-provider-id-check-blocks-migrate, status: watchlist, last_verified: 2026-11-17}
  - {id: crm-stage-seed-lost-on-commit-failure, status: watchlist, last_verified: 2026-11-17}
  - {id: development-workflow-intermittent-root-500, status: watchlist, last_verified: 2026-11-17}
  - {id: core-e2e-poetry-cache-install-candidates, status: watchlist, last_verified: 2026-11-17}
  - {id: orgs-personal-membership-not-owner, status: watchlist, last_verified: 2026-11-17}
  - {id: orgs-purge-unclassified-models, status: watchlist, last_verified: 2026-11-17}
  - {id: tenant-admin-org-selector, status: watchlist, last_verified: 2026-11-17}
  - {id: billing-webhook-payload-retention, status: watchlist, last_verified: 2026-11-17}
  - {id: billing-provider-erasure, status: watchlist, last_verified: 2026-11-17}
  - {id: billing-refunds-disputes, status: watchlist, last_verified: 2026-11-17}
  - {id: auth-email-verification-none, status: watchlist, last_verified: 2026-11-17}
  - {id: auth-account-deletion-no-reauth, status: watchlist, last_verified: 2026-11-17}
  - {id: notifications-pre-signature-db-read, status: watchlist, last_verified: 2026-11-17}
  - {id: media-storage-orphans, status: watchlist, last_verified: 2026-11-17}
  - {id: backups-artifact-path-trust, status: watchlist, last_verified: 2026-11-17}
  - {id: media-sync-secrets-on-argv, status: watchlist, last_verified: 2026-11-17}
  - {id: restore-lock-tmp-predictable, status: watchlist, last_verified: 2026-11-17}
  - {id: script-name-path-prefix-gaps, status: watchlist, last_verified: 2026-11-17}
  - {id: log-redaction-email-regex-quadratic, status: watchlist, last_verified: 2026-11-17}
  - {id: lifecycle-lease-host-local, status: watchlist, last_verified: 2026-11-17}
  - {id: purge-authority-check-blocks-manage-commands, status: watchlist, last_verified: 2026-11-17}
  - {id: update-resume-records-disk-not-writes, status: watchlist, last_verified: 2026-11-17}
  - {id: update-resume-fail-closed-wedges, status: watchlist, last_verified: 2026-11-17}
  - {id: kit-csrf-meta-render-time-decision, status: watchlist, last_verified: 2026-11-17}
  - {id: tenant-m2m-mixed-through-unclassified, status: watchlist, last_verified: 2026-11-17}
  - {id: gate-recipes-not-roster-derived, status: watchlist, last_verified: 2026-11-17}
```

## Summary table

Open: **S1 0 · S2 0 · S3 1 · S4 1**.
- **New:** 2 (the S3 is a Trivial-effort quick win).
- **Resolved this pass:** 1 (`kit-report-sink-unthrottled-unredacted`).
- **Watchlist:** 34 (26 carried, 8 new). No accepted items.

| ID | Severity | Category | Title | Effort | Confidence | Since |
|---|---|---|---|---|---|---|
| `dr-restore-target-identity-unchecked` | S3 (quick win) | I | Restore writes the privileged URL's database without the SA407 identity check | Trivial | High | new |
| `listing-dataerror-misattributed-to-price` | S4 | VI | Any DataError on listing publish is reported as a price-range error | Trivial | High | new |

## Findings

Earlier finding numbers 1–11 are retired. Their IDs are all resolved; see the reconciliation log.

### Finding 12: Restore writes the privileged URL's database without the SA407 identity check (S3)

`dr-restore-target-identity-unchecked`

**Severity:** S3. The rubric cell is High impact × Rare reachability.
- **Impact:** the wrong database is overwritten, and it is overwritten outside the lease and purge preflight that guard the intended one.
- **Reachability:** an operator-held privilege plus a misconfigured `QS_BACKUPS_DB_URL` that names another database on a server the role can write to.
- **Oracle violated:** "the backup URL must name the default database", which is enforced for capture but not for restore.

**Location:**
- `quickscale_core/src/quickscale_core/dr_engine/_restore.py:322-346`: the `connection_settings=backup_connection.settings` goes to `pg_restore`;
- `_restore.py:380`: the lease is keyed on `default_connection_settings`;
- `_connection.py:145` defines `_ensure_backup_connection_matches_default_database`, whose only caller is `_metadata.py:267` (capture).

**Defect:** restore resolves the privileged backup connection and checks only its role (`_ensure_backup_connection_is_privileged`). It never checks that the connection names the default database. Meanwhile the purge preflight, the migration-hash comparison and the lifecycle lease are all evaluated against the default connection.

**Failure scenario:**
1. `QS_BACKUPS_DB_URL` names database `B` on the same server.
2. The app serves database `A`.
3. `quickscale dr restore <artifact> --confirm …` passes the role check and the purge barrier (both judged on `A`), takes `A`'s lease, and runs `pg_restore --single-transaction` into `B`.
4. `A` is untouched, `B` is overwritten, and the artifact row records a successful restore.

This was traced on paper. The same misconfiguration is refused at capture time, so the operator meets it only on restore-first recovery, such as a fresh host or a copied environment.

**Refutation:** the capture refusal blocks a misconfigured URL before any artifact is made from it. But restore can consume an artifact captured elsewhere (an upload or a remote), and the URL can change between capture and restore. The `_connection.py:152-155` docstring itself names the "dump and restore child processes" as the pair that must agree. No test pins the restore behaviour.

**Fix:** call `_ensure_backup_connection_matches_default_database(backup_connection, default_connection_settings, operation="restore")` in `_restore.py`, next to the privilege check, also on dry-run. **Effort:** Trivial.

**Verification:** extend the SA407 two-scratch-database integration test to cover the restore refusal.

**Fix risk:** a deployment using a proxy host alias without `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` will start refusing restores. That is the documented contract.

**Deliberate?** None found. The restore code is long-standing (`db53a750`); SA407 added the check only to capture.

### S4

- `listing-dataerror-misattributed-to-price` · `quickscale_modules/listings/src/quickscale_modules_listings/services.py:190-196`.
  - **Defect:** every `DataError` from `Listing.objects.create` becomes a `price` field error and is logged as "Database rejected the listing price". That includes text-column errors, and errors on requests that sent no price, so the client gets a misleading 400 and the log a misleading cause.
  - **Fix:** map to `price` only when `parsed_price` is outside the derived bounds or the error names the column. Otherwise re-raise as the generic `ListingPublishError`.

## Safeguard matrix

V = verified at the named layer; U = unverified (missing evidence named); N/A = inapplicable. This updates the prior grid; rows the delta did not touch keep their 2026-11-15 basis.

| Population | Auth / object scope | Input / output / CSRF | Resource / cache | Atomicity / audit / errors |
|---|---|---|---|---|
| Kit report endpoint | N/A anonymous by design; CSRF exemption deliberate | V allowlists, bounded fields, token-stripped URLs (SA413) | V 10-entry cap and per-user/IP cache throttle on a shared cache | V redaction filter + JSON formatter; watch quadratic regex |
| Generated htmx / shell | V page auth reused | V CSRF meta only on never-public pages (SA416); watch render-time decision | V `get_token` forces private | V VIEW-AS banner only for superuser session |
| DR restore | V privileged role | **F12 target identity** | V lifecycle lease (flock, owner token) | V single-transaction; V preflight inside lease |
| DR capture | V privileged role | V identity NAME/HOST/PORT (SA407); V URL redaction | V lease | V migration identity |
| Orgs purge | V exact confirmation | V journal at declared location (SA410) | V shared lease; U cross-host (watch) | V heal keeps completion time (SA409) |
| CLI update/remove | N/A local operator | V digest-bound resume (SA411) | V journal lock | V refuses unowned commits; watch fail-closed wedges |
| Tenant M2M | V derived classification (SA421) | N/A | N/A | U mixed tenant/non-tenant through tables (watch) |
| CRM / listings / forms services | V session + role + org filter | V price/date validation (SA419); F-S4 error attribution | V | V conditional saves, 409 (SA418) |
| Gates / CI | V roster fails closed on parse error (SA425) | N/A | N/A | U Make recipes not roster-derived (watch) |

All other rows (public pages, auth/org pages, forms public, contract/UI package, CI/publish) are carried unchanged from the 2026-11-15 matrix, because the delta did not touch their controls.

## Fix order and batching

- **Batch F (DR):** `dr-restore-target-identity-unchecked`. Independent; land it with its integration test.
- **Batch G (listings):** `listing-dataerror-misattributed-to-price`. Independent.

The two batches have no ordering constraint and can run in parallel.

## Per-subsystem verdicts

- **Kit/UI:** clean.
  - SA413 closes the report sink, and SA416 closes the htmx CSRF gap.
  - The shell fragments (SA415), the VIEW-AS banner (SA417), the CSP sources and the middleware order were all read clean.
- **DR/backups:** produced F12. The lease, the heal time, the journal location and URL redaction were verified.
- **Orgs/tenancy:** clean at the inspected anchors. SA420 and SA421 were verified, with a latent mixed-M2M cell on the watchlist.
- **CLI:** clean. The SA411 closure was verified, and its fail-closed wedges are watched.
- **CRM / forms / blog:** clean. The SA418 and SA419 closures were verified.
- **Listings:** produced the S4.
- **Contract/gates:** clean.
  - The SA412 binding has no bypass found. The 31 `-v2` re-adoptions are documented.
  - The SA425 roster fails closed.

## Clean sweeps and rejected candidates

- **Public cache vs CSRF meta:** the shell and the cache share one request predicate, and `get_token` sets `CSRF_COOKIE_NEEDS_UPDATE`, which `cache.py:185` refuses. No path lets a token reach a public response.
- **Lease stale-theft and successor deletion:** killed. A live owner holds a flock; the stale check tries a non-blocking lock first; release verifies the inode and the owner token.
- **`QS_ALLOW_LOCAL_PURGE_AUTHORITY` fail-open:** killed. It never bypasses the inside-checkout or missing-store refusals.
- **pg_dump/pg_restore stderr echoing the DSN:** killed. The database is passed by name and the credentials through the environment.
- **Keyword-DSN redaction gap (`primitives.py:66-82`):** rejected. No emitting path was found.
- **SA412 binding bypass:** killed. Removing and re-adding an ID is a violation, and merges are compared against every parent.
- **SA420 cleanup logs leaking SQL parameters:** killed. The messages are fixed strings.
- **SA418 409 mapping being too broad:** killed. It is scoped to `ProtectedError` and a compare-and-set miss.
- **Weakened tests in the delta:** none (see coverage).
- **Prior closures:** all re-verified at current anchors (see the log); none regressed.

## Structural smells

- **Lease and journal live in different failure domains.** SA410 moved the purge journal to a declared durable volume, but the lifecycle lease stays host-local under `BASE_DIR`. Whether the coordination boundary is the host or the shared volume is a structural decision (see the watch `lifecycle-lease-host-local`).
- **The gate roster drives the section list but not the per-section recipes.** Make and CI still enumerate sections by hand (see the watch `gate-recipes-not-roster-derived`). The architecture companion owns the station inventory.

## Tooling gaps

- **The single-parameter-site pattern of F12:** a test asserting that every `_resolve_backup_connection` caller also calls the identity check would have caught it.
- **Long-input timing guards:** a pytest benchmark or timeout guard on `redact_sensitive_text` with long input would catch the quadratic regex before a log site feeds it large text.

## Watchlist and accepted trade-offs

No team-accepted items. Not fired means the mechanism remains and no trigger evidence was found or supplied.

| ID | Concern / why not a finding | Trigger | This pass |
|---|---|---|---|
| `apply-yes-auto-confirms-destructive-remote` | `--yes` takes destructive prompt defaults | automation expecting only non-destructive prompts | not fired |
| `orgs-role-mixin-checks-request-org` | role mixin checks request org, not URL slug | a path setting `request.org` on `/orgs/<slug>/` for a non-superuser | not fired: orgs views are untouched in the delta |
| `backups-upload-restore-by-model-permission` | upload restore needs a model permission plus an env gate | the permission is granted to non-superuser staff | not fired |
| `single-sync-worker-vendor-calls` | one sync worker plus vendor latency | evidenced capacity exhaustion | not fired |
| `social-config-error-served-200` | config errors served as 200 | a new raise site | not fired: social delta is `spa_routes` removal only |
| `account-deletion-hook-exception-text` | hook exception text is flashed | a documented host hook | not fired |
| `deploy-existing-settings-module-never-corrected` | deploy keeps an existing settings module | an old Railway service fails to boot | not fired |
| `orgs-provider-id-check-blocks-migrate` | conformance ERROR blocks migrate | a step not listing it | not fired |
| `crm-stage-seed-lost-on-commit-failure` | stage seed lost if `on_commit` fails | an org without stages is reported | not fired |
| `development-workflow-intermittent-root-500` | unreproduced root 500 | recurrence with a traceback | not fired |
| `core-e2e-poetry-cache-install-candidates` | Poetry install-candidates failure | recurrence | not fired |
| `orgs-personal-membership-not-owner` | any membership in a personal org is treated as personal | an invitee in a personal org | not fired |
| `orgs-purge-unclassified-models` | a plain `organization_id` model survives purge | a project adds one | not fired; SA421 covers through tables only |
| `tenant-admin-org-selector` | admin trusts a POST/GET org UUID | non-superuser staff | not fired |
| `billing-webhook-payload-retention` | full PII in webhook payloads | a retention policy covers payloads | not fired |
| `billing-provider-erasure` | no provider-side erasure | a policy requires it | not fired |
| `billing-refunds-disputes` | refund, dispute and void events ignored | they enter the billing contract | not fired |
| `auth-email-verification-none` | no email verification | a capability is granted on an email match | not fired |
| `auth-account-deletion-no-reauth` | deletion needs no re-authentication | the threat model requires elevation | not fired |
| `notifications-pre-signature-db-read` | settings read before signature verification | sustained abusive traffic | not fired |
| `media-storage-orphans` | direct row deletion orphans objects | an erasure obligation | not fired |
| `backups-artifact-path-trust` | trusts a restored row's paths | a crafted row reaches the admin | not fired |
| `media-sync-secrets-on-argv` | cloud secrets on argv | a shared host or CI runner | not fired |
| `restore-lock-tmp-predictable` | an unconfigured process falls back to a predictable `/tmp` lease | a supported run without project state | not fired: SA410 refuses ephemeral journal roots for configured projects |
| `script-name-path-prefix-gaps` | cache and redirect prefixes break under `SCRIPT_NAME` | a supported subpath deployment | not fired |
| `log-redaction-email-regex-quadratic` | `redact_sensitive_text` costs about 2.9 s on 64 KB of input with no `@` (measured); every generated log record passes through it, but no log site was found carrying unbounded attacker text, because the report view bounds its fields first | a log message or traceback carrying tens of KB of request-controlled text | **new** |
| `lifecycle-lease-host-local` | the lease lives under host-local `BASE_DIR` while the SA410 journal is on a durable volume, so purge and restore in different containers do not exclude each other; the `_lock.py` docstring "beside the journal" is stale | a supported cross-container or cross-host recovery topology (question 3 says same-host only) | **new** |
| `purge-authority-check-blocks-manage-commands` | the Error-level `quickscale_purge_authority.E001` fails every checked management command when the variable is unset; it is deliberate and fails closed with a clear fix message | an upgrade note omits it, or a scheduled job wedges silently | **new** |
| `update-resume-records-disk-not-writes` | SA411 records on-disk digests, not the bytes it wrote, so an editor save made during `poetry lock`, followed by a crash, is restored away on resume | two rare preconditions line up, or a report of lost edits | **new** |
| `update-resume-fail-closed-wedges` | a v1 journal from the old CLI, a kill during wiring or lock, `apply`/`embed` after an interrupted update, and symlinked tracked paths all leave the resume refusing, so a manual reconcile is needed | users hit it; no recovery doc yet | **new** |
| `kit-csrf-meta-render-time-decision` | the shell drops the CSRF meta before the response exists, so a page that ends up private (a marked view's 404, or an `hx-post` page with no form token) has no token and its htmx POST gets a 403; this fails safe | a marked view with an htmx unsafe action outside a form | **new** |
| `tenant-m2m-mixed-through-unclassified` | an implicit M2M between a tenant model and a non-tenant model (for example to `User`) keeps link rows with no org column or RLS and gets no W008 warning; no shipped module has one | a module or project adds such an M2M | **new** |
| `gate-recipes-not-roster-derived` | a new roster package passes `--check` but has no Make recipe block or CI flag, so it is never linted or tested; all five current sections have blocks | a sixth workspace package | **new** |

## Questions that would change severity

1. Is a cross-container purge/restore (Railway web replica vs `railway run`) a supported operator path? A yes promotes `lifecycle-lease-host-local` to a finding (about S2, since it reopens the SA408 race).
2. Can `QS_BACKUPS_DB_URL` legitimately point at a server that hosts other databases the privileged role can write? A yes raises `dr-restore-target-identity-unchecked` toward S2.
3. Carried: is `SCRIPT_NAME`/subpath mounting supported? (`script-name-path-prefix-gaps`)
4. Carried: are generated logs centralized and retained beyond the operator? This affects `log-redaction-email-regex-quadratic` only as a cost and availability question now that redaction exists.

## Coherence hand-offs

- **Identity check membership:** `_resolve_backup_connection` has three consumers (capture, restore, media sync), but only capture applies the identity check (F12 is the live member).
- **Error attribution:** the listings service maps every `DataError` to one field, while the blog service maps it to a generic error. The two siblings diverge.
- **Lease docstrings:** `_lock.py`'s "beside the durable journal" no longer matches SA410's journal location.

## Reconciliation log

Earlier entries (2026-11-15 through 2026-11-17, audited `ce5933b7`) remain in git history at commit `68d55acb`.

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
- 2026-11-17 — **new watchlist (8):** `log-redaction-email-regex-quadratic`, `lifecycle-lease-host-local`, `purge-authority-check-blocks-manage-commands`, `update-resume-records-disk-not-writes`, `update-resume-fail-closed-wedges`, `kit-csrf-meta-render-time-decision`, `tenant-m2m-mixed-through-unclassified`, `gate-recipes-not-roster-derived`.
- 2026-11-17 — **counts:**
  - prior open: 1;
  - still open: 0;
  - resolved this pass: 1;
  - regressed: 0;
  - withdrawn: 0;
  - new: 2.
  Total open is **2** (S3 1 · S4 1); the watchlist is **34**.
