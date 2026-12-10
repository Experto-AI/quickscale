# `make ci-e2e` duration analysis

Status: working draft for discussion. It collects evidence and options so we can make decisions. The roadmap ticket comes after the v90 release, once the open decisions below are settled.

Updated 2026-12-04 with the results after P0 and P1b (§9) and an effort and split plan for the pending work (§10).

Updated 2026-12-07: P8 is roadmap ticket SA612; the later e2e timings (green `make ci-e2e` 1864 s, CLI lane 1221 s) and the other `make ci` lanes are in [validation-lanes-baseline.md](validation-lanes-baseline.md).

Evidence date: 2026-12-03. Branch `v90` at `b338803ad`, which includes the SA597 simplified Poetry isolation. Machine: 24 cores, Linux, home network.

## 1. Summary

- An unscoped `make ci-e2e` takes **about 40 to 75 minutes**. Most of that time is spent waiting on the network, not on CPU. During the CLI lane the load average was about 1.2 on 24 cores.
- The E2E stage (`[3/4]`) is most of the wall time. It takes as long as its slowest lane, and both lanes vary a lot between runs:
  - Run 1: Core 13m56s (42 passed). CLI 25m27s (1 failed: Docker Hub unreachable over IPv6).
  - Run 2: Core 39m20s (5 failed: `poetry install timed out after 600 s` ×3, frontend container exit, image-reuse probe). CLI 60m54s (3 failed: Docker Hub `i/o timeout` / `DeadlineExceeded`).
  - The same core lane run **alone** under `-n 4` took 9m46s (586 s, from the SA597 record).
- **All 9 failures in the two runs are network failures** against PyPI, Docker Hub or the npm registry. None is a product regression.
- Five structural causes make the suite slow, and they also make it fragile, because every extra network round-trip is another chance to stall:
  1. Projects are regenerated and dependencies reinstalled from scratch, once per test.
  2. Since SA597, the core lane starts every run with an empty Poetry cache in each worker.
  3. The generated `Dockerfile` reinstalls every Python dependency on every build, and contacts Docker Hub on every build.
  4. Retry and timeout settings let one stalled download hold up a test for 10 to 60 minutes.
  5. The `--dist loadscope` setting groups tests unevenly across workers, so one worker runs about 20 Docker-heavy tests in a row.
- **This matters for the v90 release.** SA597 accepts only after two consecutive green unscoped `ci-e2e` runs. Run 2 above is red. Its core failures are `poetry install` download stalls, not the contention symptoms SA597 fixes, but SA597's cold per-worker cache means more downloads, so it makes these stalls *more* likely. See §6.

## 2. How a run is structured

`make ci-e2e` → `scripts/provision_ci_postgres.sh` → `scripts/check_ci_locally.sh --e2e`:

1. `[1/4]`, `[2/4]`: static and unit stages, about 15 minutes. Already fanned out (`_QS_CI_PARALLEL` defaults to concurrent). The 3270-test unit suite takes 8m28s. This stage is not in scope here.
2. `[3/4]`: `scripts/test_e2e.sh` runs the **Core** and **CLI** lanes **at the same time**. Lane output is buffered until both finish, and progress shows only as a heartbeat.
3. `[4/4]`: result summary.

Parallelism inside each lane (`scripts/test_e2e.sh:170-188`):

- The worker count is `min(nproc/2, MemAvailable_GB/4, 4)`. That is **4 workers** on this machine, and it is the default.
- The distribution mode is `--dist loadscope`. All tests of one class, or of one module for module-level functions, stay together on one worker.
- `_QS_E2E_XDIST_WORKERS=0|1` turns xdist off.

GitHub runs the same `scripts/test_e2e.sh` only on tags and on PRs that touch E2E paths (`.github/workflows/e2e.yml`). The last run (tag 0.89.0, 2026-11-01) took **about 17 minutes** on a hosted runner with fast network. That suggests the network causes much of the local slowness, not the test design alone.

## 3. Inventory: what the 99 E2E tests do

### Core lane: 42 tests

- `test_e2e_full_workflow.py`
  - `TestModuleEmbedE2E`: 13
  - `TestFullE2EWorkflow`: 11
  - `TestDockerIntegration`: 4
  - `TestProductionReadiness`: 2
  - `TestGeneratedProjectDependencyInstallSmoke`: 2
