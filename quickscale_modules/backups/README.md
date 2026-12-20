# QuickScale Backups Module

Private operational database backups for QuickScale projects.

## Overview

- On-demand backup creation through Django admin or management commands.
- Artifact metadata with checksums, size, engine details, best-effort server-version capture,
  and operator tracking.
- Private local backup storage by default.
- Optional private S3-compatible offload without using public media URLs or
  `public_base_url`.
- Retention pruning and guarded restore entrypoints for PostgreSQL dump artifacts.
- Captured media sets stored inside the snapshot, so a restore covers the database, the media
  bytes and the project schema from one recovery point.
- Capture reports an explicit `capture_outcome`: `full` for a complete recovery point and
  `dump-only` when the database dump survived a failed full snapshot; a dump-only run keeps the
  readable dump and exits nonzero.
- A restore advisory lock that serializes destructive restores.
- A purge-history preflight that refuses a recovery point the registered database deletion history
  cannot reconcile, before any destructive step.
- JSON export artifacts for non-PostgreSQL development/test fixture export or operator
  inspection.

For generated QuickScale PostgreSQL projects, the supported local Docker and Railway
create/restore path targets PostgreSQL 18 server/client tooling and native PostgreSQL custom
dumps. JSON artifacts are export-only: they are useful for non-PostgreSQL development and test
fixture export and for operator inspection, but they are not a supported restore input for
generated PostgreSQL projects.

## Artifact format

A backup artifact is version 2: one PostgreSQL 18 custom-format dump, the captured media set under
`media/`, and four sidecars under the snapshot root (`media-sync-manifest.json`,
`env-var-manifest.json`, `release-metadata.json`, `promotion-verification.json`).
`release-metadata.json` is the manifest: it carries the format version and the migration content
identity of installed QuickScale modules and project-owned apps, and the artifact row's capture
metadata carries the same fields. `media-sync-manifest.json` records the captured media inventory,
each file's snapshot-relative path and SHA-256 checksum, and `capture.status` (`captured` or
`empty`). An empty capture is explicit: the project has no media root to freeze.

Capture refuses while the database has an unapplied migration, so the recorded identity always
describes the dump; run `quickscale manage migrate` locally or `./predeploy.sh` on a deployment,
then capture again. The refusal runs before the dump, so it creates no artifact.

Media capture copies every inventoried object into the snapshot before the snapshot is marked
ready, verifies the recorded checksum, and fails the capture when an object is unreadable or
changed. Private-remote target mode uploads the captured media next to the dump and sidecars.

A missing or unknown manifest version, a manifest without project identity, or any recorded module
or project migration file that changed or is not installed blocks restore before `pg_restore` runs.
A version 1 artifact still restores as a database-only recovery point and reports that it has no
captured media.

