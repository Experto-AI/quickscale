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

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest


from quickscale_cli.utils.docker_utils import (
    ComposeIdentity,
    ComposeServiceIdentity,
    ComposeVolumeIdentity,
    find_stale_project_volumes,
    list_project_volumes,
    remove_volumes,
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
            return subprocess.CompletedProcess(cmd, code, stdout="", stderr="in use")

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _run)
        removed, failed = remove_volumes(
            "test87",
            [("first", "ok_volume"), ("second", "busy_volume")],
        )
        assert removed == ["ok_volume"]
        assert failed == ["busy_volume"]

    def test_docker_failure_counts_as_failed(self, monkeypatch):
        self._owned(monkeypatch, [("first", "stuck_volume")])

        def _boom(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="docker", timeout=30)

        monkeypatch.setattr("quickscale_cli.utils.docker_utils.subprocess.run", _boom)
        removed, failed = remove_volumes("test87", [("first", "stuck_volume")])
        assert removed == []
        assert failed == ["stuck_volume"]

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
            "quickscale_cli.commands._development_up_errors.find_stale_project_volumes",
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
            "quickscale_cli.commands._development_up_errors.find_stale_project_volumes",
            lambda *args, **kwargs: None,
        )

        _show_inconsistent_migration_history_help()
        output = capsys.readouterr().err

        assert "Could not inspect" in output
        assert "quickscale down --volumes" in output
        assert "docker volume rm" not in output
        assert "<project>_postgres_data" not in output


