# QuickScale Development Roadmap

> **Related docs**: [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)

## Goal and finish line

0.89.0 is live and published; the tree is at 0.90.0. The one remaining 0.90.0 requirement is
content-verified contract adoption (SA336). Owner-aware media deletion (SA338, SA339) is optional for
0.90.0: its trigger is the first real upload or erasure. The property portal stays
[deferred](#deferred-property-portal).

The scheduling table owns each ticket's lead track, ticket-level dependencies, and release
requirement; the slice table below owns each slice's tier, track, and dependencies. Ticket bodies own
context, scope, and acceptance; [CHANGELOG.md](../../CHANGELOG.md) preserves
history.

**Sizing.** Every slice carries an Adaptive tier
(Adaptive `docs/guides/operator-guide.md` § Planning and implementation):
Tier 1 is one bounded low-risk concern within direct context fit; Tier 2-fast is a specified
change with known targets, acceptance, and checks; Tier 2-full is one whose callers, mechanism,
or environment still need discovery, or that carries an open strategic choice. No Tier 3 is queued.
A slice whose plan finds a named high-risk failure stops and is re-split rather than proceeding under
its tier.

**Execution model.** Each ticket is handed to an AI session from a cold context. The human approves
operator gates only: every push, tag push, Railway change, restore, deletion, and PyPI upload.
Sessions measure state instead of trusting this text.

## Schedule and parallel execution

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA336 | Verify generated-project contract adoption by content and make managed/marker upgrades deterministic | 3 | — | Required |
| SA338 | Give uploaded media an owner and a purge deletion path | 2 | — | Optional |
| SA339 | Reconcile the media inventory with backup and restore | 3 | SA338 | Optional |

Track numbers map to worktrees: **1 = wt-track1**, **2 = wt-track2**, **3 = wt-track3**.

```text
         Wave A (now)      Wave B              Wave C          Wave D
Track 1: SA339 (a)
Track 2: SA338 (b)     ─►  SA339 (b)
Track 3: SA336 (c2)    ─►  SA336 (c4)      ─►  SA336 (d)   ─►  SA339 (c)
     portal (deferred): SA153 ─► SA154
```

Arrows are queue order; table dependencies gate ticket completion. Each wave runs its tracks at the
same time. Module migration history is frozen: a module schema change ships as a new migration, and
SA153's tables live in the project-owned extension as `0002+` migrations.

### Audit integration — tiering, tracks and batches

Each open audit finding maps to at least one slice below. A wave starts when its predecessors in the
Depends on column have merged; a track's queue can still serialize within it.

| Task (slice) | Audit finding(s) | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA336 (c2) informational steps recorded from proof | arch `generated-contract-adoption-unverified` | 2-full | 3 | — | A |
| SA338 (b) purge deletes org media | arch `media-ownership-unmodeled`; tech `media-storage-orphans` | 2-full | 2 | — | A |
| SA339 (a) read-only media inventory report | arch `media-ownership-unmodeled` | 2-full | 1 | — | A |
| SA336 (c4) end bulk adoption; non-bulk region refresh | arch `generated-contract-adoption-unverified`; tech structural smell "region refresh has no non-bulk path" | 2-full | 3 | SA336 (c2) | B |
| SA339 (b) durable purge record outside the restored database | arch `media-ownership-unmodeled` | 2-full | 2 | SA338 (b) | B |
| SA336 (d) acceptance probe | arch `generated-contract-adoption-unverified` | 2-fast | 3 | SA336 (c4) | C |
| SA339 (c) restore re-applies recorded purges | arch `media-ownership-unmodeled` | 2-full | 3 | SA339 (a), SA339 (b) | D |

SA338 changes module code, not an emitted template or public runtime module, so the vintage gate
mints no step. SA339 (c) follows SA336 (d) only because Track 3 is one worktree.

### Track states

| Track | Next ticket / slice | Can start | Can finish | Can merge |
|---|---|---|---|---|
| 1 | SA339 (a) | yes | yes | yes |
| 2 | SA338 (b) | yes | yes | yes |
| 3 | SA336 (c2) | yes | yes | yes |

### Ownership and merge coordination

- Track 1: generated-project templates, the theme and managed hooks, release workflows, and
  the deferred portal. Audit work: the read-only media inventory (SA339 a).
- Track 2: dependency manifests, locks and advisory disposition; module runtime code and tests in
  billing, CRM, orgs, auth, storage, forms, listings and notifications; media ownership keys and
  purge (SA338), and the durable purge record (SA339 b).
- Track 3: `website_migration/`, apply/update state and CLI commands, the contract-vintage gate,
  backups and `dr_engine`, module manifests/READMEs, repository gates, supported-version
  fixtures, versioned upgrade prompt, and upgrade decision/operator guidance. Audit work:
  contract-adoption verification (SA336) and restore reconciliation (SA339 c).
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

- [ ] **SA338 — Give uploaded media an owner and a purge deletion path.**

  Architecture audit rank 2, `media-ownership-unmodeled` (M, two-way). Row and tenant deletion have
  no file cleanup, the org purge deletes rows only, and the backup then captures the orphans. This is
  deletion, not the accepted local-media durability exception (`production-local-media-flag`), which
  stays in force until the first real upload.

  **Slice (b)** (Tier 2-full, Track 2). Add a `DELETE_FILE` removal action and declare it for the
  org-owned media fields (blog, listings); object deletion runs after the purge commits, and a failure
  heals through the existing tombstone retry path; the avatar's account-deletion path stays.
  Acceptance: an org purge leaves no object under its prefix; a purge test asserts the object is gone;
  a failed object delete is retried; the conformance test fails on a tenant media model with no
  obligation.

  The remaining `tenant-removal-coverage` stores stay watchlisted in the audits.

### Track 3

- [ ] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

  Architecture audit rank 1, `generated-contract-adoption-unverified` (M, two-way). Every manual step
  (55) declares a content/hash check that adoption evaluates before the state write. Package-only
  steps still need the flag, and the flag still advances the ledger.

  **Slices:**
  - [ ] (c2) Informational steps (Tier 2-full, Track 3). Record package-only steps from the installed
    `quickscale-core` lockstep pin, without the flag. Discovery is needed: some of the 15 steps change
    project files (generated CI pins, tests), which the pin cannot prove, so each is kept, reclassified,
    or given a check. Acceptance: a package-only fix such as `sa334a-request-only-shell-routes` records
    without the flag; no project-file step records from the pin alone.
  - [ ] (c4) End bulk adoption (Tier 2-full, Track 3; after (c2)). The flag records only steps whose
    check passes, may proceed for one invocation, and no longer advances the ledger for the rest; it
    names each failing file. Give a no-delta `apply` a region refresh that does not use the flag, and
    rewrite the region-drift text to match. Acceptance: an unchanged manual target stays unrecorded
    after the flag; a missing or modified region refreshes with no flag; a project whose checks all
    pass records with no flag.
  - [ ] (d) Acceptance probe (Tier 2-fast, Track 3; after (c4)). Use the request-only shell-route
    change as the one-line runtime probe: it reaches an existing project through apply/update with no
    hand edit, or the manual step fails when the file is unchanged. A live two-version update remains
    an isolated experiment.

- [ ] **SA339 — Reconcile the media inventory with backup and restore.**

  Architecture audit rank 2, second half. The version 2 snapshot walks every file under `MEDIA_ROOT`
  and the restore re-materializes the captured set, so a purge can be undone by a restore.
  `OrganizationTombstone` lives in the database, so restoring a pre-purge backup also erases the
  record that the purge happened; the row and the media both return. Generic orphan removal is out of
  scope: orphans are only reported, and deletion is limited to organizations with a recorded purge.

  **Slices:**
  - [ ] (a) Inventory report (Tier 2-full, Track 1). A read-only report over local and S3 keys: keys
    with no database row, and pre-owner keys. It deletes nothing. Acceptance: it lists a planted orphan
    and an old key on both backends.
  - [ ] (b) Durable purge record (Tier 2-full, Track 2; after SA338 (b)). The purge writes a record
    that survives a database restore, outside the restored database; the plan settles where it lives
    and how `orgs` reaches it without naming `dr_engine` internals. Acceptance: the record survives a
    restore of a pre-purge dump; a failed write fails the purge closed.
  - [ ] (c) Restore re-applies purges (Tier 2-full, Track 3; after (a), (b)). After a restore, re-run
    the purge for each recorded organization, rows and media, with the existing operator gate and dry
    run. Acceptance: backup, purge, then restore leaves no row or object for the purged org; an org
    with no record is untouched; the report shows no orphan for the purged org. A live S3 drill remains
    an isolated experiment.

## Deferred constraints and references

The [architecture audit](../others/arch-audit.md), [technical audit](../others/tech-audit.md) and
[coherence audit](../others/coherence-audit.md) own deferred findings, watch notes, and their growth
triggers; items stay there until a trigger fires. Standing scope rules, presence contracts, and resource safeguards live
in [decisions](decisions.md) and
[validation policy](validation_policy.md#candidate-review-and-integration).

### Deferred — bap-web post-cutover follow-ups

Project-owned follow-ups; they are not QuickScale tickets.

- Omit the static `/properties/` sitemap entry while public listings are disabled; it currently
  serves a not-found page with HTTP 200.
- Delete the 12 demo listings from the production database (operator-gated).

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
