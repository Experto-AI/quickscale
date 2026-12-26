"""Tests for module_commands.py - module management functionality."""

from pathlib import Path
import datetime as _datetime
import subprocess
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_cli.commands._module_update as _module_update
import quickscale_cli.commands._module_update_guard as _module_update_guard
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands.interaction as _interaction
import quickscale_core.project_state_manager as _project_state_manager
from unittest.mock import Mock, patch

import click
import pytest
import yaml
from contextlib import ExitStack

from quickscale_core import __version__ as CORE_VERSION
from quickscale_cli.commands.module_config import ModuleConfigurator
from quickscale_core.manifest.loader import (
    ManifestError,
    load_project_contract_vintage,
)
from quickscale_core.utils.git_utils import GitError


from quickscale_cli.commands._module_shared import (
    APPLY_MODULE_EXECUTION_MODE,
    _check_auth_module_migrations,
    _resolve_embedded_module_install_path,
    _apply_state_module_version,
    _validate_git_environment,
    _validate_module_not_exists,
    _validate_remote_branch,
    _validate_update_environment,
    ModuleEmbedProvenance,
)
from quickscale_cli.commands._module_update_io import _commit_module_update_set
from quickscale_cli.commands._module_update_journal import _ModuleUpdateTarget
from quickscale_cli.commands._module_embed import (
    _install_module_dependencies,
    _perform_module_embed,
    embed_module,
)
from quickscale_cli.commands.module_output import _print_installation_error
from quickscale_cli.commands._module_update import (
    _update_single_module,
    update,
)
from quickscale_cli.commands._module_push import push

_ADOPTED_CONTRACT_STEPS = [step.id for step in load_project_contract_vintage().steps]


def _write_auth_route_contract_target(project: Path) -> None:
    """Write the shipped auth URLconf evidence an adopted contract step checks."""
    target = (
        project / "modules" / "auth" / "src" / "quickscale_modules_auth" / "urls.py"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "from django.urls import path\n\nfrom quickscale_modules_auth.views import (\n",
        encoding="utf-8",
    )


@pytest.fixture(autouse=True)
def _stub_default_split_tag_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep legacy embed tests hermetic; focused tag tests opt in explicitly."""
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.check_remote_tag_exists",
        lambda remote, tag: True,
    )
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        lambda remote, tag: "a" * 40,
    )


class TestValidateGitEnvironment:
    """Tests for _validate_git_environment function."""

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_valid_environment(self, mock_clean, mock_repo):
        """Test validation passes when git repo is clean."""
        mock_repo.return_value = True
        mock_clean.return_value = True

        result = _validate_git_environment()

        assert result is True
        mock_repo.assert_called_once()
        mock_clean.assert_called_once()
        assert mock_clean.call_args.kwargs["ignored_paths"] == (
            ".quickscale/apply-recovery.yml",
        )

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_apply_recovery_pointer_does_not_block_embed(self, mock_clean, mock_repo):
        """QuickScale's own recovery pointer is not a user working-tree change."""
        mock_repo.return_value = True
        mock_clean.return_value = True

        assert _validate_git_environment() is True
        assert mock_clean.call_args.kwargs["ignored_paths"] == (
            ".quickscale/apply-recovery.yml",
        )

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    def test_not_git_repo(self, mock_repo):
        """Test validation fails when not a git repository."""
        mock_repo.return_value = False

        result = _validate_git_environment()

        assert result is False

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_dirty_working_directory(self, mock_clean, mock_repo):
        """Test validation fails when working directory has uncommitted changes."""
        mock_repo.return_value = True
        mock_clean.return_value = False

        result = _validate_git_environment()

        assert result is False


class TestValidateModuleNotExists:
    """Tests for _validate_module_not_exists function."""

    def test_module_does_not_exist(self, tmp_path):
        """Test validation passes when module doesn't exist."""
        result = _validate_module_not_exists(tmp_path, "auth")

        assert result is True

    def test_module_already_exists(self, tmp_path):
        """Test validation fails when module already exists."""
        # Create module directory
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)

        result = _validate_module_not_exists(tmp_path, "auth")

        assert result is False


class TestValidateRemoteBranch:
    """Tests for _validate_remote_branch function."""

    @patch("quickscale_core.utils.git_repo.check_remote_branch_exists")
    def test_branch_exists(self, mock_check):
        """Test validation passes when branch exists on remote."""
        mock_check.return_value = True

        result = _validate_remote_branch(
            "https://example.com/repo.git", "splits/auth-module", "auth"
        )

        assert result is True
        mock_check.assert_called_once_with(
            "https://example.com/repo.git", "splits/auth-module"
        )

    @patch("quickscale_core.utils.git_repo.check_remote_branch_exists")
    def test_branch_does_not_exist(self, mock_check):
        """Test validation fails when branch doesn't exist."""
        mock_check.return_value = False

        result = _validate_remote_branch(
            "https://example.com/repo.git", "splits/nonexistent-module", "nonexistent"
        )

        assert result is False


class TestCheckAuthModuleMigrations:
    """Tests for _check_auth_module_migrations function."""

    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    def test_no_migrations_run(self, mock_assess):
        """Test check passes when no migrations have been run."""
        mock_assess.return_value = Mock(
            compatible=True,
            incompatible=False,
            unverifiable=False,
            reason="compatible",
        )

        result = _check_auth_module_migrations(Path("/tmp"), non_interactive=True)

        assert result is True

    @patch("quickscale_cli.utils.auth_migration.format_auth_migration_remediation")
    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    def test_migrations_exist_non_interactive(self, mock_assess, mock_remediation):
        """Test check fails in non-interactive mode when migrations exist."""
        mock_assess.return_value = Mock(
            compatible=False,
            incompatible=True,
            unverifiable=False,
            reason="incompatible",
        )
        mock_remediation.return_value = "fix steps"

        result = _check_auth_module_migrations(Path("/tmp"), non_interactive=True)

        assert result is False

    @patch("quickscale_cli.utils.auth_migration.format_auth_migration_remediation")
    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    def test_unverifiable_non_interactive_strict(
        self,
        mock_assess,
        mock_remediation,
    ):
        """Test unverifiable state fails in strict non-interactive mode."""
        mock_assess.return_value = Mock(
            compatible=False,
            incompatible=False,
            unverifiable=True,
            status="unverifiable",
            reason="connection refused",
        )
        mock_remediation.return_value = "fix steps"

        result = _check_auth_module_migrations(Path("/tmp"), non_interactive=True)

        assert result is False

    @patch("quickscale_cli.utils.auth_migration.format_auth_migration_remediation")
    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    def test_unverifiable_non_interactive_allowed(
        self,
        mock_assess,
        mock_remediation,
    ):
        """Test unverifiable state can continue when explicitly allowed."""
        mock_assess.return_value = Mock(
            compatible=False,
            incompatible=False,
            unverifiable=True,
            status="unverifiable",
            reason="connection refused",
        )
        mock_remediation.return_value = "fix steps"

        result = _check_auth_module_migrations(
            Path("/tmp"),
            non_interactive=True,
            allow_unverifiable_auth_state=True,
        )

        assert result is True

    @patch("quickscale_cli.utils.auth_migration.format_auth_migration_remediation")
    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    @patch("click.confirm")
    def test_migrations_exist_user_confirms(
        self,
        mock_confirm,
        mock_assess,
        mock_remediation,
    ):
        """Test check passes when user confirms to continue despite migrations."""
        mock_assess.return_value = Mock(
            compatible=False,
            incompatible=True,
            unverifiable=False,
            reason="incompatible",
        )
        mock_remediation.return_value = "fix steps"
        mock_confirm.return_value = True

        result = _check_auth_module_migrations(Path("/tmp"), non_interactive=False)

        assert result is True

    @patch("quickscale_cli.utils.auth_migration.format_auth_migration_remediation")
    @patch("quickscale_cli.utils.auth_migration.assess_auth_migration_state")
    @patch("click.confirm")
    def test_migrations_exist_user_cancels(
        self,
        mock_confirm,
        mock_assess,
        mock_remediation,
    ):
        """Test check fails when user cancels."""
        mock_assess.return_value = Mock(
            compatible=False,
            incompatible=True,
            unverifiable=False,
            reason="incompatible",
        )
        mock_remediation.return_value = "fix steps"
        mock_confirm.return_value = False

        result = _check_auth_module_migrations(Path("/tmp"), non_interactive=False)

        assert result is False


