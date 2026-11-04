# Technical Audit — Open Items

Audited: `9b337c332e0548509925ff3e37705691e1f09068` (v90) · 2026-11-03 · working tree dirty · repository public · prompt: deep-technical-audit v8

Source snapshot: HEAD `9b337c33` plus one unstaged companion deliverable,
`docs/others/arch-audit.md` (digest `66898f4ff579ec5f2b68fc8f10c13382386a42c7c04154a769bbbcc8d1886d04`,
excluded from the source basis); this deliverable is the only other working-tree change. No staged
and no untracked source. `VERSION`, `quickscale_core.__version__`, and `quickscale_cli.__version__`
are `0.90.0`. No drift between orientation and delivery.

This is the companion to `deep-architectural-audit` (`arch-audit.md`) and `deep-coherence-audit`
(`coherence-audit.md`). It records closeable defects; boundary and ownership problems stay with the
architectural audit. Prior full text and every fixed entry remain in git history
(`git log -- docs/others/tech-audit.md`).

## Orientation summary

QuickScale is a Python 3.14 / Django 6.0 **project generator and first-party module platform**: the
`quickscale` CLI plans and applies projects, `quickscale_core` holds the generator templates,
manifest engine, runtime seams, and DR engine, and twelve Django modules
(`quickscale_modules/*`) ship as vendored runtime dependencies at version `0.90.0`. Deployment
realities are: (a) **generated projects**, internet-facing Django apps on Railway or self-hosted
Docker, PostgreSQL 18 with FORCE RLS through a `NOSUPERUSER`/`NOBYPASSRLS` runtime role, and
`bap-web` live on Railway at 0.89.0 with local media explicitly accepted; (b) the **maintainer
toolchain**, run locally and in GitHub Actions against this repository; and (c) **local development
Compose**, which runs the development server and is not a production path. Repository visibility:
**public** (`github.com/Experto-AI/quickscale`); no `SECURITY.md`, so the disclosure rule was
applied, but this pass's one finding is an operability/contract defect (resolved 2026-11-04), not a
security finding requiring the private companion.

Entry points: module HTTP/DRF views, Stripe and Svix/Resend webhooks, management commands, the CLI,
the generator, the managed runtime URLconf, the admin surfaces, and the release workflows. Actors:
anonymous visitors, org members (viewer/member/admin/owner), platform operators (superusers),
schedulers, maintainers, and hostile uploaded content. Crown jewels: cross-tenant data behind RLS,
billing state and money movement, credentials referenced by `*_env_var` options, backup/restore, and
the release pipeline. Configuration axes: per-module `enabled`, org mode `solo`/`saas`,
`RUNTIME_DATABASE_URL` set/blank, `QUICKSCALE_ALLOW_BYPASSRLS`, trusted-proxy settings, `REDIS_URL`,
storage backend (`local`/`s3`/`r2`), backups target/automation, worker count, and the generated
theme. Tooling baseline: ruff, mypy, module-conventions harness, migration-freeze/coverage/secret-
scanning gates, actionlint/zizmor/Trivy scripts, and the gate registry; the generated-project
automation gate now runs in hosted CI and the publish preflight. Scope: full repository; depth on
the delta (React theme advisories, request-only shell routes, generated error-mail settings,
read-only admin union, notifications webhook ignored events, non-interactive CLI, contract step
classes and mechanical adoption, region-drift diagnostics, hosted automation-gate binding) and on
the prior high-risk paths. The generated-project surface has the largest blast radius because users
deploy it.

**Oracle list (declared invariants checked during the sweep).**

- Module Conventions: setting names, identity stems, public surfaces, tenant-model markers,
  authorization rules, command contracts, and the module-declaration rule that core names no module.
- Orgs: the purge is atomic and fails closed on undischarged obligations; an organization always has
  an owner; RLS is FORCE-enabled for enrolled tenant tables; tenant relations are NOT NULL.
- Notifications: forward-only delivery-status contract; Svix signature over the raw body; idempotent
  event recording; a verified event either reconciles a known delivery or is a payload error, and an
  untracked event is acknowledged as `ignored` without state.
- Forms: retention nulls the IP and clears the user agent; public submissions resolve the System org.
- Billing: Stripe API version `2026-06-24.dahlia`; webhook idempotency; one current subscription per
  organization; ownership-only checkout; configured currency gates Checkout.
- Backups: PostgreSQL-18 custom dumps are the recovery path; restore is guarded by exact filename
  confirmation and the environment gate; capture is one coherent recovery point including media.
- Generated projects: `production.py` fails closed on SECRET_KEY, DB URL, hosts, cookies, proxy
  trust, Redis client availability, and local media; `start.sh` is the deployment command;
  `predeploy.sh` runs schema work; `Dockerfile` is non-root; the managed URLconf is the runtime
  route contract and `react_shell_view` is project-owned; generated error mail never invents a
  `<project>.com` sender.
- Contract adoption: each declared step carries `managed`/`region`/`manual`/`package`/
  `informational` ownership; `apply`/`update` record managed/region steps after the deterministic
  write, a pin-proven package step, a verified manual step, and an informational step automatically;
  `--confirm-contract-adoption` may proceed for one invocation while leaving a failing manual target
  unrecorded; a manual step names a content/hash check from `step_classes_since` onward.
