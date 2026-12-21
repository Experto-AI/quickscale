# Railway Operations

> Railway guides: [deploy](railway.md) · [operations](railway-operations.md) · [service settings](railway-config-as-code.md) · [troubleshooting](railway-troubleshooting.md)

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
is the durable signal for every outcome. While it is set, an orgs-enabled serving process answers
`503` with a maintenance page to its pages and to `/ready/` (and to any request whose marker state
cannot be read), keeps `/healthcheck/` independent, and resumes serving on the next request after
the marker clears — admission does not replace the deploy gate or the exclusive-maintenance drain
below:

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
can replace the catalog row an artifact-ID retry looks up, or rewind it to the row the dump
contains — a snapshot row with no authoritative dump linked. When the snapshot row is absent
from the target catalog, restore the dump through the saved report as described under
[Restoring without a catalog row](#restoring-without-a-catalog-row). When the snapshot row is
present but its dump is not linked, the saved-report route does not apply: keep deployment
blocked, run `quickscale_orgs_reconcile_restore` where the orgs module is installed (on a
Backups-only deployment there is no such command — keep deployment blocked and escalate to
the rollback owner instead), and follow the manual next step its report names before any
retry. A clean replay report does not prove the catalog relinked: when the
marker is already clear but the snapshot remains unlinked, reconciliation names no next step —
stop, keep deployment blocked, and escalate to the rollback owner instead of retrying from
that report. Reconciliation retry advice covers the replay marker and attempt chain only; it
does not prove this catalog can admit the selected source, so a retry that refuses with the
same unlinked-dump refusal stops there — escalate instead of retrying again. Keep the dump and its JSON
snapshot report outside the database. Do not delete the marker or the history row by hand.

The lifecycle lease that holds the marker, the re-application and the clearance is the target
database's; a purge or restore on another database is not serialized by it. Backup catalog
maintenance (prune, pin/unpin, restore-source use and direct artifact deletion) takes that same
boundary on the catalog database; see [Backup catalog maintenance
boundary](#backup-catalog-maintenance-boundary). A restore that
completed has already cleared its marker, so its post-restore system check runs after clearance:
a failure there is reported on the completed restore as a `post_restore_check_failed`
warning — the database was replaced, so do not re-run the restore — and does not re-arm
`E005`.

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
2. Read the returned snapshot report: `status` must be `ready`, its `capture_outcome` must be
   `full`, and the authoritative dump's `source_purge_history` must list the completed purge. A
   `dump-only` outcome means the dump survived a failed full snapshot; the command prints its
   identifiers and exits nonzero. `quickscale_backups_create --resume <snapshot_id>` retries only
   an eligible snapshot: a damaged recorded media set or a missing original dump requires a fresh
   capture, and treat the point as complete only after a `full` result.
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
   still a different database and needs the declaration. The role needs SELECT on the registered purge-history and recorded-purge tables and on `quickscale_backups_backupsnapshot` and `quickscale_backups_backupartifact` (the owner-liveness proof reads the matching point's status there), and no write privilege.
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
`source_database_identity`; any other value refuses. The acknowledgement checks that recorded name
only; it is not evidence that the source is gone, so independently verify the permanent loss before
using it, because the restore skips contacting the source and takes no source catalog lease. A report whose recorded source database is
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
history, not restore authorization; run it through the direct guarded bridge
(`quickscale_backups_dr_adapter_call execute_database_restore`), which supplies the
destructive-restore permission from the module's operator gate. The routed `quickscale dr
execute` needs the snapshot report to resolve from the target catalog, so it is not the
no-catalog path. This route applies only when the snapshot row is absent from the target
catalog. A snapshot row that survives without its authoritative dump linked is a different
state with two causes, and the refusal's own guidance separates them. If the capture never
finished linking and no restore ran, capture a fresh recovery point — there is no marker
to reconcile and nothing to escalate. If a restore already replaced the database and
rewound the catalog, the saved report does not bypass the refusal: keep deployment blocked
until `quickscale_orgs_reconcile_restore` names the next step (on a Backups-only deployment
without the orgs module there is no such command — keep deployment blocked and escalate to
the rollback owner); when it names none because the replay marker already cleared, a clean
replay report does not prove a relink — stop and
escalate to the rollback owner. A retry instruction from reconciliation does not prove this
catalog can admit the source; a retry refusing the same way stops and escalates instead of
looping.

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

Resume a partial execute from the latest stored verification record for the same snapshot, route, source and target:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --resume
```

`--resume` requires the recorded Railway route identity to match the current run: the same source and target services and the same Railway environments. Matching route identity does not prove the database destination the earlier restore used; the backend container's configured database determines the restore connection. A completed media surface also requires the recorded object-store destination (backend, bucket, effective endpoint and object-key location as the transfer resolves them) to match the destination a fresh dry run resolves now; a repointed bucket refuses the resume instead of crediting the new store with the old copy. An explicit `--source-railway-environment` or `--target-railway-environment` value records that environment; omitting the flag records the environment linked at execution time, resolved when the command builds its context. A receipt recorded for a different snapshot, route, source or target, or a receipt from before effective environments were recorded, refuses `--resume` before any surface or rollback-pin effect. Reconcile a refused receipt by checking the current target state by hand and starting a fresh `dr execute` without `--resume` for the deliberately selected surfaces; a completed database restore is never repeated blindly from a refused receipt.

### Operational model

- DR commands drive Django work through `manage.py` inside the local backend container
- Railway variables are fetched per service for the env-var and media surfaces; the database surface runs against the local backend container's configured database
- Database restore, media sync, and env-var sync are separate surfaces; choose them explicitly during `execute`
- A DR snapshot restore runs its forward migration as a fresh privileged command bound to the restored target; the post-restore system check stays on the restricted serving connection
- Media sync is source-side and follows the stored media manifest rather than turning media into a second restore path; a routed media sync takes its lifecycle lock on the target service's database URL when the target variables provide one, so a private-only target database refuses the sync instead of locking the source database
- Environment-variable sync is conservative: only portable variables are copied automatically, while provider-owned, target-owned, and sensitive keys are reported as manual actions
- `quickscale dr execute --resume` uses the latest stored execute record for the same snapshot, route, source and target to skip completed work and retry only incomplete, failed, partial, or manual-required surfaces; a receipt whose snapshot, route, source or target does not match the current run refuses the resume before any effect; an env surface recorded `completed` while still listing unresolved conflicts or manual requirements counts as manual-required follow-up instead of completed work; do-not-rerun manual database evidence skips like completed work, and a stale receipt whose carried database evidence predates the dump's `restored_at` in the current catalog (or that never selected the database surface while the dump stands restored) refuses the database surface rather than repeating the replacement
- `quickscale dr execute` stores and prints the same aggregated report in both output modes and reports failure when a selected surface ends `failed` or `partial`; completed surfaces and intentional skips keep their success status, except a completed database surface carrying a `post_restore_check_failed`, `restore_relink_failed`, or `restore_post_replacement_failed` warning, which fails the initial run (aggregate `partial`, nonzero exit) while staying `completed` for resume; on resume the carried warning keeps the aggregate `partial` but the resume exits `0` when its retried surfaces succeed, because no new check ran; an interrupted or unconfirmed-outcome database surface records `manual_required` with `do_not_rerun`, which resume treats as do-not-rerun evidence rather than ordinary retryable follow-up, and a bare or database resume stopped by that current unresolved evidence reports `partial` with `manual_reconciliation` and exits nonzero without dispatching the database, while a resume limited to other surfaces keeps the ordinary follow-up exit and other `manual_required` surfaces remain reported follow-up; a receipt error always prints the aggregated report (aggregate `partial`, nonzero exit) with any surface refusal visible, signals whether the verification record was proved not stored (`verification_record_error`) or its outcome is unconfirmed (`verification_record_unconfirmed`), and carries `manual_reconciliation` guidance when the database already completed or its effects are uncertain, and the [CLI command contract](../technical/implementation_contract.md#cli-command-matrix) owns this exit behavior
- Verification reports for `plan` and `execute` are stored per snapshot and can be reviewed with `quickscale dr report`

### Media and env-var expectations

- Do not rely on Railway container disk as durable media storage
- Railway-target `--media` requires the `storage` module with external object storage on the source and target sides; do not treat Railway container disk as a durable source or target
- For production media migrations, use the `storage` module with external object storage and let `quickscale dr execute --media` copy through the runtime seam
- Raw secret values are never written into snapshot sidecars; env-var manifests store names only

## M5 Exclusive-Maintenance Restore Runbook

M5 restores run under confirmed exclusive maintenance: one operator replaces a database while
no application or scheduled job can write it. Automated writer fencing is not part of this
procedure; the lifecycle lease serializes the operations that take it, and every other runner
must be stopped by the operator. Use this procedure for an in-place restore and for a copy that
replaces a recovery target; use [Disaster Recovery and Environment Promotion
Workflows](#disaster-recovery-and-environment-promotion-workflows) for an ordinary promotion.

### Roles and the maintenance record

Before the window, name two people in the change record:

- The **restore operator** runs the restore and verifies the target. The target verification
  checks that the service, environment and database are the intended ones, that the artifact's
  recorded source identity is the intended source, and that the restore target is not a
  same-named database at another host.
- The **rollback owner** — the platform owner or a named delegate who is not the restore
  operator — verifies the rollback point and approves resuming traffic. The rollback owner
  confirms the artifact, its checksum, its capture time and, when the rollback point is
  catalog-backed and pinnable, its pin, and accepts the recovery point.

Record the target service and environment, the source database name, the artifact ID, filename
and SHA-256, the snapshot ID, the capture time, the validation result, the rollback point, and
the maintenance start and end. A restore without a named rollback owner is not an M5 restore.

A restore also brings back account data as held in the selected restore artifact. This is the
account state of the artifact selected for the restore, separately from the fallback rollback
point recorded above. Account deletion or anonymization completed after that artifact's recovery
point is not replayed, so the restored database carries those accounts as the backup captured
them; record that consequence when the rollback owner accepts the selected artifact's recovery
point. Every recorded organization purge is still replayed. Keep account identifiers out of the
maintenance record, command transcripts and change tickets: record the recovery point, artifact
and organization-level effects, never an account's email address, username or display name.
QuickScale withholds raw `pg_dump`/`pg_restore` child diagnostics from operator output and
persisted records; it renders only a QuickScale-authored stage, preflight, lookup, tooling or
lease message, and any other exception becomes a fixed withheld message. The post-restore system
check keeps each check's verified object label and id; its reason and hint stay in the
read-only check output. A stored attempt detail carries a safe-format marker only when the current code
wrote it, and the read-only reconciliation report withholds an unmarked or older detail whole.
The routed CLI accepts only the bridge's marked safe failure and withholds unmarked child output
whole. Run the report for the safe stage and never paste raw child output into the record. See the
[DR policy](../technical/decisions-recovery.md#backup-artifact-format-f5--m10).

### Backup catalog maintenance boundary

The maintenance boundary is the backup catalog database: the default Django database that holds
the backup rows. Its key is the canonical, non-secret catalog identity resolved from
`DATABASES["default"]` with the same normalization as an artifact's recorded
`source_database_identity` — stripped engine, lowercased host, port resolved as the
configured `PORT`, else `PGPORT`, else `5432`, stripped database name. An artifact's recorded `source_database_identity` remains the canonical source
identity its restore proves through the existing identity and declared-source rules.

Every participating operation takes the existing PostgreSQL session advisory lock in the catalog
database under the `quickscale.lifecycle` namespace, keyed by the catalog database name. Prune,
pin/unpin, restore-source use, direct artifact deletion, purge and media sync therefore contend
for one catalog or store across processes and hosts. A PostgreSQL session opens directly from the
default catalog connection settings rather than a privileged maintenance credential, so a serving
admin artifact deletion or a spawned prune child can take the boundary; a non-PostgreSQL process
keeps the file-lease fallback, and a live legacy file lease still blocks. The lock lives for the
operation and releases with its session. A busy boundary refuses with `BackupLockError` — "A
purge, restore, media sync or backup maintenance operation is already in progress. Wait for it to
finish first." A missing or ambiguous catalog identity (a missing engine or database name, a host
list, an `OPTIONS` target override including `hostaddr`, or inherited `PGHOSTADDR`/`PGSERVICE`
service redirection even with an explicit host and port) refuses with `BackupConfigurationError`
before any lock or change. Two endpoints that reach the same physical catalog may reuse the held target lease only
after a fresh session proves the held lock and its private session marker on that server and
database — including a documented proxy on another host or port; the same database name reached on
another server is never conflated and tries its own lock.

| Surface | Entry point | Eligibility checks | Boundary ownership |
|---|---|---|---|
| Prune command | `quickscale_backups_prune` (`--trigger`, `--dry-run`) | scheduled runs refuse while the module is off | the adapter's prune takes the catalog boundary before its retained-recovery and pin reads and holds it through every deletion and status write; dry run writes nothing. Retention chooses the newest independently eligible complete snapshot excluding transient `RESTORING` claims, and separately skips any expired snapshot whose own dump is under an active `RESTORING` claim, so a dispatch claim protects its own snapshot without promoting a failed dump into the newest-complete slot. The newest snapshot proven complete by the backup completeness classifier is also subtracted from the deletion candidates in preview and execution alike, with each candidate rechecked against both retained sets before its tombstone, so a newer capture whose prerequisites are proven failed or unprovable cannot displace it; a candidate whose own completeness is unknown, or whose local sidecars no longer match their recorded descriptor generations, is likewise subtracted until it is repaired, proven or reconciled, and when retained snapshots exist but none is proven complete every non-deleted snapshot candidate is subtracted until a proven-complete point exists; the tiered live-artifact slot still protects the newer capture's dump. Expired points whose recorded source catalog differs from this catalog are not prune candidates here: this catalog's pin and retention state cannot prove the owner's protections, so they are left to the owning catalog. Before the first deletion prune preflights every remaining candidate's storage owner on the local catalog boundary and refuses a snapshot with backing storage but no linked authoritative artifact; without a linked owner it changes no files or rows. A failed-preparation snapshot with no linked dump whose root still exists is skipped before that preflight because the root can hold a retained uncataloged dump: prune leaves its bytes for manual cleanup and continues with other candidates, while every remaining unlinked candidate with storage still refuses the pass. See the capture and prune rules in the [implementation contract](../technical/implementation_contract.md). A blank or dot/parent-root snapshot with no descriptors or artifact storage is a metadata-only transition that invokes no storage deleter; so is a preparation-failed snapshot carrying only its reserved private-remote prefix with no descriptor, artifact or local storage |
| Prune admin action/view | `BackupPolicyAdmin.prune_expired_backups_now` / `prune_expired_backups_view` | POST and admin change permission | the serving request spawns `quickscale_backups_prune`, whose child takes the boundary |
| Scheduled retention | external scheduler runs `quickscale_backups_prune --trigger scheduled` | the same scheduled-module check | the child takes the same boundary |
| Post-capture prune | `create_backup` completion and resume paths | capture guards and create lock | the capture holds its create file lock; its prune takes the catalog boundary |
| Adapter/service prune | `prune_backups` and the re-exported `prune_expired_backups` | active policy | engine prune takes the boundary, leaves foreign-owned expired points to their owning catalog, and holds all remaining candidate storage owner boundaries before deleting shared files or rows; an unlinked snapshot with storage among the remaining candidates refuses, while a failed-preparation snapshot with no linked dump whose root still exists is skipped before preflight as in the prune-command row |
| Pin/unpin command | `quickscale_backups_pin` set/clear; `--dry-run` previews without a boundary | set requires hours and reason; clear excludes them; deleted snapshots refuse | adapter pin set and clear take the boundary around the snapshot read, validation and save; callers must run in autocommit so the pin commits before the boundary releases |
| CLI pin path | `quickscale dr execute --rollback-pin-hours/--rollback-pin-reason` | the route's production pin rule | calls the set-pin adapter and takes the same boundary |
| Direct artifact deletion | `BackupArtifactAdmin.delete_view`, the `delete_selected` bulk action, `delete_model` / `delete_queryset` and service `delete_artifact_files` | admin delete permission | the admin delete routes own a transaction committed inside the catalog boundary: Django's admission runs first, the delete hooks then write the tombstone through the ORM in that transaction, and storage removal plus row deletion run in `transaction.on_commit` while the boundary is still held, so a refused or unconfirmed request leaves rows, storage and deletion audit unchanged and an interruption after commit leaves the tombstone marker for prune retry. Bulk delete materializes admitted rows under the target lease, freezes the admitted primary-key set on the same database alias without the original mutable filter predicates, and uses that frozen set for audit, storage effects and final row deletion; owner boundaries are preflighted and held before the first file deletion, an enclosing transaction or `ATOMIC_REQUESTS` refuses before mutation, and busy boundaries produce an admin error with no partial batch files, rows or audit entries. `delete_artifact_files` takes the boundary in the serving process around storage deletion and refuses foreign-owned storage before deleting shared files (owner-only deletion; see below); the prune loop calls an already-held helper, so no nested lease is taken |
| Restore command | `quickscale_backups_restore` (artifact or snapshot; `--dry-run` takes no lease) | one source, exact confirmation, environment gate; only `--claim-started-at` owns lifecycle writes | the command resolves its source and takes the target and applicable source catalog boundaries through the shared restore admission before claim-start and failure writes, so a busy or unprovable-source refusal leaves rows unchanged; non-dry-run `restore_backup_source` holds the same boundaries through execution and artifact metadata persistence |
| Restore admin and upload | `BackupPolicyAdmin.restore_backup_view` dry run and background dispatch; `restore_admin_uploaded_backup` | restore eligibility, maintenance scope for preparation and dispatch | dry run takes no lease; upload staging writes only a private temporary copy, then the shared restore admission acquires the target catalog boundary, resolves the trusted artifact, snapshot and eligibility under that lease, and takes the applicable source boundary before guard, authoritative copy, `local_path` save and claim, so a prune that wins before admission prevents any publication; dispatch claims under the same admission before launching the child; dispatch refuses inside an enclosing transaction, so run it in autocommit and the claim commits before the boundary releases. The parent releases its single lease before child launch so the child can immediately acquire the target lock, and the child restores the parent's pre-claim fields with a claim-matched compare-and-swap if admission refuses busy; a release-only failure after claim rolls that exact claim back to the before-image captured atomically with the claim transition, preserving any validation result committed before the claim and leaving another dispatch's claim untouched. A direct non-dry-run admin-upload restore entry takes the target admission before trusted lookup, holds the applicable source boundary through execution and metadata persistence, and keeps dry runs lease-free; the shared engine entry takes the inner boundary before source validation and the stable-archive copy |
| CLI/adapter DR restore | `quickscale dr execute --database`, `execute_database_restore`, `restore_backup` and `restore_backup_artifact` | selection, confirmation, purge history and source proof | the target catalog boundary is held while a snapshot or artifact reference resolves target-catalog metadata and before any local or remote source bytes are accessed; a cross-target restore with a reachable declared source then also holds that source catalog's boundary, including saved-report restores, while a source-lost restore holds only the target catalog boundary |
| Media sync and purge | `quickscale_backups_sync_media`, `quickscale dr execute --media`, `quickscale_orgs_purge_organization` | the operation's own gates | their lifecycle lease uses the same catalog-boundary namespace, key and database; dry-run media sync takes no lease. A routed media sync contends on the destination catalog only and does not hold the source catalog boundary while copying source files, so stop source prune for the duration of a routed copy |

A path that cannot prove the same boundary refuses before mutation. A missing or ambiguous
canonical catalog identity refuses with `BackupConfigurationError`; a restore whose artifact
records a malformed or partial source identity, a missing declaration, a mismatched declaration,
or an invalid or non-applicable source-lost acknowledgement refuses with `BackupRestoreBlocked`
before any source archive byte is materialized or any claim metadata is written; a cross-database
restore with no recorded source identity still refuses when a source declaration or lost-source
acknowledgement is supplied. A cross-target restore whose artifact records a different source
database takes the target catalog boundary before resolving its source; a snapshot or artifact
reference is resolved under that boundary, and the source catalog boundary is acquired before any
local or remote source bytes are accessed. When the source is reachable and declared in
`QS_BACKUPS_SOURCE_DB_URL`, the restore also takes the source catalog boundary under the same
namespace and database-name key, so retention or another operation on the source catalog or shared
store is refused busy while the restore holds it. A source-lost acknowledgement is an operator
assertion that the source catalog is permanently gone; the flag validates only the recorded source
name, skips contacting the source, and needs only the target catalog boundary. Independently verify
the loss before acknowledging it. The explicit operator job's
maintenance scope is checked before any `QS_BACKUPS_SOURCE_DB_URL` lookup, parsing or source
connection attempt. Prune is narrower: an expired point whose recorded source differs is not a
candidate in this catalog at all, because local pin and retention state cannot prove the owner's
protections; the owning catalog expires its own shared archives. Before snapshot deletion removes a shared archive, an artifact whose recorded source identity differs from the current catalog must prove and hold that source catalog's boundary through `QS_BACKUPS_SOURCE_DB_URL`; without that proof the deletion refuses without changing files or rows, and a snapshot with backing storage but no linked authoritative artifact also refuses because its storage owner cannot be proved. Direct artifact deletion is narrower and owner-only: the admin routes and `delete_artifact_files` refuse any artifact whose recorded source catalog differs from this catalog before any tombstone, audit entry or storage effect, even when the foreign source lease is available; delete such an artifact from the owning catalog. Prune (for its
remaining local candidates) and bulk
admin deletion preflight all candidate storage owners before the first irreversible deletion, so a
later busy owner leaves every file, row and deletion audit entry unchanged; bulk delete freezes the
admitted primary-key set without the original change-list predicates, so a row that changes status
after admission is still removed consistently with its file and audit entry. Processes that address a different
catalog or store and cannot prove this boundary are not coordinated by it; D5's exclusive-
maintenance model has no per-artifact claims, so stop every other participant against the catalog
and target during an M5 restore as the runbook requires. The catalog-maintenance adoption check reads the shipped dispatch, deletion, persistence-provider and command markers; a customized embedded backups module that keeps an older persistence provider fails the persistence marker and must take the whole module update, and the marker witnesses the provider's pending-cleanup reader and owner-liveness method, not arbitrary custom provider behavior.

Rehearse the boundary with real commands against disposable PostgreSQL databases:
`make test-integration MODULE=backups K=maintenance_rehearsal`.

### Before the window: prove the rollback point

1. Capture immediately before the window, or identify the latest verified artifact:
   `python manage.py quickscale_backups_create --json`. Read `status: ready` and
   `capture_outcome: full` and record the `snapshot_id` and the authoritative dump's artifact ID,
   filename and SHA-256. A `dump-only` outcome exits nonzero while preserving the dump; retry with
   `quickscale_backups_create --resume <snapshot_id>` only when the snapshot passes its resume
   guards, otherwise start a fresh capture, and treat the point as a rollback only after a `full`
   result.
2. Validate the artifact while its local file is still present:
   `python manage.py quickscale_backups_validate <artifact_id>`. Keep the report with the change
   record.
3. Pin the snapshot for the window:
   `python manage.py quickscale_backups_pin <snapshot_id> --hours <hours> --reason "<change record>" --json`.
   Record the active pin and its expiry.
4. Preserve the rollback point outside the target catalog. Copy the authoritative dump and its
   saved JSON report (`python manage.py quickscale_backups_report <snapshot_id> --json`) to
   durable private storage, and record both paths and checksums. A restore replaces the target
   catalog with the restored snapshot's catalog, so a rollback point captured after the restored
   snapshot can lose its catalog row; restore that point through [Restoring without a catalog
   row](#restoring-without-a-catalog-row) instead. Known limitation: after an in-place
   restore, re-check rollback pins and do not rely on catalog retirement state for points
   captured after the restored one.
5. Restore the rollback point once to a disposable target before relying on it. In the QuickScale
   repository the M5 drill proves the code path:
   `make test-integration MODULE=backups K=maintenance_drill`. Then restore the exact rollback
   artifact, or its saved report, to an isolated compatible target with the copy or saved-report
   procedure, verify the expected data and checksum, and record the result. A pin is not a
   backup: it protects the artifact from retention, but only a restorable and validated artifact
   is the rollback point.

**No surviving catalog (replacement target).** If the target catalog is gone, there are no rows
to capture, validate, pin or export. Keep the known dump and saved report from before the loss,
verify their SHA-256 and size values as in the saved-report path, and rehearse that path on an
isolated compatible target. The rollback owner approves the checksum-verified durable files as
the rollback source; do not create or import a snapshot catalog row. The row-backed steps above
apply only while a catalog row and its authoritative dump survive.

Retention is not a maintenance lock for writers. Prune, pin creation and restore-source use now
contend on the shared catalog-maintenance boundary (see [Backup catalog maintenance
boundary](#backup-catalog-maintenance-boundary)), so a pin that wins before prune's boundary is
observed and survives cleanup and a pin that loses is refused; still keep prune suspended for the
whole window and re-check the pin after it where a pinnable rollback row exists, because processes
that cannot prove the same catalog boundary are not coordinated.

### Confirm exclusive maintenance

1. Announce the window in the change record and name the restore operator and rollback owner.
2. Scale the Railway web service to zero replicas, or stop the serving process. Keep it down
   through the whole window: exclusive maintenance must stop every writer, which live serving
   admission cannot do. An orgs-enabled process left running answers `503` to pages and `/ready/`
   while the replay marker is set (`/healthcheck/` stays independent) and resumes on the next
   request after the marker clears, but that admission never substitutes for this drain.
3. Suspend the external scheduler entries for `quickscale_backups_create --trigger scheduled`
   and `quickscale_backups_prune --trigger scheduled` before checking sessions, so no scheduled
   job can start behind the check.
4. Stop every one-off job, worker, cron entry and local `manage.py` process that can write the
   target. The serving process declares `QS_SERVING_PROCESS=1` and refuses to resolve a
   maintenance credential, but that guard does not stop an already-running writer or another
   runner. Require each owner to confirm the process has exited.
5. After every launch source is off, confirm no application or maintenance session remains. As
   the privileged role, run on the target database:
   `SELECT pid, usename, state, application_name FROM pg_stat_activity WHERE datname = current_database();`
   Every remaining session must be one this maintenance window owns. An `idle` session is not
   proof that its process has stopped, and a session under the privileged backup, migration or
   worker role is still a writer. Check every role that can write the target, not only the
   runtime role. Terminate a session only after its owner confirms the process is stopped.
   Repeat this check immediately before the restore if any launch source could have started a
   job during the window.
6. Freeze `quickscale_backups_pin` changes except the rollback point recorded above, record
   every active pin before the window, and preserve each pinned recovery point's dump and saved
   report outside the catalog.
7. List every participant that can start a restore, media sync, purge, prune, pin/unpin or
   artifact deletion against the target catalog or a database in the recovery chain. The
   catalog-maintenance boundary excludes a competing operation only on the same catalog database
   and server, so every participant on another catalog or store must be stopped and confirmed by
   its owner before the restore starts.

### Run the restore

Run the commands from a separate one-off job, never from the web process. Set the environment
once:

```bash
export QS_MAINTENANCE_JOB="m5-restore-<change record>"
export QS_BACKUPS_ALLOW_RESTORE=true
# The job's Django connection is the restricted runtime role. Generated Railway settings
# require QS_RUNTIME_DB_URL; DATABASE_URL does not replace it outside a privileged command.
#   QS_RUNTIME_DB_URL=<restricted runtime URL>
# The dump/restore child uses the privileged connection:
#   QS_BACKUPS_DB_URL when configured, otherwise DATABASE_URL
# For a copy, declare the recorded source read-only:
#   QS_BACKUPS_SOURCE_DB_URL
# Do not set QS_SERVING_PROCESS=1 in this job.
```

**ACL inventory (every restore path).** A dump carries its source-side table grants and default
ACLs, and `pg_restore --no-owner` preserves them. ACL-bearing statements can land in any archive
section — including the data section for large objects — and delegated grantors appear as
`SET SESSION AUTHORIZATION`. Inspect the full archive SQL with the engine's ownership setting
(`pg_restore --no-owner -f - <dump>`, filtered for `GRANT`, `REVOKE`,
`ALTER DEFAULT PRIVILEGES FOR ROLE` and `SET SESSION AUTHORIZATION`), list every referenced role,
and create every missing role on the target cluster before the go decision. Confirm the restore
login can apply each actual statement: for `SET SESSION AUTHORIZATION` to another grantor, the
authenticated restore login must be a superuser — ownership or role membership does not
authorize that switch; treat it as a no-go for a non-superuser login, or restore with the
eligible superuser. Other ACL statements may be authorized by ownership or membership under the
effective grantor. Record the list. Target-side grants alone do not cover the archive's ACLs; a
missing grantee, grantor or `FOR ROLE` target fails and rolls back `pg_restore`.

**Row-backed restore (artifact ID or snapshot ID).**

1. Inspect (read-only). Run `python manage.py quickscale_orgs_reconcile_restore`. Stop and read
   the report. It exits 0 even when it reports a pending marker or an unresolved attempt. It
   must name a safe next step: no marker for a first attempt, or a retry it explicitly authorizes
   and the writer-stop proof below supports. A report that says `Keep the deploy blocked and
   escalate` stops the run.
2. Validate without replacing. Run
   `python manage.py quickscale_backups_restore <artifact_id> --confirm <BACKUP_FILENAME.dump> --dry-run`.
   For a copy whose recorded source database is permanently lost, add
   `--source-lost <recorded source database>` to the dry run; the dry run otherwise refuses the
   missing source. The value must exactly match the recorded source name. The dry run must pass;
   it validates the artifact, the recorded migration identity and the purge history without
   replacing the target.
3. Decide and execute. The restore operator and rollback owner review the inspection report and
   the dry-run result, complete the ACL inventory above, confirm the exclusive-maintenance drain
   (and, for a retry, the writer-stop proof below), and record the go decision. Only then run
   `python manage.py quickscale_backups_restore <artifact_id> --confirm <BACKUP_FILENAME.dump>`.
   Add the same `--source-lost <recorded source database>` for a permanently lost different
   source, and omit it for an in-place restore.

**Saved-report restore (no catalog row).** This is the path for a preserved dump and report
after a restore replaced the catalog, or for a replacement target. The routed `dr plan` and
`dr execute --snapshot-id` commands need a catalog-backed report; use the direct bridge below
when only the preserved JSON report and dump exist. If the refusal says the snapshot row is
present without a linked dump, stop — that is not this path. When no restore ran because
the capture never finished linking, capture a fresh recovery point instead; there is no
marker to reconcile. When a restore already replaced the database, reconcile with
`quickscale_orgs_reconcile_restore` where the orgs module is installed (on a Backups-only
deployment there is no such command — keep deployment blocked and escalate to the rollback
owner instead), keep deployment blocked, and follow the manual next
step its report names; when the report names none (the replay marker already cleared), do
not treat the clean replay state as a proved relink or a retry authorization — escalate to
the rollback owner. Even when reconciliation advises a retry, that advice does not prove
this catalog can admit the selected source; a retry refusing with the unlinked-dump refusal
stops and escalates instead of looping back to reconciliation.

1. Prepare and authenticate the staged inputs and a replacement target before any command. A
   replacement target must carry the matching project schema and the restricted runtime login:
   deploy the matching version, run the generated `./predeploy.sh` (the privileged pre-deploy
   bootstrap; not bare `migrate` under the runtime role), and provision the
   `QS_RUNTIME_DB_ROLE` login with the generated role contract's six grants — connect, schema
   usage, table DML, sequence usage, and the default table and sequence privileges for objects
   created by the restore or its forward migration — while the web process stays stopped. The
   default-privilege statements must target the login that actually runs `pg_restore` and the
   forward migration: the `QS_BACKUPS_DB_URL` user when configured, otherwise the privileged
   `DATABASE_URL` user. Run those statements as that role, or add `FOR ROLE <restore login>`;
   the role running the recipe can differ. The same restore login must be a superuser, or have
   `BYPASSRLS` and own every ordinary and partitioned table the engine checks on the target —
   including QuickScale's dump-excluded history and restore-attempt tables, not only the tables
   the archive replaces. `./predeploy.sh` creates the schema as the `DATABASE_URL` user. If
   `QS_BACKUPS_DB_URL` names a different login, either make that login a `BYPASSRLS` owner of
   every checked table or run the restore under the eligible privileged `DATABASE_URL` login; the
   engine refuses a non-owning restore role before `pg_restore`. The [manual runtime role setup](railway.md#manual)
   recipe has the base SQL; adapt its default-privilege lines to that role. Do not run
   `start.sh` merely to create the role. The generated project's [production deployment
   contract](../technical/generated_project_structure.md#generated-production-deployment-contract)
   names the privileged bootstrap and the role contract. Complete the shared ACL inventory above
   before the go decision. Do not create or import a snapshot catalog row. Compare the dump's
   SHA-256 and byte size with the report's
   `authoritative_dump.checksum_sha256` and `authoritative_dump.size_bytes`, and compare the
   report itself with the SHA-256 recorded when it was exported and preserved. Record all three.
   A mismatch stops the run; the plan below does not substitute for these checks.
2. Inspect (read-only) with the same `quickscale_orgs_reconcile_restore` report and the same
   stop-or-escalate rule.
3. Validate without replacing. For a permanently lost source, remove any effective
   `QS_BACKUPS_SOURCE_DB_URL` from the job before this step. Write the request object
   `{"snapshot_report": <saved-report JSON>}` to a private file and pipe it via stdin:

   ```bash
   python manage.py quickscale_backups_dr_adapter_call build_database_plan \
     < build-database-plan-request.json
   ```

   Do not place the full report in `--args-json`; that option is deprecated and subject to the
   per-argument size limit. When the recorded source is reachable, the plan must return
   `status: ready`; a refusal names the input to fix. The plan does not accept a lost-source
   acknowledgement. For a permanently lost
   source it refuses at the source read before the target purge barrier, guarded target
   resolution, PostgreSQL/archive validation, target inventory, confirmation identity and
   pre-replacement migration compatibility; that refusal is expected and must name the missing
   `QS_BACKUPS_SOURCE_DB_URL` declaration and the recorded source database. A stale declared
   source URL instead reports an unreachable connection; remove it and rerun. Any other refusal
   is a real preflight failure. Record which checks the plan did not reach; the execute performs
   them before replacement and refuses before the marker and `pg_restore` if one fails. After
   `pg_restore`, a forward restore also runs the migration that advances the restored schema;
   that is separate from the pre-replacement compatibility check. The routed `dr plan` is not a
   substitute here: it requires the catalog-backed report.
4. Decide and execute. After the same recorded go decision, write the request object
   `{"snapshot_report": <saved-report JSON>, "allow_production": true}` to a private file and
   run:

   ```bash
   python manage.py quickscale_backups_dr_adapter_call execute_database_restore \
     < execute-database-restore-request.json
   ```

   Use stdin for the same reason; do not place the report in `--args-json`. Pass
   `source_lost_confirmation` (as a top-level key in the same JSON) only when the recorded
   source is a permanently lost **different** database. For an in-place restore — the report's
   recorded source is the restoring target — omit it and do not set `QS_BACKUPS_SOURCE_DB_URL`;
   the engine refuses an acknowledgement for an in-place restore. For a reachable different
   source, declare `QS_BACKUPS_SOURCE_DB_URL` and omit the acknowledgement. The direct bridge is
   the path for a preserved report; the routed `quickscale dr execute --database` requires the
   report to resolve from the target catalog. The saved report must name the dump path the
   restoring process can see.

Both paths run the same preflight, replay marker, `pg_restore --single-transaction`, purge
replay, verified-lease finalization and attempt evidence. The row-backed path also reads the
archive's backup-catalog rows and refuses before `pg_restore` when the archive carries a
different capture at the trusted artifact's key, or the artifact's filename under another key;
the saved-report bridge is file-backed and writes no catalog row, so it skips that identity
check. If the row-backed check refuses, select the matching capture or the intended catalog
owner; do not edit catalog rows or the archive to bypass the refusal. Do not interrupt the
execution. A copy also needs the read-only source declaration; a source that is gone uses the
acknowledgement — `--source-lost` for the row-backed command, or the
`source_lost_confirmation` JSON key for the saved-report bridge — described under
[Restoring after the source database is lost](#restoring-after-the-source-database-is-lost).

**Success evidence.** Record the source-specific evidence:

- **Row-backed:** the command reports success, the reconciliation report says `Replay marker:
  none`, the attempt evidence is retired, and the restored artifact row exists.
- **Saved-report:** the adapter returns `status: completed` with `restore_message`,
  `migrate_message` and `check_message`; the reconciliation report says no marker and the
  attempt evidence is retired. A saved-report restore creates no restored artifact row, so do not
  require one.
- A routed command's bare exit status is not proof of database completion; use the routed report
  or error that names the target.

### Refuse a retry until the earlier writer is stopped

A non-zero exit is not permission to retry. Run the read-only report first (where the orgs
module is installed; on a Backups-only deployment there is no such command — keep deployment
blocked and escalate to the rollback owner instead):

```bash
python manage.py quickscale_orgs_reconcile_restore
```

Read the report's state before doing anything else:

- **A diagnosed preflight refusal.** The command names a wrong `--confirm` value, an invalid or
  incompatible artifact, an unapplied migration, an unreadable purge history or a failed dry
  run, and did not execute. Fix the named input and run the dry run again; no reconciliation is
  needed. A report with no marker is not by itself proof of this state: a completed restore also
  clears its marker.
- **An attempt that has not reached a retry-eligible finished state** — no `finished_at`, a
  `started` or `preparing` outcome, or a late-skewed start — or a competing lifecycle operation
  keeps the marker and the deploy blocked. Do not retry, do not delete the marker or a purge row
  by hand, and escalate.
- **A finished attempt whose report names a retry** (`Next step: retry the restore against the
  same target`) may be retried after the writer-stop proof below. A finished `committed` or
  `unknown` attempt is not resolved before the retry; a successful retry supersedes it. A
  `rolled_back` attempt is resolved; use the completed-rollback path below, or retry only when
  the report explicitly names a retry.

Use the report's named next action as the authority: a clear blocker such as an unresolved
cross-database history can prevent `--clear` while the report still authorizes a retry. Follow
`Next step: retry ...`, `Safe to clear: yes` or `Keep the deploy blocked and escalate`, and never
treat a clear-only blocker as a retry authorization without that named next step.

The report and the command show the safe stage, exit status and target; they do not carry a raw
attempt detail. For the diagnosis, read the failed step's own evidence on the same target:
the PostgreSQL server log for a `pg_restore` or migration child, `python manage.py showmigrations`
and `python manage.py makemigrations --check --dry-run` for a forward-migration failure, and
`python manage.py check` for a system-check failure. Those reads diagnose the failure; they do
not authorize a retry, and the report's named next action remains the only authorization.

If the command reports that the database was replaced but the restore did not finalize — for
example the database restore completed but purge replay or the forward migration failed — the
marker remains set. Keep traffic off and read the reconciliation report; a retry is admitted only
when the report names it and the writer-stop proof below is complete. Do not clear the marker by
hand. If the command reports that the restore finalized and only the post-restore system check
failed, the marker is clear: do not rerun the destructive restore. Fix the check and follow the
post-finalization route under [Resume traffic and jobs](#resume-traffic-and-jobs).

Every execution requires the drain in [Confirm exclusive maintenance](#confirm-exclusive-maintenance);
the proof below applies only when retrying an attempt that reached the marker. A diagnosed
preflight refusal has no earlier attempt, so correcting it is not a retry.

The writer-stop proof is required for every retry:

- the previous one-off job, container or process has exited;
- no `pg_stat_activity` session belongs to the previous runner, its role or its application
  name;
- the latest attempt has a `finished_at`.

Do not treat `--allow-production`, `--yes` or a successful dry run as proof that the earlier
writer stopped. See [Interrupted or failed restore](#interrupted-or-failed-restore) for the
outcome vocabulary and the commit probe.

### Resume traffic and jobs

Resume only after one of these two outcomes.

**Lost-source verification (both outcomes).** If the restore acknowledged a permanently lost
source, keep capture, prune, jobs and traffic off until the uncovered purge window is verified or
escalated — even when the invocation failed before printing its warning. A saved-report restore
runs its post-restore check before returning warnings, so a failed check does not prove the
window was checked. Read the window from the restored artifact's `source_lost_acknowledgement`
metadata when one exists; otherwise use the saved report's `authoritative_dump.capture_started_at`.
Narrow the window to a newer same-source retained capture only when that capture start is
verified and the retained report was actually read for this invocation; an older report without
a verified capture start is not a basis for narrowing. If the capture start cannot be proved,
verify the wider recovery-point window (the restored snapshot's creation time or the earliest
known recovery point) or keep jobs and traffic off and escalate. Confirm that no purge completed
on the lost source after the verified point, record the verification and the rollback owner's
approval, and do not resume on the absence of a warning. See [Restoring after the source database
is lost](#restoring-after-the-source-database-is-lost).

**Verified finalization.** The source-specific success evidence above is recorded; the
reconciliation report says `Replay marker: none`; `python manage.py check` passes with no
`quickscale_orgs.E005` or `quickscale_orgs.E006`. Then, in order:

1. the rollback owner verifies the rollback point's dump and saved report against the recorded
   checksums. If the restore preserved a snapshot row that still has its authoritative dump,
   verify the pin is active or renew it; if the row is missing or has no authoritative dump to
   pin, approve the verified durable files as the rollback source. Reconcile every active pin
   recorded before the window, not only this rollback point: renew a pin whose snapshot row
   survives and is pinnable, and for a pin that cannot be reinstated use the preserved dump and
   saved report. Do not restart prune until every recorded pin is reinstated or its recovery
   point is preserved. Record the decision.
2. restart the scheduled capture and prune entries;
3. scale the web service back and confirm the deployment's readiness and liveness probes;
4. run the application smoke checks for the restored database.

**Post-restore check failure after finalization.** The marker is already clear and the restore
already ran, so do not rerun it. For a row-backed restore, finalization is proved by the
no-marker report, the retired attempt evidence and the recorded artifact. For a saved-report
restore, use the no-marker report, the retired attempt evidence and the same invocation's
completed result (`status: completed`) carrying a `post_restore_check_failed` warning. The
warning message wraps the target diagnostic (`Post-restore system check failed for target
<identity>.`); `<object>: (<check id>) see the documented read-only check output for the
reason.` lines follow it only when the check framework reports structured errors, an unbound
field's line starts with `(<check id>)` instead, and a check that raises rather than reporting
structured errors carries the generic read-only diagnostic instead. That warning is emitted
after the restore returned and the finalizer cleared, so it proves the database was replaced;
require the completed status and warning code instead of treating the invocation as a failed
restore. That completed-plus-warning shape is the bridge result; the routed
`quickscale dr execute` command instead exits nonzero on it, marks the aggregate
`partial` and stops the remaining surfaces for that invocation, while the saved
completed database surface (warning included) is the evidence resume skips on —
so a nonzero routed exit here means the post-check failed, not that the
replacement failed or may be rerun. On a later `--resume` the carried warning
keeps the aggregate `partial` while the resume itself exits `0` when its
retried surfaces succeed, because no new check ran. A preflight
refusal or any other error, even one that names the target, is not this evidence; reconcile and
verify the data before resuming. Fix the named check, rerun only the non-destructive checks
(`python manage.py check` and any routed verification report), record the before-and-after
result and the rollback owner's approval, then follow the finalization steps above. If the check
cannot be fixed without another restore, escalate; do not clear or rerun.

**Completed rollback.** The read-only report says `Safe to clear: yes` and prints the exact
`--clear --attempt-id <uuid>` action. Run that action; it rechecks the marker generation, the
attempt chain, the commit probe and E006 under the target lifecycle lease, and refuses anything
it cannot prove. Then `python manage.py check` must pass. Then, in order:

1. the rollback owner verifies the rollback point's dump and saved report against the recorded
   checksums, and verifies or renews the pin now that the marker is clear; if no row is
   pinnable, approve the verified durable files as the rollback source. Reconcile every active
   pin recorded before the window, not only this rollback point: renew a pin whose snapshot row
   survives and is pinnable, and for a pin that cannot be reinstated use the preserved dump and
   saved report. Do not restart prune until every recorded pin is reinstated or its recovery
   point is preserved. Record the decision.
2. restart the scheduled capture and prune entries;
3. scale the web service back and confirm the deployment's readiness and liveness probes;
4. run the application smoke checks for the restored database.

If the report says `Keep the deploy blocked and escalate`, do not resume: the outcome is
ambiguous or the attempt chain is unresolved.

An ambiguous commit, a committed-then-stopped attempt or a failed replay keeps deployment
blocked. Keep traffic and jobs off, keep the marker, and follow [Interrupted or failed
restore](#interrupted-or-failed-restore). Do not resume the application before the marker is
clear. While the marker is set a running orgs process answers `503` to pages and `/ready/`
(`/healthcheck/` independent) and resumes serving on the next request after clearance, but in an
M5 window that automatic resumption does not authorize resuming traffic: the verified-finalization
and completed-rollback steps above still govern resumption.

### Rehearse both paths on a disposable target

Two rehearsals are required, and they prove different things.

**Code-path drill (repository).** Run:

```bash
make test-integration MODULE=backups K=maintenance_drill
```

The drill creates fresh disposable PostgreSQL databases, runs the real restore command and
reconciliation command, and asserts both paths:

- **Finalization drill:** the restored data is present, the replay marker is cleared, no attempt
  evidence remains, and the post-restore checks pass.
- **Rollback drill:** a controlled `pg_restore` failure leaves the target unchanged and the
  marker pending, records a `rolled_back` attempt with a surviving commit probe, and the
  read-only report names the exact clear action; clearing removes the marker and the evidence,
  and the checks pass.

**Selected rollback-point rehearsal (operator).** The repository drill uses fresh captures; it
does not prove the artifact selected for this window. Restore the exact rollback dump, or its
saved report, into an isolated target that carries the intended deployment's migration set,
using [Copying a production database to staging or local](#copying-a-production-database-to-staging-or-local)
or [Restoring without a catalog row](#restoring-without-a-catalog-row). Verify the expected data
and checksum, record the result with the change record, and repeat the finalization or rollback
path the operator intends to use. Never rehearse on the target that will serve traffic, and never
treat a dry run as the drill.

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