class TestPerformModuleEmbed:
    """Tests for _perform_module_embed function."""

    @patch("quickscale_cli.commands._module_embed._sync_module_dependencies")
    @patch("quickscale_cli.commands._module_embed._install_module_dependencies")
    @patch("quickscale_core.config.add_module")
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_add")
    @patch(
        "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
        return_value=(True, "ok"),
    )
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_successful_embed_without_configurator(
        self,
        mock_wiring,
        mock_subtree,
        mock_add_module,
        mock_install,
        mock_sync_dependencies,
        tmp_path,
        capsys,
    ):
        """Test successful module embedding without configurator."""
        mock_sync_dependencies.return_value = True
        mock_install.return_value = True
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()
        (module_dir / "module.yml").write_text(
            f'name: auth\nversion: "{CORE_VERSION}"\n'
        )

        result = _perform_module_embed(
            tmp_path,
            "auth",
            "https://example.com/repo.git",
            "splits/auth-module",
            {},
            source_ref="a" * 40,
            selected_ref=f"splits/auth-module/{CORE_VERSION}",
        )

        assert result[0] is True
        assert result[1] is not None
        mock_subtree.assert_called_once()
        mock_add_module.assert_called_once_with(
            module_name="auth",
            prefix="modules/auth",
            branch="splits/auth-module",
            version=CORE_VERSION,
            project_path=tmp_path,
        )
        mock_sync_dependencies.assert_called_once_with(tmp_path, {"auth": {}})
        mock_install.assert_called_once_with(tmp_path, "auth")
        mock_wiring.assert_called_once_with(
            tmp_path, module_names=["auth"], option_overrides={"auth": {}}
        )
        output = capsys.readouterr().out
        assert f"Selected ref: splits/auth-module/{CORE_VERSION}" in output
        assert "Branch: splits/auth-module" not in output

    @patch("quickscale_cli.commands._module_embed._sync_module_dependencies")
    @patch("quickscale_cli.commands._module_embed._install_module_dependencies")
    @patch("quickscale_core.config.add_module")
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_add")
    @patch(
        "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
        return_value=(True, "ok"),
    )
    def test_embed_with_configurator(
        self,
        mock_wiring,
        mock_subtree,
        mock_add_module,
        mock_install,
        mock_sync_dependencies,
        tmp_path,
    ):
        """Test embedding with module configurator."""
        mock_sync_dependencies.return_value = True
        mock_install.return_value = True
        module_dir = tmp_path / "modules" / "blog"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: blog\nversion: "{CORE_VERSION}"\n'
        )

        configurator = Mock(return_value={})

        with patch(
            "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
            {"blog": ModuleConfigurator(name="blog", configure=configurator)},
        ):
            result = _perform_module_embed(
                tmp_path,
                "blog",
                "https://example.com/repo.git",
                "splits/blog-module",
                {"some": "config"},
                source_ref="a" * 40,
            )

        assert result[0] is True
        assert result[1] is not None
        mock_wiring.assert_called_once_with(
            tmp_path,
            module_names=["blog"],
            option_overrides={"blog": {"some": "config"}},
        )
        mock_sync_dependencies.assert_called_once_with(
            tmp_path,
            {"blog": {"some": "config"}},
        )

    @patch("quickscale_cli.commands._module_embed._sync_module_dependencies")
    @patch("quickscale_cli.commands._module_embed._install_module_dependencies")
    @patch("quickscale_core.config.add_module")
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_add")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_embed_dependency_installation_fails(
        self,
        mock_subtree,
        mock_add_module,
        mock_install,
        mock_sync_dependencies,
        tmp_path,
    ):
        """Test embedding fails when dependency installation fails."""
        mock_sync_dependencies.return_value = True
        mock_install.return_value = False
        module_dir = tmp_path / "modules" / "listings"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()
        (module_dir / "module.yml").write_text(
            f'name: listings\nversion: "{CORE_VERSION}"\n'
        )

        result = _perform_module_embed(
            tmp_path,
            "listings",
            "https://example.com/repo.git",
            "splits/listings-module",
            {},
            source_ref="a" * 40,
        )

        assert result == (False, None)

    @patch("quickscale_cli.commands._module_embed._install_module_dependencies")
    @patch("quickscale_core.config.add_module")
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_add")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_embed_fails_when_embedded_manifest_is_invalid(
        self, mock_subtree, mock_add_module, mock_install, tmp_path
    ):
        """Embedding should fail fast when the embedded module manifest is malformed."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text("- invalid\n- list\n")

        result = _perform_module_embed(
            tmp_path,
            "auth",
            "https://example.com/repo.git",
            "splits/auth-module",
            {},
            source_ref="a" * 40,
        )

        assert result == (False, None)
        mock_add_module.assert_not_called()
        mock_install.assert_not_called()

    def test_apply_mode_does_not_run_standalone_wiring_manager(
        self,
        tmp_path,
    ):
        """Apply embeds defer the single managed-wiring pass to apply orchestration."""

        def _fake_subtree_add(*, prefix: str, remote: str, branch: str, squash: bool):
            del remote, branch, squash
            module_dir = tmp_path / prefix
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "module.yml").write_text(
                f'name: blog\nversion: "{CORE_VERSION}"\n'
            )

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
                side_effect=_fake_subtree_add,
            ),
            patch(
                "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring"
            ) as mock_wiring,
        ):
            result = _perform_module_embed(
                tmp_path,
                "blog",
                "https://example.com/repo.git",
                "splits/blog-module",
                {"enabled": True},
                source_ref="a" * 40,
                sync_dependencies=False,
                install_dependencies=False,
                execution_mode=APPLY_MODULE_EXECUTION_MODE,
            )

        assert result[0] is True
        mock_wiring.assert_not_called()

    @patch("quickscale_cli.commands._module_embed._sync_module_dependencies")
    @patch("quickscale_cli.commands._module_embed._install_module_dependencies")
    @patch("quickscale_core.config.add_module")
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_add")
    @patch(
        "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
        return_value=(True, "ok"),
    )
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_source_ref_forwarded_to_subtree_add_and_provenance_returned(
        self,
        mock_wiring,
        mock_subtree,
        mock_add_module,
        mock_install,
        mock_sync_dependencies,
        tmp_path,
        capsys,
    ):
        """Phase 1: source_ref binds subtree add and populates provenance."""
        mock_sync_dependencies.return_value = True
        mock_install.return_value = True
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()
        (module_dir / "module.yml").write_text(
            f'name: auth\nversion: "{CORE_VERSION}"\n'
        )

        resolved_sha = "b" * 40
        success, provenance = _perform_module_embed(
            tmp_path,
            "auth",
            "https://example.com/repo.git",
            "splits/auth-module",
            {},
            source_ref=resolved_sha,
            selected_ref="feature/preseal-auth",
        )

        assert success is True
        # subtree add received the resolved SHA, not the branch name
        mock_subtree.assert_called_once_with(
            prefix="modules/auth",
            remote="https://example.com/repo.git",
            branch=resolved_sha,
            squash=True,
        )
        # provenance carries the same source_ref and tracking metadata
        assert provenance is not None
        assert provenance.source_ref == resolved_sha
        assert provenance.tracking_branch == "splits/auth-module"
        assert provenance.module_name == "auth"
        assert provenance.prefix == "modules/auth"
        assert provenance.installed_version == CORE_VERSION
        assert provenance.selected_ref == "feature/preseal-auth"
        mock_wiring.assert_called_once()
        assert "Selected ref: feature/preseal-auth" in capsys.readouterr().out


class TestModuleVersionMismatchEnforcement:
    """Tests for Phase 3 version mismatch enforcement in embed and update paths."""

    def test_embed_fails_on_version_mismatch(self, tmp_path: Path) -> None:
        """Embed must fail when the module version predates the core version."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.86.0"\n')

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
            ),
            patch(
                "quickscale_core.config.add_module",
            ) as spy_add_module,
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ) as spy_sync_deps,
            patch(
                "quickscale_cli.commands._module_embed._install_module_dependencies",
                return_value=True,
            ) as spy_install,
            patch(
                "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
                {},
            ),
        ):
            success, provenance = _perform_module_embed(
                tmp_path,
                "auth",
                "https://example.com/repo.git",
                "splits/auth-module",
                {},
                source_ref="a" * 40,
                sync_dependencies=True,
                install_dependencies=True,
            )

        assert success is False
        assert provenance is None
        # No standalone tracking, dependency sync, or install continuation
        # when version mismatch is detected before those paths.
        spy_add_module.assert_not_called()
        spy_sync_deps.assert_not_called()
        spy_install.assert_not_called()

    def test_apply_embed_cleans_up_on_version_mismatch(self, tmp_path: Path) -> None:
        """Apply embed must clean up partial artifacts on version mismatch."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        module_yml = module_dir / "module.yml"
        module_yml.write_text('name: auth\nversion: "0.86.0"\n')

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
            ),
            patch(
                "quickscale_core.config.add_module",
            ) as spy_add_module,
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ) as spy_sync_deps,
            patch(
                "quickscale_cli.commands._module_embed._install_module_dependencies",
                return_value=True,
            ) as spy_install,
            patch(
                "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
                {},
            ),
        ):
            success, provenance = _perform_module_embed(
                tmp_path,
                "auth",
                "https://example.com/repo.git",
                "splits/auth-module",
                {},
                source_ref="a" * 40,
                sync_dependencies=True,
                install_dependencies=True,
                execution_mode=APPLY_MODULE_EXECUTION_MODE,
            )

        assert success is False
        assert provenance is None
        # The partial embed directory must be cleaned up.
        assert not (tmp_path / "modules" / "auth").exists()
        # No tracking or dependency continuation when version mismatch
        # is detected before those paths.
        spy_add_module.assert_not_called()
        spy_sync_deps.assert_not_called()
        spy_install.assert_not_called()

    def test_embed_accepts_matching_version(self, tmp_path: Path) -> None:
        """Embed must succeed when the module version matches the core version."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: auth\nversion: "{CORE_VERSION}"\n'
        )

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
            ),
            patch(
                "quickscale_core.config.add_module",
            ),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_embed._install_module_dependencies",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
                return_value=(True, "ok"),
            ),
            patch(
                "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
                {},
            ),
        ):
            success, provenance = _perform_module_embed(
                tmp_path,
                "auth",
                "https://example.com/repo.git",
                "splits/auth-module",
                {},
                source_ref="a" * 40,
            )

        assert success is True

    # ------------------------------------------------------------------
    # standalone / apply embed rejects non-canonical versions
    # ------------------------------------------------------------------

    def test_standalone_embed_rejects_noncanonical_manifest_version(
        self, tmp_path: Path
    ) -> None:
        """Standalone embed must fail when the embedded module's manifest
        version has a non-canonical (leading-zero) spelling."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.87.00"\n')

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
            ),
            patch(
                "quickscale_core.config.add_module",
            ) as spy_add_module,
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ) as spy_sync_deps,
            patch(
                "quickscale_cli.commands._module_embed._install_module_dependencies",
                return_value=True,
            ) as spy_install,
            patch(
                "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
                {},
            ),
        ):
            success, provenance = _perform_module_embed(
                tmp_path,
                "auth",
                "https://example.com/repo.git",
                "splits/auth-module",
                {},
                source_ref="a" * 40,
                sync_dependencies=True,
                install_dependencies=True,
            )

        assert success is False
        assert provenance is None
        # No standalone tracking or dependency continuation when
        # non-canonical version is detected before those paths.
        spy_add_module.assert_not_called()
        spy_sync_deps.assert_not_called()
        spy_install.assert_not_called()

    def test_apply_embed_cleanup_on_noncanonical_manifest_version(
        self, tmp_path: Path
    ) -> None:
        """Apply embed must clean up partial artifacts when the embedded
        manifest version is non-canonical."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        module_yml = module_dir / "module.yml"
        module_yml.write_text('name: auth\nversion: "0.87.00"\n')

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_add",
            ),
            patch(
                "quickscale_core.config.add_module",
            ) as spy_add_module,
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ) as spy_sync_deps,
            patch(
                "quickscale_cli.commands._module_embed._install_module_dependencies",
                return_value=True,
            ) as spy_install,
            patch(
                "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
                {},
            ),
        ):
            success, provenance = _perform_module_embed(
                tmp_path,
                "auth",
                "https://example.com/repo.git",
                "splits/auth-module",
                {},
                source_ref="a" * 40,
                sync_dependencies=True,
                install_dependencies=True,
                execution_mode=APPLY_MODULE_EXECUTION_MODE,
            )

        assert success is False
        assert provenance is None
        # The partial embed directory must be cleaned up.
        assert not (tmp_path / "modules" / "auth").exists()
        # No tracking or dependency continuation when non-canonical version
        # is detected before those paths.
        spy_add_module.assert_not_called()
        spy_sync_deps.assert_not_called()
        spy_install.assert_not_called()


class TestInstallModuleDependencies:
    """Tests for _install_module_dependencies function."""

    def test_resolve_embedded_module_install_path_prefers_nested_split_package(
        self,
        tmp_path,
    ):
        """Split-repo module layouts should keep using the nested package path."""
        module_dir = tmp_path / "modules" / "auth"
        nested_dir = module_dir / "quickscale_modules" / "auth"
        nested_dir.mkdir(parents=True)
        (nested_dir / "pyproject.toml").touch()
        (module_dir / "pyproject.toml").touch()

        resolved = _resolve_embedded_module_install_path(tmp_path, "auth")

        assert resolved == nested_dir

    def test_resolve_embedded_module_install_path_supports_root_package_layout(
        self,
        tmp_path,
    ):
        """Packaged modules like analytics should install from the module root."""
        module_dir = tmp_path / "modules" / "analytics"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        resolved = _resolve_embedded_module_install_path(tmp_path, "analytics")

        assert resolved == module_dir

    def test_resolve_embedded_module_install_path_returns_none_without_pyproject(
        self,
        tmp_path,
    ):
        """Modules without Python packaging metadata should skip Poetry install."""
        module_dir = tmp_path / "modules" / "static_assets"
        module_dir.mkdir(parents=True)

        resolved = _resolve_embedded_module_install_path(tmp_path, "static_assets")

        assert resolved is None

    @patch("subprocess.run")
    def test_successful_installation(self, mock_run, tmp_path, monkeypatch):
        """Test successful dependency installation."""
        # Create module directory
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        fake_venv = "/tmp/quickscale-root-venv"
        monkeypatch.setenv("VIRTUAL_ENV", fake_venv)
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", f"{fake_venv}/bin:/usr/bin:/bin")
        monkeypatch.setenv("POETRY_CACHE_DIR", "/tmp/worker-cache")

        mock_run.side_effect = [
            Mock(returncode=0, stderr="", stdout=""),
            Mock(returncode=0, stderr="", stdout=""),
        ]

        result = _install_module_dependencies(tmp_path, "auth")

        assert result is True
        assert mock_run.call_count == 2
        assert mock_run.call_args_list[0][0][0] == ["poetry", "lock"]
        assert mock_run.call_args_list[1][0][0] == ["poetry", "install"]
        lock_env = mock_run.call_args_list[0].kwargs["env"]
        install_env = mock_run.call_args_list[1].kwargs["env"]
        assert lock_env is install_env
        assert "VIRTUAL_ENV" not in lock_env
        assert "POETRY_ACTIVE" not in lock_env
        assert f"{fake_venv}/bin" not in lock_env["PATH"].split(":")
        assert lock_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"
        assert lock_env["POETRY_CACHE_DIR"] == "/tmp/worker-cache"

    @patch("subprocess.run")
    def test_root_module_path_detection(self, mock_run, tmp_path):
        """Root-package modules should still install successfully."""
        module_dir = tmp_path / "modules" / "analytics"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        mock_run.side_effect = [
            Mock(returncode=0, stderr="", stdout=""),
            Mock(returncode=0, stderr="", stdout=""),
        ]

        result = _install_module_dependencies(tmp_path, "analytics")

        assert result is True
        assert mock_run.call_args_list[0][0][0] == ["poetry", "lock"]
        assert mock_run.call_args_list[1][0][0] == ["poetry", "install"]

    @patch("subprocess.run")
    def test_skips_install_when_no_python_package_detected(self, mock_run, tmp_path):
        """Modules without a Python package should skip Poetry installation cleanly."""
        module_dir = tmp_path / "modules" / "docs_only"
        module_dir.mkdir(parents=True)

        result = _install_module_dependencies(tmp_path, "docs_only")

        assert result is True
        mock_run.assert_not_called()

    def test_module_directory_not_found(self, tmp_path):
        """Test installation fails when module directory doesn't exist."""
        result = _install_module_dependencies(tmp_path, "nonexistent")

        assert result is False

    @patch("subprocess.run")
    def test_poetry_lock_fails(self, mock_run, tmp_path):
        """Test installation fails when poetry lock fails."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        mock_run.return_value = Mock(returncode=1, stderr="Error", stdout="")

        result = _install_module_dependencies(tmp_path, "auth")

        assert result is False

    @patch("subprocess.run")
    def test_poetry_install_fails(self, mock_run, tmp_path):
        """Test installation fails when poetry install fails."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        mock_run.side_effect = [
            Mock(returncode=0, stderr="", stdout=""),
            Mock(returncode=1, stderr="Install error", stdout=""),
        ]

        result = _install_module_dependencies(tmp_path, "auth")

        assert result is False

    @patch("subprocess.run")
    def test_nested_module_path_detection(self, mock_run, tmp_path):
        """Nested module layouts should still install successfully."""
        # Create nested module structure
        module_dir = tmp_path / "modules" / "auth"
        nested_dir = module_dir / "quickscale_modules" / "auth"
        nested_dir.mkdir(parents=True)
        (nested_dir / "pyproject.toml").touch()

        mock_run.side_effect = [
            Mock(returncode=0, stderr="", stdout=""),
            Mock(returncode=0, stderr="", stdout=""),
        ]

        result = _install_module_dependencies(tmp_path, "auth")

        assert result is True
        assert mock_run.call_args_list[0][0][0] == ["poetry", "lock"]
        assert mock_run.call_args_list[1][0][0] == ["poetry", "install"]

    @patch("subprocess.run")
    def test_subprocess_exception(self, mock_run, tmp_path):
        """Test handling of subprocess exceptions (CalledProcessError)."""
        import subprocess

        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").touch()

        # Use CalledProcessError which is the actual exception subprocess.run can raise
        mock_run.side_effect = subprocess.CalledProcessError(1, ["poetry", "add"])

        result = _install_module_dependencies(tmp_path, "auth")

        assert result is False


class TestPrintInstallationError:
    """Tests for _print_installation_error function."""

    def test_error_message_printed(self, tmp_path):
        """Test that error details are printed correctly."""
        result = Mock(stderr="Error output", stdout="Standard output")

        # Should not raise - just print to console
        _print_installation_error(tmp_path, "auth", result)