- `test_generated_project_runtime.py::TestGeneratedProjectRuntimeSmoke`: 8
- `test_generated_e2e_harness.py`: 1
- `test_forms_blank_optional_browser.py`: 1

The heavy tests generate a project, run `poetry lock` and `poetry install` against PyPI (45 to 56 packages), migrate against Postgres, serve, and drive Playwright. `ProjectGenerator()` / `.generate(` appears 22 times in the full-workflow file and 11 times in the runtime file.

### CLI lane: 57 tests

These are 9 xdist scopes under `loadscope`, largest first:

- `TestDevelopmentCommandsE2E`: 12. Docker `up`/`down`/`--build`/`logs`/`manage`, with a **fresh project per test** (function-scoped `test_project` in `test_e2e_development_workflow.py`).
- `test_e2e_installed_wheel_lifecycle.py` module functions: 10. Installed-wheel plan/apply/up, cleanup semantics.
- `TestReactThemeDockerIntegration`: 10.
- `TestReactThemeUserWorkflow`: 7.
- `TestReactThemePnpmIntegration`: 6. Each test regenerates the project and reruns `pnpm install`.
- `test_e2e_development_workflow.py` module functions: 5.
- `TestDevelopmentCommandsIntegration`: 4.
- `TestReactThemeVerboseDockerOption`: 2.
- `test_module_lifecycle_cycle.py`: 1.

## 4. Root causes, with evidence

### C1. One project, and one dependency install, per test

Most E2E tests generate a fresh project into `tmp_path` and then install its dependencies.

- **Justified:** tests that change the project or stack (up/down, `down -v`, option change then reapply, `--build`). Sharing a project between them would make results depend on test order.
- **Wasteful:**
  - **Read-only React structure checks.** Structure, branding, `package.json`, Vite config, tsconfig and `components.json` each generate a full project only to read files.
  - **The pnpm class.** Install, type-check, lint, format and build each regenerate the project and reinstall. A class-scoped fixture exists (`test_react_theme_e2e.py:417`), but it is declared as an instance method, which pytest flags as deprecated, and the tests still build their own projects.
  - **Mocked tests in the E2E lane.** Some tests carry the `e2e` mark but fake their dependencies with monkeypatch and never touch Docker: `test_wait_for_container_running_*`, `test_e2e_host_ports_*`, `test_node_resource_scopes_*` and `test_emit_container_diagnostics_*`. They belong in the fast suite.

### C2. Cold Poetry cache in the core lane (since SA597)

- `scripts/test_e2e.sh:594` sets `_QS_E2E_POETRY_CACHE_BASE` under the run's `mktemp -d`. `quickscale_core/tests/conftest.py:69-115` derives one cache per run, lane and worker, and **deletes it at session end**.
- Effect: every core worker downloads every wheel from PyPI on every run. The user cache at `~/.cache/pypoetry` (6.5 GB, warm) is never used.
- Measured (SA597 record), same 3 tests, same command shape:
  - Before (shared warm cache): 35 s, 31 s, 31 s.
  - After (cold per-run cache): 115 s, 125 s, 124 s. About **3.7× slower**.
- Under a flaky network this changes from slow to failing. Run 2 shows three core tests stopped at `poetry install timed out after 600 s` while still downloading.
- The CLI lane is not affected. It keeps the ambient Poetry cache.
- Addressed by P1b in the SA597 follow-up (persistent per-checkout, lane and worker caches; see the SA597 body in the roadmap).

### C3. The generated `Dockerfile` defeats build caching

`quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2`:

- **`COPY . .` before `poetry install` (line 84).** Any source change, and every freshly generated test project, invalidates the dependency layer. Every build reinstalls all Python dependencies from PyPI. The template comments that this is needed for path dependencies (embedded modules).
- **No BuildKit cache mounts.** There is no `RUN --mount=type=cache` for the Poetry or pip cache, or for the pnpm store, so a cache-miss build always downloads everything again.
- **The project name is in `pyproject.toml`** (`name = "{{ project_name }}"`). Even the `COPY pyproject.toml poetry.lock` layer differs between projects with different names.
- **`# syntax=docker/dockerfile:1` (line 1)** makes BuildKit look up the frontend image on Docker Hub **on every build**. Three of the four CLI failures in the two runs failed on exactly this lookup: `failed to resolve source metadata for docker.io/docker/dockerfile:1`, with `network is unreachable` (IPv6) in run 1 and `i/o timeout` in run 2.
- Corepack downloads pnpm itself on every frontend build (`Corepack is about to download …pnpm-11.18.0.tgz`).

