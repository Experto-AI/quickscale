# scripts

Repository maintenance and workflow scripts for QuickScale.

Most scripts are intended to be run from the repository root so repo-relative paths and Poetry-managed commands resolve correctly. Prefer running shared workflows through the root [Makefile](../Makefile) first, and call `./scripts/<name>.sh` directly only when there is no matching `make` target or a script header says otherwise.

## Preferred entrypoint

Use the root Makefile as the default interface for setup, quality checks, tests, docs, publishing, and legacy helpers.

Preferred maintainer-facing command map:

| Script | Preferred command from repo root |
|---|---|
| `./scripts/bootstrap.sh` | `make bootstrap` |
| `./scripts/install_global.sh` | `make install` |
| `poetry run python scripts/website_migrate.py fresh-first --donor /abs/path --recipient /abs/path` | `make website-migrate-fresh DONOR=/abs/path RECIPIENT=/abs/path` |
| `poetry run python scripts/website_migrate.py fresh-first --donor /abs/path --recipient /abs/path --dry-run --report-path /abs/path/report.json` | `make website-migrate-fresh DONOR=/abs/path RECIPIENT=/abs/path DRY_RUN=1 REPORT=/abs/path/report.json` |
| `poetry run python scripts/website_migrate.py iterate --donor /abs/path --recipient /abs/path` | `make website-migrate-iterate DONOR=/abs/path RECIPIENT=/abs/path` |
| `poetry run python scripts/website_migrate.py iterate --donor /abs/path --recipient /abs/path --dry-run --report-path /abs/path/report.json` | `make website-migrate-iterate DONOR=/abs/path RECIPIENT=/abs/path DRY_RUN=1 REPORT=/abs/path/report.json` |
| `./scripts/quickscale_legacy_symlink.sh mount` | `make legacy-mount` |
| `./scripts/quickscale_legacy_symlink.sh unmount` | `make legacy-unmount` |
| `./scripts/quickscale_legacy_symlink.sh status` | `make legacy-status` |
| `./scripts/check_ci_locally.sh` | `make ci` or `make ci-e2e` (stage selection: `make ci ONLY=<stage>`, `FROM=<stage>`, `SKIP_INSTALL=1`) |
| `./scripts/check_quality.sh` | `make quality` |
| `./scripts/lint.sh` | `make lint-fix` and/or `make typecheck` |
| `./scripts/lint_agentic_flow.sh` | `make lint-agent` |
| `./scripts/lint_frontend.sh` | `make lint-frontend` |
| `./scripts/compile_docs.sh` | `make docs` |
| `./scripts/test_unit.sh` | `make test` or `make test-unit` |
| `./scripts/test_e2e.sh` | `make test-e2e` |
| `poetry run python scripts/record_failures.py replay` | `make retry-show` (`make retry` also runs the printed commands) |
| `./scripts/publish.sh build` | `make publish-build` |
| `./scripts/build_core_wheel.sh` | `make build-core` (materializes the bundled module manifests, then builds the core wheel) |
| `./scripts/publish.sh test` | `make publish-test` |
| `./scripts/publish.sh prod` | `make publish-prod` |
| `./scripts/publish.sh full` | `make publish-full` |
| `./scripts/publish_module.sh <module> --expected-remote-sha <40-hex-remote-sha>` | `make publish-module MODULE=<module> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>` |
| `./scripts/publish_module.sh --publish-all` | `make publish-modules` |
| `./scripts/publish_module.sh --status` | `make publish-module-status` |
| `poetry run python scripts/check_module_seals.py` | `make check-module-seals` (manual alias) and `make release-check-module-seals` (publish gate set) |
| `./scripts/publish_module.sh --publish-outdated` | [DISABLED legacy mode] `make publish-modules-outdated` |
| `./scripts/version_tool.sh check` | `make version-check` |
| `./scripts/version_tool.sh update` | `make version-update` after editing `VERSION`, or `make bump-version X.Y.Z` to update `VERSION` first |
| `poetry run python scripts/check_version_lockstep_scope.py worktree` | `make lockstep-check` (add `SCRIPTS_ONLY=1` for Phase 1 backward compat) |
| `poetry run python scripts/check_version_lockstep_scope.py emit` | `make lockstep-emit` |
| `poetry run python scripts/check_version_lockstep_scope.py lock` | `make lockstep-lock` (add `SCRIPTS_ONLY=1` for Phase 1 backward compat) |
| `poetry run python scripts/check_version_lockstep_scope.py lock-diff --baseline-ref REF --candidate poetry.lock --expected-version X.Y.Z` | `make lockstep-lock-diff LOCKSTEP_BASELINE_REF=REF` (candidate/evidence/version variables are overridable) |
| `poetry run python scripts/verify_publication_evidence.py capture --version X --phase Y` | `make publication-capture VERSION=X PHASE=Y` |
| `poetry run python scripts/verify_publication_evidence.py verify --evidence PATH` | `make publication-verify EVIDENCE=PATH` |
| `poetry run python scripts/verify_publication_evidence.py authorize --version X --evidence-digest D` | `make publication-authorize VERSION=X DIGEST=D` |
| `poetry run python scripts/verify_publication_evidence.py rollback --auth-token T --evidence-digest D` | `make publication-rollback TOKEN=T DIGEST=D` |
| `poetry run python scripts/verify_public_module_apply.py apply --module M --target T --executable E --argv A --version V --declared-origin O --expected-origin X` | `make module-apply-probe MODULE=M TARGET=T EXEC=E ARGV=A DECLARED=O EXPECTED=X` |
| `poetry run python scripts/verify_public_module_apply.py check-origin --module M --declared-origin O --expected-origin E` | `make module-origin-check MODULE=M DECLARED=O EXPECTED=E` |
| `poetry run python scripts/verify_public_module_apply.py check-containers --target T` | `make module-container-check TARGET=T` |
| `poetry run python scripts/check_gate_parity.py` | `make check-gate-parity` (also blocking in `make check`) |
| `poetry run python scripts/check_commit_testimony.py` | `make check-commit-testimony` (also blocking in `make check`) |
| `poetry run pytest scripts/ -p no:cacheprovider --no-cov -q` | `make check-gate-suites` |
| `poetry run python scripts/check_security_gates.py dependency-vulnerabilities` | `make check-dependency-vulnerabilities` |
| `poetry run python scripts/check_security_gates.py static-analysis` | `make check-security-static-analysis` |
| `poetry run python scripts/check_website_migration_smoke.py` | `make check-website-migration-smoke` |
| `poetry run python scripts/check_generated_deploy_posture.py` | `make check-generated-deploy-posture` |
| `poetry run python scripts/check_generated_project_automation.py` | `make check-generated-project-automation` (renders offline; runs inside the provisioned PostgreSQL profile) |
| `poetry run python scripts/check_migration_freeze.py` | `make check-migration-freeze` |
| `poetry run python scripts/check_security_gates.py security-negative-probes` | `make check-security-negative-probes` (alias: `make security-negative-probes`) |
| `poetry run python scripts/check_generated_workflow_lint.py` | `make check-generated-workflow-lint` |
| `poetry run python scripts/sync_migration_hashes.py --check` | `make check-migration-hashes` |
| `poetry run python scripts/refresh_action_pins.py [--check]` | `make refresh-action-pins` (add `CHECK=1` for the report-only mode; needs network) |
| `./scripts/test_isolation_conformance.sh` | `make isolation-conformance` |
| `poetry run python scripts/test_gate_parity.py` | `poetry run pytest scripts/test_gate_parity.py -q --tb=short` |
| `poetry run python scripts/sync_ci_gate_jobs.py --check` | `make check-ci-gate-generation` |

