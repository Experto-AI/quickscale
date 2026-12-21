"""Environment-variable configuration and refusals for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands._deploy_service_config`;
that module re-exports every name defined here;
its docstring states which patch targets stay on the facade and which move to
the defining sibling.
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import click

import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_core.generator.runtime_database as _runtime_database
from quickscale_core.contracts.module_discovery import (
    ImproperlyConfigured as _ConfigurationError,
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
