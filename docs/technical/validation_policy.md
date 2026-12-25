# Validation Policy (Authoritative)

> **Related docs**: [Decisions](decisions.md) | [Implementation Contract](implementation_contract.md)

This companion owns repository validation entrypoints, testing standards, coverage expectations, isolation rules, and E2E infrastructure guidance. [decisions.md](./decisions.md) remains the repository-wide tie-breaker for cross-cutting policy and prohibitions.

<a id="repository-command-reference"></a>
## Repository Command Reference

**Validation entrypoints:**
- Shared workflows run through repository `make` targets, never lower-level helper scripts directly.
- Use the narrowest relevant validation first, then widen only as needed.

**Shared commands:**
- `make bootstrap` - Full repository bootstrap after Poetry is available.
- `make setup` - Install repository dependencies without rerunning bootstrap checks.
- `make lint` - Shared lint-check entrypoint.
- `make format` - Shared formatting entrypoint.
- `make test` - Shared unit and integration test entrypoint.
- `make test-unit` - Shared unit-only entrypoint with section and module scoping. The core, CLI and UI sections run as concurrent worker pools under the default fan-out; focused `K=`/`ARGS=`, `PYTEST_XDIST_WORKERS=0` and single-section runs stay sequential.
- `make check` - Pre-push gate: lint, typecheck and unit tests (the three unit sections run concurrently), with every repository gate running concurrently in the background (one worker per gate, logs replayed in registry order, every failing gate reported). `CHECK_PARALLEL=0` runs the gates serially after the unit tests.
- `make check-change [T=<path-or-node>]` - Change tier: the change-aware selection (`make check-fast`), plus one focused pytest node over the named path-or-node when `T=` is given. See [Validation Tiers](#validation-tiers).
- `make check-task [SECTIONS=...] [MODULE=...]` - Task tier: detected per-section unit runs and per-module integration suites; a repository gate match runs a scoped `make check` instead of the standalone unit dispatch while touched-module integration still runs, and a full-set, unplaced-path or suite-less fallback runs plain `make check`; explicit `SECTIONS=`/`MODULE=` replace detection. See [Validation Tiers](#validation-tiers).
- `make check-release` - Release tier: the VERSION parity preflight, then every hosted `verify.yml` lane locally except the publish-only seal lane; a green hosted `verify.yml` run on the `develop` push finishes the tier. It is the single local pre-push validation command. See [Validation Tiers](#validation-tiers).
- `make check-fast` - Change-aware inner-loop selection: lint, typecheck and unit tests for the sections a changed path touches, plus the registry gates whose `trigger_inputs` match. A change to the gate registry, the `Makefile`, `scripts/gates.mk` or an unplaced path, a detached HEAD or a missing Git repository runs the full local set; `CHECK_FAST_BASE_REF=<ref>` overrides the range base. It prints every skipped gate and is never a substitute for `make check`; `QUIET=1` captures successful lint, typecheck and unit output while the plan and skipped gates stay visible.
- `make test-integration` - Shared integration-test entrypoint for module suites through the owned PostgreSQL 18 lifecycle and its NOBYPASSRLS role. When `make ci` selects both database stages, it skips its backups worker and rebuilds that module's mean and per-file floor from the coverage stage's phase-2 data, so the backups suite runs once; a single-stage `make ci ONLY=integration` or a standalone run keeps its own backups worker.
- `make test-cov` - Combined coverage path (core + CLI + UI kit + optional backups module) with dual-threshold enforcement; the measurement phases run concurrently with isolated coverage files. The backups phase also measures the backups module itself, and the combined report omits module paths; when `make ci` selects both database stages, the integration stage reuses that phase-2 measurement.
- `make ci` - Local-CI parity: install, static gates, then coverage and integration. When both database stages are selected they overlap after the static stage and share the machine's worker budget; `CI_PARALLEL=0` keeps the old serial order, and a host too small for even the smallest concurrent lanes keeps that order with the same single backups handoff. The backups suite runs once, in the coverage stage. It is the local-CI stage component the tier targets run, not a tier command.
- `make ci-handoff-retry` - Re-run the overlapped coverage/integration pair and report only the integration stage's own status. The recorded integration-stage fallback invokes `scripts/ci_handoff_retry.sh` directly, so an interrupted pair's status reaches `make retry` without passing through a nested Make; the target remains the human entry point.
- `make test-e2e` - End-to-end validation with PostgreSQL and browser automation.
- `make retry` - Re-run the tests and stage fallbacks recorded as failing across stages; `make retry-show` prints those commands without running them.
- `make ci-e2e` - Local CI-parity validation including E2E and the dedicated BYPASSRLS lane; a lower-level component, not a tier command. The release tier's `make check-release` covers the E2E and privileged lanes through the hosted-step lane set.
- `make ci-github` - The full pre-release lane driver (a lower-level component, not a tier command; `make check-release` runs its release mode): every `verify.yml` check as independent lanes, so a failure in one lane never hides another lane's result: `make ci`'s stages split in two, the `static` lane (install and the static fan-out with the vintage and quality gates, run without PostgreSQL so a provisioning failure cannot hide a lint failure; its gates run concurrently, are joined, and report every failing gate, and a failed install stops later stages) and the `database` lane (coverage and integration under the restricted profile, overlapped and joined with each stage reporting its own result), while the summary names the stages a lane did not reach; then every other hosted step, each run regardless: the standalone backups suite (the hosted `backups-validation` command, under the restricted profile because local runs offer no backups profile), commit testimony over the commits `origin/main` lacks (set `TESTIMONY_BASE_REF` to a hosted run's base, the push's previous head or the pull request's base branch, to replay that run's range; an empty range is warned about, and a recorded replay keeps the resolved base), gate-parity, the stale sub-package venv check, frontend proof, UI snapshots, the standalone unit run, the ready-module contract, isolation conformance, BYPASSRLS, E2E, the release-candidate build and installed-candidate smoke on a scratch copy of the tree, and the generated-project Docker build; module seals run only when HEAD is a tag, as on hosted CI. Like hosted CI it requires the rendered frontend lint (`_QS_REQUIRE_FRONTEND_LINT=1`) and a working browser (`_QS_REQUIRE_BROWSER=1`: a failed `playwright install` or a Chromium that cannot launch fails E2E instead of skipping it), and it warns where the local Python, Poetry, Node.js or pnpm differ from the workflow's pins. A lane that passes clears its retry records. A lane that fails keeps what it recorded in that run, drops the records an earlier run left for it, and records its own replay when it recorded nothing: a hosted step records `hosted-<step>` (its nested make targets do not record), the `database` lane keeps its focused coverage and integration records (recording `ci-database` only when it failed without recording), and the `static` lane records `ci-static`. An interrupted run restores the records the interrupted lane started from. It is always a full run: `make ci-github` refuses the scoping variables `ONLY`, `FROM`, `SKIP_INSTALL`, `K`, `ARGS`, `SECTIONS`, `SECTION` and `MODULE`, from the command line or the environment, and section flags such as `-- --core`, with exit 2, because a command-line assignment would otherwise reach every nested make through `MAKEFLAGS`; the driver and each lane `make retry` replays refuse them too. `scripts/test_ci_github.py` fails when a `verify.yml` job or any job's command has no local lane. It cannot reproduce the hosted runner's size, load, fresh images or network, so the hosted run stays the release evidence.
- `make version-check` - Verify `VERSION` parity across the versioned packages.
- `make check-commit-testimony` - Require each behavioural control commit to carry a vNN roadmap reference, bare (`v88`) or dotted (`v0.88.0`). Merge commits are exempt. Authorship-time enforcement is the `commit-msg` hook from `poetry run pre-commit install`; this target re-checks a range and is a hosted gate, not part of the local static fan-out.
- `make check-gate-suites` - Run every `scripts/test_*.py` suite with pytest's cache provider and product coverage disabled. It is the local CI fan-out's single execution of the harness suites: `make ci` runs `scripts/test_ci_local_parallel.py`, `scripts/test_ci_coverage_policy.py`, `scripts/test_integration_worker_pool.py` and `scripts/test_e2e_parallel.py` only here, while the standalone `make test-ci-local-parallel`, `make test-cov-policy` and `make test-integration-worker-pool` targets remain.
- `make check-dependency-vulnerabilities` - Run the blocking Trivy v0.74.0 scan of the root and `quickscale_core` Poetry lockfiles plus the generated-project Dockerfile misconfiguration scan.
- `make check-security-static-analysis` - Run the blocking focused Bandit 1.9.4 source scan.
- `make check-website-migration-smoke` - Exercise fresh-first website migration compatibility on isolated generated fixtures.
- `make check-generated-deploy-posture` - Run Django's deployment checks on a freshly generated project in both forwarding cells and fail on a new warning.
- `make check-security-negative-probes` - Prove the dependency, static-analysis, and Dockerfile-misconfiguration gates still fail closed on known-bad inputs (alias: `make security-negative-probes`).
- `make check-generated-workflow-lint` - Render a fresh generated project and lint every emitted workflow with the pinned actionlint release.
- `make check-migration-hashes` - Verify `scripts/migration_hashes.json` matches every shipped module migration file.
- `make check-secret-scanning` - Scan the working tree and every commit reachable from `HEAD` for committed secrets, adjudicating the expiring ledger and structural path exclusions.
- `make isolation-conformance` - Run the PostgreSQL isolation-conformance suites through the repository-owned runner.
- `make check-module-conventions` - Run the rule 40 Module Conventions conformance check over every module manifest and source tree, recording the rules whose convention ticket has not landed.
- `make publish-module MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>` - Maintainer helper for split-branch publishing with force-with-lease safety. Each mutable split-branch update requires a freshly observed exact 40-hex remote SHA. The accepted exact-SHA contract forbids `ABSENT`; it is not a valid input. The ordered release sequence that invokes it, and the pre-publish quality gate, live in [publish_procedure.md](publish_procedure.md).

**Assistant guidance:**
- Use `make lint` and `make format` for repo-wide lint and format guidance.
- Select the validation tier target below rather than defaulting to the widest command; `make test` is a lower-level test entrypoint, never the per-change check.
- Scope a run with the target's own variables rather than hand-rolling a pytest invocation: `K=<expr>` narrows by keyword, `ARGS=<flags>` forwards raw pytest flags, and both compose with `SECTIONS=`/`MODULE=`. See [Scoping and Rerun Variables](#scoping-and-rerun-variables).
- `make ci ONLY=`/`FROM=`/`SKIP_INSTALL=` re-runs part of the local CI pipeline while iterating on a failure. **A partial run never satisfies the `release` tier** — it announces itself as `PARTIAL CI — NOT a full pass` and the tier still owes a complete `make check-release`.
- Use `make check-release` as the single local pre-push filter for release-tier validation; the hosted `verify.yml` run on the `develop` push is the authoritative release evidence. While iterating on a failure, run `make retry` to replay only the failed lanes, then finish with one full `make check-release` on the final tree before pushing and confirming the hosted run.
- Use `make version-check` when verifying repository package-version parity.
- Use `make check-commit-testimony` to validate hosted-workflow, gate-registry, and provisioning-station commit testimony over the selected Git range.
- Use `make check-gate-suites` when validating the registry's complete `scripts/` conformance population; it is cache-free and does not contribute product coverage.
- Use `make isolation-conformance` when Docker, PostgreSQL 18 client tools, and Poetry dependencies are available. The target delegates to the owned isolation profile, which provisions scoped databases on a dynamic loopback endpoint; hosted service/lease behavior remains distinct.
- Do not invent or document nonexistent helper scripts such as `./scripts/test_all.sh`.

<a id="validation-tiers"></a>
## Validation Tiers

Validation depth is chosen by tier, not by habit. A tier bounds the obligation:
run the tier the current work owns and stop there.

| Tier | Applies to | Command |
|------|-----------|---------|
| `change` | one implementation phase, one correction, one edit session | `make check-change T=<path-or-node>` |
| `task` | a completed plan, a convergence pass, or a delta crossing a package or module boundary | `make check-task` |
| `release` | milestone or release closeout, version bump, shared build/CI/test infrastructure | `make check-release` — the local pre-push filter (VERSION parity plus every hosted lane except seals); a green hosted `verify.yml` run on the `develop` push is the authoritative release evidence and finishes the tier |

**Pick the tier, run its command once.** `make check-change` runs the
change-aware lint, typecheck, unit sections, matching registry gates and the
focused node. `make check-task` runs the detected sections' full unit suites and
the touched modules' integration suites; when a repository gate input matches,
it runs a scoped `make check` (lint, typecheck, unit and gates) instead of the
standalone unit dispatch while the touched modules' integration dispatch still
runs, and a full-set, unplaced-path or suite-less fallback runs plain `make
check`; lint and typecheck are omitted only when the task plan dispatches no
`make check` (a detected unit/integration-only plan), so run `make lint` and
`make typecheck` alongside `make check-task` for edits that need them.
`make check-task` stays required for a task-owned delta, and `make check-change`
is not a substitute for its full section suites. `make check-release` runs
VERSION parity and the release lane set (every hosted CI lane except the
publish-only seal-freshness step). Running a narrower target first and then a
wider one that repeats it is the duplication this policy exists to remove.

**Tier selection rules:**
- Default to `change`. Escalate to `task` when the delta crosses a package or
  module boundary, touches a file an earlier phase of the same plan already
  changed, or changes shared or generated surface.
- A generator-template change escalates to `task` plus the generated-project
  lane: the core suite's generated-project tests (`make test-unit -- --core`
  covers them) and, when the change touches the generated project's own tests,
  that project's pytest; plus the E2E specs the change touches. The full
  `make check-release` waits for the `release` tier.
- Escalate to `release` at milestone or release closeout (in the roadmap, the
  M5 gate tasks and the release task), on a version bump, and on any change to
  shared build, CI or test infrastructure (`Makefile`, `.github/workflows/`,
  `ci.yml.j2`, shared test harnesses). A roadmap task with other open items in
  its milestone is not a closeout: it closes at `task`, and its report names
  `release` as deferred to the milestone gate.
- **`release` is owned by the final gate, not an implementation phase.** When it
  applies, the hosted `verify.yml` run on the `develop` push of the merged release-branch tree after
  independent review is the authoritative release evidence, run by whoever closes
  the work (the Adaptive orchestrator's Final gate). The local `make check-release`
  command is the pre-push filter that earns that push. Implementation phases and
  review fixes validate at `change` or `task` and defer `release` to that gate by
  name.
- A green `change` tier is a complete obligation at that tier. Report every check
  deferred to a wider tier by naming that tier; a deferral with no named tier is
  an omission, not a tier choice.
- `make check-task` runs the touched sections' unit suites and the touched
  modules' integration suites, each with its own suite-level coverage thresholds.
  The combined coverage policy (`make test-cov` and the
  [coverage targets](#testing-standards) below) is part of the `release` tier's
  `make check-release` lane set. A `change`-tier run passes
  `-o addopts= --no-cov` so the package-level coverage addopts do not fail a
  scoped run — that is a scoping flag, never a way to avoid the threshold at the
  tier that owns it. `K=`/`ARGS=` apply those two flags for you and print
  `coverage gate disabled` so a scoped green is never read as a coverage pass;
  `make test-cov` deliberately accepts neither variable.
- **`QUIET=1` changes output only.** `make check QUIET=1` delegates its unit lane
  to the same `make test-unit` command as the non-quiet form, and
  `make test-cov QUIET=1` re-enters the full five-phase pipeline. Neither mode
  relaxes a coverage threshold, skips a phase, or runs a different gate; only
  the success output is captured. Hosted CI and the local lanes therefore share
  the same coverage commands.
- **A wider tier is never run to establish a baseline.** It runs when the delta
  reaches its surface. A pre-existing failure is discovered at the tier that
  reaches it, and no baseline run precedes implementation.

## Candidate review and integration

Develop in the assigned track worktree, never directly on the integration branch.
Independent tracks may implement concurrently; serialize integration and reconcile
shared closeout documents at merge time. A shared audit or changelog file alone
does not prohibit independent implementation. One reviewed delivery runs at a time
per worktree; grouped tickets retain their individual acceptance criteria.

1. Measure worktree divergence and working-tree status against the current
   integration branch. Sync and resolve conflicts in the worktree before final
   review. Confirm the relevant starting condition with focused inspection; do
   not run a wider validation tier solely to establish a baseline.
2. Declare the candidate's file scope, verification commands, expected exits and
   artifacts, and rollback. Materialize the complete base-to-tip patch for the
   reviewer, including required fixture context. Record base and tip identities
   and a clean `git status --porcelain` at the exact reviewed tip. Missing patch
   input or a reviewer non-return yields no grade.
3. Obtain independent review and the validation required at the
   [owning tier](#validation-tiers). Changed reviewed product bytes or validation
   inputs require renewed review and validation against the new binding. Reuse
   accepted evidence only while its candidate and input binding remains valid.
   Review and validation may proceed in the same maintainer session; a fresh
   root session is not a gate.
4. Keep documents that record a verdict outside its frozen product evidence.
   After the verdict, reconcile audit notes and status in a separate documentation
   commit within the same delivery. Review and validate that documentation delta;
   recording evidence does not invalidate the unchanged product candidate.
5. Merge the exact reviewed and validated product tip, followed by its reviewed
   documentation closeout. The order is one sequence: independent review and the owning
   local gate come first, then integration puts the tip on the release branch and the
   [`develop` push](publish_procedure.md#part-2--release-procedure) carries it to GitHub, and only
   then can a green hosted `verify.yml` run on the resulting `develop` merge commit serve as
   the release evidence before the release advances (stamping, sealing, tagging). Local logs
   are the pre-push filter, not the release verdict. If integration changes that binding, obtain the
   renewed evidence before completion. An explicitly authorized partial
   checkpoint remains open and clears no branch-state or release gate. Git-ref
   deliveries require a maintainer session with the necessary ref authority and
   credentials.

Do not deselect an integration-branch failure with `PYTEST_ADDOPTS`, `--deselect`,
or Makefile/CI changes to conceal a red gate. Assign one owning ticket, repair
within its authorized scope, and rerun. Other
tracks may continue implementation and unexcluded validation provisionally, but
no other ticket completes merge-back until the owning repair is green. Preserve
quality thresholds: `make quality` has no baseline; a function at CC >= 21, a
file at >= 800 lines, a duplication block of >= 20 similar lines, or a
100%-confidence dead-code finding fails the run, while the lower bands warn
and exit 0. Findings outside the delivery's scope receive their own ticket.

Long commands must produce durable logs and an actual completion exit code. Run
`make test` and `make quality` detached with `setsid`, write their exit status to a
file, and poll it. Never detach with `nohup`: its inherited ignored SIGHUP can
manufacture false failures in signal tests. Size budgets for the actual command
and parallelism. An interrupted run or missing exit status proves neither a pass
nor a product failure. Inspect logs and owned resources and complete required
cleanup. An unchanged candidate may be retried with its reason, logs, and attempt
recorded. Retain prior attempts as immutable evidence and give new attempts
distinct identifiers; a red result needs diagnosis and cannot be relabeled green.
Measured candidate bindings and run results belong in delivery and release evidence;
for a release branch the hosted `verify.yml` result on its `develop` push is that release evidence and the
local durable logs are its pre-push filter.
The roadmap states the required candidate and pending acceptance, without copying
transient tips or working-tree status.

The authorized roadmap simplification supersedes earlier one-run-only, no-retry,
and fresh-authority restrictions for verification within an already authorized
delivery. The recorded first replacement verdict is not an attempt
limit. Changed reviewed product bytes or validation inputs still require renewed
review and validation. This change grants no additional product scope or
deployment/publication authority.

### PostgreSQL routing and scheduling

Track 3 (W3) owns scheduling priority and the exclusive Docker-backed acceptance
slot. Coordinate these acceptance windows across tracks. Helper-routed local
`restricted`, `isolation`, and `bypassrls` profiles provision private ephemeral
PostgreSQL 18 containers, dynamic loopback ports, scoped databases, and validated
roles; they do not claim the standing `localhost:5432` service. In particular,
`make test` routes its integration leg — including a scoped
`make [MODULE=<name>] test -- --modules` run — through these profiles. Preserve
the distinction between private profile resources and deliberately shared endpoints.

When a strict acceptance window requires stopping the standing `pg18-af10`
container, Track 3 must restart it afterwards and restore the twelve
`test_quickscale_*` databases and `quickscale_test_role` ownership. Do not remove
the container or prune its volume. Private profiles clean up only their own
validated resources; preserve the runners' exact-scope cleanup contracts.

<a id="testing-standards"></a>
## Testing Standards

**Gate split** — the rule is authoritative in
[decisions.md §Unit/Integration Gate Split](./decisions.md#unitintegration-gate-split).

| Gate | Make target | Scope | Database | Role |
|------|-------------|-------|----------|------|
| Unit | `make test-unit` | `quickscale_core/tests`, `quickscale_cli/tests`, `quickscale_ui/tests` (DB-free, marked `not integration and not e2e and not browser`) | None | N/A |
| Integration | `make test-integration` | `quickscale_modules/*/tests` (PostgreSQL-required, marked `not e2e`) | Owned, dynamically scoped PostgreSQL 18 per-module test DB | `LOGIN CREATEDB NOINHERIT NOBYPASSRLS NOSUPERUSER` |

`make test` runs both gates sequentially as a combined check. A scoped
`make test -- --modules` run delegates its module section to the owned
integration runner, so it keeps the same PostgreSQL profile and coverage policy.

`make test-integration` reads per-module pytest-xdist worker counts from
`scripts/integration_workers.toml` and passes `-n <count> --dist loadfile` for
a declared module on an unfocused run; the orgs suite declares four workers and
every unlisted module runs one. A focused run (`K=`/`ARGS=` or a direct
`-- <args>` invocation) keeps the serial default so flags that xdist does not
accept, such as `-x` or `--pdb`, are not combined with it; an explicit `-n` in
those arguments still applies. The runner still captures each module worker's
output, so interactive debugging is not supported. Each
module keeps one `COVERAGE_FILE`, which pytest-cov combines across the module's
workers before the per-file floor and the module XML report read it. A module
whose test settings pin the test database name stays serial.

When `make ci` selects both database stages, the coverage stage's Phase 2 runs
the backups suite once and the integration runner skips its own backups worker;
it waits for that stage and rebuilds the module's mean and per-file floor from
the phase-2 data file, so the database is not dropped a second time and the
mean keeps the same module measurement. A single-stage `make ci
ONLY=integration` or a standalone `make test-integration` keeps its own
backups worker.

`make test-unit` runs the core, CLI and UI sections as concurrent worker pools
when the default xdist fan-out applies. Each section keeps its own
`COVERAGE_FILE` in a temporary directory and writes its HTML report to
`htmlcov_<section>/`, so concurrent coverage runs cannot erase or clobber each
other; its XML report still lands at `quickscale_<section>/coverage.xml`.
The concurrent runner stops a section after ten minutes without output and
names the last tests reported active by its workers. An idle timeout or
interruption prints the tail and retained path of each section log. Inspect
those logs before retrying; completed runs without an idle timeout still
discard the scratch logs after replay.
Focused runs, `PYTEST_XDIST_WORKERS=0` and single-section runs keep the
sequential path.

Every tenant module's suite defaults its database connection to the restricted
`quickscale_test_role`; an owned profile supplies that role, and a suite run
directly against a configured database can override it with
`QS_<MODULE>_DB_USER`.

**Coverage Targets:**
- 90% equal-weight package mean coverage plus 80% minimum per file for `quickscale_core`, `quickscale_cli`, `quickscale_ui`, modules, and themes.
- CI fails if the equal-weight package mean drops below 90% or any file falls below 80%.
- Coverage reports run on every CI build.
- Hosted CI uses `make test-unit UNIT_COVERAGE_REPORT_ONLY=1` for diagnostic reports, with the combined coverage path below owning their thresholds. Standalone `make test-unit` retains its package-level checks. `make test-integration` (via `scripts/test_integration.sh`) separately enforces module coverage. Non-quarantined integration suites enforce the normal dual overall and per-file thresholds. Quarantined suites are excluded from gate failure and from the overall mean; each quarantine entry is removed independently as its own owning ticket lands/completes — quarantine is per-entry, not held for a single simultaneous closeout across all entries.
- **Combined coverage path**: `make test-cov` aggregates coverage from core + CLI + UI kit unit tests and (when PostgreSQL is available) core and backups-module coverage from the backups suite into a single combined measurement. Its three measurement phases write isolated `COVERAGE_FILE`s under one temporary directory, so `scripts/run_coverage_phases.sh` runs them concurrently: Phase 1 gets one worker fewer than `PYTEST_XDIST_WORKERS` and the UI kit phase takes that worker (a budget of 1 leaves Phase 1 serial; `auto` leaves Phase 1 at pytest's auto count and forces the UI kit serial), the backups phase stays serial (its settings pin one test database), and the combine starts only after every phase joins. The combined report omits `quickscale_modules/*`, so its package set stays core, CLI and UI while the backups module measurement is available to the integration stage. The dual-threshold policy (90% equal-weight package mean, 80% per-file) is enforced via `scripts/check_coverage_policy.py`, which is invoked as Phase 4 of the `test-cov` recipe. Standalone `make test-cov` skips the backups module when PostgreSQL is unavailable. When `make ci` selects both database stages, coverage and integration overlap: the coverage stage owns the single backups run and the integration stage reuses its phase-2 data; a single-stage run keeps the standalone behavior.
- **Required-backups mode**: Set `REQUIRE_BACKUPS_COVERAGE=1` (e.g., `make test-cov REQUIRE_BACKUPS_COVERAGE=1`) to fail if PostgreSQL or the DR toolchain is not available, ensuring CI cannot silently skip backups-module coverage. This mode is used by `make ci` and `make ci-e2e` via `scripts/check_ci_locally.sh`, and by the hosted CI and publish workflows.
- **Quiet-mode parity**: `make check QUIET=1` runs the same unit command as `make check`, and `make test-cov QUIET=1` runs the same five-phase pipeline as `make test-cov`. `QUIET` captures output; it never disables the coverage policy helper, the per-file floor, or the package mean.
- **Unit-section isolation**: Concurrent unit sections write `COVERAGE_FILE` under a temporary directory and HTML reports to `htmlcov_<section>/`, so one section cannot erase another's data or clobber its report. The per-package thresholds, CI XML locations and `UNIT_COVERAGE_REPORT_ONLY=1` behavior are unchanged; the section logs replay in core, CLI, UI order.
- **Coverage policy helper**: `scripts/check_coverage_policy.py` is a standalone Python script that validates `coverage.json` output against the dual-threshold policy. It accepts `--mean-threshold` and `--per-file-threshold` overrides and exits with code 0 (pass), 1 (fail), or 2 (data error). Tests are in `scripts/test_ci_coverage_policy.py`.

**Test Requirements:**
- New features require tests.
- Bug fixes require regression tests.
- CLI changes require integration tests.
- Business logic requires unit tests.
- Critical paths require E2E tests.

**Test Stack:**
- `pytest` plus `pytest-django`.
- `factory_boy`.
- `pytest-cov`.
- GitHub Actions CI.

### Registered script-gate and isolation execution

The registry-derived local and hosted conformance flow is generated from
`scripts/gate_registry.json`; the table below is its current projection, and
the generated-wiring check fails when it or any other generated file is not current.
Every listed gate runs in each of its declared contexts.

<!-- BEGIN GENERATED: gate-registry-table -->
| Gate | Make target | Contexts | Local stage | Hosted job |
|---|---|---|---|---|
| `check-core-compat` | `make check-core-compat` | local-serial, local-parallel, hosted, publish | 3 | `module-core-compat` |
| `check-module-core-imports` | `make check-module-core-imports` | local-serial, local-parallel, hosted, publish | 4 | `module-core-import-linter` |
| `check-module-app-declaration` | `make check-module-app-declaration` | local-serial, local-parallel, hosted, publish | 6 | `module-app-declaration-gate` |
| `check-org-context-primitives` | `make check-org-context-primitives` | local-serial, local-parallel, hosted, publish | 6 | `org-context-primitives-gate` |
| `check-csrf-exempt` | `make check-csrf-exempt` | local-serial, local-parallel, hosted, publish | 7 | `csrf-exempt-gate` |
| `check-commit-testimony` | `make check-commit-testimony` | hosted | — | `commit-testimony-gate` |
| `check-project-contract-vintage` | `make check-project-contract-vintage` | local-serial, local-parallel, hosted, publish | 6 | `project-contract-vintage-gate` |
| `frontend-proof` | `make frontend-proof` | publish | — | — |
| `smoke-install` | `make smoke-install` | publish | — | — |
| `check-gate-suites` | `make check-gate-suites` | local-serial, local-parallel, hosted, publish | 7 | `check-gate-suites` |
| `check-dependency-vulnerabilities` | `make check-dependency-vulnerabilities` | local-serial, local-parallel, hosted, publish | 7 | `dependency-vulnerabilities-gate` |
| `check-security-static-analysis` | `make check-security-static-analysis` | local-serial, local-parallel, hosted, publish | 7 | `security-static-analysis-gate` |
| `check-website-migration-smoke` | `make check-website-migration-smoke` | local-serial, local-parallel, hosted, publish | 7 | `website-migration-smoke-gate` |
| `check-generated-deploy-posture` | `make check-generated-deploy-posture` | local-serial, local-parallel, hosted, publish | 7 | `generated-deploy-posture-gate` |
| `check-generated-project-automation` | `make check-generated-project-automation` | local-serial, local-parallel, hosted, publish | 7 | `generated-project-automation-gate` |
| `check-workflow-security` | `make check-workflow-security` | local-serial, local-parallel, hosted, publish | 7 | `workflow-security-gate` |
| `check-secret-scanning` | `make check-secret-scanning` | local-serial, local-parallel, hosted, publish | 7 | `secret-scanning-gate` |
| `check-module-conventions` | `make check-module-conventions` | local-serial, local-parallel, hosted, publish | 7 | `module-conventions-gate` |
| `check-split-facade-imports` | `make check-split-facade-imports` | local-serial, local-parallel, hosted, publish | 7 | `split-facade-gate` |
| `quality` | `make quality` | local-serial, local-parallel | 7 | — |
| `check-migration-freeze` | `make check-migration-freeze` | local-serial, local-parallel, hosted, publish | 7 | `migration-freeze-gate` |
| `check-security-negative-probes` | `make check-security-negative-probes` | local-serial, local-parallel, hosted, publish | 7 | `security-negative-probes-gate` |
| `check-generated-workflow-lint` | `make check-generated-workflow-lint` | local-serial, local-parallel, hosted, publish | 7 | `generated-workflow-lint-gate` |
| `check-migration-hashes` | `make check-migration-hashes` | local-serial, local-parallel, hosted, publish | 7 | `migration-hashes-gate` |
| `check-module-seals` | `make release-check-module-seals` | publish | — | — |
| `ui-snapshots` | `make ui-snapshots` | publish | — | — |
<!-- END GENERATED: gate-registry-table -->

`make check-gate-suites` is the owning execution context for all current
`scripts/test_*.py` suites. Run that target for reproduction instead of
expanding its recipe in prose; the target owns the worker and distribution
arguments in its `Makefile` recipe.

The scripts directory remains outside `.coveragerc`; the product coverage source list
and `fail_under = 90` are unchanged. Hosted membership is the registry's
`hosted` context as projected in the table above, and local membership is
the registry's `local-serial` and `local-parallel` contexts in the same
table. The remaining `verify.yml` jobs are the hand-owned jobs rationalized
in `scripts/_sync_ci_gate_catalog.py`. `isolation-conformance`
and the reusable `bypassrls` suite are hosted-unowned jobs: Make exposes both runners for local verification,
but local execution uses the owned PostgreSQL 18 lifecycle described by
`scripts/provision_ci_postgres.sh`: Docker allocates a dynamic loopback endpoint and
scoped databases, and each profile validates its declared database role before the runner starts.
Hosted execution consumes its separately provisioned service and lease; no pre-created
local host server or database set is implied by this target or policy.

Trivy is acquired on demand from the v0.74.0 release for Linux x86_64/arm64 or
macOS x86_64/arm64 and verified against the official release-manifest SHA-256
before extraction. Windows uses WSL and therefore the Linux asset. Unsupported
native hosts fail explicitly; there is no skip path. `check-generated-workflow-lint`
uses a matching actionlint 1.7.12 on `PATH` when present and otherwise acquires
the same checksum-pinned release archive; `check-secret-scanning` acquires
gitleaks 8.30.1 the same way.

Every verified release archive is reused from
`${XDG_CACHE_HOME:-~/.cache}/quickscale/tools/<program>-<version>/`: each run
re-verifies the pinned SHA-256, and one exclusive `flock` guards a missing or
mismatched archive while it downloads, so concurrent gate processes share one
download and a warm run needs no network. The `XDG_CACHE_HOME` override
applies only when it is an absolute path; otherwise both caches live under
`~/.cache`. Trivy keeps its vulnerability
database under `${XDG_CACHE_HOME:-~/.cache}/quickscale/trivy` behind an
explicit `--cache-dir`, a completion marker that keeps it fresh for 24 hours,
and one cache lock: vulnerability scans and probes hold that lock shared for
the whole scan and pass the descriptor to the scanner child, while the
`trivy fs --download-db-only` refresh holds it exclusively, so one refresh
serves every waiting scan. A cold vulnerability run needs network for the
database refresh and the pinned archives; a warm run reuses both caches.
Bandit and the committed gate/parity checks remain local.

**Secret scanning covers history.** `check-secret-scanning` runs gitleaks over
the working tree and every commit reachable from `HEAD`, so a credential deleted
from the tree stays visible. Structural exclusions (generated scratch trees and
non-source directories) live in `scripts/gitleaks.toml`; every value-level
exemption lives in `scripts/secret_scan_suppressions.json` with an owner, a
rationale, a decision reference, and an ISO expiry. An expired entry, an entry
that matches no finding, and a finding with no entry all fail the gate. A shallow
clone fails closed because `gitleaks git` would silently scan only the fetched
depth; fetch a full-history clone before running the gate locally.

**Generated Projects Include:**
- a sample `pytest-django` test demonstrating patterns
- `factory_boy` configuration for model factories
- `pytest.ini` test configuration
- `.github/workflows/ci.yml` for automated testing

### Test Isolation Policy

**Policy:**
- Never create test artifacts in the codebase directory.
- Always use isolated filesystems for tests that create files.
- CLI tests start from a temporary directory. Tests that need the checkout as
  their current directory declare `@pytest.mark.checkout_cwd`. The marker
  does not permit direct Git subprocess writes to the checkout; tests that
  launch an independent CLI or shell use a disposable project.
- File-generation tests use `pytest.tmp_path` or `pytest.tmpdir`.
- Integration tests use temporary directories such as `tempfile.mkdtemp()`.

### E2E Testing Policy

**Purpose:** Validate complete user workflows with real database and browser automation before releases.

**Requirements:**
- PostgreSQL 18 container via `pytest-docker`.
- Playwright browser automation with Chromium.
- Full project lifecycle coverage: generate -> install -> migrate -> serve -> browse.
- Stable content-addressed backend image identity across unchanged runs, with measured cold-versus-warm reuse coverage.
- Run-scoped container, port, volume, and network identity with exact QuickScale owner/lifecycle/scope labels; normal cleanup must remove matching disposable resources and untagged variable images without broad pruning, while `--no-cleanup` preserves diagnostic state.
- A source-free installed-wheel lifecycle from an external working directory that applies current artifacts for all twelve shipped modules and proves collectstatic, migrations, HTTP service, and exact-label cleanup.
- A generated artifact runs its shipped `predeploy.sh` and then boots through its shipped `start.sh` under the shipped production settings, answering `/healthcheck/` (liveness) and `/ready/` (readiness) with a plain-text `OK`, so a template regression that survives rendered-template assertions still fails the lane.
- Excluded from the local fast checks using `@pytest.mark.e2e`; hosted `verify.yml` runs it
  (see CI Strategy).

**When Required:** at the `release` tier (see [Validation Tiers](#validation-tiers)),
the hosted `verify.yml` run includes the E2E jobs, and the local pre-push filter
`make check-release` includes them too. Below `release`, a trigger runs only the
E2E specs its change touches.
- Pre-release validation.
- Production-readiness verification.
- Frontend regression testing.
- Docker and database integration verification.
- After generator template changes.

**Tech Stack:**
- `pytest-docker` for PostgreSQL orchestration.
- `pytest-playwright` for browser automation.
- `docker-compose.test.yml` for PostgreSQL 18 test infrastructure.
- Playwright Chromium for headless or headed UI checks.

<**Execution Time:** 5-10 minutes for the full suite. Acceptable for release gates; excluded from the local fast checks, included in every hosted `verify.yml` run.

**CI Strategy:**
- Local fast checks (the `make check-fast` selection behind `make check-change`)
  exclude E2E with `pytest -m "not e2e"`; that exclusion is local only.
- Hosted CI has no fast E2E-free path: `ci.yml` calls `verify.yml` on pushes to
  `main`, `develop` and `v[0-9]*` release branches and on pull requests into
  `main` and `develop` (superseded runs cancel by concurrency), and `publish.yml`
  calls it on release tags. That workflow schedules the E2E and Docker-build jobs
  on every hosted run. The one tag-only part is the seal-freshness step inside
  `verify.yml`, which runs on tag runs only.
- Release CI includes E2E with `pytest -m e2e`, locally through `make check-release`
  as the pre-push filter and hosted through the same `verify.yml` jobs.
- There is no separate E2E workflow; the E2E jobs live in the one shared
  `verify.yml` that `ci.yml` and `publish.yml` call.

**Usage:** See [user_manual.md](./development.md#e2e-prerequisites) for operator-facing run instructions.

### Clean-Initial Migration Acceptance

The clean-break migration policy is guarded by two source-derived checks. Run
the topology guard without the package-default full-core coverage addopts:

```bash
poetry run pytest quickscale_core/tests/test_module_migration_topology.py -q --tb=short -o addopts= --no-cov
```

Run the generated-project proof as an E2E node against the pytest-docker
PostgreSQL 18 service:

```bash
poetry run pytest quickscale_core/tests/test_generated_project_runtime.py::TestGeneratedProjectRuntimeSmoke::test_all_module_initial_migrations_apply_from_embedded_sources -q --tb=short -o addopts= --no-cov
```

The second command is non-skippable: acceptance requires one pass and zero
skips. It generates a standalone all-module project, installs its dependencies
without a maintainer wheelhouse or source path, applies migrations once to an
empty database owned by a `NOSUPERUSER NOBYPASSRLS NOINHERIT` login role,
checks `makemigrations --check --dry-run`, verifies runtime migration origins
and recorder parity, and proves database/role cleanup. The release-tier local
command `make check-release` checks VERSION parity before any lane, then runs
the lane set that covers both checks and the remaining closeout lanes — the
dedicated BYPASSRLS lane, integration, typecheck, UI snapshots, E2E and quality.
By default the static gates run concurrently, are joined, and report every
failing gate, while the database stages overlap and are joined; the summary
reports every failing lane. With `CI_PARALLEL=0`, a lane runs its serial gates or
database stages fail-fast without stopping the driver's later independent lanes;
a VERSION preflight failure stops the run before any lane, and a failed install
stage stops the static lane before its gates. Locally that
command is the pre-push filter for a plan closeout; the hosted `verify.yml` run
on the `develop` push is the authoritative `release`-tier evidence; see
[Validation Tiers](#validation-tiers).

**Running them:** `make check-release` runs the release-tier lanes covering both
commands above instead of retyping the literals — the `-o addopts= --no-cov`
suffix is easy to drop by hand, and dropping it silently re-enables the
full-core coverage addopts this guard exists to bypass.

Seal freshness is a publish step, not part of the release-tier gate:
`make release-check-module-seals` runs after sealing and before the push
([publish_procedure.md](publish_procedure.md#phase-5--seal-the-split-tags)).

<a id="e2e-test-infrastructure"></a>
<a id="13-e2e-test-infrastructure"></a>
## E2E Test Infrastructure

**Purpose:** End-to-end testing validates the full QuickScale project lifecycle with real database and browser automation.

**Current structure:**

```
quickscale_core/tests/
├── test_e2e_full_workflow.py
├── docker-compose.test.yml
└── conftest.py
```

Key expectations:
- use isolated temporary directories for generated-project tests
- cover generate -> install -> migrate -> serve -> browse flows
- keep E2E separate from the fast default test path
- validate database, Docker, and browser integration together before release closeout when appropriate
- keep stable backend image identity independent from per-run resource identity, and bind cleanup to inspected labels rather than names or global prune commands

<a id="runner-tuning-knobs"></a>
<a id="scoping-and-rerun-variables"></a>
### Scoping and Rerun Variables

Make variables (not environment variables) that narrow a run or replay the last
failure. They exist so a fix can be re-verified in seconds instead of by
repeating the full lane; none of them changes what an unscoped run means.

| Variable | Targets | Effect |
| --- | --- | --- |
| `K=<expr>` | `test-unit`, `test`, `test-integration`, `test-e2e` | Passes `-k <expr>` to pytest. Composes with `SECTIONS=` and `MODULE=`. |
| `MODULE=<name>` | `test`, `test-integration`, `lint`, `typecheck` | Scopes the modules section (or, for `test-integration`, the whole run) to `quickscale_modules/<name>`. An unknown module fails fast. On `test`, the module section delegates to the `test-integration` runner, so a scoped module run provisions the owned PostgreSQL profile and keeps that runner's coverage policy. On `test-integration` a scoped run also skips the cross-module coverage-mean gate — one module's coverage is not the repo mean — while the 80% per-file floor still applies; `K=`/`ARGS=` additionally disable coverage measurement entirely and compose with `MODULE=`. |
| `ARGS=<flags>` | same | Raw pytest flags, word-split by the recipe (`ARGS='-x --lf -vv'`). For `test-e2e`, only `-k <expr>` is forwarded: node ids and other flags are refused, the runner owns xdist and the E2E marker, and `PYTEST_ADDOPTS` is ignored. A lane with no `-k` match is skipped; no match in either lane fails the run. |
| `ONLY=<stage>` | `ci`, `ci-e2e` | Run only the named stages: `install`, `static`, `coverage`, `integration`, `e2e` (comma-separated). |
| `FROM=<stage>` | `ci`, `ci-e2e` | Run that stage and every stage after it. |
| `SKIP_INSTALL=1` | `ci`, `ci-e2e` | Skip the dependency-install stage. |

**Both families announce themselves, because both weaken a signal.** `K=`/`ARGS=`
disable the coverage gate (a narrowed selection measures almost no code, so the
90% threshold would fail on tests that passed) and print
`coverage gate disabled`; the integration runner also passes `--no-cov` and
leaves published module coverage reports unchanged for a focused run. `ONLY=`/`FROM=`/`SKIP_INSTALL=` mark the run
`PARTIAL CI — NOT a full pass` and list what was skipped. **Neither satisfies the
tier its unscoped form belongs to** — a skipped stage may be exactly the one that
covers the change.

Scoped runs also default to serial pytest, since a 16-worker fan-out costs more
to start than a narrowed selection costs to run and `-x` cannot stop cleanly
under xdist; an explicit `PYTEST_XDIST_WORKERS=` still wins.

**Replaying a failure.** A failing test target or CI stage records the failing
node ids to `.quickscale/last-failures.json`; `make retry` re-runs exactly those
and `make retry-show` prints the commands without running them. The file keeps
one record per stage, so a coverage failure and an integration failure stay
replayable together and one retry re-runs both. In an overlapped `make ci`, a
backups failure is recorded under the coverage stage, which owns the single
suite run, while the integration stage records its own module failures; an
integration failure also keeps the paired retry script
(`scripts/ci_handoff_retry.sh`, also exposed as `make ci-handoff-retry`) as its
stage fallback. That script re-runs the paired path and reports only the
integration stage's own 0/1 result; a signal-derived or missing stage result is
reported as an interruption, so the retry target restores the saved record
instead of reconciling it. A
concurrent unit run records
every failing section's cache, so `make retry` replays each failed section. A
section or stage that fails only its coverage threshold has no failing node id,
so its record keeps a section- or stage-level rerun (`make test-unit
SECTIONS=<section>`, `make ci ONLY=<stage>`) for it. The coverage stage's gate
is the combined coverage policy: unless `make test-cov` reports that the policy
ran and passed, the coverage record also keeps `make ci ONLY=coverage` beside
the failing tests it names, so a retry that fixes the tests still rechecks the
policy. A selector, empty-match or
pre-dispatch validation failure also records no failing node ids, so `make
retry` replays that stage's nearest command (for example `make ci
ONLY=integration`) instead of the focused selection; `make retry-show` previews
the stage command. A retry's replay commands
run with recording suppressed, so the outer reconciliation owns the record; it
keeps the entries and stage fallbacks whose replay still failed, drops the ones
that passed, keeps the newer records present when its reconciliation reads the
saved record, and a green retry clears the records it replayed, so the next
`make retry` is a no-op when no record remains instead of widening to the full
stage.

The paired retry owns the integration stage's record. Its replay commands run
with recording suppressed, so a coverage failure discovered during a paired
retry is reported by that run and recorded by the next full stage run, not by
the retry itself. An interrupted retry restores the pre-retry record; a record
written by a concurrent run during the retry is outside the retry's supported
actors and is not preserved. A completed retry keeps the newer records present
at its reconciliation read; a concurrent writer that publishes after that read
is not protected. Stages that run pytest with `-p no:cacheprovider`
(`check-gate-suites`, `test-postgres-provisioning`) write no cache, so those
record a stage-level command instead of individual tests. If `make retry` cannot
read back the selector bookkeeping it wrote, it prints a diagnostic, exits
nonzero and leaves every saved record untouched. Record timestamps have
whole-second resolution, so a record written in the second a retry starts is
conservatively kept and may replay once more.

### Runner Tuning Knobs

Make variables and environment variables that control concurrency and progress
reporting for the repository validation runners. The unprefixed names are make
variables; `_QS_*` names are internal runner variables, because the `QS_` namespace
is reserved for the product (naming N10). Defaults are tuned for CI parity; override
only when diagnosing a run or working under constrained resources. See
[CHANGELOG.md](../../CHANGELOG.md) for each knob's implementation history.

**Concurrency:**

| Variable | Default | Effect |
| --- | --- | --- |
| `CI_PARALLEL` (make) | `1` | `0` runs `make ci` static stages serially and keeps the coverage and integration stages in the old serial order. The default overlaps those two database stages after the static stage; when they overlap, the integration stage's module slots are capped so that its largest declared per-module xdist fan-out plus coverage's workers, UI kit and backups processes fit the host (worker slots; xdist controller processes are not counted), and the host keeps the serial order when even the smallest concurrent lanes cannot fit. |
| `_QS_E2E_PARALLEL` | `1` | `0` runs the Core and CLI E2E lanes serially instead of concurrently. |
| `JOBS` (make) | `0` | Caps concurrent module workers for `make test-integration`. `0` or unset = unlimited; `1` = one module at a time; positive `N` = at most `N` modules. A module's declared pytest worker count (`scripts/integration_workers.toml`) is separate and unchanged by `JOBS`. |
| `PYTEST_XDIST_WORKERS` | `auto` | Pins the total xdist worker budget for unit tests. Under `make test-unit` the budget is split across the concurrent core/CLI/UI sections (UI 1, CLI at least 3, core the rest) when at least eight workers are available; `0` = true serial run, and focused runs stay serial. Under `make test-cov`, Phase 1 gets one worker fewer and the UI kit phase takes that worker; a budget of 1 leaves Phase 1 serial, `auto` forces the UI kit serial, and the backups phase stays serial. Positive integers cap workers. |
| `_QS_E2E_XDIST_WORKERS` | `min(max(1,floor(nproc/2)), max(1,floor(MemAvailable_GiB/4)), 4)` | Pins pytest-xdist workers per E2E lane. `0` or `1` runs each lane serially with `-n 0`; values `>=2` append `-n N --dist loadscope --max-worker-restart=0`, so a crashed worker stops the lane rather than taking an id outside the reserved port table. The runner places these flags last and ignores `PYTEST_ADDOPTS`; `ARGS=` forwards only `-k <expr>`, and a lane with no match is skipped. A direct `pytest -n` run with explicit lane ports is unsupported: use the runner for parallel lanes. |

**E2E memory guard.** A preflight check falls back to serial lanes when resting
memory headroom is low, guarding against `systemd-oomd` reaping the run.

| Variable | Default | Effect |
| --- | --- | --- |
| `_QS_E2E_NO_MEMORY_GUARD` | unset | `1` skips the preflight entirely. |
| `_QS_E2E_MIN_AVAIL_MB` | `4096` | `MemAvailable` below this always forces serial. |
| `_QS_E2E_COMFORT_AVAIL_MB` | `8192` | Low `SwapFree` forces serial only when `MemAvailable` is also under this. |
| `_QS_E2E_MIN_SWAP_MB` | `3072` | `SwapFree` threshold, subject to the condition above. |

The swap threshold is deliberately conditional: on a RAM-rich machine, gigabytes
of swap held by idle browser or editor pages is normal and is not evidence of
memory pressure. The memory guard takes precedence over the worker setting: when
it fires, it forces serial lanes and sets the runner's internal
`E2E_XDIST_WORKERS=1`, so pytest runs serially in each lane even when an explicit
 `_QS_E2E_XDIST_WORKERS` value was supplied. Only `_QS_E2E_NO_MEMORY_GUARD=1`
bypasses this clamp; the threshold overrides do not bypass it.

**Progress, provenance and caches:**

| Variable | Default | Effect |
| --- | --- | --- |
| `_QS_UNIT_IDLE_SECONDS` | `600` | Positive integer seconds of silence allowed per concurrent `make test-unit` section. |
| `_QS_E2E_HEARTBEAT_INTERVAL` | `60` | Seconds between progress lines during the concurrent-lane phase. Each tick prints total elapsed time plus per-lane silence (`running` vs `running, quiet 7m`); durations over an hour use `2h05m` form. |
| `_QS_E2E_INTEGRATION_REF` | `v87` | Ref the provenance banner compares the checkout against. The banner prints the checkout path, the script's HEAD, and `OUT OF DATE — N commit(s) behind` when the checkout lags. |
| `XDG_CACHE_HOME` | `~/.cache` | The core E2E lane keeps one generated-project Poetry cache per checkout, lane and xdist worker under `$XDG_CACHE_HOME/quickscale-e2e/`. A test session holds its cache's `flock`, so a second run from the same checkout waits; a session removes unlocked caches unused for 14 days. |

<a id="reading-a-long-e2e-run"></a>
### Reading a Long E2E Run

Three distinct conditions; a cache lock wait shares the stuck-lane signal:

| Condition | Signal | Meaning | Remedy |
| --- | --- | --- | --- |
| Stuck lane | heartbeat `quiet Nm` | lane produced no log output for N minutes | inspect that lane's log; abort if genuinely hung |
| Out-of-date checkout | provenance banner `OUT OF DATE` | bash is executing older script text than the integration ref | re-launch the run from an up-to-date checkout |
| Cache lock wait | Core heartbeat `quiet Nm` while another run from the same checkout is active | core workers wait for that run's Poetry cache `flock` | let the other run finish, or stop it |

No signal is a verdict on its own. A quiet stretch is normal during a Docker
image build or `pnpm install`, and a quiet Core lane while another run from the same
checkout is active is a cache lock wait, not a hang. An out-of-date banner is expected when `make check-release`
is launched from a pinned worktree while fixes land in a sibling tree — bash
executes the script text the run started with, so a mid-run commit is never picked
up. Check the banner before attributing a failure to the code under test.