class TestEmbedModule:
    """Tests for embed_module function."""

    def test_standalone_embed_fails_closed_when_git_status_is_unavailable(
        self, tmp_path
    ):
        """Standalone embedding must stop when cleanliness cannot be checked."""
        with (
            patch(
                "quickscale_cli.commands.module_output._validate_embed_theme",
                return_value=True,
            ),
            patch(
                "quickscale_core.utils.git_repo.is_git_repo",
                return_value=True,
            ),
            patch(
                "quickscale_core.utils.git_repo.is_working_directory_clean",
                side_effect=GitError("status unavailable"),
            ),
            patch(
                "quickscale_cli.commands._module_shared._validate_remote_branch"
            ) as mock_remote,
        ):
            result = embed_module("auth", tmp_path)

        assert result is False
        mock_remote.assert_not_called()

    def test_standalone_embed_regenerates_managed_wiring_immediately(self, tmp_path):
        """Standalone embed should keep its immediate managed-wiring pass."""
        module_dir = tmp_path / "modules" / "blog"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: blog\nversion: "{CORE_VERSION}"\n'
        )

        with (
            patch(
                "quickscale_cli.commands._module_shared._validate_git_environment",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_shared._validate_module_not_exists",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_shared._validate_remote_branch",
                return_value=True,
            ),
            patch(
                "quickscale_core.utils.git_tags.check_remote_tag_exists",
                return_value=True,
            ),
            patch(
                "quickscale_core.utils.git_tags.resolve_remote_tag",
                return_value="a" * 40,
            ),
            patch("quickscale_core.utils.git_subtree.run_git_subtree_add"),
            patch("quickscale_core.config.add_module"),
            patch(
                "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
                return_value=(True, "ok"),
            ) as mock_regenerate,
        ):
            result = embed_module(
                "blog",
                tmp_path,
                non_interactive=True,
                sync_dependencies=False,
                install_dependencies=False,
            )

        assert result is True
        mock_regenerate.assert_called_once()
        assert mock_regenerate.call_args.kwargs["module_names"] == ["blog"]
        assert mock_regenerate.call_args.kwargs["option_overrides"] == {
            "blog": {
                "enabled": True,
                "posts_per_page": 10,
                "rss_enabled": True,
                "api_rate_limit": "5/hour",
                "api_upload_max_bytes": 10485760,
                "api_upload_max_width": 4096,
                "api_upload_max_height": 4096,
                "api_allowed_image_formats": ["PNG", "JPEG", "WEBP", "GIF"],
            }
        }

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_billing_module_uses_standard_readiness_path(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_perform,
        tmp_path,
        capsys,
    ):
        """Billing should no longer be blocked by a stale standalone special case."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)

        with (
            patch(
                "quickscale_core.utils.git_tags.check_remote_tag_exists",
                return_value=True,
            ),
            patch(
                "quickscale_core.utils.git_tags.resolve_remote_tag",
                return_value="a" * 40,
            ),
        ):
            result = embed_module("billing", tmp_path)
        captured = capsys.readouterr()

        assert result is True
        assert "internal packaged Phase 1 foundation" not in captured.err
        assert (
            "Billing remains excluded from public quickscale embed" not in captured.err
        )
        mock_remote.assert_not_called()
        mock_perform.assert_called_once()

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._check_auth_module_migrations")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_successful_embed(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_auth_check,
        mock_perform,
        tmp_path,
    ):
        """Test successful module embedding."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_auth_check.return_value = True
        mock_perform.return_value = (True, None)

        result = embed_module("auth", tmp_path, non_interactive=True)

        assert result is True
        mock_perform.assert_called_once()

    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_git_validation_fails(self, mock_git_env, tmp_path):
        """Test embedding fails when git validation fails."""
        mock_git_env.return_value = False

        result = embed_module("auth", tmp_path)

        assert result is False

    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_module_already_exists(self, mock_git_env, mock_not_exists, tmp_path):
        """Test embedding fails when module already exists."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = False

        result = embed_module("auth", tmp_path)

        assert result is False

    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_remote_branch_not_found(
        self, mock_git_env, mock_not_exists, mock_remote, tmp_path
    ):
        """Test embedding fails when remote branch doesn't exist."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = False

        result = embed_module("auth", tmp_path)

        assert result is False

    @patch("quickscale_cli.commands._module_shared._check_auth_module_migrations")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_auth_migration_check_fails(
        self, mock_git_env, mock_not_exists, mock_remote, mock_auth_check, tmp_path
    ):
        """Test embedding fails when auth migration check fails."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_auth_check.return_value = False

        result = embed_module("auth", tmp_path, non_interactive=True)

        assert result is False

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._check_auth_module_migrations")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_auth_migration_allow_unverifiable_forwarded(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_auth_check,
        mock_perform,
        tmp_path,
    ):
        """Test embed_module forwards allow_unverifiable_auth_state to guardrail."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_auth_check.return_value = True
        mock_perform.return_value = (True, None)

        result = embed_module(
            "auth",
            tmp_path,
            non_interactive=True,
            allow_unverifiable_auth_state=True,
        )

        assert result is True
        mock_auth_check.assert_called_once_with(tmp_path, True, True)

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._check_auth_module_migrations")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_auth_migration_check_can_be_skipped(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_auth_check,
        mock_perform,
        tmp_path,
    ):
        """Test embed_module can bypass auth migration check when requested."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)

        result = embed_module(
            "auth",
            tmp_path,
            non_interactive=True,
            skip_auth_migration_check=True,
        )

        assert result is True
        mock_auth_check.assert_not_called()

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_git_error_handling(
        self, mock_git_env, mock_not_exists, mock_remote, mock_perform, tmp_path
    ):
        """Test handling of GitError during embedding."""
        from quickscale_core.utils.git_utils import GitError

        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.side_effect = GitError("Git operation failed")

        result = embed_module("blog", tmp_path, non_interactive=True)

        assert result is False

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_unexpected_error_handling(
        self, mock_git_env, mock_not_exists, mock_remote, mock_perform, tmp_path
    ):
        """Test handling of unexpected exceptions."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.side_effect = Exception("Unexpected error")

        result = embed_module("listings", tmp_path, non_interactive=True)

        assert result is False

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_embed_with_configurator_called(
        self, mock_git_env, mock_not_exists, mock_remote, mock_perform, tmp_path
    ):
        """Test that module configurator is called when available."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)

        configured_options = {"enabled": True, "posts_per_page": 25}
        (tmp_path / "quickscale.yml").write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {"slug": "myapp", "package": "myapp"},
                    "modules": {"blog": configured_options},
                }
            )
        )

        configurator = Mock(return_value={"test": "config"})

        with patch(
            "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
            {"blog": ModuleConfigurator(name="blog", configure=configurator)},
        ):
            result = embed_module("blog", tmp_path, non_interactive=True)

        assert result is True
        configurator.assert_called_once_with(
            non_interactive=True, existing_config=configured_options
        )

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_embed_configurator_receives_supplied_options_without_default_file(
        self, mock_git_env, mock_not_exists, mock_remote, mock_perform, tmp_path
    ):
        """Caller-admitted options seed the configurator with no default file.

        Apply admits options from its selected configuration file, which may
        not be ``quickscale.yml``; the embed must validate those values
        instead of falling back to manifest defaults.
        """
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)
        assert not (tmp_path / "quickscale.yml").exists()

        supplied_options = {
            "enabled": True,
            "posthog_host": "https://eu.i.posthog.com",
        }
        configurator = Mock(return_value={"test": "config"})

        with patch(
            "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
            {"analytics": ModuleConfigurator(name="analytics", configure=configurator)},
        ):
            result = embed_module(
                "analytics",
                tmp_path,
                non_interactive=True,
                existing_config=supplied_options,
            )

        assert result is True
        configurator.assert_called_once_with(
            non_interactive=True, existing_config=supplied_options
        )

    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    def test_embed_supplied_empty_options_ignore_default_file(
        self, mock_git_env, mock_not_exists, mock_remote, mock_perform, tmp_path
    ):
        """Admitted empty options win over a conflicting default file.

        Apply from a selected configuration file that admits ``blog: {}``
        must embed with manifest defaults, never reread an unselected
        ``quickscale.yml`` whose values admission never validated for this
        invocation.
        """
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)
        (tmp_path / "quickscale.yml").write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {"slug": "myapp", "package": "myapp"},
                    "modules": {"blog": {"posts_per_page": 999}},
                }
            )
        )

        configurator = Mock(return_value={"test": "config"})

        with patch(
            "quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY",
            {"blog": ModuleConfigurator(name="blog", configure=configurator)},
        ):
            result = embed_module(
                "blog",
                tmp_path,
                non_interactive=True,
                existing_config={},
            )

        assert result is True
        configurator.assert_called_once_with(non_interactive=True, existing_config={})

    @patch(
        "quickscale_cli.commands._module_embed._module_provenance.verify_local_module_ref",
        return_value=True,
    )
    @patch("quickscale_core.utils.git_tags.resolve_remote_tag")
    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._check_auth_module_migrations")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_apply_embed_resolves_source_ref_once_and_carries_provenance(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_auth_check,
        mock_perform,
        mock_resolve,
        mock_verify,
        tmp_path,
    ):
        """Phase 1 seam: apply resolves source_ref once and forwards provenance.

        The verifier is stubbed because this unit test mocks the embed itself;
        the local-evidence acceptance and refusal are covered separately.
        """
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_auth_check.return_value = True
        resolved_sha = "a" * 40
        mock_resolve.return_value = resolved_sha

        expected_provenance = ModuleEmbedProvenance(
            module_name="auth",
            prefix="modules/auth",
            tracking_branch="splits/auth-module",
            source_ref=resolved_sha,
            installed_version=CORE_VERSION,
            selected_ref=f"splits/auth-module/{CORE_VERSION}",
        )
        mock_perform.return_value = (True, expected_provenance)

        sink: list[ModuleEmbedProvenance] = []
        result = embed_module(
            "auth",
            tmp_path,
            non_interactive=True,
            execution_mode=APPLY_MODULE_EXECUTION_MODE,
            provenance_sink=sink,
        )

        assert result is True
        # source_ref resolved exactly once after immutable tag validation
        mock_resolve.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            f"splits/auth-module/{CORE_VERSION}",
        )
        # resolved SHA forwarded to _perform_module_embed for subtree add
        mock_perform.assert_called_once()
        assert mock_perform.call_args.kwargs["source_ref"] == resolved_sha
        # provenance payload carried forward in the sink
        assert sink == [expected_provenance]
        assert sink[0].source_ref == resolved_sha
        assert sink[0].tracking_branch == "splits/auth-module"

    @patch("quickscale_core.utils.git_tags.resolve_remote_tag")
    @patch("quickscale_cli.commands._module_embed._perform_module_embed")
    @patch("quickscale_cli.commands._module_shared._validate_remote_branch")
    @patch("quickscale_cli.commands._module_shared._validate_module_not_exists")
    @patch("quickscale_cli.commands._module_shared._validate_git_environment")
    @patch("quickscale_cli.commands.module_config.MODULE_CONFIGURATOR_REGISTRY", {})
    def test_standalone_embed_resolves_selected_tag_to_sha(
        self,
        mock_git_env,
        mock_not_exists,
        mock_remote,
        mock_perform,
        mock_resolve,
        tmp_path,
    ):
        """Standalone embeds resolve the immutable tag just like apply."""
        mock_git_env.return_value = True
        mock_not_exists.return_value = True
        mock_remote.return_value = True
        mock_perform.return_value = (True, None)
        resolved_sha = "b" * 40
        mock_resolve.return_value = resolved_sha

        result = embed_module(
            "auth",
            tmp_path,
            non_interactive=True,
            skip_auth_migration_check=True,
        )

        assert result is True
        mock_resolve.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            f"splits/auth-module/{CORE_VERSION}",
        )
        assert mock_perform.call_args.kwargs["source_ref"] == resolved_sha


class TestEmbedRefSelection:
    """Default immutable-tag and explicit override embed regressions."""

    def _patch_validations(self) -> tuple[object, ...]:
        return (
            patch(
                "quickscale_cli.commands.module_output._validate_embed_theme",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_shared._validate_git_environment",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_shared._validate_module_not_exists",
                return_value=True,
            ),
        )

    def test_default_tag_is_checked_and_peeled_sha_is_forwarded(self, tmp_path):
        with ExitStack() as stack:
            for validation in self._patch_validations():
                stack.enter_context(validation)
            stack.enter_context(
                patch(
                    "quickscale_core.__version__",
                    "0.91.2",
                )
            )
            mock_tag = stack.enter_context(
                patch(
                    "quickscale_core.utils.git_naming.resolve_split_tag",
                    return_value="splits/auth-module/0.91.2",
                )
            )
            mock_exists = stack.enter_context(
                patch(
                    "quickscale_core.utils.git_tags.check_remote_tag_exists",
                    return_value=True,
                )
            )
            mock_resolve = stack.enter_context(
                patch(
                    "quickscale_core.utils.git_tags.resolve_remote_tag",
                    return_value="b" * 40,
                )
            )
            mock_perform = stack.enter_context(
                patch(
                    "quickscale_cli.commands._module_embed._perform_module_embed",
                    return_value=(True, None),
                )
            )
            assert (
                embed_module(
                    "auth",
                    tmp_path,
                    sync_dependencies=False,
                    install_dependencies=False,
                    skip_auth_migration_check=True,
                )
                is True
            )

        mock_tag.assert_called_once_with("auth", "0.91.2")
        mock_exists.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            "splits/auth-module/0.91.2",
        )
        mock_resolve.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            "splits/auth-module/0.91.2",
        )
        assert mock_perform.call_args.kwargs["source_ref"] == "b" * 40
        assert mock_perform.call_args.kwargs["selected_ref"] == (
            "splits/auth-module/0.91.2"
        )

    def test_missing_default_tag_stops_before_resolve_or_embed(self, tmp_path):
        with ExitStack() as stack:
            for validation in self._patch_validations():
                stack.enter_context(validation)
            stack.enter_context(
                patch(
                    "quickscale_core.utils.git_tags.check_remote_tag_exists",
                    return_value=False,
                )
            )
            mock_resolve = stack.enter_context(
                patch("quickscale_core.utils.git_tags.resolve_remote_tag")
            )
            mock_perform = stack.enter_context(
                patch("quickscale_cli.commands._module_embed._perform_module_embed")
            )
            assert (
                embed_module("auth", tmp_path, skip_auth_migration_check=True) is False
            )

        mock_resolve.assert_not_called()
        mock_perform.assert_not_called()

    def test_explicit_override_bypasses_default_tag_and_tracks_override(
        self, tmp_path, capsys
    ):
        with ExitStack() as stack:
            for validation in self._patch_validations():
                stack.enter_context(validation)
            mock_exists = stack.enter_context(
                patch("quickscale_core.utils.git_tags.check_remote_tag_exists")
            )
            mock_tag = stack.enter_context(
                patch("quickscale_core.utils.git_tags.resolve_remote_tag")
            )
            mock_resolve = stack.enter_context(
                patch(
                    "quickscale_core.utils.git_repo.resolve_remote_ref",
                    return_value="c" * 40,
                )
            )
            mock_perform = stack.enter_context(
                patch(
                    "quickscale_cli.commands._module_embed._perform_module_embed",
                    return_value=(True, None),
                )
            )
            assert (
                embed_module(
                    "auth",
                    tmp_path,
                    split_ref="feature/preseal-auth",
                    sync_dependencies=False,
                    install_dependencies=False,
                    skip_auth_migration_check=True,
                )
                is True
            )

        mock_exists.assert_not_called()
        mock_tag.assert_not_called()
        mock_resolve.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            "feature/preseal-auth",
        )
        assert mock_perform.call_args.args[3] == "feature/preseal-auth"
        assert mock_perform.call_args.kwargs["selected_ref"] == "feature/preseal-auth"
        assert "Maintainer/pre-seal" in capsys.readouterr().out

    def test_explicit_override_resolution_failure_does_not_fallback_or_embed(
        self, tmp_path
    ):
        """Override resolution failure must not fall back to the sealed tag."""
        with ExitStack() as stack:
            for validation in self._patch_validations():
                stack.enter_context(validation)
            mock_exists = stack.enter_context(
                patch("quickscale_core.utils.git_tags.check_remote_tag_exists")
            )
            mock_default_resolve = stack.enter_context(
                patch("quickscale_core.utils.git_tags.resolve_remote_tag")
            )
            mock_override_resolve = stack.enter_context(
                patch(
                    "quickscale_core.utils.git_repo.resolve_remote_ref",
                    side_effect=GitError("override ref unavailable"),
                )
            )
            mock_perform = stack.enter_context(
                patch("quickscale_cli.commands._module_embed._perform_module_embed")
            )

            result = embed_module(
                "auth",
                tmp_path,
                split_ref="feature/preseal-auth",
                sync_dependencies=False,
                install_dependencies=False,
                skip_auth_migration_check=True,
            )

        assert result is False
        mock_override_resolve.assert_called_once_with(
            "https://github.com/Experto-AI/quickscale.git",
            "feature/preseal-auth",
        )
        mock_exists.assert_not_called()
        mock_default_resolve.assert_not_called()
        mock_perform.assert_not_called()


class TestValidateUpdateEnvironment:
    """Tests for _validate_update_environment function."""

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_valid_update_environment(self, mock_clean, mock_repo):
        """Test validation passes in valid environment."""
        mock_repo.return_value = True
        mock_clean.return_value = True

        # Should not raise
        _validate_update_environment()

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    def test_not_git_repo_raises(self, mock_repo):
        """Test validation raises when not a git repository."""
        mock_repo.return_value = False

        with pytest.raises(click.Abort):
            _validate_update_environment()

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_dirty_working_directory_raises(self, mock_clean, mock_repo):
        """Test validation raises when working directory is dirty."""
        mock_repo.return_value = True
        mock_clean.return_value = False

        with pytest.raises(click.Abort):
            _validate_update_environment()

    @patch("quickscale_core.utils.git_repo.is_git_repo", return_value=True)
    @patch(
        "quickscale_core.utils.git_repo.is_working_directory_clean",
        side_effect=GitError("status unavailable"),
    )
    def test_git_status_error_propagates(self, mock_clean, mock_repo):
        """Update must not treat an unavailable cleanliness check as clean."""
        with pytest.raises(GitError, match="status unavailable"):
            _validate_update_environment()


class TestUpdateSingleModule:
    """Tests for _update_single_module function."""

    @pytest.mark.parametrize(
        ("state_contents", "expected_fragment"),
        [
            ("- invalid\n", "State file must be a YAML mapping"),
            (
                'version: "1"\nproject:\n  name: legacy-app\n  theme: showcase_react\n',
                "Legacy state schema detected",
            ),
        ],
    )
    def test_update_aborts_before_subtree_pull_when_state_is_invalid(
        self,
        tmp_path,
        monkeypatch,
        capsys,
        state_contents,
        expected_fragment,
    ):
        """Invalid applied state should abort before any subtree or config mutation."""
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(state_contents)
        monkeypatch.chdir(tmp_path)

        from quickscale_cli.commands._module_update import _run_update_under_lock
        from quickscale_core.schema.state_schema import StateError

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull"
            ) as mock_pull,
            patch.object(
                _module_shared, "_validate_update_environment", return_value=None
            ),
            pytest.raises(StateError, match=expected_fragment),
        ):
            _run_update_under_lock(
                Mock(modules={}),
                tmp_path,
                no_preview=True,
                confirm_contract_adoption=False,
                allow_local_changes=False,
            )

        mock_pull.assert_not_called()

    def test_update_local_guard_blocks_before_subtree_pull_on_option_drift(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        """Known local desired/applied drift should block update before subtree pull."""
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    '  created_at: "2025-01-01T00:00:00"',
                    '  last_applied: "2025-01-01T00:00:00"',
                    "modules:",
                    "  blog:",
                    "    name: blog",
                    '    version: "0.71.0"',
                    '    commit_sha: "abc123"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    options:",
                    "      rss_enabled: true",
                ]
            )
            + "\n"
        )
        (tmp_path / "quickscale.yml").write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    "modules:",
                    "  blog:",
                    "    rss_enabled: false",
                    "docker:",
                    "  start: false",
                ]
            )
            + "\n"
        )
        monkeypatch.chdir(tmp_path)
        module_info = Mock(
            prefix="modules/blog",
            branch="splits/blog-module",
            options={"rss_enabled": True},
        )

        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull"
            ) as mock_pull,
            patch(
                "quickscale_cli.commands._module_shared._apply_state_module_version"
            ) as mock_apply_state,
        ):
            result = _update_single_module(
                "blog",
                module_info,
                "https://example.com/repo.git",
                no_preview=False,
            )

        captured = capsys.readouterr()

        assert result is None
        assert "Pre-pull local guard blocked update for blog" in captured.err
        assert "quickscale apply" in captured.err
        assert "blog.rss_enabled" in captured.err
        mock_pull.assert_not_called()
        mock_apply_state.assert_not_called()

    def test_update_restores_pre_pull_snapshot_after_post_pull_failure(
        self,
        tmp_path,
        monkeypatch,
    ):
        """Post-pull failures should restore module and tracking files from snapshot."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        module_manifest = module_dir / "module.yml"
        module_manifest.write_text('name: auth\nversion: "0.71.0"\n')

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        legacy_config_path = quickscale_dir / "config.yml"
        legacy_config_path.write_text(
            "modules:\n  auth:\n    installed_version: 0.71.0\n"
        )
        state_path = quickscale_dir / "state.yml"
        original_state = (
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    '  created_at: "2025-01-01T00:00:00"',
                    '  last_applied: "2025-01-01T00:00:00"',
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.71.0"',
                    '    commit_sha: "abc123"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    options: {}",
                ]
            )
            + "\n"
        )
        state_path.write_text(original_state)
        # Create minimal pyproject.toml so dependency sync can load it
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        original_pyproject = (tmp_path / "pyproject.toml").read_text()
        monkeypatch.chdir(tmp_path)
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        def _fake_subtree_pull(*, prefix: str, remote: str, branch: str, squash: bool):
            del remote, branch, squash
            (tmp_path / prefix / "module.yml").write_text(
                'name: auth\nversion: "0.82.0"\n'
            )
            return "updated"

        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value="a" * 40,
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_fake_subtree_pull,
            ),
            patch(
                "quickscale_cli.commands._module_shared._read_embedded_module_version",
                side_effect=ManifestError(
                    "Manifest file not found: modules/auth/module.yml", "auth"
                ),
            ),
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        assert result is None
        assert module_manifest.read_text() == 'name: auth\nversion: "0.71.0"\n'
        assert (
            legacy_config_path.read_text()
            == "modules:\n  auth:\n    installed_version: 0.71.0\n"
        )
        assert state_path.read_text() == original_state
        # pyproject.toml should also be restored
        assert (tmp_path / "pyproject.toml").read_text() == original_pyproject

    # ------------------------------------------------------------------
    # update rolls back when the pulled manifest version is
    # non-canonical.  Uses the REAL _read_embedded_module_version so
    # assert_manifest_version_matches_core sees the non-canonical
    # version and raises ModuleVersionMismatchError, triggering rollback.
    # ------------------------------------------------------------------

    def test_update_rolls_back_noncanonical_manifest_version(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        """Update must roll back when the pulled manifest has a non-canonical
        version, using the real _read_embedded_module_version so the
        lockstep parser catches the bad spelling."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        module_manifest = module_dir / "module.yml"
        module_manifest.write_text('name: auth\nversion: "0.71.0"\n')

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        legacy_config_path = quickscale_dir / "config.yml"
        legacy_config_path.write_text(
            "modules:\n  auth:\n    installed_version: 0.71.0\n"
        )
        state_path = quickscale_dir / "state.yml"
        original_state = (
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    '  created_at: "2025-01-01T00:00:00"',
                    '  last_applied: "2025-01-01T00:00:00"',
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.71.0"',
                    '    commit_sha: "abc123"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    options: {}",
                ]
            )
            + "\n"
        )
        state_path.write_text(original_state)
        # Provide pyproject.toml so dependency sync can attempt to load it
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        monkeypatch.chdir(tmp_path)
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        def _fake_subtree_pull(*, prefix: str, remote: str, branch: str, squash: bool):
            """Subtree pull that writes a non-canonical manifest version."""
            del remote, branch, squash
            (tmp_path / prefix / "module.yml").write_text(
                'name: auth\nversion: "0.87.00"\n'
            )
            return "updated"

        # Use the REAL _read_embedded_module_version so the lockstep
        # parser catches the non-canonical "0.87.00" spelling and raises
        # ModuleVersionMismatchError, which triggers rollback.
        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value="a" * 40,
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_fake_subtree_pull,
            ),
            patch(
                "quickscale_cli.commands._module_shared._apply_state_module_version",
            ) as spy_apply_state,
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
            ) as spy_sync_deps,
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        # The update must fail (ModuleVersionMismatchError triggers
        # rollback).
        assert result is None

        # No downstream commit, state sync, or dependency continuation
        # when non-canonical version is detected by the real
        # _read_embedded_module_version before those paths.
        spy_apply_state.assert_not_called()
        spy_sync_deps.assert_not_called()

        # Verify all tracked files were restored from snapshot.
        assert module_manifest.read_text() == 'name: auth\nversion: "0.71.0"\n'
        assert (
            legacy_config_path.read_text()
            == "modules:\n  auth:\n    installed_version: 0.71.0\n"
        )
        assert state_path.read_text() == original_state

    @patch(
        "quickscale_cli.commands._module_update._ensure_authoritative_state_for_update"
    )
    @patch("quickscale_cli.commands._module_shared._apply_state_module_version")
    @patch("quickscale_cli.commands._module_shared._read_embedded_module_version")
    @patch(
        "quickscale_core.utils.git_repo.resolve_remote_ref",
        return_value="a" * 40,
    )
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_pull")
    def test_successful_update(
        self,
        mock_pull,
        mock_resolve,
        mock_read_version,
        mock_apply_state,
        mock_ensure_state,
    ):
        """Test successful module update."""
        mock_pull.return_value = "Changes applied successfully"
        mock_read_version.return_value = "0.82.0"
        mock_ensure_state.return_value = Mock(modules={"auth": Mock(version="0.71.0")})
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        result = _update_single_module(
            "auth", module_info, "https://example.com/repo.git", no_preview=False
        )

        assert result is not None
        assert result.commit_sha == "a" * 40
        assert result.version == "0.82.0"
        # CR-M5-P3-005: subtree pull must use the resolved SHA, not the
        # branch name, so the pulled content is bound to the exact commit
        # recorded as the target.
        mock_pull.assert_called_once_with(
            prefix="modules/auth",
            remote="https://example.com/repo.git",
            branch="a" * 40,
            squash=True,
        )

    @patch(
        "quickscale_cli.commands._module_update._ensure_authoritative_state_for_update"
    )
    @patch("quickscale_cli.commands._module_shared._apply_state_module_version")
    @patch("quickscale_cli.commands._module_shared._read_embedded_module_version")
    @patch(
        "quickscale_core.utils.git_repo.resolve_remote_ref",
        return_value="a" * 40,
    )
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_pull")
    def test_update_with_no_preview(
        self,
        mock_pull,
        mock_resolve,
        mock_read_version,
        mock_apply_state,
        mock_ensure_state,
    ):
        """Test update with preview disabled."""
        mock_pull.return_value = "Changes"
        mock_read_version.return_value = "0.82.0"
        mock_ensure_state.return_value = Mock(modules={"blog": Mock(version="0.71.0")})
        module_info = Mock(prefix="modules/blog", branch="splits/blog-module")

        result = _update_single_module(
            "blog", module_info, "https://example.com/repo.git", no_preview=True
        )

        assert result is not None
        mock_pull.assert_called_once()

    @patch(
        "quickscale_cli.commands._module_update._ensure_authoritative_state_for_update"
    )
    @patch("quickscale_cli.commands._module_shared._read_embedded_module_version")
    @patch(
        "quickscale_core.utils.git_repo.resolve_remote_ref",
        return_value="a" * 40,
    )
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_pull")
    def test_update_manifest_error(
        self,
        mock_pull,
        mock_resolve,
        mock_read_version,
        mock_ensure_state,
        tmp_path,
        monkeypatch,
    ):
        """Manifest validation failures should stop the update before commit."""
        monkeypatch.chdir(tmp_path)
        mock_pull.return_value = "Changes"
        mock_read_version.side_effect = ManifestError(
            "Manifest file not found: modules/auth/module.yml",
            "auth",
        )
        mock_ensure_state.return_value = Mock(modules={"auth": Mock(version="0.71.0")})
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        result = _update_single_module(
            "auth", module_info, "https://example.com/repo.git", no_preview=False
        )

        assert result is None

    @patch(
        "quickscale_cli.commands._module_update._ensure_authoritative_state_for_update"
    )
    @patch(
        "quickscale_core.utils.git_repo.resolve_remote_ref",
        return_value="a" * 40,
    )
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_pull")
    def test_update_git_error(
        self, mock_pull, mock_resolve, mock_ensure_state, tmp_path, monkeypatch
    ):
        """Test handling of GitError during update."""
        from quickscale_core.utils.git_utils import GitError

        monkeypatch.chdir(tmp_path)
        mock_pull.side_effect = GitError("Pull failed")
        mock_ensure_state.return_value = Mock(modules={"auth": Mock(version="0.71.0")})
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        # Should not raise - error is handled internally
        result = _update_single_module(
            "auth", module_info, "https://example.com/repo.git", no_preview=False
        )
        assert result is None

    @patch(
        "quickscale_cli.commands._module_update._ensure_authoritative_state_for_update"
    )
    @patch("quickscale_cli.commands._module_shared._apply_state_module_version")
    @patch("quickscale_cli.commands._module_shared._read_embedded_module_version")
    @patch(
        "quickscale_core.utils.git_repo.resolve_remote_ref",
        return_value="b" * 40,
    )
    @patch("quickscale_core.utils.git_subtree.run_git_subtree_pull")
    def test_subtree_pull_uses_resolved_ref_not_branch_name(
        self,
        mock_pull,
        mock_resolve,
        mock_read_version,
        mock_apply_state,
        mock_ensure_state,
    ):
        """CR-M5-P3-005 regression: subtree pull must bind to the resolved SHA.

        Simulates a scenario where the remote branch could advance between
        ``resolve_remote_ref`` and the subtree pull.  The pull must use the
        exact SHA returned by ``resolve_remote_ref`` (not the branch name)
        so the pulled content matches the ``commit_sha`` persisted to state.
        """
        mock_pull.return_value = "Changes applied"
        mock_read_version.return_value = "0.83.0"
        mock_ensure_state.return_value = Mock(modules={"auth": Mock(version="0.82.0")})
        module_info = Mock(prefix="modules/auth", branch="splits/auth-module")

        result = _update_single_module(
            "auth", module_info, "https://example.com/repo.git", no_preview=True
        )

        assert result is not None
        # The subtree pull must receive the resolved SHA, not the branch name.
        pull_kwargs = mock_pull.call_args
        assert pull_kwargs.kwargs["branch"] == "b" * 40
        assert pull_kwargs.kwargs["branch"] != "splits/auth-module"
        # The target carries the same resolved SHA for the set's state write.
        assert result.commit_sha == "b" * 40


class TestCommitModuleUpdateSet:
    """Tests for the single module-set commit helper."""

    @patch("subprocess.run")
    def test_commit_module_update_set_commits_changes(
        self,
        mock_run,
        tmp_path,
        monkeypatch,
    ):
        """The set commit stages the module set and the tracking files."""
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "config.yml").write_text("modules: {}\n")
        (quickscale_dir / "state.yml").write_text("modules: {}\n")
        wheels_dir = quickscale_dir / "wheels"
        wheels_dir.mkdir()
        (wheels_dir / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"wheel")
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'quickscale-core = {path = ".quickscale/wheels/'
            'quickscale_core-0.91.0-py3-none-any.whl"}\n'
        )
        (tmp_path / "poetry.lock").write_text("lock\n")
        monkeypatch.chdir(tmp_path)

        mock_run.side_effect = [
            Mock(returncode=0),  # git add
            Mock(returncode=1),  # git diff --cached --quiet (changes staged)
            Mock(returncode=0),  # git commit
        ]

        _commit_module_update_set(["auth"], None)

        add_call = mock_run.call_args_list[0]
        assert add_call.kwargs["check"] is True
        assert add_call.args[0] == [
            "git",
            "add",
            "-A",
            "--",
            "modules/auth",
            ".quickscale/config.yml",
            ".quickscale/state.yml",
            ".quickscale/wheels/quickscale_core-0.91.0-py3-none-any.whl",
            "pyproject.toml",
            "poetry.lock",
        ]

        commit_call = mock_run.call_args_list[2]
        assert commit_call.kwargs["check"] is True
        assert commit_call.args[0] == [
            "git",
            "commit",
            "-m",
            "chore(modules): update installed modules",
        ]

    @patch("subprocess.run")
    def test_commit_module_update_set_skips_when_no_changes(
        self, mock_run, tmp_path, monkeypatch
    ):
        """The set commit returns early when no staged changes exist."""
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / ".quickscale" / "config.yml").write_text("modules: {}\n")
        (tmp_path / ".quickscale" / "state.yml").write_text("modules: {}\n")
        (tmp_path / ".quickscale" / "wheels").mkdir()
        (tmp_path / "pyproject.toml").write_text("[tool.poetry]\n")
        (tmp_path / "poetry.lock").write_text("lock\n")
        monkeypatch.chdir(tmp_path)
        mock_run.side_effect = [
            Mock(returncode=0),  # git add
            Mock(returncode=0),  # git diff --cached --quiet (no changes)
        ]

        _commit_module_update_set(["listings"], None)

        assert len(mock_run.call_args_list) == 2

    def test_referenced_wheel_paths_include_nested_module_layout(
        self, tmp_path, monkeypatch
    ):
        """Nested module installs contribute their pinned wheels; strays do not."""
        project = tmp_path / "project"
        nested = project / "modules" / "auth" / "quickscale_modules" / "auth"
        nested.mkdir(parents=True)
        wheels_dir = project / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True)
        candidate = "quickscale_core-0.91.0-py3-none-any.whl"
        (wheels_dir / candidate).write_bytes(b"candidate")
        (wheels_dir / "quickscale_core-0.89.0-py3-none-any.whl").write_bytes(b"stray")
        (project / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        (nested / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            f'quickscale-core = {{path = "../../../../.quickscale/wheels/{candidate}"}}\n'
        )
        monkeypatch.chdir(project)

        assert _module_update_io._referenced_wheel_paths(["auth"]) == [
            Path(".quickscale/wheels") / candidate
        ]

    def test_set_commit_includes_nested_module_wheel_and_excludes_stray(
        self, tmp_path, monkeypatch
    ):
        """The real set commit carries the nested-only wheel, never an unreferenced file."""
        project = tmp_path / "project"
        nested = project / "modules" / "auth" / "quickscale_modules" / "auth"
        nested.mkdir(parents=True)
        flat = project / "modules" / "auth"
        wheels_dir = project / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True)
        candidate = "quickscale_core-0.91.0-py3-none-any.whl"
        stray = "quickscale_core-0.89.0-py3-none-any.whl"
        (wheels_dir / candidate).write_bytes(b"candidate")
        (wheels_dir / stray).write_bytes(b"stray")
        (project / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        (nested / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            f'quickscale-core = {{path = "../../../../.quickscale/wheels/{candidate}"}}\n'
        )
        (flat / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            f'quickscale-core = {{path = "../../.quickscale/wheels/{stray}"}}\n'
        )

        def _git(*args: str) -> str:
            return subprocess.run(
                ["git", *args],
                cwd=project,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        _git("init", "-q")
        _git("config", "user.name", "Test User")
        _git("config", "user.email", "test@example.invalid")
        _git("add", "pyproject.toml", "modules")
        _git("commit", "-qm", "baseline")
        monkeypatch.chdir(project)

        assert _commit_module_update_set(["auth"], None)

        tree = _git("ls-tree", "-r", "--name-only", "HEAD")
        assert f".quickscale/wheels/{candidate}" in tree
        assert stray not in tree

    def test_rollback_commit_excludes_staged_wheel_and_module_repin(
        self, tmp_path, monkeypatch
    ):
        """A rollback commit carries restored paths only, never staged repins/wheels."""
        project = tmp_path / "project"
        project.mkdir()
        wheels_dir = project / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True)
        (wheels_dir / "quickscale_core-0.89.0-py3-none-any.whl").write_bytes(b"old")
        module_pyproject = project / "modules" / "backups" / "pyproject.toml"
        module_pyproject.parent.mkdir(parents=True)
        (project / "pyproject.toml").write_text("pin-v1\n")
        module_pyproject.write_text("module-v1\n")

        def _git(*args: str) -> str:
            return subprocess.run(
                ["git", *args],
                cwd=project,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        _git("init", "-q")
        _git("config", "user.name", "Test User")
        _git("config", "user.email", "test@example.invalid")
        _git("add", "-A")
        _git("commit", "-qm", "baseline")

        candidate = "quickscale_core-0.90.0-py3-none-any.whl"
        (wheels_dir / candidate).write_bytes(b"candidate")
        (project / "pyproject.toml").write_text("pin-v2-restored\n")
        module_pyproject.write_text("module-v2-staged-repin\n")
        _git("add", "-A")
        monkeypatch.chdir(project)

        _module_update_io._commit_rollback_changes(project, ["pyproject.toml"])

        assert _git("show", "HEAD:pyproject.toml") == "pin-v2-restored"
        assert _git("show", "HEAD:modules/backups/pyproject.toml") == "module-v1"
        tree = _git("ls-tree", "-r", "--name-only", "HEAD")
        assert candidate not in tree
        staged = _git("diff", "--cached", "--name-only")
        assert "modules/backups/pyproject.toml" in staged
        assert candidate not in staged


class TestUpdateCommand:
    """Tests for update click command."""

    @patch(
        "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
        return_value=[],
    )
    @patch("quickscale_cli.commands._module_update._update_single_module")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    @patch("click.confirm")
    @patch("quickscale_cli.commands._module_update_io._commit_module_update_set")
    @patch(
        "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
        return_value=(True, "regenerated"),
    )
    def test_update_allows_billing_module_through_standard_readiness_path(
        self,
        mock_regenerate,
        mock_commit_set,
        mock_confirm,
        mock_validate,
        mock_manager_cls,
        mock_update,
        mock_collect,
        tmp_path,
        monkeypatch,
    ):
        """Billing updates should no longer abort on a stale readiness override."""
        monkeypatch.chdir(tmp_path)
        mock_confirm.return_value = True
        mock_update.return_value = _ModuleUpdateTarget(
            "billing", "0.70.0", "splits/billing-module", "a" * 40
        )
        module_state = Mock(
            version="0.70.0",
            prefix="modules/billing",
            branch="splits/billing-module",
            options={},
        )
        state = Mock(
            project=Mock(
                package="example",
                project_contract=CORE_VERSION,
                adopted_contract_steps=[
                    *_ADOPTED_CONTRACT_STEPS,
                    "sa280-stripe-webhook-version",
                ],
            ),
            modules={"billing": module_state},
        )
        mock_manager_cls.return_value.load_state.return_value = state
        package_dir = tmp_path / "example" / "settings"
        package_dir.mkdir(parents=True)
        (package_dir / "modules.py").write_text(
            "QS_BILLING_SECRET_KEY = ''\n", encoding="utf-8"
        )
        (tmp_path / "quickscale-operations.md").write_text(
            "checkout.session.async_payment_succeeded\n", encoding="utf-8"
        )

        from click.testing import CliRunner

        runner = CliRunner()
        with (
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch.object(
                _module_update, "_resolve_pre_update_head", return_value="b" * 40
            ),
        ):
            result = runner.invoke(update, ["--no-preview"])

        assert result.exit_code == 0, result.output
        assert "internal packaged Phase 1 foundation" not in result.output
        assert (
            "Billing remains excluded from public quickscale embed" not in result.output
        )
        mock_update.assert_called_once()

    @patch(
        "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
        return_value=[],
    )
    @patch("quickscale_cli.commands._module_update._update_single_module")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    @patch("click.confirm")
    @patch("quickscale_cli.commands._module_update_io._commit_module_update_set")
    @patch(
        "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
        return_value=(True, "regenerated"),
    )
    def test_successful_update(
        self,
        mock_regenerate,
        mock_commit_set,
        mock_confirm,
        mock_validate,
        mock_manager_cls,
        mock_update,
        mock_collect,
        tmp_path,
        monkeypatch,
    ):
        """Test successful update of installed modules."""
        monkeypatch.chdir(tmp_path)
        _write_auth_route_contract_target(tmp_path)
        mock_confirm.return_value = True
        mock_update.return_value = _ModuleUpdateTarget(
            "auth", "0.70.0", "splits/auth-module", "a" * 40
        )
        module_state = Mock(
            version="v0.70.0",
            prefix="modules/auth",
            branch="splits/auth-module",
        )
        state = Mock(
            project=Mock(
                package="example",
                project_contract=CORE_VERSION,
                adopted_contract_steps=list(_ADOPTED_CONTRACT_STEPS),
            ),
            modules={"auth": module_state},
        )
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        with (
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch.object(
                _module_update, "_resolve_pre_update_head", return_value="b" * 40
            ),
        ):
            result = runner.invoke(update, ["--no-preview"])

        assert result.exit_code == 0

    @patch(
        "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
        return_value=[],
    )
    @patch("quickscale_cli.commands._module_update._update_single_module")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    @patch("click.confirm")
    def test_update_stops_and_aborts_on_module_failure(
        self,
        mock_confirm,
        mock_validate,
        mock_manager_cls,
        mock_update,
        mock_collect,
        tmp_path,
        monkeypatch,
    ):
        """Test update aborts when a module fails to update."""
        monkeypatch.chdir(tmp_path)
        mock_confirm.return_value = True
        auth_state = Mock(
            version="v0.70.0",
            prefix="modules/auth",
            branch="splits/auth-module",
        )
        listings_state = Mock(
            version="v0.70.0",
            prefix="modules/listings",
            branch="splits/listings-module",
        )
        state = Mock(
            project=Mock(
                package="example",
                project_contract=CORE_VERSION,
                adopted_contract_steps=list(_ADOPTED_CONTRACT_STEPS),
            ),
            modules={"auth": auth_state, "listings": listings_state},
        )
        mock_manager_cls.return_value.load_state.return_value = state
        mock_update.side_effect = [
            _ModuleUpdateTarget("auth", "0.70.0", "splits/auth-module", "a" * 40),
            None,
        ]

        from click.testing import CliRunner

        runner = CliRunner()
        with patch.object(
            _module_update, "_resolve_pre_update_head", return_value="b" * 40
        ):
            result = runner.invoke(update, ["--no-preview"])

        assert result.exit_code != 0
        assert "Module update stopped due to failure" in result.output
        assert "recorded module set is kept" in result.output
        assert "Unexpected error" not in result.output

    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    def test_no_modules_installed(self, mock_validate, mock_manager_cls):
        """Test update when no modules are installed."""
        state = Mock(modules={})
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(update)

        assert result.exit_code == 0
        assert "No modules installed" in result.output

    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    @patch("click.confirm")
    def test_user_cancels_update(self, mock_confirm, mock_validate, mock_manager_cls):
        """Test update cancelled by user."""
        mock_confirm.return_value = False
        module_state = Mock(
            version="v0.70.0", prefix="modules/auth", branch="splits/auth-module"
        )
        state = Mock(
            project=Mock(
                package="example",
                project_contract=CORE_VERSION,
                adopted_contract_steps=list(_ADOPTED_CONTRACT_STEPS),
            ),
            modules={"auth": module_state},
        )
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(update)

        assert result.exit_code == _interaction.EXIT_ABORTED
        assert "cancelled" in result.output or "❌" in result.output


class TestUpdateVersionDriftWarning:
    """Tests for the version drift warning invoked by 'quickscale update'."""

    def test_warn_version_drift_for_update_returns_empty_when_agreeing(self, tmp_path):
        """Drift warning is silent when state and config agree on versions."""
        from quickscale_core.config import add_module
        from quickscale_cli.commands._module_shared import (
            _warn_version_drift_for_update,
        )
        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
            StateManager,
        )

        project = tmp_path / "myapp"
        project.mkdir()

        StateManager(project).save(
            QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                ),
                modules={
                    "auth": ModuleState(name="auth", version="0.62.0"),
                },
            )
        )

        add_module(
            module_name="auth",
            prefix="modules/auth",
            branch="splits/auth-module",
            version="0.62.0",  # matches state
            project_path=project,
        )

        from quickscale_core.config import load_config as load_legacy

        config = load_legacy(project)
        drift = _warn_version_drift_for_update(project, config)
        assert drift == []

    def test_warn_version_drift_for_update_reports_disagreement(self, tmp_path):
        """Drift warning returns VersionDriftWarning when versions disagree."""
        from quickscale_core.config import add_module
        from quickscale_cli.commands._module_shared import (
            _warn_version_drift_for_update,
        )
        from quickscale_core.project_state import VersionDriftWarning
        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
            StateManager,
        )

        project = tmp_path / "myapp"
        project.mkdir()

        StateManager(project).save(
            QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                ),
                modules={
                    "auth": ModuleState(name="auth", version="0.62.0"),
                },
            )
        )

        add_module(
            module_name="auth",
            prefix="modules/auth",
            branch="splits/auth-module",
            version="0.63.0",  # drift
            project_path=project,
        )

        from quickscale_core.config import load_config as load_legacy

        config = load_legacy(project)
        drift = _warn_version_drift_for_update(project, config)
        assert len(drift) == 1
        assert isinstance(drift[0], VersionDriftWarning)
        assert drift[0].module == "auth"

    @patch(
        "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
        return_value=[],
    )
    @patch("quickscale_cli.commands._module_update._update_single_module")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_cli.commands._module_shared._validate_update_environment")
    @patch("click.confirm")
    @patch("quickscale_cli.commands._module_update_io._commit_module_update_set")
    @patch(
        "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
        return_value=(True, "regenerated"),
    )
    def test_update_emits_drift_warning_via_warn_helper(
        self,
        mock_regenerate,
        mock_commit_set,
        mock_confirm,
        mock_validate,
        mock_manager_cls,
        mock_update,
        mock_collect,
        tmp_path,
        monkeypatch,
    ):
        """Update should still run when drift is detected (drift is non-fatal)."""
        monkeypatch.chdir(tmp_path)
        _write_auth_route_contract_target(tmp_path)
        mock_confirm.return_value = True
        module_state = Mock(
            version="v0.70.0",
            prefix="modules/auth",
            branch="splits/auth-module",
        )
        state = Mock(
            project=Mock(
                package="example",
                project_contract=CORE_VERSION,
                adopted_contract_steps=list(_ADOPTED_CONTRACT_STEPS),
            ),
            modules={"auth": module_state},
        )
        mock_manager_cls.return_value.load_state.return_value = state
        mock_update.return_value = _ModuleUpdateTarget(
            "auth", "0.70.0", "splits/auth-module", "a" * 40
        )

        from click.testing import CliRunner

        # Patch the drift warning helper to a no-op so this test focuses on
        # command routing; the helper's own behavior is exercised above.
        with patch(
            "quickscale_cli.commands._module_shared._warn_version_drift_for_update",
            return_value=[],
        ) as mock_warn:
            runner = CliRunner()
            with (
                patch(
                    "quickscale_cli.commands._module_embed._sync_module_dependencies",
                    return_value=True,
                ),
                patch.object(
                    _module_update, "_resolve_pre_update_head", return_value="b" * 40
                ),
            ):
                result = runner.invoke(update, ["--no-preview"])

        assert result.exit_code == 0
        mock_warn.assert_called_once()


# ---------------------------------------------------------------------------
# LazyModuleChoice Click type
# ---------------------------------------------------------------------------


class TestLazyModuleChoice:
    """_LazyModuleChoice must resolve module names lazily and preserve
    all click.Choice behaviours."""

    def test_lazy_no_discovery_at_construction(self) -> None:
        """Construction must not trigger module discovery."""
        from quickscale_core.contracts import module_discovery as _md
        from quickscale_core.contracts import module_catalog as _mc
        from quickscale_cli.commands._module_shared import _LazyModuleChoice

        original_src = _md.discover_shipped_module_names
        call_count = 0

        def _tracking(*args: object, **kwargs: object) -> list[str]:
            nonlocal call_count
            call_count += 1
            return original_src(*args, **kwargs)

        _md.discover_shipped_module_names = _tracking
        _mc.discover_shipped_module_names = _tracking

        try:
            _LazyModuleChoice()
            assert call_count == 0, (
                "discovery triggered during _LazyModuleChoice construction"
            )
        finally:
            _md.discover_shipped_module_names = original_src
            _mc.discover_shipped_module_names = original_src

    def test_case_insensitive_match(self) -> None:
        """_LazyModuleChoice must match module names case-insensitively."""
        from quickscale_cli.commands._module_shared import _LazyModuleChoice

        choice = _LazyModuleChoice()
        all_choices = choice.choices
        assert len(all_choices) > 0

        first = all_choices[0]
        result = choice.convert(first.upper(), None, None)
        assert result == first, (
            f"Case-insensitive match failed: '{first.upper()}' -> '{result}'"
        )

    def test_invalid_choice_raises(self) -> None:
        """An invalid module name must produce a click.BadParameter."""
        from quickscale_cli.commands._module_shared import _LazyModuleChoice

        choice = _LazyModuleChoice()
        with pytest.raises(click.BadParameter, match="not one of"):
            choice.convert("nonexistent_module_xyz", None, None)

    def test_help_output_lists_choices(self) -> None:
        """CLI help for push --module must list available module names."""
        from click.testing import CliRunner
        from quickscale_cli.commands._module_push import push

        runner = CliRunner()
        result = runner.invoke(push, ["--help"])
        assert result.exit_code == 0
        assert "analytics" in result.output
        assert "auth" in result.output
        assert "billing" in result.output

    def test_invalid_module_via_cli_runner(self) -> None:
        """CLI push with invalid module name must show an error."""
        from click.testing import CliRunner
        from quickscale_cli.commands._module_push import push

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "nonexistent_xyz"])
        assert result.exit_code != 0
        assert "not one of" in result.output


class TestPushCommand:
    """Tests for push click command."""

    @patch("quickscale_core.utils.git_subtree.run_git_subtree_push")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("click.confirm")
    def test_successful_push(
        self, mock_confirm, mock_repo, mock_manager_cls, mock_push
    ):
        """Test successful push of module changes."""
        mock_repo.return_value = True
        mock_confirm.return_value = True
        module_state = Mock(prefix="modules/auth", branch="splits/auth-module")
        state = Mock(modules={"auth": module_state})
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "auth"])

        assert result.exit_code == 0
        mock_push.assert_called_once()

    @patch("quickscale_core.utils.git_repo.is_git_repo")
    def test_push_not_git_repo(self, mock_repo):
        """Test push fails when not a git repository."""
        mock_repo.return_value = False

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "auth"])

        assert result.exit_code != 0

    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_core.utils.git_repo.is_git_repo")
    def test_push_module_not_installed(self, mock_repo, mock_manager_cls):
        """Test push fails when module is not installed."""
        mock_repo.return_value = True
        state = Mock(modules={})
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "auth"])

        assert result.exit_code != 0

    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("click.confirm")
    def test_user_cancels_push(self, mock_confirm, mock_repo, mock_manager_cls):
        """Test push cancelled by user."""
        mock_repo.return_value = True
        mock_confirm.return_value = False
        module_state = Mock(prefix="modules/auth", branch="splits/auth-module")
        state = Mock(modules={"auth": module_state})
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "auth"])

        assert result.exit_code == _interaction.EXIT_ABORTED
        assert "Push cancelled" in result.output

    @patch("quickscale_core.utils.git_subtree.run_git_subtree_push")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("click.confirm")
    def test_push_with_custom_branch(
        self, mock_confirm, mock_repo, mock_manager_cls, mock_push
    ):
        """Test push with custom branch name."""
        mock_repo.return_value = True
        mock_confirm.return_value = True
        module_state = Mock(prefix="modules/auth", branch="splits/auth-module")
        state = Mock(modules={"auth": module_state})
        mock_manager_cls.return_value.load_state.return_value = state

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(
            push, ["--module", "auth", "--branch", "feature/custom-branch"]
        )

        assert result.exit_code == 0
        # Verify custom branch was used
        call_args = mock_push.call_args
        assert call_args[1]["branch"] == "feature/custom-branch"

    @patch("quickscale_core.utils.git_subtree.run_git_subtree_push")
    @patch("quickscale_core.project_state_manager.ProjectStateManager")
    @patch("quickscale_core.utils.git_repo.is_git_repo")
    @patch("click.confirm")
    def test_push_git_error(self, mock_confirm, mock_repo, mock_manager_cls, mock_push):
        """Test handling of GitError during push."""
        from quickscale_core.utils.git_utils import GitError

        mock_repo.return_value = True
        mock_confirm.return_value = True
        module_state = Mock(prefix="modules/auth", branch="splits/auth-module")
        state = Mock(modules={"auth": module_state})
        mock_manager_cls.return_value.load_state.return_value = state
        mock_push.side_effect = GitError("Push failed")

        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(push, ["--module", "auth"])

        assert result.exit_code != 0


# ---------------------------------------------------------------------------
# Phase 2.3b /: update-path provenance persistence and safeguards
# ---------------------------------------------------------------------------


class TestUpdatePathProvenancePersistence:
    """Provenance targets and authoritatively materialized state."""

    def test_update_returns_the_resolved_source_ref_target(
        self,
        tmp_path,
        monkeypatch,
    ):
        """The pulled module yields the target the set's state write records."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.71.0"',
                    '    commit_sha: "old_sha"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    prefix: modules/auth",
                    "    branch: splits/auth-module",
                    '    installed_at: "2025-01-01"',
                ]
            )
            + "\n"
        )
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        monkeypatch.chdir(tmp_path)
        module_info = Mock(
            prefix="modules/auth", branch="splits/auth-module", version="0.71.0"
        )

        expected_sha = "a" * 40

        def _fake_subtree_pull(*, prefix, remote, branch, squash):
            del remote, branch, squash
            (tmp_path / prefix / "module.yml").write_text(
                'name: auth\nversion: "0.82.0"\n'
            )
            return "updated"

        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value=expected_sha,
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_fake_subtree_pull,
            ),
            patch(
                "quickscale_cli.commands._module_shared._read_embedded_module_version",
                return_value="0.82.0",
            ),
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        assert result is not None
        assert result.commit_sha == expected_sha
        assert result.version == "0.82.0"

    def test_update_aborts_when_authoritative_metadata_unavailable(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        """The set aborts before git mutation when metadata cannot be derived."""
        monkeypatch.chdir(tmp_path)

        from quickscale_cli.commands._module_update import _run_update_under_lock

        with (
            patch("quickscale_core.utils.git_repo.resolve_remote_ref") as mock_resolve,
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull"
            ) as mock_pull,
            patch.object(_module_update, "_acquire_update_lock", return_value=Mock()),
            pytest.raises(click.Abort),
        ):
            _run_update_under_lock(
                Mock(modules={}),
                tmp_path,
                no_preview=True,
                confirm_contract_adoption=False,
                allow_local_changes=False,
            )

        captured = capsys.readouterr()
        assert "authoritative project metadata" in captured.err
        mock_resolve.assert_not_called()
        mock_pull.assert_not_called()

    def test_update_materializes_config_only_state_before_provenance(
        self,
        tmp_path,
    ):
        """Config-only projects materialize state.yml before provenance writes."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        (tmp_path / "quickscale.yml").write_text(
            "version: '1'\n"
            "project:\n"
            "  slug: myproject\n"
            "  package: myproject\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth: {}\n"
        )
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n"
            "  slug: myproject\n"
            "  package: myproject\n"
            "  theme: showcase_react\n"
            "  created_at: '2024-06-15T10:30:00'\n"
            "  last_applied: '2024-12-01T14:45:00'\n"
        )
        (quickscale_dir / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            "    prefix: modules/auth\n"
            "    branch: splits/auth-module\n"
            "    installed_version: '0.71.0'\n"
            "    installed_at: '2025-01-01'\n"
        )

        from quickscale_cli.commands._module_update import (
            _ensure_authoritative_state_for_update,
        )

        state = _ensure_authoritative_state_for_update(tmp_path)

        assert state is not None
        persisted = yaml.safe_load((quickscale_dir / "state.yml").read_text())
        assert persisted["project"]["slug"] == "myproject"
        assert persisted["project"]["created_at"] == "2024-06-15T10:30:00"
        assert persisted["project"]["last_applied"] == "2024-12-01T14:45:00"
        assert "auth" in persisted["modules"]

    def test_update_materializes_without_publishing_when_journaled(
        self,
        tmp_path,
    ):
        """A journaled update materializes state in memory, not on disk."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        (tmp_path / "quickscale.yml").write_text(
            "version: '1'\n"
            "project:\n"
            "  slug: myproject\n"
            "  package: myproject\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth: {}\n"
        )
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n"
            "  slug: myproject\n"
            "  package: myproject\n"
            "  theme: showcase_react\n"
            "  created_at: '2024-06-15T10:30:00'\n"
            "  last_applied: '2024-12-01T14:45:00'\n"
        )
        (quickscale_dir / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            "    prefix: modules/auth\n"
            "    branch: splits/auth-module\n"
            "    installed_version: '0.71.0'\n"
            "    installed_at: '2025-01-01'\n"
        )
        before = (quickscale_dir / "state.yml").read_bytes()

        from quickscale_cli.commands._module_update import (
            _ensure_authoritative_state_for_update,
        )

        state = _ensure_authoritative_state_for_update(tmp_path, publish=False)

        assert state is not None
        assert "auth" in state.modules
        assert (quickscale_dir / "state.yml").read_bytes() == before

    def test_update_resolves_source_ref_once_and_reuses_it(
        self,
        tmp_path,
        monkeypatch,
    ):
        """The resolved source ref is used for the pull and the target record."""
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.71.0"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    prefix: modules/auth",
                    "    branch: splits/auth-module",
                    '    installed_at: "2025-01-01"',
                ]
            )
            + "\n"
        )
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        monkeypatch.chdir(tmp_path)
        module_info = Mock(
            prefix="modules/auth", branch="splits/auth-module", version="0.71.0"
        )

        expected_sha = "c" * 40

        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value=expected_sha,
            ) as mock_resolve,
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                return_value="updated",
            ) as mock_pull,
            patch(
                "quickscale_cli.commands._module_shared._read_embedded_module_version",
                return_value="0.82.0",
            ),
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        assert result is not None
        assert result.commit_sha == expected_sha
        mock_resolve.assert_called_once_with(
            "https://example.com/repo.git", "splits/auth-module"
        )
        assert mock_pull.call_args.kwargs["branch"] == expected_sha

    def test_update_aborts_when_source_ref_cannot_be_resolved(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        """Update must abort before subtree pull when source ref resolution fails."""
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myproject",
                    "  package: myproject",
                    "  theme: showcase_react",
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.71.0"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    prefix: modules/auth",
                    "    branch: splits/auth-module",
                    '    installed_at: "2025-01-01"',
                ]
            )
            + "\n"
        )
        monkeypatch.chdir(tmp_path)
        module_info = Mock(
            prefix="modules/auth", branch="splits/auth-module", version="0.71.0"
        )

        from quickscale_core.utils.git_utils import GitError

        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                side_effect=GitError("Remote branch not found"),
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull"
            ) as mock_pull,
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        captured = capsys.readouterr()
        assert result is None
        assert "resolve source ref" in captured.err
        mock_pull.assert_not_called()


