"""Project-package selection for deploy admission and settings dispatch.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module imports these names so existing patch targets keep working.
"""

from __future__ import annotations

import re
import shlex

import click
import yaml

import quickscale_core.schema.state_schema as _state_schema


def _snapshot_desired_package(snapshot_bytes: bytes | None) -> str | None:
    """Return ``project.package`` positively read from admitted config bytes."""
    if snapshot_bytes is None:
        return None
    try:
        document = yaml.safe_load(snapshot_bytes.decode("utf-8"))
    except UnicodeDecodeError, yaml.YAMLError:
        return None
    if not isinstance(document, dict):
        return None
    project = document.get("project")
    if not isinstance(project, dict):
        return None
    package = project.get("package")
    return package if isinstance(package, str) and package else None


def _refuse_snapshot_package_disagreement(
    state: _state_schema.QuickScaleState | None,
    snapshot: dict[str, bytes | None],
) -> None:
    """Refuse a desired package that differs from the recorded package."""
    if state is None:
        return
    desired_package = _snapshot_desired_package(snapshot.get("quickscale.yml"))
    if desired_package is None:
        return
    recorded_package = getattr(getattr(state, "project", None), "package", None)
    if not isinstance(recorded_package, str) or not recorded_package:
        return
    if desired_package != recorded_package:
        raise click.ClickException(
            "quickscale.yml names project package "
            f"'{desired_package}', but .quickscale/state.yml records "
            f"'{recorded_package}'. Package renames are not supported "
            "after generation; reconcile quickscale.yml with the recorded "
            "package (or restore the recorded state) and re-run "
            "'quickscale deploy railway'. No files were changed and "
            "nothing was deployed."
        )


def _final_stage_lines(text: str) -> list[str]:
    """Join continuation lines and select the final Dockerfile stage."""
    logical: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if logical and logical[-1].endswith("\\"):
            logical[-1] = logical[-1][:-1] + " " + line.strip()
        else:
            logical.append(line)
    final_from = -1
    for index, line in enumerate(logical):
        if re.match(r"FROM\s", line.strip(), re.IGNORECASE):
            final_from = index
    return logical[final_from + 1 :]


def _dockerfile_settings_package(
    snapshot: dict[str, bytes | None],
) -> str | None:
    """Return the package named by the final-stage ENV settings assignment."""
    dockerfile = snapshot.get("Dockerfile")
    if dockerfile is None:
        return None
    try:
        text = dockerfile.decode("utf-8")
    except UnicodeDecodeError:
        return None
    logical = _final_stage_lines(text)
    assigned: str | None = None
    for line in logical:
        parts = line.strip().split(None, 1)
        if not parts or parts[0].upper() != "ENV":
            continue
        payload = parts[1] if len(parts) > 1 else ""
        try:
            tokens = shlex.split(payload)
        except ValueError:
            continue
        if tokens and "=" in tokens[0]:
            for token in tokens:
                if token.startswith("DJANGO_SETTINGS_MODULE="):
                    assigned = token.split("=", 1)[1].strip("\"'")
        elif len(tokens) >= 2 and tokens[0] == "DJANGO_SETTINGS_MODULE":
            assigned = " ".join(tokens[1:]).strip("\"'")
    if assigned is None:
        return None
    match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\.settings\.production", assigned)
    return match.group(1) if match else None


def _resolve_stateless_package(
    desired_package: str | None,
    snapshot: dict[str, bytes | None],
) -> str | None:
    """Resolve the stateless package from desired and Dockerfile evidence."""
    dockerfile_package = _dockerfile_settings_package(snapshot)
    if (
        desired_package is not None
        and dockerfile_package is not None
        and desired_package != dockerfile_package
    ):
        raise click.ClickException(
            "quickscale.yml names project package "
            f"'{desired_package}', but the admitted Dockerfile selects "
            f"'{dockerfile_package}.settings.production'. Reconcile the "
            "desired package with the generated scaffold (or restore "
            "the scaffold) and re-run 'quickscale deploy railway'. "
            "No files were changed and nothing was deployed."
        )
    return desired_package if desired_package is not None else dockerfile_package


def _stateless_deploy_package(
    snapshot: dict[str, bytes | None],
) -> str | None:
    """Resolve the stateless package from admitted YAML/Dockerfile evidence."""
    desired = _snapshot_desired_package(snapshot.get("quickscale.yml"))
    return _resolve_stateless_package(desired, snapshot)


def _deploy_settings_package(
    state: _state_schema.QuickScaleState | None,
    snapshot: dict[str, bytes | None],
) -> str | None:
    """Return recorded package, else the stateless resolved package."""
    if state is not None:
        return state.project.package
    return _stateless_deploy_package(snapshot)