Before a destructive restore or media sync, the engine reconciles the project's
registered database purge history with the recovery point. A database restore reads that history
before `pg_restore` and re-applies every recorded purge through its owning module's registered
replayer inside the same lifecycle lease, so a recovery point captured before a completed purge
restores without resurrecting the organization; a forward restore reconciles a preserved history
table with the archive's migration recorder and advances the restored schema inside the lease
before replay. An in-place forward restore also refuses before `pg_restore` when the target has
schema objects the archive does not define (tables every capture excludes are preserved by
design); after review, remove those target-only objects and their migration-recorder rows, then
retry the forward restore so the migration recreates them. A target whose objects are all defined
by the archive keeps working. A purge with no database history, an unreadable history, or a live
purge tombstone
with no history row still refuses. A media sync keeps the refusal for a recovery point at or before
a completed purge or its recorded file-effects completion and does not re-apply history; a row with
no effects completion is unproven. A refusal lists the affected
`org/<organization-hex>/` prefixes and the discovered `DELETE_FILE` obligations. The first capture
no longer creates a journal store; remove the retired names from the environment, then import an
existing file journal once with `quickscale_orgs_import_journal_history --directory <journal path>`,
and the retired
`QS_PURGE_AUTHORITY_DIRECTORY` and `QS_ALLOW_LOCAL_PURGE_AUTHORITY` names fail the generated
settings at startup. A snapshot captured after the latest completed purge passes this preflight.
Restore execution and backup maintenance share the catalog-maintenance boundary: a PostgreSQL
session advisory lock in the default catalog database under the existing `quickscale.lifecycle`
namespace, keyed by the catalog database name and opened from the default catalog connection
settings. Prune, pin/unpin, restore-source use, direct artifact deletion and restore execution all
take it; a cross-target restore with a reachable declared source also takes the source catalog's
boundary, an unprovable source proof or bad lost-source acknowledgement refuses before source bytes
or claim metadata, and direct deletion is owner-only — a copied row whose recorded source catalog differs from the current catalog refuses before any tombstone or storage effect, even when that source boundary is available, and must be deleted from the owning catalog — and an unlinked snapshot with backing storage among the remaining candidates refuses (a failed-preparation snapshot whose retained root holds an uncataloged dump is skipped before preflight). Prune leaves a copied expired point to its
owning catalog, where its pin and retention state decide. Admin restore writes only a private temporary
staging copy before admission; trusted artifact/snapshot resolution, publication, `local_path` save
and claiming happen under the shared admission (the direct upload restore entry resolves under its
non-dry-run admission and keeps dry runs lease-free). The parent releases its lease before launching
the child, a busy child restores only the parent's exact pre-claim fields by claim match, a
release-only failure rolls the exact claim back to the before-image captured atomically with the
claim, and validation committed before the claim is preserved. Bulk admin delete freezes the
admitted primary-key set without the original change-list predicates and preflights all selected
storage owners before deleting any file, while retention keeps the newest independently eligible
complete snapshot and separately
protects a snapshot whose own dump is mid-restore. A non-PostgreSQL process keeps the legacy
file-lease fallback. The authoritative entry-point handoff is the repository's
`docs/deployment/railway-operations.md`. Backup directories are created owner-only
(0700), dump, media and sidecar files owner-only (0600), and filenames carry a short random token so
two captures in the same second never collide.

## Dependency on quickscale-core

The module imports `quickscale_core.dr_engine` at runtime. Fresh projects already declare the
bounded `quickscale-core` lockstep pin. For an older project, `quickscale apply` adds the bounded
spec (`>=X.Y.Z,<X.(Y+1).0`) to the root `pyproject.toml`. That spec must resolve from a package
index or the staged local wheelhouse before `poetry install` succeeds. `quickscale update` does
not add root dependency constraints.

## Database connection

Dump and restore never use the restricted runtime role. The DR engine resolves a privileged
connection for the one command that needs it: `QS_BACKUPS_DB_URL` when a dedicated
backup role is configured, otherwise the superuser `DATABASE_URL` the deployment already uses for
migrations. That URL travels only to child processes — the `pg_dump`/`pg_restore` child, and after
a DR snapshot restore the fresh privileged Django migration child bound to the same target. The
serving process keeps its restricted connection; the URL is never written into the serving
process's `DATABASES`. That process declares itself with `QS_SERVING_PROCESS=1` in the generated
`start.sh`, so the DR resolver refuses capture, restore and lifecycle resolution before it reads
`QS_BACKUPS_DB_URL`, `DATABASE_URL` or the project `.env`. A one-off operator job runs outside
the serving process; `QS_MAINTENANCE_JOB` labels it, and the serving declaration always wins.
`quickscale_backups_create`, `quickscale_backups_restore`,
`quickscale_backups_sync_media` and the DR adapter bridge set that label automatically.

A cross-database restore reads the source database's recorded purge history over the read-only
`QS_BACKUPS_SOURCE_DB_URL` declaration. `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` accepts a documented
proxy alias for a connection's host and port comparison, never a different database name; it
relaxes the privileged backup connection and the source comparison alike.

A PostgreSQL role with `NOBYPASSRLS` cannot dump a FORCE-RLS tenant table (`pg_dump` disables row
security), and a role that does not own the tables cannot recreate them with
`pg_restore --clean`. The engine therefore refuses the operation before running either command when
the resolved role lacks `SUPERUSER`/`BYPASSRLS`, and a restore also requires the role to own every
table. The refusal names the environment variable to set; a project whose serving role is already a
superuser or has `BYPASSRLS` needs no extra configuration.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

