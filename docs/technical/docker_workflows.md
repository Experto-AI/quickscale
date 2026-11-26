# QuickScale Docker Workflows

Owns Docker integration for generated projects: configuration, auto-start behavior, manual control and troubleshooting.

## Docker Configuration

QuickScale uses two Docker settings in `quickscale.yml`:

```yaml
docker:
  start: true   # Auto-start services during 'quickscale apply'?
  build: true   # Rebuild Docker images during start?
```

QuickScale keeps the generated `docker-compose.yml` file name, but repo-owned
commands and docs use the Docker Compose v2 plugin syntax: `docker compose`.

### Image and resource identity

QuickScale deliberately gives Docker images and running resources different lifetimes:

- The backend image is stable and content-addressed. QuickScale hashes the Dockerfile, generated-project Python/package metadata, lockfile state, embedded module names and versions, and effective build arguments into `quickscale-backend:sha256-<digest>`. Re-running `quickscale up --build` with unchanged inputs reuses that identity; a bound-input change selects a new one.
- Containers, ports, volumes, networks, and Compose project names remain run- or project-scoped so concurrent projects do not share mutable state.
- Generated services, named volumes, and the default network carry `com.quickscale.owner`, `com.quickscale.lifecycle`, and `com.quickscale.scope` labels. Repository E2E cleanup requires exact label matches before removing a resource.
- Final backend images carry owner, image-contract, and bound-digest labels. Normal E2E cleanup removes only matching untagged variable images and never runs a machine-wide image prune. E2E `--no-cleanup` preserves labelled resources and logs for diagnosis.

Running `docker compose` directly remains supported. Without a QuickScale-injected content identity, Compose uses the generated project's fallback backend image name and the image records a `direct-compose` digest sentinel.

### `docker.start`

Controls whether `quickscale apply` automatically starts Docker services.

**Options:**
- `true` (default): Services start automatically during first apply
- `false`: Services require manual `quickscale up`

**Set during `quickscale plan` wizard:**
```
🐳 Docker Configuration:
  Start Docker services after apply? [Y/n]: y  ← Sets docker.start
  Build Docker images? [Y/n]: y               ← Sets docker.build
```

### `docker.build`

Controls whether to rebuild Docker images during auto-start.

**Options:**
- `true` (default): Rebuilds images (equivalent to `quickscale up --build`)
- `false`: Uses cached images (faster but may be outdated)

**When to use `build: false`:**
- Rapid iteration without dependency changes
- CI/CD pipelines with pre-built images
- Resource-constrained environments

**When to use `build: true`:**
- First-time setup
- After changing dependencies in pyproject.toml
- After pulling updates from git
- When troubleshooting "module not found" errors

---

## Auto-Start Behavior

### When Services Auto-Start

`quickscale apply` automatically starts Docker services when:

1. ✅ **`docker.start: true` in quickscale.yml** (default)
2. ✅ **`--no-docker` flag NOT used**

These options request startup; they do not authorize an occupied target. Apply
without saved target evidence requires a vacant namespace and vacant named
volumes. Applies sharing a home directory and a Compose project name exclude
one another during startup and Docker migrations, including migration-only
retries. The guard does not cover other home directories, standalone commands,
or direct Docker clients.

