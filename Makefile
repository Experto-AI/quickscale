# QuickScale Makefile
# Cross-platform development commands
#
# Primary target: Linux/WSL
# Secondary: macOS (Intel or Apple Silicon) and Windows via WSL
#
# Usage:
#   make bootstrap            - Full bootstrap (Python check + poetry install)
#   make setup                - Install Poetry dependencies only
#   make fix                  - Auto-format + auto-fix lint (write mode)
#   make check                - Fast pre-commit gate (lint + typecheck + unit + gates)
#   make check QUIET=1        - Same commands as `check`, output captured on success
#   make check-fast           - Change-aware inner loop: touched sections + matching registry gates
#   make ci                   - Full local-CI parity (adds integration)
#   make test                 - Run all tests
#   make test-unit            - Run unit tests only
#   make lint -- --modules    - Run lint only for quickscale_modules/*
#   make check -- --ui        - Run checks only for quickscale_ui
#   make check -- --core      - Run checks only for quickscale_core
#   make MODULE=blog test -- --modules - Run tests only for quickscale_modules/blog
#   make test-integration     - Run integration tests for all modules (full gate, cross-module coverage-mean gate applies)
#   make test-integration MODULE=<name> - Scope to quickscale_modules/<name> only; skips the coverage-mean gate (per-file floor still applies)
#   make check SECTIONS="core modules" - Run checks for multiple sections without `--`
#   make test-cov             - Run tests with coverage (aggregates DR-engine coverage from backups module when PostgreSQL is available)
#   make test-e2e             - Run E2E tests (needs Docker + Playwright)
#   make ui-snapshots         - Compare the kit and generated-page PNG references in the pinned Playwright image
#   make ui-snapshots-update  - Regenerate kit and generated-page PNG references in the pinned Playwright image
#
#   Fast iteration after a failure (see `make help`):
#   make test-unit K=test_name       - Run only matching tests (coverage gate off)
#   make test-unit ARGS='-x --lf'    - Pass raw pytest flags through
#   make test-integration MODULE=blog K=test_name - Narrow to one module suite (coverage-mean gate skipped)
#   make ci ONLY=integration         - Run one CI stage (partial run, not a pass)
#   make ci FROM=coverage            - Resume CI from a stage onward
#   make ci SKIP_INSTALL=1           - Skip the dependency install stage
#   make retry                       - Re-run only the last recorded failures
#   make test-ci-local-parallel - Run TP1 local-CI parallelism regression tests
#   make lint                 - Run linting
#   make lint-fix             - Fix linting issues
#   make lint-frontend        - Lint React theme templates
#   make frontend-proof       - Render showcase_react, run the rendered lint proof, then run pnpm install/type-check/build
#   make smoke-install        - Install a source build or a verified release candidate, then run CLI smoke probes
#   make lint-agent           - Lint .agent adapter system
#   make typecheck            - Run type checking
#   make format               - Format code with ruff
#   make quality              - Run full code quality analysis
#   make ci                   - Run primary local development checks (lint + typecheck + unit tests; integration when PostgreSQL available)
#   make ci-e2e               - Run CI checks including E2E tests
#   make ci-github            - make ci plus every other hosted CI step, E2E included (fix loop: make retry)
#   make docs                 - Mirror docs/contrib guides into .cursor/rules
#   make install              - Install QuickScale globally
#   make website-migrate-fresh DONOR=/abs/path RECIPIENT=/abs/path - Run fresh-first website migration on a throwaway recipient
#   make website-migrate-iterate DONOR=/abs/path RECIPIENT=/abs/path - Regenerate the recipient from the donor's quickscale.yml, then run fresh-first
#                             BASELINE=1 migrates an existing plan + apply recipient in place instead of regenerating it
#   make build                - Build every coordinated-release distribution (roster order)
#   make build-core           - Build the quickscale_core wheel through the one shared core-build step
#   make publish-build        - Build one release candidate (no publish)
#   make publish-test         - Build/verify/smoke one candidate, publish to TestPyPI
#   make publish-prod         - Build/verify/smoke one candidate, publish to PyPI
#   make publish-full         - Build/verify/smoke one candidate, TestPyPI then PyPI
#   make publish-module       - Publish module to split branch (MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>)
#   make publish-modules      - Publish every outdated module, each against its own freshly observed remote SHA
#   make seal-module          - Seal one split-branch tag (MODULE=<name> VERSION=<version>)
#   make seal-modules         - Seal all split-branch tags (VERSION=<version>)
#   make seal-status          - Show seal status (VERSION=<version>)
#   make check-module-seals   - Fail when a module changed after its split tag was sealed
#   make release-tag-check    - Before pushing a release tag: run what only the tag run checks, on HEAD
#   make legacy-mount         - Mount legacy quickscale symlink
#   make legacy-unmount       - Unmount legacy quickscale symlink
#   make legacy-status        - Show legacy symlink status
#   make clean                - Remove build artifacts

.PHONY: setup bootstrap install \
        test test-unit test-integration test-bypassrls test-cov test-cov-policy test-integration-worker-pool test-ci-local-parallel test-e2e test-postgres-provisioning \
        ui-snapshots-update \
        lint lint-fix lint-frontend lint-agent typecheck format \
        fix check check-fast ci ci-e2e ci-github ci-handoff-retry release-gate check-module-seals release-tag-check retry retry-show \
        docs \
        build build-core clean \
		website-migrate-fresh \
		website-migrate-iterate \
        publish-build publish-test publish-prod publish-full publish-module publish-modules \
        seal-module seal-modules seal-status \
        legacy-mount legacy-unmount legacy-status \
        version-check version-update bump-version \
        check-gate-suites isolation-conformance \
        security-negative-probes refresh-action-pins \
        check-gate-parity check-ci-gate-generation \
        sa117-check sa117-emit sa117-lock sa117-lock-diff \
        sa117-capture sa117-verify sa117-authorize sa117-rollback \
        sa117-apply sa117-check-origin sa117-check-containers \
        help help-release

# Default Python command (uses root Poetry environment)
PYTHON ?= poetry run python
MAKEFILE_ROOT := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
# Do not export caller-controlled Make syntax into subprocesses.  In
# particular, GNU Make may expand command-line variable values while preparing
# the environment even when the recipe uses ``value`` to preserve the text.
unexport MODULE EXPECTED_REMOTE_SHA K ARGS ONLY FROM DONOR RECIPIENT REPORT DRY_RUN JOBS CI_PARALLEL
# Keep command-line data in one shell argument.  ``value`` prevents recursive
# Make expansion of hostile input such as ``$(shell ...)`` before the shell
# quoting is applied.
single_quote := '
shell_quote = '$(subst $(single_quote),$(single_quote)\$(single_quote)$(single_quote),$(1))'

# Command-line and environment values are untrusted transport data.  GNU Make
# otherwise exports command-line variables to recipe shells, where command
# substitution inside values such as PATHS would execute before the checker can
# validate it.  Preserve caller-owned values literally, while still expanding
# repository defaults such as $(CURDIR) and $(VERSION).
sa117_transport_value = $(if $(filter command line environment environment override,$(origin $(1))),$(value $(1)),$($(1)))
unexport PATHS PHASE SCRIPTS_ONLY
GATE_REGISTRY ?= $(MAKEFILE_ROOT)scripts/gate_registry.json
# Keep the fast check aggregation aligned with the registry.  The helper uses
# the parity checker's strict JSON/schema validator (including duplicate-key
# and dependency-cycle checks).  Capture its status explicitly because GNU
# Make's $(shell ...) otherwise discards command failures and can continue with
# a partial target list.
CHECK_GATE_TARGETS_RAW := $(shell \
	$(PYTHON) "$(MAKEFILE_ROOT)scripts/sync_ci_gate_jobs.py" --print-check-targets --registry "$(GATE_REGISTRY)" 2>&1 \
	|| printf '__CHECK_GATE_TARGETS_ERROR__')
ifneq ($(findstring __CHECK_GATE_TARGETS_ERROR__,$(CHECK_GATE_TARGETS_RAW)),)
$(error Unable to derive local check gate targets from $(GATE_REGISTRY): $(CHECK_GATE_TARGETS_RAW))
endif
CHECK_GATE_TARGETS := $(strip $(CHECK_GATE_TARGETS_RAW))
ifeq ($(strip $(CHECK_GATE_TARGETS)),)
$(error Unable to derive local check gate targets from $(GATE_REGISTRY))
endif
# Registry-bound gate targets, their recipes, and their .PHONY entries are
# generated into this include from gate_registry.json by
# scripts/sync_ci_gate_jobs.py (`make check` fails when it is not current).
# check-gate-suites keeps its hand-written inline recipe further below.
# The include's first target must not steal the default goal: bare `make`
# prints help regardless of include order.
.DEFAULT_GOAL := help
include $(MAKEFILE_ROOT)scripts/gates.mk
# The workspace-package roster is declared once in scripts/gate_registry.json;
# this generated include carries its gate section roots and coordinated-release
# order so every lane and the full build read the same list.  `make check`
# fails when the include is stale.
include $(MAKEFILE_ROOT)scripts/workspace_packages.mk
RUFF_CACHE_DIR ?= .ruff_cache/make
# Unit-test worker count. Use ``0`` for a true serial run, ``auto`` for pytest's
# own CPU-count default, or an explicit integer (e.g. CI pins a fixed count).
#
# The default is computed dynamically: min(logical CPUs, available RAM in GB),
# capped at 16. Budgeting ~1 GB of headroom per worker means that when several
# worktrees run their suites at once the shared RAM shrinks MemAvailable, so
# each subsequent run picks fewer workers instead of oversubscribing into swap.
# On an idle machine this simply resolves to 16.
PYTEST_XDIST_WORKERS ?= $(shell \
	cpus=$$(nproc 2>/dev/null || echo 4); \
	memgb=$$(awk '/MemAvailable/{printf "%d", $$2/1024/1024}' /proc/meminfo 2>/dev/null || echo 8); \
	n=$$cpus; [ "$$memgb" -lt "$$n" ] && n=$$memgb; \
	[ "$$n" -gt 16 ] && n=16; [ "$$n" -lt 1 ] && n=1; echo $$n)
PYTEST_XDIST_ARGS := $(if $(filter 0 off serial none,$(PYTEST_XDIST_WORKERS)),,-n $(PYTEST_XDIST_WORKERS) --dist loadfile)

# Per-test timeout (seconds) for the UNIT lane only. A unit test that runs
# longer than this is a hang, not a slow test, so we kill it and fail with a
# thread dump naming the culprit instead of silently wedging the whole run.
# Set to 0/empty to disable. E2E/integration lanes are intentionally exempt.
PYTEST_TIMEOUT ?= 120
PYTEST_TIMEOUT_ARGS := $(if $(filter 0 off none,$(PYTEST_TIMEOUT)),,--timeout=$(PYTEST_TIMEOUT) --timeout-method=thread)

# Focused-run passthrough for the test targets.  ``K`` is a single -k keyword
# expression (``make test-unit K=test_render_theme``); ``ARGS`` is raw pytest
# flags that the recipe shell deliberately word-splits (``ARGS='-x --lf -vv'``).
#
# Both are caller-owned transport data.  ``transport_value`` reads command-line
# and environment values literally so GNU Make cannot expand hostile syntax
# such as ``$(shell ...)`` while preparing the recipe, mirroring the treatment
# already applied to the sa117 inputs.  ``K`` is additionally shell-quoted; the
# ``ARGS`` words are intentionally left unquoted because splitting them into
# separate pytest flags is the entire point, so ARGS is trusted developer input.
transport_value = $(if $(filter command line environment environment override,$(origin $(1))),$(value $(1)),$($(1)))
FOCUS_K := $(call transport_value,K)
FOCUS_ARGS := $(call transport_value,ARGS)
PYTEST_FOCUS_ARGS := $(strip $(if $(FOCUS_K),-k $(call shell_quote,$(FOCUS_K)),) $(FOCUS_ARGS))
PYTEST_FOCUSED := $(strip $(FOCUS_K)$(FOCUS_ARGS))

# Partial-CI selection.  ONLY/FROM name stages ("install static coverage
# integration e2e"); SKIP_INSTALL=1 drops the dependency install.  The script
# validates the names and marks any such run PARTIAL, so an unknown stage fails
# there rather than silently running everything.
CI_ONLY := $(call transport_value,ONLY)
CI_FROM := $(call transport_value,FROM)
CI_STAGE_ARGS := $(strip \
	$(if $(SKIP_INSTALL),--skip-install,) \
	$(if $(CI_FROM),--from $(call shell_quote,$(CI_FROM)),) \
	$(if $(CI_ONLY),--only $(call shell_quote,$(CI_ONLY)),))

# Make-level concurrency knobs (naming N10).  The public interface is the
# unprefixed make variable; the runner scripts receive it as an internal
# ``_QS_*`` variable so the product ``QS_`` namespace stays free.
#   make test-integration JOBS=8
#   make ci CI_PARALLEL=0
JOBS_TRANSPORT := $(call transport_value,JOBS)
CI_PARALLEL_TRANSPORT := $(call transport_value,CI_PARALLEL)
# `make check` runs the registry gates concurrently with lint, typecheck and
# the unit lane unless CHECK_PARALLEL=0 (SA604).  Only the literal opt-out
# words are recognised, so the value never reaches a shell.
CHECK_GATES_SERIAL := $(filter 0 off serial none,$(CHECK_PARALLEL))

# A narrowed run measures almost no code, so the 90% coverage gate would fail
# even when every selected test passes.  That failure is meaningless and it is
# what pushes contributors back to full-suite runs, so focused mode drops the
# gate instead.  ``-o addopts=`` is required because the per-package
# pyproject.toml addopts re-impose --cov-fail-under=90 (and a -m default) no
# matter what the recipe passes; every recipe already supplies its own -m
# explicitly, so clearing addopts does not widen the marker selection.
PYTEST_FOCUS_COV_ARGS := $(if $(PYTEST_FOCUSED),-o addopts= --no-cov,)

