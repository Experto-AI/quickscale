"""Tests for module lifecycle cycle coverage."""
# ruff: noqa: E402 — AF5 Phase 4: module-level bypass set before imports

import os
import shutil
import quickscale_cli.commands._types as _types
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest
import yaml
from click.testing import CliRunner
from quickscale_core import __version__ as _core_version
from quickscale_core.contracts.module_discovery import authoritative_module_names

# AF5 Phase 4: Bypass the late destructive/remote confirmation gate so test
# assertions remain stable with the new two-phase confirmation flow.

_types._AF5_DESTRUCTIVE_CONFIRM_BYPASS = True

from quickscale_cli.commands._types import EmbedModulesResult
from quickscale_cli.commands._embedding import _embed_modules_step
from quickscale_cli.commands.apply_command import (
    apply,
)
from quickscale_cli.commands._module_push import push
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands._module_update_journal import _ModuleUpdateTarget
from quickscale_cli.commands.remove_command import remove  # type: ignore[import-untyped]


def _write_quickscale_config(project_path: Path, include_auth: bool) -> None:
    """Write quickscale.yml with optional auth module"""
    modules_block = "  auth:\n" if include_auth else ""
    (project_path / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: myproject",
                "  package: myproject",
                "  theme: showcase_react",
                "modules:",
                modules_block.rstrip("\n"),
                "docker:",
                "  start: false",
            ]
        )
        + "\n"
    )


def _write_quickscale_config_with_modules(
    project_path: Path,
    module_names: list[str],
) -> None:
    """Write quickscale.yml with an explicit module set."""
    config_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
        },
        "modules": {module_name: {} for module_name in module_names},
        "docker": {"start": False},
    }
    (project_path / "quickscale.yml").write_text(
        yaml.safe_dump(config_data, sort_keys=False)
    )


