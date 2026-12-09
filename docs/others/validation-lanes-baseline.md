# Validation lanes: timing baseline and re-measure procedure

Status: baseline for Track 2 (roadmap tickets SA605, SA607, SA609–SA615). Re-run the procedure in
§5 after those tickets land and add the new numbers as a dated section; do not overwrite §2–§3.

Evidence date: 2026-12-07. Branch `v90` at `77a076d4e`. Machine: 24 cores, about 31 GB RAM, 11–16 GB
available, load average between 0.9 and 7 during the runs (other worktrees idle). `make check` was
measured separately in SA603/SA604 (468 s after SA604). The e2e lane's network-side causes are
analysed in [e2e-performance-analysis.md](e2e-performance-analysis.md); its P8 ("split the long
scopes") is SA612 here.

## 1. Summary

- A green unscoped `make ci-e2e` took **1864 s (31 min)**. The e2e stage is 1223 s of it, and one CLI
  class that `--dist loadscope` keeps on one worker is the whole CLI lane.
- `make ci` without e2e is about 13 minutes stage by stage, and three of four full runs failed on
  scanner downloads (Trivy, gitleaks, actionlint) before reaching coverage.
- `make release-gate` is about 39 minutes, of which 608 s is the module seal check running twelve
  serial `git subtree split`s.
- `make quality` is 28 s and already runs inside the static fan-out: no ticket.

## 2. Timings

All times are wall seconds. Logs named in brackets are in the raw-log folder (§6).

### `make ci-e2e`, green end to end [ci-e2e-full3.log]

Start load 0.88, end 4.95; 13.3 GB available at start.

| Stage | Time |
|---|---|
| install + static | 125 (slowest gate `check-gate-suites` 119) |
| coverage | 356 (core+cli phase 251) |
| integration | 144 (orgs 141, backups 83) |
| e2e | 1223 (CLI lane 1221, Core lane 496; 3 workers per lane) |
| bypass-RLS | 15 |
| **total** | **1864** |

### `make ci`, each stage alone [ci-coverage, ci-integration, ci-e2e-stage, ci-static]

Every `make ci` invocation, partial or not, first runs the `test-ci-local-parallel` prerequisite:
55.5, 57.8 and 52.5 s in three runs. The times below exclude it.

| Stage | Time | Breakdown |
|---|---|---|
| static | 203 | stretched by two scanner downloads timing out at 180 s |
| coverage | 382 | core+cli 274 · UI 4 · backups 88 (serial) · combine/report ~10 |
| integration | 158 | orgs 151 · backups 100 · billing 70 · crm 65 · blog 39 · rest < 26 |
| e2e | 1450 | CLI lane 1443 · Core lane 761 (2 workers per lane at 11 GB) |

Static gates in the green run's fan-out [static-gates3.txt]: `check-gate-suites` 119,
`check-project-contract-vintage` 77, `check-module-conventions` 75, `check-core-compat` 73.

### Per-file sums (`PYTEST_ADDOPTS=--durations=0`)

Coverage core+cli phase (9918 tests, 274 s, 13 workers, `--dist loadfile`):

| File | Sum | Tests | Slowest |
|---|---|---|---|
| `quickscale_cli/tests/test_website_migration_iterate.py` | 265.0 | 174 | 3.6 |
| `quickscale_core/tests/test_generator/test_templates.py` | 198.5 | 308 | 4.1 |
| `quickscale_core/tests/test_react_theme_integration.py` | 66.9 | 52 | 6.3 |
| `quickscale_cli/tests/test_website_migration_design_layer.py` | 58.5 | 28 | 3.2 |

E2E (`--dist loadscope`): `TestDevelopmentCommandsE2E` summed 1418.4 s of a 1443.0 s CLI lane
(2 workers), and 1193.2 s of 1220.8 s in the green run (3 workers). Slowest tests:
`test_installed_wheel_plan_apply_up_all_modules` 396, `test_backend_image_reuse_and_warm_build` 382,
`test_apply_with_docker_runs_migrations_in_container` 375,
`test_option_change_apply_reconciles_running_backend` 260,
`test_all_module_initial_migrations_apply_from_embedded_sources` 238 (38 s when run alone).

Orgs integration (1500 tests, 151 s, one process): 147 s over 39 files, largest
`tests/test_views.py` 21.7 s.

### `make quality` [quality.log, quality-parts.log]

28.2 s in all: `analyze_complexity` 11.3, `analyze_duplication` 10.7 (two pylint passes),
`analyze_dead_code` 2.6, `analyze_large_files` 0.9, module discovery 0.05.

### `make release-gate` pieces [rg-*.log]

| Step | Time |
|---|---|
| `release-check-module-seals` | 608 (one subtree split 47.9) |
| migration topology test | 3 |
| all-module initial migrations test | 38 |
| `test-integration` | ~158 |
| `typecheck` | 9 |
| `ui-snapshots` | 23 |
| `test-e2e` | ~1450 |
| `quality` | 28 |
| **estimated total** | **~2316** |

With `SKIP_STEPS_COVERED_BY_CI_E2E=1` it is seals + topology + initial migrations + ui-snapshots,
about 672 s, 90% of it the seal check. The initial-migrations test runs twice in a full gate: as its
own step and inside `test-e2e`.

## 3. Findings and tickets

1. **Scanner downloads are the static stage's single point of failure** (SA605, extended). One
   Trivy tarball took 28.9 s alone; under the fan-out two concurrent fetches hit the 180 s read
   timeout (`scripts/_security_gates_trivy.py:84`) in two runs, and a DNS failure broke Trivy,
   gitleaks and actionlint together in a third.
2. **`make ci` re-runs its own harness suite serially** (SA609). `ci: test-ci-local-parallel`
   (`Makefile:1581`) costs 55 s per invocation; `check-gate-suites` (`Makefile:1221`) runs the same
   file again, and the `coverage-policy` and `worker-pool` static workers re-run three
   more files that `check-gate-suites` already covers.
3. **The seal check needs no subtree split** (SA611). Freshness compares trees only
    (`scripts/_publish_module_status.py:136-142`), and the split's tree equals `HEAD:<module path>`
    (storage: both `6da66870ae4d`).
4. **Two unit test files are pinned by `loadfile`** (SA610; SA607 amended to depend on the
   re-measure).
5. **One E2E class is the CLI lane** (SA612). Its tests are independent: function-scoped
   `test_project` and a Docker namespace per node.
6. **`test-cov` runs its phases one after another for no data reason** (SA613): each already has
   its own `COVERAGE_FILE`.
7. **Orgs bounds the integration stage** (SA614); backups cannot use xdist because its settings pin
   the test database name (`quickscale_modules/backups/tests/settings.py:75`).
8. **Coverage and integration cannot overlap yet** (SA615): both run the backups suite (536 tests,
   88 s and 100 s) against the same database.
9. **Quality analyzers**: running them at once would save about 15 s off the critical path; no
   ticket.

Open decision: `release-gate` is serial and stops at the first failing step. Running its
independent steps at once would report every failure instead. Recommendation: keep it serial until
SA611 and SA612 land, then re-measure.

## 4. What to compare after the tickets

| Measure | Baseline | Expected after |
|---|---|---|
| `make ci` prerequisite | 55 | ≤ 10 (SA609) |
| coverage core+cli phase | 274 | about the largest remaining file (SA610) |
| coverage stage | 382 | ≈ phase 1 + combine (SA613) |
| integration stage | 158 | ≈ backups, ~100 (SA614) |
| coverage + integration | 540 | ≈ the longer of the two (SA615) |
| CLI e2e lane, 2 workers | 1443 | ≤ 1000 (SA612) |
| `release-check-module-seals` | 608 | < 10 (SA611) |
| full `make ci-e2e` | 1864 | re-measure |
| full `make ci` green without retries | 1 of 4 | 4 of 4 (SA605) |

## 5. Re-measure procedure

Run from the repository root with the machine otherwise idle; record `uptime` and `free -g` next to
every timing, and the xdist worker counts (`grep -o -- '-n [0-9]* --dist' <log>`), because both the
unit and e2e worker defaults follow available memory.

1. Time each stage alone, writing logs outside the repository:
   `PYTEST_ADDOPTS=--durations=0 make ci ONLY=coverage` (then `integration`), `make ci ONLY=e2e`
   (the E2E runner ignores `PYTEST_ADDOPTS`; its lane logs carry the supported
   `--durations=30 --durations-min=5` output, a slowest-first list with a 5 s floor), and
   `make test-bypassrls`, `make quality`, `make release-check-module-seals`, `make ui-snapshots`,
   `make typecheck`, the two `release-gate` pytest steps, `make ci ONLY=static`.
2. Run one full `make ci-e2e`.
3. Prefix every output line with an epoch timestamp so stage boundaries can be read from the log.
   With mawk the filter must be unbuffered: `mawk -W interactive '{ print strftime("%s"), $0; fflush() }'`.
   The overlapped coverage and integration stages print both stage headings before either worker
   starts and replay both owned logs after both joins, so the heading and replayed-log order is not
   an execution order. Time the pair from the first DB-stage heading to the post-join summary;
   individual stage durations come from step 1's standalone runs, because the overlapped run keeps
   only the pair's wall time and status artifacts.
4. Sum durations per file and compare each file's sum with its lane's wall time (script below).
   The E2E runner reports only the slowest 30 tests at 5 s and up, so treat its list as the lane's
   slow-test ranking rather than a complete per-file sum.
5. For per-gate static times, poll the fan-out's worker logs (`/tmp/tmp.*/log_<gate>`) every two
   seconds and record each log's first-seen time and last modification time.

Per-file duration sum used for §2:

```python
"""Sum pytest --durations lines per test file. usage: sumdur.py LOG [top]"""
import collections, re, sys
pat = re.compile(r"(\d+\.\d+)s (call|setup|teardown)\s+(\S+?)::")
tot, cnt, mx = collections.Counter(), collections.Counter(), collections.Counter()
for line in open(sys.argv[1], errors="replace"):
    if m := pat.search(line):
        d, f = float(m.group(1)), m.group(3)
        tot[f] += d; cnt[f] += 1; mx[f] = max(mx[f], d)
print(f"total recorded: {sum(tot.values()):.0f}s over {len(tot)} files")
for f, t in tot.most_common(int(sys.argv[2]) if len(sys.argv) > 2 else 15):
    print(f"{t:8.1f}s  n={cnt[f]:4d}  max={mx[f]:6.1f}s  {f}")
```

## 6. Raw material

The raw logs and the exact scripts used are outside the repository, in
`~/code/quickscale-lane-baseline-2026-12-07/` (`logs/`, `harness/chain.sh` runs §5 steps 1–2,
`harness/gatewatch.sh`, `harness/sumdur.py`). They are local to the machine that produced them; this
document holds every number the tickets rely on.

## 7. `loadfile` test-file split re-measure (2026-12-07)

Measured in the Track 4 worktree after the two `loadfile`-pinned files were split; §2–§3 stay as
the recorded baseline. Other worktrees ran suites during parts of the run, so the before/after
deltas, not the absolute values, are the comparison.

| Measure | Before | After |
|---|---|---|
| coverage core+cli phase (13 workers) | 263.88 s; 9,918 passed, 27 skipped; start load 2.62 | 124.55 s; 9,918 passed, 27 skipped; start load 5.27 |
| `make test-unit` core section | 186.50 s | 75.52 s |
| `make test-unit` cli section | 251.18 s | 143.39 s |

The unit rows ran `make test-unit SECTIONS="core cli"` through the per-section pools with
`PYTEST_XDIST_WORKERS=14` before (start load 2.16, 15 GB available) and 15 after (start load 11.50,
13 GB available); the default worker count follows available memory, so the unit rows are
directional, not a same-worker or same-load comparison. The phase rows ran 13 workers with
`--dist loadfile` (start loads 2.62 and 5.27; end loads 4.08 and 11.50). The session's
`--durations=0` logs are `before_phase.log`, `after_phase.log`, `before_unit.log` and
`final_unit.log`.

Per-file sums before the split, same command: `test_website_migration_iterate.py` 255.5 s and
`test_templates.py` 180.2 s. After the split, the largest split successor sums are
`test_templates_settings_runtime.py` 64.3, `test_website_migration_iterate_recovery_cleanup.py` 61.7,
`test_templates_project_files.py` 54.7 and `test_website_migration_iterate_recovery_stages.py`
52.6; no split successor exceeds the ~70 s target. The next pre-existing bound is
`test_react_theme_integration.py` (66.9 s in §2).

## 8. SA611 re-measurement (2026-12-07)

`make release-check-module-seals` took 1.69 s (2026-12-07, load 2.94/5.04/4.18, available memory
13 GB) with all twelve modules sealed and exit 0, after freshness began reading `HEAD:<module path>`
and the seal tags and split branches were resolved in one batched `ls-remote`. The baseline remains
608 s in §2.

## 9. SA612 re-measurement (2026-12-08)

`make test-e2e` with `_QS_E2E_XDIST_WORKERS=2` (2 workers per lane) on the track-4 worktree after
the CLI development-command class split: Core lane 42 passed in 1014.8 s, CLI lane 57 passed in
1578.0 s, and both lanes' labelled-scope cleanup completed with no Docker resources left behind.
Host load at start 6.58 / 12.03 / 10.49 and at end 3.04 / 3.62 / 7.39 (1/5/15-minute), 13–14 GB
available, swap free 0–1 GB; other worktrees ran suites during the run, so the absolute times are
not comparable with §2's load-under-7 baseline. The CLI lane's per-class sums were Workflow 1015 s,
ApplyAndBuild 950 s and ApplyAndLifecycle 476 s, with the installed-wheel file 376 s; the two
Docker-heavy tests took 602 s and 598 s against 172 s and 260 s in §2, which is the load's effect.
The split balances the three classes at this load; the two-worker critical path is the scope
distribution, not one pinned class. A first gate run exposed a Docker Hub DNS timeout in
`test_up_with_build_flag`; the test passed alone in 84.3 s and in the re-run, so it is a host
network flake, not a regression.

## 10. SA614 re-measurement (2026-12-08)

Orgs integration on `v90` at `a238e3fe4` before the change, through
`scripts/provision_ci_postgres.sh run --profile restricted` with `_QS_TEST_MODULE=orgs`:
1,505 passed in 148.8 s serial versus 44.0 s with `-n 4 --dist loadfile`; both runs recorded
93.83% orgs coverage. The ticket's 93.76% predates the orgs admin change on the base, which added
five tests, so the same-tree serial/parallel pair is the comparison.

After the change, `make test-integration` on the merged tree (start load 9.61/9.69/7.81, 13 GB
available) took 97 s wall (14:58:10–14:59:47): orgs 1,505 passed in 45.0 s with
`-n 4 --dist loadfile`, backups 536 passed in 89.5 s, and every other module stayed at one worker.
Backups is now the stage's bound, down from the §2 158 s whose orgs row was 151.1 s. The declaration
is `orgs = 4` in `scripts/integration_workers.toml`; the module's four worker databases are created
and dropped by the restricted `quickscale_test_role` (`LOGIN CREATEDB NOINHERIT NOBYPASSRLS
NOSUPERUSER`), and the RLS and GUC-priming tests pass per worker. A teardown can still warn that a
worker database is in use when a threaded test holds a session; the run passes and the roadmap
records it as a pending lead.

The merged `make ci` static fan-out passed 20 of 21 gates and stopped on the §2-preexisting
very-large-file quality findings (`runtime/settings.py` 821, `orgs/admin.py` 810); `make release-gate`
ran seals, migration topology, the generated-project proof, integration, typecheck, UI snapshots and
E2E green before the same quality gate. The coverage policy measured 93.91% (all 309 files above
80%), but the core + CLI coverage phase failed on a port-8000 collision with another session's
`bap-web-parity` container in the untouched
`quickscale_cli/tests/utils/test_compose_namespace_recovery.py::test_startup_binding_survives_parent_exit_under_a_changed_namespace`;
the policy check itself passed.

## 11. SA615 re-measurement (2026-12-09)

Measured on the SA615 tree (`v90` tip `cad4d274b` plus the overlap delta; 24 cores, about 31 GB RAM,
12–13 GB available, end-of-run load 10.0/9.9/7.0 for the overlapped pair and 7.3/9.3/7.4 for the
serial pair). Other worktrees ran suites and a bap-web stack served during the runs, so the absolute
times are directional, as §2's comparison is load-sensitive.

The overlapped pair ran `make ci ONLY=coverage,integration` (the DB-only fallback the pre-existing
static quality reds require) in 170 s wall including the provisioner's PostgreSQL lifecycle:
coverage phase 1 (core + CLI) 150.7 s with 9,930 passed, 27 skipped and the pre-existing
`decisions.md` doc-cap failure; coverage phase 2 ran the backups suite once (536 passed, 1
deselected, 124.4 s); the integration stage overlapped it, recorded backups 93.68% from the
phase-2 handoff without a second backups worker, and passed every module at an overall mean of
95.59%. The pair is about 170 s against the §2 540 s serial baseline (coverage 382 + integration
158) and the §4 "≈ the longer of the two" expectation; the coverage phase is the longer lane.

The serial diagnostic `make ci ONLY=coverage,integration CI_PARALLEL=0`, with the pre-existing red
tests deselected (the plain serial run stops at the `decisions.md` failure), ran green in 206 s
wall including the provisioner: coverage first (93.91%, 309 files) and then integration (95.59%,
backups 93.68% from the same handoff). The serial order and the single backups run hold.

A standalone `make test-integration` on the same tree (its own backups worker, no handoff) ran
green in 93 s and recorded the same backups 93.68% and overall mean 95.59%, so the handoff
preserves the standalone measurement rather than restating it.

| Measure | Baseline (§2/§4) | SA615 |
|---|---|---|
| coverage + integration, overlapped | 540 s serial (coverage 382 + integration 158); §4 expected ≈ the longer lane | 170 s wall (coverage phase 1 150.7 s; integration overlapped) |
| coverage + integration, serial | 540 s | 206 s wall (coverage 93.91% then integration 95.59%) |
| backups suite runs per `make ci` | 2 (coverage + integration) | 1 (coverage phase 2; integration reads the handoff) |
| coverage policy mean | 93.91% (§10) | 93.91% (309 files) |
| integration mean | 95.58% | 95.59% (handoff and standalone) |
| backups module mean | 93.68% | 93.68% (handoff and standalone) |

Pre-existing reds in these runs, both outside this delta and reproduced on the base: the
`decisions.md` 1000-line authoritative-doc cap (`test_doc_phrasing`) and the host's port-8000
collision lead; the port-8000 test passed in these two runs. The static quality gate's two
800+-line files stop the full `make ci` runs before the database stages, which is why the DB-only
fallback is the measured form.
