"""Tests for quickscale_core.runtime — public re-export surface.

Verifies that all expected symbols are importable through the facade, that
the ``__all__`` export list matches the declared re-export surface, and that
the eagerly-imported DR surface satisfies the Caller-Parity Pass contract.
"""

from __future__ import annotations

from inspect import isclass, isfunction
import os
import subprocess
import sys

import pytest

from quickscale_core import runtime
from quickscale_core.runtime import dr as runtime_dr
from quickscale_core.runtime import manifest as runtime_manifest


# ===================================================================
# Re-export completeness
# ===================================================================


class TestRuntimeAllExport:
    """Verify that ``runtime.__all__`` matches the expected public surface."""

    def test_all_is_defined(self) -> None:
        assert hasattr(runtime, "__all__")
        assert isinstance(runtime.__all__, list)

    def test_all_contains_dr_adapter_functions(self) -> None:
        dr_symbols = {
            "ADAPTER_FUNCTIONS",
            "BackupError",
            "build_database_plan",
            "capture_snapshot",
            "execute_database_restore",
            "fetch_snapshot_report",
            "record_verification",
            "set_rollback_pin",
            "sync_media",
        }
        assert dr_symbols.issubset(runtime.__all__), (
            f"Missing DR symbols: {dr_symbols - set(runtime.__all__)}"
        )

    def test_all_contains_backup_orchestration_surface(self) -> None:
        backup_symbols = {
            "BackupLockError",
            "BackupLockReleaseError",
            "StagedAdminRestoreUpload",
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
            "set_backup_snapshot_rollback_pin",
            "sync_backup_snapshot_media",
            "validate_backup_artifact",
            "BackupConfigurationError",
            "BackupPolicySnapshot",
            "ShellCommandRunner",
            "ArtifactLike",
            "BackupRestoreBlocked",
            "RemoteMaterializer",
            "ResolvedRestoreSource",
            "RestoreResult",
            "RestoreSourceResolutionMode",
            "RestoreWarning",
        }
        assert backup_symbols.issubset(runtime.__all__), (
            f"Missing backup symbols: {backup_symbols - set(runtime.__all__)}"
        )

    def test_all_contains_persistence_surface(self) -> None:
        """DR persistence surface symbols are in __all__."""
        persistence_symbols = {
            "BackupArtifactPersistence",
            "BackupPolicyPersistence",
            "PersistedBackupArtifact",
            "load_default_policy",
            "register_backup_persistence",
            "resolve_admin_uploaded_restore_artifact",
            "save_default_policy",
            "settings_policy_snapshot",
        }
        assert persistence_symbols.issubset(runtime.__all__), (
            f"Missing persistence symbols: {persistence_symbols - set(runtime.__all__)}"
        )

    def test_all_contains_social_surface(self) -> None:
        social_symbols = {
            "SOCIAL_EMBEDS_PATH",
            "SOCIAL_INTEGRATION_BASE_PATH",
            "SOCIAL_INTEGRATION_EMBEDS_PATH",
            "SOCIAL_LINK_TREE_PATH",
            "ModuleWiringSpec",
            "BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
            "ResolverResult",
            "assemble_wiring_spec",
            "load_social_manifest",
            "render_social_managed_init_module",
            "render_social_managed_urls_module",
            "render_social_managed_views_module",
            "resolve_manifest_module_options",
            "social_provider_supports_embeds",
        }
        assert social_symbols.issubset(runtime.__all__), (
            f"Missing social symbols: {social_symbols - set(runtime.__all__)}"
        )

    def test_all_contains_manifest_adapter_contract_surface(self) -> None:
        adapter_symbols = {
            "collect_resolved_option_validation_issues",
            "load_module_manifest",
            "validate_module_options",
        }
        assert adapter_symbols.issubset(runtime.__all__), (
            f"Missing manifest adapter symbols: {adapter_symbols - set(runtime.__all__)}"
        )

    def test_all_no_unexpected_symbols(self) -> None:
        """Each symbol in ``__all__`` is accounted for in the known surface.

        If this test fails, a new symbol was added to ``__all__`` without
        being listed in the test — update the test's expected set.
        """
        expected = {
            "absolute_public_url",
            "ADAPTER_FUNCTIONS",
            "ArtifactLike",
            "BackupArtifactPersistence",
            "BackupConfigurationError",
            "BackupError",
            "BackupLockError",
            "BackupLockReleaseError",
            "BackupLookupError",
            "BackupPolicyPersistence",
            "BackupPolicySnapshot",
            "BackupRestoreBlocked",
            "BackupStageError",
            "CAPABILITIES",
            "CapabilityDeclarationObserver",
            "CapabilityShape",
            "DELETED_ADDRESS",
            "LegacyPurgeJournalState",
            "ModuleWiringSpec",
            "BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
            "PersistedBackupArtifact",
            "PersistedBackupPolicy",
            "PersistedBackupSnapshot",
            "PlainListPagination",
            "PURGE_RECORD_SCHEMA_VERSION",
            "PurgeAuthorityError",
            "PurgeHistoryRecord",
            "PurgeHistorySource",
            "PurgeRecord",
            "RecordedPurgeSource",
            "RestoreAttempt",
            "SAFE_DR_ERROR_MARKER",
            "finish_restore_attempt",
            "PurgeRecordError",
            "QuickscaleScopedRateThrottle",
            "QuickscaleSessionAuthentication",
            "REDACTED",
            "SAFE_RESTORE_DETAIL_PREFIX",
            "mark_safe_restore_detail",
            "redact_addresses",
            "safe_backup_failure_message",
            "safe_restore_detail",
            "safe_restore_failure_message",
            "StableOrderingFilter",
            "PersonalDataExclusion",
            "PersonalDataField",
            "PersonalDataTreatment",
            "RemoteMaterializer",
            "ResolvedOptions",
            "ResolverResult",
            "ManifestError",
            "ReadOnlyAdminMixin",
            "ResolvedRestoreSource",
            "RestoreResult",
            "RestoreSourceResolutionMode",
            "RestoreWarning",
            "SOCIAL_EMBEDS_PATH",
            "SOCIAL_INTEGRATION_BASE_PATH",
            "SOCIAL_INTEGRATION_EMBEDS_PATH",
            "SOCIAL_LINK_TREE_PATH",
            "Seo",
            "ShellCommandRunner",
            "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
            "STRIPE_API_VERSION",
            "StagedAdminRestoreUpload",
            "catalog_maintenance_lease",
            "restore_admission",
            "storage_owner_boundary_lease",
            "artifact_storage_owner_is_foreign",
            "refuse_unprovable_storage_owner",
            "lifecycle_lease",
            "lifecycle_lease_directory",
            "_CAPTURE_OUTCOME_DUMP_ONLY",
            "_CAPTURE_OUTCOME_FAILED",
            "_CAPTURE_OUTCOME_FULL",
            "_sanitize_capture_report",
            "_cleanup_admin_restore_upload_directory",
            "_get_authoritative_snapshot_for_artifact",
            "_resolve_admin_uploaded_restore_artifact",
            "_stage_admin_restore_upload",
            "assemble_wiring_spec",
            "build_generic_manifest_spec",
            "build_backup_filename",
            "build_seo",
            "build_backup_snapshot_report",
            "build_database_plan",
            "capture_snapshot",
            "clear_backup_snapshot_rollback_pin",
            "collect_capabilities",
            "collect_resolved_option_validation_issues",
            "create_artifact",
            "create_backup",
            "create_snapshot",
            "default_seo",
            "delete_artifact_files",
            "download_backup_path",
            "ensure_default_policy",
            "exception_handler",
            "execute_database_restore",
            "fetch_snapshot_report",
            "get_backup_artifact",
            "get_backup_snapshot",
            "get_extension",
            "get_authoritative_snapshot_for_artifact",
            "get_local_backup_directory",
            "get_purge_record_directory",
            "has_any_policy",
            "iter_expired_snapshots",
            "iter_expired_unlinked_artifacts",
            "load_default_policy",
            "load_module_manifest",
            "load_social_manifest",
            "module_settings_are_supplied",
            "prepare_purge_history_restore",
            "projected_setting_names",
            "prune_expired_backups",
            "read_legacy_purge_journal",
            "read_purge_history",
            "read_purge_records",
            "reapply_purge_history",
            "redact_names",
            "read_provisional_purge_records",
            "refresh_snapshot",
            "record_backup_snapshot_verification",
            "record_verification",
            "register_backup_persistence",
            "register_dump_excluded_table",
            "register_extension_check",
            "register_module_checks",
            "register_module_settings_check",
            "register_purge_history_table",
            "register_recorded_purge_table",
            "registered_dump_excluded_tables",
            "registered_purge_history_tables",
            "registered_recorded_purge_sources",
            "registered_recorded_purge_tables",
            "require_scheduled_module_enabled",
            "render_social_managed_init_module",
            "render_social_managed_urls_module",
            "render_social_managed_views_module",
            "replace_address",
            "report_backup_snapshot",
            "resolve_admin_uploaded_restore_artifact",
            "resolve_manifest_module_options",
            "restore_admin_uploaded_backup",
            "restore_backup_artifact",
            "restore_backup_source",
            "save_artifact",
            "save_default_policy",
            "save_snapshot",
            "settings_policy_snapshot",
            "set_backup_snapshot_rollback_pin",
            "set_rollback_pin",
            "social_provider_supports_embeds",
            "sync_backup_snapshot_media",
            "sync_media",
            "update_artifact_after_restore",
            "validate_backup_artifact",
            "validate_module_options",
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
        }
        actual = set(runtime.__all__)
        assert actual == expected, (
            f"Unexpected difference: added={actual - expected}, "
            f"missing={expected - actual}"
        )