If a script is part of a larger repo workflow, assume the Makefile is the preferred maintainer-facing entrypoint.

## Script groups

### Bootstrap and local setup

- [bootstrap.sh](./bootstrap.sh) — bootstraps the local development environment with Poetry (`make bootstrap`)
- [install_global.sh](./install_global.sh) — installs the global QuickScale command for local use (`make install`)
- [quickscale_legacy_symlink.sh](./quickscale_legacy_symlink.sh) — manages legacy compatibility symlinks (prefer `make legacy-mount`, `make legacy-unmount`, or `make legacy-status`)

### Website-migration maintainer workflows

- [website_migrate.py](./website_migrate.py) — maintainer-only website-migration helper. `make website-migrate-fresh` mutates the throwaway recipient and runs the local verification stack by default; add `DRY_RUN=1` to emit the plan/report without mutation. `make website-migrate-iterate` runs one migration iteration: it regenerates the throwaway recipient from the donor's `quickscale.yml` (slug, package, theme, and modules) through a staging directory and `quickscale apply --split-refs-from-branches`, then runs the fresh-first workflow against it. Use `REPORT=/abs/path/report.json` to persist the JSON handoff file.

### Quality, validation, and docs maintenance

- [check_ci_locally.sh](./check_ci_locally.sh) — runs a local CI-style validation flow (prefer `make ci` or `make ci-e2e`). Accepts `--skip-install`, `--from NAME`, and `--only NAME[,...]` over the stage names `install static coverage integration e2e`, for re-running one stage while fixing what a full run surfaced. Any of those marks the run `PARTIAL CI — NOT a full pass` and lists the skipped stages; stage selection is applied at the stage call sites and never inside `run_static_gates_serial` / `run_static_gates_parallel`, which both consume the registry-derived gate inventory loaded in the declaration prefix. The per-gate display arms in `describe_local_conformance_gate` are generated between the local-gate-arm markers from each gate's registry-owned `local` metadata; a gate without it keeps the generic fallback text, and `make check` fails when the region is stale.
- [check_quality.sh](./check_quality.sh) — runs broader code-quality analysis over every package's source and the non-test Python under `scripts/` (prefer `make quality`)
- [check_core_build_routing.py](./check_core_build_routing.py) — routing guard for the one shared core-build step: it scans the shell scripts under `scripts/` and `.github/`, the Python scripts under `scripts/` (their `subprocess`/`os.system` build calls), the `Makefile`, and the `run` blocks of workflow and composite-action YAML under `.github/` for `poetry build` commands outside [build_core_wheel.sh](./build_core_wheel.sh); every other build must carry the `# non-core wheel build` declaration, and a declared command that still statically resolves to `quickscale_core` fails. Tests: [test_check_core_build_routing.py](./test_check_core_build_routing.py).
- [check_module_conventions.py](./check_module_conventions.py) — thin entry point for the rule 40 conformance check (`make check-module-conventions`). The detectors live by rule theme under [module_conventions/](./module_conventions/), one module per theme plus `core.py` for corpus loading and shared AST helpers; each theme's control cases live in [tests_module_conventions/](./tests_module_conventions/).
- [lint.sh](./lint.sh) — runs standardized Ruff auto-fixes plus MyPy checks for Python packages (prefer `make lint-fix` / `make typecheck`)
- [lint_agentic_flow.sh](./lint_agentic_flow.sh) — runs focused linting for agentic-flow work (`make lint-agent`)
- [lint_frontend.sh](./lint_frontend.sh) — validates the React theme frontend toolchain (`make lint-frontend`)
- [compile_docs.sh](./compile_docs.sh) — mirrors the `docs/contrib/` guides into `.cursor/rules/` (`make docs`)

