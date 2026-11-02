# Technical Audit — Open Items

Audited: `1edc52934fa89f4b43e7b85325f4417cab7fc951` (v90) · 2026-11-02 · working tree dirty · repository public · prompt: deep-technical-audit v8

Source snapshot: HEAD `1edc5293` plus one unstaged companion deliverable,
`docs/others/arch-audit.md` (digest `686168f2271c7cb126daa10fb547dbd0a9f7b90d6b7aeb9af18626c95782cb14`,
excluded from the source basis); this deliverable is the only other working-tree change. No staged
and no untracked source. No drift between orientation and delivery. Cite a finding by its slug ID;
section numbers are not stable.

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
applied, but none of this pass's open findings is a security finding requiring the private
companion.

Entry points: module HTTP/DRF views, Stripe and Svix/Resend webhooks, management commands, the CLI,
the generator, the managed runtime URLconf, and the release workflows. Actors: anonymous visitors,
org members (viewer/member/admin/owner), platform operators (superusers), schedulers, maintainers,
and hostile uploaded content. Crown jewels: cross-tenant data behind RLS, billing state and money
movement, credentials referenced by `*_env_var` options, backup/restore, and the release pipeline.
Configuration axes: per-module `enabled`, org mode `solo`/`saas`, `RUNTIME_DATABASE_URL` set/blank,
`QUICKSCALE_ALLOW_BYPASSRLS`, trusted-proxy settings, `REDIS_URL`, storage backend
(`local`/`s3`/`r2`), backups target/automation, worker count, and the generated theme.
Tooling baseline: ruff, mypy, module-conventions harness, migration-freeze/coverage/secret-scanning
gates, actionlint/zizmor/Trivy scripts, and the gate registry; the generated-project automation
gate is local-only (finding `generated-project-automation-local-only`). Scope: full repository;
depth on the delta (runtime URLconf, notifications webhook/admin, generated production settings,
orgs admin, project-block generation, DR media/restore, update journal, release workflows) and on
the prior high-risk paths. The generated-project surface has the largest blast radius because users
deploy it.

**Oracle list (declared invariants checked during the sweep).**

- Module Conventions: setting names, identity stems, public surfaces, tenant-model markers,
  authorization rules, command contracts, and the module-declaration rule that core names no module.
- Orgs: the purge is atomic and fails closed on undischarged obligations; an organization always has
  an owner; RLS is FORCE-enabled for enrolled tenant tables; tenant relations are NOT NULL.
- Notifications: forward-only delivery-status contract; Svix signature over the raw body; idempotent
  event recording; a webhook event either reconciles a known delivery or is a payload error.
- Forms: retention nulls the IP and clears the user agent; public submissions resolve the System org.
- Billing: Stripe API version `2026-06-24.dahlia`; webhook idempotency; one current subscription per
  organization; ownership-only checkout; configured currency gates Checkout.
- Backups: PostgreSQL-18 custom dumps are the recovery path; restore is guarded by exact filename
  confirmation and the environment gate; capture is one coherent recovery point including media.
- Generated projects: `production.py` fails closed on SECRET_KEY, DB URL, hosts, cookies, proxy
  trust, Redis client availability, and local media; `start.sh` is the deployment command;
  `predeploy.sh` runs schema work; `Dockerfile` is non-root; the managed URLconf is the runtime
  route contract and `react_shell_view` is project-owned.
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
Python 3.14, Django 6.0.8, PostgreSQL 18; `WEB_CONCURRENCY`/`GUNICORN_WORKERS` may exceed one
(supported mode). Railway is the sole supported production path; Compose is local development.
Unknowns: production worker count, production `ADMIN_EMAIL`, whether the live project has real
uploads, and live Resend webhook subscription breadth; these are named in the Questions section.

**Hotspot measurements.** The 12-month churn query returned 3,787 non-merge commits and 681
fix-message commits. After filtering merges, subtree-split replays, lockfiles, generated output, and
docs, the top files remain docs (`docs/technical/roadmap.md` 1,623), `pyproject.toml`, `module.yml`,
READMEs, and tests; production source is diffuse. Subtree-split replays and docs-heavy history make
fix-density unreliable, so the §2f delta replaced the churn ranking.

**Delta classification.** `82ff3e7d..1edc5293` contains 192 commits (153 non-merge): the SA277 rename
and SA310–SA332 review-tracked tickets, release/version commits, roadmap/docs commits, and three
hygiene commits. The release commits `e6e82153` (`quickscale manage --help` outside a project),
`ca134423` (tenant-isolation `unittest.SkipTest`, E2E Node/pnpm, provenance assertion), and
`5d32a3ed` (action pin refresh) changed production or test semantics without a ticket; each was read
in full and no new defect was found. The hygiene commits `76e3d1ac` (filelock 4.2.4,
dj-database-url), `d941118f` (whitenoise/gunicorn test deps), and `2298020a`/`19d2acf0` (private
import) were read. Test hunks: 17,700 added vs 4,455 removed; no test file was deleted; the only new
skips are a shallow-checkout guard (covered by the full-history gate), optional-dependency guards,
and git-availability guards; no unlinked `xfail`. The fix-regression pass re-read the SA310–SA323
closures at their anchors; no regression was found. The post-cutover roadmap contributes five new
defects (React shell route, notifications admin/webhook/email, tenant admin default org), and the
generated-automation watchlist trigger fired at the 0.89.0 tag.