- `quickscale plan/apply/update/remove` accept one `--yes`/`--non-interactive` flag; each prompt
  answers its declared default; a cancellation is exit 1, a usage error exit 2, success exit 0.
- The generated-project contract is enforced by repository gates, not by prose alone.

**Data sensitivity.** Personal data: form submissions (IP, user agent, field values), account and
org-member identity, billing customer details and Stripe webhook payloads, email recipients, and
author/avatar data. Tenant business data: CRM contacts/deals, listings, blog content, credit
ledgers, notifications message history. Credentials are referenced by environment-variable name
(Stripe, Resend/Svix, AWS, backups private remote), never stored as values in first-party code;
generated `db/init.sql` and `.env.example` carry a fixed local runtime-role password. Backups contain
the full database and captured media. Severity calls for leak-shaped findings use this context.

**Guarantees and supported platforms.** RLS tenant isolation under a
`NOSUPERUSER`/`NOBYPASSRLS` role; atomic org purge with a tombstone; once-only webhook processing per
Stripe/Resend event id; forward-only notification delivery status; retention anonymization;
PostgreSQL 18 custom-format backup/restore with migration-content compatibility and captured media;
Python 3.14, Django 6.0.8, DRF 3.18.3, PostgreSQL 18; `WEB_CONCURRENCY`/`GUNICORN_WORKERS` may exceed
one (supported mode). The generated theme lock resolves zod 4.6.7, undici 8.12.3,
postcss-selector-parser 6.1.5, and minimatch 11.0.3. Railway is the sole supported production path;
Compose is local development. Unknowns: production worker count, production `ADMIN_EMAIL`, whether
the live project has real uploads, live Resend webhook subscription breadth, and whether any live
project has a missing managed-region marker; these are named in the Questions section.

**Hotspot measurements.** The 12-month churn query returned 3,916 non-merge commits and 703
fix-message commits. After filtering merges, subtree-split replays, lockfiles, generated output, and
docs, the top files remain docs (`docs/technical/roadmap.md` 1,636), `pyproject.toml`, `module.yml`,
READMEs, and tests; production source is diffuse. Subtree-split replays and docs-heavy history make
fix-density unreliable, so the §2f delta replaced the churn ranking.

**Delta classification.** `1edc5293..9b337c33` contains 28 commits (17 non-merge, 15 first-parent):
the SA333 theme-advisory refresh, the SA334 post-cutover slices (request-only shell routes,
read-only admin union, untracked notification webhooks, generated email fallbacks), SA335's
non-interactive CLI, SA336 a/b's contract step classes and mechanical/region adoption, SA337 a/b's
hosted and publish automation-gate bindings, SA277(b)'s source-window move, and roadmap/docs
commits. `96421545` is a **checkpoint-shaped behavioral commit** (the orgs/social admin default-org
change and its tests); its production and test hunks were read in full. The remaining commits are
review-tracked or housekeeping (docs, changelog, audit/roadmap). Test hunks add coverage rather than
weaken it: no test was deleted, no `skip`/`xfail` was added without a guard, and the changed
assertions either pin the new exit-code contract or the new region/adoption behavior. The
fix-regression pass re-read the SA333–SA337 closures at their anchors; no regression was found. The
new region/adoption code contributed one finding (resolved 2026-11-04) and two watchlist items.

### Coverage and residual risk

- **Read in full (delta and re-verification):** the interaction/non-interactive CLI path
  (`interaction.py`, `apply_command.py`, `plan_command.py`, `_plan_*.py`, `_steps.py`,
  `_finalize.py`, `_runtime.py`, `_module_update.py`, `_module_shared.py`, `_module_update_io.py`),
  the contract-vintage path (`contract_vintage.py`, `_context.py`, `apply_command.py`,
  `_module_update.py`), `project_blocks.py`, `project_state_hashes.py`,
  `project_state_manager.py`, `schema/state_schema.py`, `manifest/schema.py`,
  `manifest/loader_sections.py`, `data/project_contract.yml`, `contract_vintage` tests,
  `runtime/urls.py`, `runtime/admin.py`, the notifications webhook/service/view path, the orgs
  admin default-org path, the generated production settings and React form renderer, the
  gate-registry/sync/postgres-provisioning scripts, the changed workflows, and the release note.
  Prior high-risk areas (billing, orgs, auth, CRM, forms, storage, blog, backups, CLI, generated
  deployment) were re-sampled at their fix anchors.
- **Sampled:** the React theme TSX outside `FormRenderer.tsx`, `quickscale_devtools` outside the
  website-migration source window, the full module-conventions harness, migrations beyond
  constraints/RLS targets, and the docs tree.
- **Skipped:** `bap-web` (external deployment), real Stripe/S3/Railway/Resend services, the full
  test suite, Playwright/E2E, the frontend bundle/build, Docker image scanning, and a fresh
  dependency audit. The postcss/zod lock was read, not re-audited.
- **Audit tools:** `ruff 0.16.3` over every changed first-party Python source file (all checks
  passed; cache outside the repository). `sync_ci_gate_jobs.py --check` and
  `check_gate_parity.py` both report current generated gate wiring. No `pip-audit`/`pnpm audit` was
  run; the delta's lock resolves zod 4.6.7, undici 8.12.3, postcss-selector-parser 6.1.5, and
  minimatch 11.0.3.
