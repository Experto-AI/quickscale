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

    def test_get_backend_container_name_refuses_an_unresolved_project(
        self, tmp_path, monkeypatch
    ):
        """No effective Compose project is not a directory-derived container name."""
        monkeypatch.chdir(tmp_path)

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=[],
            ),
            pytest.raises(ProjectContainerNotFoundError, match="Could not resolve"),
        ):
            get_backend_container_name()

    def test_get_backend_container_name_found(self, tmp_path, monkeypatch):
        """Test getting backend container name when container is found."""
        project = tmp_path / "myproject"
        project.mkdir()
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "myproject_backend_1")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["myproject_backend_1"],
        )

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = [
                "myproject_backend_1",
                "myproject_db_1",
            ]
            result = get_backend_container_name()
            assert result == "myproject_backend_1"

    def test_multiple_owned_containers_prefer_the_declared_name(
        self, tmp_path, monkeypatch
    ):
        """Several label-owned containers still resolve the declared one."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "project_backend_1")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["other_backend", "project_backend_1"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["other_backend", "project_backend_1"],
        )

        assert get_backend_container_name() == "project_backend_1"

    def test_multiple_owned_containers_use_the_first_without_a_declared_name(
        self, tmp_path, monkeypatch
    ):
        """Without a declared name, the first label-owned container wins."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", None)},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["first_backend", "second_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["first_backend", "second_backend"],
        )

        assert get_backend_container_name() == "first_backend"

    def test_declared_fallback_requires_ownership_labels(self, tmp_path, monkeypatch):
        """A resolved declared name is returned only after label proof."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "project_backend_1")},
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
            lambda: ["project_backend_1"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("myproject", "backend"),
        )

        assert get_backend_container_name() == "project_backend_1"

    def test_inexact_project_label_never_proves_ownership(self, tmp_path, monkeypatch):
        """A project label with surrounding whitespace is not exact proof."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "custom-backend")},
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
            lambda: ["custom-backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("myproject ", "backend"),
        )

        with pytest.raises(ProjectContainerNotFoundError, match="does not belong"):
            get_backend_container_name()

    def test_default_fallback_is_returned_only_with_ownership_proof(
        self, tmp_path, monkeypatch
    ):
        """The default Compose name is accepted only after label proof."""
        project = tmp_path / "checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", None)},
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
            lambda: ["myproject-backend-1"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("myproject", "backend"),
        )

        assert get_backend_container_name() == "myproject-backend-1"

    def test_get_db_container_name_refuses_an_unresolved_project(
        self, tmp_path, monkeypatch
    ):
        """No effective Compose project is not a directory-derived container name."""
        monkeypatch.chdir(tmp_path)

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=[],
            ),
            pytest.raises(ProjectContainerNotFoundError, match="Could not resolve"),
        ):
            get_db_container_name()

    def test_get_db_container_name_found(self, tmp_path, monkeypatch):
        """Test getting database container name when container is found."""
        project = tmp_path / "myproject"
        project.mkdir()
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"db": ComposeServiceIdentity("db", "myproject_db_1")},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["myproject_db_1"],
        )

        with patch(
            "quickscale_cli.utils.project_manager.get_running_containers"
        ) as mock_containers:
            mock_containers.return_value = [
                "myproject_backend_1",
                "myproject_db_1",
            ]
            result = get_db_container_name()
            assert result == "myproject_db_1"

    def test_explicit_resource_prefix_requires_the_compose_owner(
        self, tmp_path, monkeypatch
    ):
        """A run-prefix candidate is accepted only when Compose labels prove it."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "run-a1")
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {
                "backend": ComposeServiceIdentity("backend", None),
                "db": ComposeServiceIdentity("db", None),
            },
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: [],
        )

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=["run-a1_backend", "run-a1_db"],
            ),
            patch(
                "quickscale_cli.utils.project_manager.container_compose_ownership",
                side_effect=lambda name: (
                    "myproject",
                    "backend" if name.endswith("backend") else "db",
                ),
            ),
        ):
            assert get_backend_container_name() == "run-a1_backend"
            assert get_db_container_name() == "run-a1_db"

    def test_explicit_prefix_never_uses_another_scope(self, tmp_path, monkeypatch):
        """An explicit run prefix cannot fall back to another checkout's stack."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "run-b")
        identity = ComposeIdentity(
            "demo",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", None)},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: ["run-a_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.get_running_containers",
            lambda: ["run-a_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("demo", "backend"),
        )

        with pytest.raises(ProjectContainerNotFoundError, match="explicit resource"):
            get_backend_container_name()

    def test_empty_service_query_refuses_instead_of_guessing(
        self, tmp_path, monkeypatch
    ):
        """No proven persistent container is not a deterministic name guess."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "run-b_backend")},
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
            lambda: [],
        )

        with pytest.raises(ProjectContainerNotFoundError, match="Could not prove"):
            get_backend_container_name()

    def test_one_off_container_never_satisfies_the_lookup(self, tmp_path, monkeypatch):
        """A one-off with the fallback name is filtered from ownership."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "run-b_backend")},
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
            lambda: ["run-b_backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: None,
        )

        with pytest.raises(ProjectContainerNotFoundError, match="does not belong"):
            get_backend_container_name()

    def test_generated_prefix_does_not_constrain_the_lookup(
        self, tmp_path, monkeypatch
    ):
        """A handoff-marked prefix still allows a Compose-declared name."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        monkeypatch.setenv("QS_RESOURCE_PREFIX", "generated-prefix")
        monkeypatch.setenv("_QS_GENERATED_RESOURCE_PREFIX", "1")
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", "custom-backend")},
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
            lambda: ["custom-backend"],
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.container_compose_ownership",
            lambda name: ("myproject", "backend"),
        )

        assert get_backend_container_name() == "custom-backend"

    def test_unresolved_compose_project_refuses_even_with_a_compose_file(
        self, tmp_path, monkeypatch
    ):
        """A present but unreadable Compose model never becomes a name guess."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: None,
        )

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=[],
            ),
            pytest.raises(ProjectContainerNotFoundError, match="Could not resolve"),
        ):
            get_backend_container_name()

    def test_failed_service_ownership_query_refuses(self, tmp_path, monkeypatch):
        """Docker failing to answer the label query is not an empty result."""
        project = tmp_path / "myproject"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(project)
        identity = ComposeIdentity(
            "myproject",
            project.resolve(),
            {"backend": ComposeServiceIdentity("backend", None)},
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.resolve_compose_identity",
            lambda *args, **kwargs: identity,
        )
        monkeypatch.setattr(
            "quickscale_cli.utils.project_manager.running_compose_service_containers",
            lambda project_name, service: None,
        )

        with (
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value=[],
            ),
            pytest.raises(ProjectContainerNotFoundError, match="Docker did not answer"),
        ):
            get_backend_container_name()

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
