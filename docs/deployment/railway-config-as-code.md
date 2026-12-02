# Railway Service Settings

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [service settings](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

## Config as Code Is Retired

Railway deprecated `railway.json`/`railway.toml`. New services refuse a Config File, and existing
services stop reading one on 2027-01-01. Until that cutoff a leftover root file on an existing
service can still override the stored settings, so the cutover deletes it. QuickScale therefore
stops generating `railway.json`; the project contract (`project_contract.yml`) is the one source of
the service settings.

## What `quickscale deploy railway` Applies

The command proves the linked project, environment and app service once, then applies the
contract's typed `railway` values through Railway's public API (`serviceInstanceUpdate`): the start
command, pre-deploy command, readiness path and timeout, and restart policy. The
[Generated Production Deployment Contract](../technical/generated_project_structure.md#generated-production-deployment-contract)
owns the current values; this guide describes the CLI operation, not a second source.

Railway detects the root `Dockerfile`; QuickScale does not set `builder` or `dockerfilePath`, and
prints the observed build fields with the readback. The deploy reads the settings back, refuses a
mismatch, sets the HTTP healthcheck type when the readback is not already HTTP, clears a non-null
Config File path, rereads the same instance, and refuses unless the settings match, the healthcheck
is HTTP and the path is clear. The upload then passes the verified project, environment and service
IDs to `railway up`.

## Existing Services: Cutover

1. Delete the project's root `railway.json` and `railway.toml`.
2. Record the `sa596-railway-service-settings` adoption with `quickscale update`,
   `quickscale apply`, or the deploy's adoption confirmation. A plain `quickscale deploy railway`
   refuses the unrecorded step before any Railway work.
3. From a clean tree, run `quickscale deploy railway`. It applies the settings and reads them back.
   The deploy prints the pre-clear Config File path with the verified project, environment and
   service IDs before it clears the path; record that output before authorizing the cutover. It
   then rereads the same instance, and refuses unless the settings match, the healthcheck is HTTP
   and the path is clear.
4. Record the same-instance cleared path and verified settings in the migration/handoff record. The
   remote settings are proved by the deploy readback, not by a file check.

A legacy root file refuses before any settings write or upload.

## Manual Deployments

`railway up` alone does not apply the API settings. A manual operator sets the same values in the
Railway service settings (start command, pre-deploy command, readiness path and timeout, restart
policy) before the first upload, deletes any root `railway.json`/`railway.toml`, and then runs
`railway up`. The generated `predeploy.sh`, `start.sh` and `Dockerfile` keep their roles.

## Why

- Railway's Config File is deprecated and stops being read on 2027-01-01.
- The API path is the one that fixed the Phase 4b null-settings failure on a new service.
- The contract remains the single source, so the values do not drift between a file and the
  service.
- The automated write requires a fork or a project with no other persistent non-fork
  environment; the deploy refuses a non-fork project that has another persistent non-fork
  environment. A project-scoped `RAILWAY_TOKEN` that selects a different project or environment is
  outside the supported session-login flow.
- The deploy holds the QuickScale project-operation lock and is the sole operator for the run; a
  concurrent Railway relink is out of scope, and a link that disagrees between the opening reads is
  refused.

## References

- [Railway public API](https://docs.railway.com/reference/public-api)
- [Railway CLI `api`](https://docs.railway.com/cli/api)
- [Railway Config as Code](https://docs.railway.com/reference/config-as-code)
