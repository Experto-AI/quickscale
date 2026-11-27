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

These options request startup; they do not authorize an occupied target. A
first provision without saved target evidence requires a vacant namespace and
vacant named volumes. An established project with applied state and no pending
recovery record requires every present volume to carry this project's exact
Compose project and logical labels, refuses an external or unreadable volume,
and proves the PostgreSQL volume's live backing, PostgreSQL mount and declared
data directory before it reuses them; an absent volume carries no data and is
created. The first occupied namespace is claimed for its checkout in the user's
cache only when a container records the same checkout, and a different checkout
that resolves the same namespace refuses before Compose; apply and standalone
`quickscale up` enforce the same ownership and recorded database target. The
claim records the database target so a later stopped stack still has a
data-directory witness. A standalone `up` holds the namespace admission, verifies the started cluster
against that target before its migrations, and refuses when the new target
cannot be recorded after a vacant start. `quickscale down --volumes` retires the
recorded target only when the recorded PostgreSQL volume itself was removed; a
declared volume that changes while the recorded volume still exists refuses. A
vacant reset clears the retired target and the started cluster replaces it. A
namespace volume or container outside the current model is a contender, not
vacancy, and the namespace census refuses it before apply records an attempt. A
checkout without applied state still respects an existing owner record; only the
admitted owner publishes a target.
The PostgreSQL container is inspected directly, through a read-only psql probe
when it is running, so the proof never boots the newly wired app image. An
image without a declared `PGDATA` is read from the supported image layout
(PostgreSQL 18 uses `/var/lib/postgresql/18/docker`); an unproved image layout
refuses, and a PostgreSQL command or entrypoint that selects its own data
directory (`-D`, `--data-directory`, `--data-directory=VALUE` or
`-c data_directory=…`) is refused before launch. Applies sharing a home directory and a Compose
project name exclude one another during startup and Docker migrations, including
migration-only retries. A standalone `quickscale up` and `quickscale down
--volumes` take the same namespace admission; another home directory and direct
Docker clients are outside it. A standalone `quickscale up` in a project with
applied state performs the established-target proof before Compose.

