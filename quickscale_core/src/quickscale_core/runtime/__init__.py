"""
QuickScale runtime API facade — combined re-export surface.

This is the public import path for generated-project code and module-owned
adapters.  It re-exports all symbols from its sub-modules:

* ``runtime.dr`` — DR adapter functions, primitives, and all backup-dependent
  symbols (orchestration, recovery, persistence, verification).  The sub-module
  remains eager internally, but this combined facade loads it only when a DR
  symbol is requested.
* ``runtime.manifest`` — manifest resolver, assembler, social-manifest path
  constants, renderers, and wiring types.
* ``runtime.seam`` — the server-rendered module inventory and enabled-flag
  resolution for generated pages.  Pure functions over a settings-like object,
  loaded only when requested.
* ``runtime.conventions`` — the shared module-convention helpers (capability
  collection, startup checks, the one DRF error shape, and the scheduled-off
  refusal helper).  Loaded only when one
  of its symbols is requested, so a process without Django never imports it.
* ``runtime.extensions`` — the per-module extension-class resolver (setting
  lookup, subclass validation, one cached instance per module, its system
  check, and the eager check-registration helper).  Loaded only when one of
  its symbols is requested, so a process without Django never imports it.
* ``runtime.drf`` — the shared Django REST Framework helper classes (the one
  session authentication class, rule 9; the one list paginator and the one
  stable ordering filter, rule 9; and the one scoped throttle class, rule 32).
  Loaded only when one of its symbols is requested, so a process that never
  serves a JSON API never imports Django REST Framework.
* ``runtime.admin`` — the shared Django-admin mixin module admins reuse
  (read-only operational surfaces).  Loaded only when its symbol is requested,
  so a process without Django never imports it.
* ``runtime.redaction`` — the shared anonymization-redaction helpers,
  replacement sentinels, and the safe stored-detail marker used by restore
  output.  Pure string functions, loaded only when one of their symbols is
  requested.
* ``runtime.seo`` — the one SEO context builder shared by public views and
  sitemaps.  Loaded only when one of its symbols is requested.
* ``runtime._public_url`` — the canonical public-URL joiner
  (``absolute_public_url``) over the optional ``QS_SITE_BASE_URL`` origin.
  Loaded only when its symbol is requested.
* ``runtime.purge_records`` — the read-only legacy organization-purge record
  surface (read committed and provisional records plus the fixed project-state
  path), loaded only when one of its symbols is requested.
* ``runtime.purge_authority`` — the database purge-history registry and the
  shared purge error (registered history tables, dump exclusion, and restore
  re-application), loaded only when one of its symbols is requested.  The file
  journal that earlier releases wrote is retired.
* ``runtime.privilege`` — the one database-privilege and credential-scope
  classification: the sanctioned privileged-command set, the process mode, the
  bypass selector, the serving-process and maintenance-job scopes and the
  command-mode environment for a privileged child.  Django-free, so the facade
  imports it eagerly.

Module-owned adapters (e.g. ``quickscale_modules_social.adapter``) should
import from ``quickscale_core.runtime.manifest`` directly to avoid pulling
in the DR surface at import time and triggering circular imports.

Backward-compatible for the shipped surface: every symbol in ``__all__``
imports through this combined facade.  Per-module option resolvers are not
part of it: a module whose manifest owns its options resolves through
``resolve_manifest_module_options`` / ``build_generic_manifest_spec``, and the
auth, orgs, notifications, and social resolvers the facade once re-exported
were removed when their manifests took over.

``__all__`` is a hardcoded literal (the curated union of the sub-module
exports) so the module-core compatibility checker's static analysis can
resolve all symbols without Python import-time side effects.  The sub-modules
deliberately do not define their own ``__all__``: this facade is the single
declared surface, and duplicating the lists would be dead weight.
"""

from __future__ import annotations

import importlib
import typing