def _write_initial_state(project_path: Path) -> None:
    """Write .quickscale/state.yml with auth module installed"""
    state_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
            "created_at": "2025-01-01T00:00:00",
            "last_applied": "2025-01-01T00:00:00",
        },
        "modules": {
            "auth": {
                "name": "auth",
                "version": "0.71.0",
                "commit_sha": "abc123",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {},
            }
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.yml").write_text(yaml.safe_dump(state_data, sort_keys=False))


def _write_initial_state_with_modules(
    project_path: Path,
    module_names: list[str],
) -> None:
    """Write .quickscale/state.yml with the requested installed modules."""
    state_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
            "created_at": "2025-01-01T00:00:00",
            "last_applied": "2025-01-01T00:00:00",
        },
        "modules": {
            module_name: {
                "name": module_name,
                "version": "0.71.0",
                "commit_sha": "abc123",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {},
                # Phase 2 consolidated tracking fields so read-through import
                # from legacy config.yml is skipped.
                "prefix": f"modules/{module_name}",
                "branch": f"splits/{module_name}-module",
                "installed_at": "2025-01-01",
            }
            for module_name in module_names
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.yml").write_text(yaml.safe_dump(state_data, sort_keys=False))


def _write_non_consolidated_state_with_modules(
    project_path: Path,
    module_names: list[str],
) -> None:
    """Write .quickscale/state.yml WITHOUT consolidated tracking fields.

    This simulates a pre-M2 project where state.yml has module entries but
    lacks prefix/branch/installed_at — the tracking metadata lives only in
    the legacy config.yml.  ProjectStateManager.load_state() must read-through
    import from config.yml to materialise the tracking fields.
    """
    state_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
            "created_at": "2025-01-01T00:00:00",
            "last_applied": "2025-01-01T00:00:00",
        },
        "modules": {
            module_name: {
                "name": module_name,
                "version": "0.71.0",
                "commit_sha": "abc123",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {},
            }
            for module_name in module_names
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.yml").write_text(yaml.safe_dump(state_data, sort_keys=False))


def _write_project_with_modules_non_consolidated(
    project_path: Path, module_names: list[str]
) -> set[str]:
    """Write the minimal project layout with non-consolidated state.

    Like ``_write_project_with_modules`` but state.yml lacks the Phase 2
    consolidated tracking fields, so the legacy config.yml is the only
    source of prefix/branch/installed_at metadata.
    """
    project_path.mkdir()
    (project_path / "manage.py").write_text("# manage")

    inventory = _write_source_derived_module_manifest_inventory(
        project_path, module_names
    )

    _write_quickscale_config_with_modules(project_path, module_names)
    _write_non_consolidated_state_with_modules(project_path, module_names)
    _write_initial_module_tracking_with_modules(project_path, module_names)
    _write_managed_package_layout(project_path)
    return inventory


def _write_initial_module_tracking(project_path: Path) -> None:
    """Write legacy .quickscale/config.yml tracking for installed modules."""
    config_data = {
        "default_remote": "https://github.com/Experto-AI/quickscale.git",
        "modules": {
            "auth": {
                "prefix": "modules/auth",
                "branch": "splits/auth-module",
                "installed_version": "0.71.0",
                "installed_at": "2025-01-01",
            }
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "config.yml").write_text(yaml.safe_dump(config_data, sort_keys=False))


def _write_initial_module_tracking_with_modules(
    project_path: Path,
    module_names: list[str],
) -> None:
    """Write legacy .quickscale/config.yml for the requested installed modules."""
    config_data = {
        "default_remote": "https://github.com/Experto-AI/quickscale.git",
        "modules": {
            module_name: {
                "prefix": f"modules/{module_name}",
                "branch": f"splits/{module_name}-module",
                "installed_version": "0.71.0",
                "installed_at": "2025-01-01",
            }
            for module_name in module_names
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "config.yml").write_text(yaml.safe_dump(config_data, sort_keys=False))


def _write_apply_recovery_state_with_modules(
    project_path: Path,
    module_names: list[str],
) -> None:
    """Write .quickscale/apply-recovery.yml for pending post-embed recovery."""
    recovery_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
            "created_at": "2025-01-01T00:00:00",
            "last_applied": "2025-01-02T00:00:00",
        },
        "modules": {
            module_name: {
                "name": module_name,
                "version": "0.71.0",
                "commit_sha": "abc123",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {},
            }
            for module_name in module_names
        },
        "git_index_checkpoint": "deadbeefcafebabedeadbeefcafebabedeadbeef",
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "apply-recovery.yml").write_text(
        yaml.safe_dump(recovery_data, sort_keys=False)
    )


def _write_project_with_modules(
    project_path: Path,
    module_names: list[str],
    *,
    physical_module_names: list[str] | None = None,
) -> set[str]:
    """Write a project with independently selected physical and state modules."""
    project_path.mkdir()
    (project_path / "manage.py").write_text("# manage")

    inventory = _write_source_derived_module_manifest_inventory(
        project_path,
        physical_module_names,
    )

    _write_quickscale_config_with_modules(project_path, module_names)
    _write_initial_state_with_modules(project_path, module_names)
    _write_initial_module_tracking_with_modules(project_path, module_names)
    _write_managed_package_layout(project_path)
    return inventory


def _write_source_derived_module_manifest_inventory(
    project_path: Path,
    module_names: list[str] | None = None,
) -> set[str]:
    """Copy all or a selected subset of authoritative source manifests."""
    authoritative_names = set(authoritative_module_names())
    requested_names = authoritative_names if module_names is None else set(module_names)
    assert requested_names <= authoritative_names
    repo_manifests_root = Path(__file__).resolve().parents[2] / "quickscale_modules"
    for module_name in sorted(requested_names):
        repo_manifest = repo_manifests_root / module_name / "module.yml"
        assert repo_manifest.is_file(), f"Missing source manifest: {repo_manifest}"
        module_dir = project_path / "modules" / module_name
        module_dir.mkdir(parents=True, exist_ok=True)
        (module_dir / "__init__.py").write_text("")
        (module_dir / "module.yml").write_text(repo_manifest.read_text())
    return requested_names


def _write_complete_module_manifest_inventory(project_path: Path) -> set[str]:
    """Copy the complete authoritative manifest inventory into a project."""
    return _write_source_derived_module_manifest_inventory(project_path)


def _physical_module_manifest_names(project_path: Path) -> set[str]:
    """Return embedded module directories that expose a manifest."""
    modules_dir = project_path / "modules"
    if not modules_dir.is_dir():
        return set()
    return {
        module_dir.name
        for module_dir in modules_dir.iterdir()
        if module_dir.is_dir() and (module_dir / "module.yml").is_file()
    }


def _assert_physical_module_manifest_names(
    project_path: Path, expected_names: set[str]
) -> None:
    """Keep physical manifest inventory separate from lifecycle state."""
    assert _physical_module_manifest_names(project_path) == expected_names


def _assert_scenario_module_sets(
    project_path: Path,
    *,
    desired_names: set[str],
    applied_names: set[str],
    tracked_names: set[str],
) -> None:
    """Assert desired, applied, and legacy tracking sets independently."""
    config = yaml.safe_load((project_path / "quickscale.yml").read_text())
    state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
    tracking = yaml.safe_load((project_path / ".quickscale" / "config.yml").read_text())
    assert set(config.get("modules", {})) == desired_names
    assert set(state.get("modules", {})) == applied_names
    assert set(tracking.get("modules", {})) == tracked_names


def _invoke_auth_remove_without_retesting_wiring(
    runner: CliRunner,
    project_path: Path,
    inventory: set[str],
) -> Any:
    """Remove auth while preserving lifecycle coverage over a real inventory.

    Partial physical inventories cannot exercise the exact-twelve adapter refresh
    after removal without changing production behavior. These lifecycle scenarios
    therefore isolate the wiring writer after asserting that remove forwards the
    exact physical survivors. Real adapter refresh, empty selection, and managed-file
    generation remain covered by ``test_module_wiring_manager_manifest.py``.
    """
    with patch(
        "quickscale_cli.commands.remove_command.regenerate_managed_wiring",
        return_value=(True, "Managed wiring isolated by lifecycle fixture"),
    ) as mock_regenerate_managed_wiring:
        result = runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    mock_regenerate_managed_wiring.assert_called_once_with(
        project_path,
        module_names=sorted(inventory - {"auth"}),
        project_package="myproject",
    )
    return result


def _write_managed_package_layout(project_path: Path) -> None:
    """Write the minimal package files required for managed wiring regeneration."""
    package_dir = project_path / "myproject"
    (package_dir / "settings").mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "settings" / "__init__.py").write_text("")
    (package_dir / "settings" / "modules.py").write_text("MODULE_INSTALLED_APPS = []\n")
    (package_dir / "urls_modules.py").write_text("MODULE_URLPATTERNS = []\n")


def _write_backups_quickscale_config(
    base_path: Path,
    backups_options: dict[str, Any],
) -> None:
    """Write a quickscale.yml containing the backups module configuration."""
    config_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
        },
        "modules": {"backups": backups_options},
        "docker": {"start": False},
    }
    (base_path / "quickscale.yml").write_text(
        yaml.safe_dump(config_data, sort_keys=False)
    )


