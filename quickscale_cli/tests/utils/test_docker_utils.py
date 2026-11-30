"""Tests for docker_utils module."""

import hashlib
import json
import re
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from quickscale_cli.utils._compose_media_owner import verify_dispatched_media_owner
from quickscale_cli.utils.docker_utils import (
    BackendImageIdentity,
    BackendImageIdentityError,
    COMPOSE_PROJECT_ENV_VAR,
    ComposeIdentity,
    ComposeIdentityUnavailableError,
    ComposeServiceIdentity,
    ContainerStatus,
    DockerContainerStatusError,
    DockerComposePluginRequiredError,
    IMAGE_DIGEST_ENV_VAR,
    IMAGE_REFERENCE_ENV_VAR,
    RESOURCE_PREFIX_ENV_VAR,
    VERIFY_COMPOSE_PROJECT_ENV_VAR,
    build_backend_child_environment,
    build_backend_compose_environment,
    build_backend_image_identity,
    backend_host_port,
    container_compose_ownership,
    exec_in_container,
    find_docker_compose,
    get_compose_project_name,
    get_container_status,
    get_docker_compose_command,
    get_port_from_env,
    get_running_containers,
    is_docker_running,
    is_interactive,
    is_port_available,
    port_published_by_compose_project,
    require_expected_compose_config_digest,
    resolve_compose_identity,
    running_compose_service_containers,
    wait_for_port_release,
)


def _write_image_inputs(root, *, lock: bytes | None = b"lock-v1") -> None:
    """Create the minimal generated-project inputs for identity tests."""
    (root / "Dockerfile").write_bytes(b"FROM python:3.14-slim\n")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "generated-app"\nversion = "1.0.0"\n'
        'requires-python = ">=3.14,<3.15"\n'
    )
    if lock is not None:
        (root / "poetry.lock").write_bytes(lock)
    modules = root / "modules" / "auth"
    modules.mkdir(parents=True)
    (modules / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "quickscale-module-auth"\nversion = "0.87.0"\n'
    )