# ============================================================================
# update-path dependency sync — rollback and option passing
# ============================================================================


class TestUpdatePathDependencySync:
    """Set-level dependency sync behavior."""

    @staticmethod
    def _state(modules: dict[str, Mock]) -> Mock:
        return Mock(project=Mock(package="myproject"), modules=modules)

    def _run_set(
        self,
        tmp_path: Path,
        state: Mock,
        targets: list[_ModuleUpdateTarget],
        *,
        sync_return: bool = True,
        sync_mock: Mock | None = None,
    ):
        from quickscale_cli.commands._module_update import _run_update_under_lock

        plans = {
            name: Mock(
                module=name,
                version=target.version,
                branch=target.branch,
                branch_sha=target.commit_sha,
            )
            for name, target in zip(state.modules, targets, strict=True)
        }
        sync = sync_mock or Mock(return_value=sync_return)
        with (
            patch.object(_module_update, "_acquire_update_lock", return_value=Mock()),
            patch.object(
                _module_update,
                "_ensure_authoritative_state_for_update",
                return_value=state,
            ),
            patch.object(_module_update_guard, "_enforce_no_local_module_changes"),
            patch.object(
                _module_update_seal,
                "_preflight_update_seals",
                return_value=(plans, None),
            ),
            patch.object(
                _module_update, "_resolve_pre_update_head", return_value="b" * 40
            ),
            patch.object(
                _module_update, "_update_all_modules", return_value=([], targets)
            ),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                sync,
            ),
            patch.object(
                _module_update_io, "_refresh_update_lockfile", return_value=True
            ),
            patch.object(
                _module_update, "_regenerate_update_wiring", return_value=True
            ),
            patch.object(_project_state_manager.ProjectStateManager, "save_state"),
            patch.object(_module_update_io, "_commit_module_update_set") as mock_commit,
        ):
            outcome = _run_update_under_lock(
                state,
                tmp_path,
                no_preview=True,
                confirm_contract_adoption=False,
                allow_local_changes=False,
            )
        return outcome, sync, mock_commit

    def test_pyproject_toml_restored_on_post_pull_rollback(
        self,
        tmp_path,
        monkeypatch,
    ):
        """pyproject.toml is restored from the snapshot on a post-pull failure."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        module_manifest = module_dir / "module.yml"
        module_manifest.write_text('name: auth\nversion: "0.71.0"\n')

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        state_path = quickscale_dir / "state.yml"
        original_state = (
            "version: '1'\n"
            "project:\n"
            "  slug: myproject\n"
            "  package: myproject\n"
            "  theme: showcase_react\n"
            "  created_at: '2025-01-01T00:00:00'\n"
            "  last_applied: '2025-01-01T00:00:00'\n"
            "modules:\n"
            "  auth:\n"
            "    name: auth\n"
            "    version: '0.71.0'\n"
            "    commit_sha: 'abc123'\n"
            "    embedded_at: '2025-01-01T00:00:00'\n"
            "    options: {}\n"
        )
        state_path.write_text(original_state)
        pyproject_path = tmp_path / "pyproject.toml"
        original_pyproject = '[tool.poetry.dependencies]\npython = "^3.14"\n'
        pyproject_path.write_text(original_pyproject)

        monkeypatch.chdir(tmp_path)
        module_info = Mock(
            prefix="modules/auth", branch="splits/auth-module", version="0.71.0"
        )

        def _fake_subtree_pull(*, prefix, remote, branch, squash):
            del remote, branch, squash
            (tmp_path / prefix / "module.yml").write_text(
                'name: auth\nversion: "0.82.0"\n'
            )
            return "updated"

        with (
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value="a" * 40,
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_fake_subtree_pull,
            ),
            patch(
                "quickscale_cli.commands._module_shared._read_embedded_module_version",
                side_effect=ManifestError(
                    "Manifest file not found: modules/auth/module.yml", "auth"
                ),
            ),
        ):
            result = _update_single_module(
                "auth",
                module_info,
                "https://example.com/repo.git",
                no_preview=True,
            )

        assert result is None
        assert pyproject_path.read_text() == original_pyproject
        assert module_manifest.read_text() == 'name: auth\nversion: "0.71.0"\n'
        assert state_path.read_text() == original_state

    def test_sync_module_dependencies_failure_keeps_the_journal(
        self,
        tmp_path,
    ):
        """A dependency-sync failure is reported and the journal is kept."""
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.chdir(tmp_path)
        try:
            state = self._state({"auth": Mock(version="0.71.0", options={})})
            target = _ModuleUpdateTarget(
                "auth", "0.82.0", "splits/auth-module", "a" * 40
            )
            outcome, sync, _ = self._run_set(
                tmp_path, state, [target], sync_return=False
            )
        finally:
            monkeypatch.undo()

        assert outcome.set_failed == (
            "Failed to sync dependency entries for the updated module set"
        )
        sync.assert_called_once()
        assert _module_update_journal._update_journal_path(tmp_path).exists()

    def test_module_options_passed_into_dependency_sync(
        self,
        tmp_path,
    ):
        """The set flow passes every applied module's options to the sync."""
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.chdir(tmp_path)
        try:
            state = self._state(
                {
                    "auth": Mock(version="0.71.0", options={}),
                    "storage": Mock(version="0.83.0", options={"backend": "local"}),
                }
            )
            targets = [
                _ModuleUpdateTarget("auth", "0.82.0", "splits/auth-module", "a" * 40),
                _ModuleUpdateTarget(
                    "storage", "0.83.0", "splits/storage-module", "b" * 40
                ),
            ]
            outcome, sync, mock_commit = self._run_set(tmp_path, state, targets)
        finally:
            monkeypatch.undo()

        assert outcome.failed_modules == []
        sync.assert_called_once()
        all_options = sync.call_args.args[1]
        assert all_options["auth"] == {}
        assert all_options["storage"] == {"backend": "local"}
        mock_commit.assert_called_once()

    def test_pyproject_toml_included_in_set_commit(
        self,
        tmp_path,
        monkeypatch,
    ):
        """The single set commit stages pyproject.toml and the lockfile."""
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / ".quickscale" / "state.yml").write_text("modules: {}\n")
        (tmp_path / "pyproject.toml").write_text("[tool.poetry]\n")
        (tmp_path / "poetry.lock").write_text("lock\n")
        (tmp_path / "modules" / "auth").mkdir(parents=True)
        (tmp_path / "modules" / "auth" / "module.yml").write_text("name: auth\n")
        for command in (
            ["git", "init", "-q"],
            ["git", "config", "user.name", "Test User"],
            ["git", "config", "user.email", "test@example.invalid"],
            ["git", "add", "-A"],
            ["git", "commit", "-qm", "baseline"],
        ):
            subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
        monkeypatch.chdir(tmp_path)

        (tmp_path / "pyproject.toml").write_text("[tool.poetry]\nname = 'x'\n")
        (tmp_path / "poetry.lock").write_text("refreshed\n")

        _commit_module_update_set(["auth"], None)

        committed = subprocess.run(
            ["git", "show", "--name-only", "--format=", "HEAD"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        assert "pyproject.toml" in committed
        assert "poetry.lock" in committed


# ============================================================================
# F2.6: Full provenance triple consistency for update path
# ============================================================================


class TestApplyStateModuleVersionTriple:
    """F2.6 tests: _apply_state_module_version refreshes the full provenance
    triple (version, commit_sha, embedded_at) consistently."""

    def test_sync_refreshes_full_triple(self, tmp_path):
        """Update path: _apply_state_module_version writes version,
        commit_sha, and refreshes embedded_at."""
        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
            StateManager,
        )

        # Pre-create state.yml with a module entry
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        initial_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.82.0",
                    commit_sha="a" * 40,
                    embedded_at="2025-01-01T00:00:00",
                ),
            },
        )
        state_manager = StateManager(tmp_path)
        state_manager.save(initial_state)

        # Apply the new version and commit_sha to the in-memory state.
        new_sha = "b" * 40
        state = state_manager.load()
        assert state is not None
        _apply_state_module_version(state, "auth", "0.83.0", commit_sha=new_sha)
        state_manager.save(state)

        # Verify full triple was updated
        updated_state = state_manager.load()
        assert updated_state is not None
        assert "auth" in updated_state.modules
        module_state = updated_state.modules["auth"]
        # Full triple: version, commit_sha, embedded_at
        assert module_state.version == "0.83.0"
        assert module_state.commit_sha == new_sha
        assert module_state.embedded_at != "2025-01-01T00:00:00"
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""

    def test_embedded_at_resolves_through_facade_datetime(
        self, tmp_path, monkeypatch
    ) -> None:
        """The clock is resolved through the module_commands facade at call time."""
        from datetime import datetime as real_datetime

        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
            StateManager,
        )

        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        state_manager = StateManager(tmp_path)
        state_manager.save(
            QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-01-01T00:00:00",
                ),
                modules={
                    "auth": ModuleState(
                        name="auth",
                        version="0.82.0",
                        commit_sha="a" * 40,
                        embedded_at="2025-01-01T00:00:00",
                    ),
                },
            )
        )

        class _FrozenDatetime:
            @classmethod
            def now(cls) -> real_datetime:
                return real_datetime(2000, 1, 1, 0, 0, 0)

        monkeypatch.setattr(_datetime, "datetime", _FrozenDatetime)

        loaded = state_manager.load()
        assert loaded is not None
        _module_shared._apply_state_module_version(loaded, "auth", "0.83.0")
        state_manager.save(loaded)

        updated_state = state_manager.load()
        assert updated_state is not None
        assert updated_state.modules["auth"].embedded_at == "2000-01-01T00:00:00"


