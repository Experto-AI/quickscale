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
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._should_check_stale_volumes",
            lambda ctx: True,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._preflight_stale_docker_volumes",
            lambda *args, **kwargs: preflight,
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
        assert carried is preflight

    def test_migration_step_forwards_the_census_preflight(self, tmp_path, monkeypatch):
        from unittest.mock import Mock

        from quickscale_cli.commands import _steps
        from quickscale_cli.commands._runtime import StaleVolumePreflight

        calls: dict[str, object] = {}

        def _migrate(path, **kwargs):
            calls["path"] = path
            calls.update(kwargs)
            return True

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._run_migrations_in_docker",
            _migrate,
        )
        preflight = StaleVolumePreflight(
            True,
            _identity(),
            "census-digest",
            {"QS_RESOURCE_PREFIX": "run-a"},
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
            "compose_fingerprint": "census-digest",
            "compose_environment": {"QS_RESOURCE_PREFIX": "run-a"},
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