# Keep the manifest surface importable without loading runtime.dr.  This matters
# to installed apply: managed module adapters need manifest wiring before the
# generated project's Django dependency has been installed.  DR symbols remain
# eager inside dr.py and are loaded on first access through _load_dr().
from quickscale_core.runtime import manifest as _manifest  # noqa: F401
from quickscale_core.runtime.privilege import (
    MAINTENANCE_JOB_ENV_VAR as MAINTENANCE_JOB_ENV_VAR,
    PRIVILEGED_COMMANDS as PRIVILEGED_COMMANDS,
    PRIVILEGE_MODE_BYPASS as PRIVILEGE_MODE_BYPASS,
    PRIVILEGE_MODE_NON_DB as PRIVILEGE_MODE_NON_DB,
    PRIVILEGE_MODE_PRIVILEGED as PRIVILEGE_MODE_PRIVILEGED,
    PRIVILEGE_MODE_SERVING as PRIVILEGE_MODE_SERVING,
    SERVING_PROCESS_ENV_VAR as SERVING_PROCESS_ENV_VAR,
    MaintenanceCredentialError as MaintenanceCredentialError,
    bypass_rls_enabled as bypass_rls_enabled,
    maintenance_credentials_available as maintenance_credentials_available,
    maintenance_job_selected as maintenance_job_selected,
    mark_maintenance_job as mark_maintenance_job,
    privilege_mode as privilege_mode,
    privileged_command_environment as privileged_command_environment,
    require_maintenance_credentials as require_maintenance_credentials,
    serving_process_selected as serving_process_selected,
)

#: Symbols served lazily by ``runtime.conventions``.  The facade
#: resolves them without importing the DR sub-module, so a Django process that
#: only needs a convention helper never pays for the DR surface.
_LAZY_CONVENTIONS_SYMBOLS: frozenset[str] = frozenset(
    {
        "CAPABILITIES",
        "CapabilityDeclarationObserver",
        "CapabilityShape",
        "PersonalDataExclusion",
        "PersonalDataField",
        "PersonalDataTreatment",
        "collect_capabilities",
        "exception_handler",
        "module_settings_are_supplied",
        "register_module_checks",
        "register_module_settings_check",
        "require_scheduled_module_enabled",
    }
)

#: Symbols served lazily by ``runtime.extensions``.  A process that never
#: resolves a module extension never imports the setting, signal, and check
#: surfaces.
_LAZY_EXTENSIONS_SYMBOLS: frozenset[str] = frozenset(
    {"get_extension", "register_extension_check"}
)

#: Symbols served lazily by ``runtime.admin``.  Admin mixins drag in the
#: Django admin stack, so processes that never touch it never import it.
_LAZY_ADMIN_SYMBOLS: frozenset[str] = frozenset({"ReadOnlyAdminMixin"})

#: Symbols served lazily by ``runtime.drf``.  The DRF helper classes drag in
#: Django REST Framework, so processes that never serve a JSON API never
#: import it.
_LAZY_DRF_SYMBOLS: frozenset[str] = frozenset(
    {
        "PlainListPagination",
        "QuickscaleScopedRateThrottle",
        "QuickscaleSessionAuthentication",
        "StableOrderingFilter",
    }
)

#: Symbols served lazily by ``runtime.redaction``.  A process that
#: never scrubs stored identity never imports the redaction matchers.
_LAZY_REDACTION_SYMBOLS: frozenset[str] = frozenset(
    {
        "DELETED_ADDRESS",
        "REDACTED",
        "SAFE_RESTORE_DETAIL_PREFIX",
        "mark_safe_restore_detail",
        "redact_addresses",
        "redact_names",
        "replace_address",
        "safe_restore_detail",
    }
)

#: Symbols served lazily by ``runtime.seo``.  A process that renders no public
#: page never imports the SEO context builder.
_LAZY_SEO_SYMBOLS: frozenset[str] = frozenset({"Seo", "build_seo", "default_seo"})

#: Symbols served lazily by ``runtime._public_url``.  A process that builds
#: no public URL never imports the canonical-origin helpers.
_LAZY_PUBLIC_URL_SYMBOLS: frozenset[str] = frozenset({"absolute_public_url"})