The 0.90 rename moves every backups setting and environment variable to `QS_BACKUPS_*`; a leftover
`QUICKSCALE_BACKUPS_*` setting refuses startup as retired, and the retired
`QUICKSCALE_BACKUP_DATABASE_URL` and `QS_BACKUP_DATABASE_URL` are refused in favor of
`QS_BACKUPS_DB_URL`.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_BACKUPS_ENABLED` | Run the module's scheduled jobs. Off keeps the app, its data, and the admin available, refuses the scheduled create/prune runs (operator and admin invocations stay), and skips the private-remote credential startup check. |
| `retention_days` | integer | `14` | `QS_BACKUPS_RETENTION_DAYS` | Number of days backup artifacts are retained before pruning. |
| `naming_prefix` | string | `db` | `QS_BACKUPS_NAMING_PREFIX` | Prefix used when generating backup filenames. |
| `target_mode` | string | `local` | `QS_BACKUPS_TARGET_MODE` | Backup target mode: `local` or `private_remote`. |
| `local_directory` | string | `.quickscale/backups` | `QS_BACKUPS_LOCAL_DIRECTORY` | Private local directory used for stored backup artifacts. |
| `remote_bucket_name` | string | `""` | `QS_BACKUPS_REMOTE_BUCKET_NAME` | Private S3-compatible bucket used when `private_remote` mode is enabled. |
| `remote_prefix` | string | `backups/private` | `QS_BACKUPS_REMOTE_PREFIX` | Object-key prefix for private remote backup artifacts. |
| `remote_endpoint_url` | string | `""` | `QS_BACKUPS_REMOTE_ENDPOINT_URL` | Optional custom S3-compatible endpoint URL. |
| `remote_region_name` | string | `""` | `QS_BACKUPS_REMOTE_REGION_NAME` | Cloud provider region (or `auto` for endpoint-driven providers). |
| `remote_access_key_id_env_var` | string | `QS_BACKUPS_REMOTE_ACCESS_KEY_ID` | `QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR` | Environment-variable name containing the private remote access key id. |
| `remote_secret_access_key_env_var` | string | `QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY` | `QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR` | Environment-variable name containing the private remote secret access key. |
| `automation_enabled` | boolean | `false` | `QS_BACKUPS_AUTOMATION_ENABLED` | Document whether cron or platform schedulers should invoke backup commands. |
| `schedule` | string | `0 2 * * *` | `QS_BACKUPS_SCHEDULE` | Cron-like schedule documentation for command-driven backup automation. |

The same desired state in `quickscale.yml`:

```yaml
modules:
  backups:
    retention_days: 14
    naming_prefix: db
    target_mode: local
    local_directory: .quickscale/backups
    remote_bucket_name: ""
    remote_prefix: backups/private
    remote_endpoint_url: ""
    remote_region_name: ""
    remote_access_key_id_env_var: QS_BACKUPS_REMOTE_ACCESS_KEY_ID
    remote_secret_access_key_env_var: QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY
    automation_enabled: false
    schedule: "0 2 * * *"
