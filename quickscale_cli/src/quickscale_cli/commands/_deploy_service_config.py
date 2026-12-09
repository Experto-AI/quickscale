"""Environment, deploy, and verification steps for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import click


import quickscale_core.generator.runtime_database as _runtime_database
import quickscale_cli.commands.interaction as _interaction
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


def _existing_service_variables(app_service: str) -> dict[str, str]:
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
    existing: dict[str, str] | None,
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
        name for name in _LEGACY_RUNTIME_ROLE_VARIABLES if existing.get(name)
    ]
    current_variables = existing.get("QS_RUNTIME_DB_URL") or existing.get(
        "QS_RUNTIME_DB_PASSWORD"
    )
    if legacy_variables and not current_variables:
        raise click.ClickException(
            "The Railway service still uses the retired runtime-role variable(s) "
            f"{', '.join(legacy_variables)}. Re-set them as QS_RUNTIME_DB_URL, "
            "QS_RUNTIME_DB_ROLE and QS_RUNTIME_DB_PASSWORD with the same values and "
            "delete the old names before deploying; see docs/deployment/railway.md."
        )
    try:
        require_no_retired_env_vars(environ=existing)
    except _ConfigurationError as exc:
        raise click.ClickException(str(exc)) from exc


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
    service_variables: Mapping[str, str],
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
    allowance = service_variables.get(ALLOW_LOCAL_MEDIA_ENV_VAR, "")
    return allowance.strip().lower() not in _DECOUPLE_TRUE_VALUES


def _refuse_unbootable_service_configuration(
    app_service: str,
    module_options: Mapping[str, Mapping[str, Any] | None],
    service_variables: Mapping[str, str],
) -> None:
    """Refuse the deploy when the serving process could not start.

    A module's startup check refuses to boot while the module is enabled and
    its vendor credential is empty, and production serving refuses
    container-local media.  On Railway both surface only as a pre-deploy
    crash loop, one module at a time, so the deploy names every gap up front
    with the command that closes it.
    """
    missing = [
        (module, variable)
        for module, variable in _module_credential_variables(module_options)
        if not str(service_variables.get(variable) or "").strip()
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
            f"--service {app_service} --skip-deploys"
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
    lines.append("Then re-run 'quickscale deploy railway'.")
    raise click.ClickException("\n".join(lines))


def _runtime_role_variables(
    postgres_service: str, existing: dict[str, str]
) -> dict[str, str]:
    """Return the runtime-role variables to set, honouring what already exists.

    - ``QS_RUNTIME_DB_URL`` set without ``QS_RUNTIME_DB_PASSWORD``: the role is
      operator-managed, so nothing is written.
    - ``QS_RUNTIME_DB_PASSWORD`` already set: it is reused, so a re-deploy never
      rotates the password underneath the container still serving traffic.
    - Otherwise a new URL-safe (hex) password is generated.
    """
    _refuse_retired_service_variables(existing)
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
    existing_vars: dict[str, str] | None = None,
    settings_package: str | None = None,
    verify: Callable[[], None] | None = None,
) -> None:
    """Configure environment variables in batch, including the runtime DB role.

    ``settings_package`` is the project's Python package from project state.
    An existing ``DJANGO_SETTINGS_MODULE`` is left alone, so an operator's
    manual correction survives re-deploys; the service name is only a last
    resort when neither is available.
    """
    if existing_vars is None:
        raise click.ClickException(
            f"Railway variables for service '{app_service}' were not loaded."
        )

    click.echo(f"Setting variables for service: {app_service}")
    click.echo("💡 Setting all variables at once to minimize deployments")

    # DJANGO_SETTINGS_MODULE must name the project's own package; deriving it
    # from the service name breaks projects whose package differs.
    settings_module = existing_vars.get("DJANGO_SETTINGS_MODULE", "").strip()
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


def _apply_service_settings_step(
    app_service: str,
    verify: Callable[[], None] | None = None,
) -> _railway_api.RailwayLink:
    """Apply the contract's Railway settings and return the proved link.

    The link proof runs once.  The held project-operation lock covers the rest
    of the run, so the apply, readback, Config File clear and reread all use
    the same verified project, environment and service IDs.
    """
    settings = _railway_service_settings()
    if verify is not None:
        verify()

    try:
        link = _railway_api.resolve_railway_link(app_service)
    except _railway_api.RailwayApiError as error:
        raise click.ClickException(str(error)) from error

    def _announce_clear(pre_clear: _railway_api.ServiceInstanceSettings) -> None:
        """Print the pre-clear evidence the operator records for the cutover."""
        click.echo(
            "   Pre-clear evidence (record before authorizing the clear): "
            f"ConfigFile={pre_clear.railway_config_file!r} · "
            f"Project={link.project_id} · Environment={link.environment_id} · "
            f"Service={link.service_id} · Instance={pre_clear.service_instance_id}"
        )
        if not _interaction.confirm(
            "Authorize the Railway Config File path clear with the evidence above?",
            default=False,
        ):
            raise click.ClickException(
                "Railway Config File cutover not authorized; the path was left "
                "unchanged."
            )

    try:
        outcome, instance = _railway_api.ensure_service_instance_settings(
            link, settings, announce_clear=_announce_clear
        )
    except _railway_api.RailwayApiError as error:
        raise click.ClickException(str(error)) from error
    if outcome == "unchanged":
        click.secho(
            "✅ Railway service settings already applied; Config File path is clear",
            fg="green",
        )
    else:
        click.secho(
            "✅ Railway service settings applied and verified; Config File path is clear",
            fg="green",
        )
    click.echo(
        f"   Project: {link.project_id} · Environment: {link.environment_id} · "
        f"Service: {link.service_id} · Instance: {instance.service_instance_id}"
    )
    click.echo(
        "   Final readback: "
        f"Instance={instance.service_instance_id} · "
        f"ConfigFile={instance.railway_config_file!r} · "
        f"healthcheckType={instance.healthcheck_type or 'not reported'} · "
        f"startCommand={instance.start_command!r} · "
        f"preDeployCommand={list(instance.pre_deploy_command or ())!r} · "
        f"healthcheckPath={instance.healthcheck_path!r} · "
        f"healthcheckTimeout={instance.healthcheck_timeout} · "
        f"restartPolicyType={instance.restart_policy_type!r} · "
        f"restartPolicyMaxRetries={instance.restart_policy_max_retries}"
    )
    click.echo(
        "   Build readback: "
        f"builder={instance.builder or 'not reported'} · "
        f"dockerfilePath={instance.dockerfile_path or 'root Dockerfile detection'}"
    )
    return link


def _deploy_app_step(
    app_service: str,
    link: _railway_api.RailwayLink,
    verify: Callable[[], None] | None = None,
) -> None:
    """Deploy application to Railway with the verified link IDs."""
    click.echo(
        "💡 Using the project contract's Railway service settings applied through the API"
    )
    click.echo(
        "💡 The pre-deploy command runs ./predeploy.sh (migrations + cache table)"
    )
    click.echo("This may take a few minutes...")
    if verify is not None:
        verify()

    try:
        result = _railway_cli.deploy_railway_service(
            project_path=_pathlib.Path.cwd(),
            service_name=app_service,
            timeout=60,
            project_id=link.project_id,
            environment_id=link.environment_id,
            service_id=link.service_id,
        )

        if result.returncode != 0:
            click.secho("❌ Error: Deployment failed", fg="red", err=True)
            click.echo(f"\n{result.stderr}", err=True)
            click.echo("\n💡 Troubleshooting:", err=True)
            click.echo("   - Check build logs: railway logs", err=True)
            click.echo("   - Verify Dockerfile is present", err=True)
            click.echo("   - Check pyproject.toml dependencies", err=True)
            click.echo(
                "   - Ensure DATABASE_URL is linked to PostgreSQL service", err=True
            )
            click.echo(
                "   - Check the applied service settings in the Railway service",
                err=True,
            )
            sys.exit(1)

        click.secho("✅ Deployment started", fg="green")
        click.echo("💡 Railway is building and preparing your application...")
        click.echo("💡 The applied service settings will:")
        click.echo("   1. Run ./predeploy.sh (runtime role + migrations + cache table)")
        click.echo("   2. Start ./start.sh (Gunicorn under the restricted role)")
        click.echo("   3. Gate the deployment on readiness (/ready/)")
    except TimeoutError:
        click.secho("⚠️  Deployment command timed out", fg="yellow")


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
        if var in deployed_vars and deployed_vars[var]:
            if var == "SECRET_KEY":
                present_vars.append((var, "<set>"))
            elif var == "DATABASE_URL":
                present_vars.append((var, "<linked to PostgreSQL>"))
                database_url_present = True
            else:
                value = deployed_vars[var]
                if len(value) > 50:
                    value = value[:50] + "..."
                present_vars.append((var, value))
        else:
            missing_vars.append(var)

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
) -> None:
    """Display deployment summary."""
    click.echo("\n" + "=" * 60)
    click.secho("🎉 DEPLOYMENT SUMMARY", fg="green", bold=True)
    click.echo("=" * 60)

    click.echo(f"\n📦 Project: {app_service}")
    if domain_url:
        click.echo(f"🌐 URL: {domain_url}")
        click.echo("💡 Note: First deployment may take 5-10 minutes")
    else:
        click.echo("🌐 URL: Get with 'railway status'")

    click.echo("\n✅ Services configured:")
    click.echo("   • PostgreSQL database")
    click.echo(f"   • {app_service} application")
    if database_linked:
        click.echo("   • DATABASE_URL linked")
    else:
        click.echo("   • DATABASE_URL not linked (manual action required)")
    click.echo("   • Public domain generated")

    click.echo("\n📋 Next steps:")
    click.echo(f"   1. Monitor deployment: railway logs --service {app_service}")
    click.echo("   2. Wait for deployment to complete (check Railway dashboard)")
    if domain_url:
        click.echo(f"   3. Visit your site: {domain_url}")
    else:
        click.echo("   3. Get URL: railway status")
    click.echo(
        "   4. Create superuser automatically: set DJANGO_SUPERUSER_USERNAME, "
        "DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD variables in Railway "
        "dashboard — start.sh will create it on next deploy"
    )
    click.echo(
        f"      Or manually: railway ssh --service {app_service} "
        f"python manage.py createsuperuser"
    )
    click.echo("   5. Configure custom domain (optional): railway domain")

    click.echo("\n⚠️  Important:")
    click.echo("   • Monitor logs for startup errors: railway logs")
    click.echo("   • Verify DATABASE_URL in Railway dashboard > Variables")
    if not database_linked:
        click.echo(
            "   • Link DB manually: railway variable set "
            f"'DATABASE_URL=${{{{{postgres_service}.DATABASE_URL}}}}' "
            f"--service {app_service}"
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