class TestBackendImageIdentity:
    """Tests for the canonical framed development image contract."""

    def test_same_inputs_in_different_directories_are_stable(self, tmp_path):
        first = tmp_path / "first"
        second = tmp_path / "second"
        first.mkdir()
        second.mkdir()
        _write_image_inputs(first)
        _write_image_inputs(second)

        first_identity = build_backend_image_identity(first)
        second_identity = build_backend_image_identity(second)

        assert first_identity == second_identity
        assert re.fullmatch(
            r"quickscale-backend:sha256-[0-9a-f]{64}", first_identity.reference
        )
        assert first_identity.digest in first_identity.reference

    @pytest.mark.parametrize(
        "filename", ["Dockerfile", "pyproject.toml", "poetry.lock"]
    )
    def test_each_authoritative_file_invalidates_identity(self, tmp_path, filename):
        _write_image_inputs(tmp_path)
        original = build_backend_image_identity(tmp_path)
        path = tmp_path / filename
        if filename == "pyproject.toml":
            path.write_text(path.read_text().replace(">=3.14,<3.15", ">=3.14,<3.15.1"))
        else:
            path.write_bytes(path.read_bytes() + b"\nchanged\n")

        changed = build_backend_image_identity(tmp_path)
        assert changed.digest != original.digest

    def test_embedded_package_metadata_invalidates_identity(self, tmp_path):
        _write_image_inputs(tmp_path)
        original = build_backend_image_identity(tmp_path)
        module_metadata = tmp_path / "modules" / "auth" / "pyproject.toml"
        module_metadata.write_text(
            module_metadata.read_text().replace("0.87.0", "0.87.1")
        )

        assert build_backend_image_identity(tmp_path).digest != original.digest

    def test_pyproject_dependency_change_invalidates_identity_without_a_lock(
        self, tmp_path
    ):
        """A dependency added after generation must rebuild the image."""
        _write_image_inputs(tmp_path, lock=None)
        original = build_backend_image_identity(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text()
            + "\n[tool.poetry.dependencies]\n"
            + 'quickscale-ui = ">=0.90.0,<0.91.0"\n'
        )

        assert build_backend_image_identity(tmp_path).digest != original.digest

    def test_fixed_build_arguments_are_manifest_inputs(self, tmp_path):
        _write_image_inputs(tmp_path)
        default = build_backend_image_identity(tmp_path)
        changed = build_backend_image_identity(
            tmp_path,
            build_args={"INSTALL_DEV": "false"},
        )

        assert changed.digest != default.digest

    def test_compose_environment_binds_the_media_owner_to_the_image(self, tmp_path):
        """Two media owners must not address the same backend image."""
        _write_image_inputs(tmp_path)
        first = build_backend_compose_environment(
            tmp_path,
            base_environment={"DOCKER_UID": "1000", "DOCKER_GID": "1000"},
        )
        second = build_backend_compose_environment(
            tmp_path,
            base_environment={"DOCKER_UID": "2000", "DOCKER_GID": "2000"},
        )

        assert first[IMAGE_REFERENCE_ENV_VAR] != second[IMAGE_REFERENCE_ENV_VAR]
        assert first["DOCKER_UID"] == "1000"
        assert second["DOCKER_GID"] == "2000"

    def test_compose_environment_reads_the_media_owner_from_dotenv(self, tmp_path):
        """The generated .env owner is the Compose build and image input."""
        _write_image_inputs(tmp_path)
        (tmp_path / ".env").write_text("DOCKER_UID=1001\nDOCKER_GID=1002\n")

        environment = build_backend_compose_environment(
            tmp_path,
            base_environment={},
        )
        expected = build_backend_image_identity(
            tmp_path,
            build_args={
                "INSTALL_DEV": "true",
                "DOCKER_UID": "1001",
                "DOCKER_GID": "1002",
            },
        )

        assert environment[IMAGE_REFERENCE_ENV_VAR] == expected.reference
        assert "DOCKER_UID" not in environment

    def test_compose_environment_empty_owner_exports_use_the_default(self, tmp_path):
        """An empty shell export resolves like Compose's ``${VAR:-1000}``."""
        _write_image_inputs(tmp_path)
        (tmp_path / ".env").write_text("DOCKER_UID=2000\nDOCKER_GID=2000\n")

        environment = build_backend_compose_environment(
            tmp_path,
            base_environment={"DOCKER_UID": "", "DOCKER_GID": ""},
        )
        expected = build_backend_image_identity(
            tmp_path,
            build_args={
                "INSTALL_DEV": "true",
                "DOCKER_UID": "1000",
                "DOCKER_GID": "1000",
            },
        )

        assert environment[IMAGE_REFERENCE_ENV_VAR] == expected.reference
        assert environment["DOCKER_UID"] == ""
        assert environment["DOCKER_GID"] == ""

    def test_compose_environment_uses_composes_resolved_owner(self, tmp_path):
        """A Compose override's effective owner wins over the shell/``.env``."""
        _write_image_inputs(tmp_path)
        config = {
            "name": "testproject",
            "services": {
                "backend": {
                    "build": {"args": {"DOCKER_UID": "3000", "DOCKER_GID": "3001"}},
                    "user": "3000:3001",
                }
            },
        }
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps(config),
        )
        with patch(
            "quickscale_cli.utils._compose_media_owner.resolve_compose_identity",
            return_value=identity,
        ):
            environment = build_backend_compose_environment(
                tmp_path,
                base_environment={"DOCKER_UID": "1000", "DOCKER_GID": "1000"},
            )

        expected = build_backend_image_identity(
            tmp_path,
            build_args={
                "INSTALL_DEV": "true",
                "DOCKER_UID": "3000",
                "DOCKER_GID": "3001",
            },
        )
        assert environment[IMAGE_REFERENCE_ENV_VAR] == expected.reference
        assert environment["DOCKER_UID"] == "1000"
        assert environment["DOCKER_GID"] == "1000"

    def test_compose_environment_rejects_a_readable_model_without_owner_args(
        self, tmp_path
    ):
        """A readable model with no owner contract is refused, not dotenv-parsed."""
        _write_image_inputs(tmp_path)
        (tmp_path / ".env").write_text("DOCKER_UID=2000 # host user\nDOCKER_GID=2001\n")
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps({"name": "testproject", "services": {}}),
        )
        with (
            patch(
                "quickscale_cli.utils._compose_media_owner.resolve_compose_identity",
                return_value=identity,
            ),
            pytest.raises(BackendImageIdentityError, match="does not declare"),
        ):
            build_backend_compose_environment(tmp_path, base_environment={})

    @pytest.mark.parametrize("owner", ["not-a-user", "١٠٠٠"])
    def test_compose_environment_rejects_a_non_ascii_decimal_resolved_owner(
        self, tmp_path, owner
    ):
        """A matching but non-ASCII-decimal Compose owner is refused before build."""
        _write_image_inputs(tmp_path)
        config = {
            "name": "testproject",
            "services": {
                "backend": {
                    "build": {"args": {"DOCKER_UID": owner, "DOCKER_GID": owner}},
                    "user": f"{owner}:{owner}",
                }
            },
        }
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps(config),
        )
        with (
            patch(
                "quickscale_cli.utils._compose_media_owner.resolve_compose_identity",
                return_value=identity,
            ),
            pytest.raises(BackendImageIdentityError, match="ASCII decimal host ids"),
        ):
            build_backend_compose_environment(tmp_path, base_environment={})

    def test_compose_environment_rejects_a_non_ascii_dotenv_owner(self, tmp_path):
        """The .env fallback accepts only ASCII decimal host ids."""
        _write_image_inputs(tmp_path)
        (tmp_path / ".env").write_text("DOCKER_UID=١٢٣٤\nDOCKER_GID=١٢٣٤\n")

        with pytest.raises(BackendImageIdentityError, match="ASCII decimal host ids"):
            build_backend_compose_environment(tmp_path, base_environment={})

    def test_compose_environment_refuses_a_mismatched_compose_owner(self, tmp_path):
        """An effective backend user must match the image's media owner."""
        _write_image_inputs(tmp_path)
        config = {
            "name": "testproject",
            "services": {
                "backend": {
                    "build": {"args": {"DOCKER_UID": "3000", "DOCKER_GID": "3001"}},
                    "user": "4000:4001",
                }
            },
        }
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps(config),
        )
        with (
            patch(
                "quickscale_cli.utils._compose_media_owner.resolve_compose_identity",
                return_value=identity,
            ),
            pytest.raises(BackendImageIdentityError, match="disagree"),
        ):
            build_backend_compose_environment(tmp_path, base_environment={})

    def test_dispatched_owner_mismatch_is_refused(self, tmp_path):
        """The launch model's owner must equal the hashed image owner."""
        config = {
            "name": "testproject",
            "services": {
                "backend": {
                    "build": {"args": {"DOCKER_UID": "3000", "DOCKER_GID": "3001"}},
                    "user": "3000:3001",
                }
            },
        }
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps(config),
        )
        with pytest.raises(ValueError, match="changes the backend media owner"):
            verify_dispatched_media_owner(
                identity,
                environment={"_QS_BACKEND_MEDIA_OWNER": "1000:1000"},
            )

    def test_dispatched_owner_must_be_ascii_decimal(self, tmp_path):
        """A non-ASCII recorded owner is malformed, not a numeric comparison."""
        config = {
            "name": "testproject",
            "services": {
                "backend": {
                    "build": {"args": {"DOCKER_UID": "3000", "DOCKER_GID": "3001"}},
                    "user": "3000:3001",
                }
            },
        }
        identity = ComposeIdentity(
            "testproject",
            tmp_path,
            {},
            config_json=json.dumps(config),
        )
        with pytest.raises(ValueError, match="malformed"):
            verify_dispatched_media_owner(
                identity,
                environment={"_QS_BACKEND_MEDIA_OWNER": "٣٠٠٠:٣٠٠١"},
            )

    def test_missing_lock_uses_explicit_marker(self, tmp_path):
        _write_image_inputs(tmp_path, lock=None)
        missing = build_backend_image_identity(tmp_path)
        (tmp_path / "poetry.lock").write_bytes(b"lock-v1")
        present = build_backend_image_identity(tmp_path)

        assert missing.digest != present.digest
        assert b"<missing-poetry-lock>" in missing.manifest

    def test_malformed_metadata_fails_before_any_compose_call(self, tmp_path):
        _write_image_inputs(tmp_path)
        (tmp_path / "pyproject.toml").write_text("not = [valid")
        with pytest.raises(BackendImageIdentityError):
            build_backend_image_identity(tmp_path)

    def test_secret_and_run_environment_do_not_influence_identity(
        self, tmp_path, monkeypatch
    ):
        _write_image_inputs(tmp_path)
        first = build_backend_image_identity(tmp_path)
        monkeypatch.setenv("PORT", "9123")
        monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
        monkeypatch.setenv(RESOURCE_PREFIX_ENV_VAR, "run-worker-123")

        assert build_backend_image_identity(tmp_path) == first

    def test_child_environment_is_copied_without_parent_mutation(self, monkeypatch):
        identity = BackendImageIdentity(
            "quickscale-backend:sha256-" + "a" * 64, "a" * 64, b""
        )
        monkeypatch.setenv("PORT", "9000")
        before = dict(os.environ)

        child = build_backend_child_environment(
            identity,
            base_environment=before,
            project_path=Path("project"),
        )

        assert child is not before
        assert child[IMAGE_REFERENCE_ENV_VAR] == identity.reference
        assert child[IMAGE_DIGEST_ENV_VAR] == identity.digest
        assert child[RESOURCE_PREFIX_ENV_VAR] == "project"
        assert dict(os.environ) == before

    def test_child_environment_injects_the_checkout_prefix(self):
        """The CLI's default run prefix keeps checkout namespaces distinct."""
        identity = BackendImageIdentity(
            "quickscale-backend:sha256-" + "a" * 64,
            "a" * 64,
            b"",
        )

        child = build_backend_child_environment(
            identity,
            base_environment={},
            project_path=Path("renamed-checkout"),
        )

        assert child[RESOURCE_PREFIX_ENV_VAR] == "renamed-checkout"

    def test_child_environment_separates_two_checkouts_of_one_slug(self):
        """Two copies of one generated slug get distinct run prefixes."""
        identity = BackendImageIdentity(
            "quickscale-backend:sha256-" + "a" * 64,
            "a" * 64,
            b"",
        )

        first = build_backend_child_environment(
            identity, base_environment={}, project_path=Path("demo-a")
        )
        second = build_backend_child_environment(
            identity, base_environment={}, project_path=Path("demo-b")
        )

        assert first[RESOURCE_PREFIX_ENV_VAR] == "demo-a"
        assert second[RESOURCE_PREFIX_ENV_VAR] == "demo-b"

    def test_child_environment_uses_explicit_prefix_from_supplied_base(self):
        """A supplied child base is authoritative even when the parent differs."""
        identity = BackendImageIdentity(
            "quickscale-backend:sha256-" + "a" * 64,
            "a" * 64,
            b"",
        )

        child = build_backend_child_environment(
            identity,
            base_environment={RESOURCE_PREFIX_ENV_VAR: "base-scope"},
            project_path=Path("project"),
        )

        assert child[RESOURCE_PREFIX_ENV_VAR] == "base-scope"


