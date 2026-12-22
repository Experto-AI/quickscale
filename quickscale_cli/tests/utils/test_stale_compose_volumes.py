"""Tests for leftover Compose volume detection and its apply/up remediation.

Regression context: `quickscale apply` on a freshly generated project silently
attached to a Docker volume left behind by an earlier project of the same
directory name.  The stale database carried that project's migration history,
so `migrate` aborted with ``InconsistentMigrationHistory: Migration
admin.0001_initial is applied before its dependency
quickscale_modules_auth.0001_initial`` and nothing in the output pointed at the
real cause.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest


from quickscale_cli.utils._docker_ownership import (
    namespace_witness as _real_namespace_witness,
)
from quickscale_cli.utils._railway_cli import RailwayLinkState
from quickscale_cli.utils.docker_utils import (
    ComposeIdentity,
    ComposeServiceIdentity,
    ComposeVolumeIdentity,
    VolumeRemovalUncertain,
    find_stale_project_volumes,
    list_project_volumes,
    remove_volumes,
)


@pytest.fixture(autouse=True)
def _isolated_lock_home(tmp_path, monkeypatch):
    """Keep Compose namespace locks in the test's temporary directory."""
    monkeypatch.setenv("HOME", str(tmp_path))
    # Intent binding reads the live Railway link state; simulate a
    # confirmed-unlinked provider so the strict fake subprocess runners in
    # this module never see a real ``railway status`` invocation.
    monkeypatch.setattr(
        "quickscale_cli.utils._railway_cli.get_railway_link_state",
        lambda *args, **kwargs: RailwayLinkState.UNLINKED,
    )


COMPOSE_FILE = """\
services:
  db:
    image: postgres:18-alpine
    volumes:
      - postgres_data:/var/lib/postgresql
  backend:
    build: .
    volumes:
      - static_volume:/app/staticfiles
      - ./local:/app/local

volumes:
  postgres_data:
  static_volume:
  media_volume:
    driver: local
"""


def _project(tmp_path: Path, name: str = "test87") -> Path:
    project = tmp_path / name
    project.mkdir()
    (project / "docker-compose.yml").write_text(COMPOSE_FILE)
    return project


def _identity(
    project_name: str = "test87",
    *,
    volumes: dict[str, ComposeVolumeIdentity] | None = None,
) -> ComposeIdentity:
    if volumes is None:
        volumes = {
            "postgres_data": ComposeVolumeIdentity(f"{project_name}_postgres_data"),
            "static_volume": ComposeVolumeIdentity(f"{project_name}_static_volume"),
            "media_volume": ComposeVolumeIdentity(f"{project_name}_media_volume"),
        }
    model = json.dumps(
        {
            "name": project_name,
            "services": {"backend": {}},
            "networks": {"default": {"name": f"{project_name}_default"}},
        }
    )
    return ComposeIdentity(
        project_name,
        Path("/project"),
        {"backend": ComposeServiceIdentity("backend", f"{project_name}_backend")},
        volumes,
        "",
        model,
    )


class TestFindStaleProjectVolumes:
    """Detection of pre-existing volumes for a project's Compose namespace."""

    def test_reports_only_volumes_in_the_resolved_namespace(
        self, tmp_path, monkeypatch
    ):
        project = _project(tmp_path)
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes",
            lambda project_name, volumes: [
                (logical_key, name)
                for logical_key, name in volumes.items()
                if name != "test87_media_volume"
            ],
        )

        assert find_stale_project_volumes(project, identity=_identity()) == [
            ("postgres_data", "test87_postgres_data"),
            ("static_volume", "test87_static_volume"),
        ]

    def test_uses_the_effective_project_name_not_the_directory(
        self, tmp_path, monkeypatch
    ):
        """COMPOSE_PROJECT_NAME changes the candidate namespace."""
        project = _project(tmp_path, "renamed-checkout")
        seen: list[tuple[str, dict[str, str]]] = []

        def _record(project_name, volumes):
            seen.append((project_name, volumes))
            return []

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes", _record
        )

        assert (
            find_stale_project_volumes(project, identity=_identity("explicit-scope"))
            == []
        )
        assert seen == [
            (
                "explicit-scope",
                {
                    "postgres_data": "explicit-scope_postgres_data",
                    "static_volume": "explicit-scope_static_volume",
                    "media_volume": "explicit-scope_media_volume",
                },
            )
        ]

    def test_unresolved_identity_reports_nothing(self, tmp_path, monkeypatch):
        """A failed Compose resolution never falls back to the directory name."""
        project = _project(tmp_path)
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: None,
        )
        assert find_stale_project_volumes(project) is None

    def test_external_volumes_are_never_candidates(self, tmp_path, monkeypatch):
        """An operator-declared external volume is outside cleanup ownership."""
        project = _project(tmp_path)
        identity = _identity(
            volumes={
                "postgres_data": ComposeVolumeIdentity("test87_postgres_data"),
                "shared_media": ComposeVolumeIdentity(
                    "demo_postgres_data", external=True
                ),
            }
        )
        seen: list[dict[str, str]] = []

        def _record(project_name, volumes):
            seen.append(volumes)
            return []

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes", _record
        )

        assert find_stale_project_volumes(project, identity=identity) == []
        assert seen == [{"postgres_data": "test87_postgres_data"}]

    def test_external_alias_blocks_a_managed_physical_name(self, tmp_path, monkeypatch):
        """One external declaration removes that physical name from cleanup."""
        project = _project(tmp_path)
        identity = _identity(
            volumes={
                "managed": ComposeVolumeIdentity("shared_data"),
                "external_alias": ComposeVolumeIdentity("shared_data", external=True),
            }
        )
        seen: list[dict[str, str]] = []

        def _record(project_name, volumes):
            seen.append(volumes)
            return []

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes", _record
        )

        assert find_stale_project_volumes(project, identity=identity) == []
        assert seen == [{}]

    def test_custom_physical_volume_name_is_used(self, tmp_path, monkeypatch):
        """A `name:` override is the physical name Compose creates."""
        project = _project(tmp_path)
        identity = _identity(
            volumes={"postgres_data": ComposeVolumeIdentity("custom_database")}
        )
        seen: list[dict[str, str]] = []

        def _record(project_name, volumes):
            seen.append(volumes)
            return []

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes", _record
        )

        assert find_stale_project_volumes(project, identity=identity) == []
        assert seen == [{"postgres_data": "custom_database"}]

    def test_project_without_compose_file_reports_nothing(self, tmp_path):
        project = tmp_path / "no-compose"
        project.mkdir()
        assert find_stale_project_volumes(project) == []

    def test_explicit_identity_does_not_require_a_local_compose_file(
        self, tmp_path, monkeypatch
    ):
        """A COMPOSE_FILE project has an identity without docker-compose.yml."""
        project = tmp_path / "external-file"
        project.mkdir()
        seen: list[tuple[str, dict[str, str]]] = []

        def _record(project_name, volumes):
            seen.append((project_name, volumes))
            return []

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.list_project_volumes", _record
        )

        assert find_stale_project_volumes(project, identity=_identity()) == []
        assert seen == [
            (
                "test87",
                {
                    "postgres_data": "test87_postgres_data",
                    "static_volume": "test87_static_volume",
                    "media_volume": "test87_media_volume",
                },
            )
        ]


class TestListProjectVolumes:
    """`docker volume ls` names plus exact `volume inspect` labels."""

    def _fake_docker(self, monkeypatch, volumes: dict[str, dict[str, str]]):
        calls: list[list[str]] = []

        def _run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["docker", "volume", "ls"]:
                stdout = "\n".join(volumes) + ("\n" if volumes else "")
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if cmd[:3] == ["docker", "volume", "inspect"]:
                name = cmd[-1]
                labels = volumes.get(name)
                if labels is None:
                    return subprocess.CompletedProcess(
                        cmd, 1, stdout="", stderr="no such volume"
                    )
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps({"Name": name, "Labels": labels}),
                    stderr="",
                )
            raise AssertionError(cmd)

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        return calls

    def test_requires_both_project_and_logical_volume_labels(self, monkeypatch):
        calls = self._fake_docker(
            monkeypatch,
            {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                },
                "test87_media": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "other_volume",
                },
                "test87_foreign_label": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                },
            },
        )
        assert list_project_volumes(
            "test87",
            {
                "postgres_data": "test87_postgres_data",
                "media": "test87_media",
            },
        ) == [("postgres_data", "test87_postgres_data")]
        assert "label=com.docker.compose.project=test87" in calls[0]
        assert calls[1][:3] == ["docker", "volume", "inspect"]

    def test_malformed_inspect_output_is_unavailable_not_empty(self, monkeypatch):
        def _run(cmd, **kwargs):
            if cmd[:3] == ["docker", "volume", "ls"]:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="test87_postgres_data\n", stderr=""
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="not-json", stderr="")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    def test_inconsistent_project_label_is_unavailable(self, monkeypatch):
        self._fake_docker(
            monkeypatch,
            {
                "test87_postgres_data": {
                    "com.docker.compose.project": "other-project",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
        )
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    def test_docker_unavailable_is_unavailable_not_empty(self, monkeypatch):
        def _boom(*args, **kwargs):
            raise FileNotFoundError("docker")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _boom)
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    def test_no_candidates_skips_docker_entirely(self, monkeypatch):
        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("docker must not be invoked")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _fail)
        assert list_project_volumes("test87", {}) == []

    def test_label_whitespace_is_not_normalized(self, monkeypatch):
        """A logical label with trailing space is a different Docker label."""
        self._fake_docker(
            monkeypatch,
            {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data ",
                }
            },
        )

        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            == []
        )

    def test_label_carriage_return_is_not_normalized(self, monkeypatch):
        """A trailing carriage return stays part of the logical label."""
        self._fake_docker(
            monkeypatch,
            {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data\r",
                }
            },
        )

        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            == []
        )

    def test_inspect_failure_is_unavailable(self, monkeypatch):
        def _run(cmd, **kwargs):
            if cmd[:3] == ["docker", "volume", "ls"]:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="test87_postgres_data\n", stderr=""
                )
            raise FileNotFoundError("docker")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    def test_inspect_nonzero_is_unavailable(self, monkeypatch):
        def _run(cmd, **kwargs):
            if cmd[:3] == ["docker", "volume", "ls"]:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="test87_postgres_data\n", stderr=""
                )
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="missing")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    @pytest.mark.parametrize(
        "payload",
        [
            {"Name": "other", "Labels": {"com.docker.compose.project": "test87"}},
            {"Name": "test87_postgres_data", "Labels": None},
            {
                "Name": "test87_postgres_data",
                "Labels": {"com.docker.compose.volume": "postgres_data"},
            },
            {
                "Name": "test87_postgres_data",
                "Labels": {"com.docker.compose.project": "test87"},
            },
        ],
    )
    def test_malformed_inspect_payload_is_unavailable(self, monkeypatch, payload):
        def _run(cmd, **kwargs):
            if cmd[:3] == ["docker", "volume", "ls"]:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="test87_postgres_data\n", stderr=""
                )
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps(payload), stderr=""
            )

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        assert (
            list_project_volumes("test87", {"postgres_data": "test87_postgres_data"})
            is None
        )

    def test_empty_project_name_has_no_pairs(self):
        from quickscale_cli.utils._compose_volumes import _project_volume_pairs

        assert _project_volume_pairs("") == []


class TestRemoveVolumes:
    """Volume removal reporting and ownership enforcement."""

    def _owned(self, monkeypatch, pairs):
        by_name = {physical: ("test87", logical) for logical, physical in pairs}
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: by_name.get(name),
        )

    def test_splits_removed_and_failed(self, monkeypatch):
        self._owned(monkeypatch, [("first", "ok_volume"), ("second", "busy_volume")])

        def _run(cmd, **kwargs):
            code = 0 if cmd[-1] == "ok_volume" else 1
            stderr = "" if code == 0 else "Error response from daemon: volume is in use"
            return subprocess.CompletedProcess(cmd, code, stdout="", stderr=stderr)

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        removed, failed = remove_volumes(
            "test87",
            [("first", "ok_volume"), ("second", "busy_volume")],
        )
        assert removed == ["ok_volume"]
        assert failed == ["busy_volume"]

    def test_docker_timeout_is_an_uncertain_outcome(self, monkeypatch):
        self._owned(monkeypatch, [("first", "stuck_volume")])

        def _boom(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="docker", timeout=30)

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _boom)
        with pytest.raises(VolumeRemovalUncertain) as caught:
            remove_volumes("test87", [("first", "stuck_volume")])
        assert caught.value.removed == []
        assert caught.value.failed == []
        assert caught.value.uncertain == ["stuck_volume"]

    def test_docker_transport_exit_is_an_uncertain_outcome(self, monkeypatch):
        """A nonzero client exit without a daemon answer is not a rejection."""
        self._owned(monkeypatch, [("first", "unconfirmed_volume")])

        def _run(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout="",
                stderr="error during connect: connection reset by peer",
            )

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        with pytest.raises(VolumeRemovalUncertain) as caught:
            remove_volumes("test87", [("first", "unconfirmed_volume")])
        assert caught.value.removed == []
        assert caught.value.failed == []
        assert caught.value.uncertain == ["unconfirmed_volume"]

    def test_gateway_timeout_is_an_uncertain_outcome(self, monkeypatch):
        """A daemon error prefix alone does not prove the removal ended."""
        self._owned(monkeypatch, [("first", "gateway_volume")])

        def _run(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout="",
                stderr="Error response from daemon: Gateway Timeout",
            )

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        with pytest.raises(VolumeRemovalUncertain) as caught:
            remove_volumes("test87", [("first", "gateway_volume")])
        assert caught.value.removed == []
        assert caught.value.failed == []
        assert caught.value.uncertain == ["gateway_volume"]

    def test_killed_client_is_an_uncertain_outcome(self, monkeypatch):
        """A negative client exit never proves the removal outcome."""
        self._owned(monkeypatch, [("first", "killed_volume")])

        def _run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, -9, stdout="", stderr="Killed")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        with pytest.raises(VolumeRemovalUncertain) as caught:
            remove_volumes("test87", [("first", "killed_volume")])
        assert caught.value.uncertain == ["killed_volume"]

    def test_volume_ownership_exposes_exact_labels(self, monkeypatch):
        """The public wrapper returns the inspected project and logical key."""
        from quickscale_cli.utils._compose_volumes import volume_ownership

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: ("test87", "postgres_data"),
        )

        assert volume_ownership("test87_postgres_data") == (
            "test87",
            "postgres_data",
        )

    def test_docker_launch_failure_is_a_confirmed_failure(self, monkeypatch):
        """A client that never started sent no removal request."""
        self._owned(monkeypatch, [("first", "unreachable_docker")])

        def _missing(*args, **kwargs):
            raise FileNotFoundError("docker")

        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.subprocess.run", _missing
        )
        removed, failed = remove_volumes("test87", [("first", "unreachable_docker")])
        assert removed == []
        assert failed == ["unreachable_docker"]

    def test_mixed_outcomes_report_removed_and_uncertain_volumes(self, monkeypatch):
        self._owned(
            monkeypatch,
            [("first", "ok_volume"), ("second", "stuck_volume")],
        )

        def _run(cmd, **kwargs):
            if cmd[-1] == "stuck_volume":
                raise subprocess.TimeoutExpired(cmd="docker", timeout=30)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        with pytest.raises(VolumeRemovalUncertain) as caught:
            remove_volumes(
                "test87",
                [("first", "ok_volume"), ("second", "stuck_volume")],
            )
        assert caught.value.removed == ["ok_volume"]
        assert caught.value.failed == []
        assert caught.value.uncertain == ["stuck_volume"]

    def test_unavailable_ownership_refuses_every_removal(self, monkeypatch):
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: None,
        )

        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("docker volume rm must not run")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _fail)
        removed, failed = remove_volumes("test87", [("first", "foreign_volume")])
        assert removed == []
        assert failed == ["foreign_volume"]

    def test_rejects_a_changed_logical_key_at_removal(self, monkeypatch):
        """The exact key that authorized the census must still match."""
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: ("test87", "b"),
        )

        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("docker volume rm must not run")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _fail)
        removed, failed = remove_volumes("test87", [("a", "shared_data")])
        assert removed == []
        assert failed == ["shared_data"]

    def test_refuses_a_volume_without_ownership_labels(self, monkeypatch):
        """A same-named volume outside the project/key labels is never deleted."""
        self._owned(monkeypatch, [])

        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("docker volume rm must not run")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _fail)
        removed, failed = remove_volumes("test87", [("first", "foreign_volume")])
        assert removed == []
        assert failed == ["foreign_volume"]

    def test_rejects_a_logical_label_with_trailing_whitespace(self, monkeypatch):
        """An inexact logical label never reaches the removal command."""
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: ("test87", "postgres_data "),
        )

        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("docker volume rm must not run")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _fail)
        removed, failed = remove_volumes("test87", [("postgres_data", "shared_data")])
        assert removed == []
        assert failed == ["shared_data"]

    def test_skips_a_second_pair_for_the_same_physical_volume(self, monkeypatch):
        """One physical volume is attempted once per removal call."""
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership",
            lambda name: ("test87", "first"),
        )
        calls: list[list[str]] = []

        def _run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        removed, failed = remove_volumes(
            "test87",
            [("first", "shared_volume"), ("second", "shared_volume")],
        )

        assert removed == ["shared_volume"]
        assert failed == []
        assert calls == [["docker", "volume", "rm", "shared_volume"]]

    def test_reproves_each_removal_at_its_own_boundary(self, monkeypatch):
        """A volume relabelled after the first removal is not deleted."""
        queries: list[str] = []

        def _ownership(name):
            queries.append(name)
            if name == "first_volume":
                return ("test87", "first")
            return ("other", "second")

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._volume_ownership", _ownership
        )

        def _run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        removed, failed = remove_volumes(
            "test87",
            [("first", "first_volume"), ("second", "second_volume")],
        )

        assert removed == ["first_volume"]
        assert failed == ["second_volume"]
        assert queries == ["first_volume", "second_volume"]

    def test_inspects_the_target_immediately_before_each_removal(self, monkeypatch):
        """The exact target's labels are the last observation before ``rm``."""
        calls: list[list[str]] = []

        def _run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["docker", "volume", "inspect"]:
                name = cmd[-1]
                logical = {"db_data": "postgres_data", "media_data": "media"}[name]
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps(
                        {
                            "Name": name,
                            "Labels": {
                                "com.docker.compose.project": "test87",
                                "com.docker.compose.volume": logical,
                            },
                        }
                    ),
                    stderr="",
                )
            if cmd[:3] == ["docker", "volume", "rm"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            raise AssertionError(cmd)

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        removed, failed = remove_volumes(
            "test87",
            [("postgres_data", "db_data"), ("media", "media_data")],
        )

        assert removed == ["db_data", "media_data"]
        assert failed == []
        assert calls == [
            ["docker", "volume", "inspect", "--format", "{{json .}}", "db_data"],
            ["docker", "volume", "rm", "db_data"],
            ["docker", "volume", "inspect", "--format", "{{json .}}", "media_data"],
            ["docker", "volume", "rm", "media_data"],
        ]


class TestUpMigrationFailureRemediation:
    """`quickscale up` explains an inconsistent migration history."""

    INCONSISTENT_STDERR = (
        "django.db.migrations.exceptions.InconsistentMigrationHistory: Migration "
        "admin.0001_initial is applied before its dependency "
        "quickscale_modules_auth.0001_initial on database 'default'.\n"
    )

    def test_detects_inconsistent_migration_history_in_either_stream(self):
        from quickscale_cli.commands.development_commands import (
            _is_inconsistent_migration_history,
        )

        on_stderr = subprocess.CalledProcessError(
            1, ["docker", "exec", "c", "python", "manage.py", "migrate"]
        )
        on_stderr.stderr = self.INCONSISTENT_STDERR
        on_stderr.stdout = ""
        assert _is_inconsistent_migration_history(on_stderr) is True

        on_stdout = subprocess.CalledProcessError(1, ["migrate"])
        on_stdout.stderr = ""
        on_stdout.stdout = self.INCONSISTENT_STDERR
        assert _is_inconsistent_migration_history(on_stdout) is True

        unrelated = subprocess.CalledProcessError(1, ["migrate"])
        unrelated.stderr = "OperationalError: could not connect\n"
        unrelated.stdout = ""
        assert _is_inconsistent_migration_history(unrelated) is False

    def test_up_points_at_the_leftover_volume(self, tmp_path, monkeypatch, capsys):
        """The failure names the stale volumes instead of the generic tip."""
        from click.testing import CliRunner

        from quickscale_cli.commands.development_commands import up

        project = _project(tmp_path)
        monkeypatch.chdir(project)

        migrate_error = subprocess.CalledProcessError(
            1, ["docker", "exec", "c", "python", "manage.py", "migrate"]
        )
        migrate_error.stderr = self.INCONSISTENT_STDERR
        migrate_error.stdout = ""

        module = "quickscale_cli.commands.development_commands"
        monkeypatch.setattr(f"{module}._validate_theme_preflight_for_up", lambda: None)
        monkeypatch.setattr(f"{module}._validate_project_and_docker", lambda: True)
        monkeypatch.setattr(f"{module}.get_project_config", lambda strict=True: None)
        monkeypatch.setattr(f"{module}._backend_compose_environment", lambda: {})
        monkeypatch.setattr(
            f"{module}.effective_backend_port", lambda *args, **kwargs: 8000
        )
        monkeypatch.setattr(f"{module}.is_port_available", lambda port: True)
        monkeypatch.setattr(
            f"{module}.compose_project_present", lambda *args, **kwargs: False
        )
        monkeypatch.setattr(
            f"{module}.resolve_compose_identity", lambda *args, **kwargs: None
        )
        monkeypatch.setattr(
            f"{module}._require_docker_compose_command", lambda: ["docker", "compose"]
        )
        monkeypatch.setattr(
            f"{module}._run_docker_compose_up",
            lambda cmd, build, no_cache, environment=None: None,
        )

        def _raise_migrate(identity=None) -> None:
            raise migrate_error

        monkeypatch.setattr(f"{module}._run_migrations_after_up", _raise_migrate)
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda path, **kwargs: [("postgres_data", "test87_postgres_data")],
        )

        result = CliRunner().invoke(up)

        assert result.exit_code == 1
        assert "database migration failed" in result.output
        assert "test87_postgres_data" in result.output
        assert "quickscale down --volumes" in result.output
        # The generic tip must not be the only guidance offered.
        assert "database predates the modules embedded" in result.output

    def test_inconsistent_migration_help_without_census_does_not_guess(
        self, monkeypatch, capsys
    ):
        """An unreadable census never prints a guessed removal target."""
        from quickscale_cli.commands._development_up_errors import (
            _show_inconsistent_migration_history_help,
        )

        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda *args, **kwargs: None,
        )

        _show_inconsistent_migration_history_help()
        output = capsys.readouterr().err

        assert "Could not inspect" in output
        assert "quickscale down --volumes" in output
        assert "docker volume rm" not in output
        assert "<project>_postgres_data" not in output