def _write_blog_quickscale_config(base_path: Path, *, rss_enabled: bool) -> None:
    """Write a quickscale.yml containing the blog module configuration."""
    config_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
        },
        "modules": {"blog": {"rss_enabled": rss_enabled}},
        "docker": {"start": False},
    }
    (base_path / "quickscale.yml").write_text(
        yaml.safe_dump(config_data, sort_keys=False)
    )


def _write_blog_state(project_path: Path, *, rss_enabled: bool) -> None:
    """Write .quickscale/state.yml with blog installed and configured."""
    state_data = {
        "version": "1",
        "project": {
            "slug": "myproject",
            "package": "myproject",
            "theme": "showcase_react",
            "created_at": "2025-01-01T00:00:00",
            "last_applied": "2025-01-01T00:00:00",
        },
        "modules": {
            "blog": {
                "name": "blog",
                "version": "0.73.0",
                "commit_sha": "abc123",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {"rss_enabled": rss_enabled},
            }
        },
    }
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.yml").write_text(yaml.safe_dump(state_data, sort_keys=False))


def _generate_minimal_project(
    qs_config: Any,
    output_path: Path,
    force: bool,
    **_kwargs: Any,
) -> None:
    """Create the smallest generated-project layout needed for apply tests."""
    del force
    output_path.mkdir(parents=True, exist_ok=True)
    package_dir = output_path / qs_config.project.package
    (package_dir / "settings").mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "urls.py").write_text("urlpatterns = []\n")
    if "backups" in qs_config.modules:
        (package_dir / "settings" / "modules.py").write_text(
            "MODULE_SETTINGS = {'QS_BACKUPS_ENABLED': True}\n"
        )
    (output_path / "manage.py").write_text("# manage\n")


def _embed_modules_into_project(
    output_path: Path,
    modules_to_embed: list[str],
    no_modules: bool,
    existing_state: Any,
) -> EmbedModulesResult:
    """Create valid embedded modules without touching git subtrees."""
    del no_modules, existing_state
    _write_source_derived_module_manifest_inventory(output_path, modules_to_embed)
    if "backups" in modules_to_embed:
        # The apply contract adoption checks read the module's shipped source
        # tree (its services, persistence and management commands).  A real
        # embed carries that tree; this fixture must carry the same checked
        # targets so the drill exercises the recorded steps, not a
        # missing-file failure.
        source = (
            Path(__file__).resolve().parents[2]
            / "quickscale_modules"
            / "backups"
            / "src"
        )
        target = output_path / "modules" / "backups" / "src"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            source,
            target,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    return EmbedModulesResult(success=True, embedded_modules=modules_to_embed)