### Test runners

- [test_unit.sh](./test_unit.sh) — runs unit tests only (prefer `make test` or `make test-unit`)
- [test_e2e.sh](./test_e2e.sh) — runs local end-to-end tests and supporting setup (`make test-e2e`)
- [record_failures.py](./record_failures.py) — snapshots the pytest `lastfailed` caches of every rootdir into `.quickscale/last-failures.json` after a failing run (`record`), and turns that file back into the exact rerun commands (`replay`). Prefer `make retry` / `make retry-show`. Uses only the standard library, so it runs under the bare `python3` the local CI script resolves. Recording is a convenience and never changes a target's exit status. Stages that run pytest with `-p no:cacheprovider` write no cache and record a stage-level command instead of individual node ids.
- [test_record_failures.py](./test_record_failures.py) — hermetic tests for the failure recorder: rootdir discovery, node-id-to-keyword reduction, per-rootdir repro shaping (a core failure maps to `test-unit` even when the integration stage surfaced it), the freshness bound that excludes caches a run never touched, refusal to replay without a record, and round-trip `record` → `replay`.
- [test_focused_test_targets.py](./test_focused_test_targets.py) — pins the scoping contract of the Makefile test targets through `make -n`: that `K=`/`ARGS=` drop the coverage gate (and that an unscoped run keeps it), that clearing `addopts` does not widen the marker selection, that scoped runs default to serial, that the recording trap restores the original exit status, and that `ci` forwards `ONLY`/`FROM`/`SKIP_INSTALL` only when asked.

### Release and distribution

- [publish.sh](./publish.sh) — builds one release candidate and publishes its exact files (prefer `make publish-build`, `make publish-test`, `make publish-prod`, or `make publish-full`). `test`/`prod`/`full` build a fresh candidate in `dist/` or accept `--manifest PATH --dist-dir PATH`, smoke that candidate, and upload only its manifest-listed wheel and sdist per distribution; stale per-package `dist/` contents are never reused. `release_candidate.py` owns the manifest, checksum, and per-distribution staging operations.
- [build_core_wheel.sh](./build_core_wheel.sh) — the one shared `quickscale_core` wheel build step: it materializes the bundled module manifests and runs the only core `poetry build`. `make build`, `make manifest-sync`, `make lockstep-lock-diff`, the publish workflow, `publish.sh`, `install_global.sh`, and the installed-wheel provisioner route through it, and [check_core_build_routing.py](./check_core_build_routing.py) fails when one of those surfaces builds core outside it.
- [publish_module.sh](./publish_module.sh) — publishes module changes to split branches using force-with-lease safety, reports module split-branch status (`make publish-module MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>`, `make publish-module-status`). The SHA must be freshly observed immediately before each mutable update; `--status` reports up-to-date, outdated, unpublished (confirmed absent), and unobservable branches, and prints a ready-to-paste command only for an outdated branch with an observed existing tip. It also reports a module whose current split differs from its `X.Y.Z` seal tag as **sealed but stale**. Restore a confirmed absent branch through maintainer recovery; restore remote access before retrying an unobservable branch. **Note**: `--publish-outdated` / `make publish-modules-outdated` is **disabled** in the legacy mode — use `make publish-modules` (`--publish-all`), which publishes every outdated module with its own freshly observed lease and ancestry check.
- [check_module_seals.py](./check_module_seals.py) — seal-freshness lane of the publish quality check (`make release-check-module-seals` in the publish gate set; `make check-module-seals` remains the manual alias, also first in `make release-gate`). It compares each module's current subtree split with the peeled `splits/<module>-module/<VERSION>` tag on `origin`, and every published split branch tip's tree with the same seal tag's tree; an unsealed module passes, while a tag that no longer matches or a branch that moved after sealing fails with the module named and the Phase 5 reseal path. It needs network access to observe the remote tags and split branches. The gate declares only the publish context because seals are provisional until a release is resealed.
- [version_tool.sh](./version_tool.sh) — checks and synchronizes version metadata (`make version-check`, `make version-update`, or `make bump-version X.Y.Z`; direct script commands: `check`, `update`)
- [refresh_action_pins.py](./refresh_action_pins.py) — release-time operator tool for the supply-chain pins: it resolves every SHA-pinned third-party action's latest release and rewrites the pin to that release's commit SHA with a version comment. Catalog-owned pins — the generated hosted jobs' `actions/checkout`, `actions/setup-python`, and `snok/install-poetry` refs — move by rewriting the constants in `sync_ci_gate_jobs.py` and regenerating its marked region, never by a workflow edit; every other pin is rewritten in place. `--check` reports stale pins without writing and exits 1. It needs network access and is deliberately not a registered gate: no CI context runs it. `publish_procedure.md` runs it before release-tier validation.