### Coverage and residual risk

- **Read in full (delta and re-verification):** `quickscale_core/runtime/urls.py`,
  `runtime/admin.py`, `runtime/seam.py`, `runtime/admin_tags.py`, `generator/project_blocks.py`,
  `manifest/loader_frontend.py`, `manifest/loader_project_blocks.py`, the generated production
  settings and URLconf templates, the notifications admin/webhook path, `orgs/admin.py` tenant
  resolution, `dr_engine/_media.py`, `_restore.py`, `_sidecar.py`, `_capture.py`, `_prune.py`,
  `_lock.py`, the module-update journal/guard files, the release workflows, and the gate registry
  entries cited. Prior high-risk areas (billing, orgs, auth, CRM, forms, storage, blog, backups,
  CLI, generated deployment) were re-sampled at their fix anchors.
- **Sampled:** the React theme TSX, `quickscale_devtools` outside the website-migration rename, the
  full module-conventions harness, migrations beyond constraints/RLS targets, and the docs tree.
- **Skipped:** `bap-web` (external deployment), real Stripe/S3/Railway/Resend services, the full test
  suite, Playwright/E2E, the frontend bundle, and a fresh dependency audit. The postcss advisory
  was re-read at audit time; the React theme lock refresh now resolves it (see the reconciliation
  log).
- **Audit tools:** `ruff 0.16.3` over every changed first-party Python source file (all checks
  passed; cache outside the repository). No `pip-audit`/`pnpm audit` was run; the Python lockfile
  now resolves filelock 4.2.4, Django 6.0.8, Pillow 13.0.0, urllib3 2.8.0, and certifi 2026.10.19,
  and the JS lock resolved `postcss-selector-parser@6.1.4` at audit time; the React theme lock now
  resolves 6.1.5. `mypy` was not run in a meaningful
  mode. Empirical checks: (1) a scratch Django URL resolver composed with a request-only
  `react_shell_view` reproduced `TypeError: react_shell_view() takes 1 positional argument but 2
  were given` for `/settings/` and `/profile/`, while `/forms/example/` resolved; (2) source reads
  confirmed the notifications admin field policy, the unmatched-webhook 400, the invented email
  domains, and the fail-closed tenant admin; (3) the 0.89.0 release failure and the local-only gate
  binding were read from the roadmap and gate registry. No repository code was modified; the URL
  resolver experiment ran in a scratch settings module.
- **Category activation:** active: I, II, III, IV, V, VI, VII, VIII, IX, X · inert: the ML/LLM,
  firmware, and native/FFI blocks (no such surface) · archetypes: code/config generator, CLI,
  library, service/webhook, multi-tenant, data-ish pipeline.
- **§3b scenarios:** *committed, reply lost* — re-checked billing checkout/debit idempotency and the
  Stripe webhook idempotency path; no new candidate. *Interrupted between steps* — re-checked the
  backup restore artifact/snapshot relink, the restore lock, and the module-update journal; no new
  candidate. *Old work resumes* — re-checked webhook ordering and the backup create/restore leases;
  no new candidate. *Authority or data withdrawn* — re-checked org role changes, account deletion,
  email-address changes, and provider mutations; no new candidate. *Dependency slow or unavailable*
  — not traced in depth this pass; the `single-sync-worker-vendor-calls` watchlist remains.
  *Versions or environments differ* — re-checked Redis client dependency, PostgreSQL tooling,
  generated action pins, and the module split/vintage path; no new candidate.
- **Variant, sibling, and chain passes:** prior fix patterns were re-read across their sibling
  modules (tenant filters, upload paths, webhook idempotency, admin permissions, CLI path handling);
  no unfixed sibling was found. The 23 carried watchlist items were re-evaluated. No pair of open
  findings composes into a worse outcome: the React shell and tenant-admin defects are independent
  availability/operability gaps, and the notifications trio shares one endpoint but neither amplifies
  the others. The coherence hand-offs `orgs-invitation-notification-failure` and
  `listings-publish-org-fallback` were already resolved before this pass; the pending
  `notifications-validation-status` candidate has no confirmed shipped API path. The architectural
  audit's Red flags section reports none at `1edc5293`.
- **What this silence does not cover:** real Railway/Firebase/Stripe/S3/Resend behavior, production
  environment values (`WEB_CONCURRENCY`, `ADMIN_EMAIL`, `REDIS_URL`, whether backups run), browser/UI
  behavior, Docker image scanning, dependency advisories beyond the carried exception, and the
  skipped subsystems. A clean category here is not evidence of a clean deployment.

## Machine-readable index