- **Empirical checks:** (1) `pytest quickscale_cli/tests/test_cli_non_interactive.py` — 18 passed;
  (2) `pytest quickscale_cli/tests/test_contract_vintage_enforcement.py` — 65 passed;
  (3) `pytest scripts/test_check_project_contract_vintage.py` — 100 passed;
  (4) `pytest scripts/test_gate_parity.py scripts/test_gate_registry_split_parity.py` — 248 passed;
  (5) `pytest scripts/test_provision_ci_postgres.py scripts/test_check_generated_project_automation.py`
  — 54 passed; (6) region/state tests — 10 passed; (7) the orgs admin suite under the restricted
  PostgreSQL profile — 52 passed; (8) notifications views/admin — 19 passed; (9) billing admin — 18
  passed; (10) social admin — 55 passed; (11) generated production contract + React theme
  integration — 70 passed. Subset runs hit the repository's 90% coverage gate, which is expected
  for a partial run; the tests themselves passed. (12) A scratch model of the contract recorder
  showed `apply_contract_adoption` records all 72 declared steps when `step_classes is None`, while
  the mechanical path on a Makefile without markers records only the two `managed` steps. No
  repository source was modified; the scratch script used a temporary directory.
- **Category activation:** active: I, II, III, IV, V, VI, VII, VIII, IX, X · inert: the ML/LLM,
  firmware, and native/FFI blocks (no such surface) · archetypes: code/config generator, CLI,
  library, service/webhook, multi-tenant, data-ish pipeline.
- **§3b scenarios:** *committed, reply lost* — re-checked billing checkout/debit idempotency and the
  Stripe/Resend webhook idempotency paths; no new candidate. *Interrupted between steps* —
  re-checked the backup restore artifact/snapshot relink, the restore lock, and the module-update
  journal; no new candidate. *Old work resumes* — re-checked webhook ordering and the backup
  create/restore leases; no new candidate. *Authority or data withdrawn* — re-checked org role
  changes, account deletion, email-address changes, and provider mutations; no new candidate.
  *Dependency slow or unavailable* — not traced in depth this pass; the
  `single-sync-worker-vendor-calls` watchlist remains. *Versions or environments differ* —
  re-checked the Redis client dependency, PostgreSQL tooling, generated action pins, the
  module-update vintage path, and the state-file `managed_regions` addition; no new candidate.
- **Variant, sibling, and chain passes:** prior fix patterns were re-read across their sibling
  modules (prompt routing, tenant filters, upload paths, webhook idempotency, admin permissions, CLI
  path handling, unhandled webhook event types). The 23 carried watchlist items were re-evaluated.
  The resolved region-hint finding chained with the architectural root
  `generated-contract-adoption-unverified`: the region hint was the operator-facing trigger for the
  bulk-adoption behavior the architectural audit owns. No pair of open findings composes into a worse
  outcome beyond that structural chain. The
  coherence hand-offs `orgs-invitation-notification-failure` and
  `listings-publish-org-fallback` remain resolved; the coherence audit's hand-offs to this audit
  (`readonly-admin-computed-fields`, `webhook-unmatched-event-policy`) are resolved. The
  architectural audit's Red flags section reports none at `9b337c33`.
- **What this silence does not cover:** real Railway/Firebase/Stripe/S3/Resend behavior, production
  environment values (`WEB_CONCURRENCY`, `ADMIN_EMAIL`, `REDIS_URL`, whether backups run, whether any
  project has real uploads or a missing region marker), browser/UI behavior, Docker image scanning,
  dependency advisories beyond the carried lock read, and the skipped subsystems. A clean category
  here is not evidence of a clean deployment.

## Machine-readable index

```yaml
schema: tech-audit/v6
audited: 9b337c332e0548509925ff3e37705691e1f09068
items:
  - {id: region-drift-hint-bulk-adopts-manual-steps, status: resolved, severity: S2, category: VI,
     title: "The region-drift hint recommends a flag that bulk-records manual contract adoption",
     effort: Small, confidence: High, reality: generated-project,
     anchors: [quickscale_cli/src/quickscale_cli/commands/_status_display.py,
               quickscale_cli/src/quickscale_cli/utils/module_wiring_manager.py,
               quickscale_cli/src/quickscale_cli/commands/apply_command.py],
     fix_files: [quickscale_cli/src/quickscale_cli/commands/_status_display.py,
                 quickscale_cli/src/quickscale_cli/utils/module_wiring_manager.py,
                 quickscale_cli/src/quickscale_cli/commands/apply_command.py,
                 quickscale_cli/tests/test_contract_vintage_enforcement.py,
                 quickscale_cli/tests/test_status_command.py],
     depends_on: [], chain: [generated-contract-adoption-unverified],
     first_seen: 2026-11-03, last_verified: 2026-11-04}
  - {id: contract-content-check-unread, status: resolved}
  - {id: apply-yes-auto-confirms-destructive-remote, status: watchlist}
  - {id: orgs-role-mixin-checks-request-org, status: watchlist}
  - {id: backups-upload-restore-by-model-permission, status: watchlist}
  - {id: single-sync-worker-vendor-calls, status: watchlist}
  - {id: social-config-error-served-200, status: watchlist}
  - {id: account-deletion-hook-exception-text, status: watchlist}
  - {id: deploy-existing-settings-module-never-corrected, status: watchlist}
  - {id: orgs-provider-id-check-blocks-migrate, status: watchlist}
  - {id: crm-stage-seed-lost-on-commit-failure, status: watchlist}
  - {id: development-workflow-intermittent-root-500, status: watchlist}
  - {id: core-e2e-poetry-cache-install-candidates, status: watchlist}
  - {id: orgs-contextvar-leak-on-db-error, status: watchlist}
  - {id: orgs-personal-membership-not-owner, status: watchlist}
  - {id: orgs-purge-unclassified-models, status: watchlist}
  - {id: tenant-admin-org-selector, status: watchlist}
  - {id: billing-webhook-payload-retention, status: watchlist}
  - {id: billing-provider-erasure, status: watchlist}
  - {id: billing-refunds-disputes, status: watchlist}
  - {id: auth-email-verification-none, status: watchlist}
  - {id: auth-account-deletion-no-reauth, status: watchlist}
  - {id: notifications-pre-signature-db-read, status: watchlist}
  - {id: media-storage-orphans, status: watchlist}
  - {id: backups-artifact-path-trust, status: watchlist}
  - {id: social-cache-bulk-invalidation, status: watchlist}
```