This is also a **product issue**. Users of generated projects pay the same full dependency reinstall on every code change during `quickscale up --build`.

### C4. Retries and timeouts multiply stalls

What a single stalled download can cost:

- Host Poetry in core tests: up to `POETRY_REQUESTS_TIMEOUT=60` × (1 + `POETRY_REQUESTS_MAX_RETRIES=3`) per request, under a 600 s install cap (`e2e_poetry.py`).
- Docker Python stage: 3 attempts × `timeout 600` = **up to 30 minutes per build**.
- Docker frontend stage: 3 attempts × `timeout 600` `pnpm install` (`fetch-retries=5` inside) = **up to 30 minutes per build**.

These retries help on a brief network blip. When the network is degraded for a long time, they turn one bad connection into most of an hour of waiting before the failure is reported. Run 2's CLI lane took 61 minutes, about 35 minutes longer than run 1.

### C5. `loadscope` imbalance

- The CLI lane runs 9 scopes on 4 workers, and the largest scope (12 Docker tests) is about 21% of the lane. The lane cannot finish faster than the worker that gets the 12-test class plus one other heavy scope.
- The core lane has the same shape: 13 + 11 tests in the two workflow classes.
- `loadscope` was likely chosen so that class-scoped fixtures, the Docker namespaces per scope, are created once per worker. Switching to `--dist load` would need those fixtures to tolerate being created on several workers.

### C6. Concurrent lanes and outside load compete for the same resources

Both lanes share one Docker daemon, one disk, the network link and the Docker Hub anonymous pull limits.

- Core alone: 586 s.
- Core concurrent with CLI: 836 s (run 1) and 2360 s (run 2, network degraded).

Unrelated jobs also share the link. During run 2 a long-running scraper was active.

### C7. Not enough measurement

- The runs do not use `--durations`, so per-test cost is unknown and the analysis above ranks causes by structure, not by measured seconds.
- Lane output is buffered until both lanes finish. A long quiet heartbeat cannot be told apart from a hang without `ps`.

## 5. Options

Each option below says what changes, what it costs and what it risks. The effects are estimates until P0 has produced measurements.

### P0. Measure first (very low cost)

Add `--durations=30 --durations-min=5` to the lane pytest command (`pytest_cmd` in `scripts/test_e2e.sh`), and record each lane's wall time in the final summary. Every later choice can then use measured seconds. Risk: none.

### P1. Restore a warm, isolated Poetry cache in the core lane (low cost)

The problem SA597 isolated against was workers **writing** the shared cache at the same time. Ways to keep isolation without starting cold:

- **P1a. Seed and copy.** Before launching workers, copy the warm cache once (or `cp -al` hardlink-copy it) into each worker directory, and delete the copies at the end as today.
- **P1b. Persistent per-worker caches.** Keep `~/.cache/quickscale-e2e/poetry-gw{0..3}` between runs. Each is still private to one worker, and the second run onward is warm. Cleanup happens by age, not per run.
- **P1c. Local wheelhouse.** `pip download` / `poetry export` the generated project's locked dependency set once into a read-only wheelhouse and point installs at it. Generated projects already use `.quickscale/wheels` for core and UI.

Expected effect: core tests return close to their pre-SA597 timings, and far fewer PyPI round-trips means far fewer chances for the 600 s stall. This is the option with the best payoff for its cost.

### P2. Make Docker builds cacheable (medium cost, product change)

- **P2a.** Remove or pin the `# syntax=` directive. Modern Docker's built-in frontend already supports `RUN --mount`. Before changing it, confirm the minimum Docker version the generated project supports.
- **P2b.** Add `RUN --mount=type=cache,target=/root/.cache/pypoetry` (and the pip cache) to the Python install, and `--mount=type=cache,target=/root/.local/share/pnpm/store` to the frontend install.
- **P2c.** Install dependencies before `COPY . .`, using a dependency-only layer: `poetry install --no-root` with embedded-module path dependencies copied first. That way code changes stop invalidating the dependency layer. This is the harder part.
- **P2d.** Pin pnpm into the image with `corepack prepare pnpm@x --activate` in a cached layer.

These changes benefit users of generated projects as well as the tests. The cost is template, test and documentation changes to the generated output, and they need their own ticket and release note.

