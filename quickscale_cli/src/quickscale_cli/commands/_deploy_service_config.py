"""Environment, deploy, and verification steps for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import ast
import json
import os
import secrets
import shlex
import sys
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import click


import quickscale_core.generator.runtime_database as _runtime_database
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import pathlib as _pathlib
from quickscale_core.contracts.module_discovery import (
    ImproperlyConfigured as _ConfigurationError,
)
from quickscale_core.manifest import (
    RailwayServiceSettings,
    load_project_contract_vintage,
)
from quickscale_core.contracts.resolvers import resolve_manifest_module_options
from quickscale_core.generator.ci_environment import ci_environment_entries
from quickscale_core.runtime._env_retirement import require_no_retired_env_vars
from quickscale_core.runtime.env import ALLOW_LOCAL_MEDIA_ENV_VAR


#: Runtime-role variables retired by the QS_ rename.  A service that still
#: carries only these is an unmigrated deployment; the deploy must refuse
#: rather than generate a new password and rotate the live role underneath
#: the old deployment.
_LEGACY_RUNTIME_ROLE_VARIABLES: tuple[str, ...] = (
    "RUNTIME_DATABASE_URL",
    "RUNTIME_DB_ROLE",
    "RUNTIME_DB_PASSWORD",
)


def runtime_database_url(postgres_service: str, password: str) -> str:
    """Build QS_RUNTIME_DB_URL for the restricted runtime role.

    Host, port and database are Railway reference variables on the PostgreSQL
    service, resolved by Railway at deploy time. The generated predeploy.sh
    creates or updates the role from QS_RUNTIME_DB_ROLE and
    QS_RUNTIME_DB_PASSWORD before it applies the schema, and the generated
    start.sh serves under the restricted URL with the superuser connection
    stripped.
    The password is percent-encoded, so an operator-set value containing URL
    metacharacters (``@``, ``:``, ``/``, ``%``, ``#``) keeps the URL valid.
    """
    ref = postgres_service
    return (
        f"postgresql://{_runtime_database.QS_RUNTIME_DB_ROLE}:{quote(password, safe='')}"
        f"@${{{{{ref}.PGHOST}}}}:${{{{{ref}.PGPORT}}}}/${{{{{ref}.PGDATABASE}}}}"
    )


def _existing_service_variables(app_service: str) -> dict[str, str | None]:
    """Return the app service's current Railway variables or fail hard."""
    try:
        variables = _railway_project.get_railway_variables(app_service)
    except Exception as exc:
        raise click.ClickException(
            f"Unable to read Railway variables for service '{app_service}': {exc}"
        ) from exc
    if variables is None:
        raise click.ClickException(
            f"Unable to read Railway variables for service '{app_service}'."
        )
    return variables


def _refuse_retired_service_variables(
    existing: Mapping[str, str | None] | None,
) -> None:
    """Refuse a service whose Railway variable map carries a retired name.

    The startup guard refuses every present retired name, so the preflight
    reuses it on the live variable map before the deploy's first remote
    mutation: a service left on any retired name would otherwise pass the
    deploy and then fail its predeploy, leaving the old release serving.  The
    runtime-role names get their own refusal first because it also explains
    the live-password rotation the deploy would otherwise cause; the guard
    then covers every other retired name (the module settings and core names
    it names replacements for).  Old values are never read as fallback
    configuration.
    """
    if not existing:
        return
    legacy_variables = [
        name for name in _LEGACY_RUNTIME_ROLE_VARIABLES if name in existing
    ]
    current_variables = (
        "QS_RUNTIME_DB_URL" in existing or "QS_RUNTIME_DB_PASSWORD" in existing
    )
    if legacy_variables and not current_variables:
        raise click.ClickException(
            "The Railway service still uses the retired runtime-role variable(s) "
            f"{', '.join(legacy_variables)}. Re-set them as QS_RUNTIME_DB_URL, "
            "QS_RUNTIME_DB_ROLE and QS_RUNTIME_DB_PASSWORD with the same values, then "
            "stop before deleting the old names (`variable delete` triggers a "
            "deployment) and remove them only at the separately gated step; "
            "see docs/deployment/railway.md."
        )
    try:
        # The retired-name check reads names only, never values, so a
        # sealed (None) value blanks to "" without losing its presence.
        require_no_retired_env_vars(
            environ={name: value or "" for name, value in existing.items()}
        )
    except _ConfigurationError as exc:
        raise click.ClickException(
            f"{exc} STOP before deleting retired Railway variables: "
            "`variable delete` accepts no `--skip-deploys` and triggers a "
            "deployment, so remove each old name only at the separately gated "
            "step when that deployment is safe (see docs/deployment/railway.md)."
        ) from exc


#: ``python-decouple``'s true spellings: the generated production settings
#: read the local-media allowance with ``cast=bool``.
_DECOUPLE_TRUE_VALUES = frozenset({"1", "true", "yes", "y", "on", "t"})


def _module_credential_variables(
    module_options: Mapping[str, Mapping[str, Any] | None],
) -> list[tuple[str, str]]:
    """Return ``(module, variable)`` for every enabled module's credential.

    Each module's ``ci_env`` declaration names the options whose resolved
    value is the environment variable its startup check requires while the
    module is enabled; a renamed ``*_env_var`` option is followed.  A module
    whose ``enabled`` option resolves false reads no credential.
    """
    required: list[tuple[str, str]] = []
    for module_name in sorted(module_options):
        options = dict(module_options[module_name] or {})
        resolved = resolve_manifest_module_options(module_name, options)
        if resolved.get("enabled") is False:
            continue
        for variable in ci_environment_entries([module_name], {module_name: options}):
            required.append((module_name, variable))
    return required


def _local_media_without_allowance(
    module_options: Mapping[str, Mapping[str, Any] | None],
    service_variables: Mapping[str, str | None],
) -> bool:
    """Return whether production serving would refuse container-local media.

    Without the storage module, or with its ``local`` backend, the default
    storage is ``FileSystemStorage``, which production serving refuses unless
    the service sets the documented local-media allowance.
    """
    if "storage" in module_options:
        options = dict(module_options["storage"] or {})
        resolved = resolve_manifest_module_options("storage", options)
        if resolved.get("enabled") is not False and resolved.get("backend") != "local":
            return False
    allowance = str(service_variables.get(ALLOW_LOCAL_MEDIA_ENV_VAR) or "")
    return allowance.strip().lower() not in _DECOUPLE_TRUE_VALUES


def _refuse_unbootable_service_configuration(
    app_service: str,
    module_options: Mapping[str, Mapping[str, Any] | None],
    service_variables: Mapping[str, str | None],
    *,
    link: _railway_api.RailwayLink,
    retry_flags: str = "",
) -> None:
    """Refuse the deploy when the serving process could not start.

    A module's startup check refuses to boot while the module is enabled and
    its vendor credential is empty, and production serving refuses
    container-local media.  On Railway both surface only as a pre-deploy
    crash loop, one module at a time, so the deploy names every gap up front
    with the command that closes it.
    """

    def _credential_missing(variable: str) -> bool:
        # A sealed value (None) is present on the service and readable by
        # the serving process: only presence matters at boot, so it is
        # not missing. An absent name or a blank readable value is.
        if variable not in service_variables:
            return True
        value = service_variables[variable]
        return isinstance(value, str) and not value.strip()

    missing = [
        (module, variable)
        for module, variable in _module_credential_variables(module_options)
        if _credential_missing(variable)
    ]
    local_media = _local_media_without_allowance(module_options, service_variables)
    if not missing and not local_media:
        return
    lines = [f"Service '{app_service}' would fail to start; nothing was deployed."]
    if missing:
        lines.append("Enabled modules need these variables on the service:")
        lines.extend(f"   • {variable} ({module})" for module, variable in missing)
        lines.append("Set each value through stdin (never as an argument):")
        lines.extend(
            f"   printf '%s' \"$VALUE\" | railway variable set {variable} --stdin "
            f"--project {link.project_id} --environment {link.environment_id} "
            f"--service {link.service_id} --skip-deploys"
            for _module, variable in missing
        )
        lines.append(
            "Or turn a module off in quickscale.yml (enabled: false) and run "
            "'quickscale apply'."
        )
    if local_media:
        lines.append(
            "Media uses container-local storage, which production serving refuses "
            "because every redeploy wipes it. Configure the storage module with "
            f"the s3 or r2 backend, or set {ALLOW_LOCAL_MEDIA_ENV_VAR}=1 only on a "
            "development or test service that accepts the loss."
        )
    lines.append(
        f"Then re-run 'quickscale deploy railway --project-name {app_service}"
        f"{retry_flags}'."
    )
    raise click.ClickException("\n".join(lines))


_SEALED_REDEPLOY_SETTINGS = (
    "DJANGO_SETTINGS_MODULE",
    "SECRET_KEY",
    "QS_RUNTIME_DB_PASSWORD",
    "QS_RUNTIME_DB_URL",
)


def _refuse_sealed_deploy_settings(
    existing_vars: Mapping[str, str | None] | None,
) -> None:
    """Refuse a redeploy whose required readable settings are sealed.

    Classified on the initial live read, before any remote mutation:
    redeploy must read these settings to preserve them, and a sealed
    (present but unreadable, ``None``) value cannot be preserved by
    regenerating or deriving a replacement. Presence-only checks
    elsewhere (retired names, bootability credentials, verification)
    keep treating sealed values as present.
    """
    if not existing_vars:
        return
    sealed = [
        name
        for name in _SEALED_REDEPLOY_SETTINGS
        if name in existing_vars and existing_vars[name] is None
    ]
    if sealed:
        raise click.ClickException(
            "The service carries sealed (unreadable) setting(s): "
            f"{', '.join(sealed)}. Their current values cannot be read to "
            "preserve them across a redeploy. Unseal each variable or "
            "replace it with a readable value, then re-run the deploy; "
            "nothing was changed on the service."
        )


def _runtime_role_variables(
    postgres_service: str, existing: Mapping[str, str | None]
) -> dict[str, str]:
    """Return the runtime-role variables to set, honouring what already exists.

    - ``QS_RUNTIME_DB_URL`` set without ``QS_RUNTIME_DB_PASSWORD``: the role is
      operator-managed, so nothing is written.
    - ``QS_RUNTIME_DB_PASSWORD`` already set: it is reused, so a re-deploy never
      rotates the password underneath the container still serving traffic.
    - Otherwise a new URL-safe (hex) password is generated.
    - A sealed (present but unreadable, ``None``) password or URL refuses
      before any write: reusing it is impossible and replacing it would
      rotate the live role password or overwrite an operator-managed URL.
    """
    _refuse_retired_service_variables(existing)
    if (
        "QS_RUNTIME_DB_PASSWORD" in existing
        and existing["QS_RUNTIME_DB_PASSWORD"] is None
    ):
        raise click.ClickException(
            "QS_RUNTIME_DB_PASSWORD is set on the service but sealed, so "
            "its value cannot be read to reuse it. Unseal the variable "
            "(or rotate the database role password deliberately) and "
            "re-run the deploy; replacing it silently would rotate the "
            "live role password."
        )
    if "QS_RUNTIME_DB_URL" in existing and existing["QS_RUNTIME_DB_URL"] is None:
        raise click.ClickException(
            "QS_RUNTIME_DB_URL is set on the service but sealed, so its "
            "value cannot be read to prove it matches the runtime role. "
            "Unseal the variable or replace it with a readable "
            "operator-managed URL, then re-run the deploy."
        )
    if existing.get("QS_RUNTIME_DB_URL") and not existing.get("QS_RUNTIME_DB_PASSWORD"):
        return {}
    password = existing.get("QS_RUNTIME_DB_PASSWORD") or secrets.token_hex(24)
    return {
        "QS_RUNTIME_DB_ROLE": _runtime_database.QS_RUNTIME_DB_ROLE,
        "QS_RUNTIME_DB_PASSWORD": password,
        "QS_RUNTIME_DB_URL": runtime_database_url(postgres_service, password),
    }


def _configure_env_vars_step(
    app_service: str,
    domain_name: str | None,
    postgres_service: str = "Postgres",
    existing_vars: Mapping[str, str | None] | None = None,
    settings_package: str | None = None,
    verify: Callable[[], None] | None = None,
) -> None:
    """Configure environment variables in batch, including the runtime DB role.

    ``settings_package`` is the admitted project package supplied by the
    caller: recorded state when present, else the stateless package
    resolved from admitted desired/Dockerfile evidence.  An existing
    ``DJANGO_SETTINGS_MODULE`` is left alone, so an operator's manual
    correction survives re-deploys; the service name is only a last
    resort when no package evidence is available.
    """
    if existing_vars is None:
        raise click.ClickException(
            f"Railway variables for service '{app_service}' were not loaded."
        )

    click.echo(f"Setting variables for service: {app_service}")
    click.echo("💡 Setting all variables at once to minimize deployments")

    # DJANGO_SETTINGS_MODULE must name the project's own package; deriving it
    # from the service name breaks projects whose package differs. A sealed
    # existing value cannot be read to keep it, and deriving a replacement
    # would silently change the settings module the service boots with.
    if (
        "DJANGO_SETTINGS_MODULE" in existing_vars
        and existing_vars["DJANGO_SETTINGS_MODULE"] is None
    ):
        raise click.ClickException(
            "DJANGO_SETTINGS_MODULE is set on the service but sealed, so "
            "its existing value cannot be read to preserve it. Unseal the "
            "variable or set it to a readable value, then re-run the deploy."
        )
    if "SECRET_KEY" in existing_vars and existing_vars["SECRET_KEY"] is None:
        raise click.ClickException(
            "SECRET_KEY is set on the service but sealed, so its existing "
            "value cannot be read to reuse it. Unseal the variable (or "
            "rotate it deliberately) and re-run the deploy; generating a "
            "replacement would invalidate existing sessions."
        )
    settings_module = str(existing_vars.get("DJANGO_SETTINGS_MODULE") or "").strip()
    if not settings_module:
        package = settings_package or app_service.replace("-", "_")
        settings_module = f"{package}.settings.production"

    env_vars = {
        "SECRET_KEY": existing_vars.get("SECRET_KEY")
        or _railway_project.generate_django_secret_key(),
        "DEBUG": "False",
        "DJANGO_SETTINGS_MODULE": settings_module,
    }

    runtime_vars = _runtime_role_variables(postgres_service, existing_vars)
    env_vars.update(runtime_vars)

    if domain_name:
        env_vars["ALLOWED_HOSTS"] = domain_name

    success, failed_keys = _railway_cli.set_railway_variables_batch(
        env_vars, service=app_service, verify=verify
    )

    if success:
        click.secho("✅ All environment variables configured successfully", fg="green")
        for key in env_vars:
            if key in ("SECRET_KEY", "QS_RUNTIME_DB_PASSWORD"):
                state = "reused" if existing_vars.get(key) else "generated"
                click.echo(f"   • {key}=<{state}>")
            elif key == "QS_RUNTIME_DB_URL":
                click.echo(
                    f"   • {key}=<{_runtime_database.QS_RUNTIME_DB_ROLE} "
                    f"@ {postgres_service}>"
                )
            else:
                click.echo(f"   • {key}={env_vars[key]}")
        if not runtime_vars:
            click.echo(
                "   • QS_RUNTIME_DB_URL: operator-managed (QS_RUNTIME_DB_PASSWORD unset), left unchanged"
            )
        click.echo(
            "💡 Variables are set without triggering a deployment. The deploy step below will start one."
        )
    else:
        click.secho(
            "❌ Error: Some environment variables could not be set — "
            "deployment aborted",
            fg="red",
            err=True,
        )
        if failed_keys:
            click.echo("Failed variables:", err=True)
            for key in failed_keys:
                click.echo(f"   • {key}", err=True)
        click.echo(
            "💡 Set variables securely with: railway variable set KEY --stdin",
            err=True,
        )
        sys.exit(1)


def _railway_service_settings() -> RailwayServiceSettings:
    """Return the packaged contract's Railway settings, failing closed."""
    try:
        vintage = load_project_contract_vintage()
    except Exception as error:
        raise click.ClickException(
            f"Unable to read the generated-project contract's Railway settings: {error}"
        ) from error
    if vintage.railway is None:
        raise click.ClickException(
            "The installed quickscale-core contract declares no Railway service "
            "settings. Install a release that ships the typed 'railway' block and "
            "re-run the deploy."
        )
    return vintage.railway


#: Leaf paths in a structured plan change's details that belong to the
#: project contract's Railway service settings, plus the HTTP healthcheck
#: type the generated file declares.  An update touching any other leaf
#: changes a setting the generated file does not own (for example the
#: service ``source`` connection, which the file deliberately omits).
_CONTRACT_PLAN_PATHS = frozenset(
    {
        "deploy.startCommand",
        "deploy.preDeployCommand",
        "deploy.healthcheckPath",
        "deploy.healthcheckTimeout",
        "deploy.healthcheckType",
        "deploy.restartPolicyType",
        "deploy.restartPolicyMaxRetries",
    }
)

#: Structured change kinds that remove a resource or variable.
_DESTRUCTIVE_PLAN_KINDS = frozenset({"resource.delete", "variable.delete"})


def _is_contract_plan_path(path: str) -> bool:
    """Return whether a structured change detail path is contract-owned."""
    return any(
        path == allowed or path.startswith(f"{allowed}.")
        for allowed in _CONTRACT_PLAN_PATHS
    )


def _render_and_refuse_railway_plan(
    output: str, app_service: str | None = None, retry_flags: str = ""
) -> list[str]:
    """Classify a structured ``railway config plan --json`` output.

    Returns the human-readable plan lines.  Raises before any apply when
    the plan is destructive (a ``destructive`` severity or a delete kind),
    when an update touches a setting outside the project contract's
    Railway settings, or when the output is not a well-formed structured
    response the deploy can prove safe.  Classification uses the
    structured operation kinds and detail leaf paths, never substrings in
    resource names or summaries.
    """
    retry = (
        f"quickscale deploy railway --project-name {app_service}{retry_flags}"
        if app_service is not None
        else f"quickscale deploy railway{retry_flags}"
    )

    def cannot_prove_safe(detail: str) -> click.ClickException:
        return click.ClickException(
            "Railway config plan returned output the deploy cannot prove safe "
            f"({detail}); nothing was applied. Reconcile every remote effect "
            "that ran against the recovery baseline, upgrade or fix the Railway "
            "CLI, then pass a fresh same-target preview on the CLI version the "
            "retry will run (stop on a failed, destructive, out-of-contract or "
            f"unproved preview), then re-run '{retry}'."
        )

    try:
        data = json.loads(output)
    except json.JSONDecodeError as error:
        raise cannot_prove_safe(f"not structured JSON: {error}") from error
    if not isinstance(data, dict):
        raise cannot_prove_safe("structured response is not an object")
    diagnostics = data.get("diagnostics")
    if diagnostics is None:
        diagnostics = []
    if not isinstance(diagnostics, list) or not all(
        isinstance(item, dict) for item in diagnostics
    ):
        raise cannot_prove_safe("diagnostics are not a list of objects")
    error_messages = [
        str(item.get("message") or "error")
        for item in diagnostics
        if item.get("severity") == "error"
    ]
    change_set = data.get("changeSet")
    if (
        data.get("ok") is not True
        or error_messages
        or not isinstance(change_set, dict)
        or not isinstance(change_set.get("changes"), list)
    ):
        detail = "; ".join(error_messages) or "no structured change set"
        raise cannot_prove_safe(detail)
    changes: list[dict[str, Any]] = []
    for raw_change in change_set["changes"]:
        if not isinstance(raw_change, dict):
            raise cannot_prove_safe("a change is not an object")
        kind = raw_change.get("kind")
        if not isinstance(kind, str) or not kind:
            raise cannot_prove_safe("a change has no operation kind")
        details = raw_change.get("details")
        if details is None:
            details = []
        if not isinstance(details, list) or not all(
            isinstance(detail, str) for detail in details
        ):
            raise cannot_prove_safe("a change's details are not strings")
        changes.append(
            {
                "kind": kind,
                "summary": str(raw_change.get("summary") or kind),
                "severity": raw_change.get("severity"),
                "details": details,
            }
        )

    deletions = [
        change
        for change in changes
        if change["severity"] == "destructive"
        or change["kind"] in _DESTRUCTIVE_PLAN_KINDS
    ]
    if deletions:
        raise click.ClickException(
            f"Railway config plan would destroy {len(deletions)} resource(s) "
            "that .railway/railway.py does not declare; nothing was applied. "
            "Railway config plan would delete a variable, volume or service "
            "that .railway/railway.py does not declare:\n"
            + "\n".join(f"   \u2022 {change['summary']}" for change in deletions)
            + "\nDeclare every resource the environment must keep in "
            ".railway/railway.py, or delete it in Railway deliberately, "
            "reconcile every remote effect that ran against the recovery "
            "baseline and pass a fresh same-target preview (stop on a failed, "
            f"destructive, out-of-contract or unproved preview), then re-run '{retry}'."
        )

    out_of_contract: list[dict[str, Any]] = []
    for change in changes:
        if change["kind"] == "resource.create":
            continue
        if change["kind"] != "resource.update":
            out_of_contract.append(change)
            continue
        paths = [detail.split(" (", 1)[0].strip() for detail in change["details"]]
        if not paths or any(not _is_contract_plan_path(path) for path in paths):
            out_of_contract.append(change)
    if out_of_contract:
        lines = [
            "Railway config plan changes settings outside the project "
            "contract's Railway service settings; nothing was applied:"
        ]
        for change in out_of_contract:
            lines.append(f"   \u2022 {change['summary']}")
            for detail in change["details"]:
                lines.append(f"     \u2514 {detail}")
        if any(
            detail.split(" (", 1)[0].strip().startswith("source")
            for change in out_of_contract
            for detail in change["details"]
        ):
            lines.append(
                "Detach the GitHub source in the Railway dashboard before "
                "deploying and record the detachment in the cutover notes "
                "(the generated file omits source deliberately; auto-deploy "
                "is already disabled and the deploy uploads source itself)."
            )
        lines.append(
            "The generated file owns only the contract's settings; manage "
            "the other setting deliberately in Railway, reconcile every remote "
            "effect that ran against the recovery baseline and pass a fresh "
            "same-target preview (stop on a failed, destructive, out-of-contract "
            f"or unproved preview), then re-run '{retry}'."
        )
        raise click.ClickException("\n".join(lines))

    rendered: list[str] = []
    for item in diagnostics:
        if item.get("severity") != "error":
            rendered.append(f"Warning: {item.get('message') or 'warning'}")
    if not changes:
        rendered.append("\u2713 Your Railway configuration is already up to date.")
        return rendered
    added = sum(
        1
        for change in changes
        if change["kind"] in {"resource.create", "domain.create"}
    )
    destroyed = sum(
        1 for change in changes if change["kind"] in _DESTRUCTIVE_PLAN_KINDS
    )
    rendered.append(
        f"Plan: {added} to add, {len(changes) - added - destroyed} to change, "
        f"{destroyed} to destroy"
    )
    for change in changes:
        marker = (
            "+"
            if change["kind"] in {"resource.create", "variable.set", "domain.create"}
            else "~"
        )
        rendered.append(f"  {marker} {change['summary']}")
        for detail in change["details"]:
            rendered.append(f"    \u2514 {detail}")
    return rendered


def _declared_iac_service_name(
    iac_file: _pathlib.Path,
    app_service: str | None = None,
    retry_flags: str = "",
) -> str:
    """Return the service name the admitted IaC file declares as a literal.

    The deploy proves the upload target from the project name, but Railway
    plans by the name the IaC file declares.  Binding the two before any
    plan proves the apply configures the service the upload will use for
    the generated shape.  The check reads only the first literal
    ``service(...)`` call and does not validate the evaluated graph, so a
    file that also chooses a service from the Railway context is outside
    the supported subset and its evaluated result is not proved here.
    """
    retry = (
        f"quickscale deploy railway --project-name {app_service}{retry_flags}"
        if app_service is not None
        else f"quickscale deploy railway{retry_flags}"
    )
    try:
        source = iac_file.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise click.ClickException(
            f".railway/railway.py is not valid UTF-8 ({error}); nothing was "
            f"applied. Fix the file, then re-run '{retry}'."
        ) from error
    except OSError as error:
        raise click.ClickException(
            f"Unable to read .railway/railway.py: {error}"
        ) from error
    try:
        tree = ast.parse(source, filename=str(iac_file))
    except SyntaxError as error:
        raise click.ClickException(
            f".railway/railway.py is not valid Python ({error}); nothing was "
            f"applied. Fix the file, then re-run '{retry}'."
        ) from error
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "service"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            return node.args[0].value
    raise click.ClickException(
        '.railway/railway.py declares no service("<name>", ...) with a '
        "literal name, so the deploy cannot prove it binds the proved app "
        "service; nothing was applied. Declare the app service with its "
        f"literal name, then re-run '{retry}'."
    )


def _run_railway_config(
    args: list[str],
    operation: str,
    verify: Callable[[], None] | None,
) -> str:
    """Run one ``railway config`` command from the project root, failing closed."""
    if verify is not None:
        verify()
    try:
        result = _railway_cli.run_railway_command(
            args, timeout=300, cwd=_pathlib.Path.cwd()
        )
    except (FileNotFoundError, TimeoutError) as error:
        raise click.ClickException(f"Unable to {operation}: {error}") from error
    output = f"{result.stdout}\n{result.stderr}".strip()
    if result.returncode != 0:
        raise click.ClickException(
            f"Unable to {operation}: {output or 'railway config failed'}"
        )
    stdout: str = result.stdout
    return stdout


def _refuse_iac_service_mismatch(declared_service: str, proved_service: str) -> None:
    """Refuse when the IaC file declares a different service than proved.

    Railway IaC addresses resources by exact name, so a case-only
    difference plans a new service instead of updating the proved one.
    """
    if declared_service != proved_service:
        raise click.ClickException(
            f".railway/railway.py declares the service {declared_service!r}, "
            f"but the proved app service is {proved_service!r}; applying "
            "it would configure a different service than the upload. "
            f"Change the declared service name in .railway/railway.py to "
            f"{proved_service!r} (and its PARTIAL when the partial names "
            "the service), or deploy from the project directory whose name "
            f"is {declared_service!r}; then re-run 'quickscale deploy "
            "railway'. Nothing was applied."
        )


def _prove_railway_target(
    app_service: str, retry_flags: str = ""
) -> _railway_api.RailwayLink:
    """Prove the live app service matches the IaC declaration, read-only.

    Runs after the app service exists but before the database link, domain
    and variable writes: those writes resolve service names
    case-insensitively, so a case-only mismatch must refuse here rather
    than after they have changed the proved service.  A missing IaC file
    or a file with no literal declared service also refuses here, before
    any remote write.  Returns the proved link for the settings step to
    reuse.
    """
    iac_file = _pathlib.Path.cwd() / ".railway" / "railway.py"
    if not iac_file.is_file():
        raise click.ClickException(
            "The generated Railway IaC file .railway/railway.py is missing, so "
            "the deploy cannot prove its target service. Adopt "
            "the file (contract step 'railway-python-service-settings': "
            "create .railway/railway.py declaring the service settings from "
            f"the project contract), then re-run 'quickscale deploy railway "
            f"--project-name {app_service}{retry_flags}'. Nothing was applied."
        )
    declared_service = _declared_iac_service_name(iac_file, app_service, retry_flags)
    try:
        link = _railway_api.resolve_railway_link(app_service)
    except _railway_api.RailwayApiError as error:
        raise click.ClickException(str(error)) from error
    _refuse_iac_service_mismatch(declared_service, link.service_name)
    return link


def _apply_service_settings_step(
    app_service: str,
    verify: Callable[[], None] | None = None,
    link: _railway_api.RailwayLink | None = None,
    retry_flags: str = "",
) -> _railway_api.RailwayLink:
    """Apply ``.railway/railway.py`` through Railway IaC and return the link.

    The packaged contract must declare the typed Railway settings (the
    generator renders them into the IaC file), the link proof runs once,
    and the held project-operation lock covers the rest of the run.  The
    admitted file is selected explicitly with ``--file`` and bound to the
    proved environment and service before any plan.  The plan output is
    shown and refused when it destroys any resource or touches a setting
    outside the contract; only a proved-safe plan reaches
    ``railway config apply --yes``.  The live settings are
    then read back and compared with the contract, because the CLI also
    exits successfully when Railway stages a patch instead of applying
    it.  No public-API settings mutation call remains: variables stay
    unmanaged by the IaC file and are written imperatively by the earlier
    env-var step, exactly as before.  This step runs after the env-var and
    bootability steps because an IaC apply that changes deploy settings
    can itself trigger a deployment; every prerequisite of that
    deployment is in place by then.
    """
    settings = _railway_service_settings()
    if verify is not None:
        verify()

    iac_file = _pathlib.Path.cwd() / ".railway" / "railway.py"
    if not iac_file.is_file():
        raise click.ClickException(
            "The generated Railway IaC file .railway/railway.py is missing, so "
            "the deploy cannot apply the contract's service settings. Adopt "
            "the file (contract step 'railway-python-service-settings': "
            "create .railway/railway.py declaring the service settings from "
            f"the project contract), then re-run 'quickscale deploy railway "
            f"--project-name {app_service}{retry_flags}'."
        )

    if link is None:
        try:
            link = _railway_api.resolve_railway_link(app_service)
        except _railway_api.RailwayApiError as error:
            raise click.ClickException(str(error)) from error

    declared_service = _declared_iac_service_name(iac_file, app_service, retry_flags)
    _refuse_iac_service_mismatch(declared_service, link.service_name)

    click.echo(
        f"   Project: {link.project_id} · Environment: {link.environment_id} · "
        f"Service: {link.service_id}"
    )
    selector = ["--file", str(iac_file), "--environment", link.environment_id]
    click.echo("   Railway config plan:")
    plan_output = _run_railway_config(
        ["config", "plan", "--json", *selector],
        "preview the Railway configuration",
        verify,
    )
    for line in _render_and_refuse_railway_plan(plan_output, app_service, retry_flags):
        click.echo(line)

    apply_output = _run_railway_config(
        ["config", "apply", "--yes", *selector],
        "apply the Railway configuration",
        verify,
    )
    if apply_output.strip():
        click.echo(apply_output.strip())

    # Read-only live readback: a staged patch exits 0 without putting the
    # settings live, so exit status alone never proves them applied.
    try:
        instance = _railway_api.read_service_instance(link)
    except _railway_api.RailwayApiError as error:
        raise click.ClickException(
            f"Unable to verify the applied Railway settings: {error}; "
            "nothing was uploaded. Confirm in the Railway dashboard that any "
            "staged patch has applied (or is discarded), reconcile every remote "
            "effect that ran against the recovery baseline and pass a fresh "
            "same-target preview (stop on a failed, destructive, out-of-contract "
            "or unproved preview), then re-run "
            f"'quickscale deploy railway --project-name {app_service}{retry_flags}'; "
            "it re-plans, re-applies and verifies the readback before uploading."
        ) from error
    desired = settings.api_input()
    actual = instance.api_values()
    mismatches = [
        f"{key}: expected {value!r}, read back {actual.get(key)!r}"
        for key, value in desired.items()
        if actual.get(key) != value
    ]
    if instance.healthcheck_type != "HTTP":
        mismatches.append(
            f"healthcheckType: expected 'HTTP', read back {instance.healthcheck_type!r}"
        )
    if instance.railway_config_file is not None:
        mismatches.append(
            "railwayConfigFile: expected None, read back "
            f"{instance.railway_config_file!r}"
        )
    if mismatches:
        raise click.ClickException(
            "Railway config apply exited successfully but the live settings "
            "do not match the project contract (Railway may have staged a "
            "patch instead of applying it); nothing was uploaded:\n"
            + "\n".join(f"   • {mismatch}" for mismatch in mismatches)
            + "\nConfirm in the Railway dashboard that the staged patch has "
            "applied (or is discarded), reconcile every remote effect that ran "
            "against the recovery baseline and pass a fresh same-target preview "
            "(stop on a failed, destructive, out-of-contract or unproved "
            f"preview), then re-run 'quickscale deploy "
            f"railway --project-name {app_service}{retry_flags}'; it re-plans, re-applies "
            "and verifies the readback before uploading."
        )
    click.secho(
        "✅ Railway service settings applied and verified from .railway/railway.py",
        fg="green",
    )
    click.echo("   Verified live settings on the proved project/environment/service:")
    for key in desired:
        click.echo(f"   • {key}={actual.get(key)!r}")
    click.echo(f"   • healthcheckType={instance.healthcheck_type!r}")
    click.echo(f"   • railwayConfigFile={instance.railway_config_file!r}")
    return link


#: Transient evidence that a standalone deploy submission was dispatched
#: without Railway acknowledging it.  It is written before dispatch and
#: removed only on acknowledgement (or a proved never-dispatched missing
#: CLI), so an interrupted attempt refuses a blind rerun until the
#: operator reconciles it against the Railway deployment history.  It
#: carries no secret: the service name, the proved target IDs, the
#: submission time and the original invocation's retry arguments only.
#: The ``.lock`` suffix deliberately matches the transient-local-state
#: ``.quickscale/*.lock`` exclusion shipped in both generated ignore
#: files, so the record never enters source or image packaging.
_DEPLOY_SUBMISSION_MARKER = (
    _pathlib.Path(".quickscale") / "deploy-railway-submission.lock"
)


#: Output fragments with which the Railway child itself reports that it
#: timed out before the submission was acknowledged.  The parent-side
#: subprocess timeout arrives as ``TimeoutError`` instead; these are the
#: child-reported spellings this classification covers, and no others.
_CHILD_TIMEOUT_MARKERS = ("timed out", "timeout", "deadline exceeded")


def _child_reported_timeout(result: Any) -> bool:
    """Return whether a failed child's output reports its own timeout."""
    output = f"{result.stderr or ''}\n{result.stdout or ''}".casefold()
    return any(marker in output for marker in _CHILD_TIMEOUT_MARKERS)


def _unknown_deploy_submission_message(app_service: str, cause: str) -> str:
    """Return the lost-acknowledgement diagnostic for one submission."""
    return (
        f"Deployment submission for service {app_service!r} has an unknown "
        f"outcome: the Railway CLI {cause}, so Railway may or may not have "
        "accepted the submission. Check the service's deployment history "
        "in the Railway dashboard before resubmitting. Resubmit only if "
        "that history proves no deployment was created by this submission; "
        "an empty or unchanged listing does not prove that. If a deployment "
        "from this submission exists, do not resubmit. Nothing was retried "
        "automatically."
    )


def _deploy_submission_marker_path(project_path: _pathlib.Path) -> _pathlib.Path:
    """Return the submission-evidence path under *project_path*."""
    return project_path / _DEPLOY_SUBMISSION_MARKER


def _valid_deploy_submission_payload(payload: dict[str, Any]) -> bool:
    """Return whether *payload* has exactly the writer's record shape.

    Every field the writer records must be present with its written type;
    anything else is malformed evidence, never a record to reconstruct a
    retry command from by guessing the missing original options.
    """
    string_fields = (
        "submitted_at",
        "service",
        "project_id",
        "environment_id",
        "service_id",
    )
    if not all(
        isinstance(payload.get(field), str) and payload.get(field)
        for field in string_fields
    ):
        return False
    retry_args = payload.get("retry_args")
    if not (
        isinstance(retry_args, list)
        and len(retry_args) >= 2
        and retry_args[0] == "--project-name"
        and retry_args[1] == payload.get("service")
    ):
        return False
    # The writer emits only the two adoption flags, in this order, each
    # at most once; any other suffix is not a record the writer produced.
    return retry_args[2:] in (
        [],
        ["--acknowledge-contract-vintage"],
        ["--confirm-contract-adoption"],
        ["--acknowledge-contract-vintage", "--confirm-contract-adoption"],
    )


def _deploy_retry_command(payload: dict[str, Any]) -> str:
    """Return the original invocation's deploy command for the refusal.

    Callers validate the record shape first; an invalid shape never
    reaches this helper, so the stored arguments are the only source.
    """
    args = payload.get("retry_args") or []
    return "quickscale deploy railway " + " ".join(shlex.quote(arg) for arg in args)


def _record_deploy_submission(
    project_path: _pathlib.Path,
    app_service: str,
    link: _railway_api.RailwayLink,
    retry_flags: str = "",
) -> None:
    """Persist submission evidence before dispatch, refusing if it cannot.

    The record is staged beside the marker and atomically replaced, so an
    interruption during the write itself leaves either the previous state
    or the complete record, never a partial one.  A failed record refuses
    the dispatch: submitting without evidence would reintroduce the blind
    rerun this record exists to prevent.
    """
    marker = _deploy_submission_marker_path(project_path)
    payload = {
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "service": app_service,
        "project_id": link.project_id,
        "environment_id": link.environment_id,
        "service_id": link.service_id,
        # The rerun must reuse the original service override and adoption
        # options: a bare command in a differently named checkout would
        # target the wrong service and refuse on the IaC mismatch.
        "retry_args": ["--project-name", app_service, *shlex.split(retry_flags)],
    }
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        temporary = marker.parent / (marker.name + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, marker)
    except OSError as error:
        raise click.ClickException(
            "Could not record the Railway deploy submission in "
            f"{_DEPLOY_SUBMISSION_MARKER.as_posix()}; nothing was submitted. "
            "Fix the project directory and re-run "
            f"'quickscale deploy railway --project-name {app_service}' ({error})."
        ) from error


def _clear_deploy_submission(project_path: _pathlib.Path) -> None:
    """Remove submission evidence after acknowledgement or proved no-dispatch.

    A removal failure warns naming the record: the next deploy refuses
    while it remains, and its refusal names the manual reconciliation and
    removal step, so the failure stays loud instead of silent.
    """
    marker = _deploy_submission_marker_path(project_path)
    try:
        marker.unlink(missing_ok=True)
    except OSError as error:
        click.secho(
            f"⚠️  Could not remove the deploy submission record {marker}: "
            f"{error}. The next deploy refuses until it is removed after "
            "reconciling the deployment in the Railway dashboard.",
            fg="yellow",
            err=True,
        )


def _unreconciled_recovery_guidance(marker: str, retry_phrase: str) -> str:
    """Return the two-branch manual reconciliation guidance.

    A deployment proved to exist clears the record for *future* deploys
    without resubmitting the interrupted attempt; only proof that no
    deployment was created may resubmit it.  An empty or unchanged
    listing proves neither branch.
    """
    return (
        "If a deployment from that attempt exists, do not re-run this "
        "deploy for that attempt; remove "
        f"{marker} to record the reconciliation so future deploys can "
        "proceed. Only if the history proves no deployment was created "
        f"by that attempt, remove the marker and re-run {retry_phrase}. "
        "An empty or unchanged listing does not prove non-submission."
    )


def _refuse_unreconciled_deploy_submission(project_path: _pathlib.Path) -> None:
    """Refuse a deploy while an earlier submission outcome is unresolved.

    An unreadable or malformed record refuses closed: only the operator
    reconciling the dashboard history can prove what happened, and the
    refusal names that manual step plus the record to remove afterwards.
    """
    marker = _deploy_submission_marker_path(project_path)
    try:
        raw = marker.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    except (OSError, UnicodeDecodeError) as error:
        raise click.ClickException(
            f"Could not read the unreconciled Railway deploy submission "
            f"record {marker.as_posix()}: {error}. Check the service's "
            "deployment history in the Railway dashboard. "
            + _unreconciled_recovery_guidance(
                marker.as_posix(),
                "'quickscale deploy railway' with the same options as the "
                "interrupted attempt",
            )
        ) from error
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict) or not _valid_deploy_submission_payload(payload):
        raise click.ClickException(
            f"The unreconciled Railway deploy submission record "
            f"{marker.as_posix()} is unreadable, so the earlier command "
            "cannot be proved complete or incomplete. Check the service's "
            "deployment history in the Railway dashboard. "
            + _unreconciled_recovery_guidance(
                marker.as_posix(),
                "'quickscale deploy railway' with the same options as the "
                "interrupted attempt",
            )
        ) from None
    service = str(payload.get("service") or "an unknown service")
    submitted_at = str(payload.get("submitted_at") or "an unknown time")
    raise click.ClickException(
        f"A previous Railway deploy submission record for service {service!r} "
        f"at {submitted_at} is unreconciled: this record alone cannot prove "
        "whether the earlier command completed or was interrupted, whether "
        "Railway received anything, acknowledged it, or was never "
        "dispatched. Before submitting again, check "
        "that service's deployment history in the Railway dashboard. "
        + _unreconciled_recovery_guidance(
            _DEPLOY_SUBMISSION_MARKER.as_posix(),
            f"'{_deploy_retry_command(payload)}'",
        )
    )


