# Railway Service Settings

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [service settings](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

## Python Infrastructure as Code

Railway deprecated `railway.json`/`railway.toml` (Config as Code). New services refuse a Config
File, and existing services stop reading one on 2027-01-01. Until that cutoff a leftover root file
on an existing service can still override the stored settings, so the cutover deletes it.
QuickScale generates `.railway/railway.py` instead: a user-owned [Railway Python IaC](https://docs.railway.com/infrastructure-as-code)
file (beta) declaring the app service's settings. The project contract
(`project_contract.yml`) remains the one source of the values; the generator renders them into
the IaC file and no hand-copied literal exists in the maintainer repository.

The generated file declares the one app service under a named partial — the project slug,
shortened with a hash suffix when it would pass Railway's 64-character partial limit — with
`variables={"managed": False}`. It also removes the project root from `sys.path` and evicts
any already-cached `railway_sdk` module before importing the SDK, so a generated package
with that name cannot shadow the installed SDK when Railway evaluates the file from the
root. The partial owns only the declared
service, and unmanaged variables mean IaC never reads, writes or deletes a variable:
`quickscale deploy railway` continues to write the service variables imperatively. Railway
detects the root `Dockerfile`; the file sets no `builder` or `dockerfilePath`.

## What `quickscale deploy railway` Applies

The command proves the linked project, environment and app service once, then:

1. Runs `railway config plan --json` from the project root and prints the structured plan.
2. Refuses the deploy before any apply when the structured plan is destructive (a
   `destructive` severity or a delete operation kind for a variable, volume or service the
   file does not declare), and when an update touches anything outside the project
   contract's service settings — for example clearing the service `source` connection the
   generated file omits, which the live readback below cannot detect because it compares
   only the contract's settings. Railway's IaC apply deletes resources its file omits, so
   output that is not a well-formed structured response also refuses.
3. Runs `railway config apply --yes`, then reads the live service settings back on the
   same proved project, environment and service IDs and refuses the upload unless they
   match the contract's typed `railway` values, including an HTTP healthcheck type and
   no stored Config File path. It only then uploads with the verified IDs. The printed
   plan and apply output are apply evidence only; the live readback is the settings
   proof.

Both config commands select the admitted Python file explicitly (`--file .railway/railway.py`
and the proved `--environment`), and the step first proves the service name the file declares
is the proved app service. The supported shape is the generated one: exactly one app service
declared with a literal name, identical in every environment the deploy evaluates. The check
reads only the first literal `service(...)` call and does not validate the evaluated graph, so
authoring that chooses among services from the Railway context is outside the supported shape
and its evaluated result is not proved by the deploy. The step runs after the deploy's variable writes and bootability
refusal: an IaC apply that changes deploy settings can itself trigger a deployment of the
committed source, so every prerequisite of that deployment is configured before the apply.

The [Generated Production Deployment Contract](../technical/generated_project_structure.md#generated-production-deployment-contract)
owns the current values; this guide describes the CLI operation, not a second source.

The Railway CLI evaluates `.railway/railway.py` with the `python3` on `PATH` in the environment
that runs `quickscale deploy railway`, and the file imports `railway_sdk`. Install it there
before the first deploy:

```bash
pip install railway-sdk
```

A missing SDK fails the plan with the CLI's own install instruction; install the SDK and re-run
the deploy.

## Existing Services: Cutover

1. Delete the project's root `railway.json` and `railway.toml`.
2. Adopt `.railway/railway.py` declaring the contract's settings (a fresh generation emits the
   file; an existing project copies the shape from the contract values above, with its own
   project slug as the service name and the bounded `PARTIAL` rule above — the slug itself
   within Railway's 64-character partial limit, otherwise its first 55 characters plus a
   hash suffix; the service name itself stays the full slug).
3. Before deploying — whether or not a Config File path is set — link the intended
   environment (`railway environment <name>`), install `railway-sdk` in the deploy
   environment, and prove the active target: the `isLinked: true` entry of
   `railway environment list --json` is the intended environment (project status alone does
   not prove which environment is linked), `.railway/railway.py` exists, and no
   `.railway/railway.ts` sits beside it (the CLI discovers TypeScript first). Record the
   project ID (`railway status --json`), that linked environment's ID, and the app service
   ID. Only the clear is conditional: when the service still carries a stored Config File
   path, record that path from the service settings. Before confirming the clear,
   independently establish which environments inherit this environment's settings (from
   each environment's fork/inheritance source in Railway; the cutover prompt prints only
   the selected environment and a generic inheritance warning and does not name the
   inheritors), and record authorization for the selected environment covering this
   clear in the migration/handoff record: if any other environment inherits it, stop,
   record every affected environment and the explicit authorization covering the
   selected environment and each affected environment in the migration/handoff record
   before confirming, because the clear also clears the inherited path there. If the
   inheritance relationships cannot be proved or that recorded authorization for the
   selected environment or any affected inheriting environment is missing from the
   migration/handoff record, stop — do not confirm.
   Then clear it with
   `railway config migrate cutover --service <app-service-name>`, and retain the
   `.railway/.cac-migration.json` snapshot it writes — archived outside that fixed path
   as `<environment-id>-<app-service-id>.cac-migration.json` before cutting over another
   environment; that suffix beside `.railway/railway.py` never counts as a link marker
   (to undo,
   copy the archived snapshot back to `.railway/.cac-migration.json` first). Deleting the
   root files does not clear the stored path, and `railway config plan` refuses a service
   whose path is set. If the service carries a GitHub (or image) source, detach that source
   in the Railway dashboard before the first deploy and record the detachment in the
   migration/handoff record: the generated file deliberately omits `source`, the deploy
   refuses a plan that would clear it, and auto-deploy stays disabled until the deploy
   uploads the source itself, so the connection is vestigial once auto-deploy is off.
4. Record the `railway-python-service-settings` adoption with `quickscale update`,
   `quickscale apply`, or the deploy's adoption confirmation. A plain
   `quickscale deploy railway` refuses the unrecorded step before any Railway work.
   With `.railway/railway.py` present, `quickscale apply` does not submit a Railway
   upload, even on a checkout retaining a legacy link entry; the guarded deploy in
   step 5 is the upload path.
5. From a clean tree, run `railway config plan --file .railway/railway.py --environment
   <environment-id>` and read the whole plan, then run `quickscale deploy railway`. Record
   the printed plan and apply output in the migration/handoff record as apply evidence
   only.
6. Record the verified settings in the migration/handoff record. The deploy proves them
   by reading the live service settings back on the same recorded project, environment
   and service IDs and matching them against the contract. Plan and apply output does
   not prove the settings are live. A mismatch or unreadable live settings is not
   verified and nothing was uploaded: confirm in the Railway dashboard that any staged
   patch has applied (or is discarded), then re-run the exact command the refusal
   printed — retaining any adoption flag that invocation carried
   (`--acknowledge-contract-vintage` or `--confirm-contract-adoption`) — which
   re-plans, re-applies and verifies the readback before uploading.

A legacy root file refuses before any settings write or upload.

## Manual Deployments

`railway up` alone does not apply the IaC settings. Before any manual remote write —
whether or not a Config File clear is needed — the operator completes the target proof in
Existing Services step 3 above (link the intended environment, prove the `isLinked: true`
entry, and record the project, environment and service IDs and the service name declared
in `.railway/railway.py`) and stops if that declared name differs, exactly and
case-sensitively, from the proved app service. The operator also proves the write scope
the automated route refuses on before any manual apply: the proved environment is a
fork, or the project has no other non-fork environment, ephemeral ones included — stop
where the automated route would refuse, and stop when that inventory cannot be proved,
because a settings write on a non-fork environment can span another non-fork
environment and a readback of the proved environment alone cannot detect that change. Before any IaC apply, the operator
links the database on the proved target —
`printf '%s' '${{<postgres-service>.DATABASE_URL}}' | railway variable set DATABASE_URL --stdin --project <project-id>
--environment <environment-id> --service <app-service-id> --skip-deploys`,
replacing `<postgres-service>` with the exact name shown by
`railway service list` on the proved target, then verifies on the proved
target in the Railway dashboard (app service -> Variables) that
`DATABASE_URL`'s stored value is exactly
`${{<postgres-service>.DATABASE_URL}}` before any IaC apply — listings that
print resolved values display secret values and never serve as this
verification — because `./predeploy.sh` refuses without its privileged
`DATABASE_URL`. The operator then deletes any root
`railway.json`/`railway.toml`. On an existing service that still carries a stored
Config File path, the operator records the stored path from the service settings and
clears it with `railway config migrate cutover --service <app-service-name>`
— the exact declared service name, not its ID, because the cutover flag matches by name in
the linked environment — only after step 3 proves the inheritance scope and the
migration/handoff record contains recorded authorization for the selected environment
and every affected inheriting environment (stop if any is missing), retaining the
`<environment-id>-<app-service-id>.cac-migration.json` archive (`railway config plan`
refuses while a path is set), and stops if the clear fails. Before any IaC plan or apply, the operator completes the
runtime-role setup and the `QS_RUNTIME_DB_URL` write from the deploy guide's manual
sequence in the same shell: a missing or non-URL-safe `QS_RUNTIME_DB_PASSWORD` stops
the sequence before the IaC commands run, and the IaC apply never substitutes for a
missing runtime credential or URL. The operator then runs, from
the project root (with `railway-sdk` installed in that environment),
`railway config plan --file .railway/railway.py --environment <environment-id>`, reads the
whole plan and stops on a failed or destructive plan, on a plan targeting any service
other than the proved app service, or on any planned change outside the project contract's
service settings — including a `source` change or clear, group, tracing, CDN, networking,
volume or variable changes — before applying anything, because the live readback below
compares only the contract's settings and cannot detect those changes. Manage an
out-of-contract setting deliberately in Railway instead. Before that apply, the operator
confirms the bootability checks the automated deploy performs — every enabled module's
vendor credential is present on the app service ([Module Vendor
Credentials](railway.md#module-vendor-credentials)) and the media backend is allowed
([Media Storage on Railway](railway-operations.md#media-storage-on-railway)) — and stops
when either check fails. The operator then runs
`railway config apply --yes --file .railway/railway.py --environment <environment-id>`, and
then — before every manual upload — reads the live
service settings back on the same verified project, environment and service target and
compares them against the contract's typed `railway` values (start command, pre-deploy
command, readiness path and timeout, HTTP healthcheck type, restart policy, and no
stored Config File path). A mismatch or unreadable live settings stops the upload.
Plan and apply output alone does not prove the settings are live. The upload then uses
the same verified targets: `railway up --detach --project <project-id> --environment
<environment-id> --service <app-service-id>`. The explicit selectors are required: the CLI otherwise prefers
a `.railway/railway.ts` beside the Python file, the linked environment over the proved one
for config, and the linked service/environment for upload. A settings change can itself
trigger a deployment, so the manual sequence runs only after the variable writes and the
credential/media checks the automated deploy performs. The generated `predeploy.sh`,
`start.sh` and `Dockerfile` keep their roles.

## Why

- Railway's Config File is deprecated and stops being read on 2027-01-01.
- The IaC file is the one that fixed the Phase 4b null-settings failure on a new service: the
  settings land on the service instance before the first upload, not at deploy time.
- The contract remains the single source, so the values do not drift between a file and the
  service.
- The automated write requires a fork or a project with no other non-fork
  environment, ephemeral ones included; the deploy refuses a non-fork project that has
  another non-fork environment, and refuses where that inventory cannot be proved (the
  linked environment is absent from the project status, or the status names an
  environment the environment list does not describe). A project-scoped `RAILWAY_TOKEN` that selects a different project or environment is
  outside the supported session-login flow.
- The deploy holds the QuickScale project-operation lock and is the sole operator for the run; a
  concurrent Railway relink is out of scope, and a link that disagrees between the opening reads is
  refused.

## References

- [Railway Infrastructure as Code](https://docs.railway.com/infrastructure-as-code)
- [Railway IaC reference](https://docs.railway.com/infrastructure-as-code/reference)
- [Railway Config as Code (deprecated)](https://docs.railway.com/reference/config-as-code)