```yaml
schema: tech-audit/v6
audited: 1edc52934fa89f4b43e7b85325f4417cab7fc951
items:
  - {id: react-shell-route-capturing-group, status: open, severity: S2, category: I,
     title: "The managed profile/settings shell route passes a captured segment to a request-only view",
     effort: Trivial, confidence: High, reality: generated-project,
     anchors: [quickscale_core/src/quickscale_core/runtime/urls.py],
     fix_files: [quickscale_core/tests/test_runtime_urls.py],
     depends_on: [], chain: [], first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: notifications-admin-recipient-count, status: open, severity: S3, category: VI,
     title: "The notification message change view raises FieldError for its computed recipient_count",
     effort: Trivial, confidence: High, reality: generated-project,
     anchors: [quickscale_core/src/quickscale_core/runtime/admin.py,
               quickscale_modules/notifications/src/quickscale_modules_notifications/admin.py],
     depends_on: [], chain: [], first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: notifications-webhook-unmatched-event, status: open, severity: S3, category: VI,
     title: "A correctly signed unmatched or non-email Resend event returns 400 and is retried",
     effort: Small, confidence: High, reality: generated-project,
     anchors: [quickscale_modules/notifications/src/quickscale_modules_notifications/_webhooks.py,
               quickscale_modules/notifications/src/quickscale_modules_notifications/services.py,
               quickscale_modules/notifications/src/quickscale_modules_notifications/views.py],
     depends_on: [], chain: [], first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: generated-email-fallback-domain, status: fixed, severity: S3, category: VI,
     title: "Generated projects invent an undelegated <project>.com address for error mail",
     effort: Small, confidence: High, reality: generated-project,
     anchors: [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2],
     depends_on: [], chain: [], first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: tenant-admin-default-org, status: open, severity: S3, category: VI,
     title: "A fresh superuser tenant admin shows a silent empty changelist when no org is selected",
     effort: Small, confidence: High, reality: generated-project,
     anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/admin.py],
     depends_on: [], chain: [], first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: generated-project-automation-local-only, status: open, severity: S3, category: VII,
     title: "The generated-project automation gate is local-only and did not run before the 0.89.0 tag",
     effort: Small, confidence: High, reality: maintainer-toolchain,
     anchors: [scripts/gate_registry.json],
     depends_on: [], chain: [], first_seen: 2026-10-24, last_verified: 2026-11-02}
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
  - {id: postcss-selector-parser-build-time-advisory, status: resolved}
```

## Summary table

Rows record audit-time severity; current status is in the machine-readable index above.

| ID | Sev | Cat | Title | Effort | Conf | Since |
|---|---|---|---|---|---|---|
| `react-shell-route-capturing-group` | S2 | I | Profile/settings shell route passes a captured segment to a request-only view | Trivial | High | new (quick win) |
| `notifications-admin-recipient-count` | S3 | VI | Notification message change view raises FieldError for computed `recipient_count` | Trivial | High | new (quick win) |
| `notifications-webhook-unmatched-event` | S3 | VI | Signed unmatched/non-email Resend events return 400 and are retried | Small | High | new |
| `generated-email-fallback-domain` | S3 | VI | Generated projects invent an undelegated `<project>.com` error-mail address | Small | High | new |
| `tenant-admin-default-org` | S3 | VI | Fresh superuser tenant admin shows a silent empty changelist | Small | High | new |
| `generated-project-automation-local-only` | S3 | VII | Generated-project automation gate is local-only; the 0.89.0 tag failed on generated artifacts | Small | High | promoted |

## Findings

Findings marked `status: fixed` in the machine-readable index keep the audit-time evidence below;
their `Fix:` text records what the fix required, not outstanding work.

### S2

#### Finding 1: The managed profile/settings shell route passes a captured segment to a request-only view

- **ID:** `react-shell-route-capturing-group`
- **Severity:** S2 · **High × Common** (a project-owned request-only `react_shell_view` is a
  supported shape; `bap-web` runs it in production) · deployment reality: generated project
  · oracle: `compose_managed_urlpatterns`' own contract that the project owns
  `react_shell_view`; no unverified assumption.
- **Category:** I (correctness), secondary X (generated runtime contract).
- **Confidence:** High — reproduced with a scratch Django resolver and read through the generated
  `views.py.j2`/`urls_modules.py.j2` path.
- **Location:** `quickscale_core/src/quickscale_core/runtime/urls.py:85`;
  `quickscale_core/src/quickscale_core/generator/templates/project_name/views.py.j2:16`;
  `quickscale_core/src/quickscale_core/generator/templates/project_name/urls_modules.py.j2:9`;
  `quickscale_core/src/quickscale_core/module_wiring.py:494-510`.
- **Defect:** The managed shell route is
  `re_path(r"^(profile|settings)/?$", react_shell_view)`. The capturing group makes Django pass the
  matched segment as an extra positional argument. The generated default is
  `TemplateView.as_view()`, which tolerates extra arguments, but a project that owns a normal
  request-only function view (the documented, supported shape used by `bap-web`) receives two
  arguments and raises `TypeError`; `/settings/` and `/profile/` return 500.
- **Failure scenario:** A generated project with
  `def react_shell_view(request): return render(request, "index.html")` (or any request-only
  view) gets `GET /settings/`; Django calls `react_shell_view(request, "settings")`; the view raises
  `TypeError: react_shell_view() takes 1 positional argument but 2 were given`; the request 500s.
  `/forms/example/` is unaffected because its route uses `[^/]+` with no capture.
- **Evidence:** `re_path(r"^(profile|settings)/?$", react_shell_view)` at `runtime/urls.py:85`;
  every other shell route uses `(?!...)`/`[^/]+` without a capture group. Scratch resolver:
  `/settings/: TypeError: react_shell_view() takes 1 positional argument but 2 were given`;
  `/profile/: TypeError: ...`; `/forms/example/: 200`.