#: Symbols served lazily by ``runtime.purge_records``.  A process that never
#: purges an organization never imports the durable purge-record helpers.
_LAZY_PURGE_RECORD_SYMBOLS: frozenset[str] = frozenset(
    {
        "PURGE_RECORD_SCHEMA_VERSION",
        "PurgeRecord",
        "PurgeRecordError",
        "get_purge_record_directory",
        "read_provisional_purge_records",
        "read_purge_records",
    }
)

#: Symbols served lazily by ``runtime.purge_authority``.  A process that never
#: records or restores a purge never imports the database history helpers.
_LAZY_PURGE_AUTHORITY_SYMBOLS: frozenset[str] = frozenset(
    {
        "LegacyPurgeJournalState",
        "PurgeAuthorityError",
        "PurgeHistoryRecord",
        "PurgeHistorySource",
        "RecordedPurgeSource",
        "RestoreAttempt",
        "finish_restore_attempt",
        "prepare_purge_history_restore",
        "register_dump_excluded_table",
        "register_recorded_purge_table",
        "registered_dump_excluded_tables",
        "registered_recorded_purge_sources",
        "registered_recorded_purge_tables",
        "read_legacy_purge_journal",
        "read_purge_history",
        "reapply_purge_history",
        "register_purge_history_table",
        "registered_purge_history_tables",
    }
)

