# SA581 slice-4 coverage evidence

Durable record for the final top-level gate-script split-control retirement. This record and the
slice-3 record are the durable evidence trail for SA581's top-level gate-script slices.

## Baseline (before the retirement, at `bfc548ff5`)

The baseline capture is comparison data only: the baseline suite was red on the retired publish
split control's program-name assertion under `python -m pytest` (20 cases), and the capture is
exported after that expected nonzero exit.

The exact baseline pytest selection (8 files):

```text
scripts/test_check_project_contract_vintage.py
scripts/test_check_project_contract_vintage_split_parity.py
scripts/test_ci_coverage_policy.py
scripts/test_check_coverage_policy_parity.py
scripts/test_publish_module.py
scripts/test_publish_module_split_parity.py
scripts/test_gate_parity.py
scripts/test_gate_registry_split_parity.py
```

Outcome: 719 passed, 20 failed. The 20 failures are the retired publish split control's CLI matrix
under `python -m pytest`, where the parser reported its interpreter program name; the moved control
runs the real script in a subprocess and pins the literal `publish_module.py: error:` line. The
capture remains comparison data for the coverage figures below.

## Earlier slices (rescued from the closed ticket body)

The first two top-level gate-script slices retired the module-convention controls.

- First slice: retired analytics, core, dependencies, docs, misc and redaction; their exact-diagnostic
  corpora now live in the owning `tests_module_conventions/test_<family>.py` behavior tests. Baseline
  and result each ran
  `poetry run coverage run --branch --data-file=/tmp/sa581-<state>.coverage --source=scripts.module_conventions,scripts.check_module_conventions -m pytest scripts/tests_module_conventions -p no:cacheprovider -o addopts= -q`
  then `poetry run coverage json --data-file=/tmp/sa581-<state>.coverage -o /tmp/sa581-<state>.json`.
  Baseline: 5,193/5,756 branches and 9,112/9,640 statements; per-retired-control covered-branch
  baselines: `_analytics_events.py` 34/34, `_analytics_session_keys.py` 15/16, `_core_corpus.py`
  65/72, `_dependencies_manifests.py` 31/36, `_docs_readme.py` 70/70, `_redaction_handlers.py`
  71/76; the misc control added no covered branch over its owning suite.
- Second slice: retired identity, models, package, routes, rule 44, settings and webhooks; the
  before/after comparison is identical at 5,193/5,756 branches and 9,112/9,640 statements.
  Per-family covered-branch baselines (baseline = result): identity 602/652, settings 565/626,
  routes 877/978, models 369/408, package 829/916, rule 44 261/270, webhooks 297/370.

## Result (the four owning tests)

The exact result pytest selection (4 files):

```text
scripts/test_check_project_contract_vintage.py
scripts/test_ci_coverage_policy.py
scripts/test_publish_module.py
scripts/test_gate_parity.py
```

Outcome: 739 passed.

## Commands

Run each capture with `--source=scripts`, then export with the product threshold disabled so the
comparison data is written regardless of the suite outcome:

```bash
poetry run coverage run --branch --data-file=/tmp/sa581-slice4-base.coverage --source=scripts \
  -m pytest <the 8 baseline files> -p no:cacheprovider -o addopts= -q
poetry run coverage json --fail-under=0 \
  --data-file=/tmp/sa581-slice4-base.coverage -o /tmp/sa581-slice4-base.json

poetry run coverage run --branch --data-file=/tmp/sa581-slice4-after.coverage \
  --source=scripts -m pytest <the 4 result files> -p no:cacheprovider -o addopts= -q
poetry run coverage json --fail-under=0 \
  --data-file=/tmp/sa581-slice4-after.coverage -o /tmp/sa581-slice4-after.json
```

## Compared checker files (33)

- Project-contract vintage: `scripts/check_project_contract_vintage.py`,
  `scripts/_vintage_adoption.py`, `scripts/_vintage_classes.py`, `scripts/_vintage_emission.py`,
  `scripts/_vintage_exceptions.py`, `scripts/_vintage_git.py`, `scripts/_vintage_identity.py`,
  `scripts/_vintage_manifest.py`, `scripts/_vintage_merge.py`,
  `scripts/_vintage_module_runtime.py`, `scripts/_vintage_staged.py`.
- Coverage policy: `scripts/check_coverage_policy.py`.
- Module publish/seal: `scripts/publish_module.py`, `scripts/_publish_module_cli.py`,
  `scripts/_publish_module_core.py`, `scripts/_publish_module_git.py`,
  `scripts/_publish_module_publish.py`, `scripts/_publish_module_seal.py`,
  `scripts/_publish_module_status.py`.
- Gate registry: `scripts/check_gate_parity.py`, `scripts/sync_ci_gate_jobs.py`,
  `scripts/_gate_registry_metadata.py`, `scripts/_gate_registry_packages.py`,
  `scripts/_gate_registry_schema.py`, `scripts/_sync_ci_gate_catalog.py`,
  `scripts/_sync_ci_gate_core.py`, `scripts/_sync_ci_gate_docs.py`,
  `scripts/_sync_ci_gate_e2e.py`, `scripts/_sync_ci_gate_help.py`,
  `scripts/_sync_ci_gate_make.py`, `scripts/_sync_ci_gate_postgres.py`,
  `scripts/_sync_ci_gate_publish.py`, `scripts/_sync_ci_gate_regions.py`.

## Per-gate covered-branch baselines (baseline = result)

| Gate | Covered branches | Covered lines |
|---|---|---|
| Project-contract vintage | 16/602 | 446/1557 |
| Coverage policy | 63/66 | 149/164 |
| Module publish/seal | 203/312 | 687/924 |
| Gate registry | 644/808 | 1641/1863 |

Every compared file keeps its exact baseline branch and line counts. The retained live controls are
`test_frontend_lint_publish_parity.py` (publish-vs-branch-CI proof) and `test_gate_parity.py`
(generated gate wiring, with `check_gate_parity.py` as its production checker).