- **Refutation:** Searched every shell route and the manifest `spa_routes`; only this route
  captures. The generated `TemplateView.as_view()` masks the defect, and no test resolves
  `/settings`/`/profile` against a request-only view. `bap-web`'s post-cutover report confirms the
  500 in production. The fix is a one-character-class change; no caller depends on the positional
  argument.
- **Fix:** Use a non-capturing group: `r"^(?:profile|settings)/?$"`. Audit the other shell
  `re_path` routes (core and manifest `spa_routes` emitted by `module_wiring.py`); add a test that
  resolves both paths against a request-only function view. **Effort:** Trivial.
- **Fix files:** `quickscale_core/src/quickscale_core/runtime/urls.py`;
  `quickscale_core/tests/test_runtime_urls.py`.
- **Depends on:** none.
- **Verification:** A test composes the managed URLconf with `def view(request)` and asserts
  `resolve("/settings/").func(request, *args, **kwargs)` returns 200; the same for `/profile/`.
- **Fix risk:** Low — no URL path changes; projects whose shell view accepted `*args` continue to
  work.
- **Detection signal:** 500 with `TypeError: react_shell_view() takes 1 positional argument but 2
  were given` on `/settings` or `/profile`; the traceback names `react_shell_view`.
- **Deliberate?** No comment or suppression; the capturing group is incidental to the route table.
  Long-standing since the managed URLconf; the production symptom appeared at the 0.89.0 cutover.

### S3

- `notifications-admin-recipient-count` · **S3 (Moderate × Common)** ·
  `quickscale_core/src/quickscale_core/runtime/admin.py:47-54`;
  `quickscale_modules/notifications/src/quickscale_modules_notifications/admin.py:161-235` ·
  `NotificationMessageAdmin` lists `recipient_count` in its `readonly_fields` and fieldsets, but
  `ReadOnlyAdminMixin.get_readonly_fields` ignores declared `readonly_fields` and returns model
  fields plus `_extra_readonly_fields` (empty here). Django builds a form field for
  `recipient_count`, raises `FieldError: Unknown field(s) (recipient_count)`, and the change view
  500s for every staff operator. Fix: add `recipient_count` to `_extra_readonly_fields`, or make the
  mixin include declared `readonly_fields`, and test every admin change view. Effort Trivial.
  Confidence High. `depends_on: none`.
- `notifications-webhook-unmatched-event` · **S3 (Moderate × Common)** ·
  `quickscale_modules/notifications/src/quickscale_modules_notifications/_webhooks.py:206-223`;
  `services.py:287-315`; `views.py:28-36` · A correctly signed Resend event that does not match a
  `NotificationDelivery` (Resend posts events for every email on the account, including Django error
  mail, and for non-email event types) raises `NotificationWebhookError`; the view answers 400
  `webhook_payload_invalid`, and Resend retries and can eventually disable the endpoint, losing all
  delivery-status tracking. Fix: after signature verification, acknowledge unmatched or non-`email.*`
  events with 200 `{"status": "ignored"}`; keep 400 for signature and malformed-payload errors; add
  tests. Effort Small. Confidence High. `depends_on: none`.
- `generated-email-fallback-domain` · **S3 (Moderate × Common)** ·
  `quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2:212-221,356-359`
  · Generated projects without `DEFAULT_FROM_EMAIL`/`SERVER_EMAIL`/`ADMIN_EMAIL` invent
  `noreply@<project>.com`, `server@<project>.com`, and `admin@<project>.com`; the domain need not
  exist, and the production logging config sends `django.request` errors to `ADMINS`, so error mail
  bounces silently (the `bap-web` cutover saw `admin@bap-web.com` with no DNS). Fix: derive the
  fallbacks from the notifications sender when that module is present, otherwise require
  `ADMIN_EMAIL` or leave `ADMINS` empty instead of inventing a domain; add a rendered-settings test.
  Effort Small. Confidence High. `depends_on: none`.
- `tenant-admin-default-org` · **S3 (Moderate × Common)** ·
  `quickscale_modules/orgs/src/quickscale_modules_orgs/admin.py:210-259,313-329,370-374` · A fresh
  superuser admin session with no VIEW-AS, no `organization__id__exact` filter, and no session org
  resolves `None`; `TenantModelAdmin.get_queryset` returns `.none()` and the changelist renders
  empty with HTTP 200 and no notice. Production Forms/Submissions appeared empty although the
  submission existed. Fix: when a platform operator has no resolved org and exactly one non-personal
  organization (or the System organization) exists, default to it and show an "organization not
  selected" notice; keep non-operators fail-closed; tests cover both. Effort Small. Confidence High.
  `depends_on: none`.
- `generated-project-automation-local-only` · **S3 (Moderate × Common)** ·
  `scripts/gate_registry.json:570-596` (`"ci_job": null`; required contexts `local-serial`,
  `local-parallel`); `.github/workflows/*.yml`; `docs/technical/roadmap.md:157-160` · The gate that
  executes a freshly generated project's rendered CI test/migrate/healthcheck is not bound to a
  hosted CI or release job. The 0.89.0 tag's E2E/publish run failed on generated artifacts
  (tenant-isolation suite broke `manage.py test`, stale action-pin assertions) that the local gate
  did not exercise before the tag. Fix: bind the gate to a hosted CI job and the release preflight,
  keeping the local make target. Effort Small. Confidence High. `depends_on: none` (promoted from
  watchlist because its trigger fired).