# ---------------------------------------------------------------------------
# Public API — the curated hardcoded literal union of the runtime sub-module
# surfaces.  Kept as a literal so the static-analysis checker
# (check_module_core_compatibility.py) can resolve every symbol without
# importing the sub-modules.
#
# When adding a new public symbol to any runtime sub-module, add it here too.
# The compatibility checker will catch any mismatch.
# ---------------------------------------------------------------------------
__all__ = [
    # DR adapter surface (from dr)
    "ADAPTER_FUNCTIONS",
    "BackupError",
    "build_database_plan",
    "capture_snapshot",
    "execute_database_restore",
    "fetch_snapshot_report",
    "record_verification",
    "set_rollback_pin",
    "sync_media",
    # DR orchestration surface
    "BackupLockError",
    "BackupLockReleaseError",
    "StagedAdminRestoreUpload",
    "catalog_maintenance_lease",
    "restore_admission",
    "storage_owner_boundary_lease",
    "artifact_storage_owner_is_foreign",
    "refuse_unprovable_storage_owner",
    "lifecycle_lease",
    "lifecycle_lease_directory",
    "build_backup_filename",
    "build_backup_snapshot_report",
    "clear_backup_snapshot_rollback_pin",
    "create_backup",
    "delete_artifact_files",
    "download_backup_path",
    "get_backup_snapshot",
    "get_local_backup_directory",
    "prune_expired_backups",
    "record_backup_snapshot_verification",
    "report_backup_snapshot",
    "restore_admin_uploaded_backup",
    "restore_backup_artifact",
    "restore_backup_source",
    "_cleanup_admin_restore_upload_directory",
    "_get_authoritative_snapshot_for_artifact",
    "_resolve_admin_uploaded_restore_artifact",
    "_stage_admin_restore_upload",
    "set_backup_snapshot_rollback_pin",
    "sync_backup_snapshot_media",
    "validate_backup_artifact",
    # DR primitives surface
    "BackupConfigurationError",
    "BackupLookupError",
    "BackupPolicySnapshot",
    "BackupStageError",
    "SAFE_DR_ERROR_MARKER",
    "ShellCommandRunner",
    "safe_backup_failure_message",
    "safe_restore_failure_message",
    "_CAPTURE_OUTCOME_DUMP_ONLY",
    "_CAPTURE_OUTCOME_FAILED",
    "_CAPTURE_OUTCOME_FULL",
    "_sanitize_capture_report",
    # DR recovery surface
    "ArtifactLike",
    "BackupRestoreBlocked",
    "RemoteMaterializer",
    "ResolvedRestoreSource",
    "RestoreResult",
    "RestoreSourceResolutionMode",
    "RestoreWarning",
    # DR persistence surface
    "BackupArtifactPersistence",
    "BackupPolicyPersistence",
    "PersistedBackupArtifact",
    "PersistedBackupPolicy",
    "PersistedBackupSnapshot",
    "create_artifact",
    "create_snapshot",
    "ensure_default_policy",
    "get_backup_artifact",
    "get_authoritative_snapshot_for_artifact",
    "has_any_policy",
    "iter_expired_snapshots",
    "iter_expired_unlinked_artifacts",
    "load_default_policy",
    "refresh_snapshot",
    "register_backup_persistence",
    "resolve_admin_uploaded_restore_artifact",
    "save_artifact",
    "save_default_policy",
    "save_snapshot",
    "settings_policy_snapshot",
    "update_artifact_after_restore",
    # Module wiring spec (from manifest)
    "ModuleWiringSpec",
    "BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION",
    "BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
    "STRIPE_API_VERSION",
    "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
    "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
    # Manifest/resolver types
    "ResolvedOptions",
    "ResolverResult",
    "assemble_wiring_spec",
    "build_generic_manifest_spec",
    "collect_resolved_option_validation_issues",
    "load_module_manifest",
    "validate_module_options",
    "ManifestError",
    "projected_setting_names",
    "resolve_manifest_module_options",
    # Social-manifest path constants
    "SOCIAL_EMBEDS_PATH",
    "SOCIAL_INTEGRATION_BASE_PATH",
    "SOCIAL_INTEGRATION_EMBEDS_PATH",
    "SOCIAL_LINK_TREE_PATH",
    # Social-manifest surface
    "load_social_manifest",
    "render_social_managed_init_module",
    "render_social_managed_urls_module",
    "render_social_managed_views_module",
    "social_provider_supports_embeds",
    # Module-convention helpers (from conventions)
    "CAPABILITIES",
    "CapabilityDeclarationObserver",
    "CapabilityShape",
    "PersonalDataExclusion",
    "PersonalDataField",
    "PersonalDataTreatment",
    "collect_capabilities",
    "exception_handler",
    "module_settings_are_supplied",
    "register_module_checks",
    "register_module_settings_check",
    "require_scheduled_module_enabled",
    # Per-module extension classes (from extensions)
    "get_extension",
    "register_extension_check",
    # Shared admin behavior (from admin)
    "ReadOnlyAdminMixin",
    # Shared DRF helpers (from drf)
    "PlainListPagination",
    "QuickscaleScopedRateThrottle",
    "QuickscaleSessionAuthentication",
    "StableOrderingFilter",
    # Anonymization redaction helpers and sentinels (from redaction)
    "DELETED_ADDRESS",
    "REDACTED",
    "SAFE_RESTORE_DETAIL_PREFIX",
    "mark_safe_restore_detail",
    "redact_addresses",
    "redact_names",
    "replace_address",
    "safe_restore_detail",
    # Canonical public-URL joiner (from _public_url)
    "absolute_public_url",
    # SEO context builder (from seo)
    "Seo",
    "build_seo",
    "default_seo",
    # Durable purge-record surface (from purge_records)
    "PURGE_RECORD_SCHEMA_VERSION",
    "PurgeRecord",
    "PurgeRecordError",
    "get_purge_record_directory",
    "read_provisional_purge_records",
    "read_purge_records",
    # One database-privilege and credential-scope classification (from privilege)
    "MAINTENANCE_JOB_ENV_VAR",
    "PRIVILEGED_COMMANDS",
    "PRIVILEGE_MODE_BYPASS",
    "PRIVILEGE_MODE_NON_DB",
    "PRIVILEGE_MODE_PRIVILEGED",
    "PRIVILEGE_MODE_SERVING",
    "SERVING_PROCESS_ENV_VAR",
    "MaintenanceCredentialError",
    "bypass_rls_enabled",
    "maintenance_credentials_available",
    "maintenance_job_selected",
    "mark_maintenance_job",
    "privilege_mode",
    "privileged_command_environment",
    "require_maintenance_credentials",
    "serving_process_selected",
    # Durable purge-history surface (from purge_authority)
    "LegacyPurgeJournalState",
    "PurgeAuthorityError",
    "PurgeHistoryRecord",
    "PurgeHistorySource",
    "RecordedPurgeSource",
    "RestoreAttempt",
    "finish_restore_attempt",
    "prepare_purge_history_restore",
    "register_dump_excluded_table",
    "register_recorded_purge_table",
    "registered_dump_excluded_tables",
    "registered_recorded_purge_sources",
    "registered_recorded_purge_tables",
    "read_legacy_purge_journal",
    "read_purge_history",
    "reapply_purge_history",
    "register_purge_history_table",
    "registered_purge_history_tables",
]


