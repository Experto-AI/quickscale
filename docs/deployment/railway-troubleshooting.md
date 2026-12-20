# Railway Troubleshooting

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [service settings](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

## Troubleshooting

### CLI Deployment Issues

**Railway CLI Not Installed**:
✅ **This is now automated!** QuickScale automatically installs Railway CLI via npm if not present.

If you see an npm error:
```
❌ Error: npm is not installed
```
**Solution**: Install Node.js/npm first:
- Download from: https://nodejs.org/
- Then run `quickscale deploy railway` again (QuickScale will auto-install Railway CLI)

**Manual Installation** (if needed):
```bash
# Node.js/npm (recommended - cross-platform)
npm install -g @railway/cli

# macOS Homebrew
brew install railway

# Windows Scoop
scoop install railway
```

**Railway CLI Outdated**:
✅ **This is now automated!** QuickScale upgrades Railway CLI when it is older than 5.78.0, rechecks the version, and refuses an unverifiable or still-older CLI before remote setup.

You'll see output like:
```
⚠️  Railway CLI version 5.77.0 is unsupported (need 5.78.0+)
📦 Upgrading Railway CLI via npm...
✅ Railway CLI upgraded to 5.78.0
```

**Not Authenticated**:
✅ **This is now automated!** QuickScale automatically initiates browserless authentication if you're not logged in.

You'll see output like:
```
⚠️  Not authenticated with Railway
🌐 Starting browserless authentication...
   You will receive a URL and pairing code
   Visit the URL in your browser and enter the code
```

**Manual Login** (if needed):
```bash
# Standard login (opens browser)
railway login

# Browserless login (for SSH/remote/headless systems)
railway login --browserless
```
This displays a pairing code and URL you can use from any device.

**Error: `bad substitution` when setting DATABASE_URL manually**:
```bash
bash: DATABASE_URL=${{primary-db.DATABASE_URL}}: bad substitution
```
**Cause**: Bash interprets `${{...}}` when double quotes are used.

**Solution**: Pipe the literal reference through stdin, in single quotes so Railway
receives it exactly and no value travels as a process argument, on the
proved project/environment/service IDs (a command with only `--service` resolves the
project and environment from inherited shell selectors or the link), with `--skip-deploys`
so the write cannot start a deployment:
```bash
printf '%s' '${{primary-db.DATABASE_URL}}' | railway variable set DATABASE_URL --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
```
Prove and record those IDs first (step 2 in Database Connection Errors below).
Replace ``primary-db`` with the exact PostgreSQL service name shown by
``railway service list``.

**Pre-flight Check Failures**:

**Legacy railway.json or railway.toml refused**:
```
❌ Error: railway.json is present in the project root. Railway refuses a
Config File for new services, and a legacy file on an existing service still
overrides the stored settings until 2027-01-01. Delete the root
railway.json and railway.toml, then re-run 'quickscale deploy railway' so it
applies the settings declared in .railway/railway.py.
```
**Solution**: Delete the root `railway.json` and `railway.toml`. The deploy applies the contract's settings through `railway config plan`/`apply` on `.railway/railway.py`; it does not need a Config File, and a legacy file would override the stored settings.

**Missing Dockerfile**:
```
❌ Error: Dockerfile not found in project root
```
**Solution**: Regenerate your project with `quickscale plan` + `quickscale apply` or create Dockerfile manually.

**Missing Dependencies**:
```
⚠️  Warning: Missing required Railway dependencies:
   - psycopg2-binary
   - dj-database-url
```
**Solution**: Add missing dependencies to pyproject.toml and run `poetry install`.

**Project Initialization Failed**:
```
❌ Error: Failed to initialize Railway project
Problem processing request
```
**Solution**:
- The CLI runs `railway init` and creates the project; follow its prompts for the workspace and project name
- Check your Railway account has available projects (free tier limit: 2 projects)
- Verify network connectivity
- Ensure you're authenticated: `railway whoami`
- Prefer re-running `quickscale deploy railway`; it reuses a directory already linked with `railway link` (see **Project Initialization**)

**Deployment Timeout**:
- A detached submission that times out without acknowledgement has an unknown outcome, not a slow build: Railway may have accepted it. Check the service's deployment history in the Railway dashboard and resubmit only if that history proves no deployment was created by that submission; an empty or unchanged listing does not prove that.
- Once Railway acknowledges a deployment, large projects may take longer than expected (first deploy: 5-10 minutes)
- Check deployment status: `railway status`
- View build logs: `railway logs --service <app-name>`
- Migrations run automatically through the IaC-declared pre-deploy command (`./predeploy.sh`)

**Migration Failures**:

**Pre-deploy command**: migrations run in the pre-deploy container through `./predeploy.sh`
before the new deployment starts. A failure aborts the deployment and leaves the previous version
serving; check the deployment logs for the failed step. To run migrations by hand against the
deployed environment:

```bash
# Check deployment status first
railway status --service <app-name>

# Run the bootstrap command with the deployment's environment
# Use the one-shot env-pair prefix so the superuser DATABASE_URL is used
# (the runtime role has NOSUPERUSER/NOBYPASSRLS and cannot run DDL).
railway run --service <app-name> ./predeploy.sh
```

**Other migration issues**:
- Verify DATABASE_URL is set correctly (link it from the PostgreSQL service and verify the stored reference as in Database Connection Errors above)
- Check migration files for syntax errors
- Review database logs in Railway dashboard
- Ensure PostgreSQL service is running: `railway service`
- Check deployment logs: `railway logs --service <app-name>`

### General Railway Issues

**Database Connection Errors**:

**Error: `connection to server at "localhost" failed`**:
```
django.db.utils.OperationalError: connection to server at "localhost" (::1), port 5432 failed: Connection refused
```

**Problem**: Django is trying to connect to `localhost:5432` instead of Railway's PostgreSQL service. This typically means `DATABASE_URL` environment variable is not set or not linked properly.

**Solution**:
1. Verify DATABASE_URL is linked to your app service on the proved project, environment
   and service target: in the Railway dashboard, open the app service's Variables and
   confirm `DATABASE_URL`'s stored value is exactly
   `${{primary-db.DATABASE_URL}}`, replacing ``primary-db`` with the exact PostgreSQL
   service name shown by ``railway service list``. Listings that print resolved values
   display secret values and never serve as this verification. If the reference is
   absent, the PostgreSQL service is not linked.

2. Link the PostgreSQL service to your app with a no-deploy write on the proved target:
   ```bash
   printf '%s' '${{primary-db.DATABASE_URL}}' | railway variable set DATABASE_URL --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
   ```
   Prove and record those IDs first (Existing Services step 3 in
   [service settings](railway-config-as-code.md#existing-services-cutover)), and replace
   ``primary-db`` with the exact PostgreSQL service name shown by
   ``railway service list``. A dashboard variable change deploys when applied, so it is
   not a substitute for this no-deploy link before verification.

3. Redeploy after linking through the verified manual sequence in
   [service settings](railway-config-as-code.md#manual-deployments): apply the IaC
   settings, read the live settings back on the same verified target, compare them
   against the contract, and only then upload with explicit project, environment
   and service IDs. A bare `railway up` neither applies nor proves the settings.

4. Check deployment logs to verify DATABASE_URL is available:
   ```bash
   railway logs --service <app-name>
   ```

**Error: `DATABASE_URL environment variable is not set`**:
```
ValueError: DATABASE_URL environment variable is not set.
Railway requires DATABASE_URL to connect to PostgreSQL.
```

**Problem**: QuickScale's production settings validate DATABASE_URL is set and provide clear error messages.

**Solution**: Follow the steps above to link PostgreSQL service to your app service.

**Note**: ``collectstatic`` during Docker build doesn't need ``DATABASE_URL``. The
Dockerfile invokes it with ``QS_NON_DB_COMMAND=collectstatic`` (a one-shot
inline prefix — never persistent environment configuration), and the production
settings seam supplies a dummy ``postgresql://`` connection when the real
``DATABASE_URL`` is absent. The ``DATABASE_URL``-required error only occurs when
running migrations or serving requests.

**Error: `ImproperlyConfigured: The connected PostgreSQL role has BYPASSRLS...`**:
This error from the RLS boot guard means ``QS_RUNTIME_DB_URL`` is either unset
or points to a superuser role. The production settings select ``QS_RUNTIME_DB_URL``
when serving requests; if it is missing or points to the superuser role, the boot
guard in the orgs module raises ``ImproperlyConfigured``.

**Solution**: Re-run ``quickscale deploy railway``, which sets the runtime role variables, or follow
[Runtime Role Setup — Manual](railway.md#manual) for a hand-managed role. If the log shows the runtime role
step failing, check that ``DATABASE_URL`` is linked to the superuser PostgreSQL service. The guard has two narrow
exemptions:
1. ``QS_PRIVILEGED_COMMAND`` set to a sanctioned DB command (``migrate``,
   ``createcachetable``) — used by ``predeploy.sh`` for one-shot privileged operations.
2. ``QS_ALLOW_BYPASSRLS=1`` — non-serving escape hatch for development/test only. It must
   never be set persistently or used while serving production requests.

**Other database issues**:
- Verify `DATABASE_URL` environment variable is set (link it from the PostgreSQL service and verify the stored reference as in Database Connection Errors above)
- Check Railway PostgreSQL service is running: `railway service`
- Review connection logs in Railway dashboard
- Ensure the PostgreSQL service is in the same Railway project

**Static Files Not Loading**:
- WhiteNoise handles static files automatically
- No CDN or separate static file server needed
- Verify `STATIC_ROOT` is configured correctly

**502 Bad Gateway**:
- Verify application is listening on Railway's `PORT` env var (auto-provided)
- Check application logs for startup errors: `railway logs`
- Ensure Gunicorn is configured correctly in `Dockerfile`

**Build Failures**:
- Check `Dockerfile` syntax
- Verify all dependencies in `pyproject.toml`
- Review Railway build logs for specific errors
- Try rebuilding through the verified manual sequence in [service settings](railway-config-as-code.md#manual-deployments) (IaC apply, same-target live settings readback, explicit target IDs); a bare `railway up --detach` neither applies nor proves the settings.

**ALLOWED_HOSTS Errors**:
```
ERROR Invalid HTTP_HOST header: 'myapp-production-abc123.up.railway.app'.
You may need to add 'myapp-production-abc123.up.railway.app' to ALLOWED_HOSTS.
```

**Problem**: Railway auto-generates a public URL, but Django blocks requests from unknown hosts.

`quickscale deploy railway` generates the domain and sets ALLOWED_HOSTS only when it obtains one; a CLI deploy whose domain is unconfirmed leaves the variable unchanged, so CLI operators with this error use the same-target check and remedy below too.

**Manual Solution (if needed)**:
1. Prove and record the project, environment and app service IDs first
   (Existing Services step 3 in [service settings](railway-config-as-code.md#existing-services-cutover)).

2. Identify the domain on that same proved target:
   ```bash
   # List domains first: generation may have succeeded remotely even when its response was lost
   railway domain list --project <project-id> --environment <environment-id> --service <app-service-id>

   # Only if no domain is listed, generate one
   railway domain --project <project-id> --environment <environment-id> --service <app-service-id>
   ```

3. Use the actual hostname from the listing or generation result on the proved target. The generated format `<app-name>-production-<hash>.up.railway.app` applies only when Railway generated the hostname; a custom-domain-only service lists its custom hostname instead.

4. Set ALLOWED_HOSTS with the actual hostname from step 2 on the proved target:
   ```bash
   printf '%s' '<verified-hostname>' | railway variable set ALLOWED_HOSTS --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
   ```

5. For multiple domains (including custom domains), set the comma-separated hostnames verified in step 2:
   ```bash
   printf '%s' '<verified-hostname>,<custom-hostname>' | railway variable set ALLOWED_HOSTS --stdin --project <project-id> --environment <environment-id> --service <app-service-id> --skip-deploys
   ```

**Note**: These steps set variables with `--skip-deploys`, so no deployment starts until the verified next deploy. Wait for that deployment to complete before testing.

**Multi-Service Issues**:

If you see "Multiple services found" errors:
- Railway CLI 5.78.0+ uses the `--service`, `--environment` and `--project` flags for multi-service projects
- Update Railway CLI: `npm update -g @railway/cli`
- Specify service explicitly: `railway logs --service myapp`
- The QuickScale CLI automatically handles service selection

If environment variables aren't taking effect:
- Verify variables are set for the correct service in the Railway dashboard on the proved service; listings that print resolved values display secret values and never serve as verification
- Environment changes take effect on the next deployment: set them with `--skip-deploys`, verify the live settings on the same target as in [service settings](railway-config-as-code.md#manual-deployments), then redeploy with explicit project, environment and service IDs.
- Check service name matches your project directory name

**Getting Deployment URL**:

Railway auto-generates a public domain for your service. Prove and record the project, environment and app service IDs first (Existing Services step 3 in [service settings](railway-config-as-code.md#existing-services-cutover)), then on that same proved target:

1. List domains first; generate only if none is listed:
```bash
railway domain list --project <project-id> --environment <environment-id> --service <app-service-id>

# Only if the list is empty:
railway domain --project <project-id> --environment <environment-id> --service <app-service-id>
```

2. Inspect the submitted deployment on the same proved target: first verify in the Railway dashboard history that it is still the latest deployment for that target, then:
```bash
railway logs --latest --project <project-id> --environment <environment-id> --service <app-service-id>
```
If it is no longer the latest, open that deployment in the dashboard to inspect its logs instead.

3. Or open https://railway.app, navigate to your project and service, and check the "Deployments" tab; the URL is shown under the deployment.

The generated URL format is: `<service-name>-<environment>-<hash>.up.railway.app`