```

Remote mode uses private S3-compatible API calls only. It requires `remote_bucket_name`,
`remote_access_key_id_env_var`, `remote_secret_access_key_env_var`, and at least one of
`remote_region_name` or `remote_endpoint_url`. The referenced environment variables must be
set in the runtime environment; the default references expect
`QS_BACKUPS_REMOTE_ACCESS_KEY_ID` and `QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY`.
Raw private-remote credentials are never stored in `quickscale.yml`,
`.quickscale/state.yml`, or `BackupArtifact` rows.

## Public surface

The admin registers two models:

- `BackupPolicy` — read-only snapshot of the apply/settings-managed policy for retention,
  naming, target mode, and schedule metadata.
- `BackupArtifact` — backup history, checksum metadata, validation state, and download access.

### Django admin

- Inspect the effective backup policy snapshot and operator notices.
- Create a backup now.
- Validate selected artifacts when the local file is present.
- Download local artifacts through a staff-only admin view.
- Restore either a row-backed eligible artifact already present on disk or a staff-uploaded
  PostgreSQL custom dump from the `BackupPolicy` admin page, when the operator satisfies exact
  filename confirmation plus the environment gate.
- Admin create and restore dispatch run only outside the serving web process: the generated
  `start.sh` declares `QS_SERVING_PROCESS=1`, and both dispatches refuse before an artifact is
  claimed or a child starts. Run the CLI from a separate one-off operator job instead.
- Prune expired artifacts.
- Delete artifacts while removing private files first.
- No admin materialization path for remote-only artifacts: private remote offload only happens
  during backup creation when `target_mode` is `private_remote`, while admin uploads are
  quarantined restore inputs rather than an offload workflow.

## URLs

This module ships no URLs.

## Management commands

- `quickscale_backups_create` — create a private database backup artifact. `--trigger`
  takes `manual` (the default), `scheduled`, or the admin UI's `admin`. `--resume SNAPSHOT_ID`
  resumes an existing snapshot capture by snapshot id; a snapshot whose recorded media set is
  incomplete is refused so a resume never replaces a captured recovery point, and `--json` emits
  the structured capture report for automation. The report's `capture_outcome` is `full` for a
  complete snapshot or `dump-only` when the database dump survived a failed full snapshot; a
  dump-only run keeps and reports the readable dump's identifiers and exits nonzero, so a
  scheduler detects the failed recovery point.
- `quickscale_backups_dr_adapter_call` — thin CLI bridge to call DR adapter functions from
  within a Docker context; not for admin use. `--args-json` carries the adapter's keyword
  arguments as one JSON object (deprecated; piped stdin is preferred). `--dry-run` prints the
  resolved function name and keyword arguments without invoking the adapter.
- `quickscale_backups_pin` — set or clear a rollback pin on one stored backup snapshot.
  Setting a pin requires `--hours N` and `--reason TEXT`; `--clear` clears an active pin
  instead; `--json` emits the structured pin report. `--dry-run` reports the intended pin
  change without writing it.
- `quickscale_backups_prune` — delete expired backup files and mark their metadata as deleted,
  according to the active retention policy. The newest complete snapshot and the newest live
  artifact are always retained, even past `retention_days`. `--trigger` defaults to `manual`; `--trigger
  scheduled` refuses while the module is switched off, and `--trigger manual` / `--trigger
  admin` (the admin action) stay available. `--dry-run` reports the expired artifacts without
  deleting them.
- `quickscale_backups_record_verification` — record one plan or execute verification report
  for a backup snapshot. `--route`, `--phase` (`plan` or `execute`), `--status`, and
  `--payload-json` are required; `--json` emits the updated snapshot report.
- `quickscale_backups_report` — report one stored backup snapshot by its positional
  `snapshot_id`. `--sidecar-payload` includes one parsed sidecar payload in the `--json`
  output and may be supplied multiple times.
- `quickscale_backups_restore` — validate or execute a guarded restore for a backup artifact
  or snapshot. `--snapshot-id SNAPSHOT_ID` selects a stored snapshot; `--confirm` is required
  and must exactly match the backup filename or the supplied file basename; `--dry-run`
  validates without executing; `--local-only` forbids remote materialization, and
  `--allow-production` records explicit destructive-restore intent.
  `--source-lost SOURCE_DATABASE` acknowledges that the recorded source database is
  permanently lost by typing its exact recorded name; it skips the source read, applies the
  target's and every retained report's captured history, and warns which capture starts the
  unrecoverable window: the newest readable retained capture of that source when it is strictly
  newer than the restored capture, otherwise the restored capture. It is never implied by another
  flag. `--claim-started-at` is the internal background-dispatch claim identity and
  `--dispatch-pre-claim` carries the launcher's serialized pre-claim state for claim
  rollback after an admission refusal; validation,
  `--dry-run` and ordinary CLI invocations perform no restore lifecycle writes, while only a
  child whose exact persisted claim still matches the row records start and failure transitions.
- `quickscale_backups_sync_media` — dry-run or execute media sync for a stored backup
  snapshot. It copies the captured media set from the snapshot; a version 1 snapshot without
  captured media falls back to the live source and reports `"source": "live"`. `--dry-run`
  validates the captured files and checksums without copying objects; `--target-runtime-json`
  carries the target runtime settings as a JSON object, and `--json` emits the structured
  sync report. A real sync that copies only part of the planned files fails after printing
  its one report, names the missing paths and the target destination where the already
  copied files can be inspected before retrying; complete copies and `--dry-run` previews
  succeed. Through the `quickscale manage` wrapper a failed command's captured output is
  replayed on stderr, so automation that needs the parseable report on stdout invokes the
  command directly instead (for example `docker compose exec -T backend python manage.py
  quickscale_backups_sync_media <snapshot_id> --json`, with `-T` disabling TTY allocation),
  which keeps the one JSON report on stdout and the failure message on stderr.
- `quickscale_backups_validate` — validate checksum and local availability for a backup
  artifact by its positional `artifact_id`.

`quickscale_backups_validate` only accepts the recorded artifact id; it does not accept a file
path and does not use `--confirm`. Only restore uses `--confirm`, which must exactly match the
backup filename or the supplied file basename.

`quickscale_backups_restore` requires exactly one restore source: either the positional
`artifact_id` or `--snapshot-id SNAPSHOT_ID`. A restore unions the purge history captured by
the restored artifact and by every retained report of the same recorded source, so restoring
an older point keeps purges recorded only in newer captures; an unreadable retained report
refuses. A cross-database restore normally requires the
read-only `QS_BACKUPS_SOURCE_DB_URL` declaration; when the source is permanently lost,
`--source-lost SOURCE_DATABASE` records the acknowledgement instead and the restored
artifact's `metadata_json` carries `source_lost_acknowledgement`. The guarded restore surfaces
include the `BackupPolicy` admin for row-backed local artifacts already present on disk or a
staff-uploaded PostgreSQL custom dump, and the CLI entrypoint for a stored artifact id or a
snapshot id. `--file PATH` stays a declared option, but an operator-supplied `--file` restore
records no capture identity and is always refused. JSON artifacts remain export-only and are
not a supported restore input for generated PostgreSQL projects.

```bash
python manage.py quickscale_backups_create
python manage.py quickscale_backups_create --trigger scheduled
python manage.py quickscale_backups_validate 12
python manage.py quickscale_backups_prune
python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump --dry-run
python manage.py quickscale_backups_restore --snapshot-id snap-restore-123 --confirm BACKUP_FILENAME.dump --dry-run
```

Production-style restores, including the `BackupPolicy` admin action, require an explicit
environment gate:

```bash
export QS_BACKUPS_ALLOW_RESTORE=true
python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump
python manage.py quickscale_backups_restore --snapshot-id snap-restore-123 --confirm BACKUP_FILENAME.dump
```

With a generated Docker project, the `quickscale manage` wrapper runs the same commands inside
the backend container, and paths are resolved there (typically
`/app/.quickscale/backups/...`). For an actual restore outside local `DEBUG` mode,
`quickscale manage` does not inject extra environment variables into `docker exec`; set the
guard explicitly inside the container:

```bash
quickscale shell -c 'QS_BACKUPS_ALLOW_RESTORE=true python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump'
```

## Operations

Recommended workflow:

1. Run `quickscale plan myapp --configure-modules` for a new project, or
   `quickscale plan --add --configure-modules` / `quickscale plan --reconfigure --configure-modules`
   for an existing project.
2. Select `backups` in the module list.
3. Choose local-only backups or provide private remote-offload settings.
4. Review the generated `modules.backups` block in `quickscale.yml`.
5. Populate the named environment variables in your shell, container, or platform secret
   manager.
6. Run `quickscale apply`.

Guardrails:

- Backup artifacts are private operational files, not media assets; the module never generates
  public download URLs and never uses `public_base_url`.
- JSON artifacts are export-only for generated PostgreSQL projects; do not treat them as
  disaster-recovery backups.
- Admin download and validate only operate when the local artifact file is present. Validation
  records its status only while the row still matches the pre-validation status and restore claim
  it observed, preserving an active restore claim and refusing a stale status write.
- Scheduled execution is command-driven only. Run `quickscale_backups_create --trigger
  scheduled` and `quickscale_backups_prune --trigger scheduled` on the declared `schedule` (default
  `0 2 * * *`) so artifacts past `retention_days` do not accumulate; the module ships no
  scheduler, so the operator's cron or platform scheduler runs both. A remote-only point whose
  completeness cannot be proven from local copies is retained until it is repaired or proven, so
  those points can accumulate despite correct scheduling; see the retention rules in
  [Railway operations](../../docs/deployment/railway-operations.md#backup-catalog-maintenance-boundary).
  While the module is switched
  off, those scheduled runs refuse with `QS_BACKUPS_ENABLED` named; the admin action and
  `--trigger manual` runs stay available.
- A capture whose full snapshot fails after its dump keeps the readable dump and reports
  `capture_outcome: dump-only`; `quickscale_backups_create` and `quickscale dr capture` both exit
  nonzero for that outcome and report only a safe failure stage, never raw exception text. A
  post-capture catalog write failure keeps the committed `ready`/`full` report state when the
  snapshot became ready, exits nonzero with a safe stage, and reports a dump whose artifact row
  was not written as `failed` with its filename and path and no artifact id. `--resume
  <snapshot_id>` retries an eligible snapshot; a damaged recorded media set or a missing original
  dump requires a fresh capture, and treat the point as complete only after a `full` result.
- Destructive restore execution is guarded. BackupPolicy-admin restore accepts either a
  row-backed eligible artifact already present on disk or a staff-uploaded PostgreSQL custom
  dump that first resolves through quarantined trusted-match validation; it never materializes
  remote-only artifacts and requires exact filename confirmation plus the existing environment
  gate. The background dispatch runs in autocommit only: it refuses inside an enclosing
  transaction, so the claim commits before the catalog boundary releases (the
  [backup catalog maintenance boundary](../../docs/deployment/railway-operations.md#backup-catalog-maintenance-boundary)
  contract), and a spawn failure is logged and rolls the claim back to its prior recoverable
  state.
- A PostgreSQL restore runs as one `pg_restore --single-transaction`; stop application writes
  for the maintenance window before executing it. A successful restore re-records the restored
  backup's artifact and snapshot rows in the restored database, and a metadata failure fails the
  command visibly instead of reporting a clean restore. The restore holds a dedicated advisory
  lock, so a second restore waits or fails instead of replacing the database concurrently; when
  the restore completed and only the lock release failed, the command reports success with its
  existing warnings plus a `lifecycle_lock_release_failed` warning, and the restore must not be
  re-run.
- Prune, rollback pin/unpin, restore-source use and direct artifact deletion share the
  catalog-maintenance boundary with purge and media sync: the existing PostgreSQL session advisory
  lock in the catalog database, keyed by the catalog database name under the `quickscale.lifecycle`
  namespace and taken from the default catalog connection settings. A pinned recovery point that
  wins the boundary survives cleanup and a losing operation is refused with no change; a
  cross-target restore with a reachable declared source also holds that source catalog's boundary.
  A missing or ambiguous catalog identity, a malformed or partial recorded source identity, or a
  source declaration or lost-source acknowledgement that does not match refuses before destructive
  work, before source archive bytes are read and before claim metadata is written. Direct deletion is owner-only: it refuses an artifact whose recorded source catalog differs from this catalog before any tombstone or storage effect, even when the foreign source lease is available, and the artifact must be deleted from the owning catalog; prune leaves foreign-owned expired points
  to the owning catalog instead of expiring shared storage from local retention state. An
  unlinked snapshot with storage refuses, except a failed-preparation snapshot whose retained root holds an uncataloged dump, which prune skips before preflight while other candidates continue; prune and bulk deletion otherwise preflight every owner before the first deletion. See the capture and prune rules in the
  [implementation contract](../../docs/technical/implementation_contract.md). Admin upload staging writes
  only a private temporary copy before admission; trusted resolution, publication and claim happen
  under the shared admission, with the parent lease released before child launch, a busy child
  restoring the exact parent pre-claim state by claim match, and a release-only failure rolling the
  claim back to the atomic before-image. The repository's `docs/deployment/railway-operations.md`
  carries the entry-point handoff and the rehearsal command
  (`make test-integration MODULE=backups K=maintenance_rehearsal`).
- The QuickScale repository's `docs/deployment/railway-operations.md` carries the M5
  exclusive-maintenance procedure — target and rollback-point verification, writer drain,
  suspended retention, retry refusal and resume. Use the module commands and guards it names;
  this README describes their behavior, not the operator sequence.
- Media sync restores the captured set, not live media: a missing or changed captured file blocks
  the sync, and only a version 1 snapshot reads live media. Dry-run checks the captured checksums
  before any copy. Execution to a local target stages each replacement beside its destination in
  the same directory (it needs write access there and temporary space for one staged file), and a
  failed copy leaves the previous file in place; dry-run verifies the checksums and plan but does
  not prove those write prerequisites. A local-to-local copy also preserves the existing file's
  mode, ownership, and supported access metadata, or refuses the publish when ownership cannot be
  preserved. A local-to-local destination symlink is followed only to a referent inside the media
  root (the referent is replaced and the alias kept); a symlink escaping the media root refuses
  before any write. An S3-to-local copy applies the existing file's mode (or the umask default for
  a new file) without copying ownership or destination access metadata.
- A restore of a version 1 artifact still succeeds as a database-only recovery point and reports
  `media_not_captured`; restore that backup's media from a separate media backup.
- A resume never replaces a recorded captured media set: a damaged capture is refused with
  guidance to capture a new snapshot, while an interrupted capture that never recorded a
  completed set remains resumable.
- A resume continues a snapshot only after its authoritative dump artifact was recorded. A
  dump left by an interrupted pre-artifact capture is refused with guidance to capture a new
  snapshot, because its captured migration identity cannot be proven.
- A capture refuses while any installed migration is unapplied: run
  `quickscale manage migrate` locally or `./predeploy.sh` on a deployment, then capture again.
  The refusal happens before the dump, so no artifact is created.
- Restore compatibility uses the recorded migration content identity, not a version label:
  every capture records the SHA-256 hashes of each installed module's applied migration files,
  and a restore refuses a backup whose recorded migration file is missing or has changed
  content — naming each differing module migration — before `pg_restore` runs, as well as a
  source that records no identity at all. A backup whose recorded files are still installed
  byte-identical restores; a fully migrated capture that later falls behind newer installed
  migrations restores and migrates forward through the DR snapshot route, while the direct
  restore surfaces refuse it because they do not run migrations. That forward migration runs as
  a fresh privileged command bound to the restored database, and the post-restore system check
  still runs under the restricted serving role. The DR snapshot route compares
  the identity recorded with the snapshot's authoritative dump, so a resumed snapshot is judged
  by the dump it restores rather than by recaptured sidecars.
- Repo-relative `local_directory` values are added to `.gitignore` during `quickscale apply`;
  absolute paths are left to operator-managed ignore policy.
- Already-generated projects do not get Docker/CI/E2E PostgreSQL 18 tooling rewrites from
  `quickscale apply`; adopt those manually if they predate the follow-up. Fresh generations
  pick up template-side changes automatically.

Limitations:

- Admin download and validate only work when the local file is present; admin restore also
  accepts a quarantined uploaded dump that must resolve to trusted recorded artifact metadata.
- Operator-supplied filesystem-path restore stays a declared CLI option, but it is always
  refused because a file source records no capture identity; the admin restore surface accepts a
  file upload instead of an arbitrary server path.
- Scheduler orchestration remains external to the module.
- A private-remote-only snapshot must be materialized locally before media sync reads its
  captured set; only the dump has an on-demand remote materialization path.
- Additional at-rest encryption is deferred: it would add key-management and restore-UX scope.

## Extending

### What QuickScale owns

The module package under `modules/backups/` — models, migrations, admin, management commands,
and validation/restore entrypoints — its manifest options, its registration of core's
backup-persistence port, and the managed wiring `quickscale apply` writes
(`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

`quickscale.yml` values for the options above, the backup destination and retention policy
operators choose, the privileged `DATABASE_URL`/`QS_BACKUPS_DB_URL` deployment
secret, the external scheduler, and every project-owned app's migrations and media.

### Update-safe customizations

Change option values, invoke the documented commands from cron or a platform scheduler, and let
project-app migrations and media participate through their ordinary files; a capture records
them automatically. Project-owned media paths and `MEDIA_ROOT` stay project configuration.

### Structured extension points

`quickscale_backups_dr_adapter_call` is the CLI bridge for core's DR engine, and the module
registers that engine's persistence port from `ready()`. A project app joins backup identity by
shipping ordinary migrations and placing its media under the project's media root; there is no
per-artifact plugin registry or custom backup format to implement. The manifest's `settings`
options are the configuration surface.

### Upgrade expectations

The artifact format is versioned: a version 2 artifact carries the captured media set, and a
version 1 artifact still restores as a database-only recovery point with an explicit warning.
Tier 1 settings, commands, and the persistence port survive normal module updates. Never edit
`modules/backups/`: `quickscale update` refuses a local edit unless `--allow-local-changes`,
and managed wiring is regenerated.