## Safeguard matrix

Compact; each cell names the layer that supplies the safeguard, the finding ID for a gap, or
`unknown`/`n/a` with the reason.

| Population | Authentication | Authorization / scope | Input & limits | Durability / atomicity | Notes |
|---|---|---|---|---|---|
| Generated boot (`start.sh`, `predeploy.sh`, Dockerfile) | n/a | non-root image, `SECRET_KEY` guard, runtime-role split | readiness `/ready/` gates DB + migrations; `/healthcheck/` liveness | pre-deploy migrations once; boot provisions the runtime role | verified; Compose is dev only |
| Generated HTTP (base/production settings) | Django session | `ALLOWED_HOSTS`, CSRF, secure cookies, HSTS, conditional proxy trust | no request-size tuning | n/a | verified |
| Generated runtime URLconf | n/a | shell routes + module includes; project-owned `react_shell_view` | no capture groups except the profile/settings route | n/a | `react-shell-route-capturing-group` |
| Module content APIs (CRM/blog/listings/forms/orgs) | session + allauth | org role + RLS + object filters | DRF serializers, throttles | transactions on writes | prior fixes re-verified |
| Public endpoints (forms submit, blog/listing public, social) | anonymous by design | System-org scope / published filter | forms 5/hour, blog/listing 5/hour | atomic submission | prior fixes re-verified |
| Webhooks (Stripe, Resend/Svix) | signature over raw body | event-type allowlist/permission | no throttle by declared rule 26 | event-id dedup + advisory/parent lock | `notifications-webhook-unmatched-event`; pre-signature read watchlist |
| Admin surfaces | staff + model perms | superuser policy for org data; request org selector | n/a | read-only snapshot admins | `notifications-admin-recipient-count`; `tenant-admin-default-org` |
| Management commands | operator | `--confirm`/env gate, scheduled-off | dry-run on prune/restore | command-owned transactions | prior fixes re-verified |
| CLI | local operator | confirmation + advisory lock | module-name/path validation | apply backup/rollback; update journal | prior fixes re-verified |
| Uploads (blog/listings/storage) | session + member | org-scoped rows; public media by design | size/format/dimension checks before decode | object storage | prior fixes re-verified |
| Tenant ORM/RLS | n/a | `TenantManager` + FORCE RLS | n/a | GUC per scope | prior fixes re-verified |
| Caches / throttles | n/a | per-user/anon scopes | DRF rates | shared cache required | Redis client declared; prior fix verified |
| Release pipeline | GitHub OIDC / tokens | least privilege, SHA pins | n/a | artifact promotion | `generated-project-automation-local-only` |
| Dependencies | n/a | lockfiles/pins | n/a | n/a | postcss advisory retired; fresh audit clean |
| Backups | n/a | operator/admin gate | checksum/format/migration identity/media capture | dump+sidecar; restore lease | prior fixes re-verified |

## Fix order and batching

**Batch A — quick wins, independent:** `react-shell-route-capturing-group` (one regex + test),
`notifications-admin-recipient-count` (one readonly field + test), `tenant-admin-default-org`
(admin default/notice + tests). These touch disjoint files and can run in parallel.

**Batch B — notifications contract:** `notifications-webhook-unmatched-event` (service/view
behavior + tests). Same module as the admin fix but a different file; coordinate the release note if
both land together.

**Batch C — release gate:** `generated-project-automation-local-only` (gate registry + hosted CI
binding). This is the only pipeline change and can land independently; adding it to the release
preflight lengthens the release run, so land it before the next tag, not during a release.

No ordering constraint beyond "land the automation gate before the next release tag." No two open
findings touch the same file.

## Per-subsystem verdicts

- **Generated runtime/URLconf:** one finding (`react-shell-route-capturing-group`); the other shell
  routes, orgs API exclusion, social pages, and manifest `spa_routes` use non-capturing patterns.
- **Notifications:** `notifications-admin-recipient-count` and
  `notifications-webhook-unmatched-event`; signature-over-raw-body, event-id dedup, forward-only
  delivery status, parent-message locking, and the settings admin page verified.
- **Generator/settings/email:** no open finding (the generated email fallback is fixed); production
  SECRET_KEY/DB/host/cookie/proxy/Redis/media guards verified; `predeploy.sh`/`start.sh` contract
  re-read.
- **Orgs/admin:** `tenant-admin-default-org`; RLS predicate, purge atomicity, last-owner guards,
  role-rank checks, reserved slugs, and the admin authority policy verified; the authority
  watchlist remains.
- **Release pipeline:** `generated-project-automation-local-only`; action SHA pins,
  least-privilege permissions, secret scanning, and the gate registry otherwise verified.
- **Billing:** no new open finding; the metadata-key, webhook-ordering, invoice-failure,
  credit-scope, debit-idempotency, checkout-reuse, zero-credit, and currency-gate fixes are present.
- **Backups/DR:** no new open finding; restore artifact/snapshot relink, single-transaction restore,
  prune keep-last, lock lifetime, media capture/restore, and checksums re-read.
- **Auth/CRM/storage/forms/blog/listings/social:** no new open finding; the prior tenant-boundary,
  upload, retention, option-validation, and email-change fixes are present.
- **CLI/core generator:** no new open finding; remove/apply path validation, update journaling,
  managed-region sync, and managed-file hashing re-read.
