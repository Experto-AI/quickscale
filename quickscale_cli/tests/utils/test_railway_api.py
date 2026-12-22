"""Tests for the Railway link-proof seam."""

from __future__ import annotations

import json
from unittest.mock import Mock, patch

import pytest

from quickscale_cli.utils import _railway_api
from quickscale_cli.utils._railway_api import (
    RailwayApiError,
    RailwayLink,
    prove_railway_deploy_target,
    read_service_instance,
    resolve_railway_link,
)


def _ok(payload: object) -> Mock:
    return Mock(returncode=0, stdout=json.dumps(payload), stderr="")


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


def _link() -> RailwayLink:
    return RailwayLink(
        project_id="project-id",
        environment_id="environment-id",
        environment_name="production",
        environment_is_fork=False,
        service_id="service-id",
        service_name="myapp",
    )


def _instance_payload(**overrides: object) -> dict[str, object]:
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
    return {"data": {"serviceInstance": instance}}


class TestProveRailwayDeployTarget:
    """The apply upload proof binds IDs at the project path, without confinement."""

    def test_proves_ids_at_the_project_path(self, tmp_path) -> None:
        calls: list[tuple[list[str], object]] = []

        def run(args, timeout=30, cwd=None):
            calls.append((args, cwd))
            if args == ["status", "--json"]:
                return _ok(_project())
            if args == ["environment", "list", "--json"]:
                return _ok({"environments": _environments()})
            if args == ["service", "list", "--json"]:
                return _ok([{"id": "service-id", "name": "myapp"}])
            raise AssertionError(f"unexpected Railway command: {args}")

        with patch.object(_railway_api._railway_cli, "run_railway_command", run):
            link = prove_railway_deploy_target("myapp", tmp_path)

        assert link == RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        )
        assert calls == [
            (["status", "--json"], tmp_path),
            (["environment", "list", "--json"], tmp_path),
            (["environment", "list", "--json"], tmp_path),
            (["service", "list", "--json"], tmp_path),
        ]

    def test_delayed_status_service_is_unproved(self, tmp_path) -> None:
        # The single status read reports the old app service while the
        # independent service list names only its replacement: the
        # assembled target is unproved, so no upload is bound to it.
        runner = _link_runner(
            _project(),
            _environments(),
            [{"id": "service-2", "name": "myapp"}],
        )

        def run(args, timeout=30, cwd=None):
            if args == ["service", "list", "--json"]:
                return runner(args, timeout=timeout)
            return runner(args, timeout=timeout)

        with patch.object(_railway_api._railway_cli, "run_railway_command", run):
            with pytest.raises(RailwayApiError, match="changed while"):
                prove_railway_deploy_target("myapp", tmp_path)

    def test_renamed_service_is_unproved(self, tmp_path) -> None:
        # The status read names `myapp` by id, but the live service
        # list row for that id now carries a different name: the
        # corroboration must refuse instead of binding that id.
        runner = _link_runner(
            _project(),
            _environments(),
            [{"id": "service-id", "name": "renamed-app"}],
        )

        def run(args, timeout=30, cwd=None):
            return runner(args, timeout=timeout)

        with patch.object(_railway_api._railway_cli, "run_railway_command", run):
            with pytest.raises(RailwayApiError, match="no longer names"):
                prove_railway_deploy_target("myapp", tmp_path)

    def test_unlinked_status_is_unproved(self, tmp_path) -> None:
        def run(args, timeout=30, cwd=None):
            return Mock(returncode=1, stdout="", stderr="No linked project found")

        with patch.object(_railway_api._railway_cli, "run_railway_command", run):
            with pytest.raises(RailwayApiError, match="No linked project"):
                prove_railway_deploy_target("myapp", tmp_path)


class TestReadServiceInstance:
    """The read-only live readback proves applied settings."""

    def test_reads_the_live_values(self) -> None:
        runner = Mock(
            returncode=0,
            stdout=json.dumps(_instance_payload()),
            stderr="",
        )
        with patch.object(
            _railway_api._railway_cli, "run_railway_command", return_value=runner
        ) as run:
            instance = read_service_instance(_link())

        assert instance.start_command == "./start.sh"
        assert instance.pre_deploy_command == ("./predeploy.sh",)
        assert instance.healthcheck_type == "HTTP"
        assert instance.railway_config_file is None
        assert run.call_args.args[0][:2] == ["api", "--variables"]

    def test_refuses_a_missing_config_file_field(self) -> None:
        payload = _instance_payload()
        del payload["data"]["serviceInstance"]["railwayConfigFile"]  # type: ignore[index]
        runner = Mock(returncode=0, stdout=json.dumps(payload), stderr="")
        with patch.object(
            _railway_api._railway_cli, "run_railway_command", return_value=runner
        ):
            with pytest.raises(RailwayApiError, match="did not report"):
                read_service_instance(_link())

    def test_refuses_a_different_instance(self) -> None:
        runner = Mock(
            returncode=0,
            stdout=json.dumps(_instance_payload(serviceId="other-id")),
            stderr="",
        )
        with patch.object(
            _railway_api._railway_cli, "run_railway_command", return_value=runner
        ):
            with pytest.raises(RailwayApiError, match="different service instance"):
                read_service_instance(_link())