## Summary table

Rows record audit-time severity; current status is in the machine-readable index above.

| ID | Sev | Cat | Title | Effort | Conf | Since |
|---|---|---|---|---|---|---|
| — | — | — | No open findings | — | — | — |

## Findings

No open findings.

## Safeguard matrix

Compact; each cell names the layer that supplies the safeguard, the finding ID for a gap, or
`unknown`/`n/a` with the reason.

| Population | Authentication | Authorization / scope | Input & limits | Durability / atomicity | Notes |
|---|---|---|---|---|---|
| Generated boot (`start.sh`, `predeploy.sh`, Dockerfile) | n/a | non-root image, `SECRET_KEY` guard, runtime-role split | readiness `/ready/` gates DB + migrations; `/healthcheck/` liveness | pre-deploy migrations once; boot provisions the runtime role | verified; Compose is dev only |
| Generated HTTP (base/production settings) | Django session | `ALLOWED_HOSTS`, CSRF, secure cookies, HSTS, conditional proxy trust | no request-size tuning | n/a | verified; email fallbacks now use a module sender or `ADMIN_EMAIL`, empty `ADMINS` otherwise |
| Generated runtime URLconf | n/a | shell routes + module includes; project-owned `react_shell_view` | no capturing groups; every shell view receives only the request | n/a | verified by `test_runtime_urls.py` |
| Module content APIs (CRM/blog/listings/forms/orgs) | session + allauth | org role + RLS + object filters | DRF serializers, throttles | transactions on writes | prior fixes re-verified |
| Public endpoints (forms submit, blog/listing public, social) | anonymous by design | System-org scope / published filter | forms 5/hour, blog/listing 5/hour | atomic submission | prior fixes re-verified |
| Webhooks (Stripe, Resend/Svix) | signature over raw body | event-type allowlist/permission | no throttle by declared rule 26 | event-id dedup + advisory/parent lock | verified: untracked Resend events return `200 {"status":"ignored"}` with no state; Stripe already ignores unknown types; pre-signature read watchlist |
| Admin surfaces | staff + model perms | superuser policy for org data; request org selector | n/a | read-only snapshot admins; change views verified | operator default/notice verified; read-only union verified across all 8 subscribers; non-operators fail-closed |
| Management commands | operator | `--confirm`/env gate, scheduled-off | dry-run on prune/restore | command-owned transactions | prior fixes re-verified |
| CLI (plan/apply/update/remove) | local operator | confirmation + advisory lock | module-name/path validation; one `--yes` flag | apply backup/rollback; update journal | non-interactive path verified by tests; destructive/remote defaults are a watchlist item; the region hint states the adoption flag's scope |
| Contract adoption (apply/update) | operator | step classes + confirmation | 55/55 manual `content_check` values evaluated at adoption | verified manual, informational, package, and written managed/region steps record with no flag | `apply`/`update` record only passing proofs; `--confirm` proceeds while naming each failing target; the end-to-end probe remains (SA336 d) |
| Uploads (blog/listings/storage) | session + member | org-scoped rows; public media by design | size/format/dimension checks before decode | object storage; org purge deletes declared media | prior fixes re-verified |
| Tenant ORM/RLS | n/a | `TenantManager` + FORCE RLS | n/a | GUC per scope | prior fixes re-verified |
| Caches / throttles | n/a | per-user/anon scopes | DRF rates | shared cache required | Redis client declared; prior fix verified |
| Release pipeline | GitHub OIDC / tokens | least privilege, SHA pins | n/a | artifact promotion | verified; generated-project automation gate runs in a hosted job and the publish preflight, with the restricted profile provisioned |
| Dependencies | n/a | lockfiles/pins | n/a | n/a | postcss advisory retired; lock read (zod 4.6.7, undici 8.12.3, postcss-selector-parser 6.1.5, minimatch 11.0.3); no fresh audit |
| Backups | n/a | operator/admin gate | checksum/format/migration identity/media capture | dump+sidecar; restore lease | prior fixes re-verified |
| Status/drift diagnostics | n/a | read-only | region marker/body hash and managed-file drift | n/a | region drift verified; a modified region refreshes on a plain `apply`/`update` |

## Fix order and batching

**No open finding.** The region/apply remediation text names the plain command, and the
`--confirm` help states the per-step record, with the focused tests pinning both. No other finding depended on it. The watchlist items are
not batched: `apply-yes-auto-confirms-destructive-remote` needs a product decision, not a patch. No conflicts
between the closed finding and the watchlist.

