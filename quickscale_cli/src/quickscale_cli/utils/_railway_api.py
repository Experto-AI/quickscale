"""Railway public-API access for generated Railway service settings.

Implementation detail of :mod:`quickscale_cli.utils.railway_utils`; that module
re-exports the public names.  ``quickscale deploy railway`` resolves the linked
project, environment and service once, then applies the project contract's
service settings through ``railway api``, reads them back, refuses a mismatch,
clears a legacy Config File path, rereads the same instance, and only then
uploads with the verified IDs.

The deploy holds the QuickScale project-operation lock, so it is the sole
operator for the run.  A concurrent Railway relink or a second actor is out of
scope; a link that disagrees between the opening reads is refused rather than
re-proved before every write.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import quickscale_cli.utils._railway_cli as _railway_cli
from quickscale_core.manifest import RailwayServiceSettings


class RailwayApiError(RuntimeError):
    """A Railway API read or write could not be proved."""


_READ_SERVICE_INSTANCE_QUERY = (
    "query ServiceInstanceSettings($environmentId: String!, $serviceId: String!)"
    " { serviceInstance(environmentId: $environmentId, serviceId: $serviceId) {"
    " id serviceId environmentId serviceName startCommand preDeployCommand"
    " healthcheckPath healthcheckTimeout healthcheckType restartPolicyType"
    " restartPolicyMaxRetries railwayConfigFile builder dockerfilePath } }"
)

_UPDATE_SERVICE_INSTANCE_MUTATION = (
    "mutation ServiceInstanceUpdate($environmentId: String, $serviceId: String!,"
    " $input: ServiceInstanceUpdateInput!) {"
    " serviceInstanceUpdate(environmentId: $environmentId, serviceId: $serviceId,"
    " input: $input) }"
)


@dataclass(frozen=True)
class RailwayLink:
    """The project, environment and service one deploy is bound to."""

    project_id: str
    environment_id: str
    environment_name: str
    environment_is_fork: bool
    service_id: str
    service_name: str


@dataclass(frozen=True)
class ServiceInstanceSettings:
    """The service instance settings read back from Railway's API."""

    service_instance_id: str
    service_id: str
    environment_id: str
    service_name: str
    start_command: str | None
    pre_deploy_command: tuple[str, ...] | None
    healthcheck_path: str | None
    healthcheck_timeout: int | None
    healthcheck_type: str | None
    restart_policy_type: str | None
    restart_policy_max_retries: int | None
    railway_config_file: str | None
    builder: str | None
    dockerfile_path: str | None

    def api_values(self) -> dict[str, object]:
        """Return the six contract values under Railway's input field names."""
        return {
            "startCommand": self.start_command,
            "preDeployCommand": (
                list(self.pre_deploy_command)
                if self.pre_deploy_command is not None
                else None
            ),
            "healthcheckPath": self.healthcheck_path,
            "healthcheckTimeout": self.healthcheck_timeout,
            "restartPolicyType": self.restart_policy_type,
            "restartPolicyMaxRetries": self.restart_policy_max_retries,
        }

    def matches(self, desired: dict[str, object]) -> bool:
        """Return whether every desired value is the read-back value."""
        actual = self.api_values()
        return all(actual.get(key) == value for key, value in desired.items())


def _json_command(args: list[str], operation: str) -> Any:
    """Run one Railway JSON command and return its parsed payload."""
    try:
        result = _railway_cli.run_railway_command(args, timeout=30)
    except (FileNotFoundError, TimeoutError) as error:
        raise RailwayApiError(f"Unable to {operation}: {error}") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RailwayApiError(
            f"Unable to {operation}: {detail or 'Railway CLI command failed'}"
        )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RailwayApiError(
            f"Unable to {operation}: Railway returned output that is not JSON."
        ) from error