def test_lifecycle_create_apply_remove_readd_apply_e2e_expected_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test add/apply -> remove -> re-add/apply cycle preserves expected state"""
    project_path = tmp_path / "myproject"
    project_path.mkdir()

    modules_auth_dir = project_path / "modules" / "auth"
    modules_auth_dir.mkdir(parents=True)
    (modules_auth_dir / "__init__.py").write_text("")
    (project_path / "manage.py").write_text("# manage")

    _write_quickscale_config(project_path, include_auth=True)
    _write_initial_state(project_path)
    _write_initial_module_tracking(project_path)
    _write_managed_package_layout(project_path)

    cli_runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = cli_runner.invoke(
        remove, ["auth", "--force"], catch_exceptions=False
    )
    assert remove_result.exit_code == 0
    assert not modules_auth_dir.exists()

    config_after_remove = yaml.safe_load((project_path / "quickscale.yml").read_text())
    assert "auth" not in config_after_remove.get("modules", {})

    legacy_tracking_after_remove = yaml.safe_load(
        (project_path / ".quickscale" / "config.yml").read_text()
    )
    # Phase 3: remove no longer writes to legacy config.yml.
    # The legacy config.yml is a read-through compatibility input only.
    assert "auth" in legacy_tracking_after_remove.get("modules", {})

    _write_quickscale_config(project_path, include_auth=True)

    def _embed_step(
        output_path: Path,
        modules_to_embed: list[str],
        no_modules: bool,
        existing_state: Any,
    ) -> EmbedModulesResult:
        for module_name in modules_to_embed:
            module_dir = output_path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "__init__.py").write_text("")
        _write_source_derived_module_manifest_inventory(output_path, modules_to_embed)
        return EmbedModulesResult(success=True, embedded_modules=modules_to_embed)

    with (
        patch(
            "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            return_value=None,
        ),
        patch(
            "quickscale_cli.commands._embedding._embed_modules_step",
            side_effect=_embed_step,
        ) as mock_embed_modules_step,
        patch(
            "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
            return_value=Mock(tree_id="d" * 40),
        ),
        patch(
            "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._run_post_generation_steps",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._run_local_migrations",
            return_value=True,
        ),
    ):
        apply_result = cli_runner.invoke(
            apply,
            [
                "quickscale.yml",
                "--no-docker",
                "--acknowledge-contract-vintage",
            ],
            input="y\n",
            catch_exceptions=False,
        )

    assert apply_result.exit_code == 0
    assert mock_embed_modules_step.call_count == 1
    called_modules = mock_embed_modules_step.call_args.args[1]
    # auth now requires orgs→notifications, so all three are embedded
    assert sorted(called_modules) == ["auth", "notifications", "orgs"]

    assert (project_path / "modules" / "auth").exists()
    state_after_readd = yaml.safe_load(
        (project_path / ".quickscale" / "state.yml").read_text()
    )
    assert "auth" in state_after_readd["modules"]


def test_remove_with_pending_recovery_then_apply_does_not_resurrect_removed_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pending ledger is a resume pointer; remove keeps it and apply reads state.yml."""
    project_path = tmp_path / "myproject"
    inventory = _write_project_with_modules(
        project_path,
        ["auth"],
        physical_module_names=["auth"],
    )
    _write_apply_recovery_state_with_modules(project_path, ["auth"])

    runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = _invoke_auth_remove_without_retesting_wiring(
        runner,
        project_path,
        inventory,
    )

    assert remove_result.exit_code == 0
    # remove no longer rewrites or clears the recovery ledger: it is not a
    # state owner.  The resumed apply reads the removed module from state.yml.
    assert (project_path / ".quickscale" / "apply-recovery.yml").exists()
    assert not (project_path / "modules" / "auth").exists()

    # Use a dependency-closed desired subset so this lifecycle test exercises
    # stale-recovery removal rather than required-module rejection.
    _write_quickscale_config_with_modules(project_path, ["notifications"])

    def _embed_step(
        output_path: Path,
        modules_to_embed: list[str],
        no_modules: bool,
        existing_state: Any,
    ) -> EmbedModulesResult:
        del no_modules, existing_state
        for module_name in modules_to_embed:
            module_dir = output_path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "__init__.py").write_text("")
        _write_source_derived_module_manifest_inventory(output_path, modules_to_embed)
        return EmbedModulesResult(success=True, embedded_modules=modules_to_embed)

    with (
        patch(
            "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            return_value=None,
        ),
        patch(
            "quickscale_cli.commands._embedding._embed_modules_step",
            side_effect=_embed_step,
        ) as mock_embed_modules_step,
        patch(
            "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
            return_value=Mock(tree_id="d" * 40),
        ),
        patch(
            "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._run_post_generation_steps",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._runtime._run_local_migrations",
            return_value=True,
        ),
    ):
        apply_result = runner.invoke(
            apply,
            [
                "quickscale.yml",
                "--no-docker",
                "--acknowledge-contract-vintage",
                # The seeded ledger is a pre-change cursor: it has no canonical
                # intent, so the operator must explicitly discard the recovery
                # before QuickScale migrates its snapshot and resumes.
                "--discard-recovery",
            ],
            input="y\n",
            catch_exceptions=False,
        )

    assert apply_result.exit_code == 0
    assert mock_embed_modules_step.call_count == 1
    assert mock_embed_modules_step.call_args.args[1] == ["notifications"]
    assert (project_path / "modules" / "notifications").exists()
    assert not (project_path / "modules" / "auth").exists()

    state_after_apply = yaml.safe_load(
        (project_path / ".quickscale" / "state.yml").read_text()
    )
    assert set(state_after_apply["modules"]) == {"notifications"}
    assert "auth" not in state_after_apply["modules"]


def test_apply_backups_local_adds_private_gitignore_and_state() -> None:
    """Backups local mode should persist state and harden the generated project."""
    cli_runner = CliRunner()

    with cli_runner.isolated_filesystem():
        workspace = Path.cwd()
        _write_backups_quickscale_config(
            workspace,
            {
                "retention_days": 30,
                "naming_prefix": "ops",
                "target_mode": "local",
                "local_directory": ".private/backups",
                "automation_enabled": True,
                "schedule": "0 4 * * *",
            },
        )

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=_generate_minimal_project,
            ),
            patch(
                "quickscale_cli.commands._git_ops._init_git_with_config",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                side_effect=_embed_modules_into_project,
            ) as mock_embed_modules_step,
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="d" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=True,
            ),
        ):
            result = cli_runner.invoke(
                apply,
                ["quickscale.yml", "--no-docker"],
                input="y\n",
                catch_exceptions=False,
            )

        project_path = workspace / "myproject"

        assert result.exit_code == 0
        assert mock_embed_modules_step.call_args.args[1] == ["backups"]
        assert (project_path / "modules" / "backups").exists()
        assert (
            "Added backups ignore rule to .gitignore: .private/backups/"
            in result.output
        )
        assert "poetry run python manage.py quickscale_backups_create" in result.output
        assert (
            "quickscale_backups_restore --file /path/to/BACKUP_FILENAME.dump"
            in result.output
        )
        assert "JSON artifacts are export-only" in result.output

        gitignore_text = (project_path / ".gitignore").read_text()
        assert "# QuickScale private backup artifacts" in gitignore_text
        assert ".private/backups/" in gitignore_text

        state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
        backups_options = state["modules"]["backups"]["options"]
        assert backups_options["target_mode"] == "local"
        assert backups_options["local_directory"] == ".private/backups"
        assert backups_options["schedule"] == "0 4 * * *"


