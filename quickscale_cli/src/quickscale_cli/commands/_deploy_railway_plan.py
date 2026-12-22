"""Railway configuration plan, IaC apply, and target proof for deploy.

Implementation detail of :mod:`quickscale_cli.commands._deploy_service_config`;
that module re-exports the pre-split names defined here;
its docstring states which patch targets stay on the facade and which move to
the defining sibling.
"""

from __future__ import annotations

import ast
import json
import pathlib as _pathlib
from collections.abc import Callable
from typing import Any

import click

import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
from quickscale_core.manifest import (
    RailwayServiceSettings,
    load_project_contract_vintage,
)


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


def _railway_plan_retry_command(app_service: str | None, retry_flags: str) -> str:
    """Return the deploy command a plan refusal tells the operator to re-run."""
    if app_service is not None:
        return f"quickscale deploy railway --project-name {app_service}{retry_flags}"
    return f"quickscale deploy railway{retry_flags}"


def _cannot_prove_railway_plan_safe(retry: str, detail: str) -> click.ClickException:
    """Build the refusal for plan output the deploy cannot prove safe."""
    return click.ClickException(
        "Railway config plan returned output the deploy cannot prove safe "
        f"({detail}); nothing was applied. Reconcile every remote effect "
        "that ran against the recovery baseline, upgrade or fix the Railway "
        "CLI, then pass a fresh same-target preview on the CLI version the "
        "retry will run (stop on a failed, destructive, out-of-contract or "
        f"unproved preview), then re-run '{retry}'."
    )


def _validated_plan_change(raw_change: Any, retry: str) -> dict[str, Any]:
    """Validate one structured plan change and return its normalized form."""
    if not isinstance(raw_change, dict):
        raise _cannot_prove_railway_plan_safe(retry, "a change is not an object")
    kind = raw_change.get("kind")
    if not isinstance(kind, str) or not kind:
        raise _cannot_prove_railway_plan_safe(retry, "a change has no operation kind")
    details = raw_change.get("details")
    if details is None:
        details = []
    if not isinstance(details, list) or not all(
        isinstance(detail, str) for detail in details
    ):
        raise _cannot_prove_railway_plan_safe(
            retry, "a change's details are not strings"
        )
    return {
        "kind": kind,
        "summary": str(raw_change.get("summary") or kind),
        "severity": raw_change.get("severity"),
        "details": details,
    }


def _parse_railway_plan(
    output: str, retry: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate structured plan output, returning its diagnostics and changes.

    Raises the cannot-prove-safe refusal for output that is not a
    well-formed structured response the deploy can prove safe.
    """
    try:
        data = json.loads(output)
    except json.JSONDecodeError as error:
        raise _cannot_prove_railway_plan_safe(
            retry, f"not structured JSON: {error}"
        ) from error
    if not isinstance(data, dict):
        raise _cannot_prove_railway_plan_safe(
            retry, "structured response is not an object"
        )
    diagnostics = data.get("diagnostics")
    if diagnostics is None:
        diagnostics = []
    if not isinstance(diagnostics, list) or not all(
        isinstance(item, dict) for item in diagnostics
    ):
        raise _cannot_prove_railway_plan_safe(
            retry, "diagnostics are not a list of objects"
        )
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
        raise _cannot_prove_railway_plan_safe(retry, detail)
    changes = [
        _validated_plan_change(raw_change, retry)
        for raw_change in change_set["changes"]
    ]
    return diagnostics, changes


def _refuse_destructive_railway_plan_changes(
    changes: list[dict[str, Any]], retry: str
) -> None:
    """Refuse a plan that destroys a resource the IaC file does not declare."""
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


def _is_out_of_contract_plan_change(change: dict[str, Any]) -> bool:
    """Return whether a plan change touches a non-contract setting."""
    if change["kind"] == "resource.create":
        return False
    if change["kind"] != "resource.update":
        return True
    paths = [detail.split(" (", 1)[0].strip() for detail in change["details"]]
    return not paths or any(not _is_contract_plan_path(path) for path in paths)


def _refuse_out_of_contract_railway_plan_changes(
    changes: list[dict[str, Any]], retry: str
) -> None:
    """Refuse a plan that changes a setting outside the project contract."""
    out_of_contract = [
        change for change in changes if _is_out_of_contract_plan_change(change)
    ]
    if not out_of_contract:
        return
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


def _render_railway_plan_lines(
    diagnostics: list[dict[str, Any]], changes: list[dict[str, Any]]
) -> list[str]:
    """Render the proved-safe plan's warnings and change lines."""
    rendered: list[str] = [
        f"Warning: {item.get('message') or 'warning'}"
        for item in diagnostics
        if item.get("severity") != "error"
    ]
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
    retry = _railway_plan_retry_command(app_service, retry_flags)
    diagnostics, changes = _parse_railway_plan(output, retry)
    _refuse_destructive_railway_plan_changes(changes, retry)
    _refuse_out_of_contract_railway_plan_changes(changes, retry)
    return _render_railway_plan_lines(diagnostics, changes)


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
    retry = _railway_plan_retry_command(app_service, retry_flags)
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