## Per-subsystem verdicts

- **CLI / non-interactive path:** no open finding; the prompt routing, exit codes, cancellation
  path, `--yes` option, and the region-hint scope were read and the test suite passed.
- **Contract adoption / status / regions:** no open finding; the verified per-step record path,
  region body hashes, drift diagnostics, class filtering, and the plain-command remediation text
  were read and tested. The end-to-end acceptance probe (SA336 d) remains.
- **Generated runtime/URLconf:** no open finding; shell routes are non-capturing and request-only,
  and `test_runtime_urls.py` resolves every shell path.
- **Notifications:** no open finding; the untracked-event acknowledgement, signature-over-raw-body,
  event-id dedup, forward-only status, and parent-message locking were verified, with the admin and
  webhook tests passing under the restricted PostgreSQL profile.
- **Orgs/admin:** no open finding; the operator default/notice, fail-closed non-operator path, and
  read-only union were verified; the orgs admin suite passed under the restricted role.
- **Generator/settings/email:** no open finding; the production SECRET_KEY/DB/host/cookie/proxy/
  Redis/media guards and the module-sender email fallbacks were re-read and rendered-settings tests
  passed.
- **Release pipeline:** no open finding; the new automation gate is present in hosted CI and the
  publish preflight, provisions the restricted profile in the same job, and passes the gate-parity
  checks.
- **Billing:** no new open finding; the metadata-key, webhook-ordering, invoice-failure,
  credit-scope, debit-idempotency, checkout-reuse, zero-credit, and currency-gate fixes are present;
  the billing admin suite passed.
- **Backups/DR:** no new open finding; restore artifact/snapshot relink, single-transaction restore,
  prune keep-last, lock lifetime, media capture/restore, and checksums re-read.
- **Auth/CRM/storage/forms/blog/listings/social:** no new open finding; the prior tenant-boundary,
  upload, retention, option-validation, and email-change fixes are present; the social admin suite
  passed.
- **Theme/frontend:** sampled; the zod 4 lock and `FormRenderer` port were read; no build or TSX
  execution was run.
- **Scripts/gates:** no open finding; the class/registration tests passed and the generated wiring
  is current. The staged-mapping class gap is a tooling gap.

## Clean sweeps and rejected candidates

- **Region/adoption:** verified the mechanical-only path records only the two `managed` steps, the
  region-without-markers case stays blocking, the region-with-complete-markers case records, the
  status repair sequence, and the region drift hashes. The region/adoption paths are clean, and the
  hint's scope finding is resolved.
- **Non-interactive CLI:** verified `plan`, `apply`, `update`, and `remove` route prompts through
  `interaction.py`; `remove --yes` still requires `--force`; a declined update exits 1; a second
  no-op apply exits 0; an invalid explicit `--package` is a usage error (exit 2). The AST prompt
  guard passed.
- **React shell:** verified the profile/settings and org-scoped sub-route alternations are
  non-capturing; `test_runtime_urls.py` resolves every shell path against a request-only view.
- **Read-only admin:** verified the union of model fields, declared `readonly_fields`, and
  `_extra_readonly_fields`; all eight subscribers' change views return 200 in the conformance tests.
- **Notifications webhook:** verified a signed `contact.created` and an unknown `email.*` event
  return `200 {"status":"ignored"}` with no delivery state; bad signatures and malformed payloads
  remain 400. The billing webhook already ignores unknown Stripe event types (`processing_status =
  "ignored"`), so the sibling pattern is present.
- **Email fallback:** verified generated production settings use a module-projected sender or
  `ADMIN_EMAIL`, keep Django's localhost aliases otherwise, and leave `ADMINS` empty; no
  `<project>.com` address is emitted.
- **Tenant admin:** verified the platform-operator default (System, else the sole non-personal org)
  and the "organization not selected" notice; non-operators stay fail-closed.
- **Automation gate:** verified the registry host/publish bindings, the generated job's six steps
  and Postgres service, the provisioning step, the `GITHUB_ACTIONS` make recipe, and the publish
  ordering; the gate-parity and provisioning tests passed.
- **Contract step classes:** verified the destination class mapping, the manual content-check shape
  rule, the non-retroactivity baseline, and the merge/staged checks; 100 gate tests passed.
- **Rejected — "`sa334a` should be `manual`":** the change is the managed runtime URLconf shipped
  through the dependency; the step correctly says no project-side edit is needed for the standard
  project, and the copied-pattern case is named in its adoption text. Not a finding.
- **Rejected — "the `--yes` destructive/remote default is a defect":** it is deliberate and
  documented in the release note/user manual; it is a watchlist item, not a finding. A test that
  pins the behavior is a tooling gap.
- **Rejected — "the content-check reader is a live finding":** no step declares a `content_check`
  today, so the missing reader is dormant; it is a watchlist item, not a live finding.
- **Rejected — "the update continue prompt's default change is a defect":** the release note records
  it as a breaking change; deliberate behavior.
- **Scanner hits dismissed:** `ruff` passed on all changed source files; no committed credential was
  found in the delta; no dependency hit was re-verified at audit time. The carried postcss exception
  remains retired by the React theme lock; the current lock resolves the patched versions.