- **Theme/frontend:** sampled only (seam/hook tables, not TSX execution); no finding.

## Clean sweeps and rejected candidates

- **React shell:** verified the orgs, forms, home, and social routes use non-capturing patterns; the
  only capture is `(profile|settings)`. Refuted: "the generated `TemplateView.as_view()` shape is
  the only supported shell view" — the runtime contract and `bap-web` show a project-owned function
  view is supported.
- **Notifications:** signature is verified over the raw body before parsing; the event id is the
  replay key; the status rank is forward-only; sibling webhooks lock the parent message; the
  settings admin page works. The message change view is the only admin gap.
- **Webhook errors:** signature and malformed-payload errors correctly return 400; only the
  unmatched/non-email branch is wrong.
- **Email fallback:** the notifications adapter overrides the fallbacks when the module is
  configured; the defect is the no-ADMIN_EMAIL generated default, confirmed by the 0.89.0 cutover.
- **Tenant admin:** fail-closed authorization is deliberate and correct; the defect is the silent
  empty list, not the fail-closed scope. The `tenant-admin-org-selector` authority watchlist did
  not fire.
- **Prior fixes:** SA310–SA323 closures were re-read at their anchors (billing metadata key 33
  chars; provider-read ordering; CRM owner membership; UniqueKeyS3Storage; role-rank guard; forms
  `None` normalization; backup artifact relink/prune/single-transaction/lock; allauth email flow;
  CLI path validation/staging; `.dockerignore`; E2E pin assertion; PyPI `skip-existing`; upload
  header validation; bulk-delete `post_delete`; reserved `new`; admin change permission; owner-only
  modes; CSV streaming; option validation; retention null-IP/UA; notification parent lock). No
  regression found.
- **Scanner hits dismissed:** `ruff` passed on all changed source files; no committed credential was
  found in the delta, and the SA332 retirement records contain no secret values. No dependency hit
  was re-verified at audit time; the carried postcss exception was the only accepted advisory and
  is now retired by the React theme lock refresh.

## Structural smells

- **Generated-project contracts are adopted by flag, not by content** (arch
  `generated-contract-adoption-unverified`): every emitted change mints an adoption step, and
  apply/update/deploy can accept a bulk flag without verifying the file changed; the generated
  tenant-isolation lane can be skipped. This is the architectural audit's rank-1 root, not a §0
  finding here.
- **Media ownership is unmodeled** (arch `media-ownership-unmodeled`): upload keys carry no
  org/user segment and row/tenant deletion has no cleanup; the technical watchlist
  `media-storage-orphans` records the concrete orphan path.
- **CLI automation is TTY-bound** (arch `cli-headless-gap`): apply/update/remove prompt per
  command; the release pipeline still pipes a hand-synced keystroke sequence.
- **The generator's Jinja environment disables autoescape for every template, including HTML**
  (arch `generator-autoescape-off`): safe only while every rendered value is validated; no live
  injection sink found.
- **`TenantModelAdmin` has one documented operator authority but its empty-selection state is
  silent**; the default/notice fix is a ticket, while the authority divergence is consistent by
  design under the superuser-only policy.

## Tooling gaps

- **No test resolves `/settings` and `/profile` against a request-only function view.** Add the
  test from `react-shell-route-capturing-group`; it would have caught the S2 before the cutover.
- **No admin change-view test for computed fields.** Add a loop over every `ReadOnlyAdminMixin`
  admin that opens its change view; it would catch `recipient_count` and any future computed field.
- **No signed unmatched/non-email webhook test.** Add a signed `contact.created` event and a signed
  `email.*` event with an unknown `email_id`; assert 200 `ignored`, while bad signature and
  malformed payload stay 400.
- **Closed 2026-11-02: a generated-settings test forbids invented domains.** The production
  settings contract test renders the email-fallback block, asserts no `@<project>.com` address, and
  checks that a module-supplied sender or `ADMIN_EMAIL` drives `ADMINS`.
- **No fresh-database test for the fresh-superuser tenant admin.** Add the default/notice case and
  keep the non-operator fail-closed case.
- **The generated-project automation gate is not in the hosted release path**
  (`check-generated-project-automation`, `ci_job: null`); bind it before the next tag.
- **No dependency audit this pass.** The Python lockfile was refreshed in the review-tracked SA327
  work, but `pip-audit`/`pnpm audit` was not run. The postcss advisory is now retired by the React
  theme lock refresh (`pnpm audit` and `pnpm audit --prod` are clean on a fresh generated project).
- **No image-layer or IaC scanner runs in CI** (prior gap); the Docker image build remains a smoke
  test, not a vulnerability gate.

## Watchlist and accepted trade-offs

Every prior trigger was re-evaluated this pass. All are **not fired** unless stated. The chain pass
reads this list.

