# QuickScale Development Roadmap

> **Related docs**: [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)

## Goal and finish line

0.89.0 is live and published; the tree is at 0.90.0. The 0.90.0 release lands the post-cutover
QuickScale fixes (SA334), a non-interactive CLI contract (SA335), content-verified deterministic
contract adoption (SA336), and a hosted generated-project automation gate (SA337). Owner-aware media
deletion (SA338, SA339) is optional for 0.90.0: its trigger is the first real upload or erasure. The
property portal stays [deferred](#deferred-property-portal).

The scheduling table owns track, dependencies, and release requirement. Ticket bodies own
context, scope, acceptance, and each slice's tier; [CHANGELOG.md](../../CHANGELOG.md) preserves
history.

**Sizing.** Every slice carries an Adaptive tier
(Adaptive `docs/guides/operator-guide.md` § Planning and implementation):
Tier 1 is one bounded low-risk concern within direct context fit; Tier 2-fast is a specified
change with known targets, acceptance, and checks; Tier 2-full is one whose callers, mechanism,
or environment still need discovery, or that carries an open strategic choice. No Tier 3 is queued.

**Execution model.** Each ticket is handed to an AI session from a cold context. The human approves
operator gates only: every push, tag push, Railway change, restore, deletion, and PyPI upload.
Sessions measure state instead of trusting this text.

## Schedule and parallel execution

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA334 | Land the post-cutover QuickScale fixes and their shared admin/webhook contracts | 2 | — | Required |
| SA335 | Make CLI automation non-interactive with one cancellation/exit-code contract | 3 | — | Required |
| SA336 | Verify generated-project contract adoption by content and make managed/marker upgrades deterministic | 3 | SA335, SA334 | Required |
| SA337 | Bind the generated-project automation gate to hosted CI and the release preflight | 3 | — | Required |
| SA338 | Give uploaded media an owner and a purge deletion path | 2 | SA336 | Optional |
| SA339 | Reconcile the media inventory with backup and restore | 3 | SA338 | Optional |
| SA277 | Define the upgrade path for newer projects as `website_migration` code plus a maintained prompt | 3 | — | Optional |

Track numbers map to worktrees: **1 = wt-track1**, **2 = wt-track2**, **3 = wt-track3**.

```text
Track 1: SA334.5 (email fallback) ─► SA337.b (release preflight, after SA337.a)
Track 2: SA334.1–4 ─► SA338 (after SA336)
Track 3: SA335 ∥ SA337.a ∥ SA277 (b) ─► SA336 (after SA335, SA334.1) ─► SA339 (after SA338)
     portal (deferred): SA153 ─► SA154
```

Arrows are queue order; table dependencies gate ticket completion. SA334's slices are independent. Module migration history is
frozen: a module schema change ships as a new migration, and SA153's tables live in the
project-owned extension as `0002+` migrations.

### Audit integration — tiering, tracks and batches

Each open 2026-11-02 audit finding maps to at least one slice below; the parent ticket carries the acceptance from the
audit. `Batch A` is the set with no audit prerequisite; a track's own queue can still serialize
within it. Later batches wait only for the named predecessor.

| Task (slice) | Audit finding(s) | Tier | Track | Depends on | Batch |
|---|---|---|---|---|---|
| SA334.1 React shell route | tech `react-shell-route-capturing-group` (S2) | 1 | 2 | — | A |
| SA334.2 notifications admin computed field and shared mixin | tech `notifications-admin-recipient-count`; coherence `readonly-admin-computed-fields` | 2-full | 2 | — | A |
| SA334.3 notifications unmatched webhook and rule 26 | tech `notifications-webhook-unmatched-event`; coherence `webhook-unmatched-event-policy` | 2-fast | 2 | — | A |
| SA334.4 tenant admin default organization | tech `tenant-admin-default-org` | 2-fast | 2 | — | A |
| SA334.5 generated email fallback | tech `generated-email-fallback-domain` | 1 | 1 | — | A |
| SA335 CLI non-interactive contract | arch `cli-headless-gap` (rank 2) | 2-fast | 3 | — | A |
| SA336.a step classification and gate | arch `generated-contract-adoption-unverified` (rank 1) | 2-full | 3 | SA335 | B |
| SA336.b deterministic apply/update and region drift | arch `generated-contract-adoption-unverified` | 2-full | 3 | SA336.a | B |
| SA336.c manual content/hash checks and tenant lane | arch `generated-contract-adoption-unverified` | 2-full | 3 | SA336.a | B |
| SA336.d acceptance probe | arch `generated-contract-adoption-unverified` | 2-fast | 3 | SA336.b, SA336.c, SA334.1 | C |
| SA337.a hosted CI binding | tech `generated-project-automation-local-only` | 2-fast | 3 | — | A |
| SA337.b release preflight | tech `generated-project-automation-local-only` | 2-fast | 1 | SA337.a | B |
| SA338.a owner-aware media keys and migration | arch `media-ownership-unmodeled` (rank 3) | 2-full | 2 | SA336 | D |
| SA338.b purge `DELETE_FILE` obligation | arch `media-ownership-unmodeled` | 2-full | 2 | SA338.a | D |
| SA338.c media conformance test | arch `media-ownership-unmodeled` | 2-fast | 2 | SA338.a | D |
| SA339 inventory and DR reconciliation | arch `media-ownership-unmodeled` | 2-full | 3 | SA338 | E |
| SA277 (b) step-count confirmation | arch `generated-contract-adoption-unverified`; `migration_upgrade_path.md` count | 1 | 3 | — (re-count after SA336 if landed) | A |

SA334.1–SA334.4 and SA338.a–SA338.c run on Track 2 in a single worktree, so their independence is
about write ownership, not simultaneous worktrees. SA336.b and SA336.c have disjoint write
ownership after SA336.a and may run as parallel branches; SA336.d is the join. SA337.a and SA335 are
the two Track 3 starters; SA277 (b) can run beside them. SA338.a waits for SA336 so the media
migration ships as a deterministic adoption step, not another self-asserted one.

### Track states

| Track | Next ticket / slice | Can start | Can finish | Can merge |
|---|---|---|---|---|
| 1 | SA334.5 | yes | yes | yes |
| 2 | SA334.1 | yes | yes | yes |
| 3 | SA335 (beside it: SA337.a, SA277 (b)) | yes | yes | yes |

### Ownership and merge coordination

- Track 1: generated-project templates, the theme and managed hooks, release workflows, and
  the deferred portal. Audit handoffs: the generated email fallback (SA334.5) and the release
  preflight (SA337.b).
- Track 2: dependency manifests, locks and advisory disposition; module runtime code and tests in
  billing, CRM, orgs, auth, storage, forms, listings and notifications; media ownership keys and
  purge (SA338).
- Track 3: `website_migration/`, apply/update state and CLI commands, the contract-vintage gate,
  backups and `dr_engine`, module manifests/READMEs, repository gates, supported-version
  fixtures, versioned upgrade prompt, and upgrade decision/operator guidance. Audit work: the CLI
  contract (SA335), contract-adoption verification (SA336), the automation-gate registry/CI binding
  (SA337.a), and media inventory/DR reconciliation (SA339).
- One delivery candidate per track; serialize merges into `v90`.
- **Conflict surface:** this roadmap, CHANGELOG, the three audits, `project_contract.yml`,
  `decisions.md`, `module_conventions.md`, `migration_upgrade_path.md`, `.github/workflows/`, and
  `bap-web`'s dependency lock.
  Reconcile after each merge and run the consistency test.
- Docker-heavy work follows the [execution policy](validation_policy.md#candidate-review-and-integration).

### Resuming a track

Measure state; do not read it from this planner. Check the branch, divergence from `v90`, staged
and untracked changes, and any merge in progress. Preserve work before reconciling: commit an
explicit reviewed file list as a labeled WIP checkpoint; never `git add .`, auto-drop a stash, or
reset/checkout destructively. Merge `v90` into the worktree, resolve there, run the consistency
suite, and merge only the reviewed delivery through the serialized queue.

## Work

### Track 2

- [ ] **SA334 — Land the post-cutover QuickScale fixes and their shared admin/webhook contracts.**

  The slices are independent and file-disjoint; the email-fallback slice is a Track 1 handoff.

  **Slices:**
  - [ ] (1) React shell route (Tier 1, Track 2). Audit `react-shell-route-capturing-group` (S2).
    Use `r"^(?:profile|settings)/?$"`; audit every shell `re_path` in `runtime/urls.py` and the
    manifest `spa_routes` emitted by `module_wiring.py`; add a test that resolves `/settings/` and
    `/profile/` against a request-only function view. Acceptance: both 200; no shell route passes
    a positional argument. `bap-web` needs no project-side change. Context:
    [React shell route](#sa334-context--react-shell-route).
  - [ ] (2) Notifications admin and shared read-only contract (Tier 2-full, Track 2). Audits
    `notifications-admin-recipient-count` and coherence `readonly-admin-computed-fields`. Make
    `ReadOnlyAdminMixin.get_readonly_fields` return the union of model fields, declared/super
    `readonly_fields`, and `_extra_readonly_fields` (coherence proposal 17); audit all 8
    subscribers and add a change-view conformance test. Acceptance: the message change view is
    200 and shows `recipient_count` read-only; every subscriber's change view still passes; the
    rule is recorded in `module_conventions.md`. Context:
    [notifications](#sa334-context--notifications).
  - [ ] (3) Notifications unmatched webhook and rule 26 (Tier 2-fast, Track 2). Audits
    `notifications-webhook-unmatched-event` and coherence `webhook-unmatched-event-policy`. After
    signature verification, acknowledge an unmatched or non-`email.*` event with
    200 `{"status":"ignored"}`; keep 400 for bad signatures and malformed payloads; add signed
    `contact.created` and unknown-`email_id` tests; record the ignored-event clause as rule 26's
    extension (coherence proposal 16). The pre-signature read stays on the audit watchlist.
    Acceptance: both signed cases return 200 ignored with no delivery side effect; a bad signature
    and a malformed payload stay 400. Context: [notifications](#sa334-context--notifications).
  - [ ] (4) Tenant admin default organization (Tier 2-fast, Track 2). Audit
    `tenant-admin-default-org`. When a platform operator has no resolved organization and exactly
    one non-personal organization exists, or the System organization exists, default to it and
    show an "organization not selected" notice; non-operators still fail closed. The
    `tenant-admin-authority` watchlist remains; no non-superuser staff account is introduced.
    Acceptance: a fresh superuser session lists System forms and submissions under the restricted
    runtime role; tests cover both. Context:
    [tenant admin](#sa334-context--tenant-admin-default-organization).
  - [ ] (5) Generated email fallback (Tier 1, Track 1). Audit `generated-email-fallback-domain`.
    Derive the fallbacks from the notifications sender when the module is present; otherwise
    require `ADMIN_EMAIL` or leave `ADMINS` empty instead of inventing `<project>.com`; add a
    rendered-settings test that forbids the invented domain. Acceptance: a generated project
    contains no `{{ project_name }}.com` address. Context:
    [notifications](#sa334-context--notifications).

  `bap-web` then drops its local notifications hot-patch (`b3d45589`) by updating QuickScale.

- [ ] **SA338 — Give uploaded media an owner and a purge deletion path.**

  Architecture audit rank 3, `media-ownership-unmodeled` (M, two-way). Today `build_upload_path`
  carries no organization/user segment; blog and listings media keys are unowned; row and tenant
  deletion have no file cleanup; the org purge deletes rows only; the backup then captures the
  orphans. This is deletion, not the accepted local-media durability exception
  (`production-local-media-flag`), which stays in force until the first real upload.

  **Slices:**
  - [ ] (a) Owner-aware keys and backfill (Tier 2-full, Track 2). Extend `build_upload_path` and
    `UniqueKeyS3Storage` to carry an organization/user segment; route `BlogMediaAsset.file`,
    `Post.featured_image`, `AuthorProfile.avatar`, `Listing.featured_image` and Markdownx uploads
    through it; ship a new module migration (history is frozen). No key backfill: no real uploads
    exist, and SA339's inventory reports old keys. Acceptance: every new object key carries the
    owner segment; old keys remain readable.
  - [ ] (b) Purge obligation (Tier 2-full, Track 2; after (a)). Add a `DELETE_FILE` removal action
    and declare it for the org-owned media fields (blog, listings); the org purge deletes the
    objects; the avatar's account-deletion path stays. Acceptance: an org purge leaves no object
    under its prefix; a purge test asserts the object is gone.
  - [ ] (c) Media conformance test (Tier 2-fast, Track 2; after (a)). Assert every `FileField`
    uses the owner-aware path and every tenant model with media declares a purge obligation; a
    control fails on an unowned field. Acceptance: the test fails on the current shape and passes
    after (a) and (b).

  The remaining `tenant-removal-coverage` stores stay watchlisted in the audits.

### Track 3

- [ ] **SA277 — Define the upgrade path for newer projects as `website_migration` code plus a maintained prompt.**

  One upgrade path in two stages: `website_migration` does what it can mechanically; the
  prompt-driven port handles what it reports it could not. Decisions record the path, boundary rule
  and revocation triggers.

  **Slices:**
  - [ ] (b) Confirm those against the cutover evidence and update `migration_upgrade_path.md`'s
    count: the 2026-11-02 audit counts **68 declared steps and 131 sub-steps**, and the file still
    records 58/61. Record the trend; if SA336 has landed, re-count under the new classes; validate
    links and smoke instructions (Tier 1, Track 3).

- [ ] **SA335 — Make CLI automation non-interactive with one cancellation/exit-code contract.**

  Architecture audit rank 2, `cli-headless-gap` (S, now). `apply`, `update`, `remove` and the
  `plan` wizard prompt per command; `.github/workflows/e2e.yml` pipes a hand-synced keystroke
  sequence; cancellation and exit codes differ. Add one shared `--yes`/`--non-interactive` Click
  option and one confirmation helper; prompts use declared defaults; adopt one cancellation/error
  taxonomy with stable exit codes; replace the E2E `printf` sequences with the flag.

  **Acceptance:** the E2E runs `quickscale apply --yes` with no keystrokes; a CLI test runs
  `apply --yes` and `update --yes` with stdin closed and asserts no prompt plus a stable exit code;
  a new prompt cannot change automation. **Tier 2-fast, Track 3.**

- [ ] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

  Architecture audit rank 1, `generated-contract-adoption-unverified` (M, two-way). The contract
  ledger is ID-membership only: every emitted change mints a step (68 today), apply/update/deploy
  accept `--confirm-contract-adoption` without checking the user-owned file, and a project can
  record `sa318`/`sa320c` with no tenant-isolation lane. The audit recommends option 1 (classify
  emitted files by ownership) with option 2's classification (only runtime-affecting files mint
  steps).

  **Slices:**
  - [ ] (a) Classify steps and extend the gate (Tier 2-full, Track 3; after SA335). Add a step
    class to `project_contract.yml` — managed (apply/update writes), region (marker-paired sync),
    manual (user-owned with a content/hash check) — derived from the emission mapping in
    `check_project_contract_vintage.py`; test/docs/CI-pin-only steps become informational; the
    gate fails a new manual step with no content/hash check. Acceptance: a missing step still
    fails; a manual step with no check fails; a lock-only step is informational.
  - [ ] (b) Deterministic apply/update and region drift (Tier 2-full, Track 3; after (a)).
    `apply`/`update` write the managed and region classes; `sync_project_block_regions` applies
    existing marker pairs and reports missing markers; add region drift to `quickscale status`
    and the managed-file hash surface. Acceptance: a generated-project test adopts the new
    contract with no hand edit for managed/region classes; status reports a missing marker pair.
  - [ ] (c) Manual content/hash checks and tenant lane (Tier 2-full, Track 3; after (a), parallel
    with (b)). Every manual step carries a verifiable content/hash check; `record_contract_adoption`
    refuses an unchanged target; `sa318`/`sa320c` cannot be recorded without the tenant-isolation
    job; `--confirm-contract-adoption` no longer bulk-adopts unchecked steps. Acceptance: an
    adopted `sa318` without the lane is rejected; an unchanged manual target fails the contract.
  - [ ] (d) Acceptance probe (Tier 2-fast, Track 3; after (b), (c) and SA334.1). Use the SA334
    shell-route change as the one-line runtime probe: it reaches an existing project through
    apply/update with no hand edit, or the manual step fails when the file is unchanged. A live
    two-version update remains an isolated experiment.

- [ ] **SA337 — Bind the generated-project automation gate to hosted CI and the release preflight.**

  Technical audit `generated-project-automation-local-only` (S3, promoted). The gate that runs a
  freshly generated project's rendered CI test, migrate and healthcheck has `ci_job: null`; the
  0.89.0 tag failed on generated artifacts the local gate did not exercise. Bind it to a hosted CI
  job and the release preflight, keeping the local make target.

  **Slices:**
  - [ ] (a) Hosted CI binding (Tier 2-fast, Track 3). Set `ci_job` in `scripts/gate_registry.json`
    and add the job to hosted CI using the provisioned PostgreSQL profile; keep `local-serial` and
    `local-parallel`. Acceptance: a hosted run executes the gate on a generated project
    (test/migrate/healthcheck).
  - [ ] (b) Release preflight (Tier 2-fast, Track 1; after (a)). Add the gate to the release
    preflight before a tag. Acceptance: the preflight fails when the gate fails; the local target
    remains.

  Land before the next tag.

- [ ] **SA339 — Reconcile the media inventory with backup and restore.**

  Architecture audit rank 3, second half. The version 2 snapshot walks every file under
  `MEDIA_ROOT` and the restore re-materializes the captured set, so a purge can be undone by a
  restore. Add an inventory reconciliation over local/S3 keys with no database row; report or
  remove orphans per policy; integrate with the purge and `dr_engine` capture/restore so a restore
  either excludes deleted media or re-applies the deletion.

  **Acceptance:** an inventory shows no orphan for a purged org; a backup/restore plus purge
  re-deletes; no deleted media is resurrected. Source-checkable; a live S3 drill is an isolated
  experiment. **Tier 2-full, Track 3.**

## Deferred constraints and references

The [architecture audit](../others/arch-audit.md), [technical audit](../others/tech-audit.md) and
[coherence audit](../others/coherence-audit.md) own deferred findings, watch notes, and their growth
triggers; items stay there until a trigger fires. The three `SA334 context` sections are
not deferred work. Standing scope rules, presence contracts, and resource safeguards live
in [decisions](decisions.md) and
[validation policy](validation_policy.md#candidate-review-and-integration).

### Deferred — bap-web post-cutover follow-ups

Project-owned follow-ups; they are not QuickScale tickets.

- Omit the static `/properties/` sitemap entry while public listings are disabled; it currently
  serves a not-found page with HTTP 200.
- Delete the 12 demo listings from the production database (operator-gated).

<a id="sa334-context--tenant-admin-default-organization"></a>

### SA334 context — tenant admin default organization (QuickScale, orgs module)

Production `/admin/` shows empty Forms and Form submissions changelists although the submission
exists (`__system__`). Not a data defect: `TenantModelAdmin`
(`quickscale_modules_orgs/admin.py`) resolves the organization from VIEW-AS, then the
`organization__id__exact` filter, then the session, and otherwise fails closed (empty list,
HTTP 200). Workaround: choose **System** in the changelist's "organization" filter, or use VIEW-AS.

<a id="sa334-context--notifications"></a>

### SA334 context — notifications webhook, admin and generated email defaults (QuickScale)

Found on production `bap-web`; hot-patched in `bap-web`'s copy of the notifications module
(`b3d45589`), which the next module update overwrites. Three defects:

1. **Admin 500.** `/admin/quickscale_notifications/notificationmessage/<id>/change/` raises
   `FieldError: Unknown field(s) (recipient_count)`. `ReadOnlyAdminMixin.get_readonly_fields`
   (`quickscale_core/runtime/admin.py`) returns model fields plus `_extra_readonly_fields` and
   ignores `readonly_fields`, so the computed field is treated as an editable form field.
2. **Webhook rejects mail it did not send.** Resend posts events for every email on the
   account and any subscribed `contact.*` events. `_resolve_webhook_delivery` raises
   `NotificationWebhookError` (400 `webhook_payload_invalid`) when no `NotificationDelivery`
   matches, and non-email events fail field extraction, so Resend retries and can eventually disable
   the endpoint.
3. **Invented email domains in generated projects.**
   `generator/templates/project_name/settings/production.py.j2` falls back to
   `noreply@`/`server@`/`admin@{{ project_name }}.com`. On `bap-web` `ADMINS` went to
   `admin@bap-web.com` (no DNS), so production error mail bounced unseen.

<a id="sa334-context--react-shell-route"></a>

### SA334 context — React shell route passes a positional argument (QuickScale, core runtime)

Production `bap-web` `/settings` and `/profile` return 500
`TypeError: react_shell_view() takes 1 positional argument but 2 were given`.
`compose_managed_urlpatterns` (`quickscale_core/runtime/urls.py`) registers
`re_path(r"^(profile|settings)/?$", react_shell_view)`; the capturing group passes the matched
segment positionally. The generated `TemplateView.as_view()` shell tolerates it; a project-owned
function view `def react_shell_view(request)` crashes.

<a id="deferred-property-portal"></a>

### Deferred — property portal (Track 1)

Not scheduled; re-add to the scheduling table on top of the deployed `bap-web` when it resumes.

**SA153 — Deliver the first property portal using project-owned extensions.**

Target `buenosairesproperties.com` with one React public property surface over a project-owned
JSON read API under the [extension contract](module-extension.md), building on the React pages
and `/api/properties/` the port carried over. No public API in `listings`, no generic property
behavior in generated projects. Module-coupled data on new pages comes through the generated managed
hooks, and project-owned tenant views
run in the generated isolation lane.

**Acceptance:** the served documents (per-request head and crawler summary), the sitemap and
robots views, and the search → detail → inquiry journey with organization isolation pass on the
deployed site, and the extension/tenant declarations pass in `manage.py check`.

**Slices:**
- (j) Close search → detail → inquiry gaps; test organization isolation
  under the restricted role and the extension declarations, with module data accessed through
  the managed hooks (Tier 2-full).
- (f) After (j), deploy and re-prove that journey on the live site
  with operator approval and a tested deploy-revert path (Tier 2-full).

**SA154 — Property-portal capabilities to promote when a project needs them (after SA153).**

Tier 1 inventory review only: promote reusable property/React pages, translations, maps,
saved searches, profiles, syndication, media, paid placement, cross-links or full-text search
only for a concrete consumer, with bounded acceptance, dependencies and a track. Otherwise
drop the item. Tenant schema changes use incremental migrations on the frozen history.

**Unscheduled — React-theme browser coverage (Track 1, Tier 2-full per ordered slice).**
When activated: (A) wire `pnpm test:e2e` into generated CI and prove the existing smoke;
(B) add named journeys with passing browser checks; (C) add a depth-capped link crawler with
bounded traversal tests; (D) run the journeys on Docker within the E2E budget. Each consumes
its predecessor; no open-ended full-site crawl.

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