class TestApplyStaleVolumePreflight:
    """`quickscale apply` refuses to start a new project on an old database."""

    def _patch_apply(self, monkeypatch, stale, removed=None, failed=None):
        # The suite-wide destructive-confirm bypass would skip the prompt.
        monkeypatch.setattr(
            "quickscale_cli.commands._types._AF5_DESTRUCTIVE_CONFIRM_BYPASS", False
        )
        self.identity = _identity()
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: self.identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda path, *, identity=None: stale,
        )
        self.compose_down_calls = []
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.compose_down",
            lambda path, *, identity=None, environment=None: (
                self.compose_down_calls.append((path, identity)) or True
            ),
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.remove_volumes",
            lambda project_name, pairs: (
                removed if removed is not None else [name for _, name in pairs],
                failed or [],
            ),
        )

    def test_bypass_mode_warns_without_prompting(self, tmp_path, monkeypatch, capsys):
        """Non-interactive test mode reports the leftovers but never deletes."""
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(monkeypatch, [("postgres_data", "test87_postgres_data")])
        monkeypatch.setattr(
            "quickscale_cli.commands._types._AF5_DESTRUCTIVE_CONFIRM_BYPASS", True
        )

        def _no_prompt(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("bypass mode must not prompt")

        monkeypatch.setattr(click, "confirm", _no_prompt)

        assert _preflight_stale_docker_volumes(tmp_path).safe is True
        assert "Leftover Docker volumes" in capsys.readouterr().out

    def test_unresolved_identity_refuses_startup(self, tmp_path, monkeypatch, capsys):
        """A project with a Compose file cannot start without a resolved census."""
        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        project = _project(tmp_path)
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._types._AF5_DESTRUCTIVE_CONFIRM_BYPASS", False
        )

        assert _preflight_stale_docker_volumes(project).safe is False
        captured = capsys.readouterr()
        assert "Could not resolve" in captured.err + captured.out

    def test_input_drift_during_confirmation_stops_before_removal(
        self, tmp_path, monkeypatch, capsys
    ):
        """A changed model cannot remove volumes it did not census."""
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(monkeypatch, [("postgres_data", "test87_postgres_data")])
        identities = iter(
            [
                _identity(),
                ComposeIdentity(
                    "test87",
                    Path("/project"),
                    {"backend": ComposeServiceIdentity("backend", "x")},
                    {},
                    "changed-digest",
                ),
            ]
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: next(identities),
        )
        monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: True)

        assert _preflight_stale_docker_volumes(tmp_path).safe is False
        assert "Compose inputs changed" in capsys.readouterr().err
        assert self.compose_down_calls == []

    def test_failed_census_refuses_startup(self, tmp_path, monkeypatch, capsys):
        """A failed volume query is not an empty census."""
        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(monkeypatch, None)
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda path, *, identity=None: None,
        )

        assert _preflight_stale_docker_volumes(tmp_path).safe is False
        assert "Could not inspect" in capsys.readouterr().err + capsys.readouterr().out

    def test_census_uses_the_startup_environment(self, tmp_path, monkeypatch, capsys):
        """The census resolves Compose with the same environment startup uses."""
        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        environment = {"QS_RESOURCE_PREFIX": "run-a", "PORT": "8123"}
        seen: list[dict[str, str]] = []
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: environment,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: (
                seen.append(dict(kwargs.get("environment") or {})) or _identity()
            ),
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda path, *, identity=None: [],
        )

        assert _preflight_stale_docker_volumes(tmp_path).safe is True
        assert seen == [environment]

    def test_clean_machine_passes_silently(self, tmp_path, monkeypatch, capsys):
        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(monkeypatch, [])
        assert _preflight_stale_docker_volumes(tmp_path).safe is True
        assert capsys.readouterr().out == ""

    def test_removes_volumes_when_confirmed(self, tmp_path, monkeypatch, capsys):
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(monkeypatch, [("postgres_data", "test87_postgres_data")])
        monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: True)

        assert _preflight_stale_docker_volumes(tmp_path).safe is True
        output = capsys.readouterr().out
        assert "Leftover Docker volumes" in output
        assert "Removed volume: test87_postgres_data" in output

    def test_declining_stops_the_apply_with_instructions(
        self, tmp_path, monkeypatch, capsys
    ):
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(
            monkeypatch,
            [
                ("postgres_data", "test87_postgres_data"),
                ("media", "test87_media_volume"),
            ],
        )
        monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: False)

        assert _preflight_stale_docker_volumes(tmp_path).safe is False
        output = capsys.readouterr().out
        assert "InconsistentMigrationHistory" in output
        assert "quickscale down --volumes" in output
        assert "docker volume rm" not in output

    def test_failed_removal_stops_the_apply(self, tmp_path, monkeypatch, capsys):
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        self._patch_apply(
            monkeypatch,
            [("postgres_data", "test87_postgres_data")],
            removed=[],
            failed=["test87_postgres_data"],
        )
        monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: True)

        assert _preflight_stale_docker_volumes(tmp_path).safe is False
        captured = capsys.readouterr()
        assert "Could not remove" in captured.out + captured.err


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
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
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
            "quickscale_cli.commands._runtime._docker_utils.resolve_compose_identity",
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
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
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
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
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
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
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
            "quickscale_cli.commands._runtime._should_check_stale_volumes",
            lambda ctx: True,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._preflight_stale_docker_volumes",
            lambda *args, **kwargs: preflight,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
            lambda identity: None,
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
        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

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
            lambda *args, **kwargs: environment,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
            lambda *args, **kwargs: _identity(),
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.find_stale_project_volumes",
            lambda path, *, identity=None: [],
        )

        try:
            assert _preflight_stale_docker_volumes(tmp_path).safe is True
            assert {key: os.environ.get(key) for key in keys} == original
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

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
            "quickscale_cli.commands._runtime._docker_utils.resolve_compose_identity",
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
            "quickscale_cli.commands._runtime._docker_utils.build_backend_compose_environment",
            lambda *args, **kwargs: {"QS_RESOURCE_PREFIX": "generated-prefix"},
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._docker_utils.resolve_compose_identity",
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
            "quickscale_cli.commands._runtime._docker_utils.resolve_compose_identity",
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


class TestStaleVolumeCheckScope:
    """Which applies run the stale-volume preflight."""

    def _ctx(self, *, had_existing_state: bool, existing_state):
        from quickscale_cli.commands._runtime import _should_check_stale_volumes

        class _Ctx:
            pass

        ctx = _Ctx()
        ctx.had_existing_state = had_existing_state
        ctx.existing_state = existing_state
        return _should_check_stale_volumes(ctx)

    def test_new_project_is_checked(self):
        assert self._ctx(had_existing_state=False, existing_state=None) is True

    def test_resumed_new_project_is_still_checked(self):
        """A recovery ledger populates existing_state but is not a real project state."""
        assert self._ctx(had_existing_state=False, existing_state=object()) is True

    def test_established_project_is_never_checked(self):
        """An existing project's volumes hold real data and must be left alone."""
        assert self._ctx(had_existing_state=True, existing_state=object()) is False


class TestComposeDown:
    """Releasing containers that hold the leftover volumes."""

    def test_preflight_releases_containers_before_removing(
        self, tmp_path, monkeypatch, capsys
    ):
        """`docker compose down` runs first, or removal fails on in-use volumes."""
        import click

        from quickscale_cli.commands._runtime import _preflight_stale_docker_volumes

        helper = TestApplyStaleVolumePreflight()
        helper._patch_apply(monkeypatch, [("postgres_data", "test87_postgres_data")])
        monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: True)

        assert _preflight_stale_docker_volumes(tmp_path).safe is True
        assert helper.compose_down_calls == [(tmp_path, helper.identity)]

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
            "data_directory": "/var/lib/postgresql/data",
        },
        "environment": {},
    }


