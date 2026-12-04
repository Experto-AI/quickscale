"""Tests for the Railway public-API service-settings seam."""

from __future__ import annotations

import json
import subprocess
from unittest.mock import Mock, patch

import pytest

from quickscale_cli.utils import _railway_api
from quickscale_cli.utils._railway_api import (
    RailwayApiError,
    RailwayLink,
    ensure_service_instance_settings,
    read_service_instance,
    resolve_railway_link,
)
from quickscale_core.manifest import RailwayServiceSettings


def _ok(payload: object) -> Mock:
    return Mock(returncode=0, stdout=json.dumps(payload), stderr="")


def _settings() -> RailwayServiceSettings:
    return RailwayServiceSettings(
        start_command="./start.sh",
        pre_deploy_command=("./predeploy.sh",),
        healthcheck_path="/ready/",
        healthcheck_timeout=100,
        restart_policy_type="ON_FAILURE",
        restart_policy_max_retries=10,
    )


def _link() -> RailwayLink:
    return RailwayLink(
        project_id="project-id",
        environment_id="environment-id",
        environment_name="production",
        environment_is_fork=False,
        service_id="service-id",
        service_name="myapp",
    )


def _instance(**overrides: object) -> dict[str, object]:
    instance: dict[str, object] = {
        "id": "instance-id",
        "serviceId": "service-id",
        "environmentId": "environment-id",
        "serviceName": "myapp",
        "startCommand": "./start.sh",
        "preDeployCommand": ["./predeploy.sh"],
        "healthcheckPath": "/ready/",
        "healthcheckTimeout": 100,
        "healthcheckType": "HTTP",
        "restartPolicyType": "ON_FAILURE",
        "restartPolicyMaxRetries": 10,
        "railwayConfigFile": None,
        "builder": "RAILPACK",
        "dockerfilePath": None,
    }
    instance.update(overrides)
    return instance