### P3. Fail fast instead of retrying slowly in the test lanes (low cost)

In E2E runs only, lower the Docker build retry count and per-attempt timeouts through build args, for example one attempt with 180 s, and keep the current values for real users. When the network is down, a run would then fail in minutes, not after an hour. Trade-off: more failures on short blips. That can be offset by P5's pre-flight check and, if needed, one rerun of failed tests (`make retry` already exists).

### P4. Share projects where tests only read (medium cost)

- Class-scoped generated project for the read-only React structure tests.
- One class-scoped generated and `pnpm install`ed project for `TestReactThemePnpmIntegration`, fixing the deprecated instance-method fixture at the same time.
- For mutating Docker tests, keep a fresh project per test, but build the image once per class and reuse it (`TestDockerIntegration::test_backend_image_reuse_and_warm_build` already exercises reuse).
- Move monkeypatch-only tests out of the `e2e` mark into the fast suite.

Risk: shared fixtures can hide state leaks between tests. Limit sharing to tests that only read.

### P5. Pre-flight and pre-pull (low cost)

Before `[3/4]`:

- Pull the base images once: `node:24.22.1-slim`, `python:<tag>`, `postgres`, and the `docker/dockerfile:1` frontend if P2a is not done.
- Probe PyPI, Docker Hub and npm, and stop early with a clear "network degraded" message instead of 40 minutes of quiet heartbeat.
- Optionally prefer IPv4 for Docker Hub. Run 1 failed on an IPv6 route that was unreachable.

### P6. Rebalance distribution (low to medium cost)

After P0, either split the 12- and 13-test classes, or move to `--dist loadgroup` with explicit `xdist_group` marks that keep only fixture-sharing tests together. Optionally raise the worker cap above 4 when the machine has spare cores and the network allows it. More workers on a weak link can make things worse, so this needs measurement.

### P7. Faster feedback on the local workflow (policy, no code)

- Run the full unscoped `ci-e2e` only at release tier, as `docs/contrib/testing.md` already says.
- For changes in one area, run only that lane: `scripts/test_e2e.sh` already supports lane and test selection.
- Document the expected wall time and how to tell "quiet" from "hung".

### Further ideas (brainstorm, 2026-12-03)

These came after P0 and P1b landed (`69f74b165`, merged into `v90` at `7a3010c74`). The first `--durations` data, from run 3 on `7a3010c74` (green: Core 42 passed in 1335 s with `-n 3`, CLI 57 passed in 1883 s), backs them:

- CLI lane: the `TestDevelopmentCommandsE2E` tests in the slowest-30 list add up to about 1,630 s, so that one `loadscope` scope on one worker sets most of the CLI lane's 1,883 s. By count the class is 21% of the lane. By time it is about 87%.
- Core lane: four tests take 550 to 575 s each and make up most of the lane: the two `test_complete_project_lifecycle` tests, `test_embedded_auth_module_boots_and_serves_login` and `test_backend_image_reuse_and_warm_build`.

#### P8. Split the long scopes (low cost, measured)

Split `TestDevelopmentCommandsE2E`, or give its tests `xdist_group` marks so they spread across workers. Do the same for the four ~550 s core tests. Order the scopes so the slowest start first. Expected effect: the CLI lane drops from about 31 min to about 15 to 18 min. This is the biggest measured gain. It overlaps P6, but now has data behind it.

#### P9. Local mirrors take the network out of the critical path (medium cost, local only)

Run a caching PyPI proxy (devpi or proxpi), Verdaccio for npm, and a Docker registry pull-through mirror (`registry-mirrors` in `daemon.json`). Point the E2E lanes at them through environment variables, and leave the product defaults unchanged. This covers every network failure seen so far in one change: PyPI stalls, Docker Hub timeouts, the IPv6 route and npm. It is the strongest option for reliability. Risk: one more local service to keep running. Fall back to direct access when the mirror is down.

#### P10. Fewer installs per test (medium cost)

- Use a fixed `poetry.lock` for generated test projects, so only one dedicated test runs `poetry lock` and the others skip dependency resolution.
- Keep one virtualenv per worker for each lock hash. `poetry install --sync` then does almost nothing when the lock has not changed.
- The three core tests that install the same dependency set (FullE2E lifecycle, ModuleEmbed lifecycle, embedded auth) share one installed project per class. This extends P4.

#### P11. Build the Docker dependency layer once per run (medium cost, test-side only)