class TestComposeRuntimeEnvironment:
    """Inspection and teardown environments never read image-build inputs."""

    def test_skips_image_inputs_and_keeps_the_resource_prefix(self, tmp_path):
        project = tmp_path / "demo"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")

        environment = build_backend_compose_environment(
            project,
            require_image_identity=False,
            base_environment={},
        )

        assert environment[RESOURCE_PREFIX_ENV_VAR] == "demo"
        assert IMAGE_REFERENCE_ENV_VAR not in environment
        assert IMAGE_DIGEST_ENV_VAR not in environment

    def test_explicit_prefix_survives_the_runtime_environment(self, tmp_path):
        project = tmp_path / "demo"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")

        environment = build_backend_compose_environment(
            project,
            require_image_identity=False,
            base_environment={RESOURCE_PREFIX_ENV_VAR: "operator-scope"},
        )

        assert environment[RESOURCE_PREFIX_ENV_VAR] == "operator-scope"

    def test_strict_mode_still_reads_the_image_inputs(self, tmp_path):
        project = tmp_path / "demo"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")

        with pytest.raises(BackendImageIdentityError):
            build_backend_compose_environment(project, base_environment={})


def _clean_compose_environment() -> dict[str, str]:
    """Return a minimal Compose environment without inherited selectors."""
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
    }


def _docker_compose_available() -> bool:
    """Return whether a real Docker Compose plugin can run the gated probe."""
    if shutil.which("docker") is None:
        return False
    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            env=_clean_compose_environment(),
        )
    except OSError, subprocess.SubprocessError:
        return False
    return result.returncode == 0


class TestCensusDigestEquivalence:
    """The apply census and its child resolve under equivalent interpolation."""

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_pinning_the_project_name_changes_dotenv_interpolation(self, tmp_path):
        project = tmp_path / "pin-checkout"
        project.mkdir()
        _write_image_inputs(project)
        (project / "docker-compose.yml").write_text(
            "name: app\n"
            "services:\n"
            "  backend:\n"
            "    image: busybox\n"
            "    build:\n"
            "      context: .\n"
            "      args:\n"
            '        DOCKER_UID: "${DOCKER_UID:-1000}"\n'
            '        DOCKER_GID: "${DOCKER_GID:-1000}"\n'
            '    user: "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"\n'
            "    environment:\n"
            "      - APP_MODE=${APP_MODE:-default}\n"
        )
        (project / ".env").write_text("APP_MODE=${COMPOSE_PROJECT_NAME:-default}\n")
        base_environment = _clean_compose_environment()
        census_environment = build_backend_compose_environment(
            project,
            base_environment=base_environment,
        )
        census = resolve_compose_identity(project, environment=census_environment)
        assert census is not None
        pinned = resolve_compose_identity(
            project,
            environment={
                **census_environment,
                "COMPOSE_PROJECT_NAME": census.project_name,
            },
        )
        assert pinned is not None
        assert pinned.config_digest != census.config_digest

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_child_startup_rechecks_without_pinning(self, tmp_path, monkeypatch):
        from quickscale_cli.commands._runtime import _start_docker_impl

        project = tmp_path / "pin-checkout"
        project.mkdir()
        _write_image_inputs(project)
        (project / "docker-compose.yml").write_text(
            "name: app\n"
            "services:\n"
            "  backend:\n"
            "    image: busybox\n"
            "    build:\n"
            "      context: .\n"
            "      args:\n"
            '        DOCKER_UID: "${DOCKER_UID:-1000}"\n'
            '        DOCKER_GID: "${DOCKER_GID:-1000}"\n'
            '    user: "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"\n'
            "    environment:\n"
            "      - APP_MODE=${APP_MODE:-default}\n"
        )
        (project / ".env").write_text("APP_MODE=${COMPOSE_PROJECT_NAME:-default}\n")
        base_environment = _clean_compose_environment()
        census_environment = build_backend_compose_environment(
            project,
            base_environment=base_environment,
        )
        census = resolve_compose_identity(project, environment=census_environment)
        assert census is not None
        captured: dict[str, str] = {}

        def _run(cmd, cwd, label, capture=False, env=None):
            captured.update(env)
            return True, ""

        monkeypatch.setattr(
            "quickscale_cli.commands._runtime._git_ops._run_command", _run
        )
        monkeypatch.setattr(
            "quickscale_cli.commands.apply_support._build_quickscale_env",
            lambda: dict(base_environment),
        )

        assert (
            _start_docker_impl(
                project,
                build=False,
                compose_fingerprint=census.config_digest,
                compose_environment=census_environment,
            )
            is True
        )
        assert "COMPOSE_PROJECT_NAME" not in captured
        assert captured["_QS_COMPOSE_CONFIG_DIGEST"] == census.config_digest

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_late_dotenv_project_name_is_outranked_by_the_launch_flag(self, tmp_path):
        project = tmp_path / "late-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text(
            "name: checked\nservices:\n  backend:\n    image: busybox\n"
        )
        (project / ".env").write_text("")
        clean_environment = _clean_compose_environment()
        census = resolve_compose_identity(project, environment=clean_environment)
        assert census is not None
        assert census.project_name == "checked"

        (project / ".env").write_text("COMPOSE_PROJECT_NAME=other\n")
        unflagged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["docker", "compose", "-f", "-", "config", "--format", "json"],  # noqa: S607 - PATH-resolved executable by design
            input=census.config_json,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=True,
        )
        assert json.loads(unflagged.stdout)["name"] == "other"
        flagged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "compose",
                "--project-name",
                "checked",
                "-f",
                "-",
                "config",
                "--format",
                "json",
            ],
            input=census.config_json,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=True,
        )
        assert json.loads(flagged.stdout)["name"] == "checked"

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_frozen_optional_dependency_replays_on_a_disabled_profile(self, tmp_path):
        """A disabled-profile dependency cannot block the frozen launch."""
        project = tmp_path / "dep-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text(
            "services:\n"
            "  backend:\n"
            "    image: busybox\n"
            "    depends_on:\n"
            "      db:\n"
            "        condition: service_started\n"
            "        required: false\n"
            "  db:\n"
            "    image: busybox\n"
            "    profiles: [local-db]\n"
        )
        clean_environment = _clean_compose_environment()
        identity = resolve_compose_identity(project, environment=clean_environment)
        assert identity is not None
        assert set(identity.services) == {"backend"}
        frozen = json.loads(identity.config_json)
        assert "db" not in frozen["services"]["backend"].get("depends_on", {})

        raw = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["docker", "compose", "config", "--format", "json"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=True,
        )
        assert raw.stdout != identity.config_json
        uncorrected = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "compose",
                "--project-name",
                identity.project_name,
                "-f",
                "-",
                "config",
                "--format",
                "json",
            ],
            input=raw.stdout,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=False,
        )
        assert uncorrected.returncode != 0, uncorrected.stdout
        assert "depends on undefined service" in uncorrected.stderr

        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "compose",
                "--project-name",
                identity.project_name,
                "-f",
                "-",
                "config",
                "--format",
                "json",
            ],
            input=identity.config_json,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=False,
        )
        assert result.returncode == 0, result.stderr