def _project(
    extra_environments: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    production_instance = {
        "node": {"id": "instance-id", "serviceId": "service-id"},
    }
    environments = [
        {
            "node": {
                "id": "environment-id",
                "name": "production",
                "serviceInstances": {"edges": [production_instance]},
            }
        }
    ]
    environments.extend(extra_environments or [])
    return {
        "id": "project-id",
        "services": {"edges": [{"node": {"id": "service-id", "name": "myapp"}}]},
        "environments": {"edges": environments},
    }


def _link_runner(
    project: dict[str, object],
    environments: list[dict[str, object]],
    services: list[dict[str, object]],
):
    def run(args: list[str], timeout: int = 30) -> Mock:
        if args == ["status", "--json"]:
            return _ok(project)
        if args == ["environment", "list", "--json"]:
            return _ok({"environments": environments})
        if args == ["service", "list", "--json"]:
            return _ok(services)
        raise AssertionError(f"unexpected Railway command: {args}")

    return run


def _environments(*extra: dict[str, object]) -> list[dict[str, object]]:
    return [
        {"id": "environment-id", "name": "production", "isLinked": True},
        *extra,
    ]


class TestResolveRailwayLink:
    """The one link proof binds the deploy to the service it proved."""

    def test_returns_the_proved_ids(self) -> None:
        runner = _link_runner(
            _project(),
            _environments(),
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            link = resolve_railway_link("myapp")

        assert link.project_id == "project-id"
        assert link.environment_id == "environment-id"
        assert link.environment_name == "production"
        assert link.service_id == "service-id"
        assert link.service_name == "myapp"

    def test_refuses_another_persistent_environment(self) -> None:
        """A non-fork write is not confined to one persistent environment."""
        project = _project(
            [
                {
                    "node": {
                        "id": "staging-id",
                        "name": "staging",
                        "serviceInstances": {
                            "edges": [
                                {
                                    "node": {
                                        "id": "instance-staging",
                                        "serviceId": "service-id",
                                    }
                                }
                            ]
                        },
                    }
                }
            ]
        )
        runner = _link_runner(
            project,
            _environments({"id": "staging-id", "name": "staging"}),
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="would span both"):
                resolve_railway_link("myapp")

    def test_refuses_an_ephemeral_non_fork_environment(self) -> None:
        """Ephemerality alone does not confine the write; only a fork does."""
        runner = _link_runner(
            _project(),
            _environments({"id": "preview-id", "name": "preview", "isEphemeral": True}),
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="would span both"):
                resolve_railway_link("myapp")

    def test_a_fork_share_is_confined(self) -> None:
        project = _project(
            [
                {
                    "node": {
                        "id": "fork-id",
                        "name": "preview",
                        "serviceInstances": {
                            "edges": [
                                {
                                    "node": {
                                        "id": "instance-id",
                                        "serviceId": "service-id",
                                    }
                                }
                            ]
                        },
                    }
                }
            ]
        )
        runner = _link_runner(
            project,
            _environments(
                {
                    "id": "fork-id",
                    "name": "preview",
                    "isEphemeral": True,
                    "sourceEnvironment": {"id": "environment-id", "name": "production"},
                }
            ),
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            link = resolve_railway_link("myapp")

        assert link.service_id == "service-id"

    def test_refuses_a_changed_service(self) -> None:
        runner = _link_runner(
            _project(),
            _environments(),
            [{"id": "different-service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="changed"):
                resolve_railway_link("myapp")

    def test_refuses_an_ambiguous_linked_environment(self) -> None:
        runner = _link_runner(
            _project(),
            [
                {"id": "environment-id", "name": "production", "isLinked": True},
                {"id": "second-id", "name": "second", "isLinked": True},
            ],
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="exactly one linked"):
                resolve_railway_link("myapp")

    def test_refuses_an_undescribed_environment(self) -> None:
        project = _project([{"node": {"id": "unknown-id", "name": "unknown"}}])
        runner = _link_runner(
            project,
            _environments(),
            [{"id": "service-id", "name": "myapp"}],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="scope cannot"):
                resolve_railway_link("myapp")

    def test_refuses_a_missing_app_service(self) -> None:
        runner = _link_runner(
            _project(),
            _environments(),
            [],
        )
        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            with pytest.raises(RailwayApiError, match="does not agree"):
                resolve_railway_link("myapp")


class _SubprocessTransport:
    """The real runner with ``subprocess.run`` replaced beneath it."""

    def __init__(self, instance: dict[str, object]) -> None:
        self.instance = instance
        self.mutations: list[dict[str, object]] = []
        self.fail_next_read = False

    def __call__(self, cmd: list[str], **kwargs: object) -> Mock:
        assert cmd[0] == "railway"
        args = cmd[1:]
        assert "api" in args
        variables = json.loads(args[args.index("--variables") + 1])
        query = args[-1]
        if "query ServiceInstanceSettings" in query:
            if self.fail_next_read:
                self.fail_next_read = False
                raise subprocess.TimeoutExpired(cmd, 60)
            return Mock(
                returncode=0,
                stdout=json.dumps({"data": {"serviceInstance": dict(self.instance)}}),
                stderr="",
            )
        service_input = variables["input"]
        assert isinstance(service_input, dict)
        self.mutations.append(service_input)
        if service_input.get("railwayConfigFile", "sentinel") is None:
            self.instance["railwayConfigFile"] = None
            self.fail_next_read = True
        for key, value in service_input.items():
            if key != "railwayConfigFile":
                self.instance[key] = value
        return Mock(
            returncode=0,
            stdout=json.dumps({"data": {"serviceInstanceUpdate": True}}),
            stderr="",
        )


class _FakeApi:
    """A stateful stand-in for ``railway api`` read and update calls."""

    def __init__(
        self,
        instance: dict[str, object],
        *,
        ignore_updates: bool = False,
        ignore_clear: bool = False,
        confirm: bool = True,
        ignore_healthcheck: bool = False,
        change_instance_after_first_read: bool = False,
        fail_after_clear: bool = False,
    ) -> None:
        self.instance = instance
        self.ignore_updates = ignore_updates
        self.ignore_clear = ignore_clear
        self.confirm = confirm
        self.ignore_healthcheck = ignore_healthcheck
        self.change_instance_after_first_read = change_instance_after_first_read
        self.fail_after_clear = fail_after_clear
        self.calls: list[str] = []
        self.reads = 0
        self.fail_next_read = False

    def __call__(
        self,
        query: str,
        variables: dict[str, object],
        operation: str,
    ) -> dict[str, object]:
        self.calls.append(operation)
        if "query ServiceInstanceSettings" in query:
            if self.fail_next_read:
                self.fail_next_read = False
                raise TimeoutError("simulated interruption")
            if self.change_instance_after_first_read and self.reads > 0:
                self.instance["id"] = "other-instance"
            self.reads += 1
            return {"serviceInstance": dict(self.instance)}
        if not self.confirm:
            return {"serviceInstanceUpdate": False}
        service_input = variables["input"]
        assert isinstance(service_input, dict)
        if "railwayConfigFile" in service_input:
            if not self.ignore_clear:
                self.instance["railwayConfigFile"] = service_input["railwayConfigFile"]
                if self.fail_after_clear and service_input["railwayConfigFile"] is None:
                    self.fail_next_read = True
        if not self.ignore_updates:
            for key, value in service_input.items():
                if key == "railwayConfigFile":
                    continue
                if self.ignore_healthcheck and key == "healthcheckType":
                    continue
                self.instance[key] = value
        return {"serviceInstanceUpdate": True}


class _RepairMismatchApi(_FakeApi):
    """A provider that ignores the first HTTP field and then corrupts a value."""

    def __call__(
        self,
        query: str,
        variables: dict[str, object],
        operation: str,
    ) -> dict[str, object]:
        if "query ServiceInstanceSettings" in query:
            return super().__call__(query, variables, operation)
        service_input = variables.get("input", {})
        if (
            isinstance(service_input, dict)
            and "healthcheckType" in service_input
            and "startCommand" in service_input
        ):
            adjusted = {
                key: value
                for key, value in service_input.items()
                if key != "healthcheckType"
            }
            return super().__call__(query, {**variables, "input": adjusted}, operation)
        result = super().__call__(query, variables, operation)
        if service_input == {"healthcheckType": "HTTP"}:
            self.instance["startCommand"] = "./wrong.sh"
        return result


class _TransportApi:
    """A stateful transport double for the real ``railway api`` argv."""

    def __init__(self, instance: dict[str, object]) -> None:
        self.instance = instance
        self.mutations: list[dict[str, object]] = []
        self.fail_next_read = False

    def __call__(self, args: list[str], timeout: int = 60) -> Mock:
        variables = json.loads(args[args.index("--variables") + 1])
        query = args[-1]
        if "query ServiceInstanceSettings" in query:
            if self.fail_next_read:
                self.fail_next_read = False
                raise TimeoutError("interrupted")
            return _ok({"data": {"serviceInstance": dict(self.instance)}})
        service_input = variables["input"]
        assert isinstance(service_input, dict)
        self.mutations.append(service_input)
        if service_input.get("railwayConfigFile", "sentinel") is None:
            self.instance["railwayConfigFile"] = None
            self.fail_next_read = True
        for key, value in service_input.items():
            if key != "railwayConfigFile":
                self.instance[key] = value
        return _ok({"data": {"serviceInstanceUpdate": True}})


def _ensure(fake: _FakeApi) -> tuple[str, object]:
    with patch.object(_railway_api, "_api_data", side_effect=fake):
        return ensure_service_instance_settings(_link(), _settings())


class TestEnsureServiceInstanceSettings:
    """The apply, readback, clear and reread protocol."""

    def test_matching_settings_and_clear_path_is_a_noop(self) -> None:
        fake = _FakeApi(_instance())

        outcome, _ = _ensure(fake)
        assert outcome == "unchanged"
        assert fake.calls == ["read the Railway service instance"]

    def test_applies_reads_back_clears_and_rereads(self) -> None:
        fake = _FakeApi(_instance(startCommand=None, railwayConfigFile="railway.json"))

        outcome, _ = _ensure(fake)
        assert outcome == "updated"
        assert fake.instance["startCommand"] == "./start.sh"
        assert fake.instance["railwayConfigFile"] is None
        assert fake.calls == [
            "read the Railway service instance",
            "apply the Railway service settings",
            "read the Railway service instance",
            "clear the Railway Config File path",
            "read the Railway service instance",
        ]

    def test_matching_settings_with_a_config_path_clears_it(self) -> None:
        fake = _FakeApi(_instance(railwayConfigFile="railway.json"))

        outcome, _ = _ensure(fake)
        assert outcome == "updated"
        assert fake.instance["railwayConfigFile"] is None

    def test_a_mismatch_after_apply_refuses_before_the_clear(self) -> None:
        fake = _FakeApi(
            _instance(startCommand=None, railwayConfigFile="railway.json"),
            ignore_updates=True,
        )

        with pytest.raises(RailwayApiError, match="read back different"):
            _ensure(fake)
        assert "clear the Railway Config File path" not in fake.calls

    def test_a_failed_clear_refuses(self) -> None:
        fake = _FakeApi(_instance(railwayConfigFile="railway.json"), ignore_clear=True)

        with pytest.raises(RailwayApiError, match="still reports a Config File path"):
            _ensure(fake)
        assert "clear the Railway Config File path" in fake.calls

    def test_an_unconfirmed_mutation_refuses(self) -> None:
        fake = _FakeApi(_instance(railwayConfigFile="railway.json"), confirm=False)

        with pytest.raises(RailwayApiError, match="did not confirm"):
            _ensure(fake)

    def test_sets_the_http_healthcheck_type(self) -> None:
        fake = _FakeApi(_instance(healthcheckType="TCP"))

        outcome, _ = _ensure(fake)
        assert outcome == "updated"
        assert fake.instance["healthcheckType"] == "HTTP"

    def test_read_refuses_a_different_service_instance(self) -> None:
        fake = _FakeApi(_instance(environmentId="other-environment"))

        with patch.object(_railway_api, "_api_data", side_effect=fake):
            with pytest.raises(RailwayApiError, match="different service instance"):
                read_service_instance(_link())

    def test_read_refuses_a_missing_config_file_field(self) -> None:
        instance = _instance()
        del instance["railwayConfigFile"]
        fake = _FakeApi(instance)

        with patch.object(_railway_api, "_api_data", side_effect=fake):
            with pytest.raises(RailwayApiError, match="did not report the Config File"):
                read_service_instance(_link())

    def test_read_refuses_a_changed_instance_id(self) -> None:
        fake = _FakeApi(
            _instance(startCommand=None), change_instance_after_first_read=True
        )

        with pytest.raises(RailwayApiError, match="service instance changed"):
            _ensure(fake)

    def test_refuses_to_clear_without_proving_http(self) -> None:
        """A repair that never reads back HTTP must not reach the clear."""
        fake = _FakeApi(
            _instance(healthcheckType="TCP", railwayConfigFile="railway.json"),
            ignore_healthcheck=True,
        )

        with pytest.raises(RailwayApiError, match="HTTP healthcheck"):
            _ensure(fake)
        assert "clear the Railway Config File path" not in fake.calls

    def test_repair_mismatch_refuses_before_the_clear(self) -> None:
        """A repair read that loses a contract value must not reach the clear."""
        fake = _RepairMismatchApi(
            _instance(healthcheckType="TCP", railwayConfigFile="railway.json")
        )

        with pytest.raises(RailwayApiError, match="after the healthcheck update"):
            _ensure(fake)
        assert "clear the Railway Config File path" not in fake.calls

    def test_announces_the_pre_clear_path(self) -> None:
        """The caller receives the pre-clear evidence before the clear."""
        fake = _FakeApi(_instance(railwayConfigFile="old.toml"))
        seen: list[str | None] = []

        with patch.object(_railway_api, "_api_data", side_effect=fake):
            ensure_service_instance_settings(
                _link(),
                _settings(),
                announce_clear=lambda current: seen.append(current.railway_config_file),
            )

        assert seen == ["old.toml"]

    def test_interrupted_clear_is_safe_to_rerun(self) -> None:
        fake = _FakeApi(
            _instance(railwayConfigFile="railway.json"), fail_after_clear=True
        )

        with pytest.raises(TimeoutError):
            _ensure(fake)
        assert fake.instance["railwayConfigFile"] is None

        outcome, _ = _ensure(fake)
        assert outcome == "unchanged"


class TestApiTransport:
    """The transport goes through ``railway api`` and fails closed."""

    def test_read_uses_the_railway_api_command(self) -> None:
        seen: dict[str, list[str]] = {}

        def runner(args: list[str], timeout: int = 60) -> Mock:
            seen["args"] = args
            return _ok({"data": {"serviceInstance": _instance()}})

        with patch.object(_railway_api._railway_cli, "run_railway_command", runner):
            result = read_service_instance(_link())

        assert result.builder == "RAILPACK"
        assert result.dockerfile_path is None
        assert seen["args"][0] == "api"
        assert "--variables" in seen["args"]
        variables = json.loads(seen["args"][seen["args"].index("--variables") + 1])
        assert variables == {
            "environmentId": "environment-id",
            "serviceId": "service-id",
        }
        assert "--compact" in seen["args"]

    @pytest.mark.parametrize(
        ("result", "match"),
        [
            (Mock(returncode=1, stdout="", stderr="boom"), "boom"),
            (Mock(returncode=0, stdout="not-json", stderr=""), "non-JSON"),
            (_ok({"errors": [{"message": "nope"}]}), "nope"),
            (_ok(["not-a-dict"]), "unexpected payload"),
            (_ok({"data": []}), "no data object"),
        ],
    )
    def test_api_failures_refuse(self, result: Mock, match: str) -> None:
        with patch.object(
            _railway_api._railway_cli, "run_railway_command", return_value=result
        ):
            with pytest.raises(RailwayApiError, match=match):
                read_service_instance(_link())

    def test_api_timeout_refuses(self) -> None:
        with patch.object(
            _railway_api._railway_cli,
            "run_railway_command",
            side_effect=TimeoutError("timed out"),
        ):
            with pytest.raises(RailwayApiError, match="Unable to read"):
                read_service_instance(_link())

    def test_non_json_status_refuses(self) -> None:
        with patch.object(
            _railway_api._railway_cli,
            "run_railway_command",
            return_value=Mock(returncode=0, stdout="not-json", stderr=""),
        ):
            with pytest.raises(RailwayApiError, match="not JSON"):
                resolve_railway_link("myapp")

    def test_status_failure_refuses(self) -> None:
        with patch.object(
            _railway_api._railway_cli,
            "run_railway_command",
            return_value=Mock(returncode=1, stdout="", stderr="boom"),
        ):
            with pytest.raises(RailwayApiError, match="boom"):
                resolve_railway_link("myapp")

    def test_subprocess_transport_serializes_the_clear_and_retry_writes_nothing(
        self,
    ) -> None:
        """The real runner serializes the clear; a retry performs reads only."""
        fake = _SubprocessTransport(
            _instance(startCommand=None, railwayConfigFile="old.toml")
        )

        with patch("quickscale_cli.utils._railway_cli.subprocess.run", fake):
            with pytest.raises(RailwayApiError, match="Unable to read"):
                ensure_service_instance_settings(_link(), _settings())
            assert {"railwayConfigFile": None} in fake.mutations
            assert fake.instance["railwayConfigFile"] is None

            writes = len(fake.mutations)
            outcome, _ = ensure_service_instance_settings(_link(), _settings())
            assert outcome == "unchanged"
            assert len(fake.mutations) == writes

    def test_transport_serializes_the_clear_and_rerun_is_safe(self) -> None:
        """The clear is null on the wire and a rerun after interruption is safe."""
        fake = _TransportApi(_instance(startCommand=None, railwayConfigFile="old.toml"))

        with patch.object(_railway_api._railway_cli, "run_railway_command", fake):
            with pytest.raises(RailwayApiError, match="Unable to read"):
                ensure_service_instance_settings(_link(), _settings())

            assert {"railwayConfigFile": None} in fake.mutations
            assert fake.instance["railwayConfigFile"] is None

            outcome, _ = ensure_service_instance_settings(_link(), _settings())
            assert outcome == "unchanged"