def test_apply_backups_private_remote_stays_offline_with_env_var_refs() -> None:
    """Private remote mode should stay offline and persist env-var references."""
    cli_runner = CliRunner()

    with cli_runner.isolated_filesystem():
        workspace = Path.cwd()
        _write_backups_quickscale_config(
            workspace,
            {
                "retention_days": 14,
                "naming_prefix": "db",
                "target_mode": "private_remote",
                "local_directory": ".quickscale/backups",
                "remote_bucket_name": "private-bucket",
                "remote_prefix": "ops/backups",
                "remote_endpoint_url": "https://account.r2.example.com",
                "remote_region_name": "auto",
                "remote_access_key_id_env_var": "OPS_BACKUPS_ACCESS_KEY_ID",
                "remote_secret_access_key_env_var": "OPS_BACKUPS_SECRET_ACCESS_KEY",
                "automation_enabled": True,
                "schedule": "0 2 * * *",
            },
        )

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=_generate_minimal_project,
            ),
            patch(
                "quickscale_cli.commands._git_ops._init_git_with_config",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                side_effect=_embed_modules_into_project,
            ) as mock_embed_modules_step,
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="d" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=True,
            ),
        ):
            result = cli_runner.invoke(
                apply,
                ["quickscale.yml", "--no-docker"],
                input="y\n",
                catch_exceptions=False,
            )

        project_path = workspace / "myproject"
        state_text = (project_path / ".quickscale" / "state.yml").read_text()

        assert result.exit_code == 0
        assert mock_embed_modules_step.call_args.args[1] == ["backups"]
        assert (project_path / "modules" / "backups").exists()
        assert "OPS_BACKUPS_ACCESS_KEY_ID" in result.output
        assert "OPS_BACKUPS_SECRET_ACCESS_KEY" in result.output
        assert "Configure runtime credentials via env vars" in result.output
        assert (
            "quickscale_backups_restore --file /path/to/BACKUP_FILENAME.dump"
            in result.output
        )
        assert "Freshly generated Docker and GitHub CI files" in result.output

        gitignore_text = (project_path / ".gitignore").read_text()
        assert ".quickscale/backups/" in gitignore_text
        assert "\n.quickscale/\n" not in f"\n{gitignore_text}"

        assert "remote_access_key_id_env_var: OPS_BACKUPS_ACCESS_KEY_ID" in state_text
        assert (
            "remote_secret_access_key_env_var: OPS_BACKUPS_SECRET_ACCESS_KEY"
            in state_text
        )
        assert "remote_access_key_id:" not in state_text
        assert "remote_secret_access_key:" not in state_text

        state = yaml.safe_load(state_text)
        backups_options = state["modules"]["backups"]["options"]
        assert backups_options["remote_bucket_name"] == "private-bucket"
        assert (
            backups_options["remote_endpoint_url"] == "https://account.r2.example.com"
        )
        assert backups_options["remote_region_name"] == "auto"


def test_apply_updates_blog_enable_rss_for_existing_embedded_project() -> None:
    """Repeat apply should treat blog.rss_enabled as mutable and avoid re-embed."""
    cli_runner = CliRunner()

    with cli_runner.isolated_filesystem():
        workspace = Path.cwd()
        project_path = workspace / "myproject"
        project_path.mkdir()

        package_dir = project_path / "myproject"
        (package_dir / "settings").mkdir(parents=True, exist_ok=True)
        (package_dir / "__init__.py").write_text("")
        (package_dir / "urls.py").write_text("urlpatterns = []\n")
        (project_path / "manage.py").write_text("# manage\n")
        (project_path / "pyproject.toml").write_text(
            "[tool.poetry]\n"
            'name = "myproject"\n'
            'version = "0.1.0"\n'
            'description = ""\n'
            "authors = []\n"
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = "^3.12"\n'
        )

        inventory = _write_source_derived_module_manifest_inventory(
            project_path,
            ["auth", "orgs", "notifications", "storage", "blog"],
        )
        _assert_physical_module_manifest_names(project_path, inventory)

        # quickscale.yml: blog with rss_enabled=False; auth and orgs are
        # installed.  Orgs requires notifications and blog requires storage;
        # both are materialized by _load_and_validate_config.
        config_data = {
            "version": "1",
            "project": {
                "slug": "myproject",
                "package": "myproject",
                "theme": "showcase_react",
            },
            "modules": {
                "auth": {},
                "orgs": {},
                "blog": {"rss_enabled": False},
            },
            "docker": {"start": False},
        }
        (project_path / "quickscale.yml").write_text(
            yaml.safe_dump(config_data, sort_keys=False)
        )

        # State: auth, orgs, notifications (required by orgs), and blog with
        # rss_enabled=True so the delta shows one mutable change.
        state_data = {
            "version": "1",
            "project": {
                "slug": "myproject",
                "package": "myproject",
                "theme": "showcase_react",
                "created_at": "2025-01-01T00:00:00",
                "last_applied": "2025-01-01T00:00:00",
            },
            "modules": {
                "auth": {
                    "name": "auth",
                    "version": "0.86.0",
                    "commit_sha": "abc123",
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                    "prefix": "modules/auth",
                    "branch": "splits/auth-module",
                    "installed_at": "2025-01-01",
                },
                "orgs": {
                    "name": "orgs",
                    "version": "0.86.0",
                    "commit_sha": "abc123",
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                    "prefix": "modules/orgs",
                    "branch": "splits/orgs-module",
                    "installed_at": "2025-01-01",
                },
                "notifications": {
                    "name": "notifications",
                    "version": "0.78.0",
                    "commit_sha": "abc123",
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                    "prefix": "modules/notifications",
                    "branch": "splits/notifications-module",
                    "installed_at": "2025-01-01",
                },
                "storage": {
                    "name": "storage",
                    "version": "0.86.0",
                    "commit_sha": "abc123",
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                    "prefix": "modules/storage",
                    "branch": "splits/storage-module",
                    "installed_at": "2025-01-01",
                },
                "blog": {
                    "name": "blog",
                    "version": "0.73.0",
                    "commit_sha": "abc123",
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {"rss_enabled": True},
                },
            },
            "managed_files": {},
        }
        state_dir = project_path / ".quickscale"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "state.yml").write_text(
            yaml.safe_dump(state_data, sort_keys=False)
        )

        # Legacy tracking config so the consolidated state has tracking metadata.
        tracking_data = {
            "default_remote": "https://github.com/Experto-AI/quickscale.git",
            "modules": {
                "auth": {
                    "prefix": "modules/auth",
                    "branch": "splits/auth-module",
                    "installed_version": "0.86.0",
                    "installed_at": "2025-01-01",
                },
                "orgs": {
                    "prefix": "modules/orgs",
                    "branch": "splits/orgs-module",
                    "installed_version": "0.86.0",
                    "installed_at": "2025-01-01",
                },
                "notifications": {
                    "prefix": "modules/notifications",
                    "branch": "splits/notifications-module",
                    "installed_version": "0.78.0",
                    "installed_at": "2025-01-01",
                },
                "storage": {
                    "prefix": "modules/storage",
                    "branch": "splits/storage-module",
                    "installed_version": "0.86.0",
                    "installed_at": "2025-01-01",
                },
                "blog": {
                    "prefix": "modules/blog",
                    "branch": "splits/blog-module",
                    "installed_version": "0.73.0",
                    "installed_at": "2025-01-01",
                },
            },
        }
        (state_dir / "config.yml").write_text(
            yaml.safe_dump(tracking_data, sort_keys=False)
        )

        _assert_scenario_module_sets(
            project_path,
            desired_names={"auth", "orgs", "blog"},
            applied_names={"auth", "orgs", "notifications", "storage", "blog"},
            tracked_names={"auth", "orgs", "notifications", "storage", "blog"},
        )

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                wraps=_embed_modules_step,
            ) as mock_embed_modules_step,
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="d" * 40),
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ),
        ):
            result = cli_runner.invoke(
                apply,
                [
                    "myproject/quickscale.yml",
                    "--no-docker",
                    "--acknowledge-contract-vintage",
                ],
                input="y\n",
                catch_exceptions=False,
            )

        assert result.exit_code == 0
        assert "Mutable config changes (1)" in result.output
        assert "blog.rss_enabled:" in result.output
        assert "Immutable config changes" not in result.output
        assert "No new modules to embed" in result.output
        assert mock_embed_modules_step.call_args.args[1] == []
        _assert_physical_module_manifest_names(project_path, inventory)
        # Config validation materializes orgs' notifications and blog's
        # storage dependencies in desired state; the pre-apply explicit set
        # remains auth/orgs/blog.
        _assert_scenario_module_sets(
            project_path,
            desired_names={"auth", "orgs", "notifications", "storage", "blog"},
            applied_names={"auth", "orgs", "notifications", "storage", "blog"},
            tracked_names={"auth", "orgs", "notifications", "storage", "blog"},
        )

        settings_modules = (package_dir / "settings" / "modules.py").read_text()
        assert "'QS_BLOG_RSS_ENABLED': False" in settings_modules

        state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
        assert state["modules"]["blog"]["options"]["rss_enabled"] is False