Build a dependency image once from the locked set, and have test builds start `FROM` it through a build argument. Alternatively, share BuildKit cache across the run with `--cache-to/--cache-from type=local`. This gets most of P2's benefit for the tests without changing generated output. P2 can still follow as the product fix.

#### P12. Per-test ceiling (very low cost)

Add `pytest-timeout`, about 15 min per test, to the E2E lanes. A stall then fails at the ceiling, not after stacked retries of up to 60 min. This is simpler than P3 because it does not touch the Dockerfile.

#### P13. Host-level network fixes (no code)

Prefer IPv4 in `/etc/gai.conf`, or turn off IPv6 in the Docker daemon. Run 1 failed on an IPv6 route that was unreachable.

#### P14. Stream lane output (low cost)

Prefix each lane's lines with `[Core]` or `[CLI]` and stream them, or tail each lane's log file, instead of buffering until both lanes finish. This removes the "quiet or hung?" question in C7.

#### P15. Move the gate, not the suite (policy)

- Let the release gate accept the GitHub E2E workflow run on the tag, which took about 17 min on a fast network, or a run on a cloud VM.
- Or define a smoke tier, one lifecycle test per lane, for routine `ci-e2e`, and run the full suite only at release.

#### P16. Warm-up script (low cost)

Add one script that fills the per-worker Poetry caches and pulls the base images. Run it before a release check or off-hours, so the gated runs start warm.

## 6. Interaction with SA597 and the v90 release

- SA597's acceptance needs two consecutive green unscoped `ci-e2e` runs on the merged `v90` tip. Run 1 was red (CLI: Docker Hub IPv6) and run 2 was red (core: 3 × `poetry install` 600 s timeouts; CLI: 3 × Docker Hub timeouts). **Acceptance is not met.**
- The core failures in run 2 are not the original SA597 race symptoms (`Item does not exist!`, `Cannot install django.`). They are download stalls, and the cold per-run cache that SA597 introduced makes them more likely.
- Options for the release path, to decide outside this doc:
  - Rerun on a healthier network window.
  - Fold P1 (warm isolated cache) into SA597 as the measured follow-up its plan allows.
  - Accept network-caused red with an explicit rerun policy.

Update 2026-12-04, after runs 3 to 6:

- Runs 3 and 5 are both green on `7a3010c74`. It is the same code as the current tip, because `5a7d09bca` changed only this doc.
- Run 4, between them, is red in the static stage on an unrelated flaky unit test: `scripts/test_provision_ci_postgres.py::test_immediate_children_preserve_status_and_cleanup[success]` ("cannot verify the process group of a live child"). Acceptance counts as met only if run 4 is set aside as an unrelated flake.
- Run 6 does not count, because the machine suspended in the middle of it (see §9).
- Run 7 started 2026-12-04 08:05. If it is green, it is a clean second green after run 5.

## 7. Open decisions

- **D1.** Is the target a faster run, a more reliable run, or both? Most options help both. P3 trades speed for more failures on short blips.
- **D2.** Which P1 variant: seed-and-copy, persistent per-worker caches, or a local wheelhouse? Should it land in SA597 (pre-release) or wait for the post-v90 ticket?
- **D3.** Is the Dockerfile caching work (P2) a test-speed item or a product item? It changes generated output, so it may deserve its own product ticket with a release note.
- **D4.** Should the E2E lanes fail fast (P3), with a separate retry policy?
- **D5.** Should projects be shared in read-only test classes (P4), and should mocked tests move out of the `e2e` mark?
- **D6.** What wall-time target counts as done, for example under 25 minutes on a healthy network for the full unscoped run?
- **D7.** Should the run include a pre-flight network check (P5)?
- **D8.** Are local mirrors (P9) acceptable as a local-only dependency of the E2E lanes, with a fallback to direct network access?
- **D9.** Should the release gate accept a GitHub or cloud E2E run instead of a home-network run, or should routine `ci-e2e` run a smoke tier (P15)?
- **D10.** Should network-dependent tests fail instead of skip in release runs? Today an npm probe timeout skips the test, so a degraded network can produce a green run with tests that never ran (§9).

## 8. Suggested order

1. P0 (measure). Then one healthy-network run to get a baseline.
2. P1 (warm isolated cache) and P5 (pre-flight and pre-pull): cheapest and biggest effect.
3. P3 (fail fast in tests) and P4 (shared read-only projects, move mocked tests).
4. P2 (Dockerfile caching), as its own product ticket.
5. P6 (rebalance), only if P0 data still shows an idle tail on some workers.

