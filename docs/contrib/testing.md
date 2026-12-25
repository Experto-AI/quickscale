# Testing Guide

Use this guide for QuickScale-specific test selection, locations, commands,
fixtures, and contamination-prevention reminders. [rules.md §6–7](rules.md#6-testing)
is authoritative for the testing and debugging rules.

## Test Category Decision Tree

```text
What are you testing?

QuickScale Core (generator, templates, file utils, config)
-> Unit/Integration Test -> quickscale_core/tests/
   - Standard unit tests: no marker needed
   - Multi-step workflow tests: @pytest.mark.integration

QuickScale CLI (commands: plan, apply, status, up, down...)
-> Unit Test -> quickscale_cli/tests/
   - Use cli_runner fixture; mock filesystem and Docker

Module Logic (auth, crm, blog, and other quickscale_modules)
-> Unit Test -> quickscale_modules/<name>/tests/
   - Django TestCase with --ds=tests.settings

Complete User Journey (requires running Docker)
-> E2E Test -> @pytest.mark.e2e (anywhere in quickscale_core/ or quickscale_cli/)
   - Run separately via: make test-e2e
```

## Running Tests

Pick the command from the validation tier the current work owns —
[Validation Tiers](../technical/validation_policy.md#validation-tiers) is
authoritative for tier selection and for what each tier owes. In short:
`make check-change` runs the change-aware lint, typecheck, unit selection plus
the focused pytest node; `make check-task` runs the detected section unit and
module integration suites — a repository gate match runs a scoped `make check`
instead of the standalone unit dispatch while touched-module integration still
runs, a full-set, unplaced-path or suite-less fallback runs plain `make check`,
and lint and typecheck are omitted only when the task plan dispatches no `make
check`, so run `make lint` and `make typecheck` alongside it; both remain
required for a task-owned delta, and `make check-change` does not replace the
task-tier suites. `make check-release` runs VERSION parity and the full CI
lanes, and the hosted `verify.yml` run on the `develop` push finishes the
release tier. Run one tier command rather than stacking a narrower target before
a wider one that repeats it — and do not reach for a wider command to establish
a baseline.

```bash
# change tier: the change-aware selection plus one focused pytest node (T= optional)
make check-change T=quickscale_core/tests/test_<area>.py::test_<case>
# the focused node is the same direct form:
# poetry run pytest quickscale_core/tests/test_<area>.py --tb=short -m "not e2e" -o addopts= --no-cov

# task tier: the detected section unit suites and touched module integration suites
make check-task
# module-focused check: keyword expression through the owned PostgreSQL profile (never direct pytest)
make test-integration MODULE=<name> K=<test-name-or-keyword-expression>

# release tier: every hosted verify.yml lane locally; the hosted run finishes it
make check-release

# Lower-level: unit + integration tests for all packages (excludes e2e)
make test

# Unit tests only (no integration tests)
make test-unit

# Run tests for a specific section
make test -- --core      # quickscale_core only
make test -- --cli       # quickscale_cli only
make test -- --modules   # quickscale_modules only (owned PostgreSQL profile)
```

A module section provisions the same private PostgreSQL profile as
`make test-integration`; a focused `K=` run skips the coverage gate, not the
database.

```bash
# Stop on first failure
make test-unit ARGS='-x'
poetry run pytest quickscale_core/tests --exitfirst --tb=short -m "not e2e"

# E2E tests only (requires Docker)
make test-e2e
```

## Re-running After a Failure

A failing run is the start of a fix cycle, and repeating the whole lane to
re-check one test is the slow way through it. Narrow the rerun instead:

```bash
# Re-run only what failed last time (recorded to .quickscale/last-failures.json)
make retry
make retry-show                     # print those commands without running them

# Narrow by hand
make test-unit K=test_render_theme
make test-integration MODULE=blog K=test_rls
make test-e2e K=test_wheel_lifecycle
make test-unit ARGS='-x --lf'       # raw pytest flags

# Re-run one stage of the local CI pipeline
make ci ONLY=integration
make ci FROM=coverage               # resume from a stage onward
make ci SKIP_INSTALL=1              # skip the dependency install
```

`K=`/`ARGS=` disable the coverage gate for the scoped run, because a narrowed
selection measures almost no code and would otherwise fail `--cov-fail-under=90`
on tests that passed. `ONLY=`/`FROM=`/`SKIP_INSTALL=` mark the run
`PARTIAL CI — NOT a full pass`. Both print a warning saying so: neither is a
substitute for the tier command that owns the change. See
[Scoping and Rerun Variables](../technical/validation_policy.md#scoping-and-rerun-variables).

## Tests That Run Make

A test that starts `make` inherits the outer gate's variables. Remove Make's
control variables (`MAKEFLAGS`, `MFLAGS`, `GNUMAKEFLAGS`, `MAKELEVEL`,
`MAKEOVERRIDES`) and every selection variable the target reads (such as
`SECTIONS`, `SECTION` and `MODULE`) from the child environment, then pass the
values under test explicitly.

## Database-Backed Test Setup

Unit and integration tests that require PostgreSQL in `quickscale_core/` use the
test compose file below.

Use the Docker Compose v2 plugin command syntax (`docker compose`). The
compose file name stays `docker-compose.test.yml`.

```bash
# Start PostgreSQL test database (quickscale_core)
docker compose -f quickscale_core/tests/docker-compose.test.yml up -d test-db

# Run unit and integration tests
make test

# Cleanup
docker compose -f quickscale_core/tests/docker-compose.test.yml down
```

## Repo Test Placement and Fixtures

### Unit Tests

- CLI command tests live in `quickscale_cli/tests/`; use `cli_runner` and mock
    filesystem or Docker interactions when the command path needs isolation.
- Core generator, file utility, and config tests live in
    `quickscale_core/tests/`.

Available fixtures (`quickscale_core/tests/conftest.py`):
- `generated_project_path` — generates a full project into `tmp_path` and returns the path
- `sample_project_name` — returns `"testproject"`
- `sample_project_config` — returns a config dict

Available fixtures (`quickscale_cli/tests/conftest.py`):
- `cli_runner` — Click `CliRunner` instance
- `sample_project_name` — returns `"testproject"`

### Integration Tests

- Use `quickscale_core/tests/` with `@pytest.mark.integration` for multi-step
    workflow coverage that stays below full E2E.

### E2E Tests

- Use `@pytest.mark.e2e` for full-journey coverage in `quickscale_core/` or
    `quickscale_cli/` tests.
- Run E2E separately via `make test-e2e`.

## Test Contamination Pitfalls

### Avoid global module mocking without cleanup

Global module replacement such as `sys.modules[...] = MagicMock()` leaks across
tests unless you pair it with reliable teardown logic.

### Use local patching or fixture-scoped setup

Use local patching or fixture-scoped setup so cleanup is automatic and
readable.

### Restore environment and temporary resources

Apply the same restoration discipline to temp files, caches, and any mutable
global registries.

## Testing Exit Criteria

Before considering a test update complete, confirm that:

- the test category and location match the repo-specific structure above
- the shared testing standards were followed for behavior focus, isolation, and maintainability
- the selected commands provide enough evidence for the changed behavior at the declared validation tier
- every check deferred to a wider tier is reported with that tier named
- failures that appear during authoring are handled through root-cause debugging rather than test padding or scope drift
