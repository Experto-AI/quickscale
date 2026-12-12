# Post-release update delivery on migrated vintages — interim evidence

> Related docs: [Roadmap](../technical/roadmap.md) (SA573 body) |
> [Project migration procedure](../technical/project_migration_procedure.md) |
> [User manual update contract](../technical/user_manual.md)

Interim evidence for SA573, recorded 2026-12-12 on Track 1. The product
source base is `4ae563e5e15a915d1dbea86ee5852343c19cf3a6` (`v91`, VERSION
`0.91.0`); the tested tree is that base plus this slice's delta, whose probe
file blob is `0ce2c19e60decbd6e3047afcc534350dd29f20a9`. The delta changes no
product code, so the product SHA under test is the base — but the probe
itself exists only in the delta, not at the base SHA. No
`0.91.0` release tag or module seal tags exist yet, so the sealed candidate
here is local: split branches plus annotated seal tags on a disposable bare
remote, the same local-remote technique the v0.90 candidate rehearsal used.
This record proves a bounded slice; the remainder stays in SA573's closure
criteria in the roadmap.

## Baseline shapes

Recovered from the retired candidate record at `673dc14d6`
(`docs/planning/migrations/v0.90-candidate.md`, candidate fixture rehearsal):
one disposable fixture per site shape, rendered with the site's module set,
no site content, secret, or recovery ledger copied.

| Shape | Modules | Live site baseline observed 2026-12-12 |
|---|---|---|
| listings (bap-web) | auth, listings, forms, analytics, notifications, orgs, storage | `bap-web` `develop` `423b948827e2f86ee140127ce9f7d559f48be361`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |
| blog (experto-ai-web) | auth, forms, blog, analytics, notifications, orgs, storage | `experto-ai-web` `develop` `ceda5b340c5326839a521f4b70e647a4529aea0b`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |

The disposable v0.90 recipient directories from the migrations no longer
exist on this host; the live sites above are the baselines, read-only.

## Slice delivered

`quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py`
runs, for each shape, a real `quickscale update` against a fixture that
reproduces the shape's module set at the 0.90.0 baseline:

- modules embedded by real subtree adds from a local bare remote;
- candidate side: one split branch tip and one annotated seal tag
  `splits/<module>-module/0.91.0` per module, each carrying an observable
  content change plus its unchanged applied `0001_initial` migration;
- the real seal preflight, content-drift guard, and required-module
  preflight restored (the CLI suite's autouse fixtures stub seal resolution
  and the required-module check for other suites), real journal, subtree
  pulls, finalize, and single state write;
- dependency sync, managed-wiring regeneration, and lockfile refresh
  stubbed, as in the existing real-subtree journal test, because the
  synthetic module trees carry minimal manifests with no declared required
  modules — so the restored preflight runs but verifies no real site
  dependency declarations — and have no index access.

Command (from the Track 1 worktree):

```bash
poetry run pytest \
  quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py \
  --tb=short -m "not e2e" -o addopts= --no-cov -q
# 2 passed
```

Observed on both shapes:

- every module's observable candidate content landed by subtree pull;
- applied migration files stayed byte-identical across the version change
  (the frozen-vintage identity guard passes on identified content);
- state recorded the candidate version and each candidate commit SHA with
  its split branch; the update journal was consumed and the tree clean,
  with exactly one `chore(modules): update installed modules` commit;
- user-owned sentinels stayed byte-identical, including the listings
  shape's hand-added Dockerfile `images` COPY line and the blog shape's
  hand-written PostHog CSP origins setting — both are the kind of site edit
  a D1 delivery claim must flag, and here they survived untouched.

## Not proved — SA573 remainder

Remainder scope, as clarified on 2026-12-12:

- Real site copies: disposable copies of both promoted sites at the
  baseline SHAs above, with their own overlays (project apps, template
  overrides, seeded form definitions, settings), isolated databases,
  Compose project names, ports, volumes and build paths. The live sites are
  never mutated.
- Real trees and candidate: the published `splits/<module>/0.90.0` seals
  as the baseline trees, updated to a candidate split from the `v91` tip
  and sealed on a disposable local bare remote, plus one throwaway marker
  commit in a module-owned element both sites serve. The marker is needed
  because the only real code change since `0.90.0` in either site's module
  set is in orgs, and both sites run `QS_ORGS_MODE: 'solo'`, where every
  orgs API route answers 404. If a site overrides the marked element, record
  that as a D1-defeating site edit rather than moving the marker.
- Repin and lock: dependency repin and `poetry.lock` refresh against
  locally built candidate wheels, and managed-wiring regeneration from the
  real manifests. Check first whether the pre-existing 0.91 version-stamp
  failure in `test_generation_wheelhouse` (explicit-wheelhouse generation
  returns False) also breaks this refresh; if it does, that fix lands first.
- Redeploy: the sites' documented Docker Compose path (build,
  `predeploy.sh`, up) on each updated copy, with the marker observed served.
  Railway is out of scope (operator gate).
- Status: `quickscale status` recorded on each copy before the update;
  after it, no managed drift beyond that baseline. Status alone cannot prove
  user-owned files; the before/after byte comparison is the ownership proof.
- Recreation: record the exact commands that build both copies and the
  candidate, so dependent tasks can recreate the fixtures against their own
  candidate. Commands in this record, not a new script.
- Not this task: published-seal transport on the canonical remote happens
  only at the v0.91 publication (operator-gated push and tag); it is a
  pending lead in the roadmap.
- Flagged D1-defeating site edits already known from the roadmap: both
  sites hand-added the Dockerfile `images` COPY line (tracked by the
  frontend-image task), and both sites hand-wrote PostHog host handling
  (tracked by the PostHog CSP task); neither needs a site edit to receive
  this slice's module update, which is exactly the boundary to re-verify
  on the real copies.