# ============================================================================
# F2.7: Caller parity — update path sync helper produces same triple
# ============================================================================


class TestCallerParityUpdateStateHelper:
    """F2.7 tests: _apply_state_module_version produces the same triple
    structure as the apply and no-op repair paths."""

    def test_sync_helper_produces_same_triple_as_other_paths(self, tmp_path):
        """_apply_state_module_version writes version, commit_sha, and
        embedded_at — the same triple that apply and no-op repair persist."""
        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
            StateManager,
        )

        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        initial_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.82.0",
                    commit_sha="a" * 40,
                    embedded_at="2025-01-01T00:00:00",
                ),
            },
        )
        state_manager = StateManager(tmp_path)
        state_manager.save(initial_state)

        new_sha = "e" * 40
        state = state_manager.load()
        assert state is not None
        _apply_state_module_version(state, "auth", "0.83.0", commit_sha=new_sha)
        state_manager.save(state)

        updated_state = state_manager.load()
        assert updated_state is not None
        module_state = updated_state.modules["auth"]
        # Same triple structure as apply and no-op repair paths.
        assert module_state.version == "0.83.0"
        assert module_state.commit_sha == new_sha
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""
        assert module_state.embedded_at != "2025-01-01T00:00:00"


# ============================================================================
# AF5 Phase 1 — Recovery-ledger regression for module commands (AF5-PLAN-005)
# ============================================================================