- **Fact correction (companion artifact):** the working-tree architectural audit records "72 steps /
  124 nested adoption entries". The declaration measured at `9b337c33` has **72 top-level steps and
  135 nested `adoption_steps`**; the `migration_upgrade_path.md` figure of 135 is correct, and the
  architectural audit's 124 is the value to correct when the companion next reconciles.

## Structural smells

- **Media ownership is partly modeled** (arch `media-ownership-unmodeled`): SA338 (a) makes new
  upload keys carry an org/user segment and SA338 (b) makes the org purge delete each module's
  declared media prefix; SA339 (b) writes the durable purge record provisionally inside the purge
  transaction and marks it committed at the commit boundary so a restore cannot erase the purge
  evidence, while row/tenant deletion outside the purge and restore re-application still have no
  media path. The technical watchlist `media-storage-orphans` records the remainder.
- **The generator's Jinja environment disables autoescape for every template, including HTML**
  (arch watchlist `generator-autoescape-off`): safe only while every rendered value is validated; no
  live injection sink found.

## Tooling gaps

- **The staged contract gate passes `mapping_changed=False`**, so a staged emission-mapping-only
  change is shape-checked but not class-checked; the CI gate catches it after commit. Add the
  mapping-change derivation to `_vintage_staged` so the pre-commit gate matches the CI gate.
- **No test pins the `--yes` destructive/remote default.** The non-interactive tests use
  `--no-docker`, so the destructive/remote prompt is not exercised; a test would make the deliberate
  behavior visible and catch a future default change.
- **No fresh dependency or image scan this pass.** The lock was read, not audited; the prior
  postcss exception is retired, but a future advisory needs the existing dependency gate to run and
  fail the build.
- **The region-drift `modified` case resolves to a plain refresh.** `status` reports the label and
  a no-delta `apply`/`update` refreshes and records the body with no confirmation flag; the focused
  repair test pins it.

## Watchlist and accepted trade-offs

Every prior trigger was re-evaluated this pass. All are **not fired** unless stated. The chain pass
reads this list.

| ID | Concern | Trigger that would promote/revoke | This pass |
|---|---|---|---|
| `apply-yes-auto-confirms-destructive-remote` | `--yes` takes the destructive/remote prompt's default `True` (stale-volume removal, local migrations, Railway deploy); the stale-volume prompt also defaults to removal | an automation uses `quickscale apply --yes` on a Railway-linked or Docker-starting project expecting only non-destructive prompts; a stale-volume removal surprises an operator | **new**: deliberate/documented in `release-v0.90.0.md` and `user_manual.md`; no incident evidence |
| `orgs-role-mixin-checks-request-org` | `OrgRoleMixin.dispatch` checks `resolve_request_org()` while `get_organization()` prefers the URL slug | a new path sets `request.org` on `/orgs/<slug>/` for a non-superuser | not fired: the only setters remain the middleware and `_api_views.py` |
| `backups-upload-restore-by-model-permission` | uploaded-dump restore needs `change_backuppolicy` + `QUICKSCALE_BACKUPS_ALLOW_RESTORE=true` | that permission granted to non-superuser staff while restore is enabled | not fired: no permission change |
| `single-sync-worker-vendor-calls` | one sync worker plus Stripe's default stalls all requests | `WEB_CONCURRENCY` > 1 in production or a vendor latency incident | not fired: unchanged |
| `social-config-error-served-200` | DRF payload views return 200 with `str(exc)` | a new raise of `SocialConfigurationError` | not fired: no new raise site |
| `account-deletion-hook-exception-text` | undeclared reconcile hooks flash `str(exc)` | a documented host extension point for that hook | not fired: module-extension.md still limits it |
| `deploy-existing-settings-module-never-corrected` | deploy keeps an existing `DJANGO_SETTINGS_MODULE` | an older Railway service fails to boot | not fired: `_deploy_service_config.py` still leaves it alone |
| `orgs-provider-id-check-blocks-migrate` | the conformance ERROR blocks `check`/`migrate` (deliberate) | a contract-vintage step that does not list it | not fired: deliberate |
| `crm-stage-seed-lost-on-commit-failure` | an `on_commit` seed failure leaves an org without stages | a report of an org without stages | not fired: unchanged |
| `development-workflow-intermittent-root-500` | one unreproduced 500 on `/` in E2E | a recurrence with a traceback | not fired: no new evidence |
| `core-e2e-poetry-cache-install-candidates` | Poetry "Unable to find installation candidates" | a recurrence with a fresh cache | not fired: the tag E2E passed after the local wheelhouse fix |
| `orgs-contextvar-leak-on-db-error` | `org_scope` restores the DB GUC inside the atomic before restoring the ContextVar | a caller catches a DB error inside `org_scope` and continues | not fired: unchanged |
| `orgs-personal-membership-not-owner` | any membership in an `is_personal` org is treated as the user's personal org | an invitee in a personal org plus a switch back to solo mode | not fired: unchanged |
| `orgs-purge-unclassified-models` | the purge plan covers marker-derived tenant models; a plain `organization_id` project model survives | a project adds such a model and the CI isolation check is bypassed | not fired: unchanged |
| `tenant-admin-org-selector` | `TenantModelAdmin` trusts a POST/GET org UUID; superuser-only staff is a policy | a non-superuser staff account is created | not fired: no non-superuser staff; the default-org change keeps non-operators fail-closed |
| `billing-webhook-payload-retention` | `WebhookEvent.payload` stores full Stripe customer/invoice PII; org purge declares `SKIP` | a customer erasure/retention policy covers webhook payloads | not fired: unchanged; no retention job |
| `billing-provider-erasure` | no Stripe Customer/invoice deletion after account/org removal | a privacy policy or contract requires provider-side erasure | not fired: no policy change |
| `billing-refunds-disputes` | `charge.refunded`, `charge.dispute.created`, `invoice.voided` are ignored | the product adds refunds/disputes to the billing contract | not fired: explicit non-goal |
| `auth-email-verification-none` | the auth module ships `ACCOUNT_EMAIL_VERIFICATION="none"` with open registration | a capability is granted on an unverified email match | not fired: explicit default; invites need the token |
| `auth-account-deletion-no-reauth` | the account-delete POST needs only session + CSRF | a threat model requires elevation for irreversible self-service deletion | not fired: confirmation page is deliberate |
| `notifications-pre-signature-db-read` | `ingest_webhook_event` loads the settings snapshot before verifying the Svix signature | sustained unauthenticated traffic to the webhook endpoint | not fired: one cheap `exists()` per request; no throttle by rule 26 |
| `media-storage-orphans` | deleting a blog/listing media row directly leaves its object behind; the org purge now deletes declared media and leaves a durable purge record, but row-level cleanup has no storage path | an erasure/retention obligation covers media objects | not fired: the org purge path and the durable record landed; row-level cleanup and restore re-application remain with the arch finding |
| `backups-artifact-path-trust` | download/restore/purge treat a restored row's paths as authoritative | a crafted/restored DB row reaches the backup admin | not fired: trusted-match upload path remains the boundary |
| `social-cache-bulk-invalidation` | Django admin bulk delete does not invalidate the social public payload cache | a bulk delete is used on published social links | not fired: no documented bulk-delete workflow |