class TestBackendHostPort:
    """A resolved model distinguishes no identity from no fixed publication."""

    def test_no_identity_or_no_ports_is_none(self):
        assert backend_host_port(None) is None
        assert (
            backend_host_port(
                ComposeIdentity(
                    "project",
                    Path("."),
                    {"backend": ComposeServiceIdentity("backend", "project_backend")},
                )
            )
            is None
        )

    def test_returns_the_first_published_backend_port(self):
        identity = ComposeIdentity(
            "project",
            Path("."),
            {
                "backend": ComposeServiceIdentity(
                    "backend", "project_backend", (8123, 8124)
                )
            },
        )

        assert backend_host_port(identity) == 8123


class TestExpectedComposeConfigDigest:
    """An apply handoff pins the census digest for its nested CLI processes."""

    def test_absent_expectation_is_not_a_refusal(self):
        identity = ComposeIdentity("project", Path("."), {}, {}, "digest")

        require_expected_compose_config_digest(identity, environment={})

    def test_matching_digest_is_accepted(self):
        identity = ComposeIdentity("project", Path("."), {}, {}, "digest")

        require_expected_compose_config_digest(
            identity,
            environment={"_QS_COMPOSE_CONFIG_DIGEST": "digest"},
        )

    def test_unresolved_model_refuses(self):
        with pytest.raises(ComposeIdentityUnavailableError):
            require_expected_compose_config_digest(
                None,
                environment={"_QS_COMPOSE_CONFIG_DIGEST": "digest"},
            )

    def test_changed_digest_refuses(self):
        identity = ComposeIdentity("project", Path("."), {}, {}, "changed")

        with pytest.raises(ComposeIdentityUnavailableError):
            require_expected_compose_config_digest(
                identity,
                environment={"_QS_COMPOSE_CONFIG_DIGEST": "digest"},
            )


class TestIsInteractive:
    """Tests for is_interactive function."""

    def test_interactive_terminal(self):
        """Test when running in interactive terminal."""
        with patch("sys.stdout.isatty", return_value=True):
            with patch("sys.stdin.isatty", return_value=True):
                assert is_interactive() is True

    def test_non_interactive_stdout(self):
        """Test when stdout is not a TTY."""
        with patch("sys.stdout.isatty", return_value=False):
            with patch("sys.stdin.isatty", return_value=True):
                assert is_interactive() is False

    def test_non_interactive_stdin(self):
        """Test when stdin is not a TTY."""
        with patch("sys.stdout.isatty", return_value=True):
            with patch("sys.stdin.isatty", return_value=False):
                assert is_interactive() is False

    def test_non_interactive_both(self):
        """Test when both stdout and stdin are not TTYs."""
        with patch("sys.stdout.isatty", return_value=False):
            with patch("sys.stdin.isatty", return_value=False):
                assert is_interactive() is False


class TestIsDockerRunning:
    """Tests for is_docker_running function."""

    def test_docker_running_returns_true(self):
        """Test that docker running returns True."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            assert is_docker_running() is True
            mock_run.assert_called_once()

    def test_docker_not_running_returns_false(self):
        """Test that docker not running returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "docker")
            assert is_docker_running() is False

    def test_docker_not_found_returns_false(self):
        """Test that docker not found returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            assert is_docker_running() is False

    def test_docker_timeout_returns_false(self):
        """Test that docker timeout returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("docker", 5)
            assert is_docker_running() is False


class TestFindDockerCompose:
    """Tests for find_docker_compose function."""

    def test_compose_file_exists(self, tmp_path, monkeypatch):
        """Test finding existing docker-compose.yml."""
        monkeypatch.chdir(tmp_path)
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("version: '3'")

        result = find_docker_compose()
        assert result is not None
        assert result.name == "docker-compose.yml"

    def test_compose_file_not_exists(self, tmp_path, monkeypatch):
        """Test when docker-compose.yml doesn't exist."""
        monkeypatch.chdir(tmp_path)

        result = find_docker_compose()
        assert result is None


class TestGetDockerComposeCommand:
    """Tests for get_docker_compose_command."""

    def test_docker_compose_v2_available(self):
        """Test when docker compose v2 plugin is available."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = get_docker_compose_command()
            # v2 plugin (docker compose) is tried first and preferred
            assert result == ["docker", "compose"]

    def test_docker_compose_v2_required(self):
        """Test that missing v2 plugin raises a dedicated error."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()

            with pytest.raises(DockerComposePluginRequiredError) as error:
                get_docker_compose_command()

            assert "docker compose" in str(error.value)