# ===================================================================
# Individual symbol type checks
# ===================================================================


class TestRuntimeSymbolTypes:
    """Verify that each re-exported symbol is the correct type."""

    def test_backup_error_is_exception_class(self) -> None:
        assert isclass(runtime.BackupError)
        assert issubclass(runtime.BackupError, Exception)

    def test_adapter_functions_is_dict(self) -> None:
        assert isinstance(runtime.ADAPTER_FUNCTIONS, dict)

    def test_dr_functions_are_callable(self) -> None:
        for name in (
            "capture_snapshot",
            "fetch_snapshot_report",
            "record_verification",
            "set_rollback_pin",
            "build_database_plan",
            "execute_database_restore",
            "sync_media",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert callable(symbol), f"runtime.{name} is not callable"

    def test_social_paths_are_strings(self) -> None:
        for name in (
            "SOCIAL_LINK_TREE_PATH",
            "SOCIAL_EMBEDS_PATH",
            "SOCIAL_INTEGRATION_BASE_PATH",
            "SOCIAL_INTEGRATION_EMBEDS_PATH",
        ):
            symbol = getattr(runtime, name)
            assert isinstance(symbol, str), f"runtime.{name} is not a string"

    def test_resolver_result_is_class(self) -> None:
        assert isclass(runtime.ResolverResult)

    def test_module_wiring_spec_is_class(self) -> None:
        assert isclass(runtime.ModuleWiringSpec)

    def test_assemble_wiring_spec_is_callable(self) -> None:
        assert callable(runtime.assemble_wiring_spec)

    def test_generic_manifest_surface_is_callable(self) -> None:
        assert callable(runtime.build_generic_manifest_spec)

    def test_relocated_adapter_manifest_surface_is_accessible(self) -> None:
        for name in (
            "BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
            "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
            "resolve_manifest_module_options",
        ):
            assert hasattr(runtime, name), f"runtime.{name} is not accessible"

    def test_manifest_error_is_exception_class(self) -> None:
        assert issubclass(runtime.ManifestError, Exception)

    def test_load_social_manifest_is_callable(self) -> None:
        assert callable(runtime.load_social_manifest)

    def test_render_functions_are_callable(self) -> None:
        for name in (
            "render_social_managed_init_module",
            "render_social_managed_urls_module",
            "render_social_managed_views_module",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert callable(symbol), f"runtime.{name} is not callable"

    def test_social_provider_supports_embeds_is_function(self) -> None:
        assert isfunction(runtime.social_provider_supports_embeds)

    def test_resolve_manifest_module_options_is_callable(self) -> None:
        assert callable(runtime.resolve_manifest_module_options)

    def test_projected_setting_names_is_callable(self) -> None:
        assert callable(runtime.projected_setting_names)

    def test_manifest_adapter_contracts_are_callable(self) -> None:
        for name in (
            "load_module_manifest",
            "validate_module_options",
        ):
            assert callable(getattr(runtime, name)), f"runtime.{name} is not callable"

    def test_storage_environment_contracts_are_strings(self) -> None:
        for name in (
            "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
            "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
        ):
            assert isinstance(getattr(runtime, name), str), (
                f"runtime.{name} is not a string"
            )

    def test_convention_helpers_are_callable(self) -> None:
        for name in (
            "collect_capabilities",
            "exception_handler",
            "register_module_checks",
            "register_module_settings_check",
            "require_scheduled_module_enabled",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert callable(symbol), f"runtime.{name} is not callable"

    def test_personal_data_records_are_classes(self) -> None:
        for name in (
            "PersonalDataExclusion",
            "PersonalDataField",
            "PersonalDataTreatment",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert isclass(symbol), f"runtime.{name} is not a class"

    # ------------------------------------------------------------------
    # Persistence surface types
    # ------------------------------------------------------------------

    def test_persistence_protocols_are_classes(self) -> None:
        for name in (
            "BackupArtifactPersistence",
            "BackupPolicyPersistence",
            "PersistedBackupArtifact",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert isclass(symbol), f"runtime.{name} is not a class"

    def test_persistence_functions_are_callable(self) -> None:
        for name in (
            "load_default_policy",
            "register_backup_persistence",
            "resolve_admin_uploaded_restore_artifact",
            "save_default_policy",
            "settings_policy_snapshot",
        ):
            symbol = getattr(runtime, name, None)
            assert symbol is not None, f"runtime.{name} is None"
            assert callable(symbol), f"runtime.{name} is not callable"


# ===================================================================
# Importable-by-name verification
# ===================================================================


class TestRuntimeImportable:
    """Each symbol in ``__all__`` can be accessed by name from the facade."""

    @pytest.mark.parametrize(
        "symbol_name",
        [
            "ADAPTER_FUNCTIONS",
            "BackupArtifactPersistence",
            "BackupError",
            "BackupPolicyPersistence",
            "DELETED_ADDRESS",
            "LegacyPurgeJournalState",
            "ModuleWiringSpec",
            "PersistedBackupArtifact",
            "REDACTED",
            "PersonalDataExclusion",
            "PersonalDataField",
            "PersonalDataTreatment",
            "ResolverResult",
            "SOCIAL_EMBEDS_PATH",
            "SOCIAL_INTEGRATION_BASE_PATH",
            "SOCIAL_INTEGRATION_EMBEDS_PATH",
            "SOCIAL_LINK_TREE_PATH",
            "assemble_wiring_spec",
            "build_database_plan",
            "capture_snapshot",
            "collect_capabilities",
            "exception_handler",
            "execute_database_restore",
            "fetch_snapshot_report",
            "get_extension",
            "iter_expired_snapshots",
            "iter_expired_unlinked_artifacts",
            "load_default_policy",
            "load_module_manifest",
            "load_social_manifest",
            "redact_names",
            "record_verification",
            "register_backup_persistence",
            "register_extension_check",
            "register_module_checks",
            "register_module_settings_check",
            "require_scheduled_module_enabled",
            "render_social_managed_init_module",
            "render_social_managed_urls_module",
            "render_social_managed_views_module",
            "replace_address",
            "resolve_admin_uploaded_restore_artifact",
            "resolve_manifest_module_options",
            "save_default_policy",
            "settings_policy_snapshot",
            "set_rollback_pin",
            "social_provider_supports_embeds",
            "sync_media",
            "validate_module_options",
        ],
    )
    def test_symbol_accessible(self, symbol_name: str) -> None:
        assert hasattr(runtime, symbol_name), f"runtime.{symbol_name} is not accessible"
        assert getattr(runtime, symbol_name) is not None, (
            f"runtime.{symbol_name} is None"
        )


class TestManifestFacade:
    """Verify the paired manifest and root runtime facade contracts."""

    _CONTRACT_NAMES = (
        "ModuleWiringSpec",
        "ResolverResult",
        "assemble_wiring_spec",
        "build_generic_manifest_spec",
        "load_module_manifest",
        "validate_module_options",
        "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
        "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
    )

    def test_manifest_exports_only_public_contract_names(self) -> None:
        """The sub-module exposes its contract without a duplicate ``__all__``.

        The combined ``runtime`` facade owns the single declared surface; the
        manifest sub-module deliberately declares none.
        """
        exported = {name for name in dir(runtime_manifest) if not name.startswith("_")}
        assert set(self._CONTRACT_NAMES).issubset(exported)
        assert not hasattr(runtime_manifest, "__all__")

    def test_canonical_identity_through_both_facades(self) -> None:
        from quickscale_core.contracts import module_options
        from quickscale_core.manifest import (
            assembler,
            entry_point,
            option_validation,
            resolver,
        )
        from quickscale_core import module_wiring

        canonical = {
            "ModuleWiringSpec": module_wiring,
            "ResolverResult": resolver,
            "assemble_wiring_spec": assembler,
            "build_generic_manifest_spec": entry_point,
            "load_module_manifest": entry_point,
            "validate_module_options": option_validation,
            "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION": module_options,
            "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION": module_options,
        }
        for name in self._CONTRACT_NAMES:
            canonical_obj = getattr(canonical[name], name)
            assert getattr(runtime_manifest, name) is canonical_obj
            assert getattr(runtime, name) is canonical_obj

    def test_direct_import_and_getattr_are_paired(self) -> None:
        from quickscale_core.runtime import (
            ModuleWiringSpec,
            ResolverResult,
            assemble_wiring_spec,
            build_generic_manifest_spec,
            load_module_manifest,
            validate_module_options,
            STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION,
            STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION,
        )
        from quickscale_core.runtime.manifest import (
            ModuleWiringSpec as manifest_wiring_spec,
            ResolverResult as manifest_resolver_result,
            assemble_wiring_spec as manifest_assembler,
            build_generic_manifest_spec as manifest_generic_builder,
            load_module_manifest as manifest_module_loader,
            validate_module_options as manifest_option_validator,
            STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION as manifest_access_option,
            STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION as manifest_secret_option,
        )

        root_values = (
            ModuleWiringSpec,
            ResolverResult,
            assemble_wiring_spec,
            build_generic_manifest_spec,
            load_module_manifest,
            validate_module_options,
            STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION,
            STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION,
        )
        manifest_values = (
            manifest_wiring_spec,
            manifest_resolver_result,
            manifest_assembler,
            manifest_generic_builder,
            manifest_module_loader,
            manifest_option_validator,
            manifest_access_option,
            manifest_secret_option,
        )
        assert root_values == manifest_values

    def test_dir_exposes_contracts_without_loading_dr(self) -> None:
        assert set(self._CONTRACT_NAMES).issubset(set(dir(runtime_manifest)))
        assert set(self._CONTRACT_NAMES).issubset(set(runtime.__dir__()))

    def test_manifest_contract_access_is_lazy_with_respect_to_dr(self) -> None:
        core_src = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
        )
        code = (
            "import sys\n"
            f"sys.path.insert(0, {core_src!r})\n"
            "from quickscale_core import runtime\n"
            "assert 'quickscale_core.runtime.dr' not in sys.modules\n"
            "from quickscale_core.runtime import manifest\n"
            "assert 'quickscale_core.runtime.dr' not in sys.modules\n"
            "names = (\n"
            "    'ModuleWiringSpec',\n"
            "    'ResolverResult',\n"
            "    'assemble_wiring_spec',\n"
            "    'build_generic_manifest_spec',\n"
            "    'load_module_manifest',\n"
            "    'validate_module_options',\n"
            "    'STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION',\n"
            "    'STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION',\n"
            ")\n"
            "for name in names:\n"
            "    assert getattr(manifest, name) is getattr(runtime, name)\n"
            "assert 'quickscale_core.runtime.dr' not in sys.modules\n"
            "assert set(names).issubset(set(dir(runtime)))\n"
            "assert 'quickscale_core.runtime.dr' not in sys.modules\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, (
            f"Manifest facade loaded runtime.dr (rc={result.returncode}):\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )


# ===================================================================
# dr sub-module — eager import surface / __dir__
# ===================================================================


class TestRuntimeDrEagerSurface:
    """The DR sub-module uses direct eager imports — not lazy
    ``__getattr__``.

    All formerly-lazy symbols are now module-level names in
    ``runtime.dr`` via direct ``from X import Y`` statements.
    """

    def test_orchestration_symbols_are_module_attributes(self) -> None:
        """Key orchestration symbols exist as direct module attributes on dr."""
        for name in (
            "BackupLockError",
            "BackupLockReleaseError",
            "StagedAdminRestoreUpload",
            "create_backup",
            "build_backup_filename",
            "delete_artifact_files",
            "prune_expired_backups",
            "restore_backup_artifact",
            "restore_admin_uploaded_backup",
            "validate_backup_artifact",
        ):
            assert hasattr(runtime_dr, name), (
                f"runtime_dr.{name} is not a module attribute"
            )

    def test_primitives_symbols_are_module_attributes(self) -> None:
        for name in (
            "BackupConfigurationError",
            "BackupPolicySnapshot",
            "ShellCommandRunner",
        ):
            assert hasattr(runtime_dr, name), (
                f"runtime_dr.{name} is not a module attribute"
            )

    def test_recovery_symbols_are_module_attributes(self) -> None:
        for name in (
            "ArtifactLike",
            "BackupRestoreBlocked",
            "RemoteMaterializer",
            "ResolvedRestoreSource",
            "RestoreResult",
            "RestoreSourceResolutionMode",
            "RestoreWarning",
        ):
            assert hasattr(runtime_dr, name), (
                f"runtime_dr.{name} is not a module attribute"
            )

    def test_persistence_symbols_are_module_attributes(self) -> None:
        for name in (
            "BackupArtifactPersistence",
            "BackupPolicyPersistence",
            "PersistedBackupArtifact",
            "load_default_policy",
            "register_backup_persistence",
            "save_default_policy",
            "settings_policy_snapshot",
        ):
            assert hasattr(runtime_dr, name), (
                f"runtime_dr.{name} is not a module attribute"
            )

    def test_verification_symbols_are_module_attributes(self) -> None:
        for name in (
            "_build_clear_rollback_pin_fields",
            "_build_verification_payload",
            "_compute_rollback_pin_fields",
            "_validate_verification_inputs",
        ):
            assert hasattr(runtime_dr, name), (
                f"runtime_dr.{name} is not a module attribute"
            )

    def test_unknown_symbol_raises_attribute_error_on_module(self) -> None:
        with pytest.raises(AttributeError):
            _ = runtime_dr.nonexistent_symbol_xyz_789

    def test_dir_includes_all_exported_symbols(self) -> None:
        result = runtime_dr.__dir__()
        expected = sorted(name for name in vars(runtime_dr) if not name.startswith("_"))
        assert result == expected


# ===================================================================
# Caller-Parity Pass
# ===================================================================


class TestCallerParityPassEagerSurface:
    """Complete caller-parity verification that every eagerly-imported symbol
    satisfies its public contract:

    * Canonical identity: each dr- or runtime-exported symbol **is** the
      same object as the canonical definition in the engine sub-module.
    * ``from ... import`` works for all public and private symbols.
    * ``getattr`` / ``hasattr`` works through ``runtime.__getattr__``
      delegation.
    * ``dir()`` includes all exported symbols.
    * ``AttributeError`` is raised for unknown names.
    * The registration seam ``register_backup_persistence`` accepts the
      ``(artifacts, policies)`` signature.
    """

    # ------------------------------------------------------------------
    # Section 1: Canonical identity — every runtime.dr public name matches
    # its engine sub-module definition.
    # ------------------------------------------------------------------

    @pytest.mark.parametrize(
        "name, canonical_module",
        [
            # Orchestration
            ("BackupLockError", "quickscale_core.dr_engine.orchestration"),
            ("BackupLockReleaseError", "quickscale_core.dr_engine.orchestration"),
            ("StagedAdminRestoreUpload", "quickscale_core.dr_engine.orchestration"),
            ("build_backup_filename", "quickscale_core.dr_engine.orchestration"),
            ("build_backup_snapshot_report", "quickscale_core.dr_engine.orchestration"),
            ("create_backup", "quickscale_core.dr_engine.orchestration"),
            ("delete_artifact_files", "quickscale_core.dr_engine.orchestration"),
            ("download_backup_path", "quickscale_core.dr_engine.orchestration"),
            ("get_backup_snapshot", "quickscale_core.dr_engine.orchestration"),
            ("get_local_backup_directory", "quickscale_core.dr_engine.orchestration"),
            ("prune_expired_backups", "quickscale_core.dr_engine.orchestration"),
            (
                "record_backup_snapshot_verification",
                "quickscale_core.dr_engine.orchestration",
            ),
            ("report_backup_snapshot", "quickscale_core.dr_engine.orchestration"),
            (
                "restore_admin_uploaded_backup",
                "quickscale_core.dr_engine.orchestration",
            ),
            ("restore_backup_artifact", "quickscale_core.dr_engine.orchestration"),
            ("restore_backup_source", "quickscale_core.dr_engine.orchestration"),
            (
                "set_backup_snapshot_rollback_pin",
                "quickscale_core.dr_engine.orchestration",
            ),
            ("sync_backup_snapshot_media", "quickscale_core.dr_engine.orchestration"),
            ("validate_backup_artifact", "quickscale_core.dr_engine.orchestration"),
            # Primitives
            ("BackupConfigurationError", "quickscale_core.dr_engine.primitives"),
            ("BackupPolicySnapshot", "quickscale_core.dr_engine.primitives"),
            ("ShellCommandRunner", "quickscale_core.dr_engine.primitives"),
            # Recovery
            ("ArtifactLike", "quickscale_core.dr_engine.recovery"),
            ("BackupRestoreBlocked", "quickscale_core.dr_engine.recovery"),
            ("RemoteMaterializer", "quickscale_core.dr_engine.recovery"),
            ("ResolvedRestoreSource", "quickscale_core.dr_engine.recovery"),
            ("RestoreResult", "quickscale_core.dr_engine.recovery"),
            ("RestoreSourceResolutionMode", "quickscale_core.dr_engine.recovery"),
            ("RestoreWarning", "quickscale_core.dr_engine.recovery"),
            # Persistence
            ("BackupArtifactPersistence", "quickscale_core.dr_engine.persistence"),
            ("BackupPolicyPersistence", "quickscale_core.dr_engine.persistence"),
            ("PersistedBackupArtifact", "quickscale_core.dr_engine.persistence"),
            ("load_default_policy", "quickscale_core.dr_engine.persistence"),
            ("register_backup_persistence", "quickscale_core.dr_engine.persistence"),
            ("save_default_policy", "quickscale_core.dr_engine.persistence"),
            ("settings_policy_snapshot", "quickscale_core.dr_engine.persistence"),
        ],
    )
    def test_canonical_identity_dr(self, name: str, canonical_module: str) -> None:
        """Symbol exported from runtime.dr **is** the same object as the
        canonical definition in the engine sub-module."""
        import importlib

        canonical = importlib.import_module(canonical_module)
        canonical_obj = getattr(canonical, name)

        dr_obj = getattr(runtime_dr, name)
        assert dr_obj is canonical_obj, (
            f"runtime_dr.{name} is not the same object as {canonical_module}.{name}"
        )

    # ------------------------------------------------------------------
    # Section 2: Root runtime identity — every DR export from
    # ``runtime`` **is** the same object as ``runtime.dr.<name>``.
    # ------------------------------------------------------------------

    def test_runtime_delegates_to_dr(self) -> None:
        """For a representative sample of DR symbols, runtime.<name>
        returns the same object as runtime.dr.<name>."""
        sample = [
            "BackupLockError",
            "BackupConfigurationError",
            "ArtifactLike",
            "BackupArtifactPersistence",
            "create_backup",
            "register_backup_persistence",
            "save_default_policy",
        ]
        for name in sample:
            dr_obj = getattr(runtime_dr, name)
            rt_obj = getattr(runtime, name)
            assert rt_obj is dr_obj, f"runtime.{name} is not runtime.dr.{name}"

    # ------------------------------------------------------------------
    # Section 3: ``from ... import`` works for public and private symbols.
    # ------------------------------------------------------------------

    def test_from_import_public_symbol(self) -> None:
        """from quickscale_core.runtime.dr import <public> works."""
        from quickscale_core.runtime.dr import (
            BackupLockError,
            create_backup,
            register_backup_persistence,
            save_default_policy,
        )

        assert BackupLockError is runtime_dr.BackupLockError
        assert create_backup is runtime_dr.create_backup
        assert register_backup_persistence is runtime_dr.register_backup_persistence
        assert save_default_policy is runtime_dr.save_default_policy

    def test_from_import_private_symbol(self) -> None:
        """from quickscale_core.runtime.dr import <private> works."""
        from quickscale_core.runtime.dr import (
            _build_env_var_manifest,
            _cleanup_admin_restore_upload_directory,
            _compute_sha256,
            _validate_verification_inputs,
        )

        assert _build_env_var_manifest is runtime_dr._build_env_var_manifest
        assert (
            _cleanup_admin_restore_upload_directory
            is runtime_dr._cleanup_admin_restore_upload_directory
        )
        assert _compute_sha256 is runtime_dr._compute_sha256
        assert _validate_verification_inputs is runtime_dr._validate_verification_inputs

    def test_from_import_private_symbol_from_runtime_facade(self) -> None:
        """from quickscale_core.runtime import <private> works through
        runtime.__getattr__ delegation."""
        from quickscale_core.runtime import (
            _build_env_var_manifest,
            _cleanup_admin_restore_upload_directory,
            _compute_sha256,
        )

        assert _build_env_var_manifest is runtime_dr._build_env_var_manifest
        assert (
            _cleanup_admin_restore_upload_directory
            is runtime_dr._cleanup_admin_restore_upload_directory
        )
        assert _compute_sha256 is runtime_dr._compute_sha256

    # ------------------------------------------------------------------
    # Section 4: ``getattr`` / ``hasattr`` through runtime delegation.
    # ------------------------------------------------------------------

    def test_getattr_public_symbols_via_runtime(self) -> None:
        from django.conf import settings as django_settings

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )
        for name in runtime.__all__:
            assert hasattr(runtime, name), f"runtime has no attribute {name}"
            obj = getattr(runtime, name)
            assert obj is not None

    def test_getattr_unknown_raises_attribute_error(self) -> None:
        with pytest.raises(AttributeError):
            _ = runtime.nonexistent_symbol_xyz_789

    # ------------------------------------------------------------------
    # Section 5: ``dir()`` behavior.
    # ------------------------------------------------------------------

    def test_runtime_dir_includes_all_exported_symbols(self) -> None:
        result = runtime.__dir__()
        assert sorted(result) == sorted(runtime.__all__)

    def test_dr_dir_includes_all_exported_symbols(self) -> None:
        result = runtime_dr.__dir__()
        expected = sorted(name for name in vars(runtime_dr) if not name.startswith("_"))
        assert sorted(result) == expected

    # ------------------------------------------------------------------
    # Section 6: ``register_backup_persistence`` accepts the
    # ``(artifacts, policies)`` signature — verifiable by introspection.
    # ------------------------------------------------------------------

    def test_register_backup_persistence_signature(self) -> None:
        """register_backup_persistence accepts (artifacts, policies)."""
        import inspect

        sig = inspect.signature(runtime_dr.register_backup_persistence)
        param_names = list(sig.parameters.keys())
        assert param_names == ["artifacts", "policies"], (
            f"Expected parameters (artifacts, policies), got {param_names}"
        )

    # ------------------------------------------------------------------
    # Section 7: Fresh subprocess proves eager imports do not require
    # the backups module.  Runs a subprocess with DJANGO_SETTINGS_MODULE
    # cleared and the backups source tree blocked, then imports a
    # representative subset of the DR runtime surface.
    # ------------------------------------------------------------------

    def test_subprocess_blocking_backups_module(self) -> None:
        """A fresh Python subprocess that cannot import
        quickscale_modules_backups can still import and access
        representative DR surface symbols.

        The subprocess clears DJANGO_SETTINGS_MODULE, prepends the
        workspace source directories for core, and blocks the backups
        module source to prove seam-level imports (orchestration,
        recovery, persistence, primitives, verification) do not require
        Django settings or the backups module at import time.
        """
        import os
        import subprocess
        import sys

        # Locate the workspace source directories for the subprocess
        core_src = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
        )
        workspace_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        modules_src = os.path.join(
            workspace_root, "quickscale_modules", "backups", "src"
        )

        code = (
            "import sys\n"
            "import os\n"
            "\n"
            f"_core_src = {core_src!r}\n"
            "if _core_src not in sys.path:\n"
            "    sys.path.insert(0, _core_src)\n"
            "\n"
            "sys.path = [p for p in sys.path if 'quickscale_modules_backups' not in p]\n"
            "\n"
            f"_backups_src = {modules_src!r}\n"
            "if _backups_src in sys.path:\n"
            "    sys.path.remove(_backups_src)\n"
            "sys.path = [p for p in sys.path if 'quickscale_modules' not in p or 'backups' not in p]\n"
            "\n"
            "os.environ.pop('DJANGO_SETTINGS_MODULE', None)\n"
            "\n"
            "from quickscale_core.runtime.dr import (\n"
            "    BackupConfigurationError,\n"
            "    BackupPolicySnapshot,\n"
            "    ShellCommandRunner,\n"
            "    ArtifactLike,\n"
            "    BackupRestoreBlocked,\n"
            "    RemoteMaterializer,\n"
            "    ResolvedRestoreSource,\n"
            "    RestoreResult,\n"
            "    RestoreSourceResolutionMode,\n"
            "    RestoreWarning,\n"
            "    BackupArtifactPersistence,\n"
            "    BackupPolicyPersistence,\n"
            "    PersistedBackupArtifact,\n"
            "    load_default_policy,\n"
            "    register_backup_persistence,\n"
            "    save_default_policy,\n"
            "    _build_clear_rollback_pin_fields,\n"
            "    _build_verification_payload,\n"
            "    _compute_rollback_pin_fields,\n"
            "    _validate_verification_inputs,\n"
            ")\n"
            "\n"
            "from quickscale_core.dr_engine.primitives import (\n"
            "    BackupConfigurationError as _canon_bc,\n"
            ")\n"
            "assert BackupConfigurationError is _canon_bc\n"
            "\n"
            "from quickscale_core.dr_engine.recovery import (\n"
            "    ArtifactLike as _canon_al,\n"
            ")\n"
            "assert ArtifactLike is _canon_al\n"
            "\n"
            "from quickscale_core.dr_engine.persistence import (\n"
            "    BackupArtifactPersistence as _canon_bap,\n"
            ")\n"
            "assert BackupArtifactPersistence is _canon_bap\n"
            "\n"
            "from quickscale_core.dr_engine.verification import (\n"
            "    _validate_verification_inputs as _canon_vvi,\n"
            ")\n"
            "assert _validate_verification_inputs is _canon_vvi\n"
            "\n"
            "import inspect\n"
            "sig = inspect.signature(register_backup_persistence)\n"
            "assert list(sig.parameters.keys()) == ['artifacts', 'policies']\n"
            "\n"
            "print('ALL CHECKS PASSED')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, (
            f"Subprocess failed (rc={result.returncode}):\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )
        assert "ALL CHECKS PASSED" in result.stdout, (
            f"Not all checks passed: {result.stdout}"
        )

    # ------------------------------------------------------------------
    # Section 8: Verify every symbol imported by services.py lines 20-128
    # is accessible through the facade.
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Section 9: modules-absent runtime proof. Proves that
    # the full core DR surface loads cleanly with zero quickscale_modules
    # available, and fail-hard paths raise BackupConfigurationError.
    # ------------------------------------------------------------------

    def test_subprocess_modules_absent_fail_hard(self) -> None:
        """Fresh isolated subprocess with ALL quickscale_modules blocked can
        still import core DR surface, and fail-hard persistence access raises
        BackupConfigurationError.

        Eliminates the prior fragile sys.path filtering by adding a
        deterministic premise proof: before any core import, the subprocess
        explicitly asserts that ``quickscale_modules_backups`` is
        **not** importable.  If a module package leaks through (e.g. from an
        editable install), the premise check fails immediately with a clear
        message rather than silently invalidating the test.

        This is strictly stronger than the prior backups-only block test:
        it proves core has zero import-time dependency on any module, and
        that the fail-hard registry rejects unconfigured access at runtime.
        """
        import os
        import subprocess
        import sys

        core_src = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "src",
        )

        code = (
            "import sys\n"
            "import os\n"
            "\n"
            f"_core_src = {core_src!r}\n"
            "if _core_src not in sys.path:\n"
            "    sys.path.insert(0, _core_src)\n"
            "\n"
            "# Strip potential module-resolving paths from sys.path\n"
            "sys.path = [p for p in sys.path if 'quickscale_modules' not in p]\n"
            "\n"
            "# --- Deterministic premise proof ---\n"
            "# Prove no quickscale_modules_<name> package is importable\n"
            "# before relying on that premise for the facade imports.\n"
            "try:\n"
            "    import quickscale_modules_backups  # type: ignore[import-untyped]\n"
            "    print('FAIL: quickscale_modules_backups was importable '\n"
            "          '— modules-absent premise violated')\n"
            "    sys.exit(1)\n"
            "except ImportError:\n"
            "    pass  # Expected — no modules available\n"
            "\n"
            "os.environ.pop('DJANGO_SETTINGS_MODULE', None)\n"
            "\n"
            "# 1. Eager imports work without any module available\n"
            "from quickscale_core.runtime.dr import (\n"
            "    BackupConfigurationError,\n"
            "    BackupPolicySnapshot,\n"
            "    ShellCommandRunner,\n"
            "    ArtifactLike,\n"
            "    BackupRestoreBlocked,\n"
            "    RemoteMaterializer,\n"
            "    ResolvedRestoreSource,\n"
            "    RestoreResult,\n"
            "    RestoreSourceResolutionMode,\n"
            "    RestoreWarning,\n"
            "    BackupArtifactPersistence,\n"
            "    BackupPolicyPersistence,\n"
            "    PersistedBackupArtifact,\n"
            "    load_default_policy,\n"
            "    register_backup_persistence,\n"
            "    save_default_policy,\n"
            ")\n"
            "\n"
            "# 2. The runtime facade itself also loads cleanly\n"
            "from quickscale_core import runtime\n"
            "assert hasattr(runtime, 'BackupConfigurationError')\n"
            "assert hasattr(runtime, 'load_default_policy')\n"
            "\n"
            "# 3. Fail-hard: accessing persistence before registration raises\n"
            "try:\n"
            "    load_default_policy()\n"
            "    print('FAIL: load_default_policy should have raised')\n"
            "    sys.exit(1)\n"
            "except BackupConfigurationError as exc:\n"
            "    # Expected — persistence is not configured\n"
            "    assert 'not configured' in str(exc), f'Unexpected message: {exc}'\n"
            "\n"
            "# 4. Registration function is importable and works\n"
            "# (We don't actually register since we have no real impl)\n"
            "import inspect\n"
            "sig = inspect.signature(register_backup_persistence)\n"
            "assert list(sig.parameters.keys()) == ['artifacts', 'policies']\n"
            "\n"
            "print('ALL CHECKS PASSED')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, (
            f"Subprocess failed (rc={result.returncode}):\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )
        assert "ALL CHECKS PASSED" in result.stdout, (
            f"Not all checks passed: {result.stdout}"
        )

    def test_services_imports_accessible_via_runtime(self) -> None:
        """Every symbol imported by services.py lines 20-128 is accessible
        via quickscale_core.runtime."""
        # These are the complete set of imports from services.py lines 20-128
        services_imports = [
            "_ENV_VAR_MANIFEST_FILENAME",
            "_MEDIA_SYNC_MANIFEST_FILENAME",
            "_PROMOTION_VERIFICATION_FILENAME",
            "_RELEASE_METADATA_FILENAME",
            "_REQUIRED_POSTGRESQL_MAJOR",
            "_REQUIRED_SNAPSHOT_SIDECAR_FILENAMES",
            "_SNAPSHOT_DB_DIRECTORY_NAME",
            "_SNAPSHOTS_DIRECTORY_NAME",
            "ArtifactLike",
            "BackupConfigurationError",
            "BackupError",
            "BackupLockError",
            "BackupPolicySnapshot",
            "BackupRestoreBlocked",
            "RemoteMaterializer",
            "ResolvedRestoreSource",
            "RestoreResult",
            "RestoreSourceResolutionMode",
            "RestoreWarning",
            "ShellCommandRunner",
            "StagedAdminRestoreUpload",
            "_build_clear_rollback_pin_fields",
            "_build_env_var_manifest",
            "_build_media_sync_manifest",
            "_build_pg_dump_command",
            "_build_pg_restore_command",
            "_build_policy_snapshot_from_model",
            "_build_release_metadata",
            "_build_snapshot_child_descriptor",
            "_build_snapshot_full_backup_contract",
            "_build_snapshot_local_root",
            "_build_snapshot_remote_root",
            "_build_verification_payload",
            "_cleanup_admin_restore_upload_directory",
            "_cleanup_local_backup_file",
            "_clear_appended_artifact_note",
            "_collect_local_backup_validation_issues",
            "_collect_module_versions",
            "_compute_rollback_pin_fields",
            "_compute_sha256",
            "_database_engine_family",
            "_database_server_version_query",
            "_delete_private_remote_key",
            "_detect_restore_file_format",
            "_dump_postgresql_database",
            "_ensure_operator_supplied_custom_archive_valid",
            "_ensure_postgresql_18_restore_runtime",
            "_execute_restore_for_resolved_source",
            "_expected_backup_format_for_engine",
            "_extract_any_major_version",
            "_extract_leading_major_version",
            "_get_git_revision",
            "_get_postgresql_tool_version",
            "_get_project_slug",
            "_get_restore_compatibility_issues",
            "_get_restore_source_compatibility_issues",
            "_get_restore_source_validation_issues",
            "_get_source_environment",
            "_is_path_within_root",
            "_load_snapshot_sidecar_payload",
            "_materialize_private_remote_key",
            "_mint_snapshot_id",
            "_normalize_restore_file_path",
            "_path_uses_symlink_within_root",
            "_postgresql_18_client_tooling_guidance",
            "_read_setting_value",
            "_record_prune_failure_without_masking_success",
            "_relative_snapshot_child_path",
            "_release_backup_lock",
            "_replace_policy_remote_prefix",
            "_resolve_admin_uploaded_restore_artifact",
            "_resolve_private_remote_credentials",
            "_resolve_restore_source",
            "_restore_execution_allowed",
            "_rollback_remote_upload_after_persistence_failure",
            "_run_shell_command",
            "_snapshot_sidecar_path",
            "_stage_admin_restore_upload",
            "_upload_to_private_remote",
            "_validate_policy_snapshot_internal",
            "_validate_verification_inputs",
            "_write_json_file",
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
            "set_backup_snapshot_rollback_pin",
            "sync_backup_snapshot_media",
            "validate_backup_artifact",
        ]
        for name in services_imports:
            assert hasattr(runtime, name), (
                f"runtime.{name} is not accessible — services.py imports it"
            )
            rt_obj = getattr(runtime, name)
            assert rt_obj is not None, f"runtime.{name} is None"
            # Verify delegation: runtime.<name> is runtime.dr.<name>
            dr_obj = getattr(runtime_dr, name)
            assert rt_obj is dr_obj, f"runtime.{name} is not runtime.dr.{name}"