Revised after P0 and P1b landed (`69f74b165`). Earlier items keep their place unless named here:

1. P8 (split the long scopes): the measured long pole, and low cost.
2. P12 (per-test ceiling), P13 (host network fixes) and P14 (stream lane output): cheap.
3. P9 (local mirrors), or P10 and P11 if mirrors are rejected (D8).
4. P15 is a policy decision that can be taken at any point (D9).

Superseded by the tracks in §10.

## 9. Results after P0 and P1b (runs 3 to 6, 2026-12-03/04)

### Run 6 is not valid evidence

- The system suspended at 22:04:47 and resumed at 07:55:59 (`journalctl`). The heartbeat jumps from `12m00s` to `10h04m`.
- Suspend takes the network down. Every problem in run 6 is a network problem:
  - 3 CLI failures: two on the Docker Hub IPv6 `network is unreachable` lookup of `docker/dockerfile:1`, and one frontend container exit during pnpm install.
  - 11 skipped tests (5 core, 6 CLI), all `npm registry probe timed out` (`test_e2e_full_workflow.py:1539`, `test_react_theme_e2e.py:440`).
- The core lane's 769 s looks faster than it was: 5 tests skipped, and pytest's monotonic clock probably does not count the time asleep.
- Keep the machine awake during gated runs, for example with `systemd-inhibit`.

### Core lane: C2 is fixed

Lane time:

- Run 1 (before P1b, concurrent with CLI): 837 s.
- Run 3 (after, caches filling for the first time, `-n 3`): 1335 s.
- Run 5 (after, warm caches, `-n 4`): **1065 s, 42 passed.**

The four ~550 s tests named in the brainstorm:

- Run 3: 550 to 575 s each.
- Run 5: the two `test_complete_project_lifecycle` tests 41 s and 39 s, `test_embedded_auth_module_boots_and_serves_login` 31 s. About 14× faster.
- `test_backend_image_reuse_and_warm_build` got slower, **964 s**, and is now the core lane's long pole. That is a Docker build cost (C3), not Poetry.

### CLI lane: unchanged

- Run 1: 1527 s (1 failed). Run 3: 1884 s. Run 5: 1841 s.
- Run 5 confirms C5: the `TestDevelopmentCommandsE2E` tests add up to about 1,800 s on one worker, which is roughly the whole lane.
- The other long tests are Docker builds (C3): `test_installed_wheel_plan_apply_up_all_modules` 917 s and `test_apply_with_docker_runs_migrations_in_container` 543 s.

### Whole run

Runs 3 and 5 each took about 48 minutes from start to end, with about 31 minutes in the E2E stage. The E2E stage is still bounded by the CLI lane.

### Status per cause

- **C1** (one project and install per test): open.
- **C2** (cold Poetry cache): fixed by P1b.
- **C3** (Dockerfile caching, `# syntax=` lookup): open, and now the main per-test cost. The Docker Hub frontend lookup failed again in run 6, the third run where it failed.
- **C4** (stacked retries): open.
- **C5** (`loadscope` imbalance): open, confirmed by measurement.
- **C6** (shared resources): unchanged.
- **C7** (measurement): partly fixed. `--durations` runs (P0). Lane output is still buffered (P14).
- **New: network-dependent tests skip silently.** The npm probe turns a network outage into a pass with skips. In a release gate, a green run can hide tests that never ran (D10).

## 10. Effort and split of the pending work

Sizes: XS under an hour, S half a day, M one to two days, L more. Each item also needs one or two full `ci-e2e` runs (about 50 minutes each) to check it.

### Effort per item

Quick wins:

- **P12, per-test ceiling (XS).** `pytest-timeout` is already a dependency (`pyproject.toml:40`). Add `--timeout=900` to the lane command (`pytest_cmd` in `scripts/test_e2e.sh`).
- **P13, prefer IPv4 (XS, no code).** `/etc/gai.conf` or Docker's `daemon.json`. Needs sudo.
- **P8, split the long scopes (S).** Cheaper than first assumed: `TestDevelopmentCommandsE2E` already gives each test its own Docker namespace (`per_node_docker_namespace` in `test_e2e_development_workflow.py`), not one per class. Switching `--dist loadscope` to `load` or `worksteal` may be enough. The core lane's class-scoped fixtures still need checking.
- **D10, npm skip policy (XS code, needs a decision).**