If startup or migration did not report success, settle the interrupted apply
before any other Docker command — see
[Settling an interrupted apply](#settle-an-interrupted-docker-apply).

### When Services DO NOT Auto-Start

Services require manual `quickscale up` when:

1. ❌ **`docker.start: false` in config**
2. ❌ **Using `quickscale apply --no-docker`**

After `quickscale down`, services stay stopped until you run `quickscale up` or a later `quickscale apply` that qualifies for auto-start.

### Execution Order During Apply

```
quickscale apply executes in this order:

1. Validate quickscale.yml
2. Generate project files (first time only)
3. Initialize git repository (first time only)
4. Create initial commit (first time only)
5. Embed modules via git subtree
6. Refresh the Poetry lockfile and run poetry install
7. If this is an existing project and Docker will not serve it (docker.start: false or --no-docker), run local migrations and the cache-table bootstrap under the one-shot privileged command mode (the commands use DATABASE_URL; ordinary serving keeps QS_RUNTIME_DB_URL)
8. If docker.start: true and --no-docker is not set, start Docker services  ← Auto-start here
9. When Docker auto-start runs, QuickScale then runs migrations in the backend container
10. Fresh projects without Docker auto-start, and --no-docker on a fresh project, leave startup as a manual next step
```

---

## Manual Control

### Starting Services Manually

```bash
# Start services (uses cached images)
quickscale up

# Start services with rebuild
quickscale up --build

# Start services with no cache rebuild
quickscale up --build --no-cache
```

The frozen startup described under "Compose inputs changed after the volume
check" also applies to a manual `quickscale up`: the project `.env` is disabled
for that launch, so a launch-only setting Compose does not serialize in its
`config` output (for example `DOCKER_DEFAULT_PLATFORM`) must come from the
process environment.

### Stopping Services

```bash
# Stop services (containers remain)
quickscale down

# Stop and remove volumes (⚠️ destroys database!)
quickscale down --volumes
```

`quickscale down --volumes` resolves the effective Compose project and removes
only volumes whose project, logical-volume and physical-name labels are proven;
it refuses when that census cannot be read or the identity is unresolved. Raw
`docker compose down -v` has no such ownership check.

`quickscale down` resolves the effective Compose model once and stops only that
model's declared services; Compose removes the model's managed networks and
retains external networks. It never asks Compose to remove orphans or to
re-read the inputs mid-teardown. When the model cannot be resolved, `quickscale
down` refuses before touching Docker instead of falling back to a name-only
teardown. A custom Compose source that derives service or network targets from
the real image digest is outside the unreadable-input proof; restore the image
inputs before teardown.

`quickscale down` waits only for a fixed backend host port the effective Compose
model publishes. A stack that publishes no fixed backend host port (including one
that requests only a dynamic host port) skips that wait; `quickscale up` skips the
matching port probe.

### Checking Status

```bash
# Check running services
quickscale ps

# View logs
quickscale logs backend
quickscale logs db
quickscale logs -f backend  # Follow logs
```

---

## Common Scenarios

### Scenario 1: Fresh Project with Auto-Start (Default)

```bash
quickscale plan myapp
# Wizard defaults: docker.start=true, docker.build=true
cd myapp
quickscale apply
# ✅ Services auto-start; the apply migration stage then applies migrations

# Verify immediately:
quickscale ps
curl http://localhost:8000
```

**No `quickscale up` needed!** Services started automatically.

---

### Scenario 2: Fresh Project Without Auto-Start

```bash
quickscale plan myapp
# During wizard: "Start Docker services? [Y/n]: n"
cd myapp
quickscale apply
# ❌ Services do NOT start
# ❌ Migrations are left as a manual next step

# Start manually:
quickscale up

# Or stay outside Docker:
QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate
poetry run python manage.py runserver
```

---

### Scenario 3: Native Python (No Docker)

```bash
quickscale plan myapp
cd myapp
quickscale apply --no-docker
# Skip Docker entirely

# Use native Python:
poetry install
QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate
poetry run python manage.py runserver
# Visit http://localhost:8000
```

---

### Scenario 4: Adding Module to Existing Project

```bash
cd myapp
vim quickscale.yml  # Add 'crm' module
quickscale apply
# ✅ Embeds crm module
# ✅ Refreshes dependencies and managed wiring
# An occupied target without saved evidence stops before Docker startup and migrations.
# ✅ If docker.start: false, keeps Docker stopped but still runs local migrations

# For projects configured for manual startup, after apply completes:
quickscale up

# Restart only if your workflow needs a fresh container start:
quickscale down
quickscale up
```

---

### Scenario 5: After `quickscale down`

```bash
quickscale down  # Stop services

# Later, restart:
quickscale up    # Manual start required
```

---

### Scenario 6: Debugging with Rebuild

If an apply was interrupted, settle the pending operation first — see
[Settling an interrupted apply](#settle-an-interrupted-docker-apply). The
commands below are standalone and do not check the recovery ledger.

```bash
# Something not working? Rebuild everything:
quickscale down
quickscale up --build --no-cache

# Still not working? Nuclear option:
quickscale down --volumes  # ⚠️ Destroys the proven project volumes
quickscale up --build
quickscale manage migrate
quickscale manage createsuperuser
```

---

## Troubleshooting

### Settling an interrupted apply

<a id="settle-an-interrupted-docker-apply"></a>

If startup or migration did not report success, another apply refuses with the
path to the pending-operation record. A dead apply process does not prove its
child commands or their Docker/DB operations ended. Keep the record until an
operator has excluded new attempts and confirmed the earlier build, startup or
database operations are no longer in flight. Only then remove the indicated
`.pending` file (never the `.lock` file) and retry with the original recovery
evidence. Clearing the record proves neither ownership nor rollback; apply still
checks the live target. Do not clear the QuickScale lock directory as cache cleanup.

A verified apply retry re-runs the original `quickscale apply` invocation and
re-proves the recorded Compose model, daemon, volume identities and database
connection before it migrates. A standalone command does not read or verify
that evidence; wait until the pending record is settled before running
`quickscale manage`, `quickscale up`, or any direct Docker mutation.

### "Port 8000 already in use"

**Cause**: A process outside this Compose project holds port 8000. A backend that this project
already runs is not a port conflict for standalone `quickscale up`, which lets Docker Compose
reconcile it by restarting or recreating the container without a manual stop.

**Solution:**
Before stopping, starting, or otherwise changing either Compose project, follow
the [pending-operation procedure](#settle-an-interrupted-docker-apply) for any
interrupted apply, including one in the namespace that holds the port. Do not
run manual Docker mutations until its prior effects have settled.

```bash
# Check what's using port 8000
lsof -i :8000

# If another QuickScale project owns it, run 'quickscale down' in that project.
# Otherwise stop the process, or set a different PORT in .env.
```

Retry standalone `quickscale up` after fixing the conflict only when no earlier
apply operation is still in flight. For a Docker-enabled `quickscale apply` that
left a checkpoint, confirm quiescence before any manual Docker mutation and
follow the [Docker apply recovery guidance](#the-live-docker-migration-target-cannot-be-proven).

### "Compose inputs changed after the volume check"

**Cause**: When `quickscale apply` provisions a new project's Docker stack, it
resolves the effective Compose model once, checks the project's existing volumes
against it, and attaches the backend only while that same model still resolves.
Its migration stage then verifies the same model plus the recorded daemon, volume
and database evidence before it migrates. Editing the Compose file, the project `.env`, or a file it
includes so that the effective Compose model changes between the check and
startup produces this refusal.

**Solution**: Reconcile any prior Docker and database effects, then retry without
changing Compose inputs during the run. When first-start ownership cannot be
proved, apply refuses without stopping containers or removing volumes, even in
non-interactive mode. Inspect the existing resources or choose a separate
Compose namespace. A discarded recovery pointer does not prove ownership or
mean earlier Docker operations have stopped. Manual teardown is separate and
requires its own ownership check and explicit operator action. See [Starting
Services Manually](#starting-services-manually) for the frozen-launch rule.

The frozen startup disables the project `.env` so a late edit cannot change the
launched model. A launch-only setting Compose does not serialize in its
`config` output (for example `DOCKER_DEFAULT_PLATFORM`) must come from the
process environment; a value set only in `.env` is outside the frozen startup's
checked contract.

---

### "Could not resolve this project's effective Compose model"

**Cause**: `quickscale down` resolves the same effective Compose model that
startup uses. When `docker compose config` fails, it cannot prove which services
the project owns.

**Solution**: Run `docker compose config` in the project directory, fix the
reported input error, then retry `quickscale down`.

### "The live Docker migration target cannot be proven"

An untouched first-provision checkpoint can retry with the same intent if the
namespace and named volumes are still vacant. If Docker startup was attempted
but its target was not recorded, a plain retry refuses. After startup, apply
checks the recorded Compose model, daemon, volumes and PostgreSQL connection
before migration. The pre-start storage check covers the stock mount layout;
custom PostgreSQL data-directory overrides are not proved by the mount check.

Before manually changing Docker state, follow the
[pending-operation procedure](#settle-an-interrupted-docker-apply) and confirm
that no earlier operation is in flight. When the recorded target is stopped,
start the existing stopped containers
without recreating them (for example `docker compose start` in the generated
project) and re-run apply; the retry verifies them before it migrates and
performs no attachment of its own. Inspect the named Compose project, volumes and database,
and reconcile any prior effects. Only then use `quickscale apply
--discard-recovery` to start a fresh plan; it does not undo any prior effect.
Apply keeps migrations at its own migration stage; standalone `quickscale up`
still runs migrations.

---

### "Docker daemon not running"

**Cause**: Docker Desktop or Docker daemon not started.

**Solution:**
```bash
# macOS: Start Docker Desktop
open -a Docker

# Linux: Start Docker daemon
sudo systemctl start docker

# Verify
docker ps
```

---

### "Services not starting during apply"

**Cause**: `docker.start: false` in config, or `--no-docker` flag used.

**Solution:**
```bash
# Check config
cat quickscale.yml | grep "start:"

# If docker.start: false, change to true:
vim quickscale.yml
# docker:
#   start: true

# Or start manually:
quickscale up
```

---

### "Module not found after embed"

**Cause**: Docker image built before module was embedded.

If an apply was interrupted, settle it first — see
[Settling an interrupted apply](#settle-an-interrupted-docker-apply). The rebuild
below is standalone and does not check the recovery ledger; an apply retry
re-proves its saved target instead.

**Solution:**
```bash
# Rebuild images with new module
quickscale down
quickscale up --build
```

---

### "Migrations not applying"

**Cause**: An apply-owned migration stopped before its checkpoint, or a
standalone database is out of sync.

**Apply-owned retry**: Re-run the original `quickscale apply` invocation. The
retry re-proves the persisted Compose, daemon, volume and database evidence
under the pending-operation admission before it re-runs the idempotent
migration. Do not run the standalone commands below while a pending-operation
record exists.

**Standalone troubleshooting**: After the
[pending-operation procedure](#settle-an-interrupted-docker-apply) confirms no
apply operation is in flight:

```bash
# Re-run migrations inside container
quickscale manage migrate

# Or rebuild everything:
quickscale down --volumes  # ⚠️ Destroys the proven project volumes
quickscale up --build
quickscale manage migrate
```

---

### "Can't connect to database"

**Cause**: PostgreSQL container not started, or environment variables incorrect.

**Solution:**
```bash
# Check PostgreSQL is running
quickscale ps
# Should show 'db' service

# Check logs
quickscale logs db

# Verify environment variables
cat .env | grep DATABASE

# Restart services
quickscale down
quickscale up
```

---

### "Changes not reflecting in container"

**Cause**: Code changes not synced to container, or need restart.

**Solution:**
```bash
# For code changes (with volume mounting):
# Changes should reflect immediately - just refresh browser

# For dependency changes (pyproject.toml):
quickscale down
quickscale up --build

# For settings changes:
quickscale down
quickscale up  # No rebuild needed
```

---

## Quick Reference

| Situation | Command | Auto-start? |
|-----------|---------|-------------|
| `quickscale apply` with `docker.start: true`, no saved Docker evidence | `cd myapp && quickscale apply` | Only after proving vacancy; an occupied target refuses |
| Docker apply interrupted after recording startup evidence | Re-run the original `quickscale apply` invocation | No startup; a matching recorded target can proceed to migration |
| After `quickscale down` | `quickscale up` | ❌ No (manual start) |
| Existing-project apply with `docker.start: false` | `quickscale apply` | ❌ No Docker auto-start, but local migrations still run |
| Changed dependencies | `quickscale up --build` | ❌ No (manual with rebuild) |
| Fresh install | Follow quickstart in README | ✅ Yes (on first apply) |

---

## Related Documentation

- [User Manual](./user_manual.md) - Complete command reference
- [Development Guide](./development.md) - Setup for contributors
- [README](../../README.md) - Quick start guide
- [Railway Deployment](../deployment/railway.md) - Production deployment

---