If startup, migration or a volume removal did not report success, settle the
interrupted Docker operation before any other Docker command — see
[Settling an interrupted Docker operation](#settle-an-interrupted-docker-apply).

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

Before any stop/restart recipe below, an established project without a namespace
owner record must run `quickscale up` once while the original containers still
exist; those containers are the independent witness that claims the namespace
for this checkout. Do not follow a stop/restart recipe until that claim
succeeds. If the containers were already removed, do not recreate them with raw
Compose to manufacture a witness: identify the original checkout, daemon and
retained database independently and use the project's recorded recovery
evidence, or keep the refusal and use a separate Compose namespace. A container
another checkout creates cannot prove who owns the retained volumes.

```bash
# Stop services (Compose removes the containers)
quickscale down

# Stop and remove volumes (⚠️ destroys database!)
quickscale down --volumes
```

`quickscale down --volumes` resolves the effective Compose project and removes
only volumes whose project, logical-volume and physical-name labels are proven;
it refuses when that census cannot be read or the identity is unresolved. Raw
`docker compose down -v` has no such ownership check.

If Docker does not confirm a volume removal (for example the client times out),
QuickScale keeps the namespace `.pending` settlement marker and exits nonzero.
A same-namespace `quickscale up` or `quickscale apply` is refused until an
operator confirms the removal is no longer in flight and settles the marker; a
confirmed rejection, such as a volume still in use, still clears it. Follow
[Settling an interrupted Docker operation](#settle-an-interrupted-docker-apply).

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

For an established project without a namespace owner record, follow the
ownership prerequisite in [Stopping Services](#stopping-services) before the
restart commands below.

```bash
cd myapp
vim quickscale.yml  # Add 'crm' module
quickscale apply
# ✅ Embeds crm module
# ✅ Refreshes dependencies and managed wiring
# An established target must prove its existing volumes belong to this project before Docker startup; a foreign or unreadable target stops.
# ✅ If docker.start: false, keeps Docker stopped but still runs local migrations

# For projects configured for manual startup, after apply completes:
quickscale up

# Restart only if your workflow needs a fresh container start:
quickscale down
quickscale up
```

---

### Scenario 5: After `quickscale down`

Before following this sequence on an established project without a namespace
owner record, follow the ownership prerequisite in
[Stopping Services](#stopping-services). Plain `quickscale down` removes the
only container witness.

```bash
quickscale down  # Stop services

# Later, restart:
quickscale up    # Manual start required
```

---

### Scenario 6: Debugging with Rebuild

If an apply or volume teardown was interrupted, settle the pending operation
first — see
[Settling an interrupted Docker operation](#settle-an-interrupted-docker-apply).
The commands below are standalone and do not check the recovery ledger. For an
established project without a namespace owner record, follow the ownership
prerequisite in [Stopping Services](#stopping-services) before the first
`quickscale down`.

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

### Settling an interrupted Docker operation

<a id="settle-an-interrupted-docker-apply"></a>

If startup or migration did not report success, another apply refuses with the
path to the pending-operation record. A dead apply process does not prove its
child commands or their Docker/DB operations ended. Keep the record until an
operator has excluded new attempts and confirmed the earlier build, startup or
database operations are no longer in flight. Only then remove the indicated
`.pending` file (never the `.lock` file) and retry with the original recovery
evidence. Clearing the record proves neither ownership nor rollback; apply still
checks the live target. Do not clear the QuickScale lock directory as cache cleanup.

An interrupted or timed-out `quickscale down --volumes` leaves the same marker
before it starts Compose and again before it removes volumes, when Docker does
not confirm an outcome. The command exits nonzero and keeps the `.pending`
file; a same-namespace `quickscale up` or `quickscale apply` refuses until it
is settled. When the interrupted phase is unknown, confirm that the Compose
child and every outstanding Docker operation have stopped before clearing the
marker. For an interrupted volume removal, also confirm each uncertain removal
on the Docker daemon that ran it (for example, `docker volume inspect
<volume>` reports the volume absent there, or that daemon is idle), then remove
the indicated `.pending` file and retry. Do not clear the marker from another
Docker context. A confirmed removal rejection, such as a volume still in use,
clears the marker without this procedure.

A verified apply retry re-runs the original `quickscale apply` invocation and
re-proves the recorded Compose model, daemon, volume identities and database
connection before it migrates; while the recorded stack is running, the
database check happens before startup too. A standalone command does not read
or verify that evidence; wait until the pending record is settled before
running `quickscale manage`, `quickscale up`, or any direct Docker mutation.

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
namespace and named volumes are still vacant. A first provision whose startup
was attempted without recorded target evidence refuses a plain retry. For an
established apply, after the pending-operation procedure confirms no Docker
operation is in flight, a same-namespace retry re-proves the recorded target or
an admissible reset replacement (owner record, daemon, volume creation stamp,
volume labels, storage and database identity) before it records evidence or
migrates; an unproved target still refuses. After startup, apply
checks the recorded Compose model, daemon, volumes and PostgreSQL connection
before migration. The pre-start storage check proves the named PostgreSQL
volume and the declared `PGDATA` or supported image default; a directory outside
the volume, or a live or stored data directory that differs from the
declaration, refuses before launch. When the PostgreSQL container is running,
apply reads its cluster identity through a read-only psql probe in that
container before startup and refuses a changed or inconclusive target; a
stopped container is compared through its recorded environment and mounts, and
an occupied volume with no container keeps its recorded data-directory witness.
A capture taken after startup must keep the recorded identity before it replaces
the evidence.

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

If an apply or volume teardown was interrupted, settle it first — see
[Settling an interrupted Docker operation](#settle-an-interrupted-docker-apply).
The rebuild below is standalone and does not check the recovery ledger; an apply
retry re-proves its saved target instead. For an established project without a
namespace owner record, follow the ownership prerequisite in
[Stopping Services](#stopping-services) before the teardown below.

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
apply operation is in flight, and after the ownership prerequisite in
[Stopping Services](#stopping-services) for an unclaimed established project:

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
For an established project without a namespace owner record, follow the
ownership prerequisite in [Stopping Services](#stopping-services) before the
restart below.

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
For an established project without a namespace owner record, follow the
ownership prerequisite in [Stopping Services](#stopping-services) before either
teardown below.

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
| `quickscale apply` with `docker.start: true`, no saved Docker evidence | `cd myapp && quickscale apply` | A first provision only after proving vacancy; an established project only after proving the existing target is its own |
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