class TestApplyInputDrift:
    """The child startup refuses inputs that changed after the census."""

    def test_changed_compose_inputs_refuse_startup(self, tmp_path, monkeypatch, capsys):
        from quickscale_cli.commands._runtime import _start_docker_impl

        project = _project(tmp_path)
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: ComposeIdentity(
                "changed",
                project,
                {},
                {},
                "different",
            ),
        )

        assert _start_docker_impl(project, compose_fingerprint="checked") is False
        captured = capsys.readouterr()
        assert "Compose inputs changed" in captured.err + captured.out


class TestApplyComposeModelHandoff:
    """Startup and step 13 pin and revalidate the census Compose model."""

    def test_start_docker_hands_over_the_census_digest_without_pinning(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.commands._runtime import _start_docker_impl

        identity = ComposeIdentity(
            "compose-declared", tmp_path, {}, {}, "census-digest"
        )
        captured: dict[str, str] = {}
        seen: list[dict[str, str]] = []

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        def _resolve(project, *, environment=None):
            seen.append(dict(environment or {}))
            return identity

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: {"PYTHONPATH": "/checkout/src"},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            _resolve,
        )
        monkeypatch.delenv("QS_RESOURCE_PREFIX", raising=False)
        monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
        compose_environment = {
            "QS_RESOURCE_PREFIX": "run-a",
            "QS_BACKEND_IMAGE": "image",
            "QS_BACKEND_IMAGE_DIGEST": "digest",
        }

        assert (
            _start_docker_impl(
                tmp_path,
                build=False,
                compose_fingerprint="census-digest",
                compose_environment=compose_environment,
            )
            is True
        )
        assert captured["_QS_COMPOSE_CONFIG_DIGEST"] == "census-digest"
        assert "COMPOSE_PROJECT_NAME" not in captured
        assert seen
        assert "COMPOSE_PROJECT_NAME" not in seen[0]
        assert "_QS_COMPOSE_CONFIG_DIGEST" not in seen[0]

    def test_migrations_refuse_changed_compose_inputs(
        self, tmp_path, monkeypatch, capsys
    ):
        from quickscale_cli.commands._runtime import _run_migrations_in_docker_impl

        project = _project(tmp_path)
        changed = ComposeIdentity("changed", project, {}, {}, "changed-digest")
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: changed,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command",
            lambda *args, **kwargs: pytest.fail(
                "a changed model must not launch the migration child"
            ),
        )

        assert (
            _run_migrations_in_docker_impl(
                project,
                compose_fingerprint="census-digest",
                compose_environment={},
            )
            is False
        )
        assert "Compose inputs changed after the volume check" in (
            capsys.readouterr().err
        )

    def test_migrations_carry_the_census_model_to_the_child(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.commands._runtime import _run_migrations_in_docker_impl

        project = _project(tmp_path)
        identity = ComposeIdentity(
            "compose-declared",
            project,
            {"backend": ComposeServiceIdentity("backend", "compose_declared_backend")},
            {},
            "census-digest",
        )
        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)

        assert (
            _run_migrations_in_docker_impl(
                project,
                compose_fingerprint="census-digest",
                compose_environment={"QS_RESOURCE_PREFIX": "run-a"},
            )
            is True
        )
        assert "COMPOSE_PROJECT_NAME" not in captured
        assert captured["_QS_COMPOSE_CONFIG_DIGEST"] == "census-digest"
        assert captured["QS_RESOURCE_PREFIX"] == "run-a"

    def test_migrations_preserve_an_explicit_compose_project_name(
        self, tmp_path, monkeypatch
    ):
        """An operator-selected project name reaches the migration child."""
        from quickscale_cli.commands._runtime import _run_migrations_in_docker_impl

        project = _project(tmp_path)
        identity = ComposeIdentity(
            "operator-project",
            project,
            {"backend": ComposeServiceIdentity("backend", "operator-project_backend")},
            {},
            "census-digest",
        )
        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setenv("COMPOSE_PROJECT_NAME", "operator-project")

        assert (
            _run_migrations_in_docker_impl(
                project,
                compose_fingerprint="census-digest",
                compose_environment={"QS_RESOURCE_PREFIX": "run-a"},
            )
            is True
        )
        assert captured["COMPOSE_PROJECT_NAME"] == "operator-project"
        assert captured["_QS_COMPOSE_CONFIG_DIGEST"] == "census-digest"

    def test_startup_step_returns_its_census_preflight(self, tmp_path, monkeypatch):
        from unittest.mock import Mock

        from quickscale_cli.commands import _steps
        from quickscale_cli.commands._runtime import StaleVolumePreflight

        preflight = StaleVolumePreflight(True, _identity(), "census-digest", {})
        evidence = _db_evidence()
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._resolve_startup_identity",
            lambda *args, **kwargs: preflight,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
            lambda identity, **kwargs: None,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
            lambda *args, **kwargs: dict(evidence),
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._start_docker",
            lambda *args, **kwargs: True,
        )
        ctx = Mock(output_path=tmp_path)
        ctx.qs_config = Mock()
        ctx.qs_config.docker = Mock(build=False)

        docker_started, carried = _steps._run_docker_startup_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="tree",
            should_auto_start_docker=True,
            verbose_docker=False,
            should_run=lambda order: True,
            checkpoint_step=lambda *args, **kwargs: None,
        )

        assert docker_started is True
        assert carried is not preflight
        assert carried.evidence == evidence

    def test_migration_step_forwards_the_census_preflight(self, tmp_path, monkeypatch):
        from unittest.mock import Mock

        from quickscale_cli.commands import _steps
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        calls: dict[str, object] = {}

        def _migrate(path, **kwargs):
            calls["path"] = path
            calls.update(kwargs)
            return True

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._run_migrations_in_docker",
            _migrate,
        )
        evidence = _db_evidence()
        identity = _identity()
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
            lambda *args, **kwargs: EvidenceCheck(
                True, identity=identity, environment={"QS_RESOURCE_PREFIX": "run-a"}
            ),
        )
        preflight = StaleVolumePreflight(
            True,
            identity,
            "census-digest",
            {"QS_RESOURCE_PREFIX": "run-a"},
            evidence,
        )
        ctx = Mock(output_path=tmp_path)

        _steps._run_migration_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="tree",
            should_auto_start_docker=True,
            docker_started=True,
            should_run_local_migrations=False,
            should_run=lambda order: True,
            checkpoint_step=lambda *args, **kwargs: None,
            compose_preflight=preflight,
        )

        assert calls == {
            "path": tmp_path,
            "compose_fingerprint": identity.config_digest,
            "compose_environment": {"QS_RESOURCE_PREFIX": "run-a"},
            "docker_evidence": evidence,
        }


class TestApplyChildEnvironment:
    """The apply handoff keeps the parent and nested CLI environments intact."""

    def test_preflight_does_not_export_identity_to_parent(self, tmp_path, monkeypatch):
        """The census identity stays in the returned child environment."""
        from quickscale_cli.commands._steps_docker import _resolve_startup_identity

        keys = (
            "COMPOSE_PROJECT_NAME",
            "QS_RESOURCE_PREFIX",
            "QS_BACKEND_IMAGE",
            "QS_BACKEND_IMAGE_DIGEST",
        )
        original = {key: os.environ.get(key) for key in keys}
        environment = {key: f"value-{key}" for key in keys}
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: dict(environment),
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: _identity(),
        )
        preflight = _resolve_startup_identity(Mock(output_path=tmp_path))
        assert preflight.environment is not None
        assert {key: preflight.environment[key] for key in keys} == environment
        assert {key: os.environ.get(key) for key in keys} == original

    def test_start_docker_preserves_nested_pythonpath(self, tmp_path, monkeypatch):
        """The census snapshot cannot overwrite the nested CLI import path."""
        from quickscale_cli.commands._runtime import _start_docker_impl

        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: {"PYTHONPATH": "/checkout/src"},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: _identity(),
        )
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "run-a")
        compose_environment = {
            "PYTHONPATH": "/original",
            "QS_RESOURCE_PREFIX": "run-a",
            "QS_BACKEND_IMAGE": "image",
            "QS_BACKEND_IMAGE_DIGEST": "digest",
        }

        assert (
            _start_docker_impl(
                tmp_path,
                build=False,
                compose_environment=compose_environment,
            )
            is True
        )
        assert captured["PYTHONPATH"] == "/checkout/src"
        assert captured["QS_RESOURCE_PREFIX"] == "run-a"
        assert "_QS_GENERATED_RESOURCE_PREFIX" not in captured
        assert captured["QS_BACKEND_IMAGE"] == "image"
        assert captured["QS_BACKEND_IMAGE_DIGEST"] == "digest"

    def test_start_docker_marks_a_generated_prefix_without_a_census(
        self, tmp_path, monkeypatch
    ):
        """An established project's startup keeps the generated-prefix marker."""
        from quickscale_cli.commands._runtime import _start_docker_impl

        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env", lambda: {}
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {"QS_RESOURCE_PREFIX": "generated-prefix"},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: _identity(),
        )
        monkeypatch.delenv("QS_RESOURCE_PREFIX", raising=False)
        monkeypatch.delenv("_QS_GENERATED_RESOURCE_PREFIX", raising=False)

        assert _start_docker_impl(tmp_path, build=False) is True
        assert captured["QS_RESOURCE_PREFIX"] == "generated-prefix"
        assert captured["_QS_GENERATED_RESOURCE_PREFIX"] == "1"

    def test_start_docker_marks_a_generated_prefix(self, tmp_path, monkeypatch):
        """A generated prefix stays for interpolation but is not an operator constraint."""
        from quickscale_cli.commands._runtime import _start_docker_impl

        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.delenv("QS_RESOURCE_PREFIX", raising=False)
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: {"PYTHONPATH": "/checkout/src"},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: _identity(),
        )
        compose_environment = {
            "PYTHONPATH": "/original",
            "QS_RESOURCE_PREFIX": "generated-prefix",
            "QS_BACKEND_IMAGE": "image",
            "QS_BACKEND_IMAGE_DIGEST": "digest",
        }

        assert (
            _start_docker_impl(
                tmp_path,
                build=False,
                compose_environment=compose_environment,
            )
            is True
        )
        assert captured["QS_RESOURCE_PREFIX"] == "generated-prefix"
        assert captured["_QS_GENERATED_RESOURCE_PREFIX"] == "1"
        assert captured["QS_BACKEND_IMAGE"] == "image"
        assert captured["QS_BACKEND_IMAGE_DIGEST"] == "digest"


