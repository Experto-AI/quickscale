# QuickScale Development Roadmap

> **Related docs**: [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)

## Goal and finish line

0.89.0 is shipped to production. The re-cut 0.89.0 is proven on `bap-web` `develop` (SA191d), the
orgs pins are fixed (SA328), the cutover plan is approved (SA329), and production runs it
(SA330) at `SHIP_SHA` `86ba951b`; 0.89.0 is published to PyPI (SA331, 2026-11-01), and the old
database is retired (SA332). A live 0.88.0 install moves to 0.89.0 on a fresh database. The tree is
now at 0.90.0. The 0.90.0 release clears the open Dependabot advisories (SA333), lands the
post-cutover QuickScale fixes (SA334), and integrates the 2026-11-02 architecture, technical and
coherence audits: a non-interactive CLI contract (SA335), content-verified deterministic contract
adoption (SA336), and a hosted generated-project automation gate (SA337). The same pass schedules
owner-aware media deletion (SA338, with DR reconciliation in SA339); those two are optional for
0.90.0 because their trigger is the first real upload or erasure, and are scheduled so the next
media-bearing project does not hand-adopt another step. The property portal (SA153, SA154) can now
be re-scheduled (see
[Deferred — property portal](#deferred-property-portal)).

The scheduling table owns track, dependencies, and release requirement. Ticket bodies own
context, scope, acceptance, and each slice's tier; [CHANGELOG.md](../../CHANGELOG.md) preserves
history.

**Sizing.** Every slice carries an Adaptive tier
(Adaptive `docs/guides/operator-guide.md` § Planning and implementation):
Tier 1 is one bounded low-risk concern within direct context fit; Tier 2-fast is a specified
change with known targets, acceptance, and checks; Tier 2-full is one whose callers, mechanism,
or environment still need discovery, or that carries an open strategic choice. Audit work is
sliced to Tier 2, preferably Tier 2-full. Neither broad 2026-11-02 root
(`generated-contract-adoption-unverified`, `media-ownership-unmodeled`) forces Tier 3 — both are
two-way and incremental — but each is too broad for one dispatch, so both are split below into
Tier 2-full slices and **no new Tier 3 remains**. SA330 (production, done) and SA332 (retire) stay
the only Tier 3 slices with plan review: their risk is the irreversible operation itself. A
Tier 2-full slice plans in-agent and skips plan review.

## Schedule and parallel execution

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA333 | Clear the open Dependabot advisories in the generated React theme lock | 2 | — | Required |
| SA334 | Land the post-cutover QuickScale fixes and their shared admin/webhook contracts | 2 | SA333 | Required |
| SA335 | Make CLI automation non-interactive with one cancellation/exit-code contract | 3 | — | Required |
| SA336 | Verify generated-project contract adoption by content and make managed/marker upgrades deterministic | 3 | SA335 | Required |
| SA337 | Bind the generated-project automation gate to hosted CI and the release preflight | 3 | — | Required |
| SA338 | Give uploaded media an owner and a purge deletion path | 2 | SA336 | Optional |
| SA339 | Reconcile the media inventory with backup and restore | 3 | SA338 | Optional |
| SA277 | Define the upgrade path for newer projects as `website_migration` code plus a maintained prompt | 3 | — | Optional |

Track numbers map to worktrees: **1 = wt-track1**, **2 = wt-track2**, **3 = wt-track3**.

```text
Track 1: — (portal deferred); audit handoffs: SA334 (email fallback) ─► SA337 (release preflight)
Track 2: SA331 done ─► SA332 done ─► SA333 ─► SA334 (core slices) ─► SA338 (after SA336)
Track 3: SA277 (a) done ─► SA277 (b) ∥ SA335 (CLI) ─► SA336 (contract) ─► SA339 (after SA338)
         SA337 (hosted CI gate) is independent; its release-preflight slice follows it on Track 1
     portal (deferred): publication ─► SA153 ─► SA154
```

Arrows are queue order; table dependencies gate ticket completion. SA334's slices are independent,
but Track 2 runs SA333 first because both add a contract step and touch the release note. SA277 (a)
is complete; only (b) remains, unblocked by SA330 acceptance. SA330 shipped exactly `SHIP_SHA`
`86ba951b`, the tree
§ S3b proved on `develop` (including the SA328 pin refresh and the listings-off gate); a defect
found there follows the release re-entry loop (fix, re-cut, re-proof). Module migration history is
frozen: a module schema change ships as a new migration, and SA153's tables live in the
project-owned extension as `0002+` migrations.

### Audit integration — tiering, tracks and batches

The 2026-11-02 audits at `1edc5293` (v90) are a set of open findings, not a new parallel backlog.
Each finding maps to at least one slice below; the parent ticket carries the acceptance from the
audit. `Batch A` is the set with no audit prerequisite; a track's own queue can still serialize
within it. Later batches wait only for the named predecessor.

| Task (slice) | Audit finding(s) | Tier | Track | Depends on | Batch |
|---|---|---|---|---|---|
| SA333 theme lock refresh | tech accepted `postcss-selector-parser`; arch probe B | 2-fast (2-full if the `zod` 4 port reaches managed hooks) | 2 | — | A |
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
| 1 | SA334.5 (email fallback) → SA337.b (release preflight) | yes: both are file-disjoint handoffs | yes: after each parent slice | yes |
| 2 | SA333 → SA334 core slices | yes: SA332 closed | yes: SA338 is optional and gated on SA336 | yes |
| 3 | SA277 (b), SA335, SA337.a | yes: SA330 accepted; SA336 waits for SA335 | yes: SA339 waits for SA338 | yes |

### Ownership and merge coordination

- Track 1: generated-project templates, the theme and managed hooks, release workflows, and
  the deferred portal. Audit handoffs: the generated email fallback (SA334.5) and the release
  preflight (SA337.b).
- Track 2: `bap-web` cutover and 0.89.0 publication (SA328–SA332), with joint publication and deployment; dependency
  manifests, locks and advisory disposition; module runtime code and tests in billing, CRM, orgs,
  auth, storage, forms, listings and notifications; media ownership keys and purge (SA338).
- Track 3: `website_migration/`, apply/update state and CLI commands, the contract-vintage gate,
  backups and `dr_engine`, module manifests/READMEs, repository gates, supported-version
  fixtures, versioned upgrade prompt, and upgrade decision/operator guidance. Audit work: the CLI
  contract (SA335), contract-adoption verification (SA336), the automation-gate registry/CI binding
  (SA337.a), and media inventory/DR reconciliation (SA339).
- One delivery candidate per track; serialize merges into `v89`.
- **Conflict surface:** this roadmap, CHANGELOG, the three audits, `project_contract.yml`,
  `decisions.md`, `module_conventions.md`, `migration_upgrade_path.md`, `.github/workflows/`, and
  `bap-web`'s dependency lock.
  Reconcile after each merge and run the consistency test.
- Docker-heavy work follows the [execution policy](validation_policy.md#candidate-review-and-integration).

### Resuming a track

Measure state; do not read it from this planner. Check the branch, divergence from `v89`, staged
and untracked changes, and any merge in progress. Preserve work before reconciling: commit an
explicit reviewed file list as a labeled WIP checkpoint; never `git add .`, auto-drop a stash, or
reset/checkout destructively. Merge `v89` into the worktree, resolve there, run the consistency
suite, and merge only the reviewed delivery through the serialized queue.

## Work

### Track 1 — audit handoffs

Track 1 owns two slices inside larger tickets; it does not take a whole audit ticket. The generated
email fallback (SA334.5) is a one-template fix plus a rendered-settings test. The release preflight
(SA337.b) adds the hosted automation gate to the pre-tag path after the registry/CI binding lands on
Track 3. Both are file-disjoint from the Track 2 and Track 3 cores, so they can merge through the
serialized queue as soon as their sibling slices do.

### Track 2 — cutover

**Cutover context (SA328–SA332).** The old `bap-web` (`~/code/bap-web-old`) served production on
Railway project `bap-web` with no users and no production submissions until the 2026-10-31 switch.
The regenerated `bap-web` (`~/code/bap-web`) declares `auth`, `listings`, `forms`, `analytics`,
`notifications`, `orgs`, and `storage`, the `properties` app, and the six BAP forms. The cutover
ran **in place**: per environment, a new PostgreSQL 18 service restored from
`~/bap-cutover/new-2026-10-22.dump`, new variables, and a force-push over the unrelated history
(kept as `legacy-main`, `legacy-develop`, `v-legacy`); the old PostgreSQL 17 service stays as the
rollback until SA332 retirement, and DNS is never touched. `develop` runs `86ba951b` with public
listings off (rehearsed 2026-10-23; re-proved 2026-10-31). The procedure is
`bap-web/CUTOVER.md`; the switch record is `bap-web/docs/sa330-cutover.md`. `~/bap-cutover/` was
deleted on 2026-11-02 (SA332); secrets live in Railway and are never printed or committed. After Railway's 2026-10-21
incident every old variable is exposed: none is carried, and the old PostgreSQL 17 credentials
are retired after the cutover. A QuickScale defect follows the release re-entry loop; a project
defect is fixed in `bap-web`. `bap-web` keeps SA153 (h) (public property head, crawler summary,
sitemap, robots). **Operator decisions (2026-10-30, extended 2026-10-31):** production stores
media on local disk (`QUICKSCALE_ALLOW_LOCAL_MEDIA=1`, ephemeral across redeploys; revisit when
real uploads start); acceptance proves anonymous submissions only (public requests resolve the
System organization regardless of session state; use a private window); public listings stay off
(`PUBLIC_LISTINGS_ENABLED=False`, variable only; the static `/properties/` sitemap entry is an
accepted exception); F-004 is fixed before publication.

**Execution model.** Each ticket is handed to an AI session from a cold context; the human only
approves operator gates (every push, tag push, Railway change, restore, deletion, and PyPI
upload). No new ticket is Tier 3: the two broad audit roots are sliced into Tier 2-full tasks, so
none needs plan review. Each session starts by measuring state (branches, tags, `origin/develop`,
`origin/main`, Railway deployment) rather than trusting this text, and ends with a handoff
note in `bap-web/docs/` and an update to its ticket here.

- [x] **SA191d — Prove 0.89.0 on `bap-web` `develop` (re-proof).**

  `bap-web` adopted the re-cut splits and pushed `main` `34551d4f`
  to `develop` (operator gate); CI `41103839564` passed the test, frontend-lint and
  tenant-isolation jobs, and the develop acceptance passed. The 2026-10-30 advisory
  refresh required `89da9a17` (`zod` 4.6.7, dev `undici` and
  `postcss-selector-parser` patched); CI `41108598169` passed, the audits are clean
  (the hosted CI has no audit jobs), and the acceptance re-passed with no W007.
  `develop` runs `89da9a17` (Tier 2-full).

- [x] **SA328 — Fix the stale orgs-module action pins (F-004) before publication.**

- [x] **SA329 — Prepare and review the production cutover plan.**

  Operator-approved 2026-10-31 at `SHIP_SHA` `86ba951b`. Handoff:
  `bap-web/docs/sa329-cutover-plan.md`.

- [x] **SA330 — Cut over production to the regenerated `bap-web` in place.**

- [x] **SA331 — Publish 0.89.0 to PyPI.**

  After production acceptance, publish 0.89.0 per
  [publish_procedure.md](publish_procedure.md) Phases 6–7 from the sealed state production
  runs: confirm the `0.89.0` tag is at `HEAD` and matches the shipped wheel, finalize the
  CHANGELOG line, push the tag (operator gate; this triggers PyPI), verify the PyPI release
  and a clean install, then close out (merge `v89` to `main`). PyPI publication is
  irreversible (Tier 2-full).

  Progress (2026-11-01): the sealed state matches the shipped core and the recorded module
  identities. The shipped core wheel (`sha256 952c6460…`) contains 286 files byte-identical
  to `HEAD`; the 12 remote split branches equal their local branches and `0.89.0` seal tags,
  and `bap-web`'s recorded module commits match those tips. The project-local notifications
  hot-patch (`b3d45589`, recorded under *SA334 context — notifications webhook, admin and
  generated email defaults*) is not part of the seal and is excluded from this comparison. The
  CHANGELOG line already reads as a published release; the release note stays "Prepared"
  until the push. The local `0.89.0` tag is at `294ce230`, 11 commits behind `HEAD`; the
  intervening commits change only this roadmap and its consistency test, so the product tree
  matches. Remaining operator gates: finalize the release note, re-point the tag to `HEAD`,
  push it (triggers PyPI), verify the release and a clean install, then merge `v89` to
  `main`.

  Done (2026-11-01): the first tag push failed the tag E2E and publish runs; the fixes landed on
  `develop` first (generated tenant-isolation suite skips via `unittest.SkipTest`, E2E Node/pnpm
  and local core wheelhouse for the Docker job, two order/timing-dependent tests, and
  `quickscale manage --help` outside a project), then `main` and the re-pointed `0.89.0` tag at
  `e6e82153` ("v0.89.0: QuickScale 0.89.0"). CI, E2E and Publish to PyPI passed;
  `quickscale`, `quickscale-core` and `quickscale-cli` 0.89.0 are on PyPI, the GitHub release is
  published, and a clean `pip install quickscale==0.89.0` reports 0.89.0.

- [x] **SA332 — Retire the old production database and exposed credentials.**

  After SA330 acceptance and a separate operator gate, execute § S4 step 6:
  delete the develop Resend webhook and old PostgreSQL 17 service, retire exposed credentials,
  then rename the new service/volume after 48 hours; verify health and the retained dump/refs.
  **Tier 3: plan review required** — deleting the old database irreversibly removes live rollback.

  Progress (2026-10-31, operator-requested): production's old PostgreSQL 17 service `Postgres`
  (`39a653de`) and its volume `postgres-volume` (`734689eb`) are deleted, after confirming
  `bap-web` only points at `postgres-wzz.railway.internal` and that
  `~/bap-cutover/old-2026-10-31.dump` is readable (23 tables of data). `/ready/` stayed 200.

  Progress (2026-11-02): `develop` has no old database, and no saved old sensitive value is live
  on the `bap-web` service. The operator reports revoking the old Resend SMTP key last week, and
  decided to keep the develop Resend webhook and not rename the new services or volumes. At the
  operator's request `~/bap-cutover/` is deleted, so no old-database dump remains and rollback to
  the old data is no longer possible. Record: `bap-web/docs/sa332-retirement.md`. `~/code/bap-web-old` is deleted.

  Done (2026-11-02): production auto-deploy from `main` is back on, proved when push `2735f0ac`
  deployed to production by itself; `/ready/` returned 200 on production and `develop`. The
  operator reports resetting the `administrador` password on both environments.

### Track 2 — next release

- [ ] **SA333 — Clear the open Dependabot advisories in the generated React theme lock.**

  GitHub reports 8 open alerts (5 high, 3 moderate on 2026-11-01), all in
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/pnpm-lock.yaml`:
  `undici` 8.11.2 (GHSA-4w7w-5xrc-9h26, GHSA-2m5v-pch6-74hx, GHSA-qrxm-fqhp-jwvm,
  GHSA-xjj6-f33q-929c, GHSA-9fm3-97px-rjf6; patched 8.12.2), `zod` 3.25.76 (GHSA-mrhx-c7xc-m3w5;
  patched 4.6.6), `postcss-selector-parser` 6.1.4 (GHSA-rj75-hqrm-r3gf; patched 6.1.5) and
  `minimatch` 10.2.6 (GHSA-g3hv-75wg-m249; patched 11.0.1). `zod` is a runtime dependency
  (`package.json.j2` `^3.25.0`), so its fix is a major upgrade to 4.x and must port the theme's
  schemas; the others are transitive and move through lock refreshes or `pnpm.overrides`.
  `bap-web` already carries `zod` 4.6.7 and the patched `undici`/`postcss-selector-parser`
  (SA191d). Template changes need a `project_contract.yml` adoption step and the SA90 emission
  manifest refresh; SA336 classifies a lock-only step as informational so it does not grow the
  operator ledger.

  **Acceptance:** the Dependabot alert list for the repository is empty (or each remaining alert
  is dismissed with a recorded reason); `pnpm audit` and `pnpm audit --prod` on a freshly generated
  `showcase_react` project are clean; the theme's lint, type-check, vitest and E2E checks pass; the
  contract adoption step names the upgraded packages. The tech audit's accepted
  `postcss-selector-parser` exception expires 2026-11-22; this ticket is the recheck that replaces
  it. **Tier 2-fast, Track 2; Tier 2-full if the `zod` 4 port reaches generated module hooks.**

- [ ] **SA334 — Land the post-cutover QuickScale fixes and their shared admin/webhook contracts.**

  Deliver the four post-cutover defects plus the two cross-module contracts the 2026-11-02
  coherence audit tied to them. The slices are independent and file-disjoint; SA334's canonical
  track is 2, and the email-fallback slice is a Track 1 handoff.

  **Slices:**
  - [ ] (1) React shell route (Tier 1, Track 2). Audit `react-shell-route-capturing-group` (S2).
    Use `r"^(?:profile|settings)/?$"`; audit every shell `re_path` in `runtime/urls.py` and the
    manifest `spa_routes` emitted by `module_wiring.py`; add a test that resolves `/settings/` and
    `/profile/` against a request-only function view. Acceptance: both 200; no shell route passes
    a positional argument. This is the live S2; if the operator deems it blocking, it may take the
    release re-entry loop rather than wait for SA333. Context:
    [React shell route](#sa334-context--react-shell-route).
  - [ ] (2) Notifications admin and shared read-only contract (Tier 2-full, Track 2). Audits
    `notifications-admin-recipient-count` and coherence `readonly-admin-computed-fields`. Make
    `ReadOnlyAdminMixin.get_readonly_fields` return the union of model fields, declared/super
    `readonly_fields`, and `_extra_readonly_fields` (coherence proposal 17), or add
    `recipient_count` to `_extra_readonly_fields` if the shared change is deferred; audit all 8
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
    through it; ship a new module migration (history is frozen) and a one-time inventory/backfill
    mapping for existing keys. Acceptance: every new object key carries the owner segment; old
    keys remain readable until reconciled.
  - [ ] (b) Purge obligation (Tier 2-full, Track 2; after (a)). Add a `DELETE_FILE` removal action
    and declare it for the org-owned media fields (blog, listings); the org purge deletes the
    objects; the avatar's account-deletion path stays. Acceptance: an org purge leaves no object
    under its prefix; a purge test asserts the object is gone.
  - [ ] (c) Media conformance test (Tier 2-fast, Track 2; after (a)). Assert every `FileField`
    uses the owner-aware path and every tenant model with media declares a purge obligation; a
    control fails on an unowned field. Acceptance: the test fails on the current shape and passes
    after (a) and (b).

  **Depends on SA336:** the migration and purge obligation ship as a deterministic adoption step,
  not another self-asserted one. The remaining `tenant-removal-coverage` stores (notifications,
  backup artifacts, analytics, billing provider erasure) stay watchlisted in the audits.
  **Optional for 0.90.0; the trigger is the first real upload or erasure.**

### Track 3 — upgrade path

- [ ] **SA277 — Define the upgrade path for newer projects as `website_migration` code plus a maintained prompt.**

  One upgrade path in two stages:
  `website_migration` does what it can mechanically; the prompt-driven port (`MIGRATION_PROMPT.md`,
  `CUTOVER.md`) handles what it reports it could not.

  **Acceptance:** decisions record the two-stage path (the gap ledger is the prompt's input, so
  neither stage repeats the other), the boundary rule (a gap that recurs across releases moves
  into code; a one-off stays in the prompt), the revocation trigger (a second long-lived project
  or a template security fix), and the steps-per-release count to watch, trending toward zero
  (58 declared steps on 2026-10-23). Operator docs do not duplicate steps either stage covers.
  Decisions say that supporting further projects meets the "second long-lived project"
  revocation trigger. "Website migration" is the name throughout (the `website_migration`
  package, CLI commands, docs and tests).

  **Slices:**
  - [x] (a) Renamed "beta migration" to "website migration" (`website_migration` in code, CLI,
    docs and tests); recorded the two-stage path, boundary rule and revocation triggers in
    decisions; removed operator steps either stage covers (Tier 2-fast).
  - [ ] (b) After SA330, confirm them and the steps count against the cutover
    evidence; the 2026-11-02 audit counts **68 declared steps and 131 sub-steps** (not 58), and
    `migration_upgrade_path.md` still records the older number. Record the current count and its
    trend; if SA336 has landed, re-count under the new classes; validate links and smoke
    instructions (Tier 1, Track 3).

- [ ] **SA335 — Make CLI automation non-interactive with one cancellation/exit-code contract.**

  Architecture audit rank 2, `cli-headless-gap` (S, now). `apply`, `update`, `remove` and the
  `plan` wizard prompt per command; `.github/workflows/e2e.yml` pipes a hand-synced keystroke
  sequence; cancellation and exit codes differ. Add one shared `--yes`/`--non-interactive` Click
  option and one confirmation helper; prompts use declared defaults; adopt one cancellation/error
  taxonomy with stable exit codes; replace the E2E `printf` sequences with the flag.

  **Acceptance:** the E2E runs `quickscale apply --yes` with no keystrokes; a CLI test runs
  `apply --yes` and `update --yes` with stdin closed and asserts no prompt plus a stable exit code;
  a new prompt cannot change automation. The machine-readable `--json`/`--apply-plan` protocol
  (audit option 2) is deferred to the SA277 upgrade path. **Tier 2-fast, Track 3.** This is the
  enabler for SA336's unattended upgrade path.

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
    fails; a manual step with no check fails; a lock-only SA333 step is informational.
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

  **Guard:** the contract gate fails a new manual step that declares no content/hash verification;
  a generated-project test asserts an adopted step's target content; `status` reports project-block
  region drift. **Depends on SA335** for the unattended upgrade path.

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

  **Required; land before the next tag, not during release closeout.**

- [ ] **SA339 — Reconcile the media inventory with backup and restore.**

  Architecture audit rank 3, second half. The version 2 snapshot walks every file under
  `MEDIA_ROOT` and the restore re-materializes the captured set, so a purge can be undone by a
  restore. Add an inventory reconciliation over local/S3 keys with no database row; report or
  remove orphans per policy; integrate with the purge and `dr_engine` capture/restore so a restore
  either excludes deleted media or re-applies the deletion.

  **Acceptance:** an inventory shows no orphan for a purged org; a backup/restore plus purge
  re-deletes; no deleted media is resurrected. Source-checkable; a live S3 drill is an isolated
  experiment. **Tier 2-full, Track 3; depends on SA338. Optional for 0.90.0.**

## Deferred constraints and references

The [architecture audit](../others/arch-audit.md), [technical audit](../others/tech-audit.md) and
[coherence audit](../others/coherence-audit.md) own deferred findings, watch notes, and their growth
triggers; items stay there until a trigger fires. The 2026-11-02 pass promoted the three
architecture findings and six technical findings into SA334–SA339; the remaining watchlist and the
accepted `production-local-media-flag` stay in the audits. The three `SA334 context` sections are
not deferred work. Standing scope rules, presence contracts, and resource safeguards live
in [decisions](decisions.md) and
[validation policy](validation_policy.md#candidate-review-and-integration).

### Deferred — bap-web post-cutover follow-ups

Project-owned follow-ups after SA330 acceptance; they are not QuickScale tickets.

- Omit the static `/properties/` sitemap entry while public listings are disabled; it currently
  serves a not-found page with HTTP 200.
- Delete the 12 demo listings from the production database (operator-gated).

<a id="sa334-context--tenant-admin-default-organization"></a>

### SA334 context — tenant admin default organization (QuickScale, orgs module)

Audit: `tenant-admin-default-org` (tech). The `tenant-admin-authority` watchlist remains; no
non-superuser staff account is introduced.

Found after SA330 (2026-10-31): production `/admin/` shows empty Forms and Form submissions
changelists although the submission exists (`__system__`). Not a data defect: `TenantModelAdmin`
(`quickscale_modules_orgs/admin.py`) resolves the organization from VIEW-AS, then the
`organization__id__exact` filter, then the session, and otherwise fails closed (empty list,
HTTP 200). `develop` showed rows only because that admin session had already picked an
organization; a fresh production session had none. Workaround: choose **System** in the
changelist's "organization" filter, or use VIEW-AS on System in Organizations.

Fix (Tier 2-fast; a module change, so after SA331 per the frozen-release rule, or through the
re-entry loop if the operator deems it blocking): when a platform operator has no resolved
organization and exactly one non-personal organization exists, or the System organization
exists, default to it, and show an "organization not selected" notice instead of a silent empty
list. **Acceptance:** a fresh superuser session lists System forms and submissions under the
restricted runtime role; non-operators still fail closed; tests cover both.

<a id="sa334-context--notifications"></a>

### SA334 context — notifications webhook, admin and generated email defaults (QuickScale)

Audits: `notifications-admin-recipient-count` and coherence `readonly-admin-computed-fields`;
`notifications-webhook-unmatched-event` and coherence `webhook-unmatched-event-policy`;
`generated-email-fallback-domain`.

Found after SA330 (2026-11-01) on production `bap-web`; hot-patched in `bap-web`'s copy of
the notifications module (`b3d45589`), which the next module update overwrites, so the same fix
must land upstream. Module changes, so after SA331 per the frozen-release rule. Three defects:

1. **Admin 500.** `/admin/quickscale_notifications/notificationmessage/<id>/change/` raises
   `FieldError: Unknown field(s) (recipient_count)`. `ReadOnlyAdminMixin.get_readonly_fields`
   (`quickscale_core/runtime/admin.py`) returns model fields plus `_extra_readonly_fields` and
   ignores `readonly_fields`, so the computed `recipient_count` in `NotificationMessageAdmin`'s
   fieldsets is treated as an editable form field. Fix: make the shared mixin return the union of
   model fields, declared/super `readonly_fields`, and `_extra_readonly_fields` (coherence
   proposal 17), then audit every subscriber's change view; adding `recipient_count` to
   `_extra_readonly_fields` is the narrow fallback if the shared change is deferred.
2. **Webhook rejects mail it did not send.** Resend posts events for every email on the
   account (Django error mail, auth mail) and any subscribed `contact.*` events.
   `_resolve_webhook_delivery` raises `NotificationWebhookError` (400 `webhook_payload_invalid`)
   when no `NotificationDelivery` matches, and non-email events fail field extraction, so
   Resend retries and can eventually disable the endpoint. Fix: acknowledge correctly signed
   unmatched or non-`email.*` events with 200 `{"status": "ignored"}`; keep 400 for signature
   and malformed-payload errors; record the ignored-event clause as rule 26's extension
   (coherence proposal 16). The pre-signature read remains on the audit watchlist.
3. **Invented email domains in generated projects.**
   `generator/templates/project_name/settings/production.py.j2` falls back to
   `noreply@`/`server@`/`admin@{{ project_name }}.com`. On `bap-web` `ADMINS` went to
   `admin@bap-web.com` (no DNS), so production error mail bounced unseen. Fix: derive the
   fallbacks from the notifications sender when the module is present, otherwise require
   `ADMIN_EMAIL` (or leave `ADMINS` empty) instead of inventing a domain.

**Acceptance:** the message change view renders under test and every read-only subscriber's change
view still opens; signed unmatched and `contact.*` events return 200 `ignored` while bad signatures
and malformed payloads still return 400; a generated project contains no
`{{ project_name }}.com` address; `bap-web`'s local patch is replaced by the upstream module on its
next update. Tiers: admin/shared mixin Tier 2-full; webhook Tier 2-fast; email fallback Tier 1.

<a id="sa334-context--react-shell-route"></a>

### SA334 context — React shell route passes a positional argument (QuickScale, core runtime)

Audit: `react-shell-route-capturing-group` (tech S2).

Found after SA330 (2026-11-01): production `bap-web` `/settings` and `/profile` return 500
`TypeError: react_shell_view() takes 1 positional argument but 2 were given`.
`compose_managed_urlpatterns` (`quickscale_core/runtime/urls.py`) registers
`re_path(r"^(profile|settings)/?$", react_shell_view)`; the capturing group passes the matched
segment positionally. The generated `TemplateView.as_view()` shell tolerates it, but a project
that owns a function view `def react_shell_view(request)` (as `bap-web` does) crashes. Core change,
so after SA331 per the frozen-release rule.

Fix (Tier 1): use a non-capturing group `r"^(?:profile|settings)/?$"` and audit the other shell
`re_path` routes (core and manifest `spa_routes` emitted by `module_wiring.py`) for capturing
groups. **Acceptance:** a test resolves `/settings` and `/profile` against a request-only function
view and gets 200; no shell route passes positional arguments; `bap-web` picks up the fix by
updating QuickScale, with no project-side change.

<a id="deferred-property-portal"></a>

### Deferred — property portal (Track 1)

Not scheduled. Resumes only when SA330 has passed and 0.89.0 is published; it is then re-added to the
scheduling table on top of the deployed `bap-web`.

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
