# Railway Operations

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [config as code](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

## PostgreSQL 18 Backups Contract On Railway

- QuickScale-generated Railway deployments provision PostgreSQL 18, and the backups follow-up defines PostgreSQL 18 custom dumps as the real backup/restore path for generated Railway projects.
- JSON artifacts are export-only; do not treat them as a restore surface for Railway PostgreSQL deployments.
- Admin download and validate stay local-file-only.
- The BackupPolicy admin page exposes a guarded restore action only for row-backed local artifacts already present on disk and only outside the serving web process; the generated Railway service declares `QS_SERVING_PROCESS=1`, so its admin create and restore dispatch refuse. Exact filename confirmation and the existing environment gate remain required, admin restore never materializes remote-only artifacts, and production recovery uses the CLI from a separate one-off job; CLI restore keeps its existing syntax.
- Capture refuses while the database has an unapplied migration; run `./predeploy.sh` on a deployment (or `quickscale manage migrate` locally), then capture again. The refusal happens before the dump, so no artifact is created.
- `quickscale apply` does not rewrite user-owned Docker, CI, or E2E files in already-generated projects. Older projects adopt the PostgreSQL 18 tooling from the current Docker, CI and E2E templates manually.

## Database Purge History

The database purge history is the sole authority for completed organization
purges. A purge writes its history row in the same transaction as the deletion,
every QuickScale PostgreSQL dump excludes that table, and each capture records
the source database's identity and current history in the artifact metadata. A
restore reads the target's table, the restored artifact's history, the captured
history of every retained report of the same source and, for a copy, the source
database's current history, and re-applies the union inside the
target-database advisory lock, so a recovery point captured before a purge
restores without resurrecting the organization.

- Run the purge, capture and restore under a role that can write and read the
  registered history table.
- A media sync refuses a recovery point at or before a completed purge or its
  recorded file-effects completion because it does not re-apply recorded purges;
  a row with no effects completion is unproven.
- A live organization tombstone with no history row refuses both recovery paths
  until the missing history is supplied.
- The file purge journal and `QS_PURGE_AUTHORITY_DIRECTORY` are retired.
  Before starting the updated release, remove both retired names from the
  process environment and `.env` while keeping the journal path and volume.
  Update, run `quickscale_orgs_import_journal_history --directory <journal path>`
  once (add `--dry-run` first to see the counts), adopt the current production
  settings, and unmount the volume. A leftover name fails the generated
  settings at startup.

### Interrupted or failed restore

A restore writes the replay-pending marker immediately before the destructive `pg_restore` and
clears it only after every recorded purge is re-applied. A validation-only `pg_restore --list`
that fails writes no marker for that attempt and leaves any existing marker untouched. The marker
is the durable signal for every outcome:

- **Rolled back.** The server aborts the transaction (a dump error or a failed statement) and
  `pg_restore` exits non-zero. `--single-transaction` undoes the archive application, but the
  marker and any source-history rows written before it remain committed, and the command stops
  before it can clear them.
- **Ambiguous commit.** The connection drops as the transaction commits and the acknowledgement is
  lost, so `pg_restore` also exits non-zero, but the database may have been replaced.
- **Committed, then stopped.** The process dies after `pg_restore` committed and before the
  re-application finishes. The database is replaced and a purged organization can be live again.
- **Committed, replay failed.** The database is replaced and the re-application or an earlier
  post-restore step fails; the marker stays set.

`--single-transaction` gives atomicity, not proof of the outcome, and the non-zero exit is not
recorded durably. The completed-restore metadata is written only after the re-application and
marker clearance succeed, so it does not separate these outcomes either. The absence of
`quickscale_orgs.E006` is not proof of a rollback: a committed restore can contain no live purged
organization, and a cross-database restore writes the source's history rows before `pg_restore`,
so `E006` can fire even when the target was not replaced.

The restore records additive per-attempt evidence and a target-database commit probe before
`pg_restore`. The probe is a migration-recorder row that the archive's single transaction replaces
only when it commits, so a surviving probe from a recorded attempt proves that attempt did not
commit. The archive must carry the exact schema-qualified migration-recorder definition; otherwise
the report marks the probe unsupported and the marker stays. An unsupported probe blocks
`--clear`, not necessarily a full retry, so follow the report's next-step guidance. Each retry is
a separate evidence row. Run `quickscale_orgs_reconcile_restore` with no arguments for a read-only
report of the marker, the attempt chain, the probe, the recorded history and E006; it names every
blocker and prints the exact `--clear --attempt-id <uuid>` action only when the latest attempt is a
terminal `rolled_back`, its probe survives, every earlier attempt in the chain is resolved
(`rolled_back`, `completed`, `not_started` or `superseded`), the recorded history is unchanged and
E006 is clear. The clear takes the target lifecycle
lease, rechecks the chain and history, and removes the marker and probes atomically. An ambiguous
or committed attempt, an unconfirmed or unreadable probe, a stale attempt, a concurrent lifecycle
operation, a live purged organization or an unreconciled cross-database history refuses and
preserves every purge record. When the command refuses, read its blockers before repeating the
restore: retry against the same target only when the report names the retry as the next step. A
fully successful retry under the lifecycle lease supersedes every earlier attempt that finished as
`committed` or `unknown` and started before it, recording it `superseded` by the completing attempt
before clearing the marker. An unfinished attempt (its runner is not fenced by the lease), a
late-skewed attempt, a lost lease or a competing restore keeps the earlier evidence and the marker;
an unresolved copy keeps the marker and deployment blocked until source identity is bound. Restore records the marker and
finalizes the replay on the original
PostgreSQL lock session. If that backend dies before the finalization commits, the marker and
attempt evidence remain unchanged and E005 still blocks deployment. This does not fence
`pg_restore` or replay effects on other connections; that remains the open
`dr-advisory-lock-loss-unfenced` watch. A committed restore
can replace the catalog row an artifact-ID retry looks up. When that
row is gone, restore the dump through the saved report as described under
[Restoring without a catalog row](#restoring-without-a-catalog-row). Keep the dump and its JSON
snapshot report outside the database. Do not delete the marker or the history row by hand.

The lifecycle lease that holds the marker, the re-application and the clearance is the target
database's; a purge or restore on another database is not serialized by it. A restore that
completed has already cleared its marker, so its post-restore system check runs after clearance:
a failure there is reported as an error and does not re-arm `E005`.

### Backup cadence and post-purge captures

The purge command records its history but does not start a capture. Choose the
scheduled capture interval from the data loss the project accepts, and take an
event-driven capture after every completed organization purge on a deployed
project: that capture is the first recovery point whose own history carries the
purge.

Take and verify the post-purge capture with the existing capture workflow:

1. Open a shell inside the exact service and environment that completed the
   purge: `railway ssh --service <service> --environment <environment>`. In
   that shell, run `python manage.py quickscale_backups_create --json`. Capture
   refuses while a migration is unapplied, so run `./predeploy.sh` against that
   deployment first. Point the backup policy at the private remote store or a
   mounted volume: container disk is not durable.
2. Read the returned snapshot report: `status` must be `ready`, and the
   authoritative dump's `source_purge_history` must list the completed purge.
3. In the same shell, run `python manage.py quickscale_backups_validate
   <artifact_id>` while the captured file is still local, and keep the report
   with the recovery point. Locally, run the same two `manage.py` commands with
   `quickscale manage`.

Keep that recovery point until a later capture records the same purge: it is
the retained evidence a later restore uses when the source database is gone.

## Disaster Recovery and Environment Promotion Workflows

QuickScale exposes a route-aware DR surface on top of the backups module:

```bash
quickscale dr capture
quickscale dr plan
quickscale dr execute
quickscale dr report
```

The supported public route labels are:

```text
local-to-railway-develop
railway-develop-to-railway-production
railway-production-to-railway-develop
```

### Promotion vs recovery

- `local-to-railway-develop` and `railway-develop-to-railway-production` are environment-promotion routes.
- `railway-production-to-railway-develop` is the disaster-recovery / rehearsal route.
- QuickScale uses the same stored-snapshot contract for both, but operators should keep rollback approval, smoke validation, and live cutover decisions specific to the route they are running.

### Copying a production database to staging or local

A copy is a restore into a different database. It uses the same stored snapshot
and restore command as an in-place restore, with one extra declaration:

1. Capture the source database with `quickscale_backups_create` or
   `quickscale dr capture`.
2. Make the recovery point available to the target restore the same way the
   route does: `quickscale dr execute --route
   railway-production-to-railway-develop` with `--database`, or an artifact
   row or snapshot report restored in the target environment. The snapshot
   report carries the dump's captured source identity and purge history.
3. In the process that runs the restore, set `QS_BACKUPS_SOURCE_DB_URL` to a
   read-only PostgreSQL login for the source database. The URL must name the
   database, and the host and port, that the artifact recorded;
   `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` allows a documented proxy alias for that
   declared source connection. A same-name database at a different host is
   still a different database and needs the declaration. The role needs SELECT
   on the registered purge-history tables and no write privilege.
4. Run the restore. The engine opens the declared connection in a read-only
   session, reads the source's current purge history, and applies the union of
   the target's, the restored artifact's, every retained report's and the
   source's records after `pg_restore`.
5. Unset `QS_BACKUPS_SOURCE_DB_URL` after the copy.

The restore refuses before replacing the target database when the artifact
records no source identity or captured history, when a retained report of the
same source is unreadable, when the declared source names another database,
when the source connection is unreachable or unreadable (unless the restore
carries the source-lost acknowledgement below), or when the source has no
reachable registered purge-history table. The source
connection is only read, and it must install the same history-producing
modules as the target. A same-database restore ignores the declaration, and
media sync does not use it.

### Restoring after the source database is lost

A lost source database cannot be read, so a copy restore refuses while the
artifact records a different source database and no read-only connection is
declared. When the loss is known and accepted, restore with an explicit
acknowledgement that names the source database the artifact records:

```bash
python manage.py quickscale_backups_restore <artifact_id> \
  --confirm <BACKUP_FILENAME.dump> --source-lost <source_database>
```

On the DR surface, pass the same value with the database surface:

```bash
quickscale dr execute \
  --route railway-production-to-railway-develop \
  --snapshot-id <snapshot_id> \
  --source-service <source_service> \
  --target-service <target_service> \
  --database \
  --source-lost <source_database> \
  --rollback-pin-hours 24 \
  --rollback-pin-reason "database-loss recovery"
```

The value must exactly match the `name` in the artifact's recorded
`source_database_identity`; any other value refuses. A report whose recorded source database is
the restoring target itself is an in-place restore: pass no `--source-lost` value, because the
acknowledgement names a different, lost source. The acknowledgement is never implied by
`--allow-production`, `--yes` or another flag. It skips the
source read even if `QS_BACKUPS_SOURCE_DB_URL` is still declared, applies the
target's and every retained report's purge history, and the restore report
names the window it cannot cover. When the target retains a readable same-source
capture that is strictly newer than the restored one, the window starts at that
newest retained capture (the report names its time and snapshot); when no
readable same-source retained capture is newer, including a target with no
same-source catalog such as a replacement database, the window starts at the
restored capture. Purges completed on the source after that point cannot be
re-applied; verify them before serving the restored database. A
pre-feature artifact with no recorded source identity still refuses, because it
cannot prove which recorded purges its recovery point predates. The backups
command records the acknowledgement, the window start, and whether the window
came from the retained catalog or the restored capture in the restored
artifact's `source_lost_acknowledgement` metadata, and the DR execute report
stores the same warning and details in the snapshot's promotion-verification
record.

Both examples above restore from the database the restoring process connects
to, and that same database holds the backup catalog: the artifact row or
snapshot report must already exist there. The management command uses its
configured database. The routed `dr execute` command fetches the report and
runs the database restore through the local backend container, so its catalog
and restore target are that backend's configured database; the route's service
flags do not override the database connection. Point the restoring backend at
the target database, or run the restore inside the target deployment (for a
Railway target, `railway ssh --service <service> ...`), so the catalog and the
restore target are the same replacement database. A replacement target created
after a total database loss has no catalog rows. Keep the dump and its JSON
snapshot report (`quickscale_backups_report <snapshot_id> --json`) outside the
lost database. The replacement-target path exercises the DR engine's
saved-report restore, which passes that report to the
`execute_database_restore` adapter with `source_lost_confirmation` set to the
recorded source name; the row-backed commands above are not that path. That
restore applies the saved report's captured history and the target's catalog,
so a newer report kept beside an older dump does not enter the replay union
unless it reaches the restore as a retained catalog report. When the backup
catalog itself must survive a database loss, restore the platform volume
backup, which carries the catalog and the history table together.

### Restoring without a catalog row

A database restore can replace the catalog row an artifact-ID retry looks up. The saved report —
the dump's JSON report kept outside the database — carries the dump's captured source identity and
purge history, so restore it through the DR engine's `execute_database_restore` adapter and its
`snapshot_report` input instead of an artifact ID. The report records the dump's original path, so
the restoring process must see the dump at that path. The report carries the source identity and
history, not restore authorization; run it through the guarded bridge
(`quickscale_backups_dr_adapter_call execute_database_restore`, or the `quickscale dr execute`
route), which supplies the destructive-restore permission from the module's operator gate.

- **Same database.** The report's recorded source is the restoring target: pass no
  `source_lost_confirmation`; the engine treats it as an in-place restore, applies the report's
  captured history, and refuses any acknowledgement.
- **Reachable different source.** Declare the read-only source connection in
  `QS_BACKUPS_SOURCE_DB_URL` as described above; the engine reads the source's current history.
- **Lost different source.** Pass the exact source database name the report records. The engine
  compares it with the recorded source identity, so a replacement target that happens to share
  that name still passes the recorded name.

### Service targeting rules

- Railway-backed source routes require `--source-service`
- Railway-backed target routes require `--target-service`
- Use `--source-railway-environment` and `--target-railway-environment` only when you need to override Railway's default environment selection for a service
- QuickScale does not guess develop or production service names for DR operations

Resume an interrupted capture on the same stored snapshot:

```bash
quickscale dr capture \
  --route railway-develop-to-railway-production \
  --source-service myapp-develop \
  --resume <snapshot_id>
```

A resume continues a snapshot whose authoritative dump artifact was already recorded; a dump left by an interrupted pre-artifact capture is refused, so capture a new snapshot.

Example plan from Railway develop into Railway production:

```bash
quickscale dr plan \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production
```

Example execute for a production cutover:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --database \
  --media \
  --env-vars \
  --rollback-pin-hours 24 \
  --rollback-pin-reason "pre-production cutover"
```

Resume a partial execute from the latest stored verification record for the same route and snapshot:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --resume
```

### Operational model

- DR commands drive Django work through `manage.py` inside the local backend container
- Railway variables are fetched per service for the env-var and media surfaces; the database surface runs against the local backend container's configured database
- Database restore, media sync, and env-var sync are separate surfaces; choose them explicitly during `execute`
- A DR snapshot restore runs its forward migration as a fresh privileged command bound to the restored target; the post-restore system check stays on the restricted serving connection
- Media sync is source-side and follows the stored media manifest rather than turning media into a second restore path; a routed media sync takes its lifecycle lock on the target service's database URL when the target variables provide one, so a private-only target database refuses the sync instead of locking the source database
- Environment-variable sync is conservative: only portable variables are copied automatically, while provider-owned, target-owned, and sensitive keys are reported as manual actions
- `quickscale dr execute --resume` uses the latest stored execute record for the same route and `snapshot_id` to skip completed work and retry only incomplete, failed, partial, or manual-required surfaces
- Verification reports for `plan` and `execute` are stored per snapshot and can be reviewed with `quickscale dr report`

### Media and env-var expectations

- Do not rely on Railway container disk as durable media storage
- Railway-target `--media` requires the `storage` module with external object storage on the source and target sides; do not treat Railway container disk as a durable source or target
- For production media migrations, use the `storage` module with external object storage and let `quickscale dr execute --media` copy through the runtime seam
- Raw secret values are never written into snapshot sidecars; env-var manifests store names only

## Media Storage on Railway

Railway container disk should not be treated as durable production media storage.
If your project needs persistent uploaded files such as blog images, configure the
`storage` module to use external object storage.

### Recommended production split

- **Static assets** (`static/`, React build output, CSS, JS, icons): keep using
  WhiteNoise / `staticfiles`
- **Media uploads** (blog images, featured images, other Django-managed uploads):
  use the `storage` module with S3-compatible storage and `public_base_url`

### Recommended `storage` module config

```yaml
modules:
  storage:
    backend: s3
    media_url: /media/
    public_base_url: https://cdn.example.com
    bucket_name: your-media-bucket
    endpoint_url: ""
    region_name: eu-west-1
    access_key_id_env_var: AWS_ACCESS_KEY_ID
    secret_access_key_env_var: AWS_SECRET_ACCESS_KEY
    default_acl: ""
    querystring_auth: false
```

Apply the config with:

```bash
quickscale apply
```

If you added `storage` through `quickscale plan`, edit `quickscale.yml` after the
planner step and put these values under `modules.storage` before running
`quickscale apply`.

Prefer `quickscale plan --configure-modules` when you want the planner to capture
the storage backend and CDN values interactively.

For helper-backed CloudFront consistency, point the CloudFront distribution at your
S3-compatible media origin and use:

- `public_base_url: https://cdn.example.com`

`public_base_url` is the canonical media host for helper-built URLs, including
blog API responses, public featured-image rendering, and generated thumbnails.
Leave it blank only for local development, where QuickScale falls back to
`MEDIA_URL` behavior.

### Credential environment variables

Only the actual credential values need to be set as Railway environment
variables. The storage module reads these at runtime through the env-var
names configured in `quickscale.yml`:

- `AWS_ACCESS_KEY_ID` — your real access key (the default value for
  `access_key_id_env_var`)
- `AWS_SECRET_ACCESS_KEY` — your real secret key (the default value for
  `secret_access_key_env_var`)

All other storage settings (`backend`, `public_base_url`, `bucket_name`,
`endpoint_url`, `region_name`, `default_acl`, `querystring_auth`) are
configured in `quickscale.yml` under `modules.storage` and applied with
`quickscale apply`. Do not set them as Railway environment variables.

### Local, staging, and production guidance

- **Local development:** keep `backend: local`, keep `public_base_url` blank, and
  use the default `/media/` path.
- **Staging:** use the same backend family as production when validating uploads,
  but point `public_base_url` at the staging CDN/media host so rendered URLs stay
  environment-specific without changing stored keys.
- **Production:** treat Railway disk as ephemeral and store all durable uploads in
  external object storage.

### CDN cache guidance

QuickScale storage helpers generate immutable-style filenames for uploaded media.
Keep `querystring_auth: false` for public assets so CDN caches can serve those
stable URLs efficiently without signature churn.

### Migrating an existing local-media project

1. Add the `storage` module if it is not already enabled.
2. Configure S3 or R2 credentials and set `public_base_url` to the final public
   media host.
3. Re-run `quickscale apply`.
4. Copy existing local media objects into the target bucket using your preferred
   storage sync process.
5. Validate blog upload and rendered media URLs in staging before production cutover.

### Troubleshooting

- **Missing credentials:** verify bucket and credential variables are present in
  Railway and match the selected backend.
- **Broken public URLs:** confirm `public_base_url` matches the public CDN/media
  host, including any required path prefix.
- **Uploads work locally but not on Railway:** confirm the project is not relying
  on Railway container disk for persistent media.
- **Unexpected signed URLs:** ensure `querystring_auth` is disabled for public media.

### What this covers

- Blog post uploaded images
- Blog featured images stored as Django media
- Other CMS-style uploaded files stored through Django's default media storage

### What this does not cover

- WhiteNoise-served static assets
- React/theme build artifacts
- Files under `static/`

Use a separate static CDN strategy only if you explicitly want CDN-backed static
asset delivery. The `storage` module is currently focused on **media**, not
**staticfiles**.
