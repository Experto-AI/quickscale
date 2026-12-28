# Post-release update delivery on migrated vintages — evidence

> Related docs: [Roadmap](../technical/roadmap.md) (QST19 and QST71) |
> [Project migration procedure](../technical/project_migration_procedure.md) |
> [User manual update contract](../technical/user_manual.md)

## v0.91 candidate verification

Pending. Complete the table on disposable site copies before the final hosted run.
Record the rehearsal date, source SHA, wheel version and digest for each candidate.

| Site | Starting revision and pins | First update and seal evidence | Second update and residual diff | Rollback result | Manual edits and remaining actions |
|---|---|---|---|---|---|
| bap-web | Pending | Pending | Pending | Pending | Pending |
| experto-ai-web | Pending | Pending | Pending | Pending | Pending |

For each site, link the role, route and browser results and reconcile package,
module and project-owned steps with the release note. Retain prior results with their source revision when the candidate changes.

After the hosted run, link the release PR here. In the PR, record the tested
`develop` SHA, run URL, ID, duration, vintage job result, generated file parity
and any replacement runs. Use that same commit for the combined verification
and record the fresh wheel, isolated recovery and simulated promotion results.

### Hosted vintage verification (2026-12-26)

The candidate push merged `v91` into `develop` as
`193cd67f146bef8297efd06dcfed04d88673612d` (tree equal to the `v91` tip
`7e0d9cccfed37992e40a599bb1da61e55aa05097`) and pushed `develop` explicitly.
Hosted CI run [51967364460](https://github.com/Experto-AI/quickscale/actions/runs/51967364460):
started 2026-12-26T15:21:00Z, completed 15:41:30Z (20m30s), conclusion failure.
The `Project Contract Vintage Gate` job passed in 1m45s and Full E2E passed in
20m25s. The only failing job was Registered Script Gate Suites (4 tests),
failing identically on the 2026-12-25 run 51796726695 of the previous `develop`
merge: its smoke-interpreter provisioning finds no `packaging` distribution in
the hosted environment. That defect predates this candidate and is unchanged
by it.

Local filter on the candidate tree: `_QS_E2E_INTEGRATION_REF=v91 make
check-release` ran 80m with every lane green except coverage policy (the same
7 files below the per-file floor as on the integration baseline) and three
lane-local failures that pass on isolated rerun (the recovery-intent assertion
fixed in the candidate; Playwright harness timing and installed-wheel port
contention under parallel load). Generated parity on the candidate tree:
`sync_ci_gate_jobs.py --check`, `make check-gate-parity` and the roadmap
`check` / `sync --check` controls all exit 0.

The table above stays pending. This candidate is superseded: the combined
verification refreshes both site shapes on the later green `develop` commit
that includes the canonical site origin work (roadmap D20).

## Historical SA573 verification

Final evidence for SA573, recorded 2026-12-13 on Track 1. The bounded slice
(2026-12-12, below) proved sealed subtree delivery on synthetic fixtures;
this record proves the remainder on disposable copies of both promoted
sites: real seal preflight, real dependency repin and lock refresh against
locally built candidate wheels, managed-wiring regeneration from the real
manifests, Compose redeploy serving a throwaway marker, `quickscale status`
before/after, and byte-level ownership comparison.

Candidate provenance: product base `9bfca318f993ff7eeb68a16b29a57ddbb36893d8`
(the `v91` tip when this dispatch started) plus this delivery's delta, whose
only product change is the candidate-wheel repin fix described under
Findings. The sealed candidate used for the site runs is a scratch clone of
that base plus one throwaway marker commit (below); the marker commit is
disposable and never merges. No `0.91.0` release tag or published module
seal tags exist yet, so the candidate was sealed locally: subtree splits
plus annotated seal tags on a disposable bare remote, the same local-remote
technique the v0.90 candidate rehearsal and the bounded-slice probe used.
Published-seal transport on the canonical remote remains release-time work
(the roadmap's pending lead), and Railway was not touched (operator gate).
Independent review of the CLI delta found remaining defects in the repin
and interrupted-recovery seams. The 2026-12-13 triage closed the repin and
completed-set defects and deferred interrupted wheelhouse-free recovery to
QST25 (see Review defects); the copy proof above is the operational
evidence those fixes must preserve.

## Baseline shapes

Recovered from the retired candidate record at `673dc14d6`
(`docs/planning/migrations/v0.90-candidate.md`, candidate fixture rehearsal):
one disposable fixture per site shape, rendered with the site's module set,
no site content, secret, or recovery ledger copied.

| Shape | Modules | Live site baseline observed 2026-12-12, re-verified 2026-12-13 |
|---|---|---|
| listings (bap-web) | auth, listings, forms, analytics, notifications, orgs, storage | `bap-web` `develop` `423b948827e2f86ee140127ce9f7d559f48be361`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |
| blog (experto-ai-web) | auth, forms, blog, analytics, notifications, orgs, storage | `experto-ai-web` `develop` `ceda5b340c5326839a521f4b70e647a4529aea0b`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |

The disposable v0.90 recipient directories from the migrations no longer
exist on this host; the live sites above are the baselines, read-only. After
all runs below, both live sites were re-checked: still at the baseline SHAs
with clean trees.

## Bounded slice delivered (2026-12-12)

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

## Remainder delivered (2026-12-13)

### Candidate

Scratch clone of the Track 1 worktree at the base above, plus one marker
commit (`92b279a2a3fbddcea38f4831c44f2bfbce9757a9`, disposable, never
merged): one hidden line in the orgs module-owned shell partial
`templates/quickscale_orgs/_debug_banner.html`, placed outside the
`{% if is_debug_active %}` block so it renders anonymously on every shell
page. The marker is needed in the orgs tree because the only real code
change since `0.90.0` in either site's module set is in orgs, and both
sites run `QS_ORGS_MODE: 'solo'`, where every orgs API route answers 404.
The banner partial is rendered into every page by the kit's
`{% qs_shell_banner %}` tag; both sites' `templates/base.html` carry the
tag (their recorded `project_contract: 0.90.0` includes its content check)
and neither site overrides `templates/quickscale_orgs/` — verified on the
copies before the update, so the marker surface was not site-defeated.

Each union module (auth, blog, forms, listings, notifications, orgs,
storage) was split from the candidate commit and ancestor-checked against
its published `splits/<module>-module/0.90.0` seal commit (all eight
ancestors verified), then sealed on a disposable bare remote with an
annotated `splits/<module>-module/0.91.0` tag at each branch tip:

| Module | Split tip | Seal tag object |
|---|---|---|
| analytics | `1cd83e77c891ec0d3ab7ae0db1175a5a77990dc4` | `8e55d7e8c0721be18846bf3c4bbb35d1c4dc22bb` |
| auth | `50f3dd5b245f1c70234aaa63960eb0911c34a6c2` | `a2b91d7fc48db1ea5f3397d025ae6177536de42a` |
| blog | `3b20a5fc59ddfaba3f490ef2ed2da9381bced756` | `d9acfd15e7d82c22a9ca2196fbeab82085ac43af` |
| forms | `fe551cc37a9d6f7895a24483b3dd314f22603afd` | `7e622e3f2f510336c1a42874d6ba68ae7b37d357` |
| listings | `a30d24cfbb410d85dd220878cdd4f0680418b6ac` | `0ee18cf9e1a8d679932606dc6418207832d3aa85` |
| notifications | `09735de6767a3362f301e1624958cab947a02856` | `452783dba21830fb270312ef8f25dcb88d26a93b` |
| orgs | `11d71a25f64bd74666e8565f7b133331dc96dbb2` | `3627da5ccf8f09c22f4a3a6388c53d62234cfa30` |
| storage | `1b29fead68300c40dd41e9fc23120651802daf1f` | `14f6d96a712ca64f4150d08a72f149a2f5e72009` |

Candidate wheels were built in the scratch clone (`poetry install`, then
`make build`) and staged as an explicit wheelhouse holding exactly
`quickscale_core-0.91.0-py3-none-any.whl`
(sha256 `f1070a4f6ee520f90d361e5eabb0de84a759efcc5e00426181ea6aec2d98b576`)
and `quickscale_ui-0.91.0-py3-none-any.whl`
(sha256 `7fcb9bee2ec44b426a1ae02c2f0bcecf61d320df75b9baffeaeeefb6acad6af4`).

### Disposable copies and isolation

Each copy is a full-tree copy of the live site (including `.git`, so subtree
history is real). The live `.env` and `.env.prod.local` were excluded from
use — removed in the copy before any command ran there and replaced with
fresh files (recreators exclude them at copy time with rsync, as in the
Recreation commands below) — and only gitignored bulk (`.venv`,
`frontend/node_modules`, caches, `__pycache__`) was left behind. The live
sites were never mutated. Isolation per copy (all values recorded so the
copies collide neither with the live stacks nor each other):

| Knob | bap-web copy | experto-ai-web copy |
|---|---|---|
| Copy path | `sa573-remainder/bap/bap-web` | `sa573-remainder/experto/experto-ai-web` |
| `COMPOSE_PROJECT_NAME` | `bap-sa573` | `experto-sa573` |
| `QS_RESOURCE_PREFIX` | `bapsa573` | `expertosa573` |
| `QS_BACKEND_IMAGE` | `bap-web-sa573:local` | `experto-ai-web-sa573:local` |
| `PORT` (host, serve proof) | `18101` | `18102` |
| `QS_FRONTEND_HOST_PORT` | `15173` | `15174` |
| `QS_DB_HOST_PORT` | — (db publishes no host port) | `15435` |
| `PROD_LOCAL_IMAGE` | `bap-web-sa573-prodlocal:latest` | `experto-ai-web-sa573-prodlocal:latest` |

Each copy got a fresh `.env` derived from the site's `.env.example` with
invented local-only values (no live secret used) and a fresh
`.env.prod.local` with the documented rehearsal keys
(`ALLOWED_HOSTS`, `QS_RUNTIME_DB_PASSWORD` invented,
`QS_ALLOW_LOCAL_MEDIA=1`). The update's hard-coded canonical remote was
redirected to the local bare with a copy-local rewrite
(`git config url."<bare>".insteadOf "https://github.com/Experto-AI/quickscale.git"`);
no product code was patched to do it.

### Update runs

Per copy, in order: sha256 snapshot of every tracked/non-ignored file
(bap-web 621 files, experto-ai-web 606 files), `quickscale status --json`
baseline, then the candidate CLI (the Track 1 worktree's 0.91.0
`quickscale`):

```bash
QS_LOCAL_WHEELHOUSE=<wheelhouse> quickscale update \
  --no-preview --yes --confirm-contract-adoption
```

Observed on both copies:

- exit 0; seven subtree pulls (the site's module set), dependency entries
  synced, `poetry.lock` refreshed in isolation, managed wiring
  regenerated, exactly one `chore(modules): update installed modules`
  set commit (bap-web `109e7529e300806885a9448eef31ac4771d02a24`,
  experto-ai-web `0610505445019b6d0d93aa1561316285ed62b084`), journal
  consumed, tree clean afterwards;
- project and embedded-module `quickscale-core`/`quickscale-ui` pins
  repinned to the 0.91.0 candidate wheels; `poetry.lock` resolves both at
  `0.91.0`; the new wheel files are tracked in the set commit (the
  superseded 0.90.0 wheels remain tracked alongside);
- changed paths are only `modules/<site modules>/**`,
  `frontend/src/quickscaleUi.css` (managed), `.quickscale/state.yml`,
  `.quickscale/wheels/*0.91.0*`, `pyproject.toml`, and `poetry.lock` — the
  before/after sha256 snapshot diff is exactly that set. No user-owned
  file changed: package settings (including both sites' hand-written
  PostHog CSP handling), project apps, `templates/`, `Dockerfile`
  (including both sites' hand-added `images` COPY line), `Makefile`, and
  `frontend/package.json` are byte-identical. The known hand edits
  therefore did not need a site edit to receive the module update; they
  are still the D1-boundary edits the frontend-image and PostHog-CSP
  tasks own;
- the marker line is present in each copy's pulled orgs banner partial.

`quickscale status` after vs before, both copies:

- contract steps behind: 11 → 2. The update recorded the passing 0.91
  steps; the two still outstanding on both sites are manual steps whose
  targets do not contain the declared text:
  `merged-ignore-and-redaction-resolution` (`.dockerignore`) and
  `posthog-frontend-sdk-refresh-2026-12` (`frontend/package.json`,
  `frontend/pnpm-lock.yaml`). Those need manual site adoption; they did
  not block module delivery;
- no managed-file, managed-region, or module-content drift
  (`module_content_drift` entries keep `changed_paths: []`; only the
  recorded module commit SHAs changed, to the candidate tips above);
- one new informational item: `drift.version_drift` reports the legacy
  `.quickscale/config.yml` mirror at module version `0.90.0` against
  `state.yml` at `0.91.0` (the authoritative store). The update does not
  rewrite the legacy mirror; status alone cannot prove user-owned files,
  so the snapshot diff above is the ownership proof.

### Redeploy and served marker

Each updated copy then ran its documented production rehearsal
(`make prod-local` with the isolation env above): production image built
(`INSTALL_DEV=false`), disposable `<package>_prodlocal` database created
on the copy's own Compose database, `./predeploy.sh` migrations and cache
table, `./start.sh` serving, `/ready/` answered HTTP 200 — exit 0 on both
copies. `prod-local` stops its serving container, so the marker was
observed on a replica of the sites' `prod-local-serve` shape with the
copy's invented secret, port, and container name (the sites' own serve
target publishes loopback `8000`, which the live stacks hold):

```bash
docker run -d --name <site>-sa573-serve --network <copy-network> \
  --env-file .env --env-file .env.prod.local \
  -e DATABASE_URL="postgresql://postgres:postgres@db:5432/<package>_prodlocal" \
  -e QS_RUNTIME_DB_ROLE="quickscale_runtime_prodlocal" \
  -e QS_RUNTIME_DB_URL="postgresql://quickscale_runtime_prodlocal:<pw>@db:5432/<package>_prodlocal" \
  -e SECRET_KEY="<invented-local-secret>" -e PORT=8000 \
  -e QS_DISPOSABLE_TARGET=1 -e SECURE_SSL_REDIRECT=False \
  -p 127.0.0.1:<18101|18102>:8000 <prod-local-image> ./start.sh
```

Observed on both copies: `/ready/` HTTP 200 within seconds,
`/healthcheck/` 200, and the marker token served exactly once on both
`/accounts/login/` and `/` — the throwaway orgs change reached the served
page through the sealed subtree pull and the production image build.
Caution for recreators: resolve the copy network from the copy's database
container (`docker inspect <QS_RESOURCE_PREFIX>_db`), never from
`docker compose ps` without the project env — both copies share the live
sites' directory basenames, so an unscoped compose lookup resolves the
live project's network (one such attempt during this proof authenticated
against the live database, was refused, and mutated nothing).

Stacks were torn down with `docker compose down -v` under the same
isolation env and the prod-local images removed; the live stacks stayed
healthy throughout.

### Findings fixed by this delivery

1. **Candidate-wheel repin never landed for wheel-pinned projects.** The
   first bap-web run (before the fix) updated every subtree and the state
   correctly, but the project and module pins stayed on the tracked
   0.90.0 wheels, `poetry.lock` still resolved core/ui at 0.90.0, and the
   staged 0.91.0 wheels were left untracked: dependency sync discarded
   the candidate wheel whenever a committed wheel path existed, the
   module patcher skipped resolvable wheel pins, and the update commit
   never staged `.quickscale/wheels`. A wheel-pinned migrated site
   therefore could not adopt a version upgrade without editing its own
   `pyproject.toml`. Fixed in `_dependency_sync_ops.py` /
   `_dependency_write.py` (in repin mode, a staged candidate wheel
   ordering at or after the pinned wheel supersedes it — local labels and
   pre-release-plus-post forms are refused and never supersede — in the
   project and in embedded module pyprojects, decided before any copy;
   older candidates and add-only mode never downgrade or move a pin, and
   module trees reuse the pinned artifact) and `_module_update_io.py`
   (the set commit stages only wheel files the final pins reference;
   rollback tracking stays per-file through journal receipts, staged
   wheels are unstaged before the rollback commit, and that commit is
   scoped to the staged subset of restored paths), with regression tests in
   `quickscale_cli/tests/commands/test_repin_candidate_wheels.py` and
   `test_update_journal.py`. The
   copies above were redone from pristine baselines with the fixed CLI.
   The re-check the ticket's resume note asked for (does the
   `test_generation_wheelhouse` red break the candidate-wheel lock
   refresh?) is answered by finding 1 plus the runs above: the fixture
   red itself did not break refresh with real 0.91.0 wheels, but the
   repin guard did.
2. **`test_generation_wheelhouse` version-stamp red.** Its fixture wheels
   were hardcoded at 0.90.0 while the lockstep pins derive from VERSION
   0.91.0, so explicit-wheelhouse generation returned False (2 failed, 7
   passed on the base). Fixture wheels are now derived from the running
   core version (`quickscale_cli/tests/test_generation_wheelhouse.py`).
3. **Journaled-update tests expected the 0.90 pin.** Three tests in
   `test_update_journal.py` asserted the hardcoded
   `>=0.90.0,<0.91.0` spec (failing on the base identically); they now
   derive the expectation from `QS_CORE_PIN`.

### Review defects (2026-12-13 triage cycle)

1. **Closed.** One artifact decision per distribution now governs every
   write: the rejected dispositions derived from the shared
   accepted-candidate decision are threaded through the module writer
   (`_patch_module_path_dependencies` / `_build_path_dependency_overrides`),
   so a candidate the root decision
   rejected (root version spec, module wheel 0.89.0, candidate 0.90.0)
   is never copied — an existing module pin is kept and an unresolvable
   module dependency keeps its published spec. A spec-pinned or absent
   root entry now runs the same-name byte-conflict digest check, and
   every byte conflict involving a candidate that would be copied is
   detected before the first wheel copy in the sync (a later
   distribution's conflict never leaves an earlier distribution's
   wheel published), so a candidate with different
   bytes than a module-pinned artifact refuses instead of overwriting
   it. Regressions:
   `test_root_spec_rejection_keeps_module_wheel_pin`,
   `test_root_spec_rejection_keeps_module_spec_when_unresolvable`,
   `test_spec_root_byte_conflict_refuses_before_copy`,
   `test_absent_root_byte_conflict_refuses_before_copy` and
   `test_later_byte_conflict_refuses_before_any_copy_*` (both root
   shapes) in `test_repin_candidate_wheels.py`, alongside the earlier
   divergent-pin ordering regressions.
2. **Closed by QST25.** Interrupted recovery without a wheelhouse now
   refuses with the journal retained at both crash points (after wheel
   publication, after set staging), and the reproduction check requires
   the wheelhouse wheel to reproduce the live receipted wheel's exact
   bytes: a superseded intent's wheel never accepts a later publication
   under the same filename. Regression:
   `test_unreproduced_journal_wheels_rejects_a_superseded_intent_wheel`
   in `test_update_journal.py`, alongside the existing public-retry
   controls for both crash points; a superseded intent promoted into
   outputs without landing still leaves an untouched baseline wheel
   resumable without a wheelhouse
   (`test_unreproduced_journal_wheels_ignores_a_promoted_baseline_intent`).
3. **Closed.** Completed-set proof now resolves referenced wheels from
   the effective pyproject at the set commit with the same nested-first
   precedence as staging (`_set_commit_references_wheel`): a shadowed
   flat pyproject naming an abandoned wheel clears the proof, while an
   effective nested reference still refuses it. Regression:
   `test_wheel_output_proves_uses_the_effective_nested_layout` in
   `test_update_journal.py`.

## Recreation commands

Dependent tasks reuse these shapes against their own candidate. `<scratch>`
is a disposable root outside every live checkout (this proof used
`/tmp/opencode/sa573-remainder`); `<cli>` is the candidate worktree's
`.venv/bin/quickscale`, and `<cli> --version` must print the candidate
version before any site command runs.

Candidate (once):

```bash
git clone <quickscale-wt> <scratch>/candidate
git -C <scratch>/candidate checkout -b sa573-candidate
# marker commit: one hidden line in the orgs banner partial, outside the
# debug-active if-block (see Candidate above), committed in scratch only
git -C <scratch>/candidate add quickscale_modules/orgs/src/quickscale_modules_orgs/templates/quickscale_orgs/_debug_banner.html
git -C <scratch>/candidate commit -m "throwaway served marker (disposable candidate)"
for m in auth listings blog forms analytics notifications orgs storage; do
  git -C <scratch>/candidate subtree split \
    --prefix=quickscale_modules/$m -b splits/$m-module-candidate --ignore-joins HEAD
  git -C <scratch>/candidate merge-base --is-ancestor \
    "splits/$m-module/0.90.0^{commit}" "splits/$m-module-candidate"
done
git init --bare <scratch>/remote.git
for m in auth listings blog forms analytics notifications orgs storage; do
  git -C <scratch>/candidate tag -a "splits/$m-module/0.91.0" \
    -m "seal $m 0.91.0 local candidate" "splits/$m-module-candidate"
  git -C <scratch>/candidate push <scratch>/remote.git \
    "splits/$m-module-candidate:splits/$m-module" "refs/tags/splits/$m-module/0.91.0"
done
poetry --directory <scratch>/candidate install
poetry --directory <scratch>/candidate run make build
mkdir -p <scratch>/wheelhouse
cp <scratch>/candidate/quickscale_core/dist/quickscale_core-*.whl \
   <scratch>/candidate/quickscale_ui/dist/quickscale_ui-*.whl \
   <scratch>/wheelhouse/
```

Per site (values from the isolation table; `bap-web` shown, experto-ai-web
substitutes its own row):

```bash
mkdir -p <scratch>/bap/bap-web
rsync -a --exclude=.env --exclude=.env.prod.local --exclude=.venv \
  --exclude=frontend/node_modules --exclude=.ruff_cache \
  --exclude=.mypy_cache --exclude=__pycache__/ \
  /home/victor/code/bap-web/ <scratch>/bap/bap-web/
# live env files are excluded at copy time and never materialize in
# scratch; create fresh .env (site's .env.example, invented local values)
# and .env.prod.local (ALLOWED_HOSTS, QS_RUNTIME_DB_PASSWORD invented,
# QS_ALLOW_LOCAL_MEDIA=1)
git -C <scratch>/bap/bap-web rev-parse HEAD
# must print the recorded baseline SHA for the shape (bap-web:
# 423b948827e2f86ee140127ce9f7d559f48be361) and the tree must be clean:
git -C <scratch>/bap/bap-web status --porcelain
git -C <scratch>/bap/bap-web config \
  url."<scratch>/remote.git".insteadOf "https://github.com/Experto-AI/quickscale.git"
(cd <scratch>/bap/bap-web && git ls-files -co --exclude-standard -z | sort -z \
  | xargs -0 sha256sum > <evidence>/hashes-before.txt)
(cd <scratch>/bap/bap-web && <cli> status --json > <evidence>/status-before.json)
(cd <scratch>/bap/bap-web && QS_LOCAL_WHEELHOUSE=<scratch>/wheelhouse \
  <cli> update --no-preview --yes --confirm-contract-adoption)
(cd <scratch>/bap/bap-web && <cli> status --json > <evidence>/status-after.json)
(cd <scratch>/bap/bap-web && git ls-files -co --exclude-standard -z | sort -z \
  | xargs -0 sha256sum > <evidence>/hashes-after.txt)
diff <(sort -k2 <evidence>/hashes-before.txt) <(sort -k2 <evidence>/hashes-after.txt)
env COMPOSE_PROJECT_NAME=bap-sa573 QS_RESOURCE_PREFIX=bapsa573 \
    QS_BACKEND_IMAGE=bap-web-sa573:local PORT=18101 QS_FRONTEND_HOST_PORT=15173 \
    make -C <scratch>/bap/bap-web prod-local \
    PROD_LOCAL_IMAGE=bap-web-sa573-prodlocal:latest
# serve replica as in Redeploy above (network from the copy's db container:
# docker inspect <QS_RESOURCE_PREFIX>_db), then verify the served marker:
curl -s http://127.0.0.1:18101/accounts/login/ | grep -c post-release-update-marker
curl -s http://127.0.0.1:18101/ | grep -c post-release-update-marker
env COMPOSE_PROJECT_NAME=bap-sa573 QS_RESOURCE_PREFIX=bapsa573 \
    docker compose -f <scratch>/bap/bap-web/docker-compose.yml down -v
```

## Not proved — remaining

- Published-seal transport on the canonical remote happens only at the
  v0.91 publication (operator-gated push and tag); it is a pending lead in
  the roadmap. Rerun one migrated-site fixture update against the
  published 0.91 seals once they exist.
- Railway is out of scope (operator gate); redeploy proof is the local
  Compose production path.
- Both sites still owe manual adoption of the outstanding manual contract steps
  named under Update runs plus `posthog-csp-from-configured-host` (the current list
  is in the roadmap's Deferred leads), and their superseded 0.90.0 wheel files
  remain tracked after the repin. Only `merged-ignore-and-redaction-resolution`
  and the SDK refresh were outstanding on the flagged run and did not block
  that delivery; `posthog-csp-from-configured-host` joined this list later. The
  browser guidance in `posthog-personless-anonymous-captures` was informational
  for that rehearsal. For the current candidate, its manual successor
  `analytics-reader-shim-adoption` verifies the shipped shim bytes and the
  overrides export. Both sites follow the
  [analytics pre-run sequence](../technical/project_migration_procedure.md)
  before plain update; an applicable user-owned witness can block the pull,
  while embedded-module witnesses verify after it.
