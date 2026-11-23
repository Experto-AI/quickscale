"""Tests for project_manager module."""

from unittest.mock import patch

import pytest

from quickscale_cli.utils.docker_utils import (
    ComposeIdentity,
    ComposeServiceIdentity,
)
from quickscale_cli.utils.project_manager import (
    ProjectContainerNotFoundError,
    get_db_container_name,
    get_project_state,
    get_backend_container_name,
    is_in_quickscale_project,
)


class TestIsInQuickscaleProject:
    """Tests for is_in_quickscale_project function."""

    def test_in_project_directory(self, tmp_path, monkeypatch):
        """Test when in a QuickScale project directory."""
        monkeypatch.chdir(tmp_path)
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("version: '3'")

        assert is_in_quickscale_project() is True

    def test_not_in_project_directory(self, tmp_path, monkeypatch):
        """Test when not in a QuickScale project directory."""
        monkeypatch.chdir(tmp_path)

        assert is_in_quickscale_project() is False


class TestGetProjectState:
    """Tests for get_project_state function."""

    def test_get_state_in_project(self, tmp_path, monkeypatch):
        """Test getting project state when in a project."""
        monkeypatch.chdir(tmp_path)
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("version: '3'")

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = ["myproject-backend-1", "myproject-db-1"]

            state = get_project_state()

            assert state["has_project"] is True
            assert state["project_dir"] == tmp_path
            assert state["project_name"] == tmp_path.name
            assert "myproject-backend-1" in state["containers"]

    def test_get_state_not_in_project(self, tmp_path, monkeypatch):
        """Test getting project state when not in a project."""
        monkeypatch.chdir(tmp_path)

        state = get_project_state()

        assert state["has_project"] is False
        assert state["project_dir"] is None
        assert state["project_name"] is None
        assert state["containers"] == []

    def test_get_state_with_os_error(self):
        """Test getting project state when Path.cwd() raises OSError."""
        with patch("pathlib.Path.cwd", side_effect=OSError("Permission denied")):
            state = get_project_state()

            assert state["has_project"] is False
            assert state["project_dir"] is None
            assert state["project_name"] is None
            assert state["containers"] == []


class TestContainerNames:
    """Tests for container name functions."""

    def test_get_backend_container_name_fallback(self, tmp_path, monkeypatch):
        """Test getting backend container name fallback when no containers running."""
        monkeypatch.chdir(tmp_path)

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = []
            result = get_backend_container_name()
            assert result == f"{tmp_path.name}-backend-1"

    def test_get_backend_container_name_found(self, tmp_path, monkeypatch):
        """Test getting backend container name when container is found."""
        project = tmp_path / "myproject"
        project.mkdir()
        monkeypatch.chdir(project)

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = [
                "myproject_backend_1",
                "myproject_db_1",
            ]
            monkeypatch.setattr(
                "quickscale_cli.utils.project_manager.container_compose_ownership",
                lambda name: ("myproject", "backend"),
            )
            result = get_backend_container_name()
            assert result == "myproject_backend_1"

    def test_get_db_container_name_fallback(self, tmp_path, monkeypatch):
        """Test getting database container name fallback when no containers running."""
        monkeypatch.chdir(tmp_path)

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = []
            result = get_db_container_name()
            assert result == f"{tmp_path.name}-db-1"

    def test_get_db_container_name_found(self, tmp_path, monkeypatch):
        """Test getting database container name when container is found."""
        project = tmp_path / "myproject"
        project.mkdir()
        monkeypatch.chdir(project)

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = [
                "myproject_backend_1",
                "myproject_db_1",
            ]
            monkeypatch.setattr(
                "quickscale_cli.utils.project_manager.container_compose_ownership",
                lambda name: ("myproject", "db"),
            )
            result = get_db_container_name()
            assert result == "myproject_db_1"

    def test_explicit_resource_prefix_uses_exact_backend_and_db_names(
        self, tmp_path, monkeypatch
    ):
        """A run prefix cannot match a similarly named foreign container."""
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "run-a1")
        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers",
            return_value=["run-a1_backend_extra", "run-a1_db_other"],
        ):
            assert get_backend_container_name() == "run-a1_backend"
            assert get_db_container_name() == "run-a1_db"

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=["run-a1_backend", "run-a1_db"],
            ),
            patch(
                "quickscale_cli.utils.project_manager.container_compose_ownership",
                side_effect=lambda name: (
                    tmp_path.name,
                    "backend" if name.endswith("backend") else "db",
                ),
            ),
        ):
            assert get_backend_container_name() == "run-a1_backend"
            assert get_db_container_name() == "run-a1_db"

    def test_resolves_the_compose_container_after_a_rename(self, tmp_path, monkeypatch):
        """Direct Compose keeps the generated slug after a checkout rename."""
        project = tmp_path / "renamed-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "renamed-checkout",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "generated-slug_backend")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["generated-slug_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["generated-slug_backend"],
        )

        assert get_backend_container_name() == "generated-slug_backend"

    def test_does_not_select_another_checkouts_same_named_container(
        self, tmp_path, monkeypatch
    ):
        """A daemon-wide name match outside this project is not this service."""
        project = tmp_path / "renamed-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "renamed-checkout",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "generated-slug_backend")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["renamed-checkout_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["generated-slug_backend", "renamed-checkout_backend"],
        )

        assert get_backend_container_name() == "renamed-checkout_backend"

    def test_falls_back_to_managed_prefix_when_compose_container_is_absent(
        self, tmp_path, monkeypatch
    ):
        """A CLI-started stack with the managed prefix remains findable."""
        project = tmp_path / "renamed-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "renamed-checkout",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "generated-slug_backend")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: [],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["renamed-checkout_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("renamed-checkout", "backend"),
        )

        assert get_backend_container_name() == "renamed-checkout_backend"

    def test_refuses_an_unowned_prefix_match(self, tmp_path, monkeypatch):
        """A same-named running container from another project is not selected."""
        project = tmp_path / "renamed-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "renamed-checkout",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "generated-slug_backend")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: [],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["renamed-checkout_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("foreign-project", "backend"),
        )

        with pytest.raises(ProjectContainerNotFoundError, match="does not belong"):
            get_backend_container_name()

    def test_invalid_resource_prefix_fails_closed(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "../foreign")
        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers",
            return_value=["foreign_backend"],
        ):
            with pytest.raises(ValueError, match="QS_RESOURCE_PREFIX"):
                get_backend_container_name()