class TestGetContainerStatus:
    """Tests for get_container_status function."""

    @pytest.mark.parametrize(
        ("docker_status", "expected"),
        [
            (
                "test-container\trunning\tUp 3 seconds",
                ContainerStatus("running", display_status="Up 3 seconds"),
            ),
            (
                "test-container\tcreated\tCreated",
                ContainerStatus("created", display_status="Created"),
            ),
            (
                "test-container\texited\tExited (1) 3 seconds ago",
                ContainerStatus(
                    "exited", exit_code=1, display_status="Exited (1) 3 seconds ago"
                ),
            ),
        ],
    )
    def test_container_status_table(self, docker_status, expected):
        """Parse each exact Docker state from one mocked row."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=docker_status)
            result = get_container_status("test-container")
            assert result == expected

            command = mock_run.call_args.args[0]
            assert "name=^/test\\-container$" in command
            assert command[command.index("--format") + 1] == (
                "{{.Names}}\t{{.State}}\t{{.Status}}"
            )

    def test_container_not_found(self):
        """Successful empty output is the only absent result."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")
            result = get_container_status("nonexistent")
            assert result == ContainerStatus("absent")

    @pytest.mark.parametrize(
        "docker_status",
        [
            "test-container\trunning\tUp 3 seconds\nother-container\texited\tExited (1)",
            "test-container\tnonsense\tUnknown",
            "test-container\texited\tExited (not-an-integer)",
        ],
    )
    def test_ambiguous_or_malformed_output_fails_loudly(self, docker_status):
        """Multiple rows and malformed rows cannot become a usable state."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=docker_status)
            with pytest.raises(DockerContainerStatusError):
                get_container_status("test-container")

    @pytest.mark.parametrize(
        "error", [subprocess.CalledProcessError(1, "docker"), FileNotFoundError()]
    )
    def test_docker_invocation_failure_fails_loudly(self, error):
        """Docker nonzero and missing-binary failures are not absent states."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = error
            with pytest.raises(DockerContainerStatusError):
                get_container_status("test-container")

    def test_docker_timeout_fails_loudly(self):
        """A Docker query timeout cannot consume readiness's absent budget."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("docker", 5)
            with pytest.raises(DockerContainerStatusError, match="query failed"):
                get_container_status("test-container")


class TestExecInContainer:
    """Tests for exec_in_container function."""

    def test_exec_command_successfully(self):
        """Test executing command in container successfully."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = exec_in_container("test-container", ["ls", "-la"])
            assert result == 0

    def test_exec_command_with_interactive_flag(self):
        """Test executing command with interactive flag."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = exec_in_container("test-container", ["bash"], interactive=True)

            # Verify -it flag was added
            call_args = mock_run.call_args[0][0]
            assert "-it" in call_args
            assert result == 0

    def test_exec_command_without_interactive_flag(self):
        """Test executing command without interactive flag."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = exec_in_container("test-container", ["ls"], interactive=False)

            # Verify -it flag was not added
            call_args = mock_run.call_args[0][0]
            assert "-it" not in call_args
            assert result == 0

    def test_exec_command_failure(self):
        """Test handling command execution failure."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1)
            result = exec_in_container("test-container", ["failing-command"])
            assert result == 1

    def test_exec_command_subprocess_error(self):
        """Test handling subprocess error."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.SubprocessError("Error")
            result = exec_in_container("test-container", ["command"])
            assert result == 1


class TestGetRunningContainers:
    """Tests for get_running_containers function."""

    def test_get_multiple_containers(self):
        """Test getting list of running containers."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout="container1\ncontainer2\ncontainer3"
            )
            result = get_running_containers()
            assert result == ["container1", "container2", "container3"]

    def test_no_containers_running(self):
        """Test when no containers are running."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")
            result = get_running_containers()
            assert result == []

    def test_docker_error(self):
        """Test handling Docker errors."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "docker")
            result = get_running_containers()
            assert result == []


class TestRunningComposeServiceContainers:
    """Project/service label lookup for wrapper container names."""

    def test_filters_by_exact_project_and_service(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout="renamed-checkout_backend\n"
            )

            result = running_compose_service_containers("renamed-checkout", "backend")

        assert result == ["renamed-checkout_backend"]
        command = mock_run.call_args.args[0]
        assert "label=com.docker.compose.project=renamed-checkout" in command
        assert "label=com.docker.compose.service=backend" in command
        assert "label=com.docker.compose.oneoff=False" in command
        assert command[-2:] == ["--format", "{{.Names}}"]

    def test_docker_failure_is_unavailable_not_empty(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert running_compose_service_containers("project", "backend") is None

    def test_empty_inputs_skip_docker(self):
        with patch("subprocess.run") as mock_run:
            assert running_compose_service_containers("", "backend") == []
            assert running_compose_service_containers("project", "") == []

        mock_run.assert_not_called()


def _inspect_payload(
    *,
    name: str = "resolved-project_backend",
    labels: dict[str, str] | None | object = ...,
) -> str:
    """Return one ``docker inspect`` JSON array for a container."""
    if labels is ...:
        labels = {
            "com.docker.compose.project": "resolved-project",
            "com.docker.compose.service": "backend",
            "com.docker.compose.oneoff": "False",
        }
    return json.dumps([{"Name": name, "Config": {"Labels": labels}}])


class TestContainerComposeOwnership:
    """One exact container's labels prove a persistent Compose service."""

    def test_reads_exact_labels_and_excludes_one_off(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=_inspect_payload())

            result = container_compose_ownership("resolved-project_backend")

        assert result == ("resolved-project", "backend")
        command = mock_run.call_args.args[0]
        assert command == [
            "docker",
            "inspect",
            "--type",
            "container",
            "resolved-project_backend",
        ]

    def test_one_off_container_returns_none(self):
        labels = {
            "com.docker.compose.project": "resolved-project",
            "com.docker.compose.service": "backend",
            "com.docker.compose.oneoff": "True",
        }
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=_inspect_payload(labels=labels)
            )

            assert container_compose_ownership("resolved-project_backend") is None

    def test_whitespace_labels_are_returned_exactly(self):
        labels = {
            "com.docker.compose.project": "resolved-project ",
            "com.docker.compose.service": "backend",
            "com.docker.compose.oneoff": "False",
        }
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=_inspect_payload(labels=labels)
            )

            assert container_compose_ownership("resolved-project_backend") == (
                "resolved-project ",
                "backend",
            )

    @pytest.mark.parametrize(
        "stdout",
        [
            "",
            "not-json",
            "{}",
            "[]",
            json.dumps([{"Name": "a"}, {"Name": "b"}]),
            json.dumps(["not-a-dict"]),
            _inspect_payload(labels=None),
            _inspect_payload(
                labels={
                    "com.docker.compose.service": "backend",
                    "com.docker.compose.oneoff": "False",
                }
            ),
            _inspect_payload(
                labels={
                    "com.docker.compose.project": "resolved-project",
                    "com.docker.compose.oneoff": "False",
                }
            ),
        ],
    )
    def test_absent_ambiguous_or_unlabelled_output_returns_none(self, stdout):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=stdout)

            assert container_compose_ownership("resolved-project_backend") is None

    def test_nonzero_inspect_returns_none(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1, stdout="", stderr="missing")

            assert container_compose_ownership("resolved-project_backend") is None

    @pytest.mark.parametrize(
        "error",
        [
            subprocess.CalledProcessError(1, "docker"),
            subprocess.TimeoutExpired("docker", 5),
            FileNotFoundError(),
        ],
    )
    def test_docker_failure_returns_none(self, error):
        with patch("subprocess.run", side_effect=error):
            assert container_compose_ownership("resolved-project_backend") is None