The prior acceptance recorded the postcss dependency as a dev-only build-time path in the React
starter; the 0.90.0 lock now resolves `postcss-selector-parser@6.1.5` and the advisory is retired.
A finding with no matching accepted entry blocks release.

## Questions that would change severity

- **Is `WEB_CONCURRENCY` greater than one in any live production project?** This affects the carried
  `single-sync-worker-vendor-calls` watchlist.
- **Does any live project start real media uploads or have backups enabled?** This affects the
  carried `media-storage-orphans` and `backups-*` watchlists.
- **Is a non-superuser staff account used anywhere?** This is the trigger for the carried
  `tenant-admin-org-selector` authority watchlist; the default-org change keeps non-operators
  fail-closed.

## Coherence hand-offs

- The prior coherence hand-offs to this audit (`readonly-admin-computed-fields`,
  `webhook-unmatched-event-policy`, `notifications-pre-signature-db-read`,
  `generated-email-fallback-domain`, `tenant-admin-default-org`) are resolved or carried as
  watchlist; no new sibling divergence passed §0 this pass.
- The region/CLI finding was not a sibling divergence: `plan`, `apply`, `update`, and `remove`
  share one prompt contract; the defect was a remediation message inside that shared surface. It is
  resolved.
- The coherence audit's `tenant-admin-authority` and `notifications-webhook-throttle` dispositions
  remain consistent by design; the tenant default-org change does not reopen the non-superuser
  premise.

## Reconciliation log

- 2026-11-03 — pass `9b337c33` (v90); prior audited SHA `1edc5293` (v90); delta `1edc5293..9b337c33`
  is 28 commits (17 non-merge, 15 first-parent). Prior full text is in git history.
- 2026-11-03 — **prior resolved, still resolved (fix anchors re-read):** the six fixes from the
  prior pass — `react-shell-route-capturing-group`, `notifications-admin-recipient-count`,
  `notifications-webhook-unmatched-event`, `generated-email-fallback-domain`,
  `tenant-admin-default-org`, `generated-project-automation-local-only` — plus the 43 resolved IDs
  recorded in the prior log: `billing-subscription-checkout-metadata-key-too-long`,
  `crm-deal-owner-cross-tenant`, `media-s3-fixed-path-overwrite`, `orgs-admin-can-demote-owner`,
  `generated-compose-called-production-runs-debug`, `generated-redis-cache-missing-client`,
  `forms-null-optional-field-500`, `billing-webhook-status-applied-out-of-order`,
  `billing-invoice-payment-failed-unscoped`, `billing-credit-services-missing-org-scope`,
  `billing-debit-not-idempotent`, `billing-checkout-double-submit`,
  `backups-restore-drops-own-artifact-row`, `backups-prune-no-keep-last`,
  `backups-restore-not-atomic`, `backups-creation-lock-expires-live`,
  `auth-profile-email-change-desync`, `cli-remove-accepts-path-traversal`,
  `dockerignore-bakes-local-backups`, `cli-apply-force-never-forces`,
  `e2e-generated-ci-contract-stale-grep`, `publish-pypi-no-skip-existing`,
  `media-image-decode-before-dimension-cap`, `orgs-bulk-delete-leaves-zero-owners`,
  `orgs-admin-org-delete-blocked`, `orgs-slug-new-shadows-route`,
  `backups-validate-action-view-permission`, `backups-dump-files-world-readable`,
  `backups-filename-second-resolution-collision`, `forms-csv-export-materializes-all-values`,
  `forms-option-values-not-validated`, `generated-readme-examples-invalid`,
  `billing-zero-credit-plan-webhook-loop`, `auth-deletion-logs-pii`,
  `beta-migrate-existing-recipient-no-dirty-guard`, `notifications-message-status-aggregate-race`,
  `forms-retention-skips-null-ip-rows`, `backups-run-under-runtime-role`,
  `allow-bypassrls-serving-undetected`, `migrate-runs-per-replica`,
  `templates-local-media-production`, `templates-healthcheck-liveness`,
  `media-sync-manifest-traversal`. No regression found in the delta.