class TestComposeDown:
    """Releasing containers that hold the leftover volumes."""

    def test_compose_down_pins_the_resolved_project(self, tmp_path, monkeypatch):
        """Teardown addresses the same project and model the caller inspected."""
        from quickscale_cli.utils import docker_utils

        calls: list[list[str]] = []
        inputs: list[object] = []
        environments: list[dict[str, str]] = []

        def _run(cmd, **kwargs):
            calls.append(cmd)
            inputs.append(kwargs.get("input"))
            environments.append(kwargs.get("env") or {})
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.get_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(docker_utils.subprocess, "run", _run)

        identity = _identity("renamed-checkout")
        environment = {
            "COMPOSE_PROJECT_NAME": "other",
            "COMPOSE_FILE": "other.yml",
            "COMPOSE_PROFILES": "debug",
            "COMPOSE_REMOVE_ORPHANS": "1",
            "COMPOSE_ENV_FILES": ".env",
        }
        assert (
            docker_utils.compose_down(
                tmp_path,
                identity=identity,
                environment=environment,
            )
            is True
        )
        assert calls == [
            [
                "docker",
                "compose",
                "--project-name",
                "renamed-checkout",
                "-f",
                "-",
                "down",
            ]
        ]
        assert inputs == [identity.config_json]
        assert environments[0]["COMPOSE_DISABLE_ENV_FILE"] == "1"
        for name in (
            "COMPOSE_PROJECT_NAME",
            "COMPOSE_FILE",
            "COMPOSE_PROFILES",
            "COMPOSE_REMOVE_ORPHANS",
            "COMPOSE_ENV_FILES",
        ):
            assert name not in environments[0]

    def test_compose_down_reports_failure(self, tmp_path, monkeypatch):
        from quickscale_cli.utils import docker_utils

        calls: list[list[str]] = []

        def _run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", "boom")

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.get_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(docker_utils.subprocess, "run", _run)
        assert docker_utils.compose_down(tmp_path, identity=_identity()) is False
        assert calls == [
            ["docker", "compose", "--project-name", "test87", "-f", "-", "down"]
        ]

    def test_compose_down_timeout_is_reported_as_failure(self, tmp_path, monkeypatch):
        from quickscale_cli.utils import docker_utils

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.get_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(
            docker_utils.subprocess,
            "run",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                subprocess.TimeoutExpired("docker", 120)
            ),
        )

        assert docker_utils.compose_down(tmp_path, identity=_identity()) is False

    def test_compose_down_without_plugin_is_not_fatal(self, tmp_path, monkeypatch):
        from quickscale_cli.utils import docker_utils

        def _missing():
            raise docker_utils.DockerComposePluginRequiredError("no plugin")

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes.get_docker_compose_command",
            _missing,
        )
        assert docker_utils.compose_down(tmp_path, identity=_identity()) is False

    def test_compose_down_refuses_a_missing_model(self, tmp_path, monkeypatch):
        """A model-load failure never falls back to the ambient files."""
        from quickscale_cli.utils import docker_utils

        def _fail(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("compose must not run without a model")

        monkeypatch.setattr(docker_utils.subprocess, "run", _fail)
        assert docker_utils.compose_down(tmp_path) is False
        assert (
            docker_utils.compose_down(
                tmp_path, identity=ComposeIdentity("test87", tmp_path, {})
            )
            is False
        )


def _db_evidence() -> dict[str, object]:
    """Return one current-format evidence record for the shared identity."""
    return {
        "version": 2,
        "captured_at": "2026-11-25T00:00:00+00:00",
        "compose": {"project": "test87", "digest": "digest"},
        "daemon": {"id": "daemon-id"},
        "volumes": [
            {
                "key": "postgres_data",
                "name": "test87_postgres_data",
                "created_at": "2026-11-25T00:00:00Z",
                "driver": "local",
            }
        ],
        "database": {
            "service": "db",
            "container": "test87_db",
            "backend_container": "test87_backend",
            "backend_container_id": "id-test87_backend",
            "database": "test87",
            "system_identifier": "7412345678901234567",
            "database_oid": "16384",
            "user": "postgres",
            "storage_volume": "test87_postgres_data",
            "storage_target": "/var/lib/postgresql",
            "data_directory": "/var/lib/postgresql/18/docker",
        },
        "environment": {},
    }


def _db_identity_with_service(service: str) -> ComposeIdentity:
    """Return the standard database identity with a renamed PostgreSQL service."""
    from dataclasses import replace

    identity = _db_identity()
    model = json.loads(identity.config_json)
    model["services"][service] = model["services"].pop("db")
    model["services"]["backend"]["environment"]["DATABASE_URL"] = (
        f"postgresql://postgres:postgres@{service}:5432/test87"
    )
    return replace(
        identity,
        config_json=json.dumps(model),
        services={
            service: identity.services["db"],
            "backend": identity.services["backend"],
        },
    )


def _db_identity(
    *,
    digest: str = "digest",
    volumes: dict[str, ComposeVolumeIdentity] | None = None,
    database_url: str = "postgresql://postgres:postgres@db:5432/test87",
    pgdata: str | None = None,
    volume_name: str = "test87_postgres_data",
    image: str = "postgres:18-alpine",
) -> ComposeIdentity:
    """Return a Compose identity that declares one PostgreSQL service."""
    if volumes is None:
        volumes = {
            "postgres_data": ComposeVolumeIdentity(volume_name),
        }
    database_service: dict[str, object] = {
        "image": image,
        "container_name": "test87_db",
        "volumes": [
            {
                "type": "volume",
                "source": "postgres_data",
                "target": "/var/lib/postgresql",
            }
        ],
    }
    if pgdata is not None:
        database_service["environment"] = {"PGDATA": pgdata}
    model = json.dumps(
        {
            "name": "test87",
            "services": {
                "db": database_service,
                "backend": {
                    "image": "app",
                    "container_name": "test87_backend",
                    "environment": {"DATABASE_URL": database_url},
                },
            },
            "volumes": {"postgres_data": {"name": volume_name}},
        }
    )
    return ComposeIdentity(
        "test87",
        Path("/project"),
        {
            "db": ComposeServiceIdentity("db", "test87_db"),
            "backend": ComposeServiceIdentity("backend", "test87_backend"),
        },
        volumes,
        digest,
        model,
    )


class _EvidenceDocker:
    """Minimal Docker double for evidence capture and verification."""

    def __init__(
        self,
        *,
        daemon_id: str = "daemon-id",
        volumes: dict[str, dict[str, str]] | None = None,
        containers: dict[str, list[str]] | None = None,
        container_states: dict[str, str] | None = None,
        database_probe: str = (
            "QSDATABASE=test87\nQSUSER=postgres\n"
            "QSSYSTEM=7412345678901234567\nQSDBOID=16384\n"
            "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
        ),
        psql_probe: str = (
            "test87\tpostgres\t7412345678901234567\t16384\t/var/lib/postgresql/18/docker\n"
        ),
        database_environment: list[str] | None = None,
        database_returncode: int = 0,
        volume_created_at: str = "2026-11-25T00:00:00Z",
        volume_mounts: list[dict[str, str]] | None = None,
        volume_options: dict[str, str] | None = None,
        container_working_dir: object | None = None,
        namespace_volumes: list[str] | None = None,
    ) -> None:
        self.daemon_id = daemon_id
        self.volumes = (
            volumes
            if volumes is not None
            else {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
        )
        self.containers = (
            containers
            if containers is not None
            else {"db": ["test87_db"], "backend": ["test87_backend"]}
        )
        self.container_states = container_states or {}
        self.database_probe = database_probe
        self.psql_probe = psql_probe
        self.database_environment = database_environment or [
            "POSTGRES_DB=test87",
            "POSTGRES_USER=postgres",
            "POSTGRES_PASSWORD=postgres",
            "PGDATA=/var/lib/postgresql/18/docker",
        ]
        self.database_returncode = database_returncode
        self.volume_created_at = volume_created_at
        self.volume_mounts = volume_mounts
        self.volume_options = volume_options
        self.container_working_dir = container_working_dir
        self.namespace_volumes = namespace_volumes
        self.fail_django_probe = False
        self.calls: list[list[str]] = []

    def run(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[:2] == ["docker", "info"]:
            return subprocess.CompletedProcess(
                cmd, 0 if self.daemon_id else 1, stdout=self.daemon_id, stderr=""
            )
        if cmd[:3] == ["docker", "volume", "ls"]:
            names = (
                self.namespace_volumes
                if self.namespace_volumes is not None
                else list(self.volumes)
            )
            return subprocess.CompletedProcess(
                cmd, 0, stdout="\n".join(names), stderr=""
            )
        if cmd[:3] == ["docker", "volume", "inspect"]:
            name = cmd[-1]
            labels = self.volumes.get(name)
            if labels is None:
                return subprocess.CompletedProcess(
                    cmd, 1, stdout="", stderr="no such volume"
                )
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps(
                    {
                        "Name": name,
                        "Labels": labels,
                        "CreatedAt": self.volume_created_at,
                        "Driver": "local",
                        "Options": self.volume_options,
                    }
                ),
                stderr="",
            )
        if cmd[:2] == ["docker", "ps"]:
            service_filter = next(
                (
                    service
                    for service in self.containers
                    if f"label=com.docker.compose.service={service}" in cmd
                ),
                None,
            )
            names = (
                self.containers.get(service_filter, [])
                if service_filter is not None
                else [
                    name
                    for service_names in self.containers.values()
                    for name in service_names
                ]
            )
            state = (
                self.container_states.get(service_filter, "running")
                if service_filter is not None
                else "running"
            )
            if any("{{.State}}" in arg for arg in cmd):
                stdout = "\n".join(f"{name}\t{state}" for name in names)
            else:
                stdout = "\n".join(names)
            return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
        if cmd[:2] == ["docker", "exec"]:
            if "psql" in cmd:
                return subprocess.CompletedProcess(
                    cmd,
                    self.database_returncode,
                    stdout=self.psql_probe,
                    stderr="",
                )
            return subprocess.CompletedProcess(
                cmd,
                1 if self.fail_django_probe else self.database_returncode,
                stdout="" if self.fail_django_probe else self.database_probe,
                stderr="",
            )
        if cmd[:3] == ["docker", "inspect", "--type"]:
            container = cmd[-1]
            if self.volume_mounts is not None:
                mounts = self.volume_mounts
            else:
                mounts = (
                    [
                        {
                            "Type": "volume",
                            "Name": "test87_postgres_data",
                            "Destination": "/var/lib/postgresql",
                        }
                    ]
                    if container == "test87_db"
                    else []
                )
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps(
                    [
                        {
                            "Name": f"/{container}",
                            "Id": f"id-{container}",
                            "Config": {
                                "Env": self.database_environment
                                if container == "test87_db"
                                else [],
                                "Labels": {
                                    "com.docker.compose.project": "test87",
                                    "com.docker.compose.service": (
                                        "db" if container == "test87_db" else "backend"
                                    ),
                                    **(
                                        {
                                            "com.docker.compose.project.working_dir": str(
                                                self.container_working_dir
                                            )
                                        }
                                        if self.container_working_dir is not None
                                        else {}
                                    ),
                                },
                            },
                            "Mounts": mounts,
                            "NetworkSettings": {
                                "Networks": {"default": {"IPAddress": "172.18.0.2"}}
                            },
                        }
                    ]
                ),
                stderr="",
            )
        raise AssertionError(cmd)


class TestDockerEvidenceCapture:
    """Evidence records identify the actual live target."""

    def test_captures_compose_daemon_volume_database_and_overlay(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        environment = {
            "QS_RESOURCE_PREFIX": "run-a",
            "QS_BACKEND_IMAGE": "image",
            "QS_BACKEND_IMAGE_DIGEST": "image-digest",
            "PORT": "8000",
        }

        evidence = _docker_evidence.build_evidence(
            _db_identity(),
            environment=environment,
            include_database=True,
        )

        assert evidence is not None
        assert evidence["version"] == 2
        assert evidence["compose"] == {"project": "test87", "digest": "digest"}
        assert evidence["daemon"] == {"id": "daemon-id"}
        assert evidence["volumes"] == [
            {
                "key": "postgres_data",
                "name": "test87_postgres_data",
                "created_at": "2026-11-25T00:00:00Z",
                "driver": "local",
            }
        ]
        assert evidence["database"] == {
            "service": "db",
            "container": "test87_db",
            "backend_container": "test87_backend",
            "backend_container_id": "id-test87_backend",
            "database": "test87",
            "system_identifier": "7412345678901234567",
            "database_oid": "16384",
            "user": "postgres",
            "storage_volume": "test87_postgres_data",
            "storage_target": "/var/lib/postgresql",
            "data_directory": "/var/lib/postgresql/18/docker",
        }
        assert evidence["environment"] == {
            "QS_RESOURCE_PREFIX": "run-a",
            "QS_BACKEND_IMAGE": "image",
            "QS_BACKEND_IMAGE_DIGEST": "image-digest",
        }

    def test_build_refuses_a_volume_without_this_projects_labels(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(
            volumes={
                "test87_postgres_data": {
                    "com.docker.compose.project": "other",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        assert (
            _docker_evidence.build_evidence(
                _db_identity(), environment={}, include_database=False
            )
            is None
        )

    def test_build_refuses_an_external_volume(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        identity = _db_identity(
            volumes={
                "postgres_data": ComposeVolumeIdentity("shared_database", external=True)
            }
        )

        assert (
            _docker_evidence.build_evidence(
                identity, environment={}, include_database=False
            )
            is None
        )

    def test_database_capture_refuses_an_unreachable_probe(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(database_returncode=1)
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

        assert _docker_evidence.capture_database(_db_identity()) is None


class TestDockerEvidenceVerification:
    """Persisted evidence must match every live target component."""

    def _verify(self, monkeypatch, *, evidence=None, docker=None, identity=None):
        from quickscale_cli.utils import _docker_evidence

        docker = docker or _EvidenceDocker()
        identity = identity or _db_identity()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(
            _docker_evidence, "resolve_compose_identity", lambda *a, **k: identity
        )
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)
        return _docker_evidence.verify_evidence(
            evidence if evidence is not None else _db_evidence(),
            Path("/project"),
            require_database=True,
        )

    def test_matching_target_is_accepted(self, monkeypatch):
        assert self._verify(monkeypatch).ok is True

    @pytest.mark.parametrize("daemon_id", ["daemon-id", "replacement"])
    def test_saved_startup_checks_live_ownership_under_namespace_lock(
        self, tmp_path, monkeypatch, daemon_id
    ):
        from contextlib import nullcontext
        import fcntl

        import click

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setenv("HOME", str(tmp_path))
        identity = _db_identity()
        docker = _EvidenceDocker(daemon_id=daemon_id)
        evidence = _db_evidence()

        def assert_locked():
            (lock_file,) = (tmp_path / ".cache/quickscale/locks").glob("*.lock")
            with lock_file.open("rb") as contender:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def run(cmd, **kwargs):
            assert_locked()
            return docker.run(cmd, **kwargs)

        def start(*args, **kwargs):
            assert_locked()
            assert kwargs["docker_evidence"] == evidence
            assert not kwargs["first_start"]
            return True

        launch = Mock(side_effect=start)
        checkpoint = Mock()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", run)
        monkeypatch.setattr(
            _docker_evidence, "resolve_compose_identity", lambda *a, **k: identity
        )
        monkeypatch.setattr(_steps_docker._runtime, "_start_docker", launch)
        matches = daemon_id == "daemon-id"
        with nullcontext() if matches else pytest.raises(click.Abort):
            _steps_docker._run_docker_startup_step(
                Mock(output_path=tmp_path),
                post_embed_state=None,
                checkpoint_tree_id="tree",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
                saved_evidence=evidence,
            )
        assert launch.call_count == checkpoint.call_count == int(matches)

    def test_changed_daemon_is_refused(self, monkeypatch):
        check = self._verify(
            monkeypatch, docker=_EvidenceDocker(daemon_id="different-daemon")
        )
        assert check.ok is False
        assert "daemon changed" in (check.reason or "")

    def test_changed_compose_digest_is_refused(self, monkeypatch):
        check = self._verify(
            monkeypatch, identity=_db_identity(digest="changed-digest")
        )
        assert check.ok is False
        assert "Compose target changed" in (check.reason or "")

    def test_changed_volume_label_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            volumes={
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "other",
                }
            }
        )
        check = self._verify(monkeypatch, docker=docker)
        assert check.ok is False
        assert "volume" in (check.reason or "")

    def test_missing_database_evidence_is_refused(self, monkeypatch):
        evidence = _db_evidence()
        evidence.pop("database")
        check = self._verify(monkeypatch, evidence=evidence)
        assert check.ok is False
        assert "no database evidence" in (check.reason or "")

    def test_changed_database_identity_is_refused(self, monkeypatch):
        evidence = _db_evidence()
        evidence["database"]["system_identifier"] = "9999999999999999999"  # type: ignore[index]
        check = self._verify(monkeypatch, evidence=evidence)
        assert check.ok is False
        assert "database target changed" in (check.reason or "")

    def test_legacy_evidence_never_authorizes_a_retry(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(
            _docker_evidence,
            "resolve_compose_identity",
            lambda *a, **k: pytest.fail("legacy evidence must not resolve the target"),
        )
        check = _docker_evidence.verify_evidence(
            {"fingerprint": "digest", "environment": {}},
            Path("/project"),
            require_database=False,
        )
        assert check.ok is False
        assert "no current Docker evidence" in (check.reason or "")


class TestFirstStartVolumeOwnership:
    """A first start must prove the effective volumes are absent."""

    def test_absent_volumes_pass(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        assert _docker_evidence.first_start_volume_conflict(_db_identity()) is None

    @pytest.mark.parametrize("storage", ["ordinary", "shadow-bind", "host-backed"])
    def test_storage_gate_before_apply_starts_docker(
        self, tmp_path, monkeypatch, capsys, storage
    ):
        from dataclasses import replace

        import click

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils import _docker_evidence

        identity = _db_identity()
        model = json.loads(identity.config_json)
        mounts = model["services"]["db"]["volumes"]
        mounts.append(
            {
                "type": "bind",
                "source": "./db/init.sql",
                "target": "/docker-entrypoint-initdb.d/init.sql",
            }
        )
        if storage == "shadow-bind":
            mounts.append(
                {
                    "type": "bind",
                    "source": "/prior-db",
                    "target": "/var/lib/postgresql/18/docker",
                }
            )
        elif storage == "host-backed":
            model["volumes"]["postgres_data"].update(
                driver="local",
                driver_opts={"type": "none", "o": "bind", "device": "/prior-db"},
            )
        identity = replace(identity, config_json=json.dumps(model))
        monkeypatch.setattr(
            _docker_evidence.subprocess,
            "run",
            _EvidenceDocker(volumes={}, containers={}).run,
        )
        monkeypatch.setattr(
            _steps_docker,
            "_resolve_startup_identity",
            lambda ctx: StaleVolumePreflight(
                True, identity, identity.config_digest, {}
            ),
        )
        start = Mock(return_value=True)
        checkpoint = Mock()
        monkeypatch.setattr(_steps_docker._runtime, "_start_docker", start)
        monkeypatch.setattr(
            _docker_evidence, "build_evidence", lambda *a, **k: _db_evidence()
        )
        from contextlib import nullcontext

        with nullcontext() if storage == "ordinary" else pytest.raises(click.Abort):
            _steps_docker._run_docker_startup_step(
                Mock(output_path=tmp_path, had_existing_state=False),
                post_embed_state=None,
                checkpoint_tree_id="tree",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )
        if storage == "ordinary":
            start.assert_called_once()
            assert (
                start.call_args.kwargs["compose_fingerprint"] == identity.config_digest
            )
            checkpoint.assert_called_once()
        else:
            start.assert_not_called()
            checkpoint.assert_not_called()
            reason = (
                "overlaps the named volume"
                if storage == "shadow-bind"
                else "not ordinary local storage"
            )
            assert reason in capsys.readouterr().out

    def test_namespace_volume_listing_failure_refuses(self, monkeypatch):
        """An unanswered namespace volume query is not vacancy."""
        from quickscale_cli.utils import _docker_containers

        monkeypatch.setattr(
            _docker_containers, "_run_docker", lambda *args, **kwargs: None
        )

        assert _docker_containers.namespace_volume_conflict(_db_identity()) == (
            "the Compose namespace volumes could not be inspected"
        )

    def test_disjoint_volume_makes_the_namespace_occupied(self, monkeypatch):
        """A Compose volume outside the declared model is not vacancy."""
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(
            volumes={},
            containers={},
            namespace_volumes=["test87_retired_data"],
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        conflict = _docker_evidence.first_start_volume_conflict(_db_identity())

        assert conflict is not None
        assert "already contains volumes" in conflict
        assert any(
            cmd[:3] == ["docker", "volume", "ls"]
            and "label=com.docker.compose.project=test87" in cmd
            for cmd in docker.calls
        )

    def test_runner_refuses_a_disjoint_namespace_volume_before_startup(
        self, tmp_path, monkeypatch, capsys
    ):
        """The job refuses a disjoint volume before any Compose startup."""
        import click

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils import _docker_evidence

        identity = _db_identity()
        docker = _EvidenceDocker(
            volumes={},
            containers={},
            namespace_volumes=["test87_retired_data"],
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(
            _steps_docker,
            "_resolve_startup_identity",
            lambda ctx: StaleVolumePreflight(
                True, identity, identity.config_digest, {}
            ),
        )
        start = Mock(return_value=True)
        checkpoint = Mock()
        monkeypatch.setattr(_steps_docker._runtime, "_start_docker", start)

        with pytest.raises(click.Abort):
            _steps_docker._run_docker_startup_step(
                Mock(output_path=tmp_path, had_existing_state=False),
                post_embed_state=None,
                checkpoint_tree_id="tree",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )

        start.assert_not_called()
        checkpoint.assert_not_called()
        assert "already contains volumes" in capsys.readouterr().out

    @pytest.mark.parametrize("returncode", [0, 1])
    def test_disjoint_volumes_do_not_make_the_namespace_free(
        self, monkeypatch, returncode
    ):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(volumes={})

        def run(cmd, **kwargs):
            if cmd[:2] == ["docker", "ps"]:
                assert "--all" in cmd
                assert "label=com.docker.compose.project=test87" in cmd
                return subprocess.CompletedProcess(
                    cmd, returncode, "old-container\n", ""
                )
            return docker.run(cmd, **kwargs)

        monkeypatch.setattr(_docker_evidence.subprocess, "run", run)
        expected = (
            "already contains containers"
            if returncode == 0
            else "could not be inspected"
        )
        assert expected in (
            _docker_evidence.first_start_volume_conflict(_db_identity()) or ""
        )

    def test_existing_volume_is_named_and_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        conflict = _docker_evidence.first_start_volume_conflict(_db_identity())
        assert conflict is not None
        assert "test87_postgres_data" in conflict
        assert "no evidence" in conflict

    def test_external_target_is_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(volumes={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        identity = _db_identity(
            volumes={
                "postgres_data": ComposeVolumeIdentity("shared_database", external=True)
            }
        )

        conflict = _docker_evidence.first_start_volume_conflict(identity)
        assert conflict is not None
        assert "external" in conflict

    def test_unreachable_daemon_is_unproven(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(daemon_id="")
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        conflict = _docker_evidence.first_start_volume_conflict(_db_identity())
        assert conflict is not None
        assert "daemon" in conflict


class TestEstablishedTargetOwnership:
    """An established project must prove the target it reuses is its own."""

    def _conflict(self, monkeypatch, *, docker=None, identity=None):
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        docker = docker or _EvidenceDocker()
        identity = identity or _db_identity()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)
        return _docker_ownership.established_target_conflict(identity)

    def test_owned_volumes_and_matching_database_pass(self, monkeypatch):
        assert self._conflict(monkeypatch) is None

    def test_absent_volumes_are_safe_to_create(self, monkeypatch):
        docker = _EvidenceDocker(volumes={}, containers={})

        assert self._conflict(monkeypatch, docker=docker) is None
        assert not any(cmd[:2] == ["docker", "exec"] for cmd in docker.calls)

    def test_present_volume_from_another_project_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            volumes={
                "test87_postgres_data": {
                    "com.docker.compose.project": "other",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
        )

        conflict = self._conflict(monkeypatch, docker=docker)
        assert "not created by this Compose project" in (conflict or "")

    def test_external_volume_is_refused(self, monkeypatch):
        identity = _db_identity(
            volumes={
                "postgres_data": ComposeVolumeIdentity("shared_database", external=True)
            }
        )

        assert "external" in (self._conflict(monkeypatch, identity=identity) or "")

    def test_indeterminate_volume_is_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        def _run(cmd, **kwargs):
            if cmd[:2] == ["docker", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "daemon-id", "")
            return subprocess.CompletedProcess(cmd, 1, "", "permission denied")

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _run)

        conflict = _docker_ownership.established_target_conflict(_db_identity())
        assert "could not be inspected" in (conflict or "")

    def test_running_database_change_is_refused_before_startup(self, monkeypatch):
        docker = _EvidenceDocker(
            psql_probe=(
                "other\tpostgres\t7412345678901234567\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            )
        )

        conflict = self._conflict(monkeypatch, docker=docker)
        assert "does not match" in (conflict or "")

    def test_changed_database_service_is_refused_before_startup(self, monkeypatch):
        """A renamed PostgreSQL service is not the recorded target."""
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        identity = _db_identity_with_service("db2")
        docker = _EvidenceDocker(containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

        conflict = _docker_ownership.established_target_conflict(
            identity,
            recorded_database=_db_evidence()["database"],
        )

        assert "service changed" in (conflict or "")

    def test_running_database_without_a_backend_still_proves_the_cluster(
        self, monkeypatch
    ):
        docker = _EvidenceDocker(containers={"db": ["test87_db"]})

        assert self._conflict(monkeypatch, docker=docker) is None

    def test_indeterminate_container_query_is_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        def _run(cmd, **kwargs):
            if cmd[:2] == ["docker", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "daemon-id", "")
            if cmd[:3] == ["docker", "volume", "inspect"]:
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps(
                        {
                            "Name": "test87_postgres_data",
                            "Labels": {
                                "com.docker.compose.project": "test87",
                                "com.docker.compose.volume": "postgres_data",
                            },
                            "CreatedAt": "2026-11-25T00:00:00Z",
                            "Driver": "local",
                        }
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(cmd, 1, "", "permission denied")

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _run)

        conflict = _docker_ownership.established_target_conflict(_db_identity())
        assert "container state cannot be inspected" in (conflict or "")

    def test_live_host_backed_volume_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            volume_options={"type": "none", "o": "bind", "device": "/prior-db"}
        )

        conflict = self._conflict(monkeypatch, docker=docker)
        assert "not ordinary local storage" in (conflict or "")

    def test_running_database_with_a_different_data_directory_is_refused(
        self, monkeypatch
    ):
        identity = _db_identity(pgdata="/var/lib/postgresql/pgdata")

        conflict = self._conflict(monkeypatch, identity=identity)
        assert "different PGDATA" in (conflict or "")

    def test_stopped_container_with_a_changed_pgdata_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            containers={"db": ["test87_db"]},
            container_states={"db": "exited"},
            database_environment=[
                "POSTGRES_DB=test87",
                "POSTGRES_USER=postgres",
                "PGDATA=/var/lib/postgresql/old",
            ],
        )

        conflict = self._conflict(monkeypatch, docker=docker)
        assert "different PGDATA" in (conflict or "")

    def test_stopped_stack_proves_structure_without_a_probe(self, monkeypatch):
        docker = _EvidenceDocker(containers={})

        assert self._conflict(monkeypatch, docker=docker) is None

    def test_equivalent_declared_pgdata_with_a_running_container_passes(
        self, monkeypatch
    ):
        """A trailing slash in the declaration names the same data directory."""
        identity = _db_identity(pgdata="/var/lib/postgresql/18/docker/")

        assert self._conflict(monkeypatch, identity=identity) is None

    def test_pgdata_outside_the_named_volume_is_refused(self, monkeypatch):
        identity = _db_identity(pgdata="/tmp/pgdata")

        conflict = self._conflict(monkeypatch, identity=identity)
        assert "outside the named volume" in (conflict or "")

    def test_pgdata_inside_the_named_volume_passes(self, monkeypatch):
        identity = _db_identity(pgdata="/var/lib/postgresql/pgdata")
        docker = _EvidenceDocker(containers={})

        assert self._conflict(monkeypatch, identity=identity, docker=docker) is None

    def test_pgdata_relative_path_is_refused(self, monkeypatch):
        identity = _db_identity(pgdata="pgdata")

        conflict = self._conflict(monkeypatch, identity=identity)
        assert "not an absolute path" in (conflict or "")

    @pytest.mark.parametrize("state", ["paused", "restarting", "weird"])
    def test_unsupported_container_states_are_indeterminate(self, monkeypatch, state):
        docker = _EvidenceDocker(container_states={"db": state})

        conflict = self._conflict(monkeypatch, docker=docker)
        assert "container state cannot be inspected" in (conflict or "")

    def test_command_data_directory_override_is_refused(self, monkeypatch):
        from dataclasses import replace

        identity = _db_identity()
        model = json.loads(identity.config_json)
        model["services"]["db"]["command"] = [
            "postgres",
            "-D",
            "/var/lib/postgresql/18/other",
        ]
        identity = replace(identity, config_json=json.dumps(model))

        conflict = self._conflict(monkeypatch, identity=identity)
        assert "command overrides the data directory" in (conflict or "")

    def test_command_data_directory_equals_form_is_refused(self, monkeypatch):
        from dataclasses import replace

        identity = _db_identity()
        model = json.loads(identity.config_json)
        model["services"]["db"]["command"] = [
            "postgres",
            "--data-directory=/var/lib/postgresql/18/other",
        ]
        identity = replace(identity, config_json=json.dumps(model))

        conflict = self._conflict(monkeypatch, identity=identity)
        assert "command overrides the data directory" in (conflict or "")

    def test_stock_data_directory_follows_the_supported_image(self):
        from quickscale_cli.utils._docker_storage import stock_data_directory

        assert stock_data_directory("postgres:18.6-alpine") == (
            "/var/lib/postgresql/18/docker"
        )
        assert stock_data_directory("postgres:17-alpine") == "/var/lib/postgresql/data"
        assert stock_data_directory("myrepo/postgres:18") is None
        assert stock_data_directory("postgres:latest") is None


class TestRecordedDatabaseEvidence:
    """A recorded database target is compared before startup and replacement."""

    def _recorded(self, monkeypatch, docker, identity, evidence):
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)
        return _docker_ownership.recorded_database_conflict(evidence, identity)

    def test_matching_running_database_passes(self, monkeypatch):
        assert (
            self._recorded(
                monkeypatch, _EvidenceDocker(), _db_identity(), _db_evidence()
            )
            is None
        )

    def test_changed_running_database_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            )
        )

        reason = self._recorded(monkeypatch, docker, _db_identity(), _db_evidence())
        assert "database target changed" in (reason or "")

    def test_stopped_container_compares_its_stored_identity(self, monkeypatch):
        docker = _EvidenceDocker(
            containers={"db": ["test87_db"]},
            container_states={"db": "exited"},
        )

        assert (
            self._recorded(monkeypatch, docker, _db_identity(), _db_evidence()) is None
        )

    def test_stopped_container_with_a_changed_database_is_refused(self, monkeypatch):
        docker = _EvidenceDocker(
            containers={"db": ["test87_db"]},
            container_states={"db": "exited"},
            database_environment=[
                "POSTGRES_DB=other",
                "POSTGRES_USER=postgres",
                "PGDATA=/var/lib/postgresql/18/docker",
            ],
        )

        reason = self._recorded(monkeypatch, docker, _db_identity(), _db_evidence())
        assert "database target changed" in (reason or "")

    def test_indeterminate_container_query_is_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        def _run(cmd, **kwargs):
            if cmd[:2] == ["docker", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "daemon-id", "")
            return subprocess.CompletedProcess(cmd, 1, "", "permission denied")

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _run)

        reason = _docker_ownership.recorded_database_conflict(
            _db_evidence(), _db_identity()
        )
        assert "container state cannot be inspected" in (reason or "")

    def test_stopped_stack_defers_to_the_post_start_capture(self, monkeypatch):
        docker = _EvidenceDocker(containers={})

        assert (
            self._recorded(monkeypatch, docker, _db_identity(), _db_evidence()) is None
        )

    def test_missing_recorded_database_is_refused(self, monkeypatch):
        evidence = _db_evidence()
        evidence.pop("database")

        reason = self._recorded(
            monkeypatch, _EvidenceDocker(), _db_identity(), evidence
        )
        assert "no database target is recorded" in (reason or "")

    def test_replacement_ignores_per_restart_containers(self):
        from quickscale_cli.utils._docker_ownership import database_evidence_conflict

        recorded = _db_evidence()
        live = _db_evidence()
        live["database"]["backend_container_id"] = "replacement-backend-id"  # type: ignore[index]

        assert database_evidence_conflict(recorded, live) is None

    def test_replacement_accepts_an_equivalent_data_directory(self):
        """Replacing evidence accepts an equivalent spelling of PGDATA."""
        from quickscale_cli.utils._docker_ownership import database_evidence_conflict

        recorded = _db_evidence()
        live = _db_evidence()
        live["database"]["data_directory"] = (  # type: ignore[index]
            "/var/lib/postgresql/18/docker/"
        )

        assert database_evidence_conflict(recorded, live) is None

    def test_replacement_refuses_a_changed_database_identity(self):
        from quickscale_cli.utils._docker_ownership import database_evidence_conflict

        recorded = _db_evidence()
        live = _db_evidence()
        live["database"]["system_identifier"] = "9999999999999999999"  # type: ignore[index]

        assert "database target changed" in (
            database_evidence_conflict(recorded, live) or ""
        )

    def test_replacement_refuses_missing_captures(self):
        from quickscale_cli.utils._docker_ownership import database_evidence_conflict

        recorded = _db_evidence()
        recorded.pop("database")
        assert "no database target is recorded" in (
            database_evidence_conflict(recorded, _db_evidence()) or ""
        )
        assert "was not captured" in (
            database_evidence_conflict(_db_evidence(), {"version": 2}) or ""
        )


class TestDockerEvidenceChildHandoff:
    """The bounded evidence and skip flag cross the child-process boundary."""

    def test_evidence_serializes_and_reads_back(self):
        from quickscale_cli.utils import _docker_evidence

        text = _docker_evidence.serialize_evidence(_db_evidence())
        parsed = _docker_evidence.evidence_from_environment(
            {_docker_evidence.DOCKER_EVIDENCE_ENV_VAR: text}
        )

        assert parsed == _db_evidence()

    def test_malformed_evidence_is_a_refusal(self):
        from quickscale_cli.utils import _docker_evidence

        with pytest.raises(ValueError, match="not valid JSON"):
            _docker_evidence.evidence_from_environment(
                {_docker_evidence.DOCKER_EVIDENCE_ENV_VAR: "{"}
            )

    def test_skip_and_first_start_flags(self):
        from quickscale_cli.utils import _docker_evidence

        assert _docker_evidence.startup_migrations_skipped(
            {_docker_evidence.SKIP_STARTUP_MIGRATIONS_ENV_VAR: "1"}
        )
        assert not _docker_evidence.startup_migrations_skipped({})
        assert _docker_evidence.first_start_requested(
            {_docker_evidence.FIRST_START_ENV_VAR: "1"}
        )
        assert not _docker_evidence.first_start_requested({})


class TestUpApplyStartupSplit:
    """Apply's startup child starts services without owning schema work."""

    def _identity(self) -> ComposeIdentity:
        return ComposeIdentity(
            "app",
            Path("/project"),
            {"backend": ComposeServiceIdentity("backend", "app_backend")},
            {},
            "census-digest",
            '{"name": "app"}',
        )

    def _run(self, monkeypatch, *, skip: bool):
        from quickscale_cli.commands import development_commands

        identity = self._identity()
        migrate = Mock()
        superuser = Mock()
        monkeypatch.setattr(
            development_commands,
            "_require_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(
            development_commands,
            "_run_docker_compose_up",
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            development_commands, "resolve_compose_identity", lambda *a, **k: identity
        )
        monkeypatch.setattr(development_commands, "_run_migrations_after_up", migrate)
        monkeypatch.setattr(
            development_commands, "_handle_superuser_after_up", superuser
        )
        if skip:
            monkeypatch.setenv("_QS_SKIP_STARTUP_MIGRATIONS", "1")
        else:
            monkeypatch.delenv("_QS_SKIP_STARTUP_MIGRATIONS", raising=False)

        development_commands._run_up_services(None, False, False, {}, identity)
        return migrate, superuser

    def test_startup_child_skips_migrations_and_superuser(self, monkeypatch):
        migrate, superuser = self._run(monkeypatch, skip=True)
        migrate.assert_not_called()
        superuser.assert_not_called()

    def test_standalone_up_keeps_migrations_and_superuser(self, monkeypatch):
        migrate, superuser = self._run(monkeypatch, skip=False)
        migrate.assert_called_once()
        superuser.assert_called_once()

    def test_up_refuses_changed_compose_inputs_before_dispatch(self, monkeypatch):
        """The child re-checks the census digest before Compose runs."""
        import pytest

        from quickscale_cli.commands import development_commands

        identity = _db_identity()
        changed = _db_identity(digest="changed-digest")
        compose = Mock()
        monkeypatch.setattr(
            development_commands,
            "_require_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(
            development_commands,
            "resolve_compose_identity",
            lambda *a, **k: changed,
        )
        monkeypatch.setattr(development_commands, "_run_docker_compose_up", compose)

        with pytest.raises(SystemExit) as caught:
            development_commands._run_up_services(None, False, False, {}, identity)

        assert caught.value.code == 1
        compose.assert_not_called()

    def _post_start_environment(self, monkeypatch, tmp_path, *, docker):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("_QS_SKIP_STARTUP_MIGRATIONS", raising=False)
        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        return development_commands

    def _run_services(
        self, development_commands, identity, docker, *, before=None, migrate=None
    ):
        from unittest.mock import Mock, patch

        if before is not None:
            before()
        migrate = migrate or Mock()
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(development_commands, "_run_docker_compose_up"),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(development_commands, "_run_migrations_after_up", migrate),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            development_commands._run_up_services(None, False, False, {}, identity)
        return migrate

    def test_standalone_up_refuses_a_changed_post_start_oid(
        self, tmp_path, monkeypatch
    ):
        import pytest

        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        identity = _db_identity()
        docker = _EvidenceDocker(
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            )
        )
        development_commands = self._post_start_environment(
            monkeypatch, tmp_path, docker=docker
        )
        claim_namespace_owner("test87", tmp_path, database=_db_evidence()["database"])

        with pytest.raises(SystemExit) as caught:
            self._run_services(development_commands, identity, docker)

        assert caught.value.code == 1

    def test_standalone_up_accepts_a_matching_post_start_oid(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        identity = _db_identity()
        docker = _EvidenceDocker()
        development_commands = self._post_start_environment(
            monkeypatch, tmp_path, docker=docker
        )
        claim_namespace_owner("test87", tmp_path, database=_db_evidence()["database"])

        migrate = self._run_services(development_commands, identity, docker)

        migrate.assert_called_once()

    def test_standalone_up_refuses_an_unrecorded_vacant_start(
        self, tmp_path, monkeypatch
    ):
        import pytest
        from unittest.mock import Mock

        identity = _db_identity()
        docker = _EvidenceDocker(volumes={}, containers={}, psql_probe="malformed\n")
        development_commands = self._post_start_environment(
            monkeypatch, tmp_path, docker=docker
        )

        def create_stack(*args, **kwargs):
            docker.volumes = {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }

        migrate = Mock()
        with pytest.raises(SystemExit):
            self._run_services(
                development_commands,
                identity,
                docker,
                before=create_stack,
                migrate=migrate,
            )

        migrate.assert_not_called()

    def test_standalone_up_records_a_vacant_start_target(self, tmp_path, monkeypatch):
        from quickscale_cli.utils._compose_start_lock import namespace_owner_database

        identity = _db_identity()
        docker = _EvidenceDocker(volumes={}, containers={})
        development_commands = self._post_start_environment(
            monkeypatch, tmp_path, docker=docker
        )

        def create_stack(*args, **kwargs):
            docker.volumes = {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }

        migrate = self._run_services(
            development_commands, identity, docker, before=create_stack
        )

        migrate.assert_called_once()
        assert namespace_owner_database("test87") is not None

    def _patch_up(self, monkeypatch, *, identity):
        from quickscale_cli.commands import development_commands

        monkeypatch.setattr(
            development_commands, "_validate_theme_preflight_for_up", lambda: None
        )
        monkeypatch.setattr(
            development_commands, "_validate_project_and_docker", lambda: True
        )
        monkeypatch.setattr(
            development_commands, "get_project_config", lambda strict=True: None
        )
        monkeypatch.setattr(
            development_commands, "_backend_compose_environment", lambda: {}
        )
        monkeypatch.setattr(
            development_commands, "compose_project_present", lambda *a, **k: True
        )
        monkeypatch.setattr(
            development_commands, "resolve_compose_identity", lambda *a, **k: identity
        )
        monkeypatch.setattr(
            development_commands,
            "require_expected_compose_config_digest",
            lambda *a, **k: None,
        )
        monkeypatch.setattr(development_commands, "_run_up_services", Mock())

    def test_up_refuses_legacy_evidence_before_compose(self, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands

        identity = self._identity()
        self._patch_up(monkeypatch, identity=identity)
        monkeypatch.setenv(
            "_QS_DOCKER_EVIDENCE",
            '{"fingerprint": "digest", "environment": {}}',
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "no current Docker evidence" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_refuses_changed_live_evidence_before_compose(self, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity()
        self._patch_up(monkeypatch, identity=identity)
        monkeypatch.setenv(
            "_QS_DOCKER_EVIDENCE",
            _docker_evidence.serialize_evidence(_db_evidence()),
        )
        monkeypatch.setattr(
            _docker_evidence,
            "verify_evidence",
            lambda *a, **k: _docker_evidence.EvidenceCheck(
                False, "the Docker daemon changed"
            ),
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Docker daemon changed" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_starts_with_verified_evidence(self, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity()
        self._patch_up(monkeypatch, identity=identity)
        monkeypatch.setenv(
            "_QS_DOCKER_EVIDENCE",
            _docker_evidence.serialize_evidence(_db_evidence()),
        )
        monkeypatch.setattr(
            _docker_evidence,
            "verify_evidence",
            lambda *a, **k: _docker_evidence.EvidenceCheck(
                True, identity=identity, environment={}
            ),
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0
        development_commands._run_up_services.assert_called_once()


class TestUpEstablishedOwnership:
    """The up child re-proves established ownership before Compose."""

    def _identity(self) -> ComposeIdentity:
        return ComposeIdentity(
            "app",
            Path("/project"),
            {"backend": ComposeServiceIdentity("backend", "app_backend")},
            {},
            "census-digest",
            '{"name": "app"}',
        )

    def _patch_up(
        self, monkeypatch, *, identity=None, patch_witness=True, patch_services=True
    ):
        from quickscale_cli.commands import development_commands

        monkeypatch.setattr(
            development_commands, "_validate_theme_preflight_for_up", lambda: None
        )
        monkeypatch.setattr(
            development_commands, "_validate_project_and_docker", lambda: True
        )
        monkeypatch.setattr(
            development_commands, "get_project_config", lambda strict=True: None
        )
        monkeypatch.setattr(
            development_commands, "_backend_compose_environment", lambda: {}
        )
        monkeypatch.setattr(
            development_commands, "compose_project_present", lambda *a, **k: True
        )
        monkeypatch.setattr(
            development_commands,
            "resolve_compose_identity",
            lambda *a, **k: identity or self._identity(),
        )
        monkeypatch.setattr(
            development_commands,
            "require_expected_compose_config_digest",
            lambda *a, **k: None,
        )
        if patch_witness:
            monkeypatch.setattr(
                development_commands._docker_ownership,
                "namespace_witness",
                lambda identity, path: (None, None),
            )
        if patch_services:
            monkeypatch.setattr(development_commands, "_run_up_services", Mock())

    def _project_with_state(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        (project / ".quickscale").mkdir(parents=True)
        (project / ".quickscale" / "state.yml").write_text("version: '1'\n")
        monkeypatch.chdir(project)

    def test_up_refuses_unproven_established_target(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch)
        monkeypatch.setattr(
            development_commands._docker_ownership,
            "established_target_conflict",
            lambda identity, **kwargs: (
                "volume 'app_postgres_data' was not created by this Compose project"
            ),
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "not created by this Compose project" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_starts_after_established_ownership_proof(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch)
        proof = Mock(return_value=None)
        monkeypatch.setattr(
            development_commands._docker_ownership,
            "established_target_conflict",
            proof,
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0
        proof.assert_called_once()
        development_commands._run_up_services.assert_called_once()

    def test_up_without_applied_state_skips_established_proof(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands

        project = tmp_path / "fresh"
        project.mkdir()
        monkeypatch.chdir(project)
        self._patch_up(monkeypatch)
        proof = Mock(return_value=None)
        monkeypatch.setattr(
            development_commands._docker_ownership,
            "established_target_conflict",
            proof,
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0
        proof.assert_not_called()
        development_commands._run_up_services.assert_called_once()

    def test_up_refuses_an_unclaimed_foreign_witness(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        docker = _EvidenceDocker(container_working_dir=tmp_path / "other")
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "held by the checkout" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_claims_a_matching_witness_and_records_the_target(
        self, tmp_path, monkeypatch
    ):
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import namespace_owner_database

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(
            monkeypatch,
            identity=_db_identity(),
            patch_witness=False,
            patch_services=False,
        )
        docker = _EvidenceDocker(container_working_dir=Path.cwd())
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(development_commands, "_run_docker_compose_up", Mock()),
            patch.object(development_commands, "_run_migrations_after_up", Mock()),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        assert namespace_owner_database("test87") is not None

    def test_up_refuses_a_changed_declared_connection(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity(
            database_url="postgresql://postgres:postgres@db:5432/other"
        )
        self._patch_up(monkeypatch, identity=identity, patch_witness=False)
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        docker = _EvidenceDocker(containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "database connection changed" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_refuses_a_changed_recorded_pgdata(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "project"
        (project / ".quickscale").mkdir(parents=True)
        (project / ".quickscale" / "state.yml").write_text("version: '1'\n")
        monkeypatch.chdir(project)
        identity = _db_identity(pgdata="/var/lib/postgresql/18/other")
        self._patch_up(monkeypatch, identity=identity)
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "data directory no longer matches" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_refuses_a_recorded_target_on_another_daemon(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(daemon_id="other-daemon")
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Docker daemon changed" in result.output
        development_commands._run_up_services.assert_not_called()
        assert _owner_path("test87").read_bytes() == before

    def test_up_keeps_an_absent_owner_when_the_runner_rejects_the_model(
        self, tmp_path, monkeypatch
    ):
        """The runner's own model refusal precedes the checkout claim."""
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import namespace_owner_recorded

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity()
        self._patch_up(
            monkeypatch,
            identity=identity,
            patch_witness=False,
            patch_services=False,
        )
        resolved = {"count": 0}

        def resolve(*args, **kwargs):
            resolved["count"] += 1
            if resolved["count"] == 1:
                return identity
            return _db_identity(digest="changed-digest")

        monkeypatch.setattr(development_commands, "resolve_compose_identity", resolve)
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        compose = Mock()
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(development_commands, "_run_docker_compose_up", compose),
        ):
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Compose inputs changed" in result.output
        compose.assert_not_called()
        assert namespace_owner_recorded("test87") is False

    def test_up_refuses_a_recreated_volume_without_a_stamp(self, tmp_path, monkeypatch):
        """An inconclusive creation stamp never proves a same-name replacement."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity())
        recorded = dict(_db_evidence()["database"])
        recorded["volume_created_at"] = "2026-11-25T00:00:00Z"
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=recorded,
            daemon="daemon-id",
        )
        docker = _EvidenceDocker(
            container_working_dir=Path.cwd(),
            volume_created_at="",
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "database target changed" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_refuses_a_port_conflict_without_claiming_the_namespace(
        self, tmp_path, monkeypatch
    ):
        """A pre-dispatch refusal leaves an absent owner record absent."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import namespace_owner_recorded

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(
            development_commands, "backend_host_port", lambda *a, **k: 8000
        )
        monkeypatch.setattr(
            development_commands, "is_port_available", lambda port: False
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Port 8000" in result.output
        development_commands._run_up_services.assert_not_called()
        assert namespace_owner_recorded("test87") is False

    def test_up_keeps_the_owner_record_on_a_port_refusal(self, tmp_path, monkeypatch):
        """A refusal after admission still leaves the reset record untouched."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(
            development_commands, "backend_host_port", lambda *a, **k: 8000
        )
        monkeypatch.setattr(
            development_commands, "is_port_available", lambda port: False
        )

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Port 8000" in result.output
        development_commands._run_up_services.assert_not_called()
        assert _owner_path("test87").read_bytes() == before

    def test_record_started_target_refuses_an_unproven_daemon(
        self, tmp_path, monkeypatch
    ):
        """A daemon query failure cannot erase the recorded binding."""
        import pytest

        from quickscale_cli.commands import _development_identity
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        monkeypatch.chdir(tmp_path)
        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_development_identity, "daemon_identity", lambda: None)

        with pytest.raises(SystemExit) as caught:
            _development_identity.record_started_up_target(_db_identity())

        assert caught.value.code == 1
        assert _owner_path("test87").read_bytes() == before

    def test_up_accepts_the_recorded_daemon(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        development_commands._run_up_services.assert_called_once()

    def test_up_refuses_a_changed_database_oid(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "project"
        (project / ".quickscale").mkdir(parents=True)
        (project / ".quickscale" / "state.yml").write_text("version: '1'\n")
        monkeypatch.chdir(project)
        identity = _db_identity()
        self._patch_up(monkeypatch, identity=identity)
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        docker = _EvidenceDocker(
            psql_probe=(
                "test87\tpostgres\t7412345678901234567\t99999\t"
                "/var/lib/postgresql/18/docker\n"
            )
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "database target changed" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_respects_an_existing_owner_without_applied_state(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        project = tmp_path / "fresh"
        project.mkdir()
        monkeypatch.chdir(project)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        other = tmp_path / "other"
        other.mkdir()
        claim_namespace_owner("test87", other, database=_db_evidence()["database"])
        before = _owner_path("test87").read_bytes()

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "claimed by the checkout" in result.output
        development_commands._run_up_services.assert_not_called()
        assert _owner_path("test87").read_bytes() == before

    def test_claim_refuses_another_checkout(self, tmp_path):
        import pytest

        from quickscale_cli.utils._compose_start_lock import (
            NamespaceOwnerConflict,
            claim_namespace_owner,
        )

        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        claim_namespace_owner("test87", first)

        with pytest.raises(NamespaceOwnerConflict):
            claim_namespace_owner("test87", second)

    def test_up_admits_a_both_absent_reset(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity(volume_name="test87_other_data")
        self._patch_up(monkeypatch, identity=identity, patch_witness=False)
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0
        development_commands._run_up_services.assert_called_once()

    def test_up_keeps_the_owner_record_when_a_reset_witness_refuses(
        self, tmp_path, monkeypatch, capsys
    ):
        """A refused reset witness leaves the recorded bytes untouched."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(
            volumes={},
            namespace_volumes=["test87_other_data"],
            containers={},
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "occupied volumes but no container" in result.output
        development_commands._run_up_services.assert_not_called()
        assert _owner_path("test87").read_bytes() == before

    def test_up_accepts_an_equivalent_recorded_pgdata(self, tmp_path, monkeypatch):
        """A trailing slash in the declaration names the recorded directory."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity(pgdata="/var/lib/postgresql/18/docker/")
        self._patch_up(monkeypatch, identity=identity)
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        docker = _EvidenceDocker(containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        development_commands._run_up_services.assert_called_once()

    def test_up_accepts_an_equivalent_live_data_directory(self, tmp_path, monkeypatch):
        """A live probe spelling with a trailing slash matches the record."""
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity())
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        docker = _EvidenceDocker(
            psql_probe=(
                "test87\tpostgres\t7412345678901234567\t16384\t"
                "/var/lib/postgresql/18/docker/\n"
            )
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        development_commands._run_up_services.assert_called_once()

    def test_up_refuses_an_unproved_image_before_start(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import namespace_owner_recorded

        project = tmp_path / "fresh"
        project.mkdir()
        monkeypatch.chdir(project)
        self._patch_up(
            monkeypatch,
            identity=_db_identity(image="postgres:latest"),
            patch_witness=False,
        )
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "data directory cannot be proved" in result.output
        assert "PGDATA" in result.output
        development_commands._run_up_services.assert_not_called()
        assert namespace_owner_recorded("test87") is False

    def test_up_resets_a_recorded_target_after_the_volume_was_removed(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner
        from unittest.mock import Mock, patch

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
            namespace_owner_database,
        )

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity()
        self._patch_up(
            monkeypatch,
            identity=identity,
            patch_witness=False,
            patch_services=False,
        )
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        original_owner = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(
            volumes={},
            containers={},
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        observed = {}

        def create_stack(*args, **kwargs):
            observed["before_start"] = namespace_owner_database("test87")
            observed["before_start_bytes"] = _owner_path("test87").read_bytes()
            docker.volumes = {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }

        def record_owner(identity=None) -> None:
            observed["before_migrate"] = namespace_owner_database("test87")

        migrate = Mock(side_effect=record_owner)
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_run_docker_compose_up", side_effect=create_stack
            ),
            patch.object(development_commands, "_run_migrations_after_up", migrate),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        migrate.assert_called_once()
        recorded = namespace_owner_database("test87")
        assert recorded is not None
        assert recorded["system_identifier"] == "9999999999999999999"
        assert observed["before_start"] == _db_evidence()["database"]
        assert observed["before_start_bytes"] == original_owner
        assert observed["before_migrate"] is not None
        assert observed["before_migrate"]["system_identifier"] == (
            "9999999999999999999"
        )

    def test_up_refuses_when_the_namespace_is_held(self, tmp_path, monkeypatch):
        import fcntl

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import (
            _namespace_path,
            _owner_path,
            claim_namespace_owner,
        )

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch, identity=_db_identity(), patch_witness=False)
        claim_namespace_owner("test87", Path.cwd(), database=_db_evidence()["database"])
        before = _owner_path("test87").read_bytes()
        compose = Mock()
        monkeypatch.setattr(
            development_commands,
            "_require_docker_compose_command",
            lambda: ["docker", "compose"],
        )
        monkeypatch.setattr(development_commands, "_run_docker_compose_up", compose)

        with _namespace_path("test87").open("a+") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "Another apply holds" in result.output
        development_commands._run_up_services.assert_not_called()
        compose.assert_not_called()
        assert _owner_path("test87").read_bytes() == before

    def test_up_records_and_restarts_a_vacant_start(self, tmp_path, monkeypatch):
        from click.testing import CliRunner
        from unittest.mock import Mock, patch

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import namespace_owner_database

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity()
        self._patch_up(
            monkeypatch,
            identity=identity,
            patch_witness=False,
            patch_services=False,
        )
        docker = _EvidenceDocker(volumes={}, containers={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        def create_stack(*args, **kwargs):
            docker.volumes = {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }

        migrate = Mock()
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_run_docker_compose_up", side_effect=create_stack
            ),
            patch.object(development_commands, "_run_migrations_after_up", migrate),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            first = CliRunner().invoke(development_commands.up, [])
            assert first.exit_code == 0, first.output
            assert namespace_owner_database("test87") is not None
            docker.containers = {}
            second = CliRunner().invoke(development_commands.up, [])

        assert second.exit_code == 0, second.output
        assert migrate.call_count == 2

    def test_up_completes_an_interrupted_distinct_volume_reset(
        self, tmp_path, monkeypatch
    ):
        """A retry can finish a reset whose replacement volume already exists."""
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity(volume_name="test87_other_data")
        self._patch_up(
            monkeypatch,
            identity=identity,
            patch_witness=False,
            patch_services=False,
        )
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        docker = _EvidenceDocker(
            volumes={
                "test87_other_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
            containers={"db": ["test87_db"], "backend": ["test87_backend"]},
            container_working_dir=Path.cwd(),
            volume_mounts=[
                {
                    "Type": "volume",
                    "Name": "test87_other_data",
                    "Destination": "/var/lib/postgresql",
                }
            ],
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
            volume_created_at="2026-11-27T00:00:00Z",
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        migrate = Mock()
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(development_commands, "_run_docker_compose_up", Mock()),
            patch.object(development_commands, "_run_migrations_after_up", migrate),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        migrate.assert_called_once()
        recorded = namespace_owner_database("test87")
        assert recorded is not None
        assert recorded["storage_volume"] == "test87_other_data"
        assert recorded["system_identifier"] == "9999999999999999999"

    def test_up_completes_an_interrupted_recreated_volume_reset(
        self, tmp_path, monkeypatch
    ):
        """A recreated same-name volume is admitted from its creation stamp."""
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        self._project_with_state(tmp_path, monkeypatch)
        identity = _db_identity()
        self._patch_up(
            monkeypatch,
            identity=identity,
            patch_witness=False,
            patch_services=False,
        )
        recorded_database = dict(_db_evidence()["database"])
        recorded_database["volume_created_at"] = "2026-11-25T00:00:00Z"
        claim_namespace_owner(
            "test87",
            Path.cwd(),
            database=recorded_database,
            daemon="daemon-id",
        )
        docker = _EvidenceDocker(
            container_working_dir=Path.cwd(),
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
            volume_created_at="2026-11-27T00:00:00Z",
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        migrate = Mock()
        with (
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(development_commands, "_run_docker_compose_up", Mock()),
            patch.object(development_commands, "_run_migrations_after_up", migrate),
            patch.object(development_commands, "_handle_superuser_after_up", Mock()),
        ):
            result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 0, result.output
        migrate.assert_called_once()
        recorded = namespace_owner_database("test87")
        assert recorded is not None
        assert recorded["system_identifier"] == "9999999999999999999"
        assert recorded["volume_created_at"] == "2026-11-27T00:00:00Z"

    def test_up_refuses_an_unclaimed_retained_volume_without_a_container(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        project = tmp_path / "project"
        (project / ".quickscale").mkdir(parents=True)
        (project / ".quickscale" / "state.yml").write_text("version: '1'\n")
        monkeypatch.chdir(project)
        self._patch_up(monkeypatch, identity=_db_identity())
        monkeypatch.setattr(
            development_commands._docker_ownership,
            "namespace_witness",
            _real_namespace_witness,
        )
        docker = _EvidenceDocker()
        docker.containers = {}
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "no container records the checkout" in result.output
        development_commands._run_up_services.assert_not_called()

    def test_up_refuses_a_namespace_owned_by_another_checkout(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        self._project_with_state(tmp_path, monkeypatch)
        self._patch_up(monkeypatch)
        monkeypatch.setattr(
            development_commands._docker_ownership,
            "established_target_conflict",
            lambda identity, **kwargs: None,
        )
        other = tmp_path / "other"
        other.mkdir()
        claim_namespace_owner("app", other)

        result = CliRunner().invoke(development_commands.up, [])

        assert result.exit_code == 1
        assert "claimed by the checkout" in result.output
        development_commands._run_up_services.assert_not_called()


class TestNamespaceOwnerRecord:
    """The namespace owner record distinguishes checkouts."""

    def test_claim_and_matching_checkout_pass(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_conflict,
        )

        first = tmp_path / "first"
        first.mkdir()
        claim_namespace_owner("test87", first)

        assert namespace_owner_conflict("test87", first) is None

    def test_another_checkout_is_refused(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_conflict,
        )

        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        claim_namespace_owner("test87", first)

        conflict = namespace_owner_conflict("test87", second)
        assert "claimed by the checkout" in (conflict or "")

    def test_missing_record_is_not_a_conflict(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import namespace_owner_conflict

        assert namespace_owner_conflict("test87", tmp_path) is None

    def test_empty_record_is_a_conflict(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            namespace_owner_conflict,
        )

        path = _owner_path("test87")
        path.write_text("")

        assert "is unreadable" in (namespace_owner_conflict("test87", tmp_path) or "")

    def test_owner_conflict_reports_an_unreadable_record(self, tmp_path):
        """An unreadable owner record refuses instead of disappearing."""
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            namespace_owner_conflict,
        )

        _owner_path("test87").mkdir()

        reason = namespace_owner_conflict("test87", tmp_path)

        assert "cannot be read" in (reason or "")

    def test_retire_clears_the_recorded_database_for_the_owner(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
            retire_namespace_database,
        )

        claim_namespace_owner("test87", tmp_path, database=_db_evidence()["database"])
        retire_namespace_database("test87", tmp_path, removed_volumes=["other"])
        assert namespace_owner_database("test87") is not None

        retire_namespace_database(
            "test87", tmp_path, removed_volumes=["test87_postgres_data"]
        )
        assert namespace_owner_database("test87") is None

    def test_database_target_round_trips_and_survives_a_plain_claim(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        database = _db_evidence()["database"]
        claim_namespace_owner("test87", tmp_path, database=database)
        assert namespace_owner_database("test87") == database

        claim_namespace_owner("test87", tmp_path)
        assert namespace_owner_database("test87") == database

    def test_daemon_round_trips_and_survives_a_plain_claim(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_daemon,
        )

        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        assert namespace_owner_daemon("test87") == "daemon-id"

        claim_namespace_owner("test87", tmp_path)
        assert namespace_owner_daemon("test87") == "daemon-id"

    def test_bound_retirement_clears_the_observed_target(self, tmp_path):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
            retire_namespace_database,
        )

        database = _db_evidence()["database"]
        claim_namespace_owner("test87", tmp_path, database=database, daemon="daemon-id")
        retire_namespace_database(
            "test87",
            tmp_path,
            removed_volumes=["test87_postgres_data"],
            expected_database=database,
            expected_daemon="daemon-id",
            bound=True,
        )

        assert namespace_owner_database("test87") is None

    def test_bound_retirement_waits_for_the_namespace_lock(self, tmp_path):
        """A replacement published while retirement waits is preserved."""
        import threading

        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            first_start_lock,
            namespace_owner_database,
            retire_namespace_database,
        )

        observed = _db_evidence()["database"]
        claim_namespace_owner("test87", tmp_path, database=observed, daemon="daemon-id")
        replacement = {**observed, "system_identifier": "9999999999999999999"}
        completed = threading.Event()

        def retire() -> None:
            retire_namespace_database(
                "test87",
                tmp_path,
                removed_volumes=["test87_postgres_data"],
                expected_database=observed,
                expected_daemon="daemon-id",
                bound=True,
            )
            completed.set()

        with first_start_lock("test87"):
            thread = threading.Thread(target=retire)
            thread.start()
            assert completed.wait(0.2) is False
            claim_namespace_owner(
                "test87", tmp_path, database=replacement, daemon="daemon-id"
            )
        thread.join(timeout=3)

        assert completed.is_set()
        assert namespace_owner_database("test87") == replacement

    def test_bound_retirement_preserves_a_replacement_target(self, tmp_path):
        """A delayed removal cannot clear a target published after it."""
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
            retire_namespace_database,
        )

        observed = _db_evidence()["database"]
        claim_namespace_owner("test87", tmp_path, database=observed, daemon="daemon-id")
        replacement = {**observed, "system_identifier": "9999999999999999999"}
        claim_namespace_owner(
            "test87", tmp_path, database=replacement, daemon="daemon-id"
        )

        retire_namespace_database(
            "test87",
            tmp_path,
            removed_volumes=["test87_postgres_data"],
            expected_database=observed,
            expected_daemon="daemon-id",
            bound=True,
        )

        assert namespace_owner_database("test87") == replacement


class TestEstablishedRunnerOwnership:
    """The real runner accepts or refuses an established target from live data."""

    def _state(self):
        from quickscale_core.schema.state_schema import ProjectState, QuickScaleState

        return QuickScaleState(
            version="1",
            project=ProjectState(
                slug="test87", package="test87", theme="showcase_react"
            ),
            modules={},
        )

    def _config(self):
        from quickscale_core.schema.config_schema import (
            DockerConfig,
            ProjectConfig,
            QuickScaleConfig,
        )

        return QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="test87", package="test87", theme="showcase_react"
            ),
            modules={},
            docker=DockerConfig(start=True, build=True),
        )

    def _ctx(self, project, config, state):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from quickscale_cli.commands._types import ApplyContext

        return ApplyContext(
            config_path=project / "quickscale.yml",
            qs_config=config,
            output_path=project,
            state_manager=Mock(),
            existing_state=state,
            manifests={},
            delta=SimpleNamespace(has_changes=True, modules_to_add=[]),
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

    @contextmanager
    def _runner(
        self, monkeypatch, project, *, docker, identity, on_start=None, on_migrate=None
    ):
        from unittest.mock import patch

        import quickscale_cli.commands._steps as steps
        import quickscale_cli.utils._docker_evidence as evidence_module
        from quickscale_cli.commands._runtime import StaleVolumePreflight

        start_side_effect = on_start or (lambda *args, **kwargs: True)
        migrate_side_effect = on_migrate or (lambda *args, **kwargs: True)
        preflight = StaleVolumePreflight(True, identity, identity.config_digest, {})
        monkeypatch.setattr(evidence_module.subprocess, "run", docker.run)
        monkeypatch.setattr(
            evidence_module, "resolve_compose_identity", lambda *a, **k: identity
        )
        with (
            patch.object(steps, "_embed_modules_for_apply"),
            patch.object(
                steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(steps, "_run_managed_artifact_steps"),
            patch.object(steps, "_run_env_example_sync_steps"),
            patch.object(steps, "_run_module_dependency_steps"),
            patch.object(steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(steps, "_run_final_apply_steps"),
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker",
                side_effect=start_side_effect,
            ) as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker",
                side_effect=migrate_side_effect,
            ) as migrate,
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
        ):
            yield start, migrate

    def _run(
        self,
        monkeypatch,
        project,
        *,
        docker=None,
        identity=None,
        on_start=None,
        on_migrate=None,
    ):
        import quickscale_cli.commands._apply_intent as apply_intent
        import quickscale_cli.commands._steps as steps

        docker = docker or _EvidenceDocker()
        identity = identity or _db_identity()
        config = self._config()
        state = self._state()
        ctx = self._ctx(project, config, state)
        apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )
        with self._runner(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            on_start=on_start,
            on_migrate=on_migrate,
        ) as (
            start,
            migrate,
        ):
            steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )
        return start, migrate

    def test_owned_target_reaches_startup_and_migration(self, tmp_path, monkeypatch):
        from quickscale_core.apply import APPLY_STEPS, LedgerManager

        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)
        observed = {}

        def check(path, **kwargs):
            observed["ledger"] = LedgerManager(path).load()
            return True

        start, migrate = self._run(
            monkeypatch, project, docker=docker, on_migrate=check
        )

        start.assert_called_once()
        assert start.call_args.kwargs["first_start"] is False
        assert start.call_args.kwargs["docker_evidence"] is None
        migrate.assert_called_once()
        ledger = observed["ledger"]
        assert ledger is not None
        assert ledger.docker_evidence is not None
        assert ledger.docker_evidence["database"]["database"] == "test87"
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id
        assert ledger.docker_startup_attempted is False

    def test_stale_backend_image_does_not_block_the_rebuild(
        self, tmp_path, monkeypatch
    ):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)
        docker.fail_django_probe = True

        def rebuild(*args, **kwargs):
            docker.fail_django_probe = False
            return True

        start, migrate = self._run(
            monkeypatch, project, docker=docker, on_start=rebuild
        )

        start.assert_called_once()
        migrate.assert_called_once()

    def test_matching_namespace_owner_passes(self, tmp_path, monkeypatch):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project)
        docker = _EvidenceDocker(container_working_dir=project)

        start, migrate = self._run(monkeypatch, project, docker=docker)

        start.assert_called_once()
        migrate.assert_called_once()

    def _run_refused(
        self,
        monkeypatch,
        project,
        *,
        docker=None,
        identity=None,
        reason=None,
        owner_recorded=None,
        capsys=None,
    ):
        import click
        import pytest

        import quickscale_cli.commands._apply_intent as apply_intent
        import quickscale_cli.commands._steps as steps
        from quickscale_cli.utils._compose_start_lock import namespace_owner_recorded

        docker = docker or _EvidenceDocker()
        identity = identity or _db_identity()
        ctx = self._ctx(project, self._config(), self._state())
        apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )
        with self._runner(monkeypatch, project, docker=docker, identity=identity) as (
            start,
            migrate,
        ):
            with pytest.raises(click.Abort):
                steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )
        start.assert_not_called()
        migrate.assert_not_called()
        from quickscale_core.apply import LedgerManager

        ledger = LedgerManager(project).load()
        assert ledger is not None
        assert ledger.docker_evidence is None
        assert ledger.docker_startup_attempted is False
        if reason is not None and capsys is not None:
            assert reason in capsys.readouterr().out
        if owner_recorded is not None:
            assert namespace_owner_recorded(identity.project_name) is owner_recorded

    def test_another_checkout_refuses_before_startup(self, tmp_path, monkeypatch):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        claim_namespace_owner("test87", first)

        self._run_refused(monkeypatch, second)

    def test_foreign_volume_refuses_before_startup(self, tmp_path, monkeypatch):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(
            volumes={
                "test87_postgres_data": {
                    "com.docker.compose.project": "other",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
            container_working_dir=project,
        )

        self._run_refused(monkeypatch, project, docker=docker)

    def test_another_daemon_refuses_before_startup(self, tmp_path, monkeypatch, capsys):
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner(
            "test87",
            project,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(daemon_id="daemon-b", container_working_dir=project)

        self._run_refused(
            monkeypatch,
            project,
            docker=docker,
            reason="Docker daemon changed",
            owner_recorded=True,
            capsys=capsys,
        )
        assert _owner_path("test87").read_bytes() == before

    def test_unclaimed_namespace_without_a_container_witness_refuses(
        self, tmp_path, monkeypatch
    ):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(containers={})

        self._run_refused(monkeypatch, project, docker=docker)

    def test_backend_present_database_absent_refusal_does_not_prescribe_creation(
        self, tmp_path, monkeypatch
    ):
        """A missing witness is not recreated; it is independently reconciled."""
        from quickscale_cli.utils import _docker_evidence, _docker_ownership

        identity = _db_identity()
        docker = _EvidenceDocker(
            containers={"db": [], "backend": ["test87_backend"]},
            container_working_dir=tmp_path,
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        conflict, observed = _docker_ownership.namespace_witness(identity, tmp_path)

        assert conflict is not None
        assert "PostgreSQL container is absent" in conflict
        assert "do not create a replacement container" in conflict
        assert observed is None

    def test_unclaimed_namespace_with_a_foreign_container_witness_refuses(
        self, tmp_path, monkeypatch
    ):
        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        docker = _EvidenceDocker(container_working_dir=first)

        self._run_refused(monkeypatch, second, docker=docker)

    def test_unclaimed_namespace_with_a_matching_witness_claims(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import (
            namespace_owner_conflict,
            namespace_owner_database,
        )

        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)

        start, migrate = self._run(monkeypatch, project, docker=docker)

        start.assert_called_once()
        migrate.assert_called_once()
        assert namespace_owner_conflict("test87", project) is None
        assert namespace_owner_database("test87") is not None

    def test_changed_declared_pgdata_with_a_witness_refuses(
        self, tmp_path, monkeypatch
    ):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)
        identity = _db_identity(pgdata="/var/lib/postgresql/18/other")

        self._run_refused(monkeypatch, project, docker=docker, identity=identity)

    def test_matching_declared_pgdata_with_a_witness_passes(
        self, tmp_path, monkeypatch
    ):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)
        identity = _db_identity(pgdata="/var/lib/postgresql/18/docker")

        start, migrate = self._run(
            monkeypatch, project, docker=docker, identity=identity
        )

        start.assert_called_once()
        migrate.assert_called_once()

    def test_vacant_reset_accepts_and_records_the_new_cluster(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )
        from quickscale_core.apply import ApplyExecutor, LedgerManager

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        docker = _EvidenceDocker(
            volumes={},
            containers={},
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
        )
        observed = {}
        original_checkpoint = ApplyExecutor.checkpoint_step

        def checkpoint(executor, step, **kwargs):
            if kwargs.get("docker_evidence") is not None:
                observed["owner_at_checkpoint"] = namespace_owner_database("test87")
            return original_checkpoint(executor, step, **kwargs)

        monkeypatch.setattr(ApplyExecutor, "checkpoint_step", checkpoint)

        def reset(*args, **kwargs):
            docker.volumes = {
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            }
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }
            return True

        def check(path, **kwargs):
            observed["owner"] = namespace_owner_database("test87")
            return True

        start, migrate = self._run(
            monkeypatch, project, docker=docker, on_start=reset, on_migrate=check
        )

        start.assert_called_once()
        migrate.assert_called_once()
        ledger = LedgerManager(project).load()
        assert ledger is not None
        assert ledger.docker_evidence is not None
        assert ledger.docker_evidence["database"]["system_identifier"] == (
            "9999999999999999999"
        )
        recorded = namespace_owner_database("test87")
        assert recorded is not None
        assert recorded["system_identifier"] == "9999999999999999999"
        assert observed["owner"] is not None
        assert observed["owner"]["system_identifier"] == "9999999999999999999"
        assert observed["owner_at_checkpoint"] is not None
        assert observed["owner_at_checkpoint"]["system_identifier"] == (
            "9999999999999999999"
        )

    def test_apply_start_refusal_keeps_an_absent_owner(self, tmp_path, monkeypatch):
        """The apply parent claims nothing before the child starts."""
        import click
        import pytest

        import quickscale_cli.commands._apply_intent as apply_intent
        import quickscale_cli.commands._steps as steps
        from quickscale_cli.utils._compose_start_lock import namespace_owner_recorded

        project = tmp_path / "test87"
        project.mkdir()
        ctx = self._ctx(project, self._config(), self._state())
        apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )
        docker = _EvidenceDocker(container_working_dir=project)

        with self._runner(
            monkeypatch,
            project,
            docker=docker,
            identity=_db_identity(),
            on_start=lambda *args, **kwargs: False,
        ) as (start, migrate):
            with pytest.raises(click.Abort):
                steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        start.assert_called_once()
        migrate.assert_not_called()
        assert namespace_owner_recorded("test87") is False

    def test_apply_completes_an_interrupted_replacement(self, tmp_path, monkeypatch):
        """A retry publishes a replacement whose stack already started."""
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        project = tmp_path / "test87"
        project.mkdir()
        identity = _db_identity(volume_name="test87_other_data")
        claim_namespace_owner(
            "test87",
            project,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        docker = _EvidenceDocker(
            volumes={
                "test87_other_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
            containers={"db": ["test87_db"], "backend": ["test87_backend"]},
            container_working_dir=project,
            volume_mounts=[
                {
                    "Type": "volume",
                    "Name": "test87_other_data",
                    "Destination": "/var/lib/postgresql",
                }
            ],
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
            volume_created_at="2026-11-27T00:00:00Z",
        )

        observed = {}

        def check(path, **kwargs):
            observed["owner"] = namespace_owner_database("test87")
            return True

        start, migrate = self._run(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            on_migrate=check,
        )

        start.assert_called_once()
        migrate.assert_called_once()
        assert observed["owner"] is not None
        assert observed["owner"]["storage_volume"] == "test87_other_data"
        assert observed["owner"]["system_identifier"] == "9999999999999999999"

    def test_pending_attempt_refuses_a_different_namespace(self, monkeypatch):
        """A settled retry cannot switch to a vacant Compose namespace."""
        from contextlib import ExitStack
        from dataclasses import replace
        from unittest.mock import Mock

        import pytest

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.commands._runtime import StaleVolumePreflight

        identity = replace(_db_identity(), project_name="other")
        preflight = StaleVolumePreflight(True, identity, identity.config_digest, {})
        monkeypatch.setattr(
            _steps_docker, "_resolve_startup_identity", lambda ctx: preflight
        )
        ctx = Mock(output_path=Path("/project"))
        ctx.docker_namespace = "test87"
        ctx.had_existing_state = True
        ctx.has_pending_post_embed_recovery = True
        ctx.first_provision = False

        with ExitStack() as lock:
            with pytest.raises(_steps_docker._StartupRefusal) as caught:
                _steps_docker._startup_preflight(
                    ctx,
                    lock=lock,
                    saved_evidence=None,
                    startup_attempted=True,
                )

        assert "recorded Docker attempt" in str(caught.value)

    def test_startup_recovers_an_interrupted_replacement_attempt(
        self, tmp_path, monkeypatch
    ):
        """The pending-attempt branch reaches replacement admission."""
        from unittest.mock import Mock

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        project = tmp_path / "test87"
        project.mkdir()
        identity = _db_identity(volume_name="test87_other_data")
        claim_namespace_owner(
            "test87",
            project,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        docker = _EvidenceDocker(
            volumes={
                "test87_other_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
            containers={"db": ["test87_db"], "backend": ["test87_backend"]},
            container_working_dir=project,
            volume_mounts=[
                {
                    "Type": "volume",
                    "Name": "test87_other_data",
                    "Destination": "/var/lib/postgresql",
                }
            ],
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
            volume_created_at="2026-11-27T00:00:00Z",
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        preflight = StaleVolumePreflight(True, identity, identity.config_digest, {})
        monkeypatch.setattr(
            _steps_docker, "_resolve_startup_identity", lambda ctx: preflight
        )
        start = Mock(return_value=True)
        monkeypatch.setattr(_steps_docker._runtime, "_start_docker", start)
        checkpoint = Mock()
        ctx = Mock(output_path=project)
        ctx.qs_config.docker.build = False
        ctx.had_existing_state = True
        ctx.has_pending_post_embed_recovery = True
        ctx.first_provision = False

        _steps_docker._run_docker_startup_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="tree",
            should_auto_start_docker=True,
            verbose_docker=False,
            should_run=lambda _: True,
            checkpoint_step=checkpoint,
            startup_attempted=True,
        )

        start.assert_called_once()
        checkpoint.assert_called_once()
        recorded = namespace_owner_database("test87")
        assert recorded is not None
        assert recorded["storage_volume"] == "test87_other_data"
        assert recorded["system_identifier"] == "9999999999999999999"

    def test_startup_recovers_after_owner_publication_before_evidence(
        self, tmp_path, monkeypatch
    ):
        """The owner/evidence interruption window resumes from the live target."""
        from unittest.mock import Mock

        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        project = tmp_path / "test87"
        project.mkdir()
        identity = _db_identity()
        database = dict(_db_evidence()["database"])
        database["volume_created_at"] = "2026-11-25T00:00:00Z"
        claim_namespace_owner("test87", project, database=database, daemon="daemon-id")
        docker = _EvidenceDocker(container_working_dir=project)
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        preflight = StaleVolumePreflight(True, identity, identity.config_digest, {})
        monkeypatch.setattr(
            _steps_docker, "_resolve_startup_identity", lambda ctx: preflight
        )
        start = Mock(return_value=True)
        monkeypatch.setattr(_steps_docker._runtime, "_start_docker", start)
        checkpoint = Mock()
        ctx = Mock(output_path=project)
        ctx.qs_config.docker.build = False
        ctx.had_existing_state = True
        ctx.has_pending_post_embed_recovery = True
        ctx.first_provision = False

        _steps_docker._run_docker_startup_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="tree",
            should_auto_start_docker=True,
            verbose_docker=False,
            should_run=lambda _: True,
            checkpoint_step=checkpoint,
            startup_attempted=True,
        )

        start.assert_called_once()
        checkpoint.assert_called_once()
        assert namespace_owner_database("test87") == database

    def test_both_absent_reset_hands_the_new_target_to_the_up_child(
        self, tmp_path, monkeypatch
    ):
        """Apply's reset admission and its ``up`` child share one Docker target."""
        import sys
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import _runtime, development_commands
        from quickscale_cli.utils import _docker_evidence
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
            namespace_owner_database,
        )

        project = tmp_path / "test87"
        project.mkdir()
        identity = _db_identity(volume_name="test87_other_data")
        claim_namespace_owner(
            "test87",
            project,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        original_owner = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(
            volumes={},
            containers={},
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            ),
            database_probe=(
                "QSDATABASE=test87\nQSUSER=postgres\n"
                "QSSYSTEM=9999999999999999999\nQSDBOID=16384\n"
                "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/18/docker\n"
            ),
        )
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.delenv("_QS_DOCKER_EVIDENCE", raising=False)
        child_migrate = Mock()
        child_results = []
        child_environments = []

        def run_child(cmd, cwd, label, capture=False, env=None):
            """Assert the production child transport, then run the real ``up``."""
            child_environment = dict(env or {})
            child_environments.append(child_environment)
            assert cmd == [
                sys.executable,
                "-m",
                "quickscale_cli.main",
                "up",
                "--build",
            ]
            assert cwd == project
            assert child_environment["_QS_SKIP_STARTUP_MIGRATIONS"] == "1"
            assert "_QS_FIRST_START" not in child_environment
            assert "_QS_DOCKER_EVIDENCE" not in child_environment
            assert (
                child_environment["_QS_COMPOSE_CONFIG_DIGEST"] == identity.config_digest
            )

            def create_stack(*stack_args, **stack_kwargs):
                docker.volumes = {
                    "test87_other_data": {
                        "com.docker.compose.project": "test87",
                        "com.docker.compose.volume": "postgres_data",
                    }
                }
                docker.volume_mounts = [
                    {
                        "Type": "volume",
                        "Name": "test87_other_data",
                        "Destination": "/var/lib/postgresql",
                    }
                ]
                docker.containers = {
                    "db": ["test87_db"],
                    "backend": ["test87_backend"],
                }

            with monkeypatch.context() as child_scope:
                child_scope.chdir(project)
                for key in (
                    "_QS_SKIP_STARTUP_MIGRATIONS",
                    "_QS_COMPOSE_CONFIG_DIGEST",
                ):
                    child_scope.setenv(key, child_environment[key])
                child_scope.delenv("_QS_FIRST_START", raising=False)
                child_scope.delenv("_QS_DOCKER_EVIDENCE", raising=False)
                with (
                    patch.object(
                        development_commands,
                        "_validate_theme_preflight_for_up",
                        lambda: None,
                    ),
                    patch.object(
                        development_commands,
                        "_validate_project_and_docker",
                        lambda: True,
                    ),
                    patch.object(
                        development_commands,
                        "get_project_config",
                        lambda strict=True: None,
                    ),
                    patch.object(
                        development_commands,
                        "_backend_compose_environment",
                        lambda *a, **k: {
                            "_QS_COMPOSE_CONFIG_DIGEST": identity.config_digest
                        },
                    ),
                    patch.object(
                        development_commands,
                        "compose_project_present",
                        lambda *a, **k: True,
                    ),
                    patch.object(
                        development_commands,
                        "resolve_compose_identity",
                        lambda *a, **k: identity,
                    ),
                    patch.object(
                        development_commands, "backend_host_port", lambda *a, **k: None
                    ),
                    patch.object(
                        development_commands,
                        "_require_docker_compose_command",
                        lambda: ["docker", "compose"],
                    ),
                    patch.object(
                        development_commands,
                        "_run_docker_compose_up",
                        side_effect=create_stack,
                    ),
                    patch.object(
                        development_commands,
                        "_run_migrations_after_up",
                        child_migrate,
                    ),
                    patch.object(
                        development_commands, "_handle_superuser_after_up", Mock()
                    ),
                ):
                    child_results.append(
                        CliRunner().invoke(development_commands.up, [])
                    )
            return True, ""

        def start_child(*args, **kwargs):
            """Drive the real startup transport against the same Docker double."""
            assert namespace_owner_database("test87") is not None
            assert _owner_path("test87").read_bytes() == original_owner
            with (
                patch(
                    "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                    lambda *a, **k: identity,
                ),
                patch(
                    "quickscale_cli.commands.apply_support._build_quickscale_env",
                    lambda: {},
                ),
                patch.object(_runtime._git_ops, "_run_command", side_effect=run_child),
            ):
                return _runtime._start_docker_impl(*args, **kwargs)

        observed = {}

        def check(path, **kwargs):
            observed["owner"] = namespace_owner_database("test87")
            return True

        start, migrate = self._run(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            on_start=start_child,
            on_migrate=check,
        )

        assert child_results[0].exit_code == 0, child_results[0].output
        child_migrate.assert_not_called()
        start.assert_called_once()
        migrate.assert_called_once()
        assert child_environments
        assert observed["owner"] is not None
        assert observed["owner"]["system_identifier"] == "9999999999999999999"
        assert observed["owner"]["storage_volume"] == "test87_other_data"

    def test_recorded_owner_retained_volume_changed_pgdata_refuses(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        docker = _EvidenceDocker(containers={})
        identity = _db_identity(pgdata="/var/lib/postgresql/18/other")

        self._run_refused(monkeypatch, project, docker=docker, identity=identity)

    def test_recorded_owner_retained_volume_matching_pgdata_passes(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        docker = _EvidenceDocker(containers={})
        identity = _db_identity(pgdata="/var/lib/postgresql/18/docker")

        def start(*args, **kwargs):
            docker.containers = {
                "db": ["test87_db"],
                "backend": ["test87_backend"],
            }
            return True

        start_mock, migrate = self._run(
            monkeypatch, project, docker=docker, identity=identity, on_start=start
        )

        start_mock.assert_called_once()
        migrate.assert_called_once()

    def test_retained_recorded_volume_with_a_changed_declared_volume_refuses(
        self, tmp_path, monkeypatch, capsys
    ):
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(
            volumes={
                "test87_postgres_data": {
                    "com.docker.compose.project": "test87",
                    "com.docker.compose.volume": "postgres_data",
                }
            },
            namespace_volumes=["test87_postgres_data"],
            containers={},
        )
        identity = _db_identity(volume_name="test87_other_data")

        self._run_refused(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            reason="declared database volume changed",
            owner_recorded=True,
            capsys=capsys,
        )
        assert _owner_path("test87").read_bytes() == before

    def test_retained_incumbent_volume_blocks_a_reset(
        self, tmp_path, monkeypatch, capsys
    ):
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        before = _owner_path("test87").read_bytes()
        docker = _EvidenceDocker(
            volumes={},
            namespace_volumes=["test87_other_data"],
            containers={},
        )
        identity = _db_identity(volume_name="test87_other_data")

        self._run_refused(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            reason="occupied volumes but no container",
            owner_recorded=True,
            capsys=capsys,
        )
        assert _owner_path("test87").read_bytes() == before

    def test_unclaimed_namespace_with_an_incumbent_volume_refuses(
        self, tmp_path, monkeypatch, capsys
    ):
        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(
            volumes={},
            namespace_volumes=["test87_other_data"],
            containers={},
        )

        self._run_refused(
            monkeypatch,
            project,
            docker=docker,
            reason="occupied volumes but no container",
            owner_recorded=False,
            capsys=capsys,
        )

    def test_unclaimed_namespace_with_a_foreign_incumbent_container_refuses(
        self, tmp_path, monkeypatch, capsys
    ):
        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        docker = _EvidenceDocker(
            volumes={},
            namespace_volumes=[],
            containers={"backend": ["test87_backend"]},
            container_working_dir=first,
        )

        self._run_refused(
            monkeypatch,
            second,
            docker=docker,
            reason="held by the checkout",
            owner_recorded=False,
            capsys=capsys,
        )

    def test_changed_database_with_a_present_volume_refuses(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import claim_namespace_owner

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner("test87", project, database=_db_evidence()["database"])
        docker = _EvidenceDocker(
            psql_probe=(
                "test87\tpostgres\t9999999999999999999\t16384\t"
                "/var/lib/postgresql/18/docker\n"
            )
        )

        self._run_refused(monkeypatch, project, docker=docker)

    def test_changed_database_service_refuses_before_startup(
        self, tmp_path, monkeypatch, capsys
    ):
        """A renamed service is refused before Compose starts."""
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        project = tmp_path / "test87"
        project.mkdir()
        claim_namespace_owner(
            "test87",
            project,
            database=_db_evidence()["database"],
            daemon="daemon-id",
        )
        before = _owner_path("test87").read_bytes()
        identity = _db_identity_with_service("db2")
        docker = _EvidenceDocker(containers={})

        self._run_refused(
            monkeypatch,
            project,
            docker=docker,
            identity=identity,
            reason="service changed",
            owner_recorded=True,
            capsys=capsys,
        )
        assert _owner_path("test87").read_bytes() == before

    def test_command_data_directory_override_refuses_before_startup(
        self, tmp_path, monkeypatch
    ):
        from dataclasses import replace

        project = tmp_path / "test87"
        project.mkdir()
        docker = _EvidenceDocker(container_working_dir=project)
        identity = _db_identity()
        model = json.loads(identity.config_json)
        model["services"]["db"]["command"] = [
            "postgres",
            "--data-directory=/var/lib/postgresql/18/other",
        ]
        identity = replace(identity, config_json=json.dumps(model))

        self._run_refused(monkeypatch, project, docker=docker, identity=identity)


class TestVerifiedChildHandoff:
    """The startup and migration children receive the target identity."""

    def test_start_docker_sets_skip_and_evidence(self, tmp_path, monkeypatch):
        from quickscale_cli.commands import _runtime
        from quickscale_cli.utils import _docker_evidence

        captured: dict[str, str] = {}
        identity = _db_identity()

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *a, **k: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *a, **k: identity,
        )

        assert (
            _runtime._start_docker_impl(
                tmp_path,
                build=False,
                docker_evidence=_db_evidence(),
                skip_migrations=True,
                first_start=True,
            )
            is True
        )
        assert captured[_docker_evidence.SKIP_STARTUP_MIGRATIONS_ENV_VAR] == "1"
        assert captured[_docker_evidence.FIRST_START_ENV_VAR] == "1"
        assert (
            _docker_evidence.evidence_from_environment(captured)["compose"]["digest"]
            == "digest"
        )

    def test_migration_child_receives_verified_evidence(self, tmp_path, monkeypatch):
        from quickscale_cli.commands import _runtime
        from quickscale_cli.utils import _docker_evidence

        captured: dict[str, str] = {}
        identity = _db_identity()

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *a, **k: identity,
        )

        assert (
            _runtime._run_migrations_in_docker_impl(
                tmp_path,
                compose_fingerprint="digest",
                compose_environment={},
                docker_evidence=_db_evidence(),
            )
            is True
        )
        assert (
            _docker_evidence.evidence_from_environment(captured)["database"][
                "system_identifier"
            ]
            == "7412345678901234567"
        )

    def test_manage_child_refuses_changed_database_evidence(
        self, tmp_path, monkeypatch
    ):
        import pytest

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        identity = _db_identity()
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv(
            "_QS_DOCKER_EVIDENCE",
            _docker_evidence.serialize_evidence(_db_evidence()),
        )
        monkeypatch.setattr(
            development_commands,
            "resolve_compose_identity",
            lambda *a, **k: identity,
        )
        monkeypatch.setattr(
            development_commands,
            "require_expected_compose_config_digest",
            lambda *a, **k: None,
        )
        monkeypatch.setattr(
            _docker_evidence,
            "verify_evidence",
            lambda *a, **k: _docker_evidence.EvidenceCheck(
                False, "the database target changed"
            ),
        )

        with pytest.raises(SystemExit) as caught:
            development_commands._resolve_manage_identity()

        assert caught.value.code == 1


class TestDockerEvidenceHardening:
    """Review controls for inconclusive or changed target evidence."""

    def test_changed_volume_creation_time_is_refused(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(volume_created_at="2027-01-01T00:00:00Z")
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(
            _docker_evidence, "resolve_compose_identity", lambda *a, **k: _db_identity()
        )

        check = _docker_evidence.verify_evidence(
            _db_evidence(),
            Path("/project"),
            require_database=True,
        )

        assert check.ok is False
        assert "volumes changed" in (check.reason or "")

    def test_indeterminate_volume_inspection_refuses_first_start(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        def _run(cmd, **kwargs):
            if cmd[:2] == ["docker", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "daemon-id", "")
            return subprocess.CompletedProcess(cmd, 1, "", "permission denied")

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _run)

        conflict = _docker_evidence.first_start_volume_conflict(_db_identity())
        assert conflict is not None
        assert "could not be inspected" in conflict

    def test_inspection_timeout_is_indeterminate(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        def _run(cmd, **kwargs):
            if cmd[:2] == ["docker", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "daemon-id", "")
            raise subprocess.TimeoutExpired(cmd="docker", timeout=15)

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _run)

        conflict = _docker_evidence.first_start_volume_conflict(_db_identity())
        assert conflict is not None
        assert "could not be inspected" in conflict

    def test_database_target_must_match_the_backend_connection(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)
        identity = _db_identity(
            database_url="postgresql://postgres:pw@external:5432/test87"
        )

        assert _docker_evidence.capture_database(identity) is None

    def test_database_container_must_mount_the_recorded_volume(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker(volume_mounts=[])
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

        assert _docker_evidence.capture_database(_db_identity()) is None

    def test_verify_replays_the_persisted_environment_overlay(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        docker = _EvidenceDocker()
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
        seen: list[dict[str, str]] = []
        identity = _db_identity()

        def _resolve(_path, *, environment):
            seen.append(dict(environment))
            return identity

        monkeypatch.setattr(_docker_evidence, "resolve_compose_identity", _resolve)
        evidence = _db_evidence()
        evidence["environment"] = {"QS_RESOURCE_PREFIX": "run-a"}

        check = _docker_evidence.verify_evidence(
            evidence,
            Path("/project"),
            base_environment={"PYTHONPATH": "/base"},
            require_database=True,
        )

        assert check.ok is True
        assert seen[0]["PYTHONPATH"] == "/base"
        assert seen[0]["QS_RESOURCE_PREFIX"] == "run-a"


def test_superuser_uses_the_verified_project_context(monkeypatch):
    """The post-migration superuser lookup uses the verified project, not cwd."""
    from types import SimpleNamespace

    from quickscale_cli.commands import _development_up

    identity = _db_identity()
    lookup = Mock(return_value="test87_backend")
    monkeypatch.setattr(_development_up, "get_backend_container_name", lookup)
    monkeypatch.setattr(
        _development_up, "_superuser_exists_in_backend", Mock(return_value=True)
    )
    config = SimpleNamespace(docker=SimpleNamespace(create_superuser=True))
    environment = {"PYTHONPATH": "/source-tree"}

    _development_up._handle_superuser_after_up(
        config,
        identity=identity,
        project_path=Path("/project"),
        environment=environment,
    )

    lookup.assert_called_once_with(
        identity=identity,
        project_path=Path("/project"),
        environment=environment,
    )


class TestDockerEvidenceBranches:
    """Direct coverage of the evidence helpers' refusal branches."""

    def _identity(self, config_json: str, volumes=None):
        return ComposeIdentity(
            "test87",
            Path("/project"),
            {},
            volumes or {},
            "digest",
            config_json,
        )

    def test_run_docker_timeout_returns_none(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        def _boom(*args, **kwargs):
            raise subprocess.TimeoutExpired("docker", 1)

        monkeypatch.setattr(_docker_evidence.subprocess, "run", _boom)
        assert _docker_evidence.daemon_identity() is None

    def test_volume_observation_rejects_malformed_and_wrong_name(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        responses = iter(
            [
                subprocess.CompletedProcess([], 0, stdout="not-json", stderr=""),
                subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps({"Name": "other"}), stderr=""
                ),
                subprocess.CompletedProcess([], 1, stdout="", stderr="no such volume"),
            ]
        )
        monkeypatch.setattr(
            _docker_evidence.subprocess, "run", lambda *a, **k: next(responses)
        )

        assert _docker_evidence._volume_observation("test87_data").state == (
            "indeterminate"
        )
        assert _docker_evidence._volume_observation("test87_data").state == (
            "indeterminate"
        )
        assert _docker_evidence._volume_observation("test87_data").state == "absent"

    def test_capture_volumes_refuses_unproven_shapes(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity(
            "{}",
            {"data": ComposeVolumeIdentity("test87_data")},
        )
        monkeypatch.setattr(
            _docker_evidence,
            "_volume_observation",
            lambda name: _docker_evidence.VolumeObservation(
                "present",
                {
                    "Name": name,
                    "Labels": {
                        "com.docker.compose.project": "test87",
                        "com.docker.compose.volume": "data",
                    },
                },
            ),
        )

        assert _docker_evidence.capture_volumes(identity) is None

    def test_compose_services_and_environment_shapes(self):
        from quickscale_cli.utils import _docker_evidence

        assert _docker_evidence._compose_services(self._identity("not-json")) is None
        assert _docker_evidence._compose_services(self._identity("[]")) is None
        list_env = self._identity(
            json.dumps(
                {
                    "services": {
                        "backend": {"environment": ["A=1", "B=2", "bad"]},
                    }
                }
            )
        )
        assert _docker_evidence._service_environment(list_env, "backend") == {
            "A": "1",
            "B": "2",
        }
        assert (
            _docker_evidence._service_environment(
                self._identity('{"services": {"backend": {}}}'), "backend"
            )
            == {}
        )
        assert (
            _docker_evidence._service_environment(
                self._identity('{"services": {"other": {}}}'), "backend"
            )
            == {}
        )
        assert (
            _docker_evidence._service_environment(
                self._identity('{"services": {"backend": {"environment": 1}}}'),
                "backend",
            )
            == {}
        )

    def test_backend_and_postgres_service_refusals(self):
        from quickscale_cli.utils import _docker_evidence

        assert _docker_evidence._backend_service(self._identity("{}")) is None
        assert (
            _docker_evidence._postgres_service(
                self._identity('{"services": {"db": {"image": "mysql"}}}'), "db"
            )
            is None
        )
        assert (
            _docker_evidence._postgres_service(
                self._identity('{"services": {"db": {"image": 1}}}'), "db"
            )
            is None
        )
        assert (
            _docker_evidence._postgres_service(self._identity('{"services": {}}'), "db")
            is None
        )

    def test_database_url_rejections(self):
        from quickscale_cli.utils import _docker_evidence

        no_backend = self._identity('{"services": {}}')
        assert _docker_evidence._database_url(no_backend) is None

        def _identity_with_url(url: str):
            return self._identity(
                json.dumps(
                    {"services": {"backend": {"environment": {"DATABASE_URL": url}}}}
                )
            )

        assert (
            _docker_evidence._database_url(_identity_with_url("mysql://a@b/c")) is None
        )
        assert (
            _docker_evidence._database_url(_identity_with_url("postgresql://db/c"))
            is None
        )
        assert (
            _docker_evidence._database_url(_identity_with_url("postgresql://u@db/"))
            is None
        )
        assert (
            _docker_evidence._database_url(_identity_with_url("postgresql://u@db/a/b"))
            is None
        )
        assert _docker_evidence._database_url(
            _identity_with_url("postgresql://u:p@db:5432/test87")
        ) == {"host": "db", "database": "test87", "user": "u"}

    def test_database_storage_volume_rejections(self):
        from quickscale_cli.utils import _docker_evidence

        volumes = {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")}
        no_mounts = self._identity('{"services": {"db": {}}}', volumes)
        assert _docker_evidence._database_storage_volume(no_mounts, "db") is None
        wrong_type = self._identity(
            '{"services": {"db": {"volumes": [{"type": "bind", "source": "x"}]}}}',
            volumes,
        )
        assert _docker_evidence._database_storage_volume(wrong_type, "db") is None
        two_volumes = self._identity(
            json.dumps(
                {
                    "services": {
                        "db": {
                            "volumes": [
                                {"type": "volume", "source": "postgres_data"},
                                {"type": "volume", "source": "postgres_data"},
                            ]
                        }
                    }
                }
            ),
            volumes,
        )
        assert _docker_evidence._database_storage_volume(two_volumes, "db") is None

    def test_running_service_container_rejects_ambiguous_answers(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity("{}")
        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 0, "", ""),
        )
        assert _docker_evidence._running_service_container(identity, "db") is None
        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 0, "a\nb\n", ""),
        )
        assert _docker_evidence._running_service_container(identity, "db") is None

    def test_capture_database_rejects_unresolved_target(self):
        from quickscale_cli.utils import _docker_evidence

        assert _docker_evidence.capture_database(self._identity("{}")) is None

    def test_probe_rejects_missing_sentinels(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 0, "QSDATABASE=x\n", ""),
        )
        assert _docker_evidence._probe_django_database("backend") is None
        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess(
                [], 0, "QSDATABASE=x\nQSUSER=u\nQSSYSTEM=not-a-number\n", ""
            ),
        )
        assert _docker_evidence._probe_django_database("backend") is None

    def test_build_evidence_refusals(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        no_digest = ComposeIdentity("test87", Path("/project"), {}, {}, "", "{}")
        assert (
            _docker_evidence.build_evidence(
                no_digest, environment={}, include_database=False
            )
            is None
        )
        good_identity = self._identity("{}")
        monkeypatch.setattr(_docker_evidence, "daemon_identity", lambda: "daemon")
        monkeypatch.setattr(_docker_evidence, "capture_volumes", lambda i: None)
        assert (
            _docker_evidence.build_evidence(
                good_identity, environment={}, include_database=False
            )
            is None
        )
        monkeypatch.setattr(_docker_evidence, "capture_volumes", lambda i: [])
        monkeypatch.setattr(_docker_evidence, "capture_database", lambda i: None)
        assert (
            _docker_evidence.build_evidence(
                good_identity, environment={}, include_database=True
            )
            is None
        )

    def test_verify_evidence_refuses_an_unresolved_model(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(
            _docker_evidence, "resolve_compose_identity", lambda *a, **k: None
        )
        check = _docker_evidence.verify_evidence(
            _db_evidence(), Path("/project"), require_database=False
        )
        assert check.ok is False
        assert "cannot be resolved" in (check.reason or "")

    def test_child_environment_helpers(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        child = {}
        _docker_evidence.carry_census_environment(
            child, {"QS_RESOURCE_PREFIX": "run-a", "OTHER": "x"}
        )
        assert child == {"QS_RESOURCE_PREFIX": "run-a"}
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "explicit")
        _docker_evidence.mark_generated_prefix(child)
        assert "_QS_GENERATED_RESOURCE_PREFIX" not in child
        _docker_evidence.pin_census_digest(child, "digest")
        assert child["_QS_COMPOSE_CONFIG_DIGEST"] == "digest"
        _docker_evidence.pin_census_digest(child, None)
        assert "_QS_COMPOSE_CONFIG_DIGEST" not in child


class TestDockerEvidenceBranchCoverage:
    """Additional refusal branches behind the evidence decision points."""

    def _identity(self, config_json: str, volumes=None):
        return ComposeIdentity(
            "test87", Path("/project"), {}, volumes or {}, "digest", config_json
        )

    def test_evidence_environment_must_be_an_object(self):
        from quickscale_cli.utils import _docker_evidence

        with pytest.raises(ValueError, match="must be a JSON object"):
            _docker_evidence.evidence_from_environment(
                {_docker_evidence.DOCKER_EVIDENCE_ENV_VAR: "[]"}
            )

    def test_capture_volumes_rejects_label_and_identity_shapes(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity("{}", {"data": ComposeVolumeIdentity("test87_data")})
        monkeypatch.setattr(
            _docker_evidence,
            "_volume_observation",
            lambda name: _docker_evidence.VolumeObservation("present", {"Name": name}),
        )
        assert _docker_evidence.capture_volumes(identity) is None
        monkeypatch.setattr(
            _docker_evidence,
            "_volume_observation",
            lambda name: _docker_evidence.VolumeObservation(
                "present",
                {
                    "Name": name,
                    "Labels": {
                        "com.docker.compose.project": "test87",
                        "com.docker.compose.volume": "data",
                    },
                    "CreatedAt": "",
                    "Driver": "local",
                },
            ),
        )
        assert _docker_evidence.capture_volumes(identity) is None

    def test_compose_service_and_postgres_refusals(self):
        from quickscale_cli.utils import _docker_evidence

        assert (
            _docker_evidence._service_environment(self._identity("not-json"), "backend")
            == {}
        )
        identity = self._identity(
            json.dumps({"services": {"db": {"image": "mysql:8"}}})
        )
        assert _docker_evidence._postgres_service(identity, "db") is None
        assert _docker_evidence._postgres_service(identity, "missing") is None

    def test_database_url_rejects_malformed_values(self):
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity(
            json.dumps(
                {
                    "services": {
                        "backend": {"environment": {"DATABASE_URL": "http://[::1"}}
                    }
                }
            )
        )
        assert _docker_evidence._database_url(identity) is None

    def test_storage_volume_refuses_invalid_service_payloads(self):
        from quickscale_cli.utils import _docker_evidence

        assert (
            _docker_evidence._database_storage_volume(self._identity("not-json"), "db")
            is None
        )
        assert (
            _docker_evidence._database_storage_volume(
                self._identity('{"services": {"db": "bad"}}'), "db"
            )
            is None
        )
        assert (
            _docker_evidence._database_storage_volume(
                self._identity('{"services": {"db": {"volumes": "bad"}}}'), "db"
            )
            is None
        )

    def test_container_mounts_refuses_bad_payloads(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 1, "", ""),
        )
        assert (
            _docker_evidence._container_mounts_volume(
                "backend", "vol", "/var/lib/postgresql"
            )
            is False
        )
        payloads = iter(
            [
                "not-json",
                json.dumps([]),
                json.dumps([1]),
                json.dumps([{"Name": "/other", "Mounts": []}]),
                json.dumps([{"Name": "/backend", "Mounts": "bad"}]),
            ]
        )
        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 0, next(payloads), ""),
        )
        for _ in range(5):
            assert (
                _docker_evidence._container_mounts_volume(
                    "backend", "vol", "/var/lib/postgresql"
                )
                is False
            )

    def test_capture_database_refuses_a_non_service_host(self):
        from quickscale_cli.utils import _docker_evidence

        identity = self._identity(
            json.dumps(
                {
                    "services": {
                        "backend": {
                            "environment": {
                                "DATABASE_URL": "postgresql://u:p@elsewhere:5432/db"
                            }
                        }
                    }
                }
            )
        )
        assert _docker_evidence.capture_database(identity) is None

    def test_probe_rejects_a_failed_query(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.setattr(
            _docker_evidence,
            "_run_docker",
            lambda *a, **k: subprocess.CompletedProcess([], 1, "", ""),
        )
        assert _docker_evidence._probe_django_database("backend") is None

    def test_verify_compose_and_database_refusals(self, monkeypatch):
        from quickscale_cli.utils import _docker_evidence

        identity = _db_identity()
        evidence = _db_evidence()
        monkeypatch.setattr(_docker_evidence, "daemon_identity", lambda: None)
        assert (
            _docker_evidence._verify_compose_and_daemon(evidence, identity)
            == "the Docker daemon cannot be queried"
        )
        monkeypatch.setattr(_docker_evidence, "daemon_identity", lambda: "other")
        assert "daemon changed" in (
            _docker_evidence._verify_compose_and_daemon(evidence, identity) or ""
        )
        evidence["database"] = None
        assert (
            _docker_evidence._verify_database(evidence, identity)
            == "no database evidence is recorded for this apply"
        )


def test_database_probe_must_match_the_declared_url(tmp_path, monkeypatch):
    """A live connection to another database in the same cluster is refused."""
    from quickscale_cli.utils import _docker_evidence

    docker = _EvidenceDocker(
        database_probe="QSDATABASE=other\nQSUSER=postgres\nQSSYSTEM=7412345678901234567\n"
    )
    monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
    monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

    assert _docker_evidence.capture_database(_db_identity()) is None


def test_changed_database_oid_is_refused(monkeypatch):
    """A database recreated in the same cluster is refused."""
    from quickscale_cli.utils import _docker_evidence

    docker = _EvidenceDocker()
    monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
    monkeypatch.setattr(
        _docker_evidence, "resolve_compose_identity", lambda *a, **k: _db_identity()
    )
    evidence = _db_evidence()
    evidence["database"]["database_oid"] = "0"  # type: ignore[index]

    check = _docker_evidence.verify_evidence(
        evidence, Path("/project"), require_database=True
    )

    assert check.ok is False
    assert "database target changed" in (check.reason or "")


def test_manage_uses_the_verified_backend_container_id(monkeypatch):
    """The migration child execs the verified immutable container, not a new name."""
    from quickscale_cli.commands import development_commands
    from quickscale_cli.utils import _docker_evidence

    monkeypatch.setenv(
        _docker_evidence.DOCKER_EVIDENCE_ENV_VAR,
        _docker_evidence.serialize_evidence(_db_evidence()),
    )
    monkeypatch.setattr(development_commands, "_resolve_manage_identity", lambda: None)

    assert development_commands._manage_backend_container() == "id-test87_backend"


def test_shadow_bind_at_data_directory_is_refused(monkeypatch):
    """A nested bind mount cannot masquerade as the owned database volume."""
    from quickscale_cli.utils import _docker_evidence

    docker = _EvidenceDocker(
        volume_mounts=[
            {
                "Type": "volume",
                "Name": "test87_postgres_data",
                "Destination": "/var/lib/postgresql",
            },
            {
                "Type": "bind",
                "Name": "",
                "Destination": "/var/lib/postgresql/18/docker",
            },
        ]
    )
    monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
    monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

    assert _docker_evidence.capture_database(_db_identity()) is None


class TestDownOwnerRetirement:
    """Volume teardown retires only the target removed on the recorded daemon."""

    def _run_down(
        self,
        tmp_path,
        monkeypatch,
        *,
        daemon: str,
        removed: list[str] | None = None,
        failed: list[str] | None = None,
        expect_success: bool = True,
    ):
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        identity = ComposeIdentity(
            "test87",
            tmp_path,
            {},
            {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")},
            "",
            '{"name": "test87", "services": {}}',
        )
        monkeypatch.setattr(_docker_evidence, "daemon_identity", lambda: daemon)
        monkeypatch.setattr(
            development_commands._development_identity,
            "daemon_identity",
            lambda: daemon,
        )
        with (
            patch.object(
                development_commands, "_validate_project_and_docker", lambda: True
            ),
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_backend_compose_environment", lambda *a, **k: {}
            ),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(
                development_commands, "backend_host_port", lambda *a, **k: None
            ),
            patch.object(
                development_commands,
                "find_stale_project_volumes",
                lambda *a, **k: [("postgres_data", "test87_postgres_data")],
            ),
            patch.object(
                development_commands,
                "remove_volumes",
                return_value=(
                    removed if removed is not None else ["test87_postgres_data"],
                    failed if failed is not None else [],
                ),
            ),
            patch.object(
                development_commands.subprocess,
                "run",
                Mock(return_value=Mock(returncode=0)),
            ),
            patch.object(
                development_commands, "wait_for_port_release", lambda *a, **k: True
            ),
        ):
            result = CliRunner().invoke(development_commands.down, ["--volumes"])
        if expect_success:
            assert result.exit_code == 0, result.output
        return result

    def test_down_volumes_censuses_inside_the_namespace_lock(
        self, tmp_path, monkeypatch
    ):
        """The teardown census belongs to the locked interval."""
        import threading

        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import first_start_lock

        monkeypatch.chdir(tmp_path)
        identity = ComposeIdentity(
            "test87",
            tmp_path,
            {},
            {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")},
            "",
            '{"name": "test87", "services": {}}',
        )
        censused = threading.Event()
        result: list[object] = []

        def census(*args, **kwargs):
            censused.set()
            return []

        with (
            patch.object(
                development_commands, "_validate_project_and_docker", lambda: True
            ),
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_backend_compose_environment", lambda *a, **k: {}
            ),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(
                development_commands, "backend_host_port", lambda *a, **k: None
            ),
            patch.object(development_commands, "find_stale_project_volumes", census),
            patch.object(
                development_commands.subprocess,
                "run",
                Mock(return_value=Mock(returncode=0)),
            ),
            patch.object(
                development_commands, "wait_for_port_release", lambda *a, **k: True
            ),
        ):
            with first_start_lock("test87"):
                thread = threading.Thread(
                    target=lambda: result.append(
                        CliRunner().invoke(development_commands.down, ["--volumes"])
                    )
                )
                thread.start()
                assert censused.wait(0.2) is False
            thread.join(timeout=5)

        assert censused.is_set()
        assert result and result[0].exit_code == 0

    def test_interrupted_teardown_leaves_a_settlement_marker(
        self, tmp_path, monkeypatch
    ):
        """A killed volume teardown blocks competing startup until settled."""
        from unittest.mock import Mock, patch

        import pytest
        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import (
            NamespaceBusy,
            first_start_lock,
            pending_settlement,
        )

        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            development_commands._development_identity,
            "daemon_identity",
            lambda: "daemon-id",
        )
        identity = ComposeIdentity(
            "test87",
            tmp_path,
            {},
            {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")},
            "",
            '{"name": "test87", "services": {}}',
        )
        with (
            patch.object(
                development_commands, "_validate_project_and_docker", lambda: True
            ),
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_backend_compose_environment", lambda *a, **k: {}
            ),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(
                development_commands, "backend_host_port", lambda *a, **k: None
            ),
            patch.object(
                development_commands,
                "find_stale_project_volumes",
                lambda *a, **k: [("postgres_data", "test87_postgres_data")],
            ),
            patch.object(development_commands, "remove_volumes", Mock()),
            patch.object(
                development_commands.subprocess,
                "run",
                Mock(side_effect=KeyboardInterrupt),
            ),
        ):
            result = CliRunner().invoke(development_commands.down, ["--volumes"])

        assert result.exit_code == 130
        assert pending_settlement("test87") is not None
        with pytest.raises(NamespaceBusy) as caught:
            with first_start_lock("test87"):
                pass
        assert "volume teardown" in str(caught.value)

    def test_down_volumes_refuses_while_an_apply_is_pending(
        self, tmp_path, monkeypatch
    ):
        """A pending apply marker excludes the teardown dispatch itself."""
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils._compose_start_lock import _namespace_path

        monkeypatch.chdir(tmp_path)
        _namespace_path("test87").with_suffix(".pending").write_text("")
        identity = ComposeIdentity(
            "test87",
            tmp_path,
            {},
            {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")},
            "",
            '{"name": "test87", "services": {}}',
        )
        run = Mock(return_value=Mock(returncode=0))
        remove = Mock(return_value=(["test87_postgres_data"], []))
        with (
            patch.object(
                development_commands, "_validate_project_and_docker", lambda: True
            ),
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_backend_compose_environment", lambda *a, **k: {}
            ),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(
                development_commands, "backend_host_port", lambda *a, **k: None
            ),
            patch.object(
                development_commands,
                "find_stale_project_volumes",
                lambda *a, **k: [("postgres_data", "test87_postgres_data")],
            ),
            patch.object(development_commands, "remove_volumes", remove),
            patch.object(development_commands.subprocess, "run", run),
        ):
            result = CliRunner().invoke(development_commands.down, ["--volumes"])

        assert result.exit_code == 1
        assert "may still be changing Docker" in result.output
        assert not any(
            call.args[0][:2] == ["docker", "compose"] for call in run.call_args_list
        )
        remove.assert_not_called()

    def test_down_volumes_keeps_a_record_from_another_daemon(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
        )

        monkeypatch.chdir(tmp_path)
        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )
        before = _owner_path("test87").read_bytes()

        self._run_down(tmp_path, monkeypatch, daemon="daemon-b")

        assert _owner_path("test87").read_bytes() == before

    def test_down_volumes_clears_the_record_on_the_recorded_daemon(
        self, tmp_path, monkeypatch
    ):
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        monkeypatch.chdir(tmp_path)
        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )

        self._run_down(tmp_path, monkeypatch, daemon="daemon-a")

        assert namespace_owner_database("test87") is None

    def test_down_volumes_retires_the_recorded_target_despite_a_failed_peer(
        self, tmp_path, monkeypatch
    ):
        """A confirmed PostgreSQL removal retires it even if a peer fails."""
        from quickscale_cli.utils._compose_start_lock import (
            claim_namespace_owner,
            namespace_owner_database,
        )

        monkeypatch.chdir(tmp_path)
        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )

        result = self._run_down(
            tmp_path,
            monkeypatch,
            daemon="daemon-a",
            removed=["test87_postgres_data"],
            failed=["test87_media_volume"],
            expect_success=False,
        )

        assert result.exit_code == 1
        assert "Could not remove" in result.output
        assert namespace_owner_database("test87") is None


class TestDownSettlementOnUncertainRemoval:
    """A teardown keeps settlement evidence while Docker's outcome is unknown."""

    def _invoke_down(self, tmp_path, monkeypatch, *, remove):
        from unittest.mock import Mock, patch

        from click.testing import CliRunner

        from quickscale_cli.commands import development_commands
        from quickscale_cli.utils import _docker_evidence

        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            development_commands._development_identity,
            "daemon_identity",
            lambda: "daemon-a",
        )
        monkeypatch.setattr(_docker_evidence, "daemon_identity", lambda: "daemon-a")
        identity = ComposeIdentity(
            "test87",
            tmp_path,
            {},
            {"postgres_data": ComposeVolumeIdentity("test87_postgres_data")},
            "",
            '{"name": "test87", "services": {}}',
        )
        with (
            patch.object(
                development_commands, "_validate_project_and_docker", lambda: True
            ),
            patch.object(
                development_commands,
                "_require_docker_compose_command",
                lambda: ["docker", "compose"],
            ),
            patch.object(
                development_commands, "_backend_compose_environment", lambda *a, **k: {}
            ),
            patch.object(
                development_commands,
                "resolve_compose_identity",
                lambda *a, **k: identity,
            ),
            patch.object(
                development_commands, "backend_host_port", lambda *a, **k: None
            ),
            patch.object(
                development_commands,
                "find_stale_project_volumes",
                lambda *a, **k: [("postgres_data", "test87_postgres_data")],
            ),
            patch.object(development_commands, "remove_volumes", remove),
            patch.object(
                development_commands.subprocess,
                "run",
                Mock(return_value=Mock(returncode=0)),
            ),
            patch.object(
                development_commands, "wait_for_port_release", lambda *a, **k: True
            ),
            patch.object(
                development_commands._development_identity,
                "retire_removed_owner_target",
            ) as retire,
        ):
            result = CliRunner().invoke(development_commands.down, ["--volumes"])
        return result, retire

    def test_uncertain_removal_keeps_the_marker_and_refuses_startup(
        self, tmp_path, monkeypatch
    ):
        """A timed-out removal is not settlement: keep evidence and refuse a start."""
        from unittest.mock import Mock

        from quickscale_cli.utils._compose_start_lock import (
            NamespaceBusy,
            _owner_path,
            claim_namespace_owner,
            first_start_lock,
            pending_settlement,
        )

        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )
        before = _owner_path("test87").read_bytes()
        remove = Mock(
            side_effect=VolumeRemovalUncertain(
                removed=[],
                failed=[],
                uncertain=["test87_postgres_data"],
            )
        )

        result, retire = self._invoke_down(tmp_path, monkeypatch, remove=remove)

        assert result.exit_code == 1
        assert "Docker did not confirm the removal outcome" in result.output
        assert "test87_postgres_data" in result.output
        assert "volume teardown" in result.output
        assert ".pending" in result.output
        assert pending_settlement("test87") is not None
        assert _owner_path("test87").read_bytes() == before
        retire.assert_not_called()
        with pytest.raises(NamespaceBusy) as caught:
            with first_start_lock("test87"):
                pass
        assert "volume teardown" in str(caught.value)

    def test_confirmed_removal_failure_clears_the_marker(self, tmp_path, monkeypatch):
        """A Docker rejection is a known outcome, so the marker is cleared."""
        from unittest.mock import Mock

        from quickscale_cli.utils._compose_start_lock import (
            _owner_path,
            claim_namespace_owner,
            pending_settlement,
        )

        claim_namespace_owner(
            "test87",
            tmp_path,
            database=_db_evidence()["database"],
            daemon="daemon-a",
        )
        before = _owner_path("test87").read_bytes()
        remove = Mock(return_value=([], ["test87_postgres_data"]))

        result, retire = self._invoke_down(tmp_path, monkeypatch, remove=remove)

        assert result.exit_code == 1
        assert "Could not remove" in result.output
        assert pending_settlement("test87") is None
        assert _owner_path("test87").read_bytes() == before
        retire.assert_called_once()

    def test_uncertain_removal_still_reports_earlier_removals(
        self, tmp_path, monkeypatch
    ):
        """Successful removals before an uncertain one stay visible to the operator."""
        from unittest.mock import Mock

        from quickscale_cli.utils._compose_start_lock import pending_settlement

        remove = Mock(
            side_effect=VolumeRemovalUncertain(
                removed=["test87_other_data"],
                failed=[],
                uncertain=["test87_postgres_data"],
            )
        )

        result, _retire = self._invoke_down(tmp_path, monkeypatch, remove=remove)

        assert result.exit_code == 1
        assert "Removed volume: test87_other_data" in result.output
        assert "test87_postgres_data" in result.output
        assert pending_settlement("test87") is not None


def test_first_start_lock_serializes_threads():
    """Two same-namespace first starts cannot enter the critical section."""
    import threading
    import time

    from quickscale_cli.utils._compose_start_lock import first_start_lock

    active: list[int] = []
    overlaps: list[int] = []

    def _worker() -> None:
        with first_start_lock("test87-same-name"):
            active.append(1)
            if len(active) > 1:
                overlaps.append(1)
            time.sleep(0.05)
            active.pop()

    threads = [threading.Thread(target=_worker) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert overlaps == []