class TestIsPortAvailable:
    """Tests for is_port_available function."""

    def test_port_available(self):
        """Test that an unused port is reported as available."""
        mock_socket = Mock()
        mock_socket.bind.return_value = None

        with patch("quickscale_cli.utils.docker_utils.socket.socket") as mock_factory:
            mock_factory.return_value = mock_socket

            result = is_port_available(54321)

        assert result is True
        mock_socket.bind.assert_called_once_with(("0.0.0.0", 54321))
        mock_socket.close.assert_called_once()

    def test_port_unavailable(self):
        """Test that a port in use is reported as unavailable."""
        mock_socket = Mock()
        mock_socket.bind.side_effect = OSError("Address already in use")

        with patch("quickscale_cli.utils.docker_utils.socket.socket") as mock_factory:
            mock_factory.return_value = mock_socket

            result = is_port_available(54322)

        assert result is False
        mock_socket.bind.assert_called_once_with(("0.0.0.0", 54322))
        mock_socket.close.assert_called_once()


class TestGetComposeProjectName:
    """Tests for get_compose_project_name function."""

    def test_environment_override_wins(self, tmp_path):
        """COMPOSE_PROJECT_NAME selects the Compose identity directly."""
        project = tmp_path / "directory-name"
        project.mkdir()

        assert (
            get_compose_project_name(
                project,
                environment={COMPOSE_PROJECT_ENV_VAR: "explicit-scope"},
            )
            == "explicit-scope"
        )

    def test_empty_environment_override_uses_directory_name(self, tmp_path):
        """An empty override leaves Compose's directory-derived name in place."""
        project = tmp_path / "My_App"
        project.mkdir()

        assert (
            get_compose_project_name(
                project,
                environment={COMPOSE_PROJECT_ENV_VAR: ""},
            )
            == "my_app"
        )

    def test_defaults_to_current_directory(self, tmp_path, monkeypatch):
        """The current directory is the project path when none is supplied."""
        project = tmp_path / "Some.Project"
        project.mkdir()
        monkeypatch.chdir(project)

        assert get_compose_project_name(environment={}) == "someproject"


def _compose_config_payload(
    *,
    name: str = "renamed-checkout",
    backend_container: str = "generated-slug_backend",
    published: str = "8123",
) -> dict:
    """Return the subset of ``docker compose config`` a caller consumes."""
    return {
        "name": name,
        "services": {
            "db": {"container_name": "generated-slug_db"},
            "backend": {
                "container_name": backend_container,
                "ports": [
                    {
                        "mode": "ingress",
                        "target": int(published),
                        "published": published,
                        "protocol": "tcp",
                    }
                ],
            },
        },
        "volumes": {
            "postgres_data": {"name": f"{name}_postgres_data"},
            "shared_media": {"name": "shared_media", "external": True},
        },
    }


class TestTwoCheckoutComposeTargets:
    """Two checkouts of one generated slug resolve distinct startup targets."""

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_same_slug_checkouts_get_distinct_projects_containers_and_ports(
        self, tmp_path
    ):
        identity = BackendImageIdentity(
            "quickscale-backend:sha256-" + "a" * 64,
            "a" * 64,
            b"",
        )
        compose = """\
services:
  backend:
    image: alpine
    container_name: "${QS_RESOURCE_PREFIX:-demo}_backend"
    ports:
      - "${PORT:-8000}:${PORT:-8000}"
"""
        targets = []
        for name, port in (("demo-a", "8111"), ("demo-b", "8112")):
            project = tmp_path / name
            project.mkdir()
            (project / "docker-compose.yml").write_text(compose)
            environment = build_backend_child_environment(
                identity,
                base_environment={**_clean_compose_environment(), "PORT": port},
                project_path=project,
            )
            resolved = resolve_compose_identity(project, environment=environment)
            assert resolved is not None
            targets.append(
                (
                    resolved.project_name,
                    resolved.container_name("backend"),
                    resolved.host_ports("backend"),
                )
            )

        assert targets[0][0] != targets[1][0]
        assert targets[0][1] != targets[1][1]
        assert targets[0][2] == (8111,)
        assert targets[1][2] == (8112,)