# A narrowed selection does not benefit from a 16-worker fan-out: the workers
# cost more to start than the tests cost to run, and -x/--exitfirst cannot stop
# the run cleanly under xdist.  Focused mode therefore defaults to serial, but
# only when the worker count was left at its file default -- an explicit
# PYTEST_XDIST_WORKERS= on the command line or in the environment still wins.
ifneq ($(strip $(PYTEST_FOCUSED)),)
ifeq ($(origin PYTEST_XDIST_WORKERS),file)
PYTEST_XDIST_ARGS :=
endif
endif
# Full CI defers unit report thresholds to the combined coverage pipeline.
UNIT_COVERAGE_THRESHOLD := $(if $(filter 1,$(UNIT_COVERAGE_REPORT_ONLY)),--cov-fail-under=0,)
CORE_UNIT_COV_ARGS := $(if $(PYTEST_FOCUSED),,--cov=quickscale_core --cov-report=xml:quickscale_core/coverage.xml $(UNIT_COVERAGE_THRESHOLD))
CLI_UNIT_COV_ARGS := $(if $(PYTEST_FOCUSED),,--cov=quickscale_cli --cov-report=term-missing --cov-report=html --cov-report=xml:quickscale_cli/coverage.xml $(if $(UNIT_COVERAGE_THRESHOLD),$(UNIT_COVERAGE_THRESHOLD),--cov-fail-under=90))
CLI_TEST_COV_ARGS := $(if $(PYTEST_FOCUSED),,--cov=quickscale_cli --cov-report=term-missing --cov-report=html --cov-fail-under=90)
UI_UNIT_COV_ARGS := $(if $(PYTEST_FOCUSED),,--cov=quickscale_ui/src/quickscale_ui --cov-report=xml:quickscale_ui/coverage.xml $(UNIT_COVERAGE_THRESHOLD))

# The concurrent unit sections clear the per-package addopts (so the default
# HTML report cannot race in a shared htmlcov/), so these restate the coverage
# flags and threshold those addopts carried.  .coveragerc also sets
# fail_under = 90; the explicit value keeps a report-only CI run at 0.
UNIT_CONCURRENT_FAIL_UNDER := --cov-fail-under=$(if $(filter 1,$(UNIT_COVERAGE_REPORT_ONLY)),0,90)
CORE_UNIT_COV_ARGS_CONCURRENT := $(if $(PYTEST_FOCUSED),,--cov=quickscale_core --cov-report=term-missing --cov-report=html:htmlcov_core --cov-report=xml:quickscale_core/coverage.xml $(UNIT_CONCURRENT_FAIL_UNDER))
CLI_UNIT_COV_ARGS_CONCURRENT := $(if $(PYTEST_FOCUSED),,--cov=quickscale_cli --cov-report=term-missing --cov-report=html:htmlcov_cli --cov-report=xml:quickscale_cli/coverage.xml $(UNIT_CONCURRENT_FAIL_UNDER))
UI_UNIT_COV_ARGS_CONCURRENT := $(if $(PYTEST_FOCUSED),,--cov=quickscale_ui/src/quickscale_ui --cov-report=html:htmlcov_ui --cov-report=xml:quickscale_ui/coverage.xml $(UNIT_COVERAGE_THRESHOLD))