- 2026-11-03 — `braces-build-time-advisory`: **withdrawn** (prior disposition; advisory withdrawn
  upstream).
- 2026-11-03 — **prior watchlist carried (trigger not fired):** `contract-content-check-unread` and
  `apply-yes-auto-confirms-destructive-remote` are new this pass; the 23 prior items —
  `orgs-role-mixin-checks-request-org`, `backups-upload-restore-by-model-permission`,
  `single-sync-worker-vendor-calls`, `social-config-error-served-200`,
  `account-deletion-hook-exception-text`, `deploy-existing-settings-module-never-corrected`,
  `orgs-provider-id-check-blocks-migrate`, `crm-stage-seed-lost-on-commit-failure`,
  `development-workflow-intermittent-root-500`, `core-e2e-poetry-cache-install-candidates`,
  `orgs-contextvar-leak-on-db-error`, `orgs-personal-membership-not-owner`,
  `orgs-purge-unclassified-models`, `tenant-admin-org-selector`,
  `billing-webhook-payload-retention`, `billing-provider-erasure`, `billing-refunds-disputes`,
  `auth-email-verification-none`, `auth-account-deletion-no-reauth`,
  `notifications-pre-signature-db-read`, `media-storage-orphans`,
  `backups-artifact-path-trust`, `social-cache-bulk-invalidation` — all carried with the trigger
  evaluations above.
- 2026-11-03 — `postcss-selector-parser-build-time-advisory`: **retired** (the React theme lock
  resolves 6.1.5; the advisory was already retired in the prior pass). No new dependency hit was
  verified this pass.
- 2026-11-03 — `cli-headless-gap` (architectural structural smell recorded in the prior technical
  audit): **resolved** by SA335's shared `--yes`/`--non-interactive` contract; the prior technical
  audit's structural-smell line is removed from the current document, and the non-interactive path
  is in the matrix and clean sweeps.
- 2026-11-03 — **new open:** `region-drift-hint-bulk-adopts-manual-steps` (S2, VI). Reproducer and
  fix are in the finding; the scratch recorder check recorded all 72 declared steps for one
  `apply_contract_adoption` call and only the two `managed` steps for the mechanical path.
- 2026-11-03 — **new watchlist:** `contract-content-check-unread` (dormant; no step declares a
  check) and `apply-yes-auto-confirms-destructive-remote` (deliberate/documented).
- 2026-11-03 — **fact correction:** the working-tree architectural audit's "72 steps / 124 nested
  adoption entries" is not reproducible from `project_contract.yml`; the measured count is **72
  steps / 135 nested entries**, matching `migration_upgrade_path.md`. The companion should correct
  its figure on its next reconciliation.
- 2026-11-03 — reconciliation counts: prior open **0**; prior resolved **49** (43 + the six recent
  fixes); prior withdrawn **1**; carried watchlist **23**; prior accepted **0**; regressed **0**;
  superseded **0**; new open **1**; new watchlist **2**; new accepted **0**; retired **0**. Total
  open **1** (S2 1 · S3 0); watchlist **25**.
- 2026-11-04 — `region-drift-hint-bulk-adopts-manual-steps`: **resolved**. The status/apply
  remediation and the `--confirm-contract-adoption` help state the flag's scope and name
  `quickscale status` as the manual-step list; the concurrent-apply retry repeats the original
  command; both pinned tests assert it. Total open **0**; watchlist **25**.
- 2026-11-04 — `contract-content-check-unread`: **resolved**. Adoption evaluates each manual step's
  check before the state write, and all 55 manual steps declare one. Watchlist **24**.
- 2026-11-04 — `media-storage-orphans`: **carried**. The org purge now deletes blog and listing
  objects under the organization's owner prefix after the row transaction commits, and a failed
  delete is retried through the tombstone. Row-level media deletion and restore reconciliation
  remain uncovered; arch `media-ownership-unmodeled` stays open for SA339. Watchlist **24**.
- 2026-11-04 — `media-storage-orphans`: **carried** (SA339 b). The org purge writes the durable
  record provisionally inside its top-level transaction and marks it committed at the commit
  boundary, so a write failure rolls the purge back and an aborted purge is never read as committed;
  a caller-owned outer transaction or disabled autocommit is refused before deletion. Row-level
  media deletion and restore re-application remain uncovered; arch `media-ownership-unmodeled`
  stays open for SA339 (c). Watchlist **24**.
- 2026-11-04 — **structural smells resolved (SA336 c4).** Generated-project contracts record a
  step only when its proof passes: verified manual targets and informational steps record with no
  flag, the confirmation records only passing steps and proceeds for one invocation, and a
  no-delta `apply` refreshes a present managed region whose body drifted or has no recorded hash.
  The flag-based adoption and region-refresh smells are removed; only the end-to-end probe (SA336
  d) remains with arch `generated-contract-adoption-unverified`. Watchlist **24**.