class TestResolveComposeIdentity:
    """Compose itself supplies the effective project and service identity."""

    def _project(self, tmp_path: Path) -> Path:
        project = tmp_path / "renamed-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text("services: {}\n")
        return project

    def test_reads_effective_project_service_containers_and_port(self, tmp_path):
        """A renamed checkout keeps the generated container names."""
        project = self._project(tmp_path)
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=json.dumps(_compose_config_payload())
            )
            identity = resolve_compose_identity(project)

        assert identity is not None
        assert identity.project_name == "renamed-checkout"
        assert identity.project_dir == project.resolve()
        assert identity.container_name("db") == "generated-slug_db"
        assert identity.container_name("backend") == "generated-slug_backend"
        assert identity.host_ports("backend") == (8123,)
        assert identity.volumes["postgres_data"].name == (
            "renamed-checkout_postgres_data"
        )
        assert identity.volumes["shared_media"].external is True
        assert len(identity.config_digest) == 64
        command = mock_run.call_args.args[0]
        assert command == ["docker", "compose", "config", "--format", "json"]
        assert mock_run.call_args.kwargs["cwd"] == project.resolve()
        assert len(identity.config_digest) == 64

    def test_dynamic_zero_publication_is_not_a_fixed_port(self, tmp_path):
        """A requested ephemeral port is not a fixed host publication."""
        project = self._project(tmp_path)
        payload = _compose_config_payload()
        payload["services"]["backend"]["ports"] = [
            {"mode": "ingress", "target": 8000, "published": "0", "protocol": "tcp"},
            {"mode": "ingress", "target": 8000, "published": "8123", "protocol": "tcp"},
        ]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=json.dumps(payload))
            identity = resolve_compose_identity(project)

        assert identity is not None
        assert identity.host_ports("backend") == (8123,)
        assert backend_host_port(identity) == 8123

    def test_only_a_dynamic_zero_publication_reports_no_fixed_port(self, tmp_path):
        project = self._project(tmp_path)
        payload = _compose_config_payload(published="0")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=json.dumps(payload))
            identity = resolve_compose_identity(project)

        assert identity is not None
        assert identity.host_ports("backend") == ()
        assert backend_host_port(identity) is None

    def test_frozen_config_preserves_explicit_unset_environment(self, tmp_path):
        """Compose's explicit-unset entry survives the frozen model."""
        project = self._project(tmp_path)
        payload = _compose_config_payload()
        payload["services"]["backend"]["environment"] = {
            "DATABASE_URL": None,
            "KEPT": "value",
        }
        raw = json.dumps(payload)
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=raw)
            identity = resolve_compose_identity(project)

        assert identity is not None
        frozen = json.loads(identity.config_json)
        assert frozen["services"]["backend"]["environment"] == {
            "DATABASE_URL": None,
            "KEPT": "value",
        }

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_frozen_model_does_not_gain_late_dotenv_environment(self, tmp_path):
        """A late dotenv value never enters the checked service environment."""
        project = tmp_path / "env-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text(
            "services:\n"
            "  backend:\n"
            "    image: busybox\n"
            "    environment:\n"
            "      - DATABASE_URL\n"
        )
        (project / ".env").write_text("")
        environment = _clean_compose_environment()
        identity = resolve_compose_identity(project, environment=environment)
        assert identity is not None

        frozen = json.loads(identity.config_json)
        assert frozen["services"]["backend"]["environment"] == {"DATABASE_URL": None}
        (project / ".env").write_text("DATABASE_URL=postgres://late\n")
        clean_environment = _clean_compose_environment()
        clean_environment["COMPOSE_DISABLE_ENV_FILE"] = "1"
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["docker", "compose", "-f", "-", "config", "--format", "json"],  # noqa: S607 - PATH-resolved executable by design
            input=identity.config_json,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=True,
        )
        payload = json.loads(result.stdout)
        assert payload["services"]["backend"]["environment"] == {"DATABASE_URL": None}

    def test_frozen_config_keeps_the_checked_services_active(self, tmp_path):
        """The launchable model drops the active-profile markers, not services."""
        project = self._project(tmp_path)
        payload = _compose_config_payload()
        payload["services"]["db"]["profiles"] = ["local-db"]
        raw = json.dumps(payload)
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=raw)
            identity = resolve_compose_identity(project)

        assert identity is not None
        frozen = json.loads(identity.config_json)
        assert set(frozen["services"]) == {"backend", "db"}
        assert "profiles" not in frozen["services"]["db"]
        assert identity.config_digest == hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_frozen_profile_model_keeps_the_checked_services(self, tmp_path):
        """Compose keeps the checked services when the frozen model is fed back."""
        project = tmp_path / "profile-checkout"
        project.mkdir()
        (project / "docker-compose.yml").write_text(
            "services:\n"
            "  backend:\n"
            "    image: busybox\n"
            "  db:\n"
            "    image: busybox\n"
            "    profiles: [local-db]\n"
            "volumes:\n"
            "  data:\n"
        )
        environment = _clean_compose_environment()
        environment["COMPOSE_PROFILES"] = "local-db"
        identity = resolve_compose_identity(project, environment=environment)

        assert identity is not None
        assert set(identity.services) == {"backend", "db"}
        clean_environment = _clean_compose_environment()
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["docker", "compose", "-f", "-", "config", "--format", "json"],  # noqa: S607 - PATH-resolved executable by design
            input=identity.config_json,
            capture_output=True,
            text=True,
            cwd=project,
            env=clean_environment,
            check=True,
        )
        assert set(json.loads(result.stdout)["services"]) == {"backend", "db"}

    def test_verifier_project_name_is_passed_as_an_explicit_flag(self, tmp_path):
        """The verifier identity is a flag, not an environment guess."""
        project = self._project(tmp_path)
        marker = "qs-sa117b-" + "d" * 32
        environment = {VERIFY_COMPOSE_PROJECT_ENV_VAR: marker}
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=json.dumps(_compose_config_payload())
            )
            resolve_compose_identity(project, environment=environment)

        command = mock_run.call_args.args[0]
        assert command[command.index("--project-name") + 1] == marker
        assert mock_run.call_args.kwargs["env"] == environment

    def test_compose_project_environment_is_forwarded(self, tmp_path):
        """COMPOSE_PROJECT_NAME wins without a redundant command-line flag."""
        project = self._project(tmp_path)
        environment = {"COMPOSE_PROJECT_NAME": "explicit-scope"}
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout=json.dumps(_compose_config_payload(name="explicit-scope")),
            )
            identity = resolve_compose_identity(project, environment=environment)

        assert identity is not None
        assert identity.project_name == "explicit-scope"
        assert "--project-name" not in mock_run.call_args.args[0]
        assert mock_run.call_args.kwargs["env"] == environment

    def test_compose_file_override_uses_composes_own_resolution(self, tmp_path):
        """COMPOSE_FILE is left to Compose so startup and lookup agree."""
        project = self._project(tmp_path)
        environment = {"COMPOSE_FILE": "infra/compose.yml"}
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=json.dumps(_compose_config_payload())
            )
            resolve_compose_identity(project, environment=environment)

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "config",
            "--format",
            "json",
        ]
        assert mock_run.call_args.kwargs["env"] == environment
        assert mock_run.call_args.kwargs["cwd"] == project.resolve()

    @pytest.mark.parametrize(
        "stdout",
        ["", "not-json", "[]", '{"name": "", "services": {}}', '{"name": "x"}'],
    )
    def test_unusable_compose_output_returns_none(self, tmp_path, stdout):
        """Malformed or incomplete output never becomes a guessed identity."""
        project = self._project(tmp_path)
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=stdout)
            assert resolve_compose_identity(project) is None

    def test_compose_failure_returns_none(self, tmp_path):
        """A failed Compose invocation fails closed."""
        project = self._project(tmp_path)
        with patch(
            "subprocess.run",
            side_effect=subprocess.CalledProcessError(1, "docker"),
        ):
            assert resolve_compose_identity(project) is None

    def test_missing_compose_file_returns_none_without_running_docker(self, tmp_path):
        """A non-project directory never invokes Docker."""
        with patch("subprocess.run") as mock_run:
            assert resolve_compose_identity(tmp_path) is None

        mock_run.assert_not_called()


