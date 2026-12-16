"""Shared contract surface owned by ``quickscale_core``.

This subpackage is the canonical home for the module catalog and module
options normalization/validation helpers that the schema layer needs to
import. Owning these symbols in ``quickscale_core`` keeps the schema
files (and the future ``quickscale_core/schema/`` package) free of any
dependency on the CLI package.

Phase 0 of the QuickScale Phase 3 architecture improvements relocates the
``sanitize_module_options`` dispatcher, all ``normalize_*_module_options``
helpers, and the module catalog here. The CLI keeps backward-compatible
shims at its original import locations.
"""

from quickscale_core.contracts.module_catalog import (
    MODULE_CATALOG,
    ModuleCatalogEntry,
    find_not_ready_modules,
    get_discovered_module_entries,
    get_discovered_module_names,
    get_module_entry,
    get_module_readiness_reason,
)
from quickscale_core.contracts.module_discovery import (
    AUTHORITATIVE_MODULE_COUNT,
    ModulePresenceRecord,
    ModulePresenceState,
    authoritative_module_names,
    discover_module_presence,
    discover_shipped_module_names,
    discover_shipped_module_paths,
    validate_active_module_subset,
)
from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    CHECK_NOT_APPLICABLE,
    CHECK_PASSED,
    ContentCheckResult,
    check_applies,
    check_contract_content,
    check_manual_step_contents,
    declared_core_version,
    declared_package_step_satisfied,
    failed_content_checks,
    logging_handler_filter_problems,
    package_proof_problems_by_id,
    package_step_proof_problems,
    package_step_satisfied,
    recorded_content_check_failures,
    recorded_package_proof_failures,
    recorded_package_proof_problems,
    satisfied_declared_package_step_ids,
    satisfied_package_step_ids,
)
from quickscale_core.contracts.module_options import (
    ANALYTICS_PROVIDER_POSTHOG,
    BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION,
    BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION,
    BILLING_ENV_VAR_OPTION_NAMES,
    ENV_VAR_PORTABILITY_IGNORED,
    ENV_VAR_PORTABILITY_MANUAL,
    ENV_VAR_PORTABILITY_PORTABLE,
    IGNORED_ENV_EXACT,
    IGNORED_ENV_PREFIXES,
    NON_PORTABLE_ENV_CONTAINS,
    NON_PORTABLE_ENV_EXACT,
    NON_PORTABLE_ENV_PREFIXES,
    NOTIFICATIONS_RESEND_API_KEY_ENV_VAR_OPTION,
    NOTIFICATIONS_WEBHOOK_SECRET_ENV_VAR_OPTION,
    PORTABLE_ENV_EXACT,
    STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION,
    STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION,
    PORTABLE_ENV_PREFIXES,
    get_env_var_portability,
    sanitize_module_options,
)

__all__ = [
    # Module catalog
    "MODULE_CATALOG",
    "ModuleCatalogEntry",
    "find_not_ready_modules",
    "get_discovered_module_entries",
    "get_discovered_module_names",
    "get_module_entry",
    "get_module_readiness_reason",
    # Module discovery
    "AUTHORITATIVE_MODULE_COUNT",
    "ModulePresenceRecord",
    "ModulePresenceState",
    "authoritative_module_names",
    "discover_module_presence",
    "discover_shipped_module_names",
    "discover_shipped_module_paths",
    "validate_active_module_subset",
    # Analytics constants
    "ANALYTICS_PROVIDER_POSTHOG",
    # Backups constants
    "BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION",
    "BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
    # Billing constants
    "BILLING_ENV_VAR_OPTION_NAMES",
    # DR env-var portability constants
    "ENV_VAR_PORTABILITY_IGNORED",
    "ENV_VAR_PORTABILITY_MANUAL",
    "ENV_VAR_PORTABILITY_PORTABLE",
    "IGNORED_ENV_EXACT",
    "IGNORED_ENV_PREFIXES",
    "NON_PORTABLE_ENV_CONTAINS",
    "NON_PORTABLE_ENV_EXACT",
    "NON_PORTABLE_ENV_PREFIXES",
    "PORTABLE_ENV_EXACT",
    "PORTABLE_ENV_PREFIXES",
    # DR env-var portability function
    "get_env_var_portability",
    # Notifications option-name constants
    "NOTIFICATIONS_RESEND_API_KEY_ENV_VAR_OPTION",
    "NOTIFICATIONS_WEBHOOK_SECRET_ENV_VAR_OPTION",
    # Storage option-name constants
    "STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION",
    "STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION",
    # Sanitize dispatcher
    "sanitize_module_options",
    # Contract content/hash adoption checks
    "CHECK_FAILED",
    "CHECK_NOT_APPLICABLE",
    "CHECK_PASSED",
    "ContentCheckResult",
    "check_applies",
    "check_contract_content",
    "check_manual_step_contents",
    "declared_core_version",
    "declared_package_step_satisfied",
    "failed_content_checks",
    "logging_handler_filter_problems",
    "package_proof_problems_by_id",
    "package_step_proof_problems",
    "package_step_satisfied",
    "recorded_content_check_failures",
    "recorded_package_proof_failures",
    "recorded_package_proof_problems",
    "satisfied_declared_package_step_ids",
    "satisfied_package_step_ids",
]