def _deploy_app_step(
    app_service: str,
    link: _railway_api.RailwayLink,
    verify: Callable[[], None] | None = None,
    retry_flags: str = "",
) -> None:
    """Deploy application to Railway with the verified link IDs."""
    click.echo(
        "💡 Using the project contract's Railway service settings declared in "
        ".railway/railway.py"
    )
    click.echo(
        "💡 The pre-deploy command runs ./predeploy.sh (migrations + cache table)"
    )
    click.echo("This may take a few minutes...")
    if verify is not None:
        verify()

    project_path = _pathlib.Path.cwd()
    _record_deploy_submission(project_path, app_service, link, retry_flags)
    try:
        result = _railway_cli.deploy_railway_service(
            project_path=project_path,
            service_name=app_service,
            timeout=60,
            project_id=link.project_id,
            environment_id=link.environment_id,
            service_id=link.service_id,
        )
    except FileNotFoundError:
        # A missing CLI proves no dispatch occurred, so the record clears
        # like the apply path's proved-negative outcome; every other
        # outcome keeps it for the next invocation's refusal.
        _clear_deploy_submission(project_path)
        raise
    except TimeoutError:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "timed out before acknowledging it"
            )
        ) from None
    except KeyboardInterrupt:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "was interrupted before acknowledging it"
            )
        ) from None

    if result.returncode < 0:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "ended by a signal before acknowledging it"
            )
        ) from None
    if result.returncode != 0:
        if _child_reported_timeout(result):
            raise click.ClickException(
                _unknown_deploy_submission_message(
                    app_service, "reported a timeout before acknowledging it"
                )
            ) from None
        click.secho("❌ Error: Deployment failed", fg="red", err=True)
        click.echo(f"\n{result.stderr}", err=True)
        click.echo("\n💡 Troubleshooting:", err=True)
        click.echo("   - Check build logs: railway logs", err=True)
        click.echo("   - Verify Dockerfile is present", err=True)
        click.echo("   - Check pyproject.toml dependencies", err=True)
        click.echo("   - Ensure DATABASE_URL is linked to PostgreSQL service", err=True)
        click.echo(
            "   - Check the applied service settings in the Railway service",
            err=True,
        )
        sys.exit(1)

    # The acknowledgement alone does not clear the evidence: an
    # interruption before the command completes (readback or summary)
    # must still refuse a blind rerun, so the deploy command clears the
    # record only after the final summary has printed.
    click.secho("✅ Deployment started", fg="green")
    click.echo("💡 Railway is building and preparing your application...")
    click.echo("💡 The applied service settings will:")
    click.echo("   1. Run ./predeploy.sh (runtime role + migrations + cache table)")
    click.echo("   2. Start ./start.sh (Gunicorn under the restricted role)")
    click.echo("   3. Gate the deployment on readiness (/ready/)")


