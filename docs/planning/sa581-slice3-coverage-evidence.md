# SA581 slice-3 coverage evidence

Durable record for the third top-level gate-script split-control slice. SA581 closed after the
fourth slice, so this record and the slice-4 record are the durable evidence trail.

## Baseline (before the retirement, at `2edd0665c`)

The baseline capture is comparison data only: the baseline suite was red on the deferred
publish/seal control and one security-scanner help assertion under `python -m pytest`, and the
capture is exported after that expected nonzero exit.

The exact baseline pytest selection (20 files):

```text
scripts/test_check_project_contract_vintage.py
scripts/test_check_project_contract_vintage_exceptions.py
scripts/test_check_project_contract_vintage_split_parity.py
scripts/test_check_module_core_compatibility_split_parity.py
quickscale_core/tests/scripts/test_check_module_core_compatibility.py
quickscale_core/tests/scripts/test_check_module_core_imports.py
scripts/test_check_module_core_imports_parity.py
scripts/test_check_website_migration_smoke_split_parity.py
scripts/test_check_workflow_security.py
scripts/test_check_workflow_security_parity.py
scripts/test_security_gates.py
scripts/test_security_gates_split_parity.py
scripts/test_check_csrf_exempt_gate.py
scripts/test_check_csrf_exempt_gate_parity.py
scripts/test_ci_coverage_policy.py
scripts/test_check_coverage_policy_parity.py
scripts/test_publish_module.py
scripts/test_publish_module_split_parity.py
scripts/test_gate_parity.py
scripts/test_gate_registry_split_parity.py
```

The four top-level parity files listed in this historical selection were retired in slice 4;
their diagnostics now live in the owning behavior tests. The list records the slice-3 baseline.

Outcome: 1,184 selected, 1,163 passed, 21 failed (20 publish-module parity cases failing on the
`publish_module.py` program-name assertion under `python -m pytest`, plus one security-scanner
help-output assertion).

## Result (the six owning tests below)

The exact result pytest selection (6 files):

```text
quickscale_core/tests/scripts/test_check_module_core_compatibility.py
quickscale_core/tests/scripts/test_check_module_core_imports.py
scripts/test_check_website_migration_smoke.py
scripts/test_check_workflow_security.py
scripts/test_security_gates.py
scripts/test_check_csrf_exempt_gate.py
```

Outcome: 394 passed.

## Commands

Run each capture with `--source=scripts`, then export with the product threshold disabled so the
comparison data is written regardless of the suite outcome:

```bash
poetry run coverage run --branch --data-file=/tmp/sa581-top-base.coverage --source=scripts \
  -m pytest <the 20 baseline files> -p no:cacheprovider -o addopts= -q
poetry run coverage json --fail-under=0 \
  --data-file=/tmp/sa581-top-base.coverage -o /tmp/sa581-top-base.json

poetry run coverage run --branch --data-file=/tmp/sa581-top-after-slice1.coverage \
  --source=scripts -m pytest <the 6 result files> -p no:cacheprovider -o addopts= -q
poetry run coverage json --fail-under=0 \
  --data-file=/tmp/sa581-top-after-slice1.coverage -o /tmp/sa581-top-after-slice1.json
```

## Compared checker files (16)

- Module/core compatibility: `scripts/check_module_core_compatibility.py`,
  `scripts/_module_core_compat_ast.py`, `scripts/_module_core_compat_probe.py`,
  `scripts/_module_core_compat_versions.py`.
- Module/core imports: `scripts/check_module_core_imports.py`.
- Website-migration smoke: `scripts/check_website_migration_smoke.py`,
  `scripts/_website_migration_smoke_cases.py`, `scripts/_website_migration_smoke_support.py`.
- Workflow security: `scripts/check_workflow_security.py`.
- Security scanners: `scripts/check_security_gates.py`,
  `scripts/_security_gates_adjudication.py`, `scripts/_security_gates_bandit.py`,
  `scripts/_security_gates_probes.py`, `scripts/_security_gates_support.py`,
  `scripts/_security_gates_trivy.py`.
- CSRF-exempt AST: `scripts/check_csrf_exempt_gate.py`.

## Per-gate covered-branch baselines (baseline = result unless noted)

| Gate | Covered branches |
|---|---|
| Module/core compatibility | 171/342 |
| Module/core imports | 63/72 |
| Website-migration smoke | 2/40 → 3/40 |
| Workflow security | 52/64 |
| Security scanners | 124/222 |
| CSRF-exempt AST | 163/184 |