Small:

- **P14, stream lane output (S).** Reworks the buffering in `test_e2e.sh`.
- **P5, pre-flight check and image pre-pull (S).** Also `test_e2e.sh`.
- **P16, warm-up script (S).**

Medium:

- **P2a, P2b, P2d, Dockerfile changes (S to M, product change).** Remove `# syntax=`, add BuildKit cache mounts, build pnpm into the image. All in `Dockerfile.j2` (242 lines), plus the template tests (`test_templates_project_files.py`, `test_templates_devops.py`, `test_generated_production_contract.py`) and a release note.
- **P4 and P10, share read-only projects and installs (M).** Touches three large test files (about 900 to 2,600 lines each), and moves the mocked tests out of the E2E lanes.
- **P9, local mirrors (M).** Mostly local service setup, plus a small hook in `test_e2e.sh`.

Large:

- **P2c, install dependencies before `COPY . .` (M to L).** Embedded-module path dependencies make it tricky. It is the real fix for the 964 s and 917 s Docker tests.

Drop or defer:

- **P3:** mostly covered by P12.
- **P11:** not needed if P2 lands.
- **P6:** replaced by P8.

### Split by files touched

1. **Track A, test runner (`scripts/test_e2e.sh`):** P8, P12, P14, P5. One ticket, because they edit the same file. Do it first: it is the largest measured gain and makes later measurements clearer.
2. **Track B, generated Dockerfile (product):** P2a, P2b, P2d as one ticket. P2c as a later ticket of its own.
3. **Track C, test fixtures:** P4, P10, moving the mocked tests out, and the D10 policy.
4. **Host, now:** P13, and keeping the machine awake during runs.
5. **Policy, no code:** P15 and P9 (D8, D9).

### Parallelism

- The code can be written in parallel: tracks A, B and C in separate worktrees.
- The full check runs should not overlap. They share one Docker daemon, disk and network (C6), so parallel runs slow each other down and muddy the timings. Check and merge one at a time, in the order A, C, B.
- Estimate: about 3 to 5 working days of implementation. Most of the calendar time goes to about 6 to 8 full runs. Track A alone should take the CLI lane from about 31 minutes to roughly 15 to 20.

## Appendix: raw evidence

- Run logs (outside the repo): `~/qs-evidence/sa597/ci-e2e-1.log`, `ci-e2e-2.log`, `diag-base{1..3}.log`, `diag-simp{1..6}.log`.
- Run 1: E2E stage about 25.5 min. Core `42 passed in 836.67s`. CLI `1 failed, 56 passed in 1527.31s`.
- Run 2: E2E stage about 61 min. Core `5 failed, 36 passed, 1 skipped in 2360.34s`. CLI `3 failed, 54 passed in 3654.57s`.
- Run 2 failure causes:
  - Core: `poetry install timed out after 600 s` (TestFullE2EWorkflow lifecycle, TestModuleEmbedE2E lifecycle, embedded auth smoke); frontend container `exited (1)` after repeated pnpm install attempts (no-cleanup probe); `No such container` (image reuse).
  - CLI: `failed to resolve source metadata for docker.io/docker/dockerfile:1 … i/o timeout` (`test_up_down_lifecycle`, `test_up_with_build_flag`, `test_up_reconciles_own_running_backend`).
- Host state during the CLI lane: load average 1.14 on 24 cores. `~/.cache/pypoetry` 6.5 GB. Docker build cache 7.4 GB.
- Runs 3 to 7: `ci-e2e-{3..7}.log`, each with a `.sha` file holding the commit it ran.
  - Run 3 (`7a3010c74`): green. Core `42 passed in 1335.37s` (`-n 3`). CLI `57 passed in 1883.91s`.
  - Run 4 (`7a3010c74`): red in the static stage, `1 failed, 3272 passed` (flaky `test_provision_ci_postgres.py` process-group test). The E2E stage did not run.
  - Run 5 (`7a3010c74`): green. Core `42 passed in 1065.49s`. CLI `57 passed in 1840.91s`.
  - Run 6 (`5a7d09bca`): suspended mid-run. Core `37 passed, 5 skipped in 768.87s`. CLI `3 failed, 48 passed, 6 skipped in 1282.56s`.
  - Run 7 (`5a7d09bca`): in progress at the time of writing.