def test_update_after_removal_only_targets_remaining_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test update only processes modules present in config after removal"""
    project_path = tmp_path / "myproject"
    inventory = _write_project_with_modules(project_path, ["auth", "blog"])
    _assert_physical_module_manifest_names(project_path, inventory)
    _assert_scenario_module_sets(
        project_path,
        desired_names={"auth", "blog"},
        applied_names={"auth", "blog"},
        tracked_names={"auth", "blog"},
    )

    runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = _invoke_auth_remove_without_retesting_wiring(
        runner,
        project_path,
        inventory,
    )

    assert remove_result.exit_code == 0
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    # Phase 3: remove no longer writes to legacy config.yml.
    # The legacy config.yml is a read-through compatibility input only.
    legacy_tracking = yaml.safe_load(
        (project_path / ".quickscale" / "config.yml").read_text()
    )
    # Both auth and blog remain in legacy config since remove no longer mutates it.
    assert set(legacy_tracking.get("modules", {})) == {"auth", "blog"}
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )

    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    with (
        patch(
            "quickscale_cli.commands._module_shared._validate_update_environment",
            return_value=None,
        ),
        patch(
            "click.confirm",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch(
            "quickscale_cli.commands._module_update_io._commit_module_update_set",
        ),
        patch(
            "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
            return_value=[],
        ),
        patch(
            "quickscale_cli.commands._module_update._update_single_module",
            return_value=_ModuleUpdateTarget(
                "blog", "0.89.0", "splits/blog-module", "a" * 40
            ),
        ) as mock_update_single_module,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update._resolve_pre_update_head",
            return_value="b" * 40,
        ),
        patch(
            "quickscale_cli.commands._module_update._missing_required_module_error",
            return_value=None,
        ),
    ):
        result = runner.invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code == 0, result.output
    mock_update_single_module.assert_called_once()
    module_name, module_info, remote, no_preview = (
        mock_update_single_module.call_args.args
    )
    assert module_name == "blog"
    assert module_info.prefix == "modules/blog"
    assert module_info.branch == "splits/blog-module"
    assert remote == "https://github.com/Experto-AI/quickscale.git"
    assert no_preview is True
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )


def test_push_after_successful_remove_treats_removed_module_as_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Push should reject removed modules while still allowing remaining ones."""
    project_path = tmp_path / "myproject"
    inventory = _write_project_with_modules(project_path, ["auth", "blog"])
    _assert_physical_module_manifest_names(project_path, inventory)
    _assert_scenario_module_sets(
        project_path,
        desired_names={"auth", "blog"},
        applied_names={"auth", "blog"},
        tracked_names={"auth", "blog"},
    )

    runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = _invoke_auth_remove_without_retesting_wiring(
        runner,
        project_path,
        inventory,
    )

    assert remove_result.exit_code == 0
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )

    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    with (
        patch("quickscale_core.utils.git_repo.is_git_repo", return_value=True),
        patch(
            "click.confirm",
            return_value=True,
        ),
        patch("quickscale_core.utils.git_subtree.run_git_subtree_push") as mock_push,
    ):
        remaining_result = runner.invoke(
            push,
            ["--module", "blog"],
            catch_exceptions=False,
        )

        assert remaining_result.exit_code == 0
        mock_push.assert_called_once_with(
            prefix="modules/blog",
            remote="https://github.com/Experto-AI/quickscale.git",
            branch="feature/blog-improvements",
        )

        mock_push.reset_mock()
        removed_result = runner.invoke(
            push,
            ["--module", "auth"],
            catch_exceptions=False,
        )

    assert removed_result.exit_code != 0
    assert "not installed" in removed_result.output.lower()
    mock_push.assert_not_called()
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )


def test_partial_remove_on_non_consolidated_project_preserves_surviving_tracking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CR-005: partial remove on a legacy-tracked non-consolidated project.

    When state.yml lacks consolidated tracking fields (prefix/branch/
    installed_at) and the tracking metadata lives only in the legacy
    config.yml, a partial remove must materialise the surviving module's
    tracking fields into state.yml before saving.  Without this, the
    post-remove flush of empty consolidated markers suppresses the legacy
    read-through import on later loads, and the surviving module loses
    its tracking metadata — breaking subsequent update/push flows.
    """
    from quickscale_core.project_state import ProjectStateManager

    project_path = tmp_path / "myproject"
    inventory = _write_project_with_modules_non_consolidated(
        project_path, ["auth", "blog"]
    )
    _assert_physical_module_manifest_names(project_path, inventory)
    _assert_scenario_module_sets(
        project_path,
        desired_names={"auth", "blog"},
        applied_names={"auth", "blog"},
        tracked_names={"auth", "blog"},
    )

    runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = _invoke_auth_remove_without_retesting_wiring(
        runner,
        project_path,
        inventory,
    )

    assert remove_result.exit_code == 0
    assert not (project_path / "modules" / "auth").exists()
    assert (project_path / "modules" / "blog").exists()
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )

    # The surviving module's tracking fields must be materialised in state.yml.
    state_after_remove = yaml.safe_load(
        (project_path / ".quickscale" / "state.yml").read_text()
    )
    blog_state = state_after_remove["modules"]["blog"]
    assert blog_state.get("prefix") == "modules/blog"
    assert blog_state.get("branch") == "splits/blog-module"
    assert blog_state.get("installed_at") == "2025-01-01"

    # A subsequent ProjectStateManager.load_state() must return blog with
    # full consolidated tracking — proving the read-through import is not
    # suppressed by the post-remove consolidated markers.
    psm = ProjectStateManager(project_path)
    reloaded_state = psm.load_state()
    assert reloaded_state is not None
    assert "blog" in reloaded_state.modules
    assert "auth" not in reloaded_state.modules
    blog_reloaded = reloaded_state.modules["blog"]
    assert blog_reloaded.prefix == "modules/blog"
    assert blog_reloaded.branch == "splits/blog-module"
    assert blog_reloaded.installed_at == "2025-01-01"
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})


def test_update_after_partial_remove_on_non_consolidated_project_targets_surviving(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CR-005: update after partial remove on non-consolidated project.

    After removing one module from a legacy-tracked non-consolidated
    project, the surviving module's tracking metadata must be available
    for ``quickscale update`` — the update flow reads state via
    ProjectStateManager and needs prefix/branch/installed_at to resolve
    the git-subtree push target.
    """
    project_path = tmp_path / "myproject"
    inventory = _write_project_with_modules_non_consolidated(
        project_path, ["auth", "blog"]
    )
    _assert_physical_module_manifest_names(project_path, inventory)
    _assert_scenario_module_sets(
        project_path,
        desired_names={"auth", "blog"},
        applied_names={"auth", "blog"},
        tracked_names={"auth", "blog"},
    )

    runner = CliRunner()
    monkeypatch.chdir(project_path)

    remove_result = _invoke_auth_remove_without_retesting_wiring(
        runner,
        project_path,
        inventory,
    )
    assert remove_result.exit_code == 0
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )

    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    with (
        patch(
            "quickscale_cli.commands._module_shared._validate_update_environment",
            return_value=None,
        ),
        patch(
            "click.confirm",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch(
            "quickscale_cli.commands._module_update_io._commit_module_update_set",
        ),
        patch(
            "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
            return_value=[],
        ),
        patch(
            "quickscale_cli.commands._module_update._update_single_module",
            return_value=_ModuleUpdateTarget(
                "blog", "0.89.0", "splits/blog-module", "a" * 40
            ),
        ) as mock_update_single_module,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update._resolve_pre_update_head",
            return_value="b" * 40,
        ),
        patch(
            "quickscale_cli.commands._module_update._missing_required_module_error",
            return_value=None,
        ),
    ):
        result = runner.invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code == 0, result.output
    mock_update_single_module.assert_called_once()
    module_name, module_info, remote, no_preview = (
        mock_update_single_module.call_args.args
    )
    assert module_name == "blog"
    assert module_info.prefix == "modules/blog"
    assert module_info.branch == "splits/blog-module"
    assert remote == "https://github.com/Experto-AI/quickscale.git"
    assert no_preview is True
    _assert_physical_module_manifest_names(project_path, inventory - {"auth"})
    _assert_scenario_module_sets(
        project_path,
        desired_names={"blog"},
        applied_names={"blog"},
        tracked_names={"auth", "blog"},
    )