| ID | Concern | Trigger that would promote/revoke | This pass |
|---|---|---|---|
| `orgs-role-mixin-checks-request-org` | `OrgRoleMixin.dispatch` checks `resolve_request_org()` while `get_organization()` prefers the URL slug | a new path sets `request.org` on `/orgs/<slug>/` for a non-superuser | not fired: the only setters remain the middleware and `_api_views.py` |
| `backups-upload-restore-by-model-permission` | uploaded-dump restore needs `change_backuppolicy` + `QUICKSCALE_BACKUPS_ALLOW_RESTORE=true` | that permission granted to non-superuser staff while restore is enabled | not fired: no permission change |
| `single-sync-worker-vendor-calls` | one sync worker plus Stripe's default stalls all requests | `WEB_CONCURRENCY` > 1 in production or a vendor latency incident | not fired: `start.sh` still defaults to 1 |
| `social-config-error-served-200` | DRF payload views return 200 with `str(exc)` | a new raise of `SocialConfigurationError` | not fired: no new raise site |
| `account-deletion-hook-exception-text` | undeclared reconcile hooks flash `str(exc)` | a documented host extension point for that hook | not fired: module-extension.md still limits it |
| `deploy-existing-settings-module-never-corrected` | deploy keeps an existing `DJANGO_SETTINGS_MODULE` | an older Railway service fails to boot | not fired: `_deploy_service_config.py` still leaves it alone |
| `orgs-provider-id-check-blocks-migrate` | the conformance ERROR blocks `check`/`migrate` (deliberate) | a contract-vintage step that does not list it | not fired: deliberate |
| `crm-stage-seed-lost-on-commit-failure` | an `on_commit` seed failure leaves an org without stages | a report of an org without stages | not fired: unchanged |
| `development-workflow-intermittent-root-500` | one unreproduced 500 on `/` in E2E | a recurrence with a traceback | not fired: no new evidence |
| `core-e2e-poetry-cache-install-candidates` | Poetry "Unable to find installation candidates" | a recurrence with a fresh cache | not fired: the tag E2E passed after the local wheelhouse fix; no fresh recurrence |
| `orgs-contextvar-leak-on-db-error` | `org_scope` restores the DB GUC inside the atomic before restoring the ContextVar | a caller catches a DB error inside `org_scope` and continues | not fired: unchanged |
| `orgs-personal-membership-not-owner` | any membership in an `is_personal` org is treated as the user's personal org | an invitee in a personal org plus a switch back to solo mode | not fired: unchanged |
| `orgs-purge-unclassified-models` | the purge plan covers marker-derived tenant models; a plain `organization_id` project model survives | a project adds such a model and the CI isolation check is bypassed | not fired: unchanged |
| `tenant-admin-org-selector` | `TenantModelAdmin` trusts a POST/GET org UUID; superuser-only staff is a policy | a non-superuser staff account is created | not fired: no non-superuser staff; the default-org finding is a separate UX defect |
| `billing-webhook-payload-retention` | `WebhookEvent.payload` stores full Stripe customer/invoice PII; org purge declares `SKIP` | a customer erasure/retention policy covers webhook payloads | not fired: account anonymization now scrubs the address/name, but org purge still SKIPs; no retention job |
| `billing-provider-erasure` | no Stripe Customer/invoice deletion after account/org removal | a privacy policy or contract requires provider-side erasure | not fired: no policy change |
| `billing-refunds-disputes` | `charge.refunded`, `charge.dispute.created`, `invoice.voided` are ignored | the product adds refunds/disputes to the billing contract | not fired: explicit non-goal |
| `auth-email-verification-none` | the auth module ships `ACCOUNT_EMAIL_VERIFICATION="none"` with open registration | a capability is granted on an unverified email match | not fired: explicit default; invites need the token |
| `auth-account-deletion-no-reauth` | the account-delete POST needs only session + CSRF | a threat model requires elevation for irreversible self-service deletion | not fired: confirmation page is deliberate |
| `notifications-pre-signature-db-read` | `ingest_webhook_event` loads the settings snapshot before verifying the Svix signature | sustained unauthenticated traffic to the webhook endpoint | not fired: one cheap `exists()` per request; no throttle by rule 26 |
| `media-storage-orphans` | blog/listing media and avatars are deleted with the row only; no storage cleanup | an erasure/retention obligation covers media objects | not fired: arch has the structural `media-ownership-unmodeled` finding open |
| `backups-artifact-path-trust` | download/restore/purge treat a restored row's paths as authoritative | a crafted/restored DB row reaches the backup admin | not fired: trusted-match upload path remains the boundary |
| `social-cache-bulk-invalidation` | Django admin bulk delete does not invalidate the social public payload cache | a bulk delete is used on published social links | not fired: no documented bulk-delete workflow |
| `postcss-selector-parser-build-time-advisory` | **resolved** `GHSA-rj75-hqrm-r3gf` / `postcss-selector-parser@6.1.4`, dev-only build-time, owner Track 2 | a dependency/lockfile or exposure change; before expiry | retired 2026-11-02: the React theme lock resolves 6.1.5, and `pnpm audit` and `pnpm audit --prod` are clean on a fresh generated project |

The prior acceptance recorded the dependency as a dev-only build-time path in the React starter
(`tailwindcss` → `postcss-selector-parser@6.1.4`); both runtime images copy only
`static/frontend/assets` and `favicon.svg`, never `node_modules`. The lock now resolves 6.1.5 and
`pnpm audit --prod` remains clean, so the advisory is retired. A finding with no matching accepted
entry blocks release.

## Questions that would change severity

- **Does a generated project use a request-only `react_shell_view` function?** Yes for `bap-web`;
  the finding stays S2. If every supported project used the generated `TemplateView`, it would be S4.
