# Disaster Recovery Decisions (Authoritative)

Companion to [decisions.md](decisions.md), which wins any conflict and lists this file in
[§ Document Responsibilities](decisions.md#document-responsibilities). Scope: the DR engine boundary, backup artifacts, recovery policy and interrupted restores.

## Disaster Recovery Engine Boundary Contract {#disaster-recovery-engine-boundary-contract-f5--m10}

**Ownership.** The central CLI/core DR engine owns custom-dump capture and archive packaging,
restore validation and sequencing, destructive-operation gates, verification records, rollback
pins, sidecar assembly, remote storage, route/environment resolution and cross-route promotion.
The embeddable `backups` module owns Django-facing records and migrations (`BackupArtifact`,
`BackupPolicy`), their admin UI including guarded local-file restore, and a single documented
adapter exposing database connections/settings, `MEDIA_ROOT` and app/settings introspection.

**Boundary.** Snapshot, restore, media sync and verification MUST use typed requests. The
restore request MUST carry an explicit destructive-operation flag. Snapshot descriptors,
per-surface results, sidecars and rollback pins MUST use typed results. Retained management
commands are thin wrappers over the adapter. The engine MUST NOT use a management command,
environment-variable exchange or stdout JSON as its protocol or read `QS_BACKUPS_ALLOW_RESTORE`
as its gate.

**Invariants preserved across the split:**
- The [backups contract rule](module_architecture.md#per-module-desired-config-contracts) remains authoritative: PostgreSQL 18 native
  custom dumps as the real restore path, JSON artifacts export-only, private
  operational artifacts, credentials referenced by environment-variable name only,
  and guarded destructive restore across both supported surfaces.
- No change to the user-facing `quickscale dr {capture,plan,execute,report}` CLI
  surface.
- The protocol replacement is a maintainer-internal boundary and needs no
  backward-compatibility shim. Generated-project dependency resolution is
  documented in the backups module README.

## Backup Artifact Format {#backup-artifact-format-f5--m10}

**Rule:** One backup artifact is version 2: a PostgreSQL 18 custom-format dump, the captured media
set under `media/`, and four private sidecars (`media-sync-manifest.json`, `env-var-manifest.json`,
`release-metadata.json`, `promotion-verification.json`). `release-metadata.json` is the versioned
manifest; it and the dump's capture metadata record `manifest_version`, module `migration_hashes`,
and `project_migration_hashes`. The media manifest records each captured file's snapshot-relative
path and SHA-256 checksum, or an explicit empty capture when the project has no media root.

A format change MUST bump `manifest_version`. Version 1 artifacts stay database-only and MUST warn they carry
no media. Capture MUST refuse while the database has an unapplied migration, so the recorded identity matches
the dump. A capture MUST report its outcome explicitly (a full snapshot, a preserved dump-only
result, or a failure with no readable dump or without its artifact catalog row), and a capture
command MUST exit nonzero when the requested full snapshot fails after its dump or a post-capture
catalog write fails, preserving and reporting any readable dump with a safe failure stage and
never raw exception text. Restore MUST refuse a missing or unknown version, a manifest without project identity, any recorded
migration file absent or changed, and a newer installed migration unless the caller completes it through a fresh
privileged command bound to the restored target, never elevating the serving connection, and MUST hold a restore
lock for its whole run. A database restore MUST read the target's registered purge-history tables before it overwrites the database, MUST
read the restored artifact's captured history, MUST read every retained report of the same recorded source and include
its captured history, and, when captured from a different database, MUST read the source's current history over a
connection the operator declares read-only, MUST apply that union, MUST reconcile a preserved history table with the
restored migration state before any forward migration, MUST re-apply every recorded purge inside the same guarded
operation, and MUST refuse an unreadable history or matching report, an unreachable cross-database source history, or
a purge with no database history, unless the request explicitly acknowledges that the recorded source database is
lost by typing its name; that acknowledgement MUST skip the source read, ignore any declared
`QS_BACKUPS_SOURCE_DB_URL`, apply the target's, retained reports' and artifact's history, and record the
latest recovery point supported by matching, readable evidence. When the source and its catalog
are both gone and no matching retained report is available, the restored artifact's capture is
the recovery point the operator can rely on. The acknowledgement MUST be explicit. Media sync MUST
copy the captured set, refuse a damaged capture, and name version 1 live reads. Backup directories MUST be 0700; dump, media, sidecar and lock files MUST be 0600.

**Disaster recovery policy.** The ability to restore after total database loss is the primary
requirement. Apply all available, verified purge history. An acknowledged lost-source restore
MAY proceed when deletion records newer than the available evidence were lost with the source.
The operator MUST be told that the restore can bring back organizations deleted after the
recovery point. A separate copy of every purge record is optional. Each recovery plan MUST
define a frequent backup schedule based on its acceptable data-loss window and include
event-driven backups, including a capture after a completed organization purge. Use the
existing backup workflow for those captures. A restore MUST bring back account data as held in the selected backup and MUST NOT replay account deletion or anonymization completed after that recovery point; the operator MUST accept that recovery point for account data, every recorded organization purge MUST still be replayed under the rule above, and operator-facing restore records MUST NOT contain an account's email address, username or display name. QuickScale MUST NOT include raw `pg_dump`/`pg_restore` child diagnostics in operator output or persisted records; it MUST report the stage, exit status and recovery-point identity, MAY retain QuickScale-authored stage, preflight, lookup and tooling messages with email addresses redacted and, for a post-restore system check, only its verified object labels and check ids while the read-only check carries the reason and hint, MUST render any other exception or check text as a fixed withheld message, MUST mark a stored restore-attempt detail as safe only when the current code wrote it and MUST withhold an unmarked detail whole, MUST carry a classified bridge failure through an explicit transport frame and withhold unmarked or malformed child output whole, and the documented read-only checks carry the detailed diagnosis.

**Interrupted restore recovery.** QuickScale MUST provide a documented, operator-run check and
reconciliation tool. The tool MAY clear the deploy-blocking replay marker under the target
lifecycle lease when it proves that the restore rolled back safely or that all required recovery
steps completed. Deployment MUST stay blocked while the outcome is ambiguous or mandatory
schema, history or replay work remains.