def _verify_deployment_step(app_service: str) -> bool:
    """Verify environment variables were set correctly."""
    try:
        deployed_vars = _railway_project.get_railway_variables(app_service)
    except Exception as exc:
        raise click.ClickException(
            f"Unable to verify Railway variables for service '{app_service}': {exc}"
        ) from exc
    if deployed_vars is None:
        raise click.ClickException(
            f"Unable to verify Railway variables for service '{app_service}'."
        )
    database_url_present = False

    required_vars = [
        "DATABASE_URL",
        "SECRET_KEY",
        "DEBUG",
        "DJANGO_SETTINGS_MODULE",
        "ALLOWED_HOSTS",
    ]
    missing_vars: list[str] = []
    present_vars: list[tuple[str, str]] = []
    for var in required_vars:
        # A sealed variable reads back as None: the provider reports the
        # name present with an unreadable value, which proves presence
        # exactly as a readable value did before sealed reads existed.
        # An absent name or a blank readable value proves nothing.
        if var not in deployed_vars or deployed_vars[var] == "":
            missing_vars.append(var)
            continue
        if var == "SECRET_KEY":
            present_vars.append((var, "<set>"))
        elif var == "DATABASE_URL":
            present_vars.append((var, "<linked to PostgreSQL>"))
            database_url_present = True
        else:
            value = deployed_vars[var]
            if value is None:
                present_vars.append((var, "<sealed>"))
            else:
                if len(value) > 50:
                    value = value[:50] + "..."
                present_vars.append((var, value))

    if not missing_vars:
        click.secho("✅ Environment variables verified", fg="green")
    else:
        click.secho(
            f"⚠️  Environment variables partially configured "
            f"({len(missing_vars)} missing)",
            fg="yellow",
        )
    for var, value in present_vars:
        click.echo(f"   • {var}={value}")
    for var in missing_vars:
        click.secho(f"   ⚠️  {var} not set", fg="yellow")

    return database_url_present