def _api_data(
    query: str, variables: dict[str, object], operation: str
) -> dict[str, Any]:
    """Run one ``railway api`` document and return its GraphQL data object."""
    try:
        result = _railway_cli.run_railway_command(
            [
                "api",
                "--variables",
                json.dumps(variables, separators=(",", ":")),
                "--compact",
                query,
            ],
            timeout=60,
        )
    except (FileNotFoundError, TimeoutError) as error:
        raise RailwayApiError(f"Unable to {operation}: {error}") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RailwayApiError(
            f"Unable to {operation}: {detail or 'railway api failed'}"
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RailwayApiError(
            f"Unable to {operation}: railway api returned non-JSON output."
        ) from error
    if not isinstance(payload, dict):
        raise RailwayApiError(
            f"Unable to {operation}: railway api returned an unexpected payload."
        )
    errors = payload.get("errors")
    if errors:
        raise RailwayApiError(f"Unable to {operation}: {errors}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise RailwayApiError(
            f"Unable to {operation}: railway api returned no data object."
        )
    return data


def _connection_nodes(connection: object) -> list[dict[str, Any]]:
    """Return the node mappings of a Railway connection object."""
    if not isinstance(connection, dict):
        return []
    edges = connection.get("edges")
    if not isinstance(edges, list):
        return []
    return [
        edge["node"]
        for edge in edges
        if isinstance(edge, dict) and isinstance(edge.get("node"), dict)
    ]


def _text(value: object) -> str | None:
    """Return a non-empty string value or ``None``."""
    return value if isinstance(value, str) and value else None


def _optional_int(value: object, label: str) -> int | None:
    """Return an integer API value or refuse a malformed one."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RailwayApiError(f"Railway returned a non-integer {label}.")
    return value


def _config_file_path(raw: dict[str, Any]) -> str | None:
    """Return the explicit Config File path, proving that null is a real clear."""
    if "railwayConfigFile" not in raw:
        raise RailwayApiError(
            "Railway did not report the Config File path; refusing to treat its "
            "absence as cleared."
        )
    value = raw["railwayConfigFile"]
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise RailwayApiError(
            "Railway reported an invalid Config File path; refusing to treat it "
            "as cleared."
        )
    return value


def _require_same_instance(
    opening: ServiceInstanceSettings,
    current: ServiceInstanceSettings,
    operation: str,
) -> None:
    """Refuse a readback from a different service instance than the opening read."""
    if current.service_instance_id != opening.service_instance_id:
        raise RailwayApiError(
            "The Railway service instance changed while "
            f"{operation}; re-run the deploy so it applies settings to the "
            "instance it proved."
        )


def _environment_is_fork(environment: dict[str, Any]) -> bool:
    """Return whether the environment is a fork of another environment."""
    return bool(
        environment.get("sourceEnvironment") or environment.get("sourceEnvironmentName")
    )


def _find_service(services: list[dict[str, Any]], app_service: str) -> dict[str, Any]:
    """Find the one app service by name, refusing an ambiguous match."""
    matches = [
        service
        for service in services
        if str(service.get("name", "")).casefold() == app_service.casefold()
    ]
    if len(matches) != 1:
        raise RailwayApiError(
            f"Expected exactly one Railway service named {app_service!r} in the "
            f"linked project, found {len(matches)}. Create or rename the service "
            "and re-run the deploy."
        )
    return matches[0]


def _assert_write_is_confined(
    project: dict[str, Any],
    environments: dict[str, dict[str, Any]],
    link_environment: dict[str, Any],
) -> None:
    """Refuse a non-fork write that could reach another persistent environment.

    The mutation's ``environmentId`` confines a fork, but on a non-fork
    environment it does not confine the write: another persistent non-fork
    environment in the same project would be spanned.  An environment the
    status payload and the environment list disagree on is never guessed.
    """
    linked_environment_id = _text(link_environment.get("id"))
    if linked_environment_id is None:
        raise RailwayApiError("The linked Railway environment has no id.")
    if _environment_is_fork(link_environment):
        return

    project_environment_ids = {
        _text(node.get("id")) for node in _connection_nodes(project.get("environments"))
    }
    if linked_environment_id not in project_environment_ids:
        raise RailwayApiError(
            "The linked Railway environment is absent from the project status; "
            "re-run the deploy after relinking the project."
        )
    unknown = {
        environment_id
        for environment_id in project_environment_ids
        if environment_id is not None and environment_id not in environments
    }
    if unknown:
        raise RailwayApiError(
            "The Railway project reports an environment the environment list "
            "does not describe; refusing a settings write whose scope cannot "
            "be proved."
        )

    for environment in environments.values():
        if _text(environment.get("id")) == linked_environment_id:
            continue
        if _environment_is_fork(environment):
            continue
        raise RailwayApiError(
            "The linked non-fork environment shares the Railway project with "
            f"another non-fork environment ({environment.get('name')!r}); the "
            "settings write would span both. Deploy from a dedicated project or "
            "environment."
        )


def _prove_project_service(
    app_service: str,
) -> tuple[dict[str, Any], str, str, str]:
    """Read the linked project and prove its one app service."""
    project = _json_command(["status", "--json"], "read the linked Railway project")
    if not isinstance(project, dict):
        raise RailwayApiError("Railway status did not return a project object.")
    project_id = _text(project.get("id")) or _text(project.get("projectId"))
    if project_id is None:
        raise RailwayApiError("Railway status did not report the linked project id.")

    service = _find_service(_connection_nodes(project.get("services")), app_service)
    service_id = _text(service.get("id"))
    service_name = _text(service.get("name"))
    if service_id is None or service_name is None:
        raise RailwayApiError(
            "The Railway project did not report the app service id or name."
        )
    return project, project_id, service_id, service_name


def _prove_linked_environment() -> tuple[
    dict[str, Any], str, str, dict[str, dict[str, Any]]
]:
    """Read the one linked environment and index every environment by id."""
    payload = _json_command(
        ["environment", "list", "--json"], "read the linked Railway environment"
    )
    if not isinstance(payload, dict):
        raise RailwayApiError(
            "Railway environment list did not return an environments object."
        )
    environment_list = payload.get("environments")
    if not isinstance(environment_list, list) or not all(
        isinstance(environment, dict) for environment in environment_list
    ):
        raise RailwayApiError(
            "Railway environment list returned an unexpected payload."
        )
    linked_environments = [
        environment
        for environment in environment_list
        if environment.get("isLinked") is True
    ]
    if len(linked_environments) != 1:
        raise RailwayApiError(
            "Expected exactly one linked Railway environment, found "
            f"{len(linked_environments)}. Re-run 'railway link' before deploying."
        )
    linked_environment = linked_environments[0]
    environment_id = _text(linked_environment.get("id"))
    environment_name = _text(linked_environment.get("name"))
    if environment_id is None or environment_name is None:
        raise RailwayApiError(
            "The linked Railway environment did not report its id or name."
        )
    environments: dict[str, dict[str, Any]] = {}
    for environment in environment_list:
        listed_environment_id = _text(environment.get("id"))
        if listed_environment_id is not None:
            environments[listed_environment_id] = environment
    return linked_environment, environment_id, environment_name, environments


def _prove_service_list(service_id: str, app_service: str) -> None:
    """Prove the linked service list still names the same app service."""
    services_payload = _json_command(
        ["service", "list", "--json"], "read the linked Railway services"
    )
    if not isinstance(services_payload, list) or not all(
        isinstance(row, dict) for row in services_payload
    ):
        raise RailwayApiError("Railway service list returned an unexpected payload.")
    service_rows = [
        row
        for row in services_payload
        if _text(row.get("id")) == service_id
        or str(row.get("name", "")).casefold() == app_service.casefold()
    ]
    if len(service_rows) != 1:
        raise RailwayApiError(
            "The Railway service list does not agree with the project status on "
            f"the app service {app_service!r}; re-run the deploy after relinking."
        )
    if _text(service_rows[0].get("id")) != service_id:
        raise RailwayApiError(
            "The linked Railway service changed while the deploy read it; "
            "re-run the deploy so it applies settings to the service it proved."
        )


def resolve_railway_link(app_service: str) -> RailwayLink:
    """Prove the linked project, environment and service once.

    The proof reads the checkout's unpinned link (``status --json``), the
    linked environment (``environment list --json``) and the app service in
    that environment (``service list --json``).  A link that disagrees between
    the reads, an ambiguous environment or service, and a write that would
    span another non-fork environment all refuse before any settings write.
    """
    project, project_id, service_id, service_name = _prove_project_service(app_service)
    linked_environment, environment_id, environment_name, environments = (
        _prove_linked_environment()
    )
    _prove_service_list(service_id, app_service)
    _assert_write_is_confined(project, environments, linked_environment)
    return RailwayLink(
        project_id=project_id,
        environment_id=environment_id,
        environment_name=environment_name,
        environment_is_fork=_environment_is_fork(linked_environment),
        service_id=service_id,
        service_name=service_name,
    )


def read_service_instance(link: RailwayLink) -> ServiceInstanceSettings:
    """Read the linked service instance's current settings."""
    data = _api_data(
        _READ_SERVICE_INSTANCE_QUERY,
        {
            "environmentId": link.environment_id,
            "serviceId": link.service_id,
        },
        "read the Railway service instance",
    )
    raw = data.get("serviceInstance")
    if not isinstance(raw, dict):
        raise RailwayApiError(
            "Railway did not return the linked service instance settings."
        )
    raw_environment = _text(raw.get("environmentId"))
    raw_service = _text(raw.get("serviceId"))
    if raw_environment != link.environment_id or raw_service != link.service_id:
        raise RailwayApiError(
            "Railway returned settings for a different service instance; "
            "re-run the deploy after relinking."
        )
    service_instance_id = _text(raw.get("id"))
    if service_instance_id is None:
        raise RailwayApiError("Railway did not report the service instance id.")

    pre_deploy_raw = raw.get("preDeployCommand")
    if pre_deploy_raw is None:
        pre_deploy: tuple[str, ...] | None = None
    elif isinstance(pre_deploy_raw, list) and all(
        isinstance(entry, str) for entry in pre_deploy_raw
    ):
        pre_deploy = tuple(pre_deploy_raw)
    else:
        raise RailwayApiError(
            "Railway returned a pre-deploy command that is not a string list."
        )

    return ServiceInstanceSettings(
        service_instance_id=service_instance_id,
        service_id=link.service_id,
        environment_id=link.environment_id,
        service_name=_text(raw.get("serviceName")) or link.service_name,
        start_command=_text(raw.get("startCommand")),
        pre_deploy_command=pre_deploy,
        healthcheck_path=_text(raw.get("healthcheckPath")),
        healthcheck_timeout=_optional_int(
            raw.get("healthcheckTimeout"), "healthcheck timeout"
        ),
        healthcheck_type=_text(raw.get("healthcheckType")),
        restart_policy_type=_text(raw.get("restartPolicyType")),
        restart_policy_max_retries=_optional_int(
            raw.get("restartPolicyMaxRetries"), "restart retry budget"
        ),
        railway_config_file=_config_file_path(raw),
        builder=_text(raw.get("builder")),
        dockerfile_path=_text(raw.get("dockerfilePath")),
    )


def _apply_input(
    link: RailwayLink, service_input: dict[str, object], operation: str
) -> None:
    """Apply one ``serviceInstanceUpdate`` input and require its acknowledgement."""
    data = _api_data(
        _UPDATE_SERVICE_INSTANCE_MUTATION,
        {
            "environmentId": link.environment_id,
            "serviceId": link.service_id,
            "input": service_input,
        },
        operation,
    )
    if data.get("serviceInstanceUpdate") is not True:
        raise RailwayApiError(f"Railway did not confirm that it {operation}.")


def _mismatch(current: ServiceInstanceSettings, desired: dict[str, object]) -> str:
    """Describe every applied value the readback did not confirm."""
    actual = current.api_values()
    return ", ".join(
        f"{key}: expected {value!r}, read back {actual.get(key)!r}"
        for key, value in desired.items()
        if actual.get(key) != value
    )


def ensure_service_instance_settings(
    link: RailwayLink,
    settings: RailwayServiceSettings,
    *,
    announce_clear: Callable[[ServiceInstanceSettings], None] | None = None,
) -> tuple[str, ServiceInstanceSettings]:
    """Apply, read back and cut over the linked service's settings.

    The order is the one the task records: apply the contract values, refuse a
    mismatch, clear a non-null Config File path, reread the same instance, and
    refuse unless the settings match, the healthcheck is HTTP and the path is
    clear.  A service already carrying the settings, the HTTP path check and no
    Config File path is a no-op.  ``announce_clear`` receives the pre-clear
    readback before the path is cleared, so the caller can print the verified
    evidence.  Returns the outcome and the final readback.
    """
    desired = settings.api_input()
    opening = read_service_instance(link)
    healthcheck_is_http = opening.healthcheck_type == "HTTP"
    if (
        opening.matches(desired)
        and opening.railway_config_file is None
        and healthcheck_is_http
    ):
        return "unchanged", opening

    applied: dict[str, object] = dict(desired)
    if not healthcheck_is_http:
        applied["healthcheckType"] = "HTTP"
    _apply_input(link, applied, "apply the Railway service settings")

    current = read_service_instance(link)
    _require_same_instance(opening, current, "applying the service settings")
    mismatch = _mismatch(current, desired)
    if mismatch:
        raise RailwayApiError(
            f"Railway read back different service settings after the update: {mismatch}."
        )
    if current.healthcheck_type != "HTTP":
        _apply_input(
            link,
            {"healthcheckType": "HTTP"},
            "set the Railway healthcheck type",
        )
        current = read_service_instance(link)
        _require_same_instance(opening, current, "setting the healthcheck type")
        mismatch = _mismatch(current, desired)
        if mismatch:
            raise RailwayApiError(
                "Railway read back different service settings after the "
                f"healthcheck update: {mismatch}."
            )
        if current.healthcheck_type != "HTTP":
            raise RailwayApiError(
                "Railway did not read back an HTTP healthcheck type after the update."
            )

    if current.railway_config_file is not None:
        if announce_clear is not None:
            announce_clear(current)
        _apply_input(
            link,
            {"railwayConfigFile": None},
            "clear the Railway Config File path",
        )
        current = read_service_instance(link)
        _require_same_instance(opening, current, "clearing the Config File path")

    mismatch = _mismatch(current, desired)
    if mismatch:
        raise RailwayApiError(
            f"Railway read back different service settings: {mismatch}."
        )
    if current.healthcheck_type != "HTTP":
        raise RailwayApiError("Railway did not read back an HTTP healthcheck type.")
    if current.railway_config_file is not None:
        raise RailwayApiError(
            "Railway still reports a Config File path: "
            f"{current.railway_config_file!r}."
        )
    return "updated", current
