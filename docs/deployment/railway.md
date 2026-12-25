# Railway Deployment Guide

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [service settings](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

## Overview

Railway.app is a modern platform-as-a-service (PaaS) that simplifies deploying Django applications with PostgreSQL databases. QuickScale-generated projects work with Railway's infrastructure.

**Important**: QuickScale's RLS boot guard requires a dedicated PostgreSQL runtime role with
``NOSUPERUSER``/``NOBYPASSRLS`` for production serving. ``quickscale deploy railway`` provisions it:
it sets the role's credentials as Railway variables, ``predeploy.sh`` creates the role and applies
migrations before the new deployment starts, and the generated ``start.sh`` strips the superuser
connection before serving under the restricted URL (see
[Runtime Role Setup](#runtime-role-setup)).

## Prerequisites

- Railway account ([railway.app](https://railway.app))
- Node.js/npm installed (for Railway CLI)
  - **Note**: QuickScale will automatically install/upgrade Railway CLI if needed
  - Railway CLI 5.78.0+ is required for the `railway config plan`/`apply` IaC commands the deploy uses
- Railway Python SDK installed in the environment that runs `quickscale deploy railway`
  (`pip install railway-sdk`): the CLI evaluates the generated `.railway/railway.py` with that
  environment's `python3`, so a missing SDK fails the deploy's config plan after setup writes
  variables. Install it before the first deploy (see
  [service settings](railway-config-as-code.md#what-quickscale-deploy-railway-applies))
- Poetry installed and able to inspect the project (`poetry check --lock`): the deploy preflight
  checks the admitted `pyproject.toml`/`poetry.lock` pair and stops before Railway setup when the
  check cannot complete (missing Poetry, timeout or an interrupted check). Repair the Poetry
  environment and re-run `quickscale deploy railway`; an unverified lock check is never treated as
  success.
- QuickScale project generated via `quickscale plan` + `quickscale apply`
- Git repository for your project (recommended)
- For **manual** deployments only: a PostgreSQL runtime role with ``NOSUPERUSER``/``NOBYPASSRLS``
  and ``QS_RUNTIME_DB_URL`` pointing to it (the CLI deploy provisions both)

**Automated Setup**: The `quickscale deploy railway` command automatically handles
Railway project setup, including the restricted runtime database role. Before that it:
- ✅ Checks if npm is installed (warns if missing)
- ✅ Installs Railway CLI if not present
- ✅ Upgrades Railway CLI when it is older than 5.78.0 and rechecks the version
- ✅ Handles authentication via browserless login if not authenticated
- ✅ Performs pre-flight checks (uncommitted changes, legacy Railway Config File, Dockerfile, dependencies)
- ✅ Verifies the lock on the admitted `pyproject.toml`/`poetry.lock` pair and stops if Poetry
  cannot complete the check

**Note**: Railway CLI 5.78.0+ is required for multi-service project support and the `railway config` IaC commands. QuickScale handles the upgrade, refuses an unverifiable or older CLI before remote setup, and never continues with an unsupported version.

## Test locally before deploying

`make prod-local` runs the production image steps a Railway deploy runs, without a Railway
project: it builds the `Dockerfile` with `INSTALL_DEV=false`, creates a disposable
`<package>_prodlocal` database on the Compose `db` service, runs `./predeploy.sh` and
`./start.sh` from that image on the Compose network, and fails unless `/ready/` answers HTTP 200
within its bounded wait. The development database is never touched.

Create `.env.prod.local` beside `.env` before the first run; the existing `.env.*.local` rule
keeps it out of Git. It layers over `.env`, which already carries the module credential blocks,
and sets:

- `ALLOWED_HOSTS=localhost,127.0.0.1`
- `QS_RUNTIME_DB_PASSWORD` — a local-only password so `./predeploy.sh` provisions the
  rehearsal-only `<runtime role>_prodlocal` role; the development runtime role is not touched
- `QS_ALLOW_LOCAL_MEDIA=1`, or the S3-compatible storage settings when the project configures
  object storage

The served rehearsal holds only the rehearsal role's URL; the pre-deploy step uses the
disposable database's superuser URL. The target refuses the development database name and the
development runtime role before any drop, creates or updates its rehearsal-only role, and generates
an ephemeral `SECRET_KEY` for the run; it never reads or changes a deployment secret. It marks its
database and role with a fixed comment and refuses an existing target without that marker instead
of dropping or altering it; drop a leftover unmarked `<package>_prodlocal` database or
`<runtime role>_prodlocal` role once before the first run. A missing enabled-module credential, container-local media
without the allowance, or an unusable runtime role fails the serving preflight with one report
naming every gap, exactly as a Railway pre-deploy does.

Loop until the rehearsal passes:

```bash
make prod-local      # fix any refusal, then repeat
make prod-local
quickscale deploy railway
# Verify this submission is the latest deployment in the dashboard history for the proved target, then:
railway logs --latest --project <project-id> --environment <environment-id> --service <app-service-id>
```

The target lives in the generated `Makefile`, which is user-owned: an existing project adds it by
hand through the project contract's `makefile-prod-local-rehearsal` step. The target never pushes,
deploys or changes a Railway service.

## Rehearse Railway IaC Adoption Offline

An existing project adopts `.railway/railway.py` by rehearsal before its first
deploy: prepare the patch on a project branch, run the offline preflight and record
plan parity against the contract and the last verified live readback in the project's
migration/handoff record, and keep the rollback route beside the record. The
rehearsal makes no Railway call and records no adoption step. Before the earliest
remote mutation — auto-deploy disable, source detachment, Config File clear, or
variable write, whichever the path runs first — the operator captures the
same-target recovery record (per-variable digests, never values, mounts, and
source/path states) and stops on any unexpected inventory entry. The first
deploy's plan, inheritance proof and same-target readback remain the live gates,
and rollback follows the furthest remote effect, including pre-apply variable
writes and source detachment: reverting the IaC file alone never reverts settings
or writes an apply — or an interrupted deploy before it — already changed live.
The procedure, parity table and
rollback split are in
[service settings](railway-config-as-code.md#offline-rehearsal-for-an-existing-service).

## Quick Start (CLI Automated)

**Recommended**: Use the QuickScale CLI command for the initial Railway setup:

```bash
# 1. Generate QuickScale project
quickscale plan myapp
quickscale apply
cd myapp

# 2. Install the Railway Python SDK the deploy's config plan evaluates with
pip install railway-sdk

# 3. Deploy with one command (handles Railway project setup, PostgreSQL,
#    env configuration, and deployment)
quickscale deploy railway
```

The CLI command handles Railway project creation, PostgreSQL provisioning, env configuration,
the restricted runtime database role, and the initial deploy.

### What Gets Automated

The `quickscale deploy railway` command automatically:

**Pre-flight Checks:**
- ✅ Checks for uncommitted Git changes (warns but allows continuation)
- ✅ Refuses a root railway.json or railway.toml: new services refuse a Config File, and a legacy file on an existing service still overrides the stored settings until Railway stops reading it on 2027-01-01 (see [service settings](railway-config-as-code.md#existing-services-cutover))
- ✅ Verifies Dockerfile exists
- ✅ Checks for required Railway dependencies (gunicorn, psycopg2-binary, dj-database-url, whitenoise)
- ✅ Refuses a service whose live Railway variable map still carries any retired `QUICKSCALE_*` or `RUNTIME_*` name, naming each replacement before the deploy writes variables or deploys

**Railway CLI Management:**
- ✅ Checks if npm is installed (warns with instructions if missing)
- ✅ Installs Railway CLI via npm if not present
- ✅ Upgrades Railway CLI when it is older than 5.78.0 and rechecks the version
- ✅ Authenticates via browserless login if not logged in (shows pairing code)

**Deployment Setup:**
- ✅ Initializes Railway project (if needed) - reuses a linked directory and creates a project only when none is linked
- ✅ Adds PostgreSQL 18 database service
- ✅ Creates application service
- ✅ Retries `DATABASE_URL` reference linking while PostgreSQL finishes provisioning
- ✅ Reuses the service's SECRET_KEY, generating one only on the first deploy
- ✅ Sets DEBUG=False for production
- ✅ Sets DJANGO_SETTINGS_MODULE
- ✅ **Auto-generates public domain when Railway returns one** (e.g., myapp-production-abc123.up.railway.app); when no domain is confirmed it reports the domain unconfirmed and leaves ALLOWED_HOSTS unchanged, with check-first guidance for the proved service
- ✅ **Auto-configures ALLOWED_HOSTS** with the detected domain when one is confirmed
- ✅ Applies the project contract's Railway service settings from `.railway/railway.py` through `railway config plan`/`apply`, refuses a plan that destroys an undeclared resource, reads the live settings back on the same verified project, environment and service IDs and refuses the upload unless they match the contract, and then deploys with those verified IDs
- ✅ Provides the confirmed deployment URL when one was obtained and next steps; an unconfirmed domain is reported with the check-first remedy for the proved service

- ✅ Provisions the restricted runtime database role: sets ``QS_RUNTIME_DB_ROLE``,
  ``QS_RUNTIME_DB_PASSWORD``, and ``QS_RUNTIME_DB_URL``; ``predeploy.sh`` creates the role and
  migrates before the new deployment starts, and ``start.sh`` strips the superuser and dedicated backup URLs before
  serving

**Contract-Applied Settings**: Railway deprecated Config as Code. `quickscale deploy railway`
applies the project contract's service settings (start command, pre-deploy command, readiness path
and timeout, restart policy), declared in `.railway/railway.py`, through `railway config
plan`/`apply` before the upload, refuses to deploy on a destructive plan, and reads the live service settings back on the same verified project, environment and service IDs, refusing the upload unless they match the contract. Printed plan/apply output alone does not prove the settings are live. Generated projects keep `./start.sh` and privileged pre-deploy work
in `./predeploy.sh`, which provisions the runtime role, runs migrations and the cache table before
the new deployment is promoted; static files are collected during the Docker build.

**Note**: Railway projects support multiple services (your app + PostgreSQL). The CLI automatically handles service creation and configuration.

### CLI Command Options

```bash
# Specify the app service name (auto-detected from the directory if omitted);
# this selects the service declared in .railway/railway.py, not the Railway
# project — link and verify the intended project and environment first (see
# Existing Services step 3 in [service settings](railway-config-as-code.md))
quickscale deploy railway --project-name myapp

# At or after the 0.90.0 floor, continue only after adopting the changes named by the refusal
quickscale deploy railway --acknowledge-contract-vintage

# Record the adopted contract so later commands no longer need a flag
quickscale deploy railway --confirm-contract-adoption

# View all options
quickscale deploy railway --help
```

**Note**: Migrations and static file collection are handled automatically: the Railway pre-deploy
command runs `./predeploy.sh`, and the Docker build collects static files. The `--skip-migrations`
and `--skip-collectstatic` flags have been removed in favor of the contract-applied settings.

For an existing generated project, deploy checks the recorded `project_contract` before any
Railway preflight or remote operation. A project recorded below the `0.90.0` direct-upgrade
floor stops with the intermediate-path instruction instead of a step list: reach the migrated
`0.90.0` baseline first (install the `0.90.0` release CLI — see the
[v0.90.0 release notes](../releases/release-v0.90.0.md) — and adopt its contract steps, through a
local mirror reset to that release's sealed module tags via a project-scoped git URL rewrite if
the canonical splits have advanced past it (see the
[user manual](../technical/user_manual.md)), or take the
[migration-procedure route](../technical/project_migration_procedure.md#2-choose-the-route)),
then deploy directly. No flag on this release — plain, `--acknowledge-contract-vintage`, or
`--confirm-contract-adoption` — bypasses the floor; confirmed adoption applies at or after
the floor. An absent `project_contract` whose stored `contract_version` has completed the floor
window's declared vintage uses that floor window for shared enforcement and witness admission
and writes no state when a retry records no new token, while read-only diagnostics such as
`quickscale status` keep the all-steps window. An absent `project_contract` without that
completion scalar keeps the all-steps window: it stops with each outstanding step named (with
its minimum and manual adoption steps; for the runtime-role contract those surfaces are
`predeploy.sh`, `start.sh`, `settings/production.py`, `settings/local.py`,
`settings/base.py`, `db/init.sql`, `.env.example`, `docker-compose.yml`, `Dockerfile`, and
`OPERATIONS.md`) when obligations remain, and otherwise proceeds; a project at or after
the floor with steps outstanding gets the specific gaps the CLI prints for the steps it
misses — follow those printed gaps rather than any fixed list. For an existing
local database, run the role/grant steps from `OPERATIONS.md`, setting the role password with
psql's `\password` to the password in the adopted local `QS_RUNTIME_DB_URL`, or reset the disposable Compose database volume before
starting services. After manually adopting every named surface, use
`--acknowledge-contract-vintage` for that invocation at or after the floor, or
`--confirm-contract-adoption` to proceed
while recording the steps that verify in `.quickscale/state.yml`. The confirming option verifies
every unadopted manual step's declared content/hash check and records only the passing steps; a
missing or unchanged target stays unrecorded and is named, and does not block the deploy. Deploy
rewrites no managed file or region, so those steps stay outstanding for the next apply or update.
Neither flag updates the user-owned files, and only the recording option advances the recorded
contract so later commands no longer need a flag.

## Manual Deployment (Alternative)

If you prefer manual control or need to customize the deployment process:

```bash
# 1. Generate QuickScale project
quickscale plan myapp
quickscale apply
cd myapp

# 2. Initialize Railway project
railway init

# 3. Add PostgreSQL database
railway add --database postgres

# 4. Create app service (Railway CLI v4+ required)
railway add --service myapp

# 5. Prove the intended target before configuring anything: link the intended
#    environment, prove the isLinked:true entry of
#    `railway environment list --json` is that environment, and record the
#    project, environment and app service IDs and the service name declared
#    in `.railway/railway.py` (see railway-config-as-code.md, Existing
#    Services step 3). Stop if the declared name differs from the proved
#    app service. Before step 6's variable writes, also capture step 3's
#    recovery record and inventory stop (settings fields, per-variable
#    digests never values, mounts, source/path states) on that proved target.
```

Load the runtime-role credential from its secured source before step 6, in the same shell
the later steps use. Run this first and enter a URL-safe value at the prompt — only
letters, digits, and `-`, `.`, `_`, `~` (a hex password qualifies); step 6 stops when
the loaded value is absent or contains any other character (the prompt does not echo):

```bash
IFS= read -rsp 'Runtime role password from its secured source: ' QS_RUNTIME_DB_PASSWORD
echo
: "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset; load it from its secured source and re-run before step 6}"
```

Create the runtime role on the proved PostgreSQL database before step 6 writes its URL
(the full block is Runtime Role Setup — Manual below): replace `primary-db` with the
exact PostgreSQL service name from `railway service list`, open psql on that database,
create the role with no password literal, set its password with `\password` entering the
same secured-source value loaded above, then run the grants:

```bash
case "$QS_RUNTIME_DB_PASSWORD" in
  *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and re-run the credential read and this step" >&2; exit 1 ;;
esac
railway connect primary-db --project <project-id> --environment <environment-id>
```
```sql
CREATE ROLE quickscale_runtime WITH LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
\password quickscale_runtime
GRANT CONNECT ON DATABASE railway TO quickscale_runtime;
GRANT USAGE ON SCHEMA public TO quickscale_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO quickscale_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO quickscale_runtime;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO quickscale_runtime;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO quickscale_runtime;
```

Step 6 runs in a guarded subshell: a missing credential stops the subshell before any
URL write, and the parent shell survives for the retry after loading the credential.
Steps 7 and 8 follow separately, in order, after the writes:

```bash
(
set -eu
# 6. Configure environment variables with no-deploy writes pinned to those
#    proved IDs, one write per variable. --skip-deploys keeps each write
#    from starting a deployment of its own; the single deploy below picks
#    up every value. Every value travels through --stdin, never a process
#    argument. Replace `primary-db` below with the exact PostgreSQL
#    service name shown by `railway service list` on the proved target.
#    The credential guard below stops this subshell when the loaded
#    credential is absent, before the URL write here:
: "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset in this shell; load it from its secured source and re-run this step before writing QS_RUNTIME_DB_URL or applying IaC}"
case "$QS_RUNTIME_DB_PASSWORD" in
  *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and re-run" >&2; exit 1 ;;
esac
SECRET_KEY=$(openssl rand -hex 32)
printf '%s' "$SECRET_KEY" | railway variable set SECRET_KEY --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
printf '%s' '${{primary-db.DATABASE_URL}}' | railway variable set DATABASE_URL --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
printf '%s' 'myapp.railway.app' | railway variable set ALLOWED_HOSTS --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
printf '%s' 'False' | railway variable set DEBUG --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
printf '%s' 'myapp.settings.production' | railway variable set DJANGO_SETTINGS_MODULE --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
printf '%s' "postgresql://quickscale_runtime:${QS_RUNTIME_DB_PASSWORD}"'@${{primary-db.PGHOST}}:${{primary-db.PGPORT}}/${{primary-db.PGDATABASE}}' | railway variable set QS_RUNTIME_DB_URL --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
#    After the writes, verify on the proved target in the Railway dashboard
#    (app service -> Variables) that DATABASE_URL's stored value is exactly
#    ${{primary-db.DATABASE_URL}} — that reference readback is the
#    verification, before applying any IaC settings. Resolved-value
#    listings print secret values and never serve as this verification.

)
```

7. Only after step 6 succeeded in this shell — the credential loaded, the role created,
and `QS_RUNTIME_DB_URL` written: if step 6 stopped, stop here too and do not verify the
reference or apply IaC until the credential is loaded and step 6 completes. Verify the
stored `DATABASE_URL` reference above. Then apply the service settings declared in
`.railway/railway.py` and read them back before any upload (see
[service settings](railway-config-as-code.md#manual-deployments)): prove the write
scope first — the proved environment is a fork, or the project has no other
non-fork environment, ephemeral ones included; stop where the automated route would
refuse, and stop when that inventory cannot be proved. Then delete any root
`railway.json`/`railway.toml` first and preview the plan in a guarded subshell (a
missing or non-URL-safe credential stops it before any Railway call):

```bash
(
set -eu
: "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset in this shell; load it from its secured source and complete step 6 before applying IaC}"
case "$QS_RUNTIME_DB_PASSWORD" in
  *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and complete step 6 before applying IaC" >&2; exit 1 ;;
esac
railway config plan --file .railway/railway.py --environment <environment-id>
)
```

Read the whole plan and stop on a failed, destructive or out-of-contract plan. Then,
immediately before applying, confirm the bootability checks on the proved target: every
enabled module's vendor credential is present on the app service (see
[Module Vendor Credentials](#module-vendor-credentials)) and the media backend is
allowed — production serving refuses container-local media unless
`QS_ALLOW_LOCAL_MEDIA=1` (see
[Media Storage on Railway](railway-operations.md#media-storage-on-railway) and
[Optional Configuration](#optional-configuration)). Stop when either check fails. Then
apply in a second guarded subshell with the same credential check:

```bash
(
set -eu
: "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset in this shell; load it from its secured source and complete step 6 before applying IaC}"
case "$QS_RUNTIME_DB_PASSWORD" in
  *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and complete step 6 before applying IaC" >&2; exit 1 ;;
esac
railway config apply --yes --file .railway/railway.py --environment <environment-id>
)
```

Then read the live service settings back on the same verified
project/environment/service target and compare them against the contract's typed
`railway` values — stop on any mismatch or unreadable settings. Plan/apply output alone
does not prove the settings are live.

8. Only after that verified readback, deploy to the app service with the same verified
target IDs:

```bash
railway up --detach --project <project-id> --environment <environment-id> --service <app-service-id>
```

If that upload times out or otherwise ends without Railway acknowledging the submission, the
outcome is unknown: Railway may have accepted it. Stop and check the service's deployment
history in the Railway dashboard; resubmit only when that history proves no deployment was
created by that submission — an empty or unchanged listing does not prove that. The CLI deploy
reports the same unknown outcome and exits 1 without retrying or printing a success summary,
even when the variable readback succeeds. It records the submission before dispatching it and
refuses a rerun while that record is unreconciled, so an interrupted attempt cannot resubmit
blindly.

If the pre-deploy command fails, Railway does not promote the new deployment; the previous version
stays live. The shared database may already be ahead, so migrations must remain backward-compatible
until the new deployment is accepted. Run the bootstrap manually only when you deploy outside Railway's pre-deploy path:

```bash
railway run --service myapp ./predeploy.sh
```

## Configuration

### Required Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `SECRET_KEY` | Django secret key (generate a secure random string) | `django-insecure-...` |
| `DATABASE_URL` | PostgreSQL connection reference linked from the PostgreSQL service (the CLI deploy links it; manual deployments set and verify it explicitly — Railway does not provide it automatically) | `postgresql://...` |
| `QS_RUNTIME_DB_URL` | PostgreSQL connection for the restricted runtime role (``NOSUPERUSER``/``NOBYPASSRLS``) — the production settings fail closed without this, using the superuser ``DATABASE_URL`` only for privileged one-shot commands. Set by the CLI deploy | `postgresql://quickscale_runtime:...@${{<selected-postgres-service>.PGHOST}}:...` |
| `QS_RUNTIME_DB_ROLE` / `QS_RUNTIME_DB_PASSWORD` | Credentials ``predeploy.sh`` uses to create or update the runtime role. Set by the CLI deploy; leave unset for a hand-managed role | `quickscale_runtime` / `<generated>` |
| `ALLOWED_HOSTS` | Comma-separated list of allowed hosts | `myapp.railway.app` |
| `DEBUG` | Debug mode (always False in production) | `False` |
| `DJANGO_SETTINGS_MODULE` | Django settings module | `myapp.settings.production` |

### Re-set Variables After the QS_ Env-Var Rename

This release retires every core, CLI and deploy `QUICKSCALE_*` and `RUNTIME_*` name. Values do not
change; only the variable names do. Re-set the names on every deployed environment before deploying
the renamed image. STOP before deleting any old name: Railway 5.78 `variable delete` accepts no
`--skip-deploys` and triggers a deployment of that service, so deletion is a separately gated
operator action — the migration procedure's Phase 5 gate — taken only when that triggered
deployment is safe, never as the preparatory step that clears the way for the renamed image. A generated project's settings load refuses a retired
name still present in the environment or the project configuration file `python-decouple` reads
(`settings.ini` preferred over `.env`) and names the replacement: the `QS_*` rewrite, the backups
URL family's current name, or the module manifest's declared name (`QUICKSCALE_MODE` becomes
`QS_ORGS_MODE`), so a deployment that keeps an old name fails closed at boot instead of silently
ignoring it. `quickscale deploy railway` applies the same refusal to the service's live variable map before it
writes variables or deploys, so a deployment cannot reach predeploy with a retired name still set.

| Environment | Old variable (retired) | New variable (set to the same value) |
|---|---|---|
| bap-web | `RUNTIME_DATABASE_URL` | `QS_RUNTIME_DB_URL` |
| bap-web | `RUNTIME_DB_ROLE` | `QS_RUNTIME_DB_ROLE` |
| bap-web | `RUNTIME_DB_PASSWORD` | `QS_RUNTIME_DB_PASSWORD` |
| experto-ai-web | `RUNTIME_DATABASE_URL` | `QS_RUNTIME_DB_URL` |
| experto-ai-web | `RUNTIME_DB_ROLE` | `QS_RUNTIME_DB_ROLE` |
| experto-ai-web | `RUNTIME_DB_PASSWORD` | `QS_RUNTIME_DB_PASSWORD` |
| both, when set | `QUICKSCALE_ALLOW_BYPASSRLS` | `QS_ALLOW_BYPASSRLS` |
| both, when set | `QUICKSCALE_ALLOW_LOCAL_MEDIA` | `QS_ALLOW_LOCAL_MEDIA` |
| both, when set | `QUICKSCALE_DEBUG` | `QS_DEBUG` |
| both, when set | `QUICKSCALE_ENVIRONMENT` | `QS_ENVIRONMENT` |
| both, when set | `QUICKSCALE_BACKUPS_ALLOW_RESTORE` | `QS_BACKUPS_ALLOW_RESTORE` |
| both, when set | `QUICKSCALE_BACKUPS_REMOTE_ACCESS_KEY_ID` / `QUICKSCALE_BACKUPS_REMOTE_SECRET_ACCESS_KEY` | `QS_BACKUPS_REMOTE_ACCESS_KEY_ID` / `QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY` |
| both, when set | `QUICKSCALE_BACKUP_DATABASE_URL` / `QS_BACKUP_DATABASE_URL` | `QS_BACKUPS_DB_URL` |

A dedicated backup connection (`QS_BACKUPS_DB_URL`) and its restore source
(`QS_BACKUPS_SOURCE_DB_URL`) belong on the separate operator maintenance job, never on the
serving app service: the generated `start.sh` strips both before Gunicorn starts, and the DR
resolver refuses a serving process anyway. Set them only in the one-off job that runs
`quickscale_backups_*` or the DR CLI.

Any other deployed environment follows the same mapping. `QUICKSCALE_PRIVILEGED_COMMAND` and
`QUICKSCALE_NON_DB_COMMAND` are one-shot inline prefixes in `predeploy.sh` and the Dockerfile, never
persistent Railway variables, so there is nothing to re-set for them; a persistent copy of either is
refused at startup like every other retired name. Module settings
(`QUICKSCALE_<MODULE>_*`) are re-set by their own 0.90.0 steps (`sa373-module-qs-settings-v2` in the
project contract). The backups names are part of this release: the retired
`QUICKSCALE_BACKUP_DATABASE_URL` and `QS_BACKUP_DATABASE_URL` are refused rather than read, so a
deployment left on either fails its backup instead of silently connecting with the superuser
`DATABASE_URL` credentials.

### Module Vendor Credentials

The CLI deploy's environment batch covers only the core variables above. A project whose selected
modules gate startup on a vendor credential fails its module startup checks until the credential is
present on the service. `quickscale deploy railway` refuses before the upload while an enabled
module's credential is empty, naming every missing variable and the command that sets it. A deploy
started by a git push reaches the generated `predeploy.sh`, whose serving preflight
(`python -m quickscale_core.runtime.preflight`, run after the runtime role step and before
migrations) lists every refusal in one report and fails the pre-deploy step, so the previous
deployment keeps serving. The same two checks refuse container-local media unless
`QS_ALLOW_LOCAL_MEDIA=1` is set. A module turned off with `enabled: false` reads no credential.

| Module | Variables |
|--------|-----------|
| `billing` | `STRIPE_PUBLISHABLE_KEY`, `STRIPE_SECRET_KEY`, `QS_BILLING_WEBHOOK_SECRET` |
| `notifications` | `RESEND_API_KEY`, `QS_NOTIFICATIONS_WEBHOOK_SECRET` |
| `analytics` | `POSTHOG_API_KEY` |

Set each value through stdin so it never appears in process arguments, on the
proved project/environment/service target (Existing Services step 3 in
[service settings](railway-config-as-code.md#existing-services-cutover)), for example:

```bash
printf '%s' "$STRIPE_SECRET_KEY" | railway variable set STRIPE_SECRET_KEY --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
```

`--skip-deploys` leaves the running deployment alone; the value is live for the next boot, so set
credentials before the first deploy, or redeploy after setting them. The names above are the module
defaults; a project that configured its own ``*_env_var`` names reads the configured names instead.

### Optional Configuration

- `RAILWAY_ENVIRONMENT` - Detected automatically by Railway
- `PORT` - Auto-assigned by Railway (default: 8000)
- `USE_X_FORWARDED_FOR` / `TRUSTED_PROXY_COUNT` - Client-IP forwarding trust for proxied
  deployments (production defaults: `True` / `1`). Set `USE_X_FORWARDED_FOR=False` only for a
  single-host deployment that terminates TLS itself; the generated production settings then also
  stop trusting `X-Forwarded-Proto`, so a direct plaintext client can neither suppress the HTTPS
  redirect nor make Django set secure cookies on a plaintext response. This is deliberate: the
  header used to be trusted unconditionally, which let a spoofed `X-Forwarded-Proto: https` mark a
  plaintext request secure.
- `QS_ALLOW_LOCAL_MEDIA` - Development and test only. Production serving refuses
  `FileSystemStorage` uploads by default because a redeploy replaces the container and loses them.
  Configure the storage module with S3-compatible object storage instead of setting this flag on a
  production service.
- `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` - Set to `1` only when `QS_BACKUPS_DB_URL` reaches the same
  database through a proxy host or port alias. Backup capture otherwise refuses a backup URL whose
  host or port differs from the default connection, and always refuses a different database name.

## Railway Multi-Service Architecture

Railway projects support multiple services within a single project. When you deploy a QuickScale application:

1. **PostgreSQL Service**: Created via `railway add --database postgres`
2. **Application Service**: Created via `railway add --service <app-name>` (Railway CLI v4+)

### Deployment Workflow

The `quickscale deploy railway` command follows this contract-applied workflow:

1. **Initialize Project**: Reuses the linked Railway project, and creates one only when the directory is not linked (see **Project Initialization** under Important Notes)
2. **Add PostgreSQL**: Provisions PostgreSQL 18 database service
3. **Create App Service**: Creates empty service container via `railway add --service <app-name>`
4. **Link DATABASE_URL Reference**: Links app `DATABASE_URL` to PostgreSQL with retry/backoff and `--skip-deploys`
5. **Generate Public Domain**: Auto-generates a Railway domain when Railway returns one (e.g., myapp-production-abc123.up.railway.app); when none is confirmed the deploy reports it unconfirmed, leaves ALLOWED_HOSTS unchanged, and prints the proved-target domain-list check
6. **Configure Environment (per-variable stdin)**: Writes each variable with `railway variable set KEY --stdin --skip-deploys` — values never reach process arguments, earlier writes remain when a later one fails, and the writes themselves start no deployment; the bootability refusal for missing module credentials and container-local media runs right after these writes, before the step-7 settings apply that can start one
7. **Apply Service Settings**: Proves the linked project, environment and app service once, runs `railway config plan` on `.railway/railway.py`, refuses any plan that destroys an undeclared resource, applies with `railway config apply --yes`, reads the live settings back on the same verified project, environment and service IDs and refuses the upload unless they match the contract, and refuses unless the apply and that readback succeed. Printed plan/apply output alone does not prove the settings are live. This step runs after the variable writes and bootability refusal because an IaC apply that changes deploy settings can itself trigger a deployment of the committed source; a settings-triggered deployment therefore always carries the configured variables
   - SECRET_KEY (generated once, reused on re-deploy)
   - DEBUG=False
   - DJANGO_SETTINGS_MODULE
   - ALLOWED_HOSTS (using the confirmed generated domain when one was obtained)
   - QS_RUNTIME_DB_ROLE, QS_RUNTIME_DB_PASSWORD (generated once, reused on re-deploy), QS_RUNTIME_DB_URL
     (see [Runtime Role Setup](#runtime-role-setup))
8. **Deploy Application**: Deploys with the verified project, environment and service IDs via `railway up --project <id> --environment <id> --service <id>`
   - Railway detects the root Dockerfile
   - Dockerfile builds the image (collectstatic runs at build time via an inline
     ``QS_NON_DB_COMMAND=collectstatic`` prefix — a one-shot command-mode
     env var, never persistent environment configuration)
   - the IaC-declared pre-deploy command runs ``./predeploy.sh`` before the new
     deployment starts; it applies migrations and creates the cache table under the superuser
     ``DATABASE_URL`` with the one-shot      ``QS_PRIVILEGED_COMMAND`` prefix. A failed pre-deploy step aborts promotion and leaves
     the previous deployment serving, but the schema may already be ahead, so migrations must
     remain backward-compatible until the new deployment is accepted.
   - ``predeploy.sh`` creates or updates the runtime role, then ``start.sh`` strips the superuser
     URLs and starts Gunicorn under the restricted URL through ``gunicorn.conf.py``, which emits
     access events through the application's shared JSON formatter and redaction policy
   - The launcher also refuses a service-level ``GUNICORN_CMD_ARGS`` logging override; treat the
     check as a conservative text guard and remove such overrides rather than quoting them
   - Railway gates the deployment on ``/ready/`` (database reached, no pending migrations, and
     the database cache table present when that backend is selected); ``/healthcheck/`` stays a
     DB-free liveness probe
   - Gunicorn defaults to 1 worker with 4 threads for the low-cost baseline unless ``GUNICORN_WORKERS``/``WEB_CONCURRENCY`` or ``GUNICORN_THREADS`` is set
   - No separate migration or static file steps needed

**Important Notes**:
- Environment variables are service-specific. The CLI automatically targets the correct service for each operation.
- **Optimized Variable Setting**: QuickScale writes each variable with `railway variable set KEY --stdin --skip-deploys` (values stay out of process arguments); the writes themselves trigger no deployment. The later settings apply can trigger one when deploy settings change, and the explicit upload triggers the deployment that serves the new source.
- **Module Vendor Credentials**: the CLI's environment configuration writes the core variables only. Set any credentials the selected modules require (see [Module Vendor Credentials](#module-vendor-credentials)) on the service before the first boot, or the deployment fails its module startup checks.
- **Project Initialization**: the command checks the live link state with `railway status --json` and runs `railway init` only when the directory is not linked. Railway CLI 5.x keeps directory links in ``~/.railway/config.json`` and writes no ``.railway`` marker, so pre-creating or pre-linking the project with `railway init`/`railway link` is safe: the deploy reuses that link instead of creating a second project (the application service still takes the directory slug as its name). The `--project-name` override instead selects the app service directly, and it must equal the service declared in `.railway/railway.py`: the deploy refuses a conflicting name before any remote setup. If the link state cannot be read, the command aborts rather than initializing again.
- Railway CLI v4+ requires explicit service creation with `railway add --service` before deployment.
- **Service Settings**: the project contract is the one source of the applied start command, pre-deploy command, readiness path/timeout and restart policy; `quickscale deploy railway` applies them from `.railway/railway.py` through `railway config plan`/`apply` and verifies them by reading the live settings back on the same verified project, environment and service IDs before the upload. Plan/apply output alone is not live proof. A root railway.json or railway.toml is refused because new services refuse a Config File and a legacy file on an existing service still overrides the stored settings until Railway stops reading Config as Code on 2027-01-01 (see [service settings](railway-config-as-code.md#existing-services-cutover)).
- **Automatic Migrations**: The generated `./predeploy.sh` runs before the new deployment starts as the IaC-declared pre-deploy command, so migrations happen in the deployment environment with `DATABASE_URL` available and a failed migration never reaches serving. Migrations use the one-shot privileged command mode and clear the runtime URL so the superuser `DATABASE_URL` is used (the runtime role has NOSUPERUSER/NOBYPASSRLS and cannot run DDL).
- **QS_RUNTIME_DB_URL Required**: Production serving fails closed without it. The CLI deploy sets it together with the role credentials; manual deployments must follow [Runtime Role Setup](#runtime-role-setup).
- **Live State Required**: Re-deploys abort when Railway variables or services cannot be read. The CLI never treats an unreadable environment as empty, and it requires exactly one PostgreSQL service before writing configuration.
- **Database URL Validation**: The selected database URL is validated at settings load. Production serving fails closed without `QS_RUNTIME_DB_URL`; the privileged pre-deploy commands require the superuser `DATABASE_URL`.
- **Default Scaling Baseline**: Generated projects start with one Railway replica and one Gunicorn worker running 4 threads. Increase replicas in Railway if you want more containers; set `GUNICORN_WORKERS` or `WEB_CONCURRENCY` if you want more workers inside each container, and `GUNICORN_THREADS` (default 4) for threads inside each worker. These controls are independent. The generated IaC declares no replica settings, so a guarded deploy refuses a plan that changes the replica count; manage replicas deliberately with that refusal in mind.
- **Threads Before Workers**: One worker with 4 threads serves 4 requests at once. A thread waiting on the database or a vendor API lets another run, and each extra thread costs a few megabytes where each extra worker loads another full copy of the application. Add workers only when the container's CPU stays saturated. Persistent database connections are per thread, so expect up to workers × threads open PostgreSQL connections per replica. With more than one thread Gunicorn runs its `gthread` worker, whose `--timeout 60` restarts a stalled worker but does not cut off a single slow request. Set the sizing through these variables, not `GUNICORN_CMD_ARGS`: `start.sh` passes `--workers` and `--threads` on the command line, which Gunicorn applies after that variable.

## Runtime Role Setup

QuickScale production settings require two database connections:

1. **``DATABASE_URL``** — the superuser connection (the reference linked from the PostgreSQL service by the deploy or manual sequence; Railway does not provide it automatically). Used only by the one-shot privileged pre-deploy step: ``predeploy.sh`` creates or updates the runtime role, runs ``migrate`` and ``createcachetable``, then ``start.sh`` strips the URL before serving.
2. **``QS_RUNTIME_DB_URL``** — a restricted runtime role with ``NOSUPERUSER``/``NOBYPASSRLS`` for production serving. This is the connection Django uses for web requests, background workers, and all normal database operations.

### Automatic (``quickscale deploy railway``)

The deploy sets three variables on the app service:

| Variable | Value |
|---|---|
| ``QS_RUNTIME_DB_ROLE`` | ``quickscale_runtime`` |
| ``QS_RUNTIME_DB_PASSWORD`` | a generated 48-character hex password |
| ``QS_RUNTIME_DB_URL`` | ``postgresql://quickscale_runtime:<password>@${{<selected-postgres-service>.PGHOST}}:${{<selected-postgres-service>.PGPORT}}/${{<selected-postgres-service>.PGDATABASE}}`` |

Host, port, and database are Railway reference variables on the PostgreSQL service, resolved at
deploy time. The pre-deploy bootstrap creates or updates the runtime role from
``QS_RUNTIME_DB_PASSWORD``, then applies the schema; ``start.sh`` strips the superuser and dedicated backup URLs before
serving, so the web process holds only the restricted connection. The log line is
``✅ Runtime role 'quickscale_runtime' created`` (or ``updated``).

Re-running the deploy reuses the existing ``QS_RUNTIME_DB_PASSWORD``, so the container still serving
traffic keeps authenticating during the rollover. If the service has ``QS_RUNTIME_DB_URL`` but no
``QS_RUNTIME_DB_PASSWORD``, the role is treated as operator-managed and none of the three variables is
written. ``predeploy.sh`` refuses a ``QS_RUNTIME_DB_ROLE`` that is the ``DATABASE_URL`` login itself
or an existing superuser, instead of demoting it.

The same re-run reuses the service's existing ``SECRET_KEY``, preserving sessions and signed links;
a new key is generated only when the live environment has none. If the CLI cannot read the live
variables, it stops without changing credentials or an operator-managed ``QS_RUNTIME_DB_URL``.

### Manual

Skip this when you used the CLI deploy. For a manual deployment, or to manage the role yourself,
leave ``QS_RUNTIME_DB_PASSWORD`` unset (``predeploy.sh`` then skips role creation) and:

1. Prove and record the intended project, environment and app service IDs
   first (Existing Services step 3 in
   [service settings](railway-config-as-code.md#existing-services-cutover)), and
   identify the exact PostgreSQL service name on that proved target
   (``railway service list``). Generate a URL-safe password, store it in its
   secured source (for example your password manager's entry for this
   service), and load it into this shell with a silent read, so the value
   never appears in process arguments or SQL text; the check stops here
   when it is absent. Then open psql on that database with the proved
   project and environment selectors:
   ```bash
   IFS= read -rsp 'Runtime role password from its secured source: ' QS_RUNTIME_DB_PASSWORD
   echo
   : "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset; load it from its secured source and re-run before setting the role password or writing QS_RUNTIME_DB_URL}"
   case "$QS_RUNTIME_DB_PASSWORD" in
     *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and re-run" >&2; exit 1 ;;
   esac
   railway connect primary-db --project <project-id> --environment <environment-id>
   ```
   In psql, create the role with no password literal, set its password with
   `\password` (the prompt does not echo; enter the same secured-source
   value), then run the grants:
   ```sql
   CREATE ROLE quickscale_runtime WITH LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
   \password quickscale_runtime
   GRANT CONNECT ON DATABASE railway TO quickscale_runtime;
   GRANT USAGE ON SCHEMA public TO quickscale_runtime;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO quickscale_runtime;
   GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO quickscale_runtime;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO quickscale_runtime;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO quickscale_runtime;
   ```
2. Set only ``QS_RUNTIME_DB_URL`` on the same proved app service target, in
   a guarded subshell in the same shell (a missing credential stops the
   subshell before the write):
   ```bash
   (
   set -eu
   : "${QS_RUNTIME_DB_PASSWORD:?STOP: QS_RUNTIME_DB_PASSWORD is unset; load it from its secured source and re-run this step}"
   case "$QS_RUNTIME_DB_PASSWORD" in
     *[!A-Za-z0-9._~-]*|'') echo "STOP: QS_RUNTIME_DB_PASSWORD is not URL-safe; load a URL-safe value (letters, digits, and - . _ ~ only) from its secured source and re-run" >&2; exit 1 ;;
   esac
   printf '%s' "postgresql://quickscale_runtime:${QS_RUNTIME_DB_PASSWORD}"'@${{primary-db.PGHOST}}:${{primary-db.PGPORT}}/${{primary-db.PGDATABASE}}' \
     | railway variable set QS_RUNTIME_DB_URL --stdin \
     --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
   )
   ```
   Replace ``primary-db`` in step 1 and in the URL above with the exact
   PostgreSQL service name shown by ``railway service list`` on the proved
   target, so the role is created on the same database the URL references. The
   double-quoted half expands your shell variable; the single-quoted half
   passes ``${{...}}`` to Railway literally.
3. Redeploy through the verified manual sequence in [service settings](railway-config-as-code.md#manual-deployments): apply the IaC settings, read the live settings back on the same verified project/environment/service target and compare them against the contract, and only then upload with explicit `--project`, `--environment` and `--service` IDs. A bare ``railway up`` neither applies nor proves the settings.

**Why this is necessary**: The RLS boot guard in the orgs module raises ``ImproperlyConfigured`` at startup if the connected role has ``BYPASSRLS`` or ``SUPERUSER`` — both of which the default Railway superuser role has. Setting ``QS_RUNTIME_DB_URL`` to a restricted role satisfies the guard and keeps RLS enforcement active during production serving.

## Database Setup

Railway provisions the PostgreSQL service; the app's `DATABASE_URL` is the reference variable linked from that service (the CLI deploy links it, and the manual sequence above sets and verifies it explicitly). QuickScale's generated settings are pre-configured to use this.

## Static Files

QuickScale uses WhiteNoise for static file serving, which works out-of-the-box on Railway without additional CDN configuration.

## Additional Resources

- [Railway Documentation](https://docs.railway.app/)
- [Railway Django Template](https://railway.app/template/django)
- [Railway CLI Reference](https://docs.railway.app/develop/cli)
- [Django Deployment Checklist](https://docs.djangoproject.com/en/stable/howto/deployment/checklist/)
