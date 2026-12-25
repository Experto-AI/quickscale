"""Environment, deploy, and verification steps for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module reaches these helpers through this module.  The implementation
lives in private sibling modules grouped by concern (``_deploy_env_config``,
``_deploy_railway_plan``, ``_deploy_execution``); this module re-exports every
name the pre-split module defined, so existing import paths resolve through
this module and the names ``deployment_commands`` calls here stay patchable
here; helpers created by the split stay in the sibling that defines them, and
a collaborator a moved helper resolves is patched on that sibling.
"""

from __future__ import annotations

import click as click

from quickscale_cli.commands._deploy_env_config import (
    _DECOUPLE_TRUE_VALUES as _DECOUPLE_TRUE_VALUES,
    _LEGACY_RUNTIME_ROLE_VARIABLES as _LEGACY_RUNTIME_ROLE_VARIABLES,
    _SEALED_REDEPLOY_SETTINGS as _SEALED_REDEPLOY_SETTINGS,
    _configure_env_vars_step as _configure_env_vars_step,
    _existing_service_variables as _existing_service_variables,
    _local_media_without_allowance as _local_media_without_allowance,
    _module_credential_variables as _module_credential_variables,
    _refuse_retired_service_variables as _refuse_retired_service_variables,
    _refuse_sealed_deploy_settings as _refuse_sealed_deploy_settings,
    _refuse_unbootable_service_configuration as _refuse_unbootable_service_configuration,
    _railway_api as _railway_api,
    _railway_cli as _railway_cli,
    _railway_project as _railway_project,
    _runtime_role_variables as _runtime_role_variables,
    runtime_database_url as runtime_database_url,
)
from quickscale_cli.commands._deploy_execution import (
    _CHILD_TIMEOUT_MARKERS as _CHILD_TIMEOUT_MARKERS,
    _DEPLOY_SUBMISSION_MARKER as _DEPLOY_SUBMISSION_MARKER,
    _clear_deploy_submission as _clear_deploy_submission,
    _child_reported_timeout as _child_reported_timeout,
    _deploy_app_step as _deploy_app_step,
    _deploy_retry_command as _deploy_retry_command,
    _deploy_submission_marker_path as _deploy_submission_marker_path,
    _display_summary as _display_summary,
    _record_deploy_submission as _record_deploy_submission,
    _refuse_unreconciled_deploy_submission as _refuse_unreconciled_deploy_submission,
    _unknown_deploy_submission_message as _unknown_deploy_submission_message,
    _unreconciled_recovery_guidance as _unreconciled_recovery_guidance,
    _valid_deploy_submission_payload as _valid_deploy_submission_payload,
    _verify_deployment_step as _verify_deployment_step,
)
from quickscale_cli.commands._deploy_railway_plan import (
    _CONTRACT_PLAN_PATHS as _CONTRACT_PLAN_PATHS,
    _DESTRUCTIVE_PLAN_KINDS as _DESTRUCTIVE_PLAN_KINDS,
    _apply_service_settings_step as _apply_service_settings_step,
    _declared_iac_service_name as _declared_iac_service_name,
    _is_contract_plan_path as _is_contract_plan_path,
    _prove_railway_target as _prove_railway_target,
    _railway_service_settings as _railway_service_settings,
    _refuse_iac_service_mismatch as _refuse_iac_service_mismatch,
    _render_and_refuse_railway_plan as _render_and_refuse_railway_plan,
    _run_railway_config as _run_railway_config,
)