def _display_summary(
    app_service: str,
    domain_url: str | None,
    database_linked: bool,
    postgres_service: str,
    *,
    link: _railway_api.RailwayLink | None = None,
) -> None:
    """Display deployment summary."""
    # Every manual follow-up command binds to the proved target (or the
    # app service by name when no link was proved here), never to whatever
    # service the directory happens to link by default.
    selector = (
        f"--project {link.project_id} --environment {link.environment_id} "
        f"--service {link.service_id}"
        if link is not None
        else f"--service {app_service}"
    )
    click.echo("\n" + "=" * 60)
    click.secho("🎉 DEPLOYMENT SUMMARY", fg="green", bold=True)
    click.echo("=" * 60)

    click.echo(f"\n📦 Project: {app_service}")
    if domain_url:
        click.echo(f"🌐 URL: {domain_url}")
        click.echo("💡 Note: First deployment may take 5-10 minutes")
    else:
        click.echo("🌐 URL: Not confirmed")

    click.echo("\n✅ Services configured:")
    click.echo("   • PostgreSQL database")
    click.echo(f"   • {app_service} application")
    if database_linked:
        click.echo("   • DATABASE_URL linked")
    else:
        click.echo("   • DATABASE_URL not linked (manual action required)")
    if domain_url:
        click.echo("   • Public domain generated")
    else:
        # No confirmed URL is not proof no domain exists: generation may
        # have timed out after creating one.  Report only the unconfirmed
        # result and bind the manual follow-up to the proved target.
        click.echo("   • Public domain not confirmed (manual action required)")
        click.echo(
            "     Check the proved service first (domain-list command "
            "above); generate only if none is listed, then set "
            "ALLOWED_HOSTS on that target."
        )

    click.echo("\n📋 Next steps:")
    click.echo(
        "   1. Verify this submission is the latest deployment in the "
        "Railway dashboard history for the proved target"
    )
    click.echo(
        f"   2. Monitor deployment: railway logs --latest {selector}; "
        "if it is no longer the latest, open that deployment in the "
        "dashboard to inspect it, then wait for it to complete"
    )
    if domain_url:
        click.echo(f"   3. Visit your site: {domain_url}")
    else:
        click.echo("   3. Get URL: once the domain check above identifies it")
    click.echo(
        "   4. Create superuser automatically: set DJANGO_SUPERUSER_USERNAME, "
        "DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD variables in Railway "
        "dashboard — start.sh will create it on next deploy"
    )
    click.echo(
        f"      Or manually: railway ssh --service {app_service} "
        f"python manage.py createsuperuser"
    )
    if domain_url:
        # A custom hostname is a different command from generating the
        # Railway-provided domain: it names the hostname explicitly.
        # With no confirmed domain the check-first bullet above is the
        # only domain path, so this step is omitted rather than repeated.
        click.echo(
            "   5. Configure a custom hostname (optional): "
            f"railway domain <custom-hostname> {selector}"
        )

    click.echo("\n⚠️  Important:")
    click.echo(
        "   • Monitor logs for startup errors only after the history "
        f"verification above: railway logs --latest {selector}"
    )
    click.echo("   • Verify DATABASE_URL in Railway dashboard > Variables")
    if not database_linked:
        click.echo(
            "   • Link DB manually: railway variable set "
            f"'DATABASE_URL=${{{{{postgres_service}.DATABASE_URL}}}}' "
            f"{selector}"
        )
    click.echo("   • Check healthcheck status in Railway dashboard")
    click.echo(
        "   • predeploy.sh creates the restricted "
        f"'{_runtime_database.QS_RUNTIME_DB_ROLE}' database role, then applies "
        "migrations and the cache table"
    )
    click.echo(
        "   • start.sh strips the superuser database URLs and serves under "
        "the restricted role"
    )

    click.echo("\n📖 Documentation:")
    click.echo("   • Railway: https://docs.railway.app")
    click.echo("   • QuickScale: docs/deployment/railway.md")

    click.echo("\n" + "=" * 60)
    click.secho("✅ Deployment process completed successfully!", fg="green", bold=True)
    click.echo("=" * 60)