class TestAF5RecoveryLedgerRegression:
    """AF5-PLAN-005: module_commands recovery-ledger must handle AF5-era
    resume_checkpoint field without breaking and must fail hard on
    malformed ledgers."""

    def test_load_update_recovery_handles_af6_era_ledger(self, tmp_path: Path) -> None:
        """An AF6-era ledger (without resume_checkpoint) must load cleanly."""
        from quickscale_cli.commands._module_update_guard import (
            _load_update_recovery_ledger,
        )

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        recovery_path = quickscale_dir / "apply-recovery.yml"
        recovery_path.write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-06-01T00:00:00",
                    },
                    "git_index_checkpoint": (
                        "deadbeefcafebabedeadbeefcafebabedeadbeef"
                    ),
                },
                sort_keys=False,
            )
        )

        result = _load_update_recovery_ledger(tmp_path)
        assert result is not None
        assert result.git_index_checkpoint == "deadbeefcafebabedeadbeefcafebabedeadbeef"

    def test_load_update_recovery_handles_af5_era_ledger(self, tmp_path: Path) -> None:
        """An AF5-era ledger WITH resume_checkpoint must load cleanly."""
        from quickscale_cli.commands._module_update_guard import (
            _load_update_recovery_ledger,
        )

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        recovery_path = quickscale_dir / "apply-recovery.yml"
        recovery_path.write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-06-01T00:00:00",
                    },
                    "resume_checkpoint": {
                        "resume_step_id": "module embedding",
                    },
                    "git_index_checkpoint": (
                        "deadbeefcafebabedeadbeefcafebabedeadbeef"
                    ),
                },
                sort_keys=False,
            )
        )

        result = _load_update_recovery_ledger(tmp_path)
        assert result is not None
        assert result.git_index_checkpoint == "deadbeefcafebabedeadbeefcafebabedeadbeef"

    def test_load_update_recovery_fails_hard_on_malformed_ledger(
        self, tmp_path: Path
    ) -> None:
        """Malformed recovery content must fail hard as RuntimeError."""
        from quickscale_cli.commands._module_update_guard import (
            _load_update_recovery_ledger,
        )

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        recovery_path = quickscale_dir / "apply-recovery.yml"
        recovery_path.write_text("- this\n- is\n- a\n- list\n")

        with pytest.raises(RuntimeError, match="Failed to load"):
            _load_update_recovery_ledger(tmp_path)

    def test_load_update_recovery_fails_hard_on_bad_resume_checkpoint(
        self, tmp_path: Path
    ) -> None:
        """A malformed resume_checkpoint must fail hard as RuntimeError."""
        from quickscale_cli.commands._module_update_guard import (
            _load_update_recovery_ledger,
        )

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        recovery_path = quickscale_dir / "apply-recovery.yml"
        recovery_path.write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-06-01T00:00:00",
                    },
                    "resume_checkpoint": "not-a-dict",
                    "git_index_checkpoint": (
                        "deadbeefcafebabedeadbeefcafebabedeadbeef"
                    ),
                },
                sort_keys=False,
            )
        )

        with pytest.raises(RuntimeError, match="Failed to load"):
            _load_update_recovery_ledger(tmp_path)

    def test_load_update_recovery_returns_none_when_file_absent(
        self, tmp_path: Path
    ) -> None:
        """Absent recovery file must return None."""
        from quickscale_cli.commands._module_update_guard import (
            _load_update_recovery_ledger,
        )

        result = _load_update_recovery_ledger(tmp_path)
        assert result is None

    def test_update_guard_blocks_when_a_recovery_ledger_exists(
        self, tmp_path: Path
    ) -> None:
        """A pending apply must finish before any module update starts."""
        from quickscale_cli.commands._module_update_guard import (
            _check_local_pre_pull_guard,
        )
        from quickscale_core.schema.state_schema import (
            ModuleState,
            ProjectState,
            QuickScaleState,
        )

        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={"auth": ModuleState(name="auth", version="0.71.0")},
        )
        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "apply-recovery.yml").write_text(
            yaml.safe_dump(
                {"git_index_checkpoint": ("deadbeefcafebabedeadbeefcafebabedeadbeef")},
                sort_keys=False,
            )
        )

        assert _check_local_pre_pull_guard(tmp_path, "auth", state) is False


