# QuickScale Development Roadmap

> **Related docs**: [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)

## Goal and finish line

0.89.0 is live and published; the tree is at 0.90.0. The 0.90.0 release lands the post-cutover
QuickScale fixes (SA334), a non-interactive CLI contract (SA335), content-verified deterministic
contract adoption (SA336), and a hosted and publish-preflight generated-project automation gate
(SA337). The 2026-11-03 audits add two small required fixes: the region-drift hint (SA340) and the
orphaned naming draft (SA341). Owner-aware media deletion (SA338, SA339) is optional for 0.90.0: its
trigger is the first real upload or erasure. The property portal stays
[deferred](#deferred-property-portal).

The scheduling table owns each ticket's lead track, ticket-level dependencies, and release
requirement; the slice table below owns each slice's tier, track, and dependencies. Ticket bodies own
context, scope, and acceptance; [CHANGELOG.md](../../CHANGELOG.md) preserves
history.

**Sizing.** Every slice carries an Adaptive tier
(Adaptive `docs/guides/operator-guide.md` § Planning and implementation):
Tier 1 is one bounded low-risk concern within direct context fit; Tier 2-fast is a specified
change with known targets, acceptance, and checks; Tier 2-full is one whose callers, mechanism,
or environment still need discovery, or that carries an open strategic choice. No Tier 3 is queued:
SA336 (c) and SA339 were Tier 3 as written and are split below. A slice whose plan finds a named
high-risk failure stops and is re-split rather than proceeding under its tier.

**Execution model.** Each ticket is handed to an AI session from a cold context. The human approves
operator gates only: every push, tag push, Railway change, restore, deletion, and PyPI upload.
Sessions measure state instead of trusting this text.

## Schedule and parallel execution

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA336 | Verify generated-project contract adoption by content and make managed/marker upgrades deterministic | 3 | SA340 | Required |
| SA338 | Give uploaded media an owner and a purge deletion path | 2 | — | Optional |
| SA339 | Reconcile the media inventory with backup and restore | 3 | SA338 | Optional |
| SA340 | State the scope of `--confirm-contract-adoption` in the region-drift remediation | 1 | — | Required |
| SA341 | Link the naming-conventions draft from the docs index | 1 | — | Required |

Track numbers map to worktrees: **1 = wt-track1**, **2 = wt-track2**, **3 = wt-track3**.

```text
         Wave A (now)      Wave B              Wave C              Wave D
Track 1: SA340, SA341  ─►  SA336 (c3)      ─►  SA339 (a)
Track 2: SA338 (a)     ─►  SA338 (b)       ─►  SA339 (b)
Track 3: SA336 (c1)    ─►  SA336 (c2)      ─►  SA336 (c4)      ─►  SA336 (d) ─► SA339 (c)
     portal (deferred): SA153 ─► SA154
```

Arrows are queue order; table dependencies gate ticket completion. Each wave runs its tracks at the
same time. SA340 and SA341 are independent of each other. Module migration history is
frozen: a module schema change ships as a new migration, and SA153's tables live in the
project-owned extension as `0002+` migrations.

### Audit integration — tiering, tracks and batches

Each open 2026-11-03 audit finding maps to at least one slice below. A wave starts when its
predecessors in the Depends on column have merged; a track's queue can still serialize within it.

| Task (slice) | Audit finding(s) | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA340 region-drift remediation text | tech `region-drift-hint-bulk-adopts-manual-steps` (S2) | 1 | 1 | — | A |
| SA341 docs index link | coherence `planning-naming-doc-unindexed` | 1 | 1 | — | A |
| SA336 (c1) content-check verifier and tenant lane | arch `generated-contract-adoption-unverified` (rank 1); tech `contract-content-check-unread`; coherence gap 33 | 2-full | 3 | — | A |
| SA338 (a) owner-aware media keys and migration | arch `media-ownership-unmodeled` (rank 2) | 2-full | 2 | — | A |
| SA336 (c2) informational steps recorded from proof | arch `generated-contract-adoption-unverified` | 2-full | 3 | SA336 (c1) | B |
| SA336 (c3) content checks on the remaining manual steps | arch `generated-contract-adoption-unverified` | 2-full | 1 | SA336 (c1) | B |
| SA338 (b) purge deletes org media | arch `media-ownership-unmodeled`; tech `media-storage-orphans` | 2-full | 2 | SA338 (a) | B |
| SA336 (c4) end bulk adoption; non-bulk region refresh | arch `generated-contract-adoption-unverified`; tech structural smell "region refresh has no non-bulk path" | 2-full | 3 | SA336 (c2), SA336 (c3), SA340 | C |
| SA339 (a) read-only media inventory report | arch `media-ownership-unmodeled` | 2-full | 1 | SA338 (a) | C |
| SA339 (b) durable purge record outside the restored database | arch `media-ownership-unmodeled` | 2-full | 2 | SA338 (b) | C |
| SA336 (d) acceptance probe | arch `generated-contract-adoption-unverified` | 2-fast | 3 | SA336 (c4) | D |
| SA339 (c) restore re-applies recorded purges | arch `media-ownership-unmodeled` | 2-full | 3 | SA339 (a), SA339 (b), SA336 (d) | D |

SA340 ships first because the hint is wrong today; SA336 (c4) rewrites the same text when the flag's
meaning changes. SA336 (c2) and (c1) both edit `contract_vintage.py`, so they serialize on Track 3;
(c3) edits only the declaration and its tests, so it runs beside (c2). SA338 no longer waits for
SA336: it changes module code, not an emitted template or public runtime module, so the vintage gate
mints no step. If SA338 (a) turns out to need a step, that step waits for SA336 (c1). SA339 (c) waits
for SA336 (d) only because Track 3 is one worktree, not because of its code.

### Track states

| Track | Next ticket / slice | Can start | Can finish | Can merge |
|---|---|---|---|---|
| 1 | SA340, SA341 | yes | yes | yes |
| 2 | SA338 (a) | yes | yes | yes |
| 3 | SA336 (c1) | yes | yes | yes |

### Ownership and merge coordination

- Track 1: generated-project templates, the theme and managed hooks, release workflows, and
  the deferred portal. Audit work: the region-drift text (SA340), the docs link (SA341), the manual
  step checks (SA336 c3), and the read-only media inventory (SA339 a).
- Track 2: dependency manifests, locks and advisory disposition; module runtime code and tests in
  billing, CRM, orgs, auth, storage, forms, listings and notifications; media ownership keys and
  purge (SA338), and the durable purge record (SA339 b).
- Track 3: `website_migration/`, apply/update state and CLI commands, the contract-vintage gate,
  backups and `dr_engine`, module manifests/READMEs, repository gates, supported-version
  fixtures, versioned upgrade prompt, and upgrade decision/operator guidance. Audit work: the CLI
  contract (SA335), contract-adoption verification (SA336), and restore reconciliation (SA339 c).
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

### Track 1

- [ ] **SA340 — State the scope of `--confirm-contract-adoption` in the region-drift remediation.**

  Technical audit S2, `region-drift-hint-bulk-adopts-manual-steps`. `quickscale status` and the
  apply warning tell an operator with a missing marker pair to run
  `quickscale apply --confirm-contract-adoption`, without saying the flag records every pending step,
  including the manual steps they have not done. Message-only, in `_status_display.py`,
  `module_wiring_manager.py`, `apply_command.py` (concurrent-apply retry), and the flag's help text.
  The retry message preserves the operator's original command rather than adding the flag.

  **Acceptance:** with pending manual steps and a missing marker, the hint says the flag records every
  pending step and names `quickscale status` as the list of manual steps; the concurrent-apply retry
  repeats the original command. **Tier 1, Track 1.**

- [ ] **SA341 — Link the naming-conventions draft from the docs index.**

  Coherence audit `planning-naming-doc-unindexed`. `START_HERE.md` says every document is listed in
  `docs/index.md`; `docs/planning/naming-conventions.md` is not. Add the link beside
  `planning/beta-site-migration.md`.

  **Acceptance:** the link resolves from `docs/index.md`. **Tier 1, Track 1.**

### Track 2

- [x] **SA334 — Land the post-cutover QuickScale fixes and their shared admin/webhook contracts.**

- [ ] **SA338 — Give uploaded media an owner and a purge deletion path.**

  Architecture audit rank 2, `media-ownership-unmodeled` (M, two-way). Today `build_upload_path`
  carries no organization/user segment; blog and listings media keys are unowned; row and tenant
  deletion have no file cleanup; the org purge deletes rows only; the backup then captures the
  orphans. This is deletion, not the accepted local-media durability exception
  (`production-local-media-flag`), which stays in force until the first real upload.

  **Slices:**
  - [ ] (a) Owner-aware keys (Tier 2-full, Track 2). Extend `build_upload_path` and
    `UniqueKeyS3Storage` to carry an organization/user segment; route `BlogMediaAsset.file`,
    `Post.featured_image`, `AuthorProfile.avatar`, `Listing.featured_image` and Markdownx uploads
    through it; ship new module migrations (history is frozen). No key backfill: no real uploads
    exist, and SA339 (a) reports old keys. Acceptance: every new object key carries the owner
    segment; old keys remain readable; a conformance test fails on an unowned `FileField`.
  - [ ] (b) Purge obligation (Tier 2-full, Track 2; after (a)). Add a `DELETE_FILE` removal action
    and declare it for the org-owned media fields (blog, listings); object deletion runs after the
    purge commits, and a failure heals through the existing tombstone retry path; the avatar's
    account-deletion path stays. Acceptance: an org purge leaves no object under its prefix; a purge
    test asserts the object is gone; a failed object delete is retried; the conformance test fails
    on a tenant media model with no obligation.

  The remaining `tenant-removal-coverage` stores stay watchlisted in the audits.

### Track 3

- [x] **SA277 — Define the upgrade path for newer projects as `website_migration` code plus a maintained prompt.**

- [x] **SA335 — Make CLI automation non-interactive with one cancellation/exit-code contract.**

- [ ] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

  Architecture audit rank 1, `generated-contract-adoption-unverified` (M, two-way). The contract
  ledger is ID-membership only: every emitted change mints a step (72 today; 55 manual,
  15 informational, 2 managed, 0 region), apply/update/deploy accept `--confirm-contract-adoption`
  without checking the user-owned file, no code reads `content_check` and no step declares one, and a
  project can record `sa318`/`sa320c` with no tenant-isolation lane. The audit recommends verified
  per-step adoption (option 1) with option 2's informational auto-record.

  **Slices:**
  - [x] (a) Classify steps and extend the gate (Tier 2-full, Track 3).
  - [x] (b) Deterministic apply/update and region drift (Tier 2-full, Track 3; after (a)).

  Slice (c) as first written was Tier 3: its verifier, retrofit, and flag change are interdependent
  and change adoption for every existing project. It is split so each decision lands alone and the
  flag changes last.

  - [ ] (c1) Verifier and tenant lane (Tier 2-full, Track 3). Evaluate `content_check` before the
    state write in `record_contract_adoption` and `record_confirmed_adoption`. A check names one path
    today, but `sa318` spans the tests, Makefile, CI job, and production settings, so the schema must
    accept several targets. Declare checks for `sa318` and `sa320c`. `quickscale status` reports a
    recorded step whose check now fails, which also finds projects recorded through the old hint.
    Steps with no check keep today's behavior. Acceptance: an adopted `sa318` without the lane is
    rejected; a declared check that fails blocks its step, on the deploy path too.
  - [ ] (c2) Informational steps (Tier 2-full, Track 3; after (c1)). Record package-only steps from
    the installed `quickscale-core` lockstep pin, without the flag. Discovery is needed: some of the
    15 steps change project files (generated CI pins, tests), which the pin cannot prove, so each is
    kept, reclassified, or given a check. Acceptance: a package-only fix such as
    `sa334a-request-only-shell-routes` records without the flag; no project-file step records from
    the pin alone.
  - [ ] (c3) Manual step checks (Tier 2-full, Track 1; after (c1)). Declare a check on the remaining 53
    manual steps, editing `project_contract.yml` and its tests only. Checks use `contains` on text a
    later step does not supersede; a user-owned file rarely fits a `sha256`. Acceptance: every manual
    step declares a check; a freshly rendered project passes every check; a project at its pre-step
    content fails a sampled set.
  - [ ] (c4) End bulk adoption (Tier 2-full, Track 3; after (c2), (c3), SA340). The flag records only
    steps whose check passes, may proceed for one invocation, and no longer advances the ledger for
    the rest; it names each failing file. Give a no-delta `apply` a region refresh that does not use
    the flag, and rewrite the SA340 text to match. Acceptance: an unchanged manual target stays
    unrecorded after the flag; a missing or modified region refreshes with no flag; a project whose
    checks all pass records with no flag.
  - [ ] (d) Acceptance probe (Tier 2-fast, Track 3; after (c4)). Use the SA334 shell-route change as
    the one-line runtime probe: it reaches an existing project through apply/update with no hand
    edit, or the manual step fails when the file is unchanged. A live two-version update remains an
    isolated experiment.

- [x] **SA337 — Bind the generated-project automation gate to hosted CI and the release preflight.**

- [ ] **SA339 — Reconcile the media inventory with backup and restore.**

  Architecture audit rank 2, second half. The version 2 snapshot walks every file under
  `MEDIA_ROOT` and the restore re-materializes the captured set, so a purge can be undone by a
  restore. `OrganizationTombstone` lives in the database, so restoring a pre-purge backup also erases
  the record that the purge happened; the row and the media both return.

  Written as one ticket this was Tier 3: removing orphans and re-deleting during restore are plausible
  irreversible data loss. The split keeps generic orphan removal out of scope, reporting orphans only,
  and limits deletion to organizations with a recorded purge.

  **Slices:**
  - [ ] (a) Inventory report (Tier 2-full, Track 1; after SA338 (a)). A read-only report over local
    and S3 keys: keys with no database row, and pre-owner keys. It deletes nothing. Acceptance: it
    lists a planted orphan and an old key on both backends.
  - [ ] (b) Durable purge record (Tier 2-full, Track 2; after SA338 (b)). The purge writes a record
    that survives a database restore, outside the restored database; the plan settles where it lives
    and how `orgs` reaches it without naming `dr_engine` internals. Acceptance: the record survives a
    restore of a pre-purge dump; a failed write fails the purge closed.
  - [ ] (c) Restore re-applies purges (Tier 2-full, Track 3; after (a), (b), SA336 (d)). After a
    restore, re-run the purge for each recorded organization, rows and media, with the existing
    operator gate and dry run. Acceptance: backup, purge, then restore leaves no row or object for
    the purged org; an org with no record is untouched; the report shows no orphan for the purged
    org. A live S3 drill remains an isolated experiment.

## Deferred constraints and references

The [architecture audit](../others/arch-audit.md), [technical audit](../others/tech-audit.md) and
[coherence audit](../others/coherence-audit.md) own deferred findings, watch notes, and their growth
triggers; items stay there until a trigger fires. The remaining `SA334 context` sections are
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

Production `/admin/` showed empty Forms and Form submissions changelists although the submission
existed (`__system__`). Not a data defect: `TenantModelAdmin`
(`quickscale_modules_orgs/admin.py`) resolved the organization from VIEW-AS, then the
`organization__id__exact` filter, then the session, and otherwise failed closed (empty list,
HTTP 200). Resolved by slice (4): a platform operator with no resolved organization defaults to the
System organization (or the sole non-personal organization) and sees an "organization not selected"
notice; non-operators stay fail-closed.

<a id="sa334-context--notifications"></a>

### SA334 context — notifications webhook, admin and generated email defaults (QuickScale)

Found on production `bap-web`; hot-patched in `bap-web`'s copy of the notifications module
(`b3d45589`), which the next module update overwrites. Three defects:

1. **Admin 500.** `/admin/quickscale_notifications/notificationmessage/<id>/change/` raised
   `FieldError: Unknown field(s) (recipient_count)`. `ReadOnlyAdminMixin.get_readonly_fields`
   (`quickscale_core/runtime/admin.py`) returned model fields plus `_extra_readonly_fields` and
   ignored `readonly_fields`, so the computed field was treated as an editable form field. Resolved
   by slice (2): the mixin returns the union and the change view renders read-only.
2. **Webhook rejects mail it did not send.** Resend posts events for every email on the
   account and any subscribed `contact.*` events. `_resolve_webhook_delivery` raised
   `NotificationWebhookError` (400 `webhook_payload_invalid`) when no `NotificationDelivery`
   matched, and non-email events failed field extraction, so Resend retried and could eventually
   disable the endpoint. Resolved by slice (3): a verified untracked or non-`email.*` event is
   acknowledged with 200 `{"status":"ignored"}` and no local state.
3. **Invented email domains in generated projects.**
   `generator/templates/project_name/settings/production.py.j2` fell back to
   `noreply@`/`server@`/`admin@{{ project_name }}.com`. On `bap-web` `ADMINS` went to
   `admin@bap-web.com` (no DNS), so production error mail bounced unseen. Fixed in slice 5.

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