### Gate registry and generated wiring

- [gate_registry.json](./gate_registry.json) — strict JSON v1 declarative gate registry declaring every gating checkpoint across all five execution contexts (local-serial, local-parallel, hosted CI, publish, e2e-trigger). It currently binds twenty-one hosted jobs, including the website-migration smoke, generated deploy posture, generated-project automation, CSRF-exempt, behavioural-commit testimony, generated-project contract vintage, Trivy dependency-vulnerability, Bandit static-security, zizmor workflow-security, gitleaks tree-and-history secret-scanning, module-conventions rule 40, migration-freeze, security negative-probes, generated-workflow actionlint, migration-hash, and split-facade import gates; the Make targets, local stage membership, hosted jobs, E2E trigger paths, publish gate steps, the gate-roster table in `docs/technical/validation_policy.md`, the local runner's display arms in `scripts/check_ci_locally.sh`, and the gate-help region of `Makefile` are generated from it. Each hosted-context gate carries a `hosted` object and each publish-context gate a `publish` object; both own their generated station's unique positive execution order plus its display/step labels (and the hosted full-history checkout flag, the hosted PostgreSQL provisioning profile, or the publish command prefix where one applies). An optional per-gate `help` string is the curated comment for the generated Make target, falling back to the gate description. An optional per-gate `local` object (`order`, `description`, `success`, `failure_label`) is the local runner's curated display arm; an optional per-gate `makefile_help` object (`order`, `text`) is the Makefile help line, whose text must name its own Make target. Both optional objects must be emitted verbatim, so the schema rejects newlines, leading or trailing whitespace, and double quotes, backslashes, dollar signs, or backticks in their text. Loaded and validated at startup by `check_gate_parity.py`. Only plain JSON is accepted (no YAML constructs, no trailing commas, no unquoted keys). Duplicate mapping keys are explicitly rejected at the JSON parser level before structural schema validation.

  **`trigger_inputs` contract**: the legacy name does not describe conditional gate execution. Each E2E-bound gate contributes one ordered share of the hand-declared partition of `.github/workflows/e2e.yml`'s `pull_request.paths` allowlist; the generated workflow also appends the wheel-build input inventory derived from the workspace roster and the core build declaration, and a gate may not restate a derived input. The field never controls whether a gate runs. If any execution context ever skips a gate based on `trigger_inputs`, promote this contract for a rename or redesign instead of giving the legacy name a second meaning.
