"""Environment, deploy, and verification steps for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import ast
import json
import secrets
import sys
from collections.abc import Callable, Mapping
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
            "QS_RUNTIME_DB_ROLE and QS_RUNTIME_DB_PASSWORD with the same values, then "
            "stop before deleting the old names (`variable delete` triggers a "
            "deployment) and remove them only at the separately gated step; "
            "see docs/deployment/railway.md."
        )
    try:
        require_no_retired_env_vars(environ=existing)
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
            f"({detail}); nothing was applied. Upgrade the Railway CLI and "
            f"re-run '{retry}'."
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
            f"then re-run '{retry}'."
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
            "the other setting deliberately in Railway, then re-run "
            f"'{retry}'."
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
            "staged patch has applied (or is discarded), then re-run "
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
            f"applied (or is discarded), then re-run 'quickscale deploy "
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


def _deploy_app_step(
    app_service: str,
    link: _railway_api.RailwayLink,
    verify: Callable[[], None] | None = None,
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
    *,
    link: _railway_api.RailwayLink | None = None,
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
        selector = (
            f"--project {link.project_id} --environment {link.environment_id} "
            f"--service {link.service_id}"
            if link is not None
            else f"--service {app_service}"
        )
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