def _load_dr() -> typing.Any:
    """Load and return the eager DR sub-module on first DR access."""
    return importlib.import_module("quickscale_core.runtime.dr")


def _load_conventions() -> typing.Any:
    """Load and return the convention helpers on first convention access."""
    return importlib.import_module("quickscale_core.runtime.conventions")


def _load_extensions() -> typing.Any:
    """Load and return the extension resolver on first extension access."""
    return importlib.import_module("quickscale_core.runtime.extensions")


def _load_admin() -> typing.Any:
    """Load and return the shared admin helpers on first admin access."""
    return importlib.import_module("quickscale_core.runtime.admin")


def _load_drf() -> typing.Any:
    """Load and return the shared DRF helper classes on first DRF access."""
    return importlib.import_module("quickscale_core.runtime.drf")


def _load_redaction() -> typing.Any:
    """Load and return the redaction helpers on first redaction access."""
    return importlib.import_module("quickscale_core.runtime.redaction")


def _load_seo() -> typing.Any:
    """Load and return the SEO context builder on first SEO access."""
    return importlib.import_module("quickscale_core.runtime.seo")


def _load_public_url() -> typing.Any:
    """Load and return the public-URL helpers on first public-URL access."""
    return importlib.import_module("quickscale_core.runtime._public_url")


def _load_purge_records() -> typing.Any:
    """Load and return the durable purge-record surface on first access."""
    return importlib.import_module("quickscale_core.runtime.purge_records")


def _load_purge_authority() -> typing.Any:
    """Load and return the durable purge-authority surface on first access."""
    return importlib.import_module("quickscale_core.runtime.purge_authority")


def __getattr__(name: str) -> typing.Any:
    """Resolve a facade attribute from the matching lazy sub-module."""
    if name == "manifest":
        return _manifest
    if hasattr(_manifest, name):
        return getattr(_manifest, name)
    if name == "seam":
        # The seam module is Django-free and served before the DR surface, so
        # a Django-less process (the CLI's generation path included) can import
        # it without loading the eager DR sub-module.
        return importlib.import_module("quickscale_core.runtime.seam")
    if name == "conventions":
        return _load_conventions()
    if name in _LAZY_CONVENTIONS_SYMBOLS:
        return getattr(_load_conventions(), name)
    if name == "extensions":
        return _load_extensions()
    if name in _LAZY_EXTENSIONS_SYMBOLS:
        return getattr(_load_extensions(), name)
    if name in _LAZY_ADMIN_SYMBOLS:
        return getattr(_load_admin(), name)
    if name in _LAZY_DRF_SYMBOLS:
        return getattr(_load_drf(), name)
    if name == "redaction":
        return _load_redaction()
    if name in _LAZY_REDACTION_SYMBOLS:
        return getattr(_load_redaction(), name)
    if name == "seo":
        return _load_seo()
    if name in _LAZY_SEO_SYMBOLS:
        return getattr(_load_seo(), name)
    if name in _LAZY_PUBLIC_URL_SYMBOLS:
        return getattr(_load_public_url(), name)
    if name == "purge_records":
        return _load_purge_records()
    if name in _LAZY_PURGE_RECORD_SYMBOLS:
        return getattr(_load_purge_records(), name)
    if name == "purge_authority":
        return _load_purge_authority()
    if name in _LAZY_PURGE_AUTHORITY_SYMBOLS:
        return getattr(_load_purge_authority(), name)
    dr_module = _load_dr()
    if name == "dr":
        return dr_module
    if hasattr(dr_module, name):
        return getattr(dr_module, name)
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)


def __dir__() -> list[str]:
    """Return sorted module.__all__ for dir()."""
    return sorted(__all__)