- **Is `ADMIN_EMAIL` set in production for every generated project?** This no longer changes the
  fixed `generated-email-fallback-domain` finding: generated settings use a module-supplied sender
  or `ADMIN_EMAIL` and never invent a domain.
- **Is Resend subscribed to account-wide and non-email events in production?** Yes on `bap-web`; the
  unmatched-webhook finding stays S3. If the account subscribes only to module-sent `email.*`
  events, the reachability drops.
- **Does the team accept the fresh-superuser empty tenant changelist as intended fail-closed
  behavior?** A recorded acceptance would move `tenant-admin-default-org` to the accepted list; the
  roadmap currently records it as a fix.
- **Is the generated-project automation gate intentionally local because hosted runs need a
  provisioned PostgreSQL profile?** The E2E workflow already provisions one; a deliberate decision
  would narrow the finding to a release-preflight gap.

## Coherence hand-offs

- `tenant-admin-org-selector` — `TenantModelAdmin` resolves the org from a request value while
  content routes resolve it from the session; the coherence audit records this as consistent by
  design under the superuser-only operator policy. No new divergence; the default-org finding is a
  distinct UX defect.
- `notifications-pre-signature-db-read` — the public Svix/Resend webhook has no throttle while the
  public forms/blog/listings endpoints do; the coherence audit records the throttle difference as
  declared (rule 26). The pre-signature read remains a technical watchlist item, not a finding.
- No new sibling divergence passed §0 this pass.

## Reconciliation log

- 2026-11-02 — pass `1edc5293` (v90); prior audited SHA `82ff3e7d` (v89); delta `82ff3e7d..HEAD` is
  192 commits (153 non-merge). Prior full text is in git history.
- 2026-11-02 — **prior resolved, still resolved (fix anchors re-read):** all 37 findings recorded
  fixed in the prior deliverable, plus `backups-run-under-runtime-role`, `allow-bypassrls-serving-
  undetected`, `migrate-runs-per-replica`, `templates-local-media-production`,
  `templates-healthcheck-liveness`, and `media-sync-manifest-traversal`. The 43 IDs:
  `billing-subscription-checkout-metadata-key-too-long`, `crm-deal-owner-cross-tenant`,
  `media-s3-fixed-path-overwrite`, `orgs-admin-can-demote-owner`,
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
  `media-sync-manifest-traversal`.
- 2026-11-02 — `braces-build-time-advisory`: **withdrawn** (prior disposition; the advisory was
  withdrawn upstream).
- 2026-11-02 — **prior watchlist carried (trigger not fired):** `orgs-role-mixin-checks-request-org`,
  `backups-upload-restore-by-model-permission`, `single-sync-worker-vendor-calls`,
  `social-config-error-served-200`, `account-deletion-hook-exception-text`,
  `deploy-existing-settings-module-never-corrected`, `orgs-provider-id-check-blocks-migrate`,
  `crm-stage-seed-lost-on-commit-failure`, `development-workflow-intermittent-root-500`,
  `core-e2e-poetry-cache-install-candidates`, `orgs-contextvar-leak-on-db-error`,
  `orgs-personal-membership-not-owner`, `orgs-purge-unclassified-models`,
  `tenant-admin-org-selector`, `billing-webhook-payload-retention`, `billing-provider-erasure`,
  `billing-refunds-disputes`, `auth-email-verification-none`,
  `auth-account-deletion-no-reauth`, `notifications-pre-signature-db-read`,
  `media-storage-orphans`, `backups-artifact-path-trust`, `social-cache-bulk-invalidation`.
- 2026-11-02 — `generated-project-automation-local-only`: **promoted** (trigger fired: the 0.89.0
  tag E2E/publish run failed on generated artifacts — the tenant-isolation suite broke
  `manage.py test`, and the action-pin assertion was stale — while the gate's registry binding was
  `ci_job: null`).
- 2026-11-02 — `postcss-selector-parser-build-time-advisory`: accepted, carried at audit time
  (the lock still resolved 6.1.4; evidence not re-run; expires 2026-11-22), then **resolved** by
  the React theme lock refresh (6.1.5; `pnpm audit` and `pnpm audit --prod` clean on a fresh
  generated project).
- 2026-11-02 — **new open:** `react-shell-route-capturing-group`,
  `notifications-admin-recipient-count`, `notifications-webhook-unmatched-event`,
  `generated-email-fallback-domain`, `tenant-admin-default-org`.
- 2026-11-02 — reconciliation counts: prior still-open **0**; prior resolved **43**; prior withdrawn
  **1**; carried watchlist **23**; accepted **0**; regressed **0**; superseded **0**; new open **5**;
  promoted **1**; new watchlist **0**. Total open **6** (S2 1 · S3 5).
- 2026-11-02 — `generated-email-fallback-domain`: **fixed** (generated production settings no longer
  default `DEFAULT_FROM_EMAIL`, `SERVER_EMAIL`, or `ADMINS` to `noreply@`/`server@`/`admin@<project>.com`.
  The email block remembers the sender a module projects onto `DEFAULT_FROM_EMAIL` before installing
  Django's localhost fallbacks, so `ADMINS` follows a configured sender or an explicit `ADMIN_EMAIL`
  and stays empty when neither exists. A rendered-settings test forbids the invented domain, and the
  template change carries the `sa334-5-generated-email-fallback` adoption step).
