"""Railway CLI interaction utilities for deployment.

The implementation lives in private sibling modules grouped by concern
(``_railway_cli``, ``_railway_poetry``, ``_railway_project``); this module re-exports public names for unchanged import paths and resolves
collaborators through the sibling modules that define them (decisions.md,
Split-Facade Seams).
"""

from __future__ import annotations


from quickscale_core.utils.poetry_env import (
    build_isolated_poetry_env as build_isolated_poetry_env,
)

from quickscale_cli.utils._railway_api import (
    RailwayApiError as RailwayApiError,
    RailwayLink as RailwayLink,
    ServiceInstanceSettings as ServiceInstanceSettings,
    prove_railway_deploy_target as prove_railway_deploy_target,
    read_service_instance as read_service_instance,
    resolve_railway_link as resolve_railway_link,
)
from quickscale_cli.utils._railway_cli import (
    MINIMUM_RAILWAY_CLI_VERSION as MINIMUM_RAILWAY_CLI_VERSION,
    RAILWAY_SELECTOR_ENV_VARS as RAILWAY_SELECTOR_ENV_VARS,
    RailwayLinkState as RailwayLinkState,
    check_railway_cli_version as check_railway_cli_version,
    deploy_railway_service as deploy_railway_service,
    get_railway_cli_version as get_railway_cli_version,
    get_railway_link_state as get_railway_link_state,
    get_railway_project_info as get_railway_project_info,
    install_railway_cli as install_railway_cli,
    is_npm_installed as is_npm_installed,
    is_railway_authenticated as is_railway_authenticated,
    is_railway_cli_installed as is_railway_cli_installed,
    is_railway_project_initialized as is_railway_project_initialized,
    login_railway_cli_browserless as login_railway_cli_browserless,
    run_railway_command as run_railway_command,
    set_railway_variable as set_railway_variable,
    set_railway_variables_batch as set_railway_variables_batch,
    upgrade_railway_cli as upgrade_railway_cli,
)
from quickscale_cli.utils._railway_poetry import (
    check_poetry_lock_consistency as check_poetry_lock_consistency,
    fix_poetry_lock as fix_poetry_lock,
)
from quickscale_cli.utils._railway_project import (
    check_uncommitted_changes as check_uncommitted_changes,
    generate_django_secret_key as generate_django_secret_key,
    generate_railway_domain as generate_railway_domain,
    get_app_service_name as get_app_service_name,
    get_deployment_url as get_deployment_url,
    get_railway_variables as get_railway_variables,
    get_railway_variable_definition as get_railway_variable_definition,
    has_railway_iac_file as has_railway_iac_file,
    has_railway_link_marker as has_railway_link_marker,
    link_database_to_service as link_database_to_service,
    verify_dockerfile as verify_dockerfile,
    verify_no_railway_config_file as verify_no_railway_config_file,
    verify_railway_dependencies as verify_railway_dependencies,
)