@pytest.mark.e2e
def test_update_auto_commits_each_module_e2e(tmp_path: Path) -> None:
    """Test update creates one git commit per successful module update.

    Uses ``quickscale_core.__version__`` as the canonical lockstep version
    so the fixture models the current lockstep invariant: after a subtree
    pull, the embedded module.yml version must match the core version for
    ``assert_manifest_version_matches_core`` to pass.
    """
    project_path = tmp_path / "update-e2e"
    project_path.mkdir()

    # A valid generated-project layout: the package directory and the
    # desired-state file must exist for the update's managed-wiring
    # regeneration step to resolve and write the package files.
    package_dir = project_path / "testproject"
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("")
    (project_path / "quickscale.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: testproject\n"
        "  package: testproject\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  auth: {}\n"
        "  listings: {}\n"
        "  notifications: {}\n"
        "  orgs: {}\n"
        "  storage: {}\n"
        "docker:\n"
        "  start: false\n"
    )

    subprocess.run(["git", "init"], cwd=project_path, check=True)
    subprocess.run(
        ["git", "config", "user.name", "QuickScale Test"],
        cwd=project_path,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@quickscale.dev"],
        cwd=project_path,
        check=True,
    )

    module_names = ["auth", "listings", "notifications", "orgs", "storage"]
    manifest_root = Path(__file__).resolve().parents[2] / "quickscale_modules"
    for module_name in module_names:
        module_dir = project_path / "modules" / module_name
        module_dir.mkdir(parents=True, exist_ok=True)
        (module_dir / "README.md").write_text(f"{module_name} baseline\n")
        (module_dir / "module.yml").write_text(
            (manifest_root / module_name / "module.yml").read_text()
        )
        # from the freeze vintage on, the update flow must establish an
        # applied module's migration content identity and import its adapter, so
        # each embedded module carries the shipped source tree; the pull below
        # leaves every file of it byte-identical.
        shutil.copytree(
            manifest_root / module_name / "src",
            module_dir / "src",
            ignore=shutil.ignore_patterns("__pycache__"),
        )

    # AF5: the update command now reads module state from .quickscale/state.yml
    # via ProjectStateManager rather than from legacy config.yml.  Create a
    # minimal consolidated state file so the update path finds the modules.
    state_dir = project_path / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "state.yml"
    state_file.write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "testproject",
                    "package": "testproject",
                    "theme": "showcase_react",
                    "project_contract": _core_version,
                },
                "modules": {
                    "auth": {
                        "version": _core_version,
                        "prefix": "modules/auth",
                        "branch": "splits/auth-module",
                    },
                    "listings": {
                        "version": _core_version,
                        "prefix": "modules/listings",
                        "branch": "splits/listings-module",
                    },
                    "notifications": {
                        "version": _core_version,
                        "prefix": "modules/notifications",
                        "branch": "splits/notifications-module",
                    },
                    "orgs": {
                        "version": _core_version,
                        "prefix": "modules/orgs",
                        "branch": "splits/orgs-module",
                    },
                    "storage": {
                        "version": _core_version,
                        "prefix": "modules/storage",
                        "branch": "splits/storage-module",
                    },
                },
                "managed_files": {},  # Signal consolidated state; skip legacy read-through.
            }
        )
    )

    subprocess.run(["git", "add", "."], cwd=project_path, check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: baseline"],
        cwd=project_path,
        check=True,
    )

    baseline_count = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"],
        cwd=project_path,
        check=True,
        capture_output=True,
        text=True,
    )

    module_infos = {
        name: Mock(
            prefix=f"modules/{name}",
            branch=f"splits/{name}-module",
            installed_version=_core_version,
        )
        for name in module_names
    }
    config = Mock(
        modules=module_infos,
        default_remote="https://github.com/Experto-AI/quickscale.git",
    )

    def _fake_subtree_pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        touched_file = project_path / prefix / "README.md"
        current = touched_file.read_text()
        touched_file.write_text(current + "updated\n")
        module_name = prefix.rsplit("/", 1)[-1]
        module_yml = project_path / prefix / "module.yml"
        module_yml.write_text((manifest_root / module_name / "module.yml").read_text())
        return "updated"

    runner = CliRunner()
    original_cwd = Path.cwd()
    try:
        os.chdir(project_path)
        with (
            patch(
                "quickscale_core.config.load_config",
                return_value=config,
            ),
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value="abc123def456abc123def456abc123def456abc1",
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_fake_subtree_pull,
            ),
            patch(
                "click.confirm",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
                return_value=[],
            ),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
        ):
            result = runner.invoke(
                update,
                ["--no-preview", "--acknowledge-contract-vintage"],
                catch_exceptions=False,
            )
    finally:
        os.chdir(original_cwd)

    assert result.exit_code == 0

    log_result = subprocess.run(
        ["git", "log", "--pretty=%s", "-n", "6"],
        cwd=project_path,
        check=True,
        capture_output=True,
        text=True,
    )
    final_count = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"],
        cwd=project_path,
        check=True,
        capture_output=True,
        text=True,
    )
    commit_messages = log_result.stdout.splitlines()
    assert commit_messages[0] == "chore(modules): update installed modules"
    assert "chore: regenerate managed module wiring" not in commit_messages
    assert int(final_count.stdout.strip()) == int(baseline_count.stdout.strip()) + 1