# ============================================================================
# hermetic all-12 local-manifest apply-wrapper acceptance test.
# Uses the real regenerate_managed_wiring — not the CLI or apply_command —
# so there are no network/git/Docker/database mutations.
# All 12 module manifests in quickscale_modules/ are already canonical
# and in sync with the repository version.
# ============================================================================


class TestApplyAllModulesManagedWiringAcceptance:
    """Hermetic acceptance test: all 12 local module manifests
    reach managed wiring through the real apply wrapper
    (_regenerate_managed_wiring_for_apply -> step_regenerate_wiring ->
    regenerate_managed_wiring) without KeyError or version mismatch."""

    ALL_MODULES = [
        "analytics",
        "auth",
        "backups",
        "billing",
        "blog",
        "crm",
        "forms",
        "listings",
        "notifications",
        "orgs",
        "social",
        "storage",
    ]

    def test_all_twelve_local_manifests_reach_managed_wiring_without_keyerror(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """All 12 real local module manifests must pass through the real
        apply wiring wrapper (_regenerate_managed_wiring_for_apply ->
        step_regenerate_wiring -> regenerate_managed_wiring) without
        version-mismatch or KeyError.

        This is a hermetic test:
        - No network, git subtree, Docker, or database mutations.
        - Uses real module.yml files from quickscale_modules/.
        - Calls real _regenerate_managed_wiring_for_apply.
        """
        from quickscale_core.schema.config_schema import validate_config
        from quickscale_core.schema.delta import ConfigDelta
        from quickscale_core.schema.state_schema import StateManager
        from quickscale_core.manifest.entry_point import (
            MANIFEST_ADAPTER_REGISTRY,
            MANAGED_ADAPTER_ORIGINS,
            refresh_managed_adapters,
        )
        from quickscale_cli.commands._types import ApplyContext
        from quickscale_cli.commands._context import (
            _regenerate_managed_wiring_for_apply,
        )

        project = tmp_path / "myapp"
        project.mkdir(parents=True)

        # Minimal project structure
        (project / "myapp" / "settings").mkdir(parents=True)
        (project / "myapp" / "settings" / "__init__.py").write_text("")
        (project / "quickscale.yml").write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                    },
                    "docker": {"start": False},
                    "modules": {
                        mod: (
                            {
                                "enabled": True,
                                "posthog_host": "https://eu.i.posthog.com",
                            }
                            if mod == "analytics"
                            else {"enabled": True}
                            if mod == "billing"
                            else {}
                        )
                        for mod in self.ALL_MODULES
                    },
                },
                sort_keys=False,
                default_flow_style=False,
            )
        )

        # Copy real module.yml files from the maintainer monorepo into
        # the embedded modules directory so the wiring function finds
        # them.  All 12 manifests already match the current core version.
        #
        # __file__ is quickscale_cli/tests/commands/test_module_commands.py;
        # parents[3] goes up to the repo root.
        repo_root = Path(__file__).resolve().parents[3]
        modules_src = repo_root / "quickscale_modules"

        for mod in self.ALL_MODULES:
            src_yml = modules_src / mod / "module.yml"
            assert src_yml.exists(), f"Missing module.yml for {mod}"
            (project / "modules" / mod).mkdir(parents=True)
            (project / "modules" / mod / "module.yml").write_text(src_yml.read_text())

        # Set the modules base path to the embedded modules directory and
        # refresh all twelve module-owned adapters for the embedded base path.
        from quickscale_core.contracts import module_discovery as _md

        original_base_path = _md._modules_base_path
        _md._modules_base_path = project / "modules"

        _orig_registry = dict(MANIFEST_ADAPTER_REGISTRY)
        _orig_origins = set(MANAGED_ADAPTER_ORIGINS)
        try:
            refresh_managed_adapters()

            # Verify all 12 are now in the registry.
            for mod in self.ALL_MODULES:
                assert mod in MANIFEST_ADAPTER_REGISTRY, (
                    f"Module '{mod}' not registered after refresh"
                )

            # --- Construct the real ApplyContext ---
            qs_config = validate_config((project / "quickscale.yml").read_text())
            state_manager = StateManager(project)

            delta = ConfigDelta(has_changes=True, modules_unchanged=self.ALL_MODULES)

            ctx = ApplyContext(
                config_path=project / "quickscale.yml",
                qs_config=qs_config,
                output_path=project,
                state_manager=state_manager,
                existing_state=None,
                manifests={},
                delta=delta,
            )

            # --- Call the real apply wrapper ---
            # This traverses _regenerate_managed_wiring_for_apply ->
            # _build_step_context -> step_regenerate_wiring -> _wiring_fn ->
            # regenerate_managed_wiring.
            success = _regenerate_managed_wiring_for_apply(
                ctx, effective_modules=self.ALL_MODULES
            )

            assert success, (
                "_regenerate_managed_wiring_for_apply failed for all-12 modules"
            )

            # Verify the managed wiring settings file was actually written.
            settings_modules = project / "myapp" / "settings" / "modules.py"
            assert settings_modules.exists()

            # All twelve modules contribute established app tuples, including
            # social's quickscale_modules_social entry.  The complete registry
            # is asserted above, so generated settings use a representative
            # spot-check here.
            content = settings_modules.read_text()
            for mod in ("analytics", "auth", "billing", "blog", "listings", "orgs"):
                app_label = f"quickscale_modules_{mod}"
                assert app_label in content, (
                    f"Managed wiring for '{mod}' ({app_label}) "
                    f"not found in generated settings/modules.py"
                )

            # Managed __init__.py (shared artifact for managed wiring).
            managed_init = project / "myapp" / "quickscale_managed" / "__init__.py"
            assert managed_init.exists()
        finally:
            _md._modules_base_path = original_base_path
            MANIFEST_ADAPTER_REGISTRY.clear()
            MANIFEST_ADAPTER_REGISTRY.update(_orig_registry)
            MANAGED_ADAPTER_ORIGINS.clear()
            MANAGED_ADAPTER_ORIGINS.update(_orig_origins)