def _db_identity(
    *,
    digest: str = "digest",
    volumes: dict[str, ComposeVolumeIdentity] | None = None,
    database_url: str = "postgresql://postgres:postgres@db:5432/test87",
) -> ComposeIdentity:
    """Return a Compose identity that declares one PostgreSQL service."""
    if volumes is None:
        volumes = {
            "postgres_data": ComposeVolumeIdentity("test87_postgres_data"),
        }
    model = json.dumps(
        {
            "name": "test87",
            "services": {
                "db": {
                    "image": "postgres:18-alpine",
                    "container_name": "test87_db",
                    "volumes": [
                        {
                            "type": "volume",
                            "source": "postgres_data",
                            "target": "/var/lib/postgresql",
                        }
                    ],
                },
                "backend": {
                    "image": "app",
                    "container_name": "test87_backend",
                    "environment": {"DATABASE_URL": database_url},
                },
            },
            "volumes": {"postgres_data": {"name": "test87_postgres_data"}},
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
        database_probe: str = (
            "QSDATABASE=test87\nQSUSER=postgres\n"
            "QSSYSTEM=7412345678901234567\nQSDBOID=16384\n"
            "QSSERVER=172.18.0.2\nQSDATADIR=/var/lib/postgresql/data\n"
        ),
        database_returncode: int = 0,
        volume_created_at: str = "2026-11-25T00:00:00Z",
        volume_mounts: list[dict[str, str]] | None = None,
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
        self.database_probe = database_probe
        self.database_returncode = database_returncode
        self.volume_created_at = volume_created_at
        self.volume_mounts = volume_mounts
        self.calls: list[list[str]] = []

    def run(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[:2] == ["docker", "info"]:
            return subprocess.CompletedProcess(
                cmd, 0 if self.daemon_id else 1, stdout=self.daemon_id, stderr=""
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
                    }
                ),
                stderr="",
            )
        if cmd[:2] == ["docker", "ps"]:
            for service, names in self.containers.items():
                if f"label=com.docker.compose.service={service}" in cmd:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout="\n".join(names), stderr=""
                    )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["docker", "exec"]:
            return subprocess.CompletedProcess(
                cmd,
                self.database_returncode,
                stdout=self.database_probe,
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
            "data_directory": "/var/lib/postgresql/data",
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

        docker = _EvidenceDocker(volumes={})
        monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)

        assert _docker_evidence.first_start_volume_conflict(_db_identity()) is None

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
            "quickscale_cli.commands._runtime._docker_utils.resolve_compose_identity",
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
            "quickscale_cli.utils.docker_utils.resolve_compose_identity",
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


def test_discarded_first_provision_refuses_existing_volumes(tmp_path, monkeypatch):
    """A discard does not treat an interrupted first start's volumes as deletable."""
    from quickscale_cli.commands import _steps
    from quickscale_cli.commands._runtime import StaleVolumePreflight

    monkeypatch.setattr(
        "quickscale_cli.commands._runtime._should_check_stale_volumes",
        lambda ctx: True,
    )
    census = Mock()
    monkeypatch.setattr(
        "quickscale_cli.commands._runtime._preflight_stale_docker_volumes", census
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._steps_docker._resolve_startup_identity",
        lambda ctx: StaleVolumePreflight(True, _identity(), "digest", {}),
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
        lambda identity: "volume 'test87_postgres_data' already exists",
    )
    start = Mock()
    monkeypatch.setattr("quickscale_cli.commands._runtime._start_docker", start)
    ctx = Mock(output_path=tmp_path)
    ctx.discard_recovery = True
    ctx.had_existing_state = True

    with pytest.raises(Exception):
        _steps._run_docker_startup_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="tree",
            should_auto_start_docker=True,
            verbose_docker=False,
            should_run=lambda order: True,
            checkpoint_step=Mock(),
            first_provision=True,
            discarded=True,
        )

    census.assert_not_called()
    start.assert_not_called()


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
                "Destination": "/var/lib/postgresql/data",
            },
        ]
    )
    monkeypatch.setattr(_docker_evidence.subprocess, "run", docker.run)
    monkeypatch.setattr(_docker_evidence, "_DATABASE_PROBE_DELAY", 0)

    assert _docker_evidence.capture_database(_db_identity()) is None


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