def _port_owner_row(
    *,
    name: str = "myapp_backend",
    project: str = "myapp",
    ports: str = "0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp",
) -> str:
    """Format one ``docker ps`` row for the ownership probe."""
    return f"{name}\t{project}\t{ports}"


class TestPortPublishedByComposeProject:
    """Tests for port_published_by_compose_project function."""

    def test_matching_compose_project_publishing_port_is_owned(self):
        """The Compose project label plus the host binding proves ownership."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=_port_owner_row())

            assert port_published_by_compose_project(8000, "myapp") is True

            command = mock_run.call_args.args[0]
            assert command[:3] == ["docker", "ps", "--filter"]
            assert "publish=8000" in command
            assert command[command.index("--format") + 1] == (
                '{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Ports}}'
            )

    def test_foreign_compose_project_publishing_port_is_not_owned(self):
        """Another Compose project holding the same host port remains a conflict."""
        row = _port_owner_row(project="other-project")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=row)

            assert port_published_by_compose_project(8000, "myapp") is False

    def test_empty_compose_project_label_is_not_owned(self):
        """A container without the Compose project label is not our project."""
        row = _port_owner_row(project="")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=row)

            assert port_published_by_compose_project(8000, "myapp") is False

    def test_exposed_port_without_host_publication_is_not_owned(self):
        """An exposed-only port cannot be the process that binds the host port."""
        row = _port_owner_row(ports="8000/tcp")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=row)

            assert port_published_by_compose_project(8000, "myapp") is False

    def test_other_published_port_is_not_owned(self):
        """A matching project container must publish the exact requested port."""
        row = _port_owner_row(ports="0.0.0.0:8001->8001/tcp")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=row)

            assert port_published_by_compose_project(8000, "myapp") is False

    @pytest.mark.parametrize(
        "stdout",
        [
            "myapp_backend\t0.0.0.0:8000->8000/tcp",
            f"malformed\n{_port_owner_row()}",
            f"{_port_owner_row()}\nmalformed",
        ],
    )
    def test_malformed_output_fails_closed(self, stdout):
        """Malformed rows make the whole ownership result untrusted."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=stdout)

            assert port_published_by_compose_project(8000, "myapp") is False

    def test_any_matching_row_proves_ownership(self):
        """Earlier foreign containers cannot shadow the project's own container."""
        rows = "\n".join(
            [
                _port_owner_row(project="other-project"),
                _port_owner_row(),
            ]
        )

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=rows)

            assert port_published_by_compose_project(8000, "myapp") is True

    def test_empty_result_is_not_owned(self):
        """No published container means the port belongs to another process."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")

            assert port_published_by_compose_project(8000, "myapp") is False

    @pytest.mark.parametrize(
        "error",
        [
            subprocess.CalledProcessError(1, "docker"),
            subprocess.TimeoutExpired("docker", 5),
            FileNotFoundError(),
        ],
    )
    def test_docker_failure_is_not_owned(self, error):
        """Query failures fail closed to the explicit conflict refusal."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = error

            assert port_published_by_compose_project(8000, "myapp") is False


class TestWaitForPortRelease:
    """Tests for wait_for_port_release function."""

    def test_port_already_available(self):
        """Test when port is already available."""
        with patch(
            "quickscale_cli.utils.docker_utils.is_port_available", return_value=True
        ) as mock_is_available:
            result = wait_for_port_release(54323, timeout=1.0)

        assert result is True
        mock_is_available.assert_called_once_with(54323)

    def test_port_becomes_available(self):
        """Test when port becomes available during wait."""
        with (
            patch(
                "quickscale_cli.utils.docker_utils.is_port_available",
                side_effect=[False, False, True],
            ) as mock_is_available,
            patch("quickscale_cli.utils.docker_utils.time.sleep") as mock_sleep,
        ):
            result = wait_for_port_release(54324, timeout=2.0, interval=0.2)

        assert result is True
        assert mock_is_available.call_count == 3
        assert mock_sleep.call_count == 2

    def test_port_timeout(self):
        """Test timeout when port never becomes available."""
        with (
            patch(
                "quickscale_cli.utils.docker_utils.is_port_available",
                return_value=False,
            ),
            patch("quickscale_cli.utils.docker_utils.time.sleep"),
        ):
            result = wait_for_port_release(54325, timeout=0.5, interval=0.1)

        assert result is False


class TestGetPortFromEnv:
    """Tests for get_port_from_env function."""

    @pytest.fixture(autouse=True)
    def _no_compose_identity(self, monkeypatch):
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: None,
        )

    def test_default_port(self):
        """Test that default port is 8000."""
        import os

        # Ensure PORT is not set
        original = os.environ.pop("PORT", None)
        try:
            result = get_port_from_env()
            assert result == 8000
        finally:
            if original is not None:
                os.environ["PORT"] = original

    def test_custom_port_from_env(self):
        """Test reading custom port from environment."""
        import os

        original = os.environ.get("PORT")
        try:
            os.environ["PORT"] = "9000"
            result = get_port_from_env()
            assert result == 9000
        finally:
            if original is not None:
                os.environ["PORT"] = original
            else:
                os.environ.pop("PORT", None)

    def test_uses_composes_effective_published_port(self, monkeypatch):
        """Compose's resolved .env PORT wins over the process fallback."""
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: ComposeIdentity(
                "resolved-project",
                Path("."),
                {
                    "backend": ComposeServiceIdentity(
                        "backend", "generated-slug_backend", (8123,)
                    )
                },
            ),
        )

        assert get_port_from_env(environment={"PORT": "9000"}) == 8123

    def test_falls_back_to_the_supplied_environment(self, monkeypatch, tmp_path):
        """Without Compose, PORT in the supplied environment is the fallback."""
        assert get_port_from_env(tmp_path, environment={"PORT": "9001"}) == 9001

    def test_strict_port_refuses_an_unresolved_compose_project(
        self, monkeypatch, tmp_path
    ):
        """A present but unreadable Compose model is not a port guess."""
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            lambda *args, **kwargs: None,
        )

        with pytest.raises(ComposeIdentityUnavailableError, match="Could not resolve"):
            get_port_from_env(tmp_path, strict=True)

    def test_invalid_port_raises_value_error(self):
        """Test that invalid port values fail hard with a descriptive error."""
        import os

        original = os.environ.get("PORT")
        try:
            os.environ["PORT"] = "invalid"
            with pytest.raises(
                ValueError,
                match=r"PORT environment variable must be an integer, got 'invalid'",
            ):
                get_port_from_env()
        finally:
            if original is not None:
                os.environ["PORT"] = original
            else:
                os.environ.pop("PORT", None)