# pytest rewrites lastfailed only for the tests a run actually collected, so
# entries for deselected tests survive indefinitely.  Left alone, a snapshot
# after a narrowed run would list dozens of failures from unrelated sessions.
# Clearing the caches first makes the post-run file exactly this run's failures.
# This is a plain rm (no interpreter startup on the fast path), and it is skipped
# when the caller asked for --lf/--ff, since those need the cache preserved.
# Clear only the sections this run selects: a scoped run must not erase another
# section's cache, or a retry of one section would lose another section's test
# selection before `make retry` re-records the remaining failures.
_QS_LASTFAILED_CACHES = $(strip \
	$(foreach section,$(filter core cli ui,$(ACTIVE_SECTIONS)),quickscale_$(section)/.pytest_cache/v/cache/lastfailed) \
	$(if $(filter modules,$(ACTIVE_SECTIONS)),quickscale_modules/*/.pytest_cache/v/cache/lastfailed))
_QS_WANTS_CACHE := $(strip $(findstring --lf,$(FOCUS_ARGS))$(findstring --last-failed,$(FOCUS_ARGS))$(findstring --ff,$(FOCUS_ARGS))$(findstring --failed-first,$(FOCUS_ARGS))$(findstring --stepwise,$(FOCUS_ARGS)))
RESET_FAILURE_CACHES = $(if $(_QS_WANTS_CACHE),:,rm -f $(_QS_LASTFAILED_CACHES) quickscale_modules/*/.pytest_cache/v/cache/lastfailed 2>/dev/null || true)

# `make retry` needs to know what just failed, so the test targets snapshot the
# pytest failure caches on a non-zero exit.  ``--since`` bounds the snapshot to
# caches this run actually touched: pytest keeps lastfailed until a run clears
# it, so an unbounded snapshot would resurrect failures from an older session.
# Recording is a convenience and must never change a target's outcome, hence the
# trailing ``|| true`` and the discarded output.
RECORD_FAILURES_ON_FAIL = trap 'qs_status=$$?; if [ "$$qs_status" -ne 0 ] && [ -z "$${_QS_RETRY:-}" ]; then $(PYTHON) scripts/record_failures.py record --stage $(1) $(if $(2),--failed-sections-file "$$$(2)",) --since "$$qs_started" >/dev/null 2>&1 || true; fi; $(if $(2),rm -f "$$$(2)" 2>/dev/null || true; )exit "$$qs_status"' EXIT; qs_started=$$(date +%s)

# Printed by every focused run so a narrowed green is never mistaken for a gate.
FOCUS_BANNER_CMD = $(if $(PYTEST_FOCUSED),echo "⚠ focused run ($(strip $(if $(FOCUS_K),K=$(call shell_quote,$(FOCUS_K)),) $(if $(FOCUS_ARGS),ARGS=$(call shell_quote,$(FOCUS_ARGS)),))) — coverage gate disabled; not a substitute for a full run.",:)

# Section flags must be passed after `--` so GNU make does not treat them as its
# own options, e.g. `make lint -- --modules` or `make typecheck -- --core`.
SECTION_FLAG_ARGS := $(filter --quickscale -q --core -c --cli -l --devtools -d --ui -u --module --modules -m,$(MAKECMDGOALS))
ifneq ($(strip $(SECTION_FLAG_ARGS)),)
  $(eval $(SECTION_FLAG_ARGS):;@:)
endif

define map_section
$(if $(filter --quickscale -q,$(1)),quickscale,$(if $(filter --core -c,$(1)),core,$(if $(filter --cli -l,$(1)),cli,$(if $(filter --devtools -d,$(1)),devtools,$(if $(filter --ui -u,$(1)),ui,$(if $(filter --module --modules -m,$(1)),modules,))))))
endef

RAW_SECTION_VARS := $(strip $(SECTIONS) $(SECTION))
SECTION_VARS := $(foreach section,$(RAW_SECTION_VARS),$(if $(filter module,$(section)),modules,$(section)))
SELECTED_SECTIONS := $(strip $(foreach arg,$(SECTION_FLAG_ARGS),$(call map_section,$(arg))))
DEFAULT_SECTIONS := $(WS_SECTIONS) modules
ACTIVE_SECTIONS := $(if $(SECTION_VARS),$(SECTION_VARS),$(if $(SELECTED_SECTIONS),$(SELECTED_SECTIONS),$(DEFAULT_SECTIONS)))
# ``MODULE`` may be supplied as a recursive command-line variable.  Read its
# raw value here so Make cannot evaluate caller-controlled functions while it
# parses the file; recipe-local validation and quoting remain responsible for
# transporting it as data.
MODULE_DIRS = $(if $(MODULE),quickscale_modules/$(MODULE),$(wildcard quickscale_modules/*))

# Source and test directories derive from scripts/workspace_packages.mk.
SRC_DIRS := $(WS_SRC_ALL)

# Test directories for the combined core + CLI coverage phase.  The UI kit uses
# its own package settings and writes a separate coverage data file.
TEST_DIRS := $(WS_TESTS_core) $(WS_TESTS_cli)

help:
	@echo "QuickScale Development Commands"
	@echo ""
	@echo "Setup:"
	@echo "  make setup                - Install Poetry dependencies only"
	@echo "  make bootstrap            - Full bootstrap (Python check + poetry install)"
	@echo "  make install              - Install QuickScale CLI globally"
	@echo "  make website-migrate-fresh DONOR=/abs/path RECIPIENT=/abs/path - Run fresh-first on a throwaway recipient"
	@echo "                             Default: mutate recipient + local verification; DRY_RUN=1 plans only"
	@echo "                             Optional: REPORT=/abs/path/report.json"
	@echo "  make website-migrate-iterate DONOR=/abs/path RECIPIENT=/abs/path - Regenerate the recipient from the donor's quickscale.yml, then run fresh-first"
	@echo "                             Accepts the same DRY_RUN/REPORT options as website-migrate-fresh"
	@echo "                             BASELINE=1 migrates an existing plan + apply recipient in place (keeps .git)"
	@echo ""
	@echo "Inner loop (fast, while coding):"
	@echo "  make fix                  - Auto-format + auto-fix lint (write mode)"
	@echo "  make lint                 - Check linting, no changes"
	@echo "  make typecheck            - Run mypy type checking"
	@echo "  make format               - Format code with ruff"
	@echo "  make test-unit            - Run DB-free unit tests only (core + CLI + UI kit)"
	@echo "  make check-fast           - Change-aware: touched sections + matching gates (not a make check substitute)"
	@echo ""
	@echo "Before you push (gates):"
	@echo "  make check                - Fast gate: lint + typecheck + unit tests, repo gates in parallel"
	@echo "                             (every failing gate is reported; CHECK_PARALLEL=0 runs them serially)"
	@echo "  make check QUIET=1        - Same commands as check, output captured on success"
	@echo "  make ci                   - Full local-CI parity (adds integration when PostgreSQL available)"
	@echo "  make ci-e2e               - Full local CI including E2E (slow — Docker + Playwright)"
	@echo "  make ci-github            - make ci plus every other hosted verify.yml step (E2E included); then make retry until green"
	@echo ""
	@echo "Iterating on a failure (fast reruns):"
	@echo "  make retry                - Re-run only the tests that failed last time"
	@echo "  make retry-show           - Show what retry would run, without running it"
	@echo "  make ci-handoff-retry     - Re-run the paired coverage/integration stages for retry"
	@echo "  make test-unit K=<expr>   - Run only tests matching <expr> (-k), coverage gate off"
	@echo "  make test-unit ARGS='-x --lf' - Raw pytest flags (--lf replays per package)"
	@echo "  make test-integration MODULE=blog K=<expr> - Narrow one module suite (coverage-mean gate off; per-file floor still applies)"
	@echo "  make test-e2e K=<expr>    - Narrow the E2E lanes"
	@echo "  make ci ONLY=<stage>      - Run one CI stage only; stages:"
	@echo "                              install static coverage integration e2e"
	@echo "  make ci FROM=<stage>      - Resume CI from <stage> onward"
	@echo "  make ci SKIP_INSTALL=1    - Skip the dependency install stage"
	@echo "  NOTE: K=/ARGS= disable the coverage gate and ONLY/FROM/SKIP_INSTALL"
	@echo "        mark the run PARTIAL — neither is a substitute for make ci."
	@echo ""
	@echo "Deep / occasional:"
	@echo "  make test                 - Run all tests (unit + integration)"
	@echo "  make test-integration     - Integration tests for quickscale_modules/* (requires PostgreSQL)"
	@echo "  make test-cov             - Tests with coverage report (aggregates backups DR-engine coverage when PostgreSQL is available)"
	@echo "  make test-e2e             - E2E tests (needs Docker + Playwright)"
	@echo "  make ui-snapshots-update  - Regenerate kit and generated-page PNG references in the pinned Playwright image"
	@echo "  make release-gate         - Post-ci-e2e closeout lanes (seal freshness + migration topology + generated-project proof + integration/typecheck/e2e/quality; SKIP_STEPS_COVERED_BY_CI_E2E=1 skips lanes ci-e2e already ran)"
	@echo "  make quality              - Full quality analysis (dead code, complexity, duplication)"
	@echo "  make lint-frontend        - Lint React theme templates (ESLint + TypeScript)"
	@echo "  make frontend-proof       - Render showcase_react, run the rendered lint proof, then run pnpm install/type-check/build"
	@echo "  make smoke-install        - Install a source build or a verified release candidate, then run CLI smoke probes"
	@echo "  make lint-agent           - Lint .agent adapter shell scripts"
	@echo "  make test-integration-worker-pool - Worker pool harness tests (fast, no PostgreSQL)"
	@echo "  make test-ci-local-parallel - TP1 local-CI parallelism regression tests"
	@echo "  make test-postgres-provisioning - Hermetic PostgreSQL provisioning contract tests"
	@echo ""
	@echo "Modifiers (apply to most check/test targets — not commands on their own):"
	@echo "  Section flags (after \`--\`): --quickscale/-q, --core/-c, --cli/-l, --devtools/-d, --ui/-u, --modules/-m"
	@echo "    e.g. make lint -- --core | make typecheck -- --cli --modules"
	@echo "    Variable form: SECTION=modules or SECTIONS=\"core modules\""
	@echo "  MODULE=blog               - Limit the modules scope to one module (e.g. make MODULE=blog test -- --modules)"
	@echo "  QUIET=1                   - Capture output only; commands and gates stay identical"
	@echo "  PYTEST_XDIST_WORKERS=0|N  - Serial run (0) or pinned worker count (default: auto)"
	@echo "  JOBS=N                    - Cap concurrent module workers for test-integration (default: unlimited)"
	@echo "  CI_PARALLEL=0             - Run make ci serially (static gates, then coverage before integration)"
	@echo "  CHECK_PARALLEL=0          - Run make check's repository gates serially after the unit tests"
	@echo ""
	@echo "Docs:"
	@echo "  make docs                 - Mirror docs/contrib guides into .cursor/rules"
	@echo ""
	@echo "Build & Publish:"
	@echo "  make build                - Build every coordinated-release distribution (roster order)"
	@echo "  make build-core           - Build the quickscale_core wheel through the one shared core-build step"
	@echo "  make publish-build        - Build one release candidate (no publish)"
	@echo "  make publish-test         - Build/verify/smoke one candidate, publish to TestPyPI"
	@echo "  make publish-prod         - Build/verify/smoke one candidate, publish to production PyPI"
	@echo "  make publish-full         - Build/verify/smoke one candidate, publish TestPyPI, confirm, PyPI"
	@echo "  make publish-module MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha> - Publish module to split branch"
	@echo "  make publish-modules      - Publish every outdated module, each against its own freshly observed remote SHA"
	@echo "  make publish-module-status - Show split-branch status for all modules"
	@echo "  make check-module-seals   - Fail when a module changed after its split tag was sealed"
	@echo "  make release-tag-check    - Before pushing a release tag: run what only the tag run checks, on HEAD"
	@echo "  make publish-modules-outdated - [DISABLED SA117 Phase 4] Check status; publish observed outdated branches or recover confirmed absent branches"
	@echo "  make seal-module          - Seal one split-branch tag (MODULE=<name> VERSION=<version> [PREVIOUS_VERSION=<version>])"
	@echo "  make seal-modules         - Seal all split-branch tags (VERSION=<version> [PREVIOUS_VERSION=<version>])"
	@echo "                             Requires repo-local credential.helper, user.name, and user.email; global/system Git config is ignored"
	@echo "  make seal-status          - Show seal status (VERSION=<version>)"
	@echo "  make clean                - Remove build artifacts"
	@echo ""
	@echo "Legacy:"
	@echo "  make legacy-mount         - Create symlink to ../quickscale-legacy"
	@echo "  make legacy-unmount       - Remove legacy symlink"
	@echo "  make legacy-status        - Show legacy symlink status"
	@echo ""
	@echo "Repository gates (auto-run by \`make check\` — run solo only to debug drift):"
	@# BEGIN GENERATED: makefile-gate-help
	@echo "  make check-core-compat            - Module core imports resolve, and the lockstep pin matches VERSION"
	@echo "  make check-module-core-imports    - Module code imports only from quickscale_core.runtime"
	@echo "  make check-module-app-declaration - Evidence-bearing modules declare Django apps wiring"
	@echo "  make check-org-context-primitives - No external use of privatized org-context primitives"
	@echo "  make check-csrf-exempt            - Every csrf_exempt callsite is paired with CSRF/signature enforcement"
	@echo "  make check-commit-testimony       - Behavioural commits carry a vNN or vN.NN.N roadmap reference"
	@echo "  make check-project-contract-vintage - Generated-project contract changes declare a fresh adoption step id"
	@echo "  make check-dependency-vulnerabilities - Blocking Trivy dependency vulnerability and generated Dockerfile misconfiguration scan"
	@echo "  make check-security-static-analysis  - Blocking Bandit static security scan"
	@echo "  make check-website-migration-smoke      - Exercise fresh-first website migration on isolated generated fixtures"
	@echo "  make check-generated-deploy-posture  - Run Django's deployment checks on a freshly generated project in both forwarding cells"
	@echo "  make check-workflow-security      - Blocking zizmor scan: action pinning and top-level workflow permissions"
	@echo "  make check-secret-scanning        - Blocking gitleaks tree and history scan with expiring suppressions"
	@echo "  make check-module-conventions     - Module Conventions rule 40 conformance check over every manifest and module source"
	@echo "  make check-split-facade-imports   - Reject a private module importing a facade in its distribution (SA234)"
	@echo "  make check-gate-suites            - Run all registered scripts test suites without cache or product coverage"
	@echo "  make check-migration-freeze      - Frozen module migrations keep their recorded content identity"
	@echo "  make check-security-negative-probes - Prove the security gates fail closed on known-bad inputs (alias: make security-negative-probes)"
	@echo "  make check-generated-workflow-lint - Render a generated project and lint its workflows with actionlint"
	@echo "  make check-migration-hashes     - Verify the module migration hash manifest is current"
	@echo "  make release-check-module-seals - Fail when a module changed after its split tag was sealed"
	@echo "  make ui-snapshots - Compare kit and generated-page PNG references in the pinned Playwright image"
	@# END GENERATED: makefile-gate-help
	@echo "  make manifest-sync                - Materialize the bundled module manifests for a build"
	@echo "  make security-negative-probes     - Verify scanner finding exit contracts and the known-bad Dockerfile gate control"
	@echo "  make refresh-action-pins          - Operator: refresh SHA-pinned actions to their latest releases (CHECK=1 reports only)"
	@echo "  make isolation-conformance         - Run the PostgreSQL isolation-conformance suite"
	@echo "  make check-gate-parity            - SA259: verify every generated gate-wiring file is current (exit 0 = current, 1 = drift)"
	@echo "  make check-ci-gate-generation     - SA122b: verify registry-bound generated wiring is current (workflows, gates.mk, docs table, local arms, Makefile help)"
	@echo ""
	@echo "Release-only tooling (maintainers):"
	@echo "  make help-release         - SA117 scope, publication, and module-apply gates"
	@echo ""
	@echo "Version Management:"
	@echo "  make version-check        - Verify VERSION matches all pyproject.toml files"
	@echo "  make version-update       - Update all versioned files from VERSION"
	@echo "  make bump-version X.Y.Z   - Set new version and update all files"

# Maintainer-only help.  The SA117 scope/publication/apply targets are run by hand
# on release day and by nothing else -- no CI workflow, no gate_registry.json entry,
# and their scripts' only callers are their own tests.  Keeping eleven of them in
# `make help` gave release ceremony the same visual weight as `make test` for a
# developer reading the list daily, so they live here instead.  The block itself is
# still rendered from scripts/sa117_scope.json, which SA124 made the strict authority
# over the help facts; Make owns placement only, and this changes placement alone.
help-release:
	@$(PYTHON) scripts/check_sa117_scope.py --render-make-help --profile make

# --- Setup ---

# Bootstrap full development environment (Python check + poetry install)
bootstrap:
	@scripts/bootstrap.sh

# Setup development environment (alias kept for familiarity)
setup:
	@scripts/bootstrap.sh
	@poetry install
	@echo "✅ Dependencies and system checks complete!"
install:
	@scripts/install_global.sh

# Run beta-site migration using the fresh-first workflow on a throwaway recipient.
website-migrate-fresh:
	@set -e; \
	donor=$(call shell_quote,$(call transport_value,DONOR)); \
	recipient=$(call shell_quote,$(call transport_value,RECIPIENT)); \
	report=$(call shell_quote,$(call transport_value,REPORT)); \
	dry_run=$(call shell_quote,$(call transport_value,DRY_RUN)); \
	if [ -z "$$donor" ] || [ -z "$$recipient" ]; then \
		echo "Error: DONOR and RECIPIENT are required absolute paths (optional: DRY_RUN=1 REPORT=/abs/path/report.json)."; \
		exit 1; \
	fi; \
	dry_run_args=""; \
	if [ "$$dry_run" = "1" ] || [ "$$dry_run" = "true" ] || [ "$$dry_run" = "yes" ]; then \
		dry_run_args="--dry-run"; \
	fi; \
	if [ -n "$$report" ]; then \
		poetry run python scripts/website_migrate.py fresh-first \
			--donor "$$donor" \
			--recipient "$$recipient" \
			$$dry_run_args \
			--report-path "$$report"; \
	else \
		poetry run python scripts/website_migrate.py fresh-first \
			--donor "$$donor" \
			--recipient "$$recipient" \
			$$dry_run_args; \
	fi

# Run one website-migration iteration: regenerate the recipient from the donor's
# quickscale.yml through the shipped apply command, then run the fresh-first
# workflow against the regenerated recipient.
website-migrate-iterate:
	@set -e; \
	donor=$(call shell_quote,$(call transport_value,DONOR)); \
	recipient=$(call shell_quote,$(call transport_value,RECIPIENT)); \
	report=$(call shell_quote,$(call transport_value,REPORT)); \
	dry_run=$(call shell_quote,$(call transport_value,DRY_RUN)); \
	baseline=$(call shell_quote,$(call transport_value,BASELINE)); \
	if [ -z "$$donor" ] || [ -z "$$recipient" ]; then \
		echo "Error: DONOR and RECIPIENT are required absolute paths (optional: DRY_RUN=1 BASELINE=1 REPORT=/abs/path/report.json)."; \
		exit 1; \
	fi; \
	iterate_args=""; \
	if [ "$$dry_run" = "1" ] || [ "$$dry_run" = "true" ] || [ "$$dry_run" = "yes" ]; then \
		iterate_args="--dry-run"; \
	fi; \
	if [ "$$baseline" = "1" ] || [ "$$baseline" = "true" ] || [ "$$baseline" = "yes" ]; then \
		iterate_args="$$iterate_args --existing-recipient"; \
	fi; \
	if [ -n "$$report" ]; then \
		poetry run python scripts/website_migrate.py iterate \
			--donor "$$donor" \
			--recipient "$$recipient" \
			$$iterate_args \
			--report-path "$$report"; \
	else \
		poetry run python scripts/website_migrate.py iterate \
			--donor "$$donor" \
			--recipient "$$recipient" \
			$$iterate_args; \
	fi

# --- Testing ---

# Run all tests
test:
	@set -e; \
	$(RESET_FAILURE_CACHES); \
	$(call RECORD_FAILURES_ON_FAIL,unit); \
	$(FOCUS_BANNER_CMD); \
	if [ "$(strip $(ACTIVE_SECTIONS))" = "$(strip $(DEFAULT_SECTIONS))" ] && [ -z "$(MODULE)" ]; then \
		$(MAKE) test-unit && $(MAKE) test-integration; \
		exit 0; \
	fi; \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "ℹ️ quickscale has no test suite to run."; \
	fi; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Testing quickscale_core..."; \
		$(PYTHON) -m pytest $(WS_TESTS_core) -q --tb=short -m "not e2e" \
			$(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS); \
	fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Testing quickscale_cli..."; \
		$(PYTHON) -m pytest $(WS_TESTS_cli) -q --tb=short -m "not e2e" \
			$(CLI_TEST_COV_ARGS) $(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS); \
	fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Testing quickscale_ui..."; \
		$(PYTHON) -m pytest $(WS_TESTS_ui) -q --tb=short -m "not e2e and not browser" \
			$(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS); \
	fi; \
	if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
		if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
			echo "Error: MODULE=$(MODULE) does not exist."; \
			exit 1; \
		fi; \
		mod_found=0; \
		for mod in $(MODULE_DIRS); do \
			if [ -d "$$mod/tests" ]; then \
				mod_found=1; \
				mod_name=$$(basename "$$mod"); \
				echo "📦 Testing module: $$mod_name..."; \
				module_pythonpath="$$mod:."; \
				if [ -d "$$mod/src" ]; then \
					module_pythonpath="$$module_pythonpath:$$mod/src"; \
				fi; \
				for sibling in quickscale_modules/*; do \
					if [ "$$sibling" != "$$mod" ] && [ -d "$$sibling/src" ]; then \
						module_pythonpath="$$module_pythonpath:$$sibling/src"; \
					fi; \
				done; \
				if [ -n "$$PYTHONPATH" ]; then \
					module_pythonpath="$$module_pythonpath:$$PYTHONPATH"; \
				fi; \
				PYTHONPATH="$$module_pythonpath" $(PYTHON) -m pytest "$$mod/tests/" -q --tb=short -o "addopts=" -m "not e2e" -p pytest_django --ds=tests.settings $(PYTEST_FOCUS_ARGS); \
			fi; \
		done; \
		if [ "$$mod_found" -eq 0 ]; then \
			echo "ℹ️ No module test suites matched the current filters."; \
		fi; \
	fi

# Run DB-free unit tests only (core + CLI + UI kit, no modules — use test-integration for modules)
#
# When no focused selection is active, PYTEST_XDIST_WORKERS is an integer of at
# least eight, and at least two of core/CLI/UI are active, the sections run as
# concurrent worker pools through scripts/run_unit_sections.sh: each owns its
# COVERAGE_FILE and HTML report directory, the worker budget is split across
# them, and logs replay in section order.  Focused K=/ARGS= runs,
# PYTEST_XDIST_WORKERS=0, and single-section runs keep the sequential recipe.
test-unit:
	@set -e; \
	$(RESET_FAILURE_CACHES); \
	unit_failed_sections_file="$$(mktemp "$${TMPDIR:-/tmp}/quickscale-unit-failed.XXXXXX")"; \
	unit_signal_cleanup() { rm -f "$$unit_failed_sections_file" 2>/dev/null || true; trap - EXIT; exit 143; }; \
	trap unit_signal_cleanup TERM INT HUP; \
	$(call RECORD_FAILURES_ON_FAIL,unit,unit_failed_sections_file); \
	$(FOCUS_BANNER_CMD); \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "ℹ️ quickscale has no test suite to run."; \
	fi; \
	unit_sections=""; \
	unit_section_count=0; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then unit_sections="$$unit_sections core"; unit_section_count=$$((unit_section_count + 1)); fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then unit_sections="$$unit_sections cli"; unit_section_count=$$((unit_section_count + 1)); fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then unit_sections="$$unit_sections ui"; unit_section_count=$$((unit_section_count + 1)); fi; \
	unit_parallel=0; \
	case "$(PYTEST_XDIST_WORKERS)" in \
		''|*[!0-9]*) : ;; \
		*) if [ "$(PYTEST_XDIST_WORKERS)" -ge 8 ] && [ "$$unit_section_count" -ge 2 ]; then unit_parallel=1; fi ;; \
	esac; \
	if [ "$$unit_parallel" = 1 ] && [ -z "$(PYTEST_FOCUSED)" ]; then \
		echo "🚀 Unit sections run concurrently ($$unit_section_count sections, PYTEST_XDIST_WORKERS=$(PYTEST_XDIST_WORKERS); focused and serial runs stay sequential)."; \
		PYTHON=$(call shell_quote,$(PYTHON)) \
		UNIT_SECTIONS="$$unit_sections" \
		PYTEST_XDIST_WORKERS='$(PYTEST_XDIST_WORKERS)' \
		PYTEST_TIMEOUT_ARGS=$(call shell_quote,$(PYTEST_TIMEOUT_ARGS)) \
		WS_TESTS_core=$(call shell_quote,$(WS_TESTS_core)) \
		WS_TESTS_cli=$(call shell_quote,$(WS_TESTS_cli)) \
		WS_TESTS_ui=$(call shell_quote,$(WS_TESTS_ui)) \
		CORE_UNIT_COV_ARGS=$(call shell_quote,$(CORE_UNIT_COV_ARGS_CONCURRENT)) \
		CLI_UNIT_COV_ARGS=$(call shell_quote,$(CLI_UNIT_COV_ARGS_CONCURRENT)) \
		UI_UNIT_COV_ARGS=$(call shell_quote,$(UI_UNIT_COV_ARGS_CONCURRENT)) \
		UNIT_FAILED_SECTIONS_FILE="$$unit_failed_sections_file" \
		QUIET=$(call shell_quote,$(QUIET)) \
		"$(MAKEFILE_ROOT)scripts/run_unit_sections.sh"; \
	else \
		if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
			echo "📦 Unit testing quickscale_core..."; \
			$(PYTHON) -m pytest $(WS_TESTS_core) -q --tb=short -m "not integration and not e2e" \
				$(PYTEST_XDIST_ARGS) $(PYTEST_TIMEOUT_ARGS) \
				$(CORE_UNIT_COV_ARGS) $(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS) || { printf 'core\n' >> "$$unit_failed_sections_file"; false; }; \
		fi; \
		if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
			echo "📦 Unit testing quickscale_cli..."; \
			$(PYTHON) -m pytest $(WS_TESTS_cli) -q --tb=short -m "not integration and not e2e" \
				$(PYTEST_XDIST_ARGS) $(PYTEST_TIMEOUT_ARGS) \
				$(CLI_UNIT_COV_ARGS) $(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS) || { printf 'cli\n' >> "$$unit_failed_sections_file"; false; }; \
		fi; \
		if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
			echo "📦 Unit testing quickscale_ui..."; \
			$(PYTHON) -m pytest $(WS_TESTS_ui) -q --tb=short -m "not integration and not e2e and not browser" \
				$(PYTEST_XDIST_ARGS) $(PYTEST_TIMEOUT_ARGS) \
				$(UI_UNIT_COV_ARGS) $(PYTEST_FOCUS_COV_ARGS) $(PYTEST_FOCUS_ARGS) || { printf 'ui\n' >> "$$unit_failed_sections_file"; false; }; \
		fi; \
	fi; \
	if [ -n "$(filter modules,$(SECTION_VARS) $(SELECTED_SECTIONS))" ]; then \
		echo ""; \
		echo "❌ Module test suites have moved from test-unit to test-integration."; \
		echo ""; \
		echo "   To run module integration tests (requires PostgreSQL), use:"; \
		echo "     make test-integration"; \
		echo ""; \
		echo "   Or use the 'test' target for mixed unit + integration runs:"; \
		echo "     make MODULE=<name> test -- --modules"; \
		echo ""; \
		exit 1; \
	fi

# Run integration tests (module suites — requires PostgreSQL 18 with a
# LOGIN CREATEDB NOINHERIT NOBYPASSRLS NOSUPERUSER role).  Sets QS_ALLOW_BYPASSRLS=0
# by default so the SA58 boot guard stays active against the restricted role.
# Override explicitly per-suite (SA14.4 hatch) for tests that need BYPASSRLS.
# A focused run also sets _QS_SKIP_COVERAGE_GATE=1: the per-module mean-coverage
# check is as meaningless on a narrowed selection as the unit lane's gate is.
# MODULE=<name> scopes the run to quickscale_modules/<name> (validated the same
# way the `test` target validates MODULE at line ~434) and composes with K=.
# A single-module run always skips the cross-module coverage-mean gate (one
# module's coverage is not the repo mean) but keeps the per-file 80% floor;
# with no MODULE, today's all-module behaviour and its mean gate are unchanged.
test-integration:
	@if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
		echo "Error: MODULE=$(MODULE) does not exist."; \
		exit 1; \
	fi
	@$(FOCUS_BANNER_CMD)
	@set -e; \
	$(RESET_FAILURE_CACHES); \
	$(call RECORD_FAILURES_ON_FAIL,integration); \
	if [ "$${GITHUB_ACTIONS:-}" = "true" ]; then \
		_QS_TEST_MODULE=$(call shell_quote,$(MODULE)) _QS_INTEGRATION_JOBS=$(call shell_quote,$(JOBS_TRANSPORT)) $(if $(PYTEST_FOCUSED),_QS_SKIP_COVERAGE_GATE=1 ,)scripts/test_integration.sh $(if $(PYTEST_FOCUSED),-- $(PYTEST_FOCUS_ARGS),); \
	else \
		_QS_TEST_MODULE=$(call shell_quote,$(MODULE)) _QS_INTEGRATION_JOBS=$(call shell_quote,$(JOBS_TRANSPORT)) $(if $(PYTEST_FOCUSED),_QS_SKIP_COVERAGE_GATE=1 ,)scripts/provision_ci_postgres.sh run --profile restricted -- scripts/test_integration.sh $(if $(PYTEST_FOCUSED),-- $(PYTEST_FOCUS_ARGS),); \
	fi

# Run ONLY the BYPASSRLS-privileged tests (the `-m bypass_rls` migration/DDL
# proofs that the default NOBYPASSRLS integration run deselects). Kept separate on
# purpose: it requires a DB role WITH the BYPASSRLS attribute, whereas the main
# suite must stay NOBYPASSRLS so RLS-enforcement/boundary tests remain honest.
# The `-m bypass_rls` filter deselects the restricted-role boundary tests, so a
# BYPASSRLS role never produces false isolation failures. Coverage gate is
# skipped since this deliberately runs a small subset.
#
# Requires: QS_*_DB_USER pointed at a LOGIN CREATEDB BYPASSRLS role (see
# scripts/test_isolation_conformance.sh for the role-creation pattern).
# Intended for a nightly/manual CI job, not the fast pre-commit gate.
test-bypassrls:
	@if [ "$${GITHUB_ACTIONS:-}" = "true" ]; then \
		QS_ALLOW_BYPASSRLS=1 _QS_SKIP_COVERAGE_GATE=1 \
			scripts/test_integration.sh -- -m bypass_rls; \
	else \
		_QS_SKIP_COVERAGE_GATE=1 \
			scripts/provision_ci_postgres.sh run --profile bypassrls -- \
			scripts/test_integration.sh -- -m bypass_rls; \
	fi

# Run E2E tests (starts PostgreSQL container, installs Playwright browsers)
test-e2e:
	@$(FOCUS_BANNER_CMD)
	@set -e; \
	$(RESET_FAILURE_CACHES); \
	$(call RECORD_FAILURES_ON_FAIL,e2e); \
	scripts/test_e2e.sh $(PYTEST_FOCUS_ARGS)

# Regenerate the kit and generated-page PNG references inside the pinned
# Playwright image. Review every changed PNG before committing it.
ui-snapshots-update:
	@scripts/ui_snapshots.sh update

# Run tests with coverage (90% equal-weight package mean, 80% per-file threshold)
#
# Measurement phases run concurrently through scripts/run_coverage_phases.sh:
#   Phase 1 core + CLI, Phase 1 UI kit and Phase 2 backups each write their own
#   COVERAGE_FILE, so they run at once.  Phase 1 gets one worker fewer than
#   PYTEST_XDIST_WORKERS and the UI kit phase one worker (a budget of 1 leaves
#   Phase 1 serial; `auto` runs the UI kit serially); the backups phase stays
#   serial because worker database suffixes do not match the backup URL.
#   Phase 2 measures quickscale_core and the backups module: the local-CI
#   overlap hands that data file to the integration stage, which reuses the
#   module measurement instead of running the backups suite again.  The
#   combined report omits module paths, so `make test-cov`'s package set and
#   thresholds are unchanged.
#   Backups runs when PostgreSQL and the DR tools are available; set
#   REQUIRE_BACKUPS_COVERAGE=1 to fail instead of skipping.
# Phase 3: Combined coverage report (threshold deferred via --fail-under=0);
#          it runs only after every measurement phase joined.
# Phase 4: Explicit dual-threshold policy check via check_coverage_policy.py
#          (90% equal-weight package mean + 80% per-file minimum).
# Phase 5: Final exit code (test failures are captured but coverage is always reported).
#
# `_QS_CI_COVERAGE_DIR` lets the local-CI stage runner own the coverage
# directory, so the integration stage can read the Phase 2 data after this
# target exits; an unset value keeps today's private temporary directory.  The
# combine keeps its phase inputs (`--keep`), and the recipe copies the phase-2
# file to a dedicated handoff path before the report commands, whose implicit
# combine deletes every `combined.*` input; the copy is what survives for the
# integration stage.
#
# Usage:
#   make test-cov                          — standalone (backups optional)
#   make test-cov REQUIRE_BACKUPS_COVERAGE=1 — CI mode (backups required)
#   make test-cov QUIET=1                  — same phases with output captured
#
# Under _QS_COVERAGE_GATE_STATUS=<file> (set by scripts/check_ci_locally.sh)
# the recipe writes `passed` there only when the coverage policy ran and
# passed, `failed` otherwise: the local-CI recorder then keeps the whole
# coverage stage in `make retry`, because a focused rerun of the failing tests
# never rechecks the policy.
test-cov:
	@set -e; \
	if [ -n "$(QUIET)" ]; then \
		q_cov_log=$$(mktemp "$${TMPDIR:-/tmp}/quickscale-test-cov.XXXXXX"); \
		$(MAKE) test-cov QUIET= > "$$q_cov_log" 2>&1 || { cat "$$q_cov_log"; rm -f "$$q_cov_log"; exit 1; }; \
		rm -f "$$q_cov_log"; \
		exit 0; \
	fi; \
	overall_exit=0; \
	gate_status_file="$${_QS_COVERAGE_GATE_STATUS:-}"; \
	if [ -n "$$gate_status_file" ]; then printf 'failed\n' > "$$gate_status_file" || true; fi; \
	coverage_dir="$${_QS_CI_COVERAGE_DIR:-}"; \
	coverage_dir_owned=false; \
	if [ -z "$$coverage_dir" ]; then \
		coverage_dir=$$(mktemp -d "$${TMPDIR:-/tmp}/quickscale-test-cov.XXXXXX"); \
		coverage_dir_owned=true; \
	elif [ ! -d "$$coverage_dir" ]; then \
		echo "ERROR: _QS_CI_COVERAGE_DIR does not exist: $$coverage_dir"; \
		exit 1; \
	fi; \
	phase1_file="$$coverage_dir/combined.phase1"; \
	phase1_ui_file="$$coverage_dir/combined.phase1_ui"; \
	phase2_file="$$coverage_dir/combined.phase2"; \
	combined_file="$$coverage_dir/combined"; \
	printf '%s\n' "$$phase2_file" > "$$coverage_dir/phase2-data-file"; \
	cleanup_coverage() { if [ "$$coverage_dir_owned" = true ]; then rm -rf "$$coverage_dir"; fi; }; \
	record_failure() { \
		failure_exit="$$1"; \
		if [ "$$overall_exit" -eq 0 ]; then \
			overall_exit="$$failure_exit"; \
		fi; \
	}; \
	trap cleanup_coverage EXIT; \
	trap 'exit 130' INT; \
	trap 'exit 143' TERM; \
	trap 'exit 129' HUP; \
	echo "📦 Coverage measurement phases — core + CLI, UI kit and backups run concurrently (backups when PostgreSQL is available)..."; \
	set +e; \
	PYTHON=$(call shell_quote,$(PYTHON)) \
	COVERAGE_DIR="$$coverage_dir" \
	COV_PHASE1_FILE="$$phase1_file" \
	COV_PHASE1_UI_FILE="$$phase1_ui_file" \
	COV_PHASE2_FILE="$$phase2_file" \
	COV_PHASE1_TESTS=$(call shell_quote,$(TEST_DIRS)) \
	COV_UI_TESTS=$(call shell_quote,$(WS_TESTS_ui)) \
	PYTEST_XDIST_WORKERS=$(call shell_quote,$(call transport_value,PYTEST_XDIST_WORKERS)) \
	REQUIRE_BACKUPS_COVERAGE=$(call shell_quote,$(call transport_value,REQUIRE_BACKUPS_COVERAGE)) \
	"$(MAKEFILE_ROOT)scripts/run_coverage_phases.sh"; \
	runner_exit=$$?; \
	set -e; \
	phase1_exit=""; phase1_ui_exit=""; phase2_attempted=""; phase2_exit=""; \
	if [ -f "$$coverage_dir/phase-status" ]; then . "$$coverage_dir/phase-status"; fi; \
	phase_status_complete() { \
		case "$$1" in ''|*[!0-9]*) return 1;; esac; \
		case "$$2" in ''|*[!0-9]*) return 1;; esac; \
		case "$$3" in 0|1) ;; *) return 1;; esac; \
		case "$$4" in ''|*[!0-9]*) return 1;; esac; \
		return 0; \
	}; \
	if ! phase_status_complete "$$phase1_exit" "$$phase1_ui_exit" "$$phase2_attempted" "$$phase2_exit"; then \
		if [ "$$runner_exit" -eq 0 ]; then runner_exit=1; fi; \
		echo "❌ Coverage measurement phases produced an incomplete status; treating the run as failed (exit $$runner_exit)."; \
		exit "$$runner_exit"; \
	fi; \
	if [ "$$phase1_exit" -ne 0 ]; then \
		echo "⚠️  Phase 1 — Core/CLI tests had failures (exit $$phase1_exit) — coverage data still captured"; \
		record_failure "$$phase1_exit"; \
	fi; \
	if [ "$$phase1_ui_exit" -ne 0 ]; then \
		echo "⚠️  Phase 1 — UI kit tests had failures (exit $$phase1_ui_exit) — coverage data still captured"; \
		record_failure "$$phase1_ui_exit"; \
	fi; \
	phase1_missing=false; \
	if [ ! -f "$$phase1_file" ]; then \
		echo "❌ Phase 1 — Expected coverage data file is missing: $$phase1_file"; \
		record_failure 1; \
		phase1_missing=true; \
	fi; \
	if [ ! -f "$$phase1_ui_file" ]; then \
		echo "❌ Phase 1 — Expected UI coverage data file is missing: $$phase1_ui_file"; \
		record_failure 1; \
		phase1_missing=true; \
	fi; \
	backups_required=false; \
	if [ -n "$(REQUIRE_BACKUPS_COVERAGE)" ]; then backups_required=true; fi; \
	required_backups_missing=false; \
	if [ "$$phase2_attempted" = "1" ]; then \
		if [ "$$phase2_exit" -ne 0 ]; then \
			echo "⚠️  Phase 2 — Backups-module tests had failures (exit $$phase2_exit) — coverage data still captured"; \
			record_failure "$$phase2_exit"; \
		fi; \
		if [ ! -f "$$phase2_file" ]; then \
			echo "❌ Phase 2 — Expected coverage data file is missing: $$phase2_file"; \
			if [ "$$phase2_exit" -eq 0 ]; then record_failure 1; fi; \
			if [ "$$backups_required" = true ]; then required_backups_missing=true; fi; \
		fi; \
	else \
		if [ "$$phase2_exit" -ne 0 ]; then \
			echo "⚠️  Phase 2 — Backups phase failed before reporting coverage data (exit $$phase2_exit)"; \
			record_failure "$$phase2_exit"; \
		fi; \
		if [ "$$backups_required" = true ]; then \
			if [ "$$phase2_exit" -eq 0 ]; then record_failure 1; fi; \
			required_backups_missing=true; \
		fi; \
	fi; \
	if [ "$$overall_exit" -eq 0 ] && [ "$$runner_exit" -ne 0 ]; then \
		echo "⚠️  Coverage measurement runner exited $$runner_exit without a recorded phase failure"; \
		record_failure "$$runner_exit"; \
	fi; \
	phase2_handoff_file="$$coverage_dir/phase2-handoff"; \
	if [ "$$coverage_dir_owned" = false ] && [ -f "$$phase2_file" ]; then \
		if cp "$$phase2_file" "$$phase2_handoff_file"; then \
			if printf '%s\n' "$$phase2_handoff_file" > "$$coverage_dir/phase2-data-file.tmp" \
				&& mv "$$coverage_dir/phase2-data-file.tmp" "$$coverage_dir/phase2-data-file"; then \
				:; \
			else \
				rm -f "$$coverage_dir/phase2-data-file.tmp" 2>/dev/null || true; \
				echo "⚠️  Could not publish the phase-2 handoff declaration; the integration stage will report it missing"; \
			fi; \
		else \
			echo "⚠️  Could not publish the phase-2 handoff copy; the integration stage will report it missing"; \
		fi; \
	fi; \
	if [ "$$phase1_missing" = false ] && [ "$$required_backups_missing" = false ]; then \
		echo "📊 Phase 3 — Combining isolated coverage data and generating report (threshold deferred to Phase 4)..."; \
		set +e; \
		$(PYTHON) -m coverage combine --keep --data-file="$$combined_file" "$$coverage_dir"; \
		combine_exit=$$?; \
		set -e; \
		if [ $$combine_exit -ne 0 ]; then \
			echo "⚠️  Phase 3 — Coverage combine failed (exit $$combine_exit)"; \
			record_failure "$$combine_exit"; \
		elif [ ! -f "$$combined_file" ]; then \
			echo "❌ Phase 3 — Coverage combine did not create the expected data file: $$combined_file"; \
			record_failure 1; \
		else \
			set +e; \
			$(PYTHON) -m coverage html --data-file="$$combined_file" --omit='quickscale_modules/*'; \
			html_exit=$$?; \
			$(PYTHON) -m coverage report --data-file="$$combined_file" --omit='quickscale_modules/*' --fail-under=0; \
			report_exit=$$?; \
			$(PYTHON) -m coverage json --data-file="$$combined_file" --omit='quickscale_modules/*'; \
			json_exit=$$?; \
			set -e; \
			if [ $$html_exit -ne 0 ]; then \
				echo "⚠️  Phase 3 — Coverage HTML report failed (exit $$html_exit)"; \
				record_failure "$$html_exit"; \
			fi; \
			if [ $$report_exit -ne 0 ]; then \
				echo "⚠️  Phase 3 — Coverage report failed (exit $$report_exit)"; \
				record_failure "$$report_exit"; \
			fi; \
			if [ $$json_exit -ne 0 ] || [ ! -f coverage.json ]; then \
				if [ $$json_exit -ne 0 ]; then \
					echo "⚠️  Phase 3 — Coverage JSON report failed (exit $$json_exit)"; \
				else \
					echo "❌ Phase 3 — Coverage JSON report did not create coverage.json"; \
				fi; \
				if [ $$json_exit -ne 0 ]; then record_failure "$$json_exit"; else record_failure 1; fi; \
			else \
				echo "🔍 Phase 4 — Checking coverage policy (90% equal-weight package mean, 80% per-file)..."; \
				set +e; \
				$(PYTHON) scripts/check_coverage_policy.py coverage.json; \
				policy_exit=$$?; \
				set -e; \
				if [ $$policy_exit -ne 0 ]; then \
					echo "⚠️  Phase 4 — Coverage policy check failed (exit $$policy_exit)"; \
					record_failure "$$policy_exit"; \
				elif [ -n "$$gate_status_file" ]; then \
					printf 'passed\n' > "$$gate_status_file" || true; \
				fi; \
			fi; \
		fi; \
	else \
		echo "⚠️  Phase 3 — Skipping coverage combine because required coverage inputs are missing"; \
	fi; \
	if [ -f coverage.json ]; then echo "📊 Coverage report: htmlcov/index.html"; fi; \
	exit $$overall_exit

# Run the coverage policy helper test suite independently.
# This verifies the helper's arithmetic, validation, and fail-closed
# behaviour before the main test-cov pipeline uses it.
test-cov-policy:
	@$(PYTHON) -m pytest scripts/test_ci_coverage_policy.py -q --tb=short

# Run the worker-pool and concurrent E2E lane harness tests.
# These are fast, self-contained, and do not require PostgreSQL or Docker.
test-integration-worker-pool:
	@$(PYTHON) -m pytest scripts/test_integration_worker_pool.py scripts/test_e2e_parallel.py -q --tb=short

# Run TP1 local-CI fan-out, signal-lifecycle, and serial/post-static tests.
# Standalone debugging entrypoint: check-gate-suites already runs this file in
# `make ci` and `make check`, so ci does not repeat it as a prerequisite. The
# test fixture replaces make/poetry, so a direct call cannot recurse through ci.
test-ci-local-parallel:
	@$(PYTHON) -m pytest scripts/test_ci_local_parallel.py -q --tb=short

# Hermetic contract suite for the single PostgreSQL environment authority.
# The suite uses PATH shims and never needs a PostgreSQL server or Docker.
test-postgres-provisioning:
	@$(PYTHON) -m pytest scripts/test_provision_ci_postgres.py -q --tb=short -o addopts= --no-cov -p no:cacheprovider

# --- Lint / Format ---

# Run linting (check only, no changes)
lint:
	@set -e; \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Linting quickscale..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_quickscale); \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $(WS_SRC_quickscale); \
	fi; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Linting quickscale_core..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_core) $(WS_TESTS_core); \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $(WS_SRC_core) $(WS_TESTS_core); \
	fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Linting quickscale_cli..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_cli) $(WS_TESTS_cli); \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $(WS_SRC_cli) $(WS_TESTS_cli); \
	fi; \
	if [ -n "$(filter devtools,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Linting quickscale_devtools..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_devtools); \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $(WS_SRC_devtools); \
	fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Linting quickscale_ui..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_ui) $(WS_TESTS_ui); \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $(WS_SRC_ui) $(WS_TESTS_ui); \
	fi; \
	if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
		if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
			echo "Error: MODULE=$(MODULE) does not exist."; \
			exit 1; \
		fi; \
		mod_found=0; \
		for mod in $(MODULE_DIRS); do \
			if [ -d "$$mod/src" ]; then \
				mod_found=1; \
				mod_name=$$(basename "$$mod"); \
				echo "📦 Linting module: $$mod_name..."; \
				lint_args="$$mod/src"; \
				if [ -d "$$mod/tests" ]; then \
					lint_args="$$lint_args $$mod/tests"; \
				fi; \
				$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $$lint_args; \
				$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) --check $$lint_args; \
			fi; \
		done; \
		if [ "$$mod_found" -eq 0 ]; then \
			echo "ℹ️ No modules matched the current filters."; \
		fi; \
	fi
	@echo "✅ Linting passed!"

# Run linting with auto-fix
lint-fix:
	@set -e; \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Lint-fixing quickscale..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_quickscale) --fix; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_quickscale); \
	fi; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Lint-fixing quickscale_core..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_core) $(WS_TESTS_core) --fix; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_core) $(WS_TESTS_core); \
	fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Lint-fixing quickscale_cli..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_cli) $(WS_TESTS_cli) --fix; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_cli) $(WS_TESTS_cli); \
	fi; \
	if [ -n "$(filter devtools,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Lint-fixing quickscale_devtools..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_devtools) --fix; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_devtools); \
	fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Lint-fixing quickscale_ui..."; \
		$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_ui) $(WS_TESTS_ui) --fix; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_ui) $(WS_TESTS_ui); \
	fi; \
	if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
		if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
			echo "Error: MODULE=$(MODULE) does not exist."; \
			exit 1; \
		fi; \
		mod_found=0; \
		for mod in $(MODULE_DIRS); do \
			if [ -d "$$mod/src" ]; then \
				mod_found=1; \
				mod_name=$$(basename "$$mod"); \
				echo "📦 Lint-fixing module: $$mod_name..."; \
				lint_args="$$mod/src"; \
				if [ -d "$$mod/tests" ]; then \
					lint_args="$$lint_args $$mod/tests"; \
				fi; \
				$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $$lint_args --fix; \
				$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $$lint_args; \
			fi; \
		done; \
		if [ "$$mod_found" -eq 0 ]; then \
			echo "ℹ️ No modules matched the current filters."; \
		fi; \
	fi
	@echo "✅ Linting fixed!"

# Run type checking (uses mypy.ini config from project root)
typecheck:
	@set -e; \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Type checking quickscale..."; \
		$(PYTHON) -m mypy $(WS_SRC_quickscale) --show-error-codes; \
	fi; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Type checking quickscale_core..."; \
		$(PYTHON) -m mypy $(WS_SRC_core) --show-error-codes; \
	fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Type checking quickscale_cli..."; \
		$(PYTHON) -m mypy $(WS_SRC_cli) --show-error-codes; \
	fi; \
	if [ -n "$(filter devtools,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Type checking quickscale_devtools..."; \
		$(PYTHON) -m mypy $(WS_SRC_devtools) --show-error-codes; \
	fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Type checking quickscale_ui..."; \
		$(PYTHON) -m mypy $(WS_SRC_ui) --show-error-codes; \
	fi; \
	if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
		if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
			echo "Error: MODULE=$(MODULE) does not exist."; \
			exit 1; \
		fi; \
		mod_found=0; \
		for mod in $(MODULE_DIRS); do \
			if [ -d "$$mod/src" ]; then \
				mod_found=1; \
				mod_name=$$(basename "$$mod"); \
				echo "📦 Type checking module: $$mod_name..."; \
				module_mypypath="$$mod:."; \
				if [ -d "$$mod/src" ]; then \
					module_mypypath="$$module_mypypath:$$mod/src"; \
				fi; \
				for sibling in quickscale_modules/*; do \
					if [ "$$sibling" != "$$mod" ] && [ -d "$$sibling/src" ]; then \
						module_mypypath="$$module_mypypath:$$sibling/src"; \
					fi; \
				done; \
				if [ -n "$$MYPYPATH" ]; then \
					module_mypypath="$$module_mypypath:$$MYPYPATH"; \
				fi; \
				MYPYPATH="$$module_mypypath" $(PYTHON) -m mypy "$$mod/src" --show-error-codes; \
			fi; \
		done; \
		if [ "$$mod_found" -eq 0 ]; then \
			echo "ℹ️ No modules matched the current filters."; \
		fi; \
	fi
	@echo "✅ Type checking passed!"

# Lint React theme templates (renders to tmp dir, runs ESLint + TypeScript check)
lint-frontend:
	@poetry run scripts/lint_frontend.sh

# Lint .agent adapter shell scripts for syntax errors
lint-agent:
	@scripts/lint_agentic_flow.sh

# Format code with ruff
format:
	@set -e; \
	if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Formatting quickscale..."; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_quickscale); \
	fi; \
	if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Formatting quickscale_core..."; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_core) $(WS_TESTS_core); \
	fi; \
	if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Formatting quickscale_cli..."; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_cli) $(WS_TESTS_cli); \
	fi; \
	if [ -n "$(filter devtools,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Formatting quickscale_devtools..."; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_devtools); \
	fi; \
	if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
		echo "📦 Formatting quickscale_ui..."; \
		$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $(WS_SRC_ui) $(WS_TESTS_ui); \
	fi; \
	if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
		if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
			echo "Error: MODULE=$(MODULE) does not exist."; \
			exit 1; \
		fi; \
		mod_found=0; \
		for mod in $(MODULE_DIRS); do \
			if [ -d "$$mod/src" ]; then \
				mod_found=1; \
				mod_name=$$(basename "$$mod"); \
				echo "📦 Formatting module: $$mod_name..."; \
				format_args="$$mod/src"; \
				if [ -d "$$mod/tests" ]; then \
					format_args="$$format_args $$mod/tests"; \
				fi; \
				$(PYTHON) -m ruff format --cache-dir $(RUFF_CACHE_DIR) $$format_args; \
			fi; \
		done; \
		if [ "$$mod_found" -eq 0 ]; then \
			echo "ℹ️ No modules matched the current filters."; \
		fi; \
	fi
	@echo "✅ Formatting done!"

# --- Repository gates (registry-generated recipes) ---
#
# The registry-bound gate targets and their command recipes are generated into
# scripts/gates.mk (included near the top) from scripts/gate_registry.json, so
# each recipe is authored once in the registry and a new gate needs no Makefile
# edit.  The hand-written targets that remain here are the ones a registry
# projection cannot express: manifest-sync (SA280 (b): it materializes the
# bundled module manifests for a build; SA285 (b) routes it and every shipped
# build entrypoint through the one shared core-build step,
# scripts/build_core_wheel.sh) and check-gate-suites below.

manifest-sync:
	@$(MAKEFILE_ROOT)scripts/build_core_wheel.sh --materialize-only

# Manual alias for the registry-bound negative-probes gate.
security-negative-probes: check-security-negative-probes

# Release-time operator tool (SA212).  It resolves every SHA-pinned action's
# latest release and rewrites the pins; catalog-owned refs move through the
# scripts/sync_ci_gate_jobs.py constants and its regeneration.  It is not a
# registered gate and no CI context runs it, because it needs network access.
# CHECK=1 reports stale pins and exits 1 without writing anything.
refresh-action-pins:
	@$(PYTHON) scripts/refresh_action_pins.py $(if $(CHECK),--check,)

# Run every scripts/test_*.py suite without pytest cache artifacts or product
# coverage.  ``make check`` reaches this target through the registry-derived
# prerequisite list; the token/sentinel guard prevents those suites' own Make
# checks from re-entering the aggregate target.  A nested invocation is
# skipped only when its opaque token, sentinel contents, live process ancestry,
# and kernel-observed Make recipe ownership all agree.  The EXIT trap is armed
# before allocating the sentinel so
# every allocation path cleans up, including signal exits.
# Runs every scripts/test_*.py conformance suite, cache-free and without product coverage.
# Parallelised with `-n auto --dist loadfile` (measured 2026-08-28, 24 cores):
#   serial                  299 s -> 5 failed, 1313 passed
#   -n auto --dist loadfile  94 s -> 5 failed, 1313 passed  (identical outcomes)
#   -n auto (default loadscan) 34 s -> 20 failed (15 spurious)  <- do NOT use
# loadfile keeps every test in a file on one worker; the default loadscan
# distribution produced spurious failures.  Collection and outcomes are
# unchanged; only wall time moves.  Retain --dist loadfile if worker count is tuned.
check-gate-suites:
	@set -e; \
	check_gate_recipe_identity=quickscale-check-gate-suites-v1; \
	check_gate_sentinel=""; \
	check_gate_cache_was_present=false; \
	if [ -e .pytest_cache ]; then check_gate_cache_was_present=true; fi; \
	check_gate_token="$${RANDOM}:$${RANDOM}:$$$$:$${PPID}:$${SECONDS}"; \
	check_gate_cleanup() { \
		check_gate_status=$$?; \
		trap - EXIT; \
		if [ -n "$$check_gate_sentinel" ]; then rm -f -- "$$check_gate_sentinel"; fi; \
		if [ "$$check_gate_cache_was_present" = false ]; then rm -rf -- .pytest_cache || true; fi; \
		exit "$$check_gate_status"; \
	}; \
	trap check_gate_cleanup EXIT; \
	trap 'exit 129' HUP; \
	trap 'exit 130' INT; \
	trap 'exit 143' TERM; \
	check_gate_is_live_ancestor() { \
		check_gate_owner="$$1"; \
		check_gate_current="$$$$"; \
		while [ "$$check_gate_current" -gt 1 ]; do \
			if [ "$$check_gate_current" = "$$check_gate_owner" ]; then return 0; fi; \
			check_gate_parent=""; \
			while read -r check_gate_field check_gate_value _check_gate_rest; do \
				if [ "$$check_gate_field" = "PPid:" ]; then check_gate_parent="$$check_gate_value"; break; fi; \
			done < "/proc/$$check_gate_current/status" 2>/dev/null || return 1; \
			case "$$check_gate_parent" in ''|*[!0-9]*) return 1;; esac; \
			if [ "$$check_gate_parent" = "$$check_gate_current" ]; then return 1; fi; \
			check_gate_current="$$check_gate_parent"; \
		done; \
		return 1; \
	}; \
	check_gate_owner_is_current_recipe() { \
		check_gate_owner="$$1"; \
		check_gate_owner_parent=""; \
		while read -r check_gate_field check_gate_value _check_gate_rest; do \
			if [ "$$check_gate_field" = "PPid:" ]; then check_gate_owner_parent="$$check_gate_value"; break; fi; \
		done < "/proc/$$check_gate_owner/status" 2>/dev/null || return 1; \
		case "$$check_gate_owner_parent" in ''|*[!0-9]*) return 1;; esac; \
		check_gate_owner_parent_comm=""; \
		IFS= read -r check_gate_owner_parent_comm < "/proc/$$check_gate_owner_parent/comm" 2>/dev/null || return 1; \
		case "$$check_gate_owner_parent_comm" in make|gmake) ;; *) return 1;; esac; \
		check_gate_owner_cmdline="$$(tr '\000' ' ' < "/proc/$$check_gate_owner/cmdline" 2>/dev/null)" || return 1; \
		case "$$check_gate_owner_cmdline" in \
			*"check_gate_recipe_identity=quickscale-check-gate-suites-v1"*) return 0;; \
			*) return 1;; \
		esac; \
	}; \
	check_gate_authorized=false; \
	check_gate_inherited_token="$${_QS_CHECK_GATE_SUITES_TOKEN:-}"; \
	check_gate_inherited_sentinel="$${_QS_CHECK_GATE_SUITES_SENTINEL:-}"; \
	if [ -n "$$check_gate_inherited_token" ] && [ -n "$$check_gate_inherited_sentinel" ]; then \
		check_gate_owner=""; \
		check_gate_first=""; check_gate_second=""; check_gate_extra=""; \
		if [ -f "$$check_gate_inherited_sentinel" ] && [ ! -L "$$check_gate_inherited_sentinel" ] && { \
			IFS= read -r check_gate_first && \
			IFS= read -r check_gate_second && \
			! IFS= read -r check_gate_extra; \
		} < "$$check_gate_inherited_sentinel"; then \
			if [ "$$check_gate_first" = "$$check_gate_inherited_token" ]; then \
				check_gate_owner="$$check_gate_second"; \
				case "$$check_gate_owner" in ''|*[!0-9]*) ;; *) \
					if [ "$$check_gate_owner" -gt 1 ] && \
						check_gate_is_live_ancestor "$$check_gate_owner" && \
						check_gate_owner_is_current_recipe "$$check_gate_owner"; then \
						check_gate_authorized=true; \
					fi; \
				esac; \
			fi; \
		fi; \
	fi; \
	if [ "$$check_gate_authorized" = true ]; then \
		unset _QS_CHECK_GATE_SUITES_TOKEN _QS_CHECK_GATE_SUITES_SENTINEL; \
		exit 0; \
	fi; \
	unset _QS_CHECK_GATE_SUITES_TOKEN _QS_CHECK_GATE_SUITES_SENTINEL; \
	check_gate_sentinel="$$(mktemp "$${TMPDIR:-/tmp}/quickscale-check-gate-suites.XXXXXX")"; \
	printf '%s\n%s\n' "$$check_gate_token" "$$$$" > "$$check_gate_sentinel"; \
	export _QS_CHECK_GATE_SUITES_TOKEN="$$check_gate_token"; \
	export _QS_CHECK_GATE_SUITES_SENTINEL="$$check_gate_sentinel"; \
	$(PYTHON) -m pytest scripts/ -p no:cacheprovider --no-cov -q -n auto --dist loadfile

# The isolation runner owns its full behavior and prerequisites.  Keep this
# target as a thin Make delegation; hosted CI uses the same caller.
isolation-conformance:
	@if [ "$${GITHUB_ACTIONS:-}" = "true" ]; then \
		scripts/test_isolation_conformance.sh; \
	else \
		scripts/provision_ci_postgres.sh run --profile isolation -- scripts/test_isolation_conformance.sh; \
	fi

# --- Gate Wiring Currency Check (SA259) ---

# Verify that every file generated from scripts/gate_registry.json is current:
# the generated gates.mk include, the hosted-job/publish workflow regions,
# the gate-roster table in docs/technical/validation_policy.md, the local
# runner's display arms, and this Makefile's gate-help region.  Exits 0
# when all generated files match; exits 1 with a unified diff per stale file.
# This is a blocking diagnostic and is also invoked directly by make check.
check-gate-parity:
	@tmp=$$(mktemp); \
	$(PYTHON) scripts/check_gate_parity.py --registry "$(GATE_REGISTRY)" > $$tmp 2>&1; \
	exit_code=$$?; \
	output=$$(cat $$tmp); \
	rm -f $$tmp; \
	if [ "$$exit_code" -ne 0 ]; then \
		echo "ERROR: [GATE_FAILED] check-gate-parity exited with code $$exit_code" >&2; \
		echo "$$output" >&2; \
		exit 2; \
	fi; \
	echo "$$output"

# --- Hosted CI Gate Generation (SA122b) ---

# Verify that registry-bound hosted jobs and their consumer needs lists match
# deterministic generator output against the Make-selected registry.  Use
# --write only for intentional refreshes.  This target is wired into `make
# check` directly (non-recursive, F-006); run it solo only to debug generation
# drift.  Both invocations pass --registry "$(GATE_REGISTRY)" so Make's target
# derivation and every generator validation consume the identical registry.
check-ci-gate-generation:
	@$(PYTHON) scripts/sync_ci_gate_jobs.py --check --registry "$(GATE_REGISTRY)"

# --- SA117 Scope / Publication / Apply Gates ---

# Scope-guard worktree check (compare a candidate changed-path set against
# the baseline allowlist).  PATHS is required — pass the changed file set
# explicitly as a space-separated list.  Add SCRIPTS_ONLY=1 for Phase 1
# backward compat.
sa117-check:
	@set -e; \
	paths=$(call shell_quote,$(value PATHS)); \
	$(PYTHON) scripts/check_sa117_scope.py --profile make worktree \
		$(if $(value PATHS),--paths "$$paths",) \
		$(if $(value SCRIPTS_ONLY),--scripts-only,)

# Emit allowlist paths (optionally filtered by PHASE).
sa117-emit:
	@set -e; \
	phase=$(call shell_quote,$(value PHASE)); \
	$(PYTHON) scripts/check_sa117_scope.py --profile make emit \
		$(if $(value PHASE),--phase "$$phase",)

# Lock check: verify candidate paths match allowlist exactly.
sa117-lock:
	@set -e; \
	paths=$(call shell_quote,$(value PATHS)); \
	$(PYTHON) scripts/check_sa117_scope.py --profile make lock \
		$(if $(value PATHS),--paths "$$paths",) \
		$(if $(value SCRIPTS_ONLY),--scripts-only,)

# SA117c lock-drift proof. The candidate is always the supplied repository-root
# poetry.lock; the checker derives its root from that path and requires it to
# be the exact Git top-level. Keep the root anchor and every path argument
# quoted so worktrees with spaces are supported.
SA117_BASELINE_REF ?=
ifndef SA117_CANDIDATE
SA117_CANDIDATE := $(if $(filter command line environment environment override,$(origin CURDIR)),$(value CURDIR),$(CURDIR))/poetry.lock
endif
ifndef SA117_EXPECTED_VERSION
SA117_EXPECTED_VERSION = $(if $(filter command line environment environment override,$(origin VERSION)),$(value VERSION),$(VERSION))
endif
SA117_EVIDENCE ?= /tmp/sa117-lock-diff-evidence.json
unexport SA117_BASELINE_REF SA117_CANDIDATE SA117_EXPECTED_VERSION SA117_EVIDENCE

sa117-lock-diff:
	@set -e; \
	root=$(call shell_quote,$(value CURDIR)); \
	baseline_ref=$(call shell_quote,$(call sa117_transport_value,SA117_BASELINE_REF)); \
	candidate=$(call shell_quote,$(call sa117_transport_value,SA117_CANDIDATE)); \
	expected_version=$(call shell_quote,$(call sa117_transport_value,SA117_EXPECTED_VERSION)); \
	evidence=$(call shell_quote,$(call sa117_transport_value,SA117_EVIDENCE)); \
	"$$root/scripts/build_core_wheel.sh" --materialize-only --root "$$root"; \
	cd "$$root"; \
	$(PYTHON) "$$root/scripts/check_sa117_scope.py" --profile make lock-diff \
		$(if $(value SA117_BASELINE_REF),--baseline-ref "$$baseline_ref",) \
		--candidate "$$candidate" \
		$(if $(value SA117_EXPECTED_VERSION),--expected-version "$$expected_version",) \
		--output "$$evidence"

# Capture publication evidence.
sa117-capture:
	@if [ -z "$(VERSION)" ] || [ -z "$(PHASE)" ]; then \
		echo "Error: VERSION and PHASE are required (e.g. make sa117-capture VERSION=0.87.0 PHASE=final)"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_sa117_publication.py capture --version $(VERSION) --phase $(PHASE)

# Verify publication evidence.
sa117-verify:
	@if [ -z "$(EVIDENCE)" ]; then \
		echo "Error: EVIDENCE path is required (e.g. make sa117-verify EVIDENCE=/path/to/evidence.json)"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_sa117_publication.py verify --evidence $(EVIDENCE)

# Authorize a publication.
sa117-authorize:
	@if [ -z "$(VERSION)" ] || [ -z "$(DIGEST)" ]; then \
		echo "Error: VERSION and DIGEST are required (e.g. make sa117-authorize VERSION=0.87.0 DIGEST=abc123)"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_sa117_publication.py authorize --version $(VERSION) --evidence-digest $(DIGEST)

# Rollback a prior authorization.
sa117-rollback:
	@if [ -z "$(TOKEN)" ] || [ -z "$(DIGEST)" ]; then \
		echo "Error: TOKEN and DIGEST are required (e.g. make sa117-rollback TOKEN=sa117_auth_xxx DIGEST=abc123)"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_sa117_publication.py rollback --auth-token $(TOKEN) --evidence-digest $(DIGEST)

# Execute and verify a module apply.
sa117-apply:
	@if [ -z "$(MODULE)" ] || [ -z "$(TARGET)" ] || [ -z "$(EXEC)" ] || [ -z "$(ARGV)" ] || [ -z "$(DECLARED)" ] || [ -z "$(EXPECTED)" ]; then \
		echo "Error: MODULE, TARGET, EXEC, ARGV, DECLARED, and EXPECTED are required."; \
		echo "  e.g. make sa117-apply MODULE=auth TARGET=/tmp/test EXEC=/usr/bin/git ARGV='git clone repo' DECLARED=url1 EXPECTED=url2"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_public_module_apply.py apply \
		--module $(MODULE) \
		--target $(TARGET) \
		--executable $(EXEC) \
		--argv $(ARGV) \
		--version $(VERSION) \
		--declared-origin $(DECLARED) \
		--expected-origin $(EXPECTED)

# Check origin map consistency.
sa117-check-origin:
	@if [ -z "$(MODULE)" ] || [ -z "$(DECLARED)" ] || [ -z "$(EXPECTED)" ]; then \
		echo "Error: MODULE, DECLARED, and EXPECTED are required."; \
		echo "  e.g. make sa117-check-origin MODULE=auth DECLARED=url1 EXPECTED=url2"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_public_module_apply.py check-origin \
		--module $(MODULE) \
		--declared-origin $(DECLARED) \
		--expected-origin $(EXPECTED)

# Check for zero container/volume configuration.
sa117-check-containers:
	@if [ -z "$(TARGET)" ]; then \
		echo "Error: TARGET is required (e.g. make sa117-check-containers TARGET=/tmp/test)"; \
		exit 1; \
	fi
	@$(PYTHON) scripts/verify_public_module_apply.py check-containers --target $(TARGET)

# --- Combined Checks ---

# Auto-format and auto-fix lint across the active sections (write mode).
fix: format lint-fix
	@echo "✨ Formatted and lint-fixed!"

# Change-aware inner-loop check: run lint, typecheck and unit tests for the
# sections a changed path touches, plus the registry gates whose trigger_inputs
# globs match a changed path.  A change to the registry, this Makefile,
# scripts/gates.mk or an unplaced path, a detached HEAD and a missing Git
# repository run the full local set.  This is a selection convenience; it never
# replaces `make check`.
check-fast:
	@MAKE="$(MAKE)" QUIET="$(QUIET)" $(PYTHON) "$(MAKEFILE_ROOT)scripts/check_fast.py" --registry "$(GATE_REGISTRY)"

# Fast pre-commit gate: lint + typecheck + UNIT tests + repository gates.
# (Integration/E2E live in `make ci` / `make ci-e2e`.)
#
# The repository gates start first, in the background, through
# scripts/run_check_gates.sh (one worker per gate, logs replayed in registry
# order after lint, typecheck and the unit lane finish).  CHECK_PARALLEL=0
# keeps the serial `$(MAKE) $(CHECK_GATE_TARGETS)` run after the unit lane.
#
#   make check           - full output, respects section flags (-- --core, MODULE=…)
#   make check QUIET=1    - quiet on success for LLM/agent use (flat SRC/TEST dirs,
#                           ruff/mypy --quiet, pytest output shown only on failure)
#
# The zizmor preflight runs first: it resolves the workflow-security gate's
# pinned tool before lint/typecheck/the other repository gates run, so an
# unsynced worktree's ".venv missing zizmor" fails immediately with an exact
# remediation instead of after everything else has already run.
check:
	@$(PYTHON) scripts/check_workflow_security.py --preflight
	@set -e; \
	check_gates_pid=""; \
	check_gates_log=""; \
	if [ -z "$(CHECK_GATES_SERIAL)" ]; then \
		check_gates_log=$$(mktemp "$${TMPDIR:-/tmp}/quickscale-check-gates-log.XXXXXX"); \
		MAKE="$(MAKE)" QUIET="$(QUIET)" "$(MAKEFILE_ROOT)scripts/run_check_gates.sh" $(CHECK_GATE_TARGETS) > "$$check_gates_log" 2>&1 & \
		check_gates_pid=$$!; \
		trap 'if [ -n "$$check_gates_pid" ]; then kill -TERM "$$check_gates_pid" 2>/dev/null || true; wait "$$check_gates_pid" 2>/dev/null || true; fi; rm -f "$$check_gates_log"' EXIT; \
		if [ -z "$(QUIET)" ]; then \
			echo "🚀 Repository gates run concurrently in the background (CHECK_PARALLEL=0 runs them serially)."; \
		fi; \
	fi; \
	if [ -n "$(QUIET)" ]; then \
		q_src_dirs=""; \
		if [ -n "$(filter quickscale,$(ACTIVE_SECTIONS))" ]; then \
			q_src_dirs="$$q_src_dirs $(WS_SRC_quickscale)"; \
		fi; \
		if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
			q_src_dirs="$$q_src_dirs $(WS_SRC_core)"; \
		fi; \
		if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
			q_src_dirs="$$q_src_dirs $(WS_SRC_cli)"; \
		fi; \
		if [ -n "$(filter devtools,$(ACTIVE_SECTIONS))" ]; then \
			q_src_dirs="$$q_src_dirs $(WS_SRC_devtools)"; \
		fi; \
		if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
			q_src_dirs="$$q_src_dirs $(WS_SRC_ui)"; \
		fi; \
		q_src_dirs="$$(echo $$q_src_dirs)"; \
		q_ruff_dirs="$$q_src_dirs"; \
		if [ -n "$(filter core,$(ACTIVE_SECTIONS))" ]; then \
			q_ruff_dirs="$$q_ruff_dirs $(WS_TESTS_core)"; \
		fi; \
		if [ -n "$(filter cli,$(ACTIVE_SECTIONS))" ]; then \
			q_ruff_dirs="$$q_ruff_dirs $(WS_TESTS_cli)"; \
		fi; \
		if [ -n "$(filter ui,$(ACTIVE_SECTIONS))" ]; then \
			q_ruff_dirs="$$q_ruff_dirs $(WS_TESTS_ui)"; \
		fi; \
		q_ruff_dirs="$$(echo $$q_ruff_dirs)"; \
		if [ -n "$$q_ruff_dirs" ]; then \
			$(PYTHON) -m ruff check $$q_ruff_dirs --quiet; \
			$(PYTHON) -m ruff format --check $$q_ruff_dirs --quiet; \
		fi; \
		if [ -n "$$q_src_dirs" ]; then \
			$(PYTHON) -m mypy $$q_src_dirs --show-error-codes > mypy_log.txt 2>&1 || { cat mypy_log.txt; rm -f mypy_log.txt; exit 1; }; \
			rm -f mypy_log.txt; \
		fi; \
		if [ -n "$(filter modules,$(ACTIVE_SECTIONS))" ]; then \
			if [ -n "$(MODULE)" ] && [ ! -d "quickscale_modules/$(MODULE)" ]; then \
				echo "Error: MODULE=$(MODULE) does not exist."; \
				exit 1; \
			fi; \
			for mod in $(MODULE_DIRS); do \
				if [ -d "$$mod/src" ]; then \
					mod_ruff_args="$$mod/src"; \
					if [ -d "$$mod/tests" ]; then \
						mod_ruff_args="$$mod_ruff_args $$mod/tests"; \
					fi; \
					$(PYTHON) -m ruff check --cache-dir $(RUFF_CACHE_DIR) $$mod_ruff_args --quiet; \
					$(PYTHON) -m ruff format --check --cache-dir $(RUFF_CACHE_DIR) $$mod_ruff_args --quiet; \
					module_mypypath="$$mod:."; \
					if [ -d "$$mod/src" ]; then \
						module_mypypath="$$module_mypypath:$$mod/src"; \
					fi; \
					for sibling in quickscale_modules/*; do \
						if [ "$$sibling" != "$$mod" ] && [ -d "$$sibling/src" ]; then \
							module_mypypath="$$module_mypypath:$$sibling/src"; \
						fi; \
					done; \
					if [ -n "$$MYPYPATH" ]; then \
						module_mypypath="$$module_mypypath:$$MYPYPATH"; \
					fi; \
					MYPYPATH="$$module_mypypath" $(PYTHON) -m mypy "$$mod/src" --show-error-codes > mypy_mod_log.txt 2>&1 || { cat mypy_mod_log.txt; rm -f mypy_mod_log.txt; exit 1; }; \
					rm -f mypy_mod_log.txt; \
				fi; \
			done; \
		fi; \
		sections_for_test_unit="$(filter-out modules,$(ACTIVE_SECTIONS))"; \
		if [ -n "$$sections_for_test_unit" ]; then \
			q_unit_log=$$(mktemp "$${TMPDIR:-/tmp}/quickscale-check-unit.XXXXXX"); \
			$(MAKE) test-unit SECTIONS="$$sections_for_test_unit" MODULE="$(MODULE)" > "$$q_unit_log" 2>&1 || { cat "$$q_unit_log"; rm -f "$$q_unit_log"; exit 1; }; \
			rm -f "$$q_unit_log"; \
		fi; \
	else \
		$(MAKE) lint typecheck SECTIONS="$(ACTIVE_SECTIONS)" MODULE="$(MODULE)"; \
		sections_for_test_unit="$(filter-out modules,$(ACTIVE_SECTIONS))"; \
		if [ -n "$$sections_for_test_unit" ]; then \
			$(MAKE) test-unit SECTIONS="$$sections_for_test_unit" MODULE="$(MODULE)"; \
		fi; \
	fi; \
	if [ -n "$$check_gates_pid" ]; then \
		if [ -z "$(QUIET)" ]; then \
			echo "⏳ Waiting for the repository gates..."; \
		fi; \
		check_gates_status=0; \
		wait "$$check_gates_pid" || check_gates_status=$$?; \
		check_gates_pid=""; \
		cat "$$check_gates_log"; \
		if [ "$$check_gates_status" -ne 0 ]; then \
			exit "$$check_gates_status"; \
		fi; \
	else \
		$(MAKE) $(CHECK_GATE_TARGETS); \
	fi
	@# SA425: the workspace-package roster and its generated Make include must be current.
	$(PYTHON) "$(MAKEFILE_ROOT)scripts/workspace_packages.py" --check \
		--registry "$(GATE_REGISTRY)" \
		--make-include "$(MAKEFILE_ROOT)scripts/workspace_packages.mk"
	@# SA259: generated-wiring currency is a direct, non-recursive mandatory check using the selected registry.
	$(PYTHON) scripts/check_gate_parity.py --registry "$(GATE_REGISTRY)"
	@# F-006: registry-bound hosted CI generation drift must fail the mandatory gate.
	@# Non-recursive by design: the direct Python --check (same command as the
	@# standalone check-ci-gate-generation target) cannot recurse through make.
	@# --registry "$(GATE_REGISTRY)" keeps generation validation on the same
	@# registry Make used to derive the check targets (no false green override).
	$(PYTHON) scripts/sync_ci_gate_jobs.py --check --registry "$(GATE_REGISTRY)"
	@if [ -n "$(QUIET)" ]; then \
		if command -v node >/dev/null 2>&1 && command -v pnpm >/dev/null 2>&1; then \
			frontend_lint_log=$$(mktemp /tmp/frontend_lint_log.XXXXXX); \
			$(MAKE) lint-frontend > $$frontend_lint_log 2>&1 || { cat $$frontend_lint_log; rm -f $$frontend_lint_log; exit 1; }; \
			rm -f $$frontend_lint_log; \
		fi; \
	fi
	@if [ -z "$(QUIET)" ]; then \
		if command -v node >/dev/null 2>&1 && command -v pnpm >/dev/null 2>&1; then \
			echo "📦 Linting rendered frontend..."; \
			$(MAKE) lint-frontend || exit $$?; \
		else \
			echo "ℹ️ Skipping rendered frontend lint (node and pnpm are required)."; \
		fi; \
		echo ""; \
		echo "🎉 All checks passed!"; \
	fi

# Release closeout gate (docs/technical/publish_procedure.md Part 1.2).
#
# These are the lanes a release closeout must pass on the exact bytes being
# published.  They live here as one target so the command literals -- notably
# `-o addopts= --no-cov`, which defeats the package-default full-core coverage
# addopts -- are written once instead of being retyped out of publish_procedure.md
# and validation_policy.md, where the two copies could silently drift apart.
#
# The generated-project proof is non-skippable: acceptance is one pass, zero
# skips.  Each line is its own shell, so GNU Make aborts the target at the first
# failing lane rather than reporting a late lane's success as the verdict.
#
# SKIP_STEPS_COVERED_BY_CI_E2E=1 skips the lanes an unscoped `make ci-e2e`
# already ran (test-integration, typecheck, test-e2e, quality).  Use it only
# when that ci-e2e run was green on the exact bytes being gated; any edit since
# then voids the shortcut.
release-gate:
	@$(MAKE) release-check-module-seals
	$(PYTHON) -m pytest quickscale_core/tests/test_module_migration_topology.py -q --tb=short -o addopts= --no-cov
	$(PYTHON) -m pytest quickscale_core/tests/test_generated_project_runtime.py::TestGeneratedProjectRuntimeSmoke::test_all_module_initial_migrations_apply_from_embedded_sources -q --tb=short -o addopts= --no-cov
ifeq ($(SKIP_STEPS_COVERED_BY_CI_E2E),1)
	@echo "ℹ️ SKIP_STEPS_COVERED_BY_CI_E2E=1: skipping test-integration, typecheck, test-e2e and quality (valid only after a green unscoped make ci-e2e on these same bytes)"
	@$(MAKE) ui-snapshots
else
	@$(MAKE) test-integration
	@$(MAKE) typecheck
	@$(MAKE) ui-snapshots
	@$(MAKE) test-e2e
	@$(MAKE) quality
endif

# Run primary local development checks with an owned PostgreSQL lifecycle.
# The static stage's check-gate-suites runs the scripts harness suites once, so
# ci carries no separate harness prerequisite (ci-e2e stays prerequisite-free).
# After the static stage the coverage and integration stages overlap; the
# coverage stage runs the backups suite once and hands its phase-2 data to the
# integration stage. CI_PARALLEL=0 keeps the old serial order.
ci:
	@_QS_CI_PARALLEL=$(call shell_quote,$(CI_PARALLEL_TRANSPORT)) scripts/provision_ci_postgres.sh run --profile restricted -- scripts/check_ci_locally.sh $(CI_STAGE_ARGS)

# Run full CI including E2E tests with the same owned PostgreSQL lifecycle.
ci-e2e:
	@_QS_CI_PARALLEL=$(call shell_quote,$(CI_PARALLEL_TRANSPORT)) scripts/provision_ci_postgres.sh run --profile restricted -- scripts/check_ci_locally.sh --e2e $(CI_STAGE_ARGS)
ifeq ($(strip $(CI_STAGE_ARGS)),)
	@$(MAKE) test-bypassrls
endif

# Run everything hosted CI (.github/workflows/verify.yml) checks as
# independent lanes: make ci's stages split in two (install and the static
# fan-out with the local-only vintage and quality gates, without PostgreSQL;
# then coverage and integration under it), then every other hosted step, E2E
# and BYPASSRLS included.  It keeps going after a failure and records one
# retry record per failed lane, so `make retry` re-runs only what failed.
# scripts/test_ci_github.py pins every verify.yml job and command to a lane.
#
# Always a full run.  The scoping variables are refused here, from the command
# line or the environment: GNU Make would otherwise pass a command-line
# assignment to every nested make through MAKEFLAGS, narrowing the lanes the
# driver runs.  Only the names are printed, never the caller-controlled values.
CI_GITHUB_SCOPE_VARIABLES := ONLY FROM SKIP_INSTALL K ARGS SECTIONS SECTION MODULE
CI_GITHUB_SCOPED := $(strip $(foreach v,$(CI_GITHUB_SCOPE_VARIABLES),$(if $(strip $(call transport_value,$(v))),$(v))))
ci-github:
ifneq ($(strip $(CI_GITHUB_SCOPED) $(SECTION_FLAG_ARGS)),)
	@echo "ERROR: make ci-github is always a full run; it refuses $(strip $(CI_GITHUB_SCOPED) $(SECTION_FLAG_ARGS))." >&2; \
	echo "       Re-run one failed part with 'make retry', or use make ci ONLY=<stage>." >&2; \
	exit 2
endif
	@_QS_CI_PARALLEL=$(call shell_quote,$(CI_PARALLEL_TRANSPORT)) scripts/ci_github.sh

# Re-run the overlapped coverage/integration pair and report only the
# integration stage's status.  The recorded integration-stage fallback invokes
# `scripts/ci_handoff_retry.sh` directly, so the wrapper's interruption status
# reaches `make retry` without passing through a nested Make; this target
# remains the human entry point.
ci-handoff-retry:
	@scripts/ci_handoff_retry.sh

# Re-run only the tests that failed in the last recorded run.
# `record_failures.py replay --quiet` prints one make command per rootdir (and
# one stage fallback per stage that recorded no node ids); `--stage-map` also
# names each command's originating entries or stage fallback, so this recipe
# can reconcile the records per entry.  Every replay command runs with child
# recording suppressed (`_QS_RETRY=1`), so no child can rewrite the saved
# record while this recipe owns it; the outer reconciliation keeps only the
# entries and fallbacks whose replay failed.  A green replay reconciles to an
# empty keep set (clearing the records it replayed) instead of rescanning the
# live pytest caches.  The saved record is snapshotted before the replay: if
# the selector bookkeeping this recipe wrote cannot be read back, or the replay
# cannot record its failed selectors, the recipe aborts with a diagnostic and
# restores the snapshot, keeping it and naming its path if the restore itself
# fails, so a bookkeeping error cannot silently change the saved record.
retry:
	@commands="$$($(PYTHON) scripts/record_failures.py replay --quiet --stage-map)"; \
	if [ -z "$$commands" ]; then \
		$(PYTHON) scripts/record_failures.py replay; \
		exit 0; \
	fi; \
	retry_start=$$(date +%s); \
	retry_record_path="$(MAKEFILE_ROOT).quickscale/last-failures.json"; \
	retry_record_snapshot="$$(mktemp "$${TMPDIR:-/tmp}/quickscale-retry-record.XXXXXX")" || { \
		echo "ERROR: cannot snapshot the saved failures; leaving them untouched." >&2; \
		exit 1; \
	}; \
	retry_record_existed=false; \
	retry_snapshot_keep=false; \
	if [ -f "$$retry_record_path" ]; then \
		cp "$$retry_record_path" "$$retry_record_snapshot" || { \
			echo "ERROR: cannot snapshot the saved failures; leaving them untouched." >&2; \
			rm -f "$$retry_record_snapshot" 2>/dev/null || true; \
			exit 1; \
		}; \
		retry_record_existed=true; \
	fi; \
	retry_restore_record() { \
		if [ "$$retry_record_existed" = true ]; then \
			if cp "$$retry_record_snapshot" "$$retry_record_path"; then \
				return 0; \
			fi; \
			retry_snapshot_keep=true; \
			echo "ERROR: retry could not restore the saved failures; the pre-retry snapshot is kept at $$retry_record_snapshot." >&2; \
			return 1; \
		fi; \
		if rm -f "$$retry_record_path"; then \
			return 0; \
		fi; \
		echo "ERROR: retry could not remove the retry-written failure record; inspect $$retry_record_path." >&2; \
		return 1; \
	}; \
	retry_failed_stages_file="$$(mktemp "$${TMPDIR:-/tmp}/quickscale-retry-stages.XXXXXX")" || { \
		echo "ERROR: cannot create the retry failure record; leaving the saved failures untouched." >&2; \
		rm -f "$$retry_record_snapshot" 2>/dev/null || true; \
		exit 1; \
	}; \
	retry_cleanup() { \
		rm -f "$$retry_failed_stages_file" 2>/dev/null || true; \
		if [ "$$retry_snapshot_keep" = false ]; then \
			rm -f "$$retry_record_snapshot" 2>/dev/null || true; \
		fi; \
	}; \
	trap 'retry_cleanup; trap - EXIT; exit 143' TERM INT HUP; \
	trap retry_cleanup EXIT; \
	printf '%s\n' "$$commands" | { \
		retry_status=0; \
		while IFS="$$(printf '\t')" read -r selectors command; do \
			[ -n "$$command" ] || continue; \
			case "$$command" in \
				"make ci-handoff-retry") command="scripts/ci_handoff_retry.sh" ;; \
			esac; \
			echo "▶ $$command"; \
			_QS_RETRY=1 sh -c "$$command"; \
			command_status=$$?; \
			if [ "$$command_status" -ge 128 ]; then \
				echo "ERROR: retry command was interrupted (exit $$command_status); leaving the saved failures untouched." >&2; \
				exit 130; \
			fi; \
			if [ "$$command_status" -ne 0 ]; then \
				retry_status=1; \
				printf '%s\n' "$$selectors" >> "$$retry_failed_stages_file" || exit 4; \
			fi; \
		done; \
		exit "$$retry_status"; \
	}; \
	retry_loop_status=$$?; \
	if [ "$$retry_loop_status" -ge 128 ]; then \
		echo "ERROR: retry was interrupted (exit $$retry_loop_status); leaving the saved failures untouched." >&2; \
		retry_restore_record || true; \
		retry_cleanup; \
		exit "$$retry_loop_status"; \
	fi; \
	if [ "$$retry_loop_status" -eq 4 ]; then \
		if retry_restore_record; then \
			echo "ERROR: retry could not record its failed selectors; leaving the saved failures untouched." >&2; \
		else \
			echo "ERROR: retry could not record its failed selectors, and the saved failures could not be restored." >&2; \
		fi; \
		retry_cleanup; \
		exit 1; \
	fi; \
	if ! failed_stage_lines="$$(sort -u "$$retry_failed_stages_file" 2>/dev/null)"; then \
		if retry_restore_record; then \
			echo "ERROR: retry could not read back its failed-selector bookkeeping; leaving the saved failures untouched." >&2; \
		else \
			echo "ERROR: retry could not read back its failed-selector bookkeeping, and the saved failures could not be restored." >&2; \
		fi; \
		retry_cleanup; \
		exit 1; \
	fi; \
	failed_stages="$$(printf '%s\n' "$$failed_stage_lines" | tr '\n' ',')"; \
	if [ "$$retry_loop_status" -eq 0 ]; then \
		$(PYTHON) scripts/record_failures.py retain --keep "" --since "$$retry_start" >/dev/null 2>&1 || true; \
	else \
		$(PYTHON) scripts/record_failures.py retain --keep "$$failed_stages" --since "$$retry_start" >/dev/null 2>&1 || true; \
	fi; \
	retry_cleanup; \
	exit "$$retry_loop_status"

# Show what `make retry` would run, without running it.
retry-show:
	@$(PYTHON) scripts/record_failures.py replay

# --- Docs ---

# Compile docs/contrib/ into contributing.md and .cursor/rules/
docs:
	@scripts/compile_docs.sh

# --- Build & Publish ---

# Build the quickscale_core wheel through the one shared core-build step
# (SA285 (b)): the step materializes the bundled module manifests and runs the
# only core `poetry build`; scripts/check_core_build_routing.py fails when a
# script, this Makefile, or a workflow builds the core wheel outside it.
build-core:
	@$(MAKEFILE_ROOT)scripts/build_core_wheel.sh

# Build every coordinated-release distribution in the shared roster's order.
# The core wheel goes through the one shared core-build step, which materializes
# the bundled module manifests; every other release package builds directly
# from the repository tree.  Release-only README, version and dependency
# preparation stays with the publish and install stations, not this local build.
build:
	@if [ -z "$(strip $(WS_RELEASE_DIRS))" ]; then \
		echo "Error: the release roster in scripts/gate_registry.json is empty."; \
		exit 1; \
	fi
	@set -e; for package in $(WS_RELEASE_DIRS); do rm -rf "$$package/dist/"; done
	@set -e; \
	for package in $(WS_RELEASE_DIRS); do \
		if [ "$$package" = "quickscale_core" ]; then \
			$(MAKEFILE_ROOT)scripts/build_core_wheel.sh; \
		else \
			(cd "$$package" && poetry build); fi; done  # non-core wheel build
	@echo "✅ Build complete! See dist/ in each package."

# Build one release candidate (no upload).  The candidate lives in
# dist/ with release-candidate.json and release-candidate.sha256; per-package
# dist/ directories are build inputs only and are never reused as publication
# evidence.  Pass a supplied candidate to the script directly with --manifest.
publish-build:
	@scripts/publish.sh build

# Build/verify a candidate, smoke its exact files, then publish to TestPyPI
publish-test:
	@scripts/publish.sh test

# Build/verify a candidate, smoke its exact files, then publish to production PyPI
publish-prod:
	@scripts/publish.sh prod

# Build/verify a candidate once, smoke it, then publish TestPyPI, confirm, PyPI
publish-full:
	@scripts/publish.sh full

# Publish module changes to its split branch using force-with-lease safety (SA117 Phase 4).
# Usage: make publish-module MODULE=auth EXPECTED_REMOTE_SHA=<40-hex-remote-sha>
#   EXPECTED_REMOTE_SHA is required: the exact 40-hex SHA currently expected on
#   the remote split branch. An absent remote branch is not authorization.
#   --clean clears the git subtree cache.
publish-module:
	@set -eu; \
	module=$(call shell_quote,$(value MODULE)); \
	expected_remote_sha=$(call shell_quote,$(value EXPECTED_REMOTE_SHA)); \
	if [ -z "$$module" ]; then echo "Error: MODULE is required (e.g. make publish-module MODULE=auth EXPECTED_REMOTE_SHA=<40-hex-remote-sha>)"; exit 1; fi; \
	case "$$module" in ''|[!a-zA-Z0-9]*|*[!a-zA-Z0-9_-]*) echo "Error: MODULE must be a bare alphanumeric slug (letters, digits, '_' or '-')."; exit 1;; esac; \
	if [ -z "$$expected_remote_sha" ]; then echo "Error: EXPECTED_REMOTE_SHA is required (e.g. make publish-module MODULE=auth EXPECTED_REMOTE_SHA=<40-hex-remote-sha>)"; exit 1; fi; \
	case "$$expected_remote_sha" in *[!0-9a-fA-F]*) echo "Error: EXPECTED_REMOTE_SHA must be exactly 40 hexadecimal characters."; exit 1;; esac; \
	if [ "$${#expected_remote_sha}" -ne 40 ]; then echo "Error: EXPECTED_REMOTE_SHA must be exactly 40 hexadecimal characters."; exit 1; fi; \
	scripts/publish_module.sh "$$module" --expected-remote-sha "$$expected_remote_sha" $(if $(CLEAN),--clean,)

# Publish every outdated module serially. Each module's remote SHA is observed
# live right before its own force-with-lease push; stops at the first failure.
publish-modules:
	@scripts/publish_module.sh --publish-all $(if $(CLEAN),--clean,)

# Show split-branch status for all modules
publish-module-status:
	@scripts/publish_module.sh --status

# Fail when a module changed after its immutable VERSION split tag was sealed.
# The check names the stale module and points at the Phase 5 reseal path.
# Manual alias for the publish-bound seal freshness check.
check-module-seals: release-check-module-seals

# Run, on the exact commit about to be tagged, what only the release-tag run
# checks. Read-only: it never creates, moves or pushes a tag.
release-tag-check:
	@PYTHON=$(call shell_quote,$(PYTHON)) scripts/release_tag_check.sh

# Disabled in SA117 Phase 4: inspect status before choosing publication or recovery.
publish-modules-outdated:
	@echo "Error: publish-modules-outdated is disabled in SA117 Phase 4; run make publish-module-status, publish only observed outdated branches, and recover confirmed absent branches."; exit 1

# Seal tags are deliberately narrower than a broad ``git push --tags``: that
# unsafe command could push the local core tag and trigger PyPI publication.
# These recipes never push directly; all operations go through the wrapper.
seal-module:
	@if [ -z "$(MODULE)" ]; then echo "Error: MODULE is required (e.g. make seal-module MODULE=auth VERSION=0.87.0)"; exit 1; fi
	@if [ "$(origin VERSION)" != "command line" ] || [ -z "$(VERSION)" ]; then echo "Error: VERSION is required explicitly (e.g. make seal-module MODULE=auth VERSION=0.87.0)"; exit 1; fi
	@scripts/publish_module.sh $(MODULE) --seal --version $(VERSION) $(if $(PREVIOUS_VERSION),--previous-version $(PREVIOUS_VERSION),)

seal-modules:
	@if [ "$(origin VERSION)" != "command line" ] || [ -z "$(VERSION)" ]; then echo "Error: VERSION is required explicitly (e.g. make seal-modules VERSION=0.87.0)"; exit 1; fi
	@scripts/publish_module.sh --seal-all --version $(VERSION) $(if $(PREVIOUS_VERSION),--previous-version $(PREVIOUS_VERSION),)

seal-status:
	@if [ "$(origin VERSION)" != "command line" ] || [ -z "$(VERSION)" ]; then echo "Error: VERSION is required explicitly (e.g. make seal-status VERSION=0.87.0)"; exit 1; fi
	@scripts/publish_module.sh --status --version $(VERSION)

# Clean build artifacts, including every coordinated-release distribution and
# the root release candidate that manual publication consumes.
clean:
	@set -e; for package in $(WS_RELEASE_DIRS); do rm -rf "$$package/dist/"; done
	rm -rf dist/ release-candidate.json release-candidate.sha256
	rm -rf .pytest_cache/ .mypy_cache/ .ruff_cache/
	rm -rf htmlcov/ htmlcov_*/ .coverage coverage.json
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@echo "✅ Cleaned!"

# --- Legacy Symlink ---

# Mount symlink pointing to ../quickscale-legacy
legacy-mount:
	@scripts/quickscale_legacy_symlink.sh mount

# Remove legacy symlink
legacy-unmount:
	@scripts/quickscale_legacy_symlink.sh unmount

# Show legacy symlink status
legacy-status:
	@scripts/quickscale_legacy_symlink.sh status

# --- Version Management ---
# Single source of truth: VERSION file
# Delegates to scripts/version_tool.sh for multi-package sync
#
# Usage:
#   make version-check              - Verify VERSION matches all pyproject.toml files
#   make version-update             - Update all versioned files from VERSION (pyproject.toml, dependencies, _version.py, docs)
#   make bump-version 0.76.0        - Set new version and update all files

SUPPORTED_COMMANDS := bump-version
SUPPORTS_MAKE_ARGS := $(findstring $(firstword $(MAKECMDGOALS)), $(SUPPORTED_COMMANDS))
ifneq "$(SUPPORTS_MAKE_ARGS)" ""
  VERSION_ARG := $(wordlist 2,$(words $(MAKECMDGOALS)),$(MAKECMDGOALS))
  $(eval $(VERSION_ARG):;@:)
endif

# Read version from VERSION file
VERSION := $(shell cat VERSION 2>/dev/null | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$$//')

version-check:
	@scripts/version_tool.sh check

version-update:
	@scripts/version_tool.sh update

bump-version:
	@if [ -z "$(VERSION_ARG)" ]; then echo "Error: version argument required (e.g. make bump-version 0.76.0)"; exit 1; fi
	@echo "$(VERSION_ARG)" > VERSION
	@echo "  UPDATED: VERSION"
	@scripts/version_tool.sh update
	@echo "✅ Version bumped to $(VERSION_ARG)"