- [check_commit_testimony.py](./check_commit_testimony.py) — fail-closed Git-range gate for non-merge commits that change hosted workflows, `scripts/gate_registry.json`, or a provisioning-station command block. Each such commit must carry a `vNN` roadmap reference in its message, bare (`v88`) or dotted (`v0.88.0`); no ticket form or changelog entry substitutes for it. Prefer `make check-commit-testimony`; CI checks the pull-request range from a full-history checkout.
- [check_project_contract_vintage.py](./check_project_contract_vintage.py) — fail-closed Git-range gate for commits that change a generated-project contract: any template the generator emits (the watched set derives from the generator's emission mapping, not a path list), a generator change that alters or reroutes the emitted file set, any public module of `quickscale_core.runtime` beyond a comment/docstring-only Python edit (the watched set derives from each compared revision's runtime tree; a private `_`-prefixed module is an internal refactor and stays outside the rule, and the watch applies only from the commit that introduces the declaration's `runtime_watch_since` boundary), any change under a shipped module's `src/` runtime tree from the declaration's `runtime_adoption_since` boundary onward (a version-stamp-only release bump and a comment/docstring-only Python edit are exempt), or a module manifest's `contract_vintage` step whose text changes without a new id. A commit that changes an emitted template, the emission mapping, a public runtime module, or a shipped module's runtime tree must also change the project contract declaration `quickscale_core/src/quickscale_core/data/project_contract.yml` and declare a step id it has never declared before; a changed module step needs a fresh id in its own manifest. A new runtime step cannot be `informational`: a core runtime change is `package` (with its `package_minimum`) or `manual`, while a shipped-module runtime change is `manual` and must carry a content-check target under `modules/<module>/` for every changed module, because the core pin does not prove the embedded copy. Either way the new id must be unused by every other declaration because adopted ids share one namespace. An existing project step's semantic body — its class, its content/hash check with every target and its optionality, or a package step's minimum pin — must also get a new id when it changes, because the same id under changed evidence would let a project that already recorded it pass work it never did; a prose-only edit keeps its id only with the step's explicit `prose_only: true` reviewed marker. That identity rule applies from the declaration's `step_identity_since` boundary onward, so earlier history stays exempt. A deleted emitted template or public runtime module stays watched while it is gone, retired manifests keep their historical ids in the namespace, and merge resolutions are compared against every parent. The rule applies from the commit that introduces the declaration onward; earlier changes are exempt, so historical commits do not block a release pull request. `--staged` checks the index for pre-commit. Prefer `make check-project-contract-vintage`; CI checks the pull-request range from a full-history checkout.
- [check_migration_freeze.py](./check_migration_freeze.py) — content-identity gate for the clean-break freeze. It validates the checked-in `scripts/migration_hashes.json` through the generator's own strict loader, then fails when a recorded migration file of a shipped module was edited in place or deleted, when the manifest's module set differs from the shipped inventory, or when a numbered migration names a private (`_`-prefixed) symbol — the historical `models._BlogMediaAssetImageField` shape included. The manifest is append-only: the gate also reads `scripts/migration_hashes.json` at the latest release tag and fails when a value that release recorded changed or disappeared, so a `--write` regeneration cannot re-freeze an edited or deleted released file. A release tag that resolves to the checked-out commit is not its own baseline; a non-shallow clone's tags are Git-maintained, while a shallow clone has the gate refresh the newest eligible tag from `origin` at depth 1 on every run. A tag that predates the manifest, or no baseline other than the checked-out release, passes with a notice instead, while an unreachable remote fails closed. A numbered migration not yet recorded is a legal forward addition; the next manifest regeneration records it. Exit codes: 0 = frozen identity intact; 1 = freeze violations; 2 = the manifest, a released manifest, a module tree, or the released baseline could not be inspected. Prefer `make check-migration-freeze`.
- [check_gate_parity.py](./check_gate_parity.py) — generated-wiring currency checker. It loads `gate_registry.json` through the authoritative strict-JSON schema (duplicate-key rejection, binding collisions, dependency-cycle detection) that the generator shares, then proves every file rendered from it by `sync_ci_gate_jobs.py` is current: the hosted/E2E/publish workflow regions, `scripts/gates.mk`, the gate-roster table in `docs/technical/validation_policy.md`, the display arms in `scripts/check_ci_locally.sh`, and the `Makefile` gate-help region. It also proves the generated E2E path allowlist covers the wheel-build input inventory derived from the workspace roster and the core build declaration: `VERSION`, the root and declared package READMEs, the workspace roster and gate registry, each release package's source tree and `pyproject.toml`, the build/shared-preparation helpers, the manifest materializer named by `build_core_wheel.sh`, and every module manifest. Exit codes: 0 = all generated files current and every wheel-build input covered; 1 = one deterministic unified diff per stale file on stdout (no ERROR on stderr); 2 = malformed/ambiguous input, an uncovered wheel-build input (`ERROR: [E2E_TRIGGER_GAP]`), or a derived inventory input absent from the tree (`ERROR: [E2E_TRIGGER_MISSING_INPUT]`) on stderr, no traceback.

  **Exit/stream behavior**:
  - **Direct CLI** (`poetry run python scripts/check_gate_parity.py`): stdout carries unified diffs (exit 1) or nothing (exit 0); stderr carries the success confirmation on exit 0 or leading `ERROR:` prefix messages on exit 2. Exit 1 has no `ERROR:` prefix on stderr.
  - **Make** (`make check-gate-parity`): translates ALL nonzero script exits to exit 2 for deterministic Make failure handling. On nonzero exit, both stdout and stderr from the script are merged and redirected to stderr with an additional `ERROR: [GATE_FAILED]` prefix. On exit 0, the success message is printed to stdout. This means `make check-gate-parity` exits 2 when the script returns 1 (generated drift) or 2 (schema/parse error, uncovered wheel-build input, or missing inventory input), unlike the direct CLI which distinguishes them.
- [test_gate_parity.py](./test_gate_parity.py) — focused pytest suite covering the current generated state, complete registry schema validation (including strict JSON v1 duplicate-key rejection, unknown/missing keys, unsafe IDs/paths, dependency validation, binding collisions, hosted/publish/help/local/makefile_help metadata shapes and orders, string "null" rejection, and the emitted-text character guards), malformed sources, generated-file drift detection for the Make include, the docs table, the local-runner arm region, and the Makefile help region, CLI stream behavior (exit 0/1/2), Make wrapper exit translation, the generator's hosted-job, E2E, publish, Make-include, local-arm, and Makefile-help projections, and the one-station fixture test proving a gate added to the registry alone appears in every generated station.

### Hosted CI and E2E gate generation

- [sync_ci_gate_jobs.py](./sync_ci_gate_jobs.py) — deterministic hybrid generator for the twenty-one registry-bound hosted jobs, the three consumer `needs` lists, the E2E pull-request path allowlist, the publish workflow's per-job gate-step regions, the fully generated `scripts/gates.mk` Make include, the gate-roster table in `docs/technical/validation_policy.md`, the display arms in `scripts/check_ci_locally.sh`, and the gate-help region of `Makefile`. The registry supplies hosted job IDs, Make targets, publish gate membership, each generated gate's Make recipe (`make_recipe`), E2E trigger paths, and the per-gate `hosted`/`publish`/`help`/`local`/`makefile_help` metadata: execution order, display names, check-step labels, the full-history checkout flag, the PostgreSQL provisioning profile that emits a service container and hosted-setup step, publish step labels, command prefixes and an optional target job (default `test`), each generated target's curated comment (falling back to the registry description), the local runner's curated arm text (falling back to its generic text), and the Makefile help line. A registry gate with a `make_target` must carry a `make_recipe` or be a declared hand-owned Makefile target (`check-gate-suites` keeps its hand-written inline recipe); generation fails closed otherwise, so a new gate cannot silently lose its Make target. The helper owns the E2E, publish, docs, local-arm, and Makefile-help generated marker pairs and bootstraps the two workflows around the existing `pull_request.paths` sequence or gate-step run when markers are absent (the docs, local-arm, and Makefile-help marker pairs are required). `--check` is read-only and reports a deterministic unified diff (exit 1 on any generated-text drift); `--write` updates the structurally owned marked regions and the wholly generated include atomically (exit 0 on success); `--print-check-targets` is the strict registry projection used by Make during parse-time target derivation. Malformed YAML/JSON, duplicate keys, an unregistered workflow job or a missing gate step, misplaced or incomplete markers, and semantic invariant failures emit one `ERROR:` line and exit 2.

The generation drift gate is part of the mandatory fast pre-commit gate (F-006): `make check` invokes `poetry run python scripts/sync_ci_gate_jobs.py --check` directly (non-recursively) after the registry-bound check targets, so stale hosted job IDs, `needs` lists, check commands, E2E markers/paths, publish gate steps, a stale `scripts/gates.mk`, a stale gate-roster table, stale local-arm display text, or a stale `Makefile` gate-help region fail `make check` with the deterministic diff. The generated-wiring currency checker (`check_gate_parity.py`) is also invoked directly by `make check`, and `make check-gate-parity` remains available as its focused blocking entrypoint. Both Make-driven invocations (the mandatory gates and their standalone targets) pass `--registry "$(GATE_REGISTRY)"`, so Make's registry-derived target selection and every validator in that invocation consume the identical registry — a `GATE_REGISTRY` override can never false-green against the default registry. Hosted CI runs the currency gate unconditionally in the test job. Run the focused targets solo to debug drift. To intentionally refresh the generated regions, run `poetry run python scripts/sync_ci_gate_jobs.py --write --registry scripts/gate_registry.json` from the repository root, then rerun `make check-ci-gate-generation` (or `make check`). Pre-edit validation tolerates a stale action ref so `--write` can project an action-pin refresh into the generated region — `make refresh-action-pins` relies on that — while post-generation validation still requires the facade's exact pinned refs.

The registered scripts gate is deliberately outside product coverage: `make check-gate-suites` runs exactly `$(PYTHON) -m pytest scripts/ -p no:cacheprovider --no-cov -q`, removes its temporary recursion sentinel, and leaves `.coveragerc` and the 90% product threshold unchanged. The twenty-one hosted registry-bound jobs are joined by seven justified unowned jobs, for twenty-eight hosted jobs total; twenty-one gates run locally across stages 3–7. `isolation-conformance` and the reusable `bypassrls` suite are exposed through Make for local use but remain hosted-unowned, PostgreSQL-backed jobs. Local Make execution provisions an owned PostgreSQL 18 lifecycle; hosted PostgreSQL jobs retain their service containers and invoke the matching `hosted-setup` helper profile before their consumers. The dependency gate acquires checksum-pinned Trivy v0.74.0 assets for supported Linux and macOS x86_64/arm64 hosts (Windows uses WSL) and fails on high-severity misconfigurations in a freshly generated project's `Dockerfile`; the static gate uses Bandit 1.9.4. Unsupported native hosts and all acquisition/database failures fail closed.

**Selector behavior**: With no selector, the generator checks hosted `ci.yml`, E2E `e2e.yml`, the publish gate-step regions in `.github/workflows/publish.yml`, the Make include `scripts/gates.mk`, the gate-roster table in `docs/technical/validation_policy.md`, the display-arm region in `scripts/check_ci_locally.sh`, and the gate-help region in `Makefile` (default). `--workflow PATH` selects hosted-only generation; `--e2e-workflow PATH` selects E2E-only generation; `--publish-workflow PATH` selects publish-only generation; `--make-include PATH` selects include-only generation; `--docs PATH` selects docs-table-only generation; `--local-script PATH` selects local-arm-only generation; `--makefile PATH` selects Makefile-help-only generation; supplying several checks exactly those. The publish workflow's gate-step regions are generated per target job (`test` by default, or a registry-owned `publish.job`) while its non-gate steps remain hand-maintained; every publish-bound registry gate carries the `publish` metadata its generated step is rendered from.

### Version lockstep and publication evidence

- [version_lockstep_scope.json](./version_lockstep_scope.json) — strict JSON fact home for the 106 ordered lockstep path records, mode/profile required-input declarations, help facts, consumer inventory, and REV-004 metadata.
- [check_version_lockstep_scope.py](./check_version_lockstep_scope.py) — scope guard with `worktree` (check candidate paths), `emit` (print filtered paths), `lock` (exact path-set match), and `lock-diff` modes. Direct and Make profiles derive requiredness and option help from `version_lockstep_scope.json`; Make path text is tokenized as data and never executed. NUL-path safe. Exit codes: 0 pass, 1 semantic rejection, 2 malformed invocation or unverifiable input.
- [test_check_version_lockstep_scope.py](./test_check_version_lockstep_scope.py) — focused pytest suite for scope guard: NUL rejection, path normalisation, allowlist loading, and all three modes. Hermetic (no git dependency for most tests; uses explicit path lists).
- [test_version_tool.py](./test_version_tool.py) — hermetic contract tests for the version tool plus temp-repo update workflow tests. Contract tests define version-string parsing, check/update/lock modes, and error handling. Temp-repo update tests (``TestUpdateWithTempRepo``) build a complete 12-module fixture repository, run ``version_tool.sh update`` / ``make version-update`` / ``make bump-version`` via subprocess, and assert exact mutation sets, caller parity, and Markdown exclusion.
- [verify_publication_evidence.py](./verify_publication_evidence.py) — publication evidence gate with `capture`, `verify`, `authorize`, and `rollback` operations. Evidence is written to a configurable path (default: `/tmp/opencode/publication-evidence/`). Authorization requires explicit parameters; rollback requires matching evidence digest. No production mutation. Records use the current namespace; a record written before the rename must be revoked or completed with the version that wrote it.
- [test_verify_publication_evidence.py](./test_verify_publication_evidence.py) — hermetic tests for publication evidence verification: evidence schema, scope digest, capture/verify/authorize/rollback operations, full capture→verify→authorize→rollback workflow.
- [verify_public_module_apply.py](./verify_public_module_apply.py) — public module apply verification covering argument validation, process execution (timeout, PGRP, failure precedence), evidence capture, origin-map consistency checks, resource cleanup, and zero container/volume checks. Testable with fake executables.
- [test_verify_public_module_apply.py](./test_verify_public_module_apply.py) — hermetic tests for module apply verification: argument validation, process execution, process group kill, evidence building, origin map checks, `ResourceCleanup` context manager, container/volume detection.

#### Lock-diff contract

`lock-diff` is the sole lock-drift route. Its strict contract requires `--baseline-ref`, the
repository-root `--candidate` (`poetry.lock`), and `--expected-version`; the
candidate root is derived from the supplied lock path. The checker validates
that this root is exactly the Git top-level repository, then validates the
authoritative regular inventory and canonical version values on each
side, including the twelve module package records in `poetry.lock`. Baseline
Git entries must be regular blobs in mode `100644` or `100755`; candidate
paths must be regular non-symlink files. Structural TOML, YAML, Python AST,
and `VERSION` parsing is strict and fail-closed. YAML anchors, aliases,
merges, and duplicate keys are rejected. The production canonical version
parser is used through a fail-closed wrapper.

Only those twelve validated `package.version` leaves are normalised when
comparing lock structures. Any other lock drift is a semantic failure. All
inventory values, including snapshots and lock module versions, must equal
that side's `VERSION`; `--expected-version` must agree with the candidate and
never overrides it.

Direct exit codes are `0` clean, `1` unauthorized lock drift, and `2`
malformed or unverifiable input. Evidence is schema version 1 JSON at
`/tmp/lockstep-evidence.json` by default, written atomically for exits
0/1 and removed after output-path safety checks (no evidence remains on exit
2). An output path resolving to any candidate inventory input is
rejected before stale-evidence removal. It binds
the resolved full baseline SHA plus candidate/root/lock digests.

The preferred Make route is:

```text
make lockstep-lock-diff LOCKSTEP_BASELINE_REF=<ref>
```

`LOCKSTEP_CANDIDATE` defaults to `$(CURDIR)/poetry.lock`, `LOCKSTEP_EXPECTED_VERSION`
defaults to `$(VERSION)`, and `LOCKSTEP_EVIDENCE` defaults to the path above.
Make translates missing required variables to exit `2`; the checker retains
the direct `0/1/2` contract. Quoted root and candidate arguments support
worktrees whose paths contain spaces. The lock-diff proof covers lock drift
only and does not authorize or perform publication, remote split-branch, or
module publishing operations.

## Purpose-based inventory

This section records the purpose-keyed inventory for the two follow-up retirements that used to
discover their targets from ticket-numbered file names. It is the durable reference once those
markers are gone.

### Version-lockstep and publication-evidence family (retirement inventory)

The former ticket-numbered scope/publication tooling is now purpose-named. A retirement pass must
find it through these names, not through a ticket prefix:

- Fact document: [version_lockstep_scope.json](./version_lockstep_scope.json) — path allowlist,
  mode/profile contract, help facts and consumer inventory.
- Scope/lock-diff facade: [check_version_lockstep_scope.py](./check_version_lockstep_scope.py) —
  `worktree`, `emit`, `lock` and `lock-diff` modes.
- Private siblings: `_version_lockstep_scope_contract.py` (fact-document and contract validation),
  `_version_lockstep_lock_parse.py` (version/lock parsing and inventory reads),
  `_version_lockstep_lock_diff.py` (lock normalisation, diffing and atomic evidence writing).
- Publication evidence: [verify_publication_evidence.py](./verify_publication_evidence.py) —
  `capture`, `verify`, `authorize`, `rollback`.
- Controls: `test_check_version_lockstep_scope.py`,
  `test_check_version_lockstep_scope_split_parity.py`, `test_verify_publication_evidence.py`, and
  the stem-agnostic inventory control `tests_module_conventions/test_stem_agnostic.py` (imports
  `_version_lockstep_lock_parse`).
- Make surface: `lockstep-check`, `lockstep-emit`, `lockstep-lock`, `lockstep-lock-diff`;
  `publication-capture`, `publication-verify`, `publication-authorize`, `publication-rollback`;
  `module-apply-probe`, `module-origin-check`, `module-container-check`; variables
  `LOCKSTEP_BASELINE_REF`, `LOCKSTEP_CANDIDATE`, `LOCKSTEP_EXPECTED_VERSION`, `LOCKSTEP_EVIDENCE`.
- Shared helpers that remain with other owners: `verify_public_module_apply.py`, its test,
  `version_tool.sh`, and the generated `VERSION`/manifest snapshots.

### Split-control inventory (retirement inventory)

The split controls are listed by diagnostic family and owning rule. A retirement review keeps a
file only when it still pins a live parity contract; otherwise it deletes the control once the
rule's own behavior tests assert every diagnostic it pins, and records a one-line reason for each
kept file.

- Module-convention splits: `tests_module_conventions/test_identity_parity.py` (identity rules,
  including rule 29), `test_docs_parity.py` (docs rules), `test_settings_parity.py` (setting rules),
  `test_routes_parity.py` (route and URL rules), `test_models_parity.py` (model rules),
  `test_package_parity.py` (package and tooling rules), `test_dependencies_parity.py` (dependency
  and layer rules), `test_analytics_parity.py` (analytics rules), `test_redaction_parity.py`
  (redaction rules), `test_webhooks_parity.py` (webhook rules), `test_core_parity.py` (core corpus
  and shared AST rules), `test_rule_44_parity.py` (role-check rule), `test_misc_parity.py`
  (remaining small rules).
- Top-level gate-script splits: `test_check_version_lockstep_scope_split_parity.py` (scope guard),
  `test_check_project_contract_vintage_split_parity.py` (project-contract vintage),
  `test_check_module_core_compatibility_split_parity.py` (module/core compatibility),
  `test_check_module_core_imports_parity.py` (module/core import linter),
  `test_check_website_migration_smoke_split_parity.py` (website-migration smoke),
  `test_check_workflow_security_parity.py` (workflow security), `test_security_gates_split_parity.py`
  (security scanners), `test_check_csrf_exempt_gate_parity.py` (CSRF-exempt AST),
  `test_check_coverage_policy_parity.py` (coverage policy), `test_publish_module_split_parity.py`
  (module publish/seal), `test_frontend_lint_publish_parity.py` (frontend lint/publish parity),
  `test_gate_registry_split_parity.py` (gate-registry split), `test_gate_parity.py` (generated gate
  wiring; production check, not a split control; `check_gate_parity.py` is its production checker).

## Notes for maintainers

- Script header comments are the source of truth for usage flags, prerequisites, and operational caveats.
- Prefer the root [Makefile](../Makefile) for routine maintainer workflows; direct script execution is the lower-level fallback.
- When a script shells into Poetry or package-local commands, the repository root remains the expected starting context unless the script documents a different entrypoint.
- For repo-wide process and policy, defer to [../README.md](../README.md), [../START_HERE.md](../START_HERE.md), and [../docs/contrib/contributing.md](../docs/contrib/contributing.md).
